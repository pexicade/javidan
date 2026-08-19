import asyncio
import shutil
import inspect
import time
from pathlib import Path
from typing import Callable, Literal
import traceback
import random
import logging
from datetime import datetime

import httpx

from models import DownloadEntry, DownloadStatus, ChunkInfo
from storage import SQLiteStorage, Settings
from downloader import ChunkDownloader
from consts import USER_AGENTS
from proxy_utils import normalize_proxy_url

# Silence httpx logs (they break the TUI)
logging.getLogger("httpx").setLevel(logging.WARNING)

logger = logging.getLogger("download_manager")

PROGRESS_PERSIST_INTERVAL_SECONDS = 1.0


class DownloadManager:
    def __init__(
        self, storage: SQLiteStorage, settings: Settings, http_client: httpx.AsyncClient | None = None, session_proxy: str | None = None
    ):
        self.storage = storage
        self.settings = settings
        self.base_client = http_client
        self.session_proxy: str | None = session_proxy
        self.default_proxy: str | None = None
        self._resolve_default_proxy()
        self.active_tasks: dict[int, asyncio.Task] = {}
        self.active_entries: dict[int, DownloadEntry] = {}
        self.pause_events: dict[int, asyncio.Event] = {}
        self.progress_callbacks: dict[int, Callable] = {}
        self._last_progress_persist: dict[int, float] = {}

    def refresh_settings(self, settings: Settings):
        """Called when settings change — reloads default proxy."""
        self.settings = settings
        self._resolve_default_proxy()

    def _resolve_default_proxy(self) -> None:
        if self.settings.get("proxy_default_enabled"):
            self.default_proxy = normalize_proxy_url(self.settings.get("proxy_default_url"))
        else:
            self.default_proxy = None

    def get_active_proxy(self, one_off: str | None = None) -> str | None:
        """Return proxy URL according to priority: one-off > session > default > None."""
        if one_off:
            return normalize_proxy_url(one_off)
        if self.session_proxy:
            return self.session_proxy
        return self.default_proxy

    async def _append_log(
        self,
        entry_id: int,
        message: str,
        level: int = logging.INFO,
        exc_info: bool = False,
    ) -> None:
        """Append a formatted log line to the download's log list and persist to DB."""
        # Log to the main application logger (file + console)
        logger.log(level, message, exc_info=exc_info)

        # Format the message for per-download storage with timestamp and level
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        level_name = logging.getLevelName(level)
        formatted = f"{timestamp} [{level_name}] {message}"

        # Append to the download's log list in DB
        await asyncio.to_thread(self.storage.append_log, entry_id, formatted)

    def _done_callback(self, id: int):
        def inner(*args):
            self.active_tasks.pop(id, None)
            self.active_entries.pop(id, None)
            self._last_progress_persist.pop(id, None)

        return inner

    def _recalculate_downloaded_bytes(self, entry: DownloadEntry) -> None:
        entry.downloaded_bytes = sum(chunk.downloaded for chunk in entry.chunks)

    async def _emit_progress_update(self, entry: DownloadEntry) -> None:
        callback = self.progress_callbacks.get(entry.id)
        if callback is None:
            return
        if inspect.iscoroutinefunction(callback):
            await callback(entry)
        else:
            callback(entry)

    async def _wait_if_paused(self, entry_id: int) -> None:
        pause_event = self.pause_events.get(entry_id)
        if pause_event is not None:
            await pause_event.wait()

    def _progress_persist_due(self, entry_id: int) -> bool:
        last_persist = self._last_progress_persist.get(entry_id, 0.0)
        return (time.monotonic() - last_persist) >= PROGRESS_PERSIST_INTERVAL_SECONDS

    async def _persist_progress(self, entry: DownloadEntry, force: bool = False) -> None:
        """Write in-flight progress to SQLite without a full entry rewrite."""
        if entry.id is None:
            return
        if not force and not self._progress_persist_due(entry.id):
            return

        self._recalculate_downloaded_bytes(entry)
        await asyncio.to_thread(
            self.storage.update_progress,
            entry.id,
            entry.downloaded_bytes,
            entry.chunks,
        )
        self._last_progress_persist[entry.id] = time.monotonic()

    async def start_download(
        self, entry: DownloadEntry, one_off_proxy: str | None = None
    ) -> None:
        if entry.id is None:
            logger.error("Cannot start download without a valid ID (not saved yet)")
            return
        if entry.id in self.active_tasks:
            return

        active_proxy = self.get_active_proxy(one_off_proxy)
        client = httpx.AsyncClient(
            proxy=active_proxy, timeout=30.0, follow_redirects=True
        )

        await self._append_log(entry.id, "starting download")

        try:
            self.active_entries[entry.id] = entry
            self.pause_events[entry.id] = asyncio.Event()
            self.pause_events[entry.id].set()
            task = asyncio.create_task(self._run_download(entry, client))
            await self._append_log(entry.id, "created task")
            self.active_tasks[entry.id] = task
            callback = self._done_callback(entry.id)
            task.add_done_callback(callback)
            if one_off_proxy or active_proxy != self.default_proxy:
                task.add_done_callback(lambda _: asyncio.create_task(client.aclose()))
        except Exception:
            logger.error("Unexpected error in start_download: ", exc_info=True)

    async def pause_download(self, entry_id: int) -> None:
        """Pause a running download."""
        if entry_id in self.pause_events:
            self.pause_events[entry_id].clear()
            await self._append_log(entry_id, "Download paused by user")
            entry = self.active_entries.get(entry_id)
            if entry is None:
                entries = await asyncio.to_thread(self.storage.get_all_downloads)
                entry = next((e for e in entries if e.id == entry_id), None)
            if entry:
                self._recalculate_downloaded_bytes(entry)
                await self._persist_progress(entry, force=True)
                entry.status = DownloadStatus.PAUSED
                await self._update_entry(entry)
                await self._emit_progress_update(entry)

    async def resume_download(
        self, entry_id: int, one_off_proxy: str | None = None, callback=None
    ) -> None:
        async def _update_pause(
            entry: DownloadEntry, callback=None
        ):
            entry.status = DownloadStatus.PENDING
            if callback:
                self.register_progress_callback(entry.id, callback)
            await self._update_entry(entry)
            await self.start_download(entry, one_off_proxy)

        logger.info(f"resuming {entry_id = }, {one_off_proxy = }")
        if entry_id in self.active_tasks and entry_id in self.pause_events:
            self.pause_events[entry_id].set()
            await self._append_log(entry_id, "Download resumed")
            entries = await asyncio.to_thread(self.storage.get_all_downloads)
            entry = next((e for e in entries if e.id == entry_id), None)
            if entry:
                if callback:
                    self.register_progress_callback(entry.id, callback)
                entry.status = DownloadStatus.RUNNING
                await self._update_entry(entry)
        else:
            entries = await asyncio.to_thread(self.storage.get_all_downloads)
            entry = next((e for e in entries if e.id == entry_id), None)
            logger.info(f"Found entry: {entry = }")

            if entry:
                if entry.status == DownloadStatus.PAUSED:
                    await _update_pause(entry, callback)
                elif entry.status == DownloadStatus.FAILED:
                    entry.status = DownloadStatus.PENDING
                    await self._update_entry(entry)
                    await self.resume_failed(entry_id, one_off_proxy, entry)
                else:
                    await self._append_log(
                        entry_id,
                        f"Tried to resume the download but the status is neither paused nor failed, actual status is {entry.status}",
                    )

    async def _run_download(
        self,
        entry: DownloadEntry,
        client: httpx.AsyncClient,  # Accept client as argument
    ) -> None:
        try:
            await self._append_log(entry.id, f"Running download: {entry.filename}")

            # 1. Get file size if unknown
            if entry.total_size == 0:
                await self._append_log(entry.id, "Fetching file size via HEAD request")
                headers = {"User-Agent": random.choice(USER_AGENTS)}
                resp = await client.head(
                    entry.url, headers=headers
                )  # use passed client
                content_length = resp.headers.get("content-length")
                if content_length is None:
                    raise ValueError("Server did not provide Content-Length")
                entry.total_size = int(content_length)
                await self._init_chunks(entry)
                await self._append_log(
                    entry.id,
                    f"File size: {entry.total_size} bytes, chunks: {len(entry.chunks)}",
                )
            await self._append_log(entry.id, f"{entry.total_size = }")
            self.active_entries[entry.id] = entry
            entry.status = DownloadStatus.RUNNING
            await self._update_entry(entry)
            await self._emit_progress_update(entry)

            max_conn = self.settings.get("max_connections", 4)
            max_conn = int(max_conn) if max_conn is not None else 4
            semaphore = asyncio.Semaphore(max_conn)

            async def download_one(chunk: ChunkInfo):
                await self._append_log(
                    entry.id,
                    f"Starting chunk {chunk.index} (range {chunk.start}-{chunk.end})",
                )
                try:
                    async with semaphore:
                        if chunk.completed:
                            return True
                        # Check pause signal before starting
                        await self._wait_if_paused(entry.id)

                        temp_dir = Path(entry.dest_folder) / f".dm_{entry.id}"
                        temp_dir.mkdir(parents=True, exist_ok=True)
                        part_path = temp_dir / f"chunk_{chunk.index}.part"
                        chunk_file = str(part_path)
                        await self._append_log(entry.id, f"{part_path = }")

                        async def progress_cb(idx, downloaded):
                            try:
                                chunk.downloaded = downloaded
                                self._recalculate_downloaded_bytes(entry)
                                await self._emit_progress_update(entry)
                                await self._persist_progress(entry)
                            except Exception as e:
                                await self._append_log(
                                    entry.id, f"Progress callback error: {e}"
                                )

                        retries = self.settings.get("retry_count", 3)
                        retries = int(retries) if retries is not None else 3
                        downloader = ChunkDownloader(
                            client, retries
                        )  # use passed client

                        await self._append_log(entry.id, f"{retries = }")
                        success = await downloader.download_chunk(
                            entry.url,
                            chunk.start,
                            chunk.end,
                            chunk_file,
                            chunk.index,
                            progress_callback=progress_cb,
                            wait_if_paused=lambda: self._wait_if_paused(entry.id),
                        )
                        if success:
                            chunk.completed = True
                            chunk.downloaded = chunk.length()
                            self._recalculate_downloaded_bytes(entry)
                            await self._emit_progress_update(entry)
                            await self._persist_progress(entry, force=True)
                        return success
                except Exception as e:
                    await self._append_log(
                        entry.id, f"Unexpected error in download_one, {e}"
                    )
                    raise

            results = await asyncio.gather(*[download_one(ch) for ch in entry.chunks])
            await self._append_log(entry.id, "gathering results")
            all_success = all(results)

            if all_success:
                await self._append_log(entry.id, "All chunks downloaded, combining...")
                final_path = Path(entry.dest_folder) / entry.filename
                final_path.parent.mkdir(parents=True, exist_ok=True)
                with open(final_path, "wb") as outfile:
                    for ch in sorted(entry.chunks, key=lambda x: x.index):
                        part_path = (
                            Path(entry.dest_folder)
                            / f".dm_{entry.id}"
                            / f"chunk_{ch.index}.part"
                        )
                        with open(part_path, "rb") as infile:
                            shutil.copyfileobj(infile, outfile)
                shutil.rmtree(
                    Path(entry.dest_folder) / f".dm_{entry.id}", ignore_errors=True
                )
                self._recalculate_downloaded_bytes(entry)
                entry.status = DownloadStatus.COMPLETED
                logger.info(f"Download completed: {entry.filename}")
                await self._append_log(entry.id, "Download completed successfully")
                await self._emit_progress_update(entry)
                if self.settings.get("enable_notifications", True):
                    try:
                        from winotify import Notification

                        notif = Notification(
                            app_id="DownloadManager",
                            title="Download Complete",
                            msg=f"{entry.filename} finished",
                            duration="short",
                        )
                        notif.show()
                    except ImportError:
                        logger.warning(
                            "winotify not installed – notifications disabled"
                        )
            else:
                entry.status = DownloadStatus.FAILED
                logger.error(f"Download failed: {entry.filename}")
                await self._append_log(
                    entry.id, "Download failed – some chunks never completed"
                )
                if self.settings.get("enable_notifications", True):
                    try:
                        from winotify import Notification

                        notif = Notification(
                            app_id="DownloadManager",
                            title="Download Failed",
                            msg=f"{entry.filename} could not be completed",
                            duration="short",
                        )
                        notif.show()
                    except ImportError:
                        pass
        except httpx.ConnectError as e:
            logger.error(f"Connection error:, {e}", exc_info=True)
            traceback.print_exc()
            exc = traceback.format_exc(chain=True)
            entry.status = DownloadStatus.FAILED
            entry.error_message = exc
        except Exception as e:
            exc = traceback.format_exc(chain=True)
            await self._append_log(
                entry.id,
                f"Unexpected error when downloading {entry.filename}\n{str(e)}\n{exc}",
                logging.ERROR,
                exc_info=True,
            )
            entry.status = DownloadStatus.FAILED
            entry.error_message = exc
        finally:
            logger.info(f"finally called in _run_download: {entry.id = }")
            self._recalculate_downloaded_bytes(entry)
            await self._update_entry(entry)

    async def _init_chunks(self, entry: DownloadEntry):
        total = entry.total_size
        num_chunks = self.settings.get("max_connections", 4)
        num_chunks = int(num_chunks) if num_chunks is not None else 4
        chunk_size = (total + num_chunks - 1) // num_chunks
        chunks = []
        for i in range(num_chunks):
            start = i * chunk_size
            end = (
                min(start + chunk_size - 1, total - 1)
                if i < num_chunks - 1
                else total - 1
            )
            chunks.append(ChunkInfo(index=i, start=start, end=end))
        entry.chunks = chunks
        await self._update_entry(entry)

    async def _update_entry(self, entry: DownloadEntry):
        entry.log_entries = self.storage.get_logs(entry.id)
        await asyncio.to_thread(self.storage.update_download, entry)

    async def resume_last_failed(self) -> None:
        entries = await asyncio.to_thread(self.storage.get_all_downloads)  # type: ignore
        # Also include PENDING as "stuck" downloads
        failed_or_pending = [
            e
            for e in entries
            if e.id is not None
            and e.status in (DownloadStatus.FAILED, DownloadStatus.PENDING)
        ]
        if failed_or_pending:
            await self.resume_failed(failed_or_pending[0].id)

    async def _cleanup_temp_files(self, entry: DownloadEntry):
        temp_dir = Path(entry.dest_folder) / f".dm_{entry.id}"
        if temp_dir.exists():
            shutil.rmtree(temp_dir, ignore_errors=True)

    async def resume_failed(
        self,
        entry_id: int,
        one_off_proxy: str | None = None,
        entry: DownloadEntry | None = None,
    ) -> None:
        logger.info(f"resume_failed  {entry_id = }, {one_off_proxy = }, {entry = }")
        if not entry:
            entries = await asyncio.to_thread(self.storage.get_all_downloads)  # type: ignore
            entry = next((e for e in entries if e.id == entry_id), None)
            logger.info(f"found entry: {entry}")

        # Allow FAILED or PENDING (stuck)
        if entry and entry.status in (DownloadStatus.FAILED, DownloadStatus.PENDING):
            await self._append_log(entry.id, "Resuming failed/pending download")
            # Validate chunks against existing temp files
            temp_dir = Path(entry.dest_folder) / f".dm_{entry.id}"
            if temp_dir.exists():
                for chunk in entry.chunks:
                    part_path = temp_dir / f"chunk_{chunk.index}.part"
                    if part_path.exists():
                        actual_size = part_path.stat().st_size
                        expected = chunk.downloaded
                        if actual_size != expected:
                            logger.warning(
                                f"Chunk {chunk.index} size mismatch: expected {expected}, got {actual_size}. Redownloading."
                            )
                            chunk.completed = False
                            chunk.downloaded = 0
                            part_path.unlink()
                    else:
                        chunk.completed = False
                        chunk.downloaded = 0
            else:
                for chunk in entry.chunks:
                    chunk.completed = False
                    chunk.downloaded = 0

            entry.status = DownloadStatus.PENDING
            await self._update_entry(entry)
            await self.start_download(entry, one_off_proxy)

    async def delete_download_completely(self, entry_id: int, delete_file: bool = True):
        entries = await asyncio.to_thread(self.storage.get_all_downloads)  # type: ignore
        entry = next((e for e in entries if e.id == entry_id), None)
        if not entry:
            return
        if delete_file:
            final_path = Path(entry.dest_folder) / entry.filename
            if final_path.exists():
                final_path.unlink()
        temp_dir = Path(entry.dest_folder) / f".dm_{entry.id}"
        if temp_dir.exists():
            shutil.rmtree(temp_dir, ignore_errors=True)
        await asyncio.to_thread(self.storage.delete_download, entry_id)  # type: ignore

    def register_progress_callback(self, entry_id: int, callback: Callable):
        logger.info(f"A callback was registered with id {entry_id}, {callback}")
        self.progress_callbacks[entry_id] = callback

    def unregister_progress_callback(self, entry_id: int):
        self.progress_callbacks.pop(entry_id, None)

    async def wait_until_finished(self, entry_id: int) -> None:
        """Block until a download reaches completed or failed."""
        while True:
            task = self.active_tasks.get(entry_id)
            if task is not None:
                try:
                    await task
                except Exception:
                    logger.error(
                        f"Download task failed for entry {entry_id}", exc_info=True
                    )

            entries = await asyncio.to_thread(self.storage.get_all_downloads)
            entry = next((e for e in entries if e.id == entry_id), None)
            if entry is None:
                return
            if entry.status in (DownloadStatus.COMPLETED, DownloadStatus.FAILED):
                return
            await asyncio.sleep(0.25)

    async def run_sequential_queue(
        self,
        entries: list[DownloadEntry],
        one_off_proxy: str | None = None,
        on_progress: Callable | None = None,
    ) -> None:
        """Download entries one at a time (concurrency = 1)."""
        for entry in entries:
            if on_progress and entry.id is not None:
                self.register_progress_callback(entry.id, on_progress)
            await self.start_download(entry, one_off_proxy=one_off_proxy)
            if entry.id is not None:
                await self.wait_until_finished(entry.id)

