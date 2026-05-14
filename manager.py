import asyncio
import shutil
import inspect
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

# Silence httpx logs (they break the TUI)
logging.getLogger("httpx").setLevel(logging.WARNING)

logger = logging.getLogger("download_manager")


class DownloadManager:
    def __init__(
        self, storage: SQLiteStorage, settings: Settings, http_client: httpx.AsyncClient
    ):
        self.storage = storage
        self.settings = settings
        self.client = http_client
        self.active_tasks: dict[int, asyncio.Task] = {}
        self.pause_events: dict[int, asyncio.Event] = {}
        self.progress_callbacks: dict[int, Callable] = {}
        self.has_printed = False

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

        return inner

    async def start_download(
        self, entry: DownloadEntry, proxy_override: str | None = None
    ) -> None:
        if entry.id is None:
            logger.error("Cannot start download without a valid ID (not saved yet)")
            return
        if entry.id in self.active_tasks:
            return

        # Create a custom client if proxy_override is provided, otherwise use the main client
        if proxy_override:
            client = httpx.AsyncClient(
                proxy=proxy_override, timeout=30.0, follow_redirects=True
            )
        else:
            client = self.client

        await self._append_log(entry.id, "starting download")

        try:
            self.pause_events[entry.id] = asyncio.Event()
            self.pause_events[entry.id].set()
            task = asyncio.create_task(self._run_download(entry, client))
            await self._append_log(entry.id, "created task")
            self.active_tasks[entry.id] = task
            callback = self._done_callback(entry.id)
            task.add_done_callback(callback)
            # Schedule client cleanup when done (only for custom client)
            if proxy_override:
                task.add_done_callback(lambda _: asyncio.create_task(client.aclose()))
        except Exception:
            logger.error("Unexpected error in start_download: ", exc_info=True)

    async def pause_download(self, entry_id: int) -> None:
        """Pause a running download."""
        if entry_id in self.pause_events:
            self.pause_events[entry_id].clear()
            await self._append_log(entry_id, "Download paused by user")
            entries = await asyncio.to_thread(self.storage.get_all_downloads)
            entry = next((e for e in entries if e.id == entry_id), None)
            if entry:
                entry.status = DownloadStatus.PAUSED
                await self._update_entry(entry)

    async def resume_download(
        self, entry_id: int, proxy_override: str | None = None, callback=None
    ) -> None:

        async def update(
            entry: DownloadEntry, kind: Literal["failed", "paused"], proxy_override=None
        ):
            entry.status = DownloadStatus.PENDING
            if callback:
                self.register_progress_callback(entry.id, callback)
            await self._update_entry(entry)
            if kind == "paused":
                await self.start_download(entry, proxy_override)
            elif kind == "failed":
                await self.resume_failed(entry.id, proxy_override, entry)
            else:
                raise ValueError(f"Wrong 'kind': {kind} for update in resume_download")

        """Resume a paused or failed download."""
        logger.info(f"resuming {entry_id = }, {proxy_override = }")
        if entry_id in self.active_tasks and entry_id in self.pause_events:
            # It's already running but paused – just clear the event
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
            # Not running – reload and start fresh
            entries = await asyncio.to_thread(self.storage.get_all_downloads)
            entry = next((e for e in entries if e.id == entry_id), None)
            logger.info(f"Found entry: {entry = }")

            if entry:
                if entry.status == DownloadStatus.PAUSED:
                    await update(entry, "paused", proxy_override)
                    # entry.status = DownloadStatus.PENDING
                    # await self._update_entry(entry)
                    # await self.start_download(entry, proxy_override)
                elif entry.status == DownloadStatus.FAILED:
                    await update(entry, "failed", proxy_override)
                    # entry.status = DownloadStatus.PENDING
                    # await self._update_entry(entry)
                    # await self.resume_failed(entry.id, proxy_override, entry)
                else:
                    await self._append_log(
                        entry_id,
                        f"Tried to resume the download but the status is neither paused not failed, actual status is {entry.status}",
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
            entry.status = DownloadStatus.RUNNING
            await self._update_entry(entry)
            if entry.id in self.progress_callbacks:
                callback = self.progress_callbacks[entry.id]
                if inspect.iscoroutinefunction(callback):
                    asyncio.create_task(callback(entry))
                else:
                    callback(entry)

            max_conn = self.settings.get("max_connections", 4)
            max_conn = int(max_conn) if max_conn is not None else 4
            semaphore = asyncio.Semaphore(max_conn)
            await self._append_log(entry.id, f"just before download_one, {max_conn}")

            async def download_one(chunk: ChunkInfo):
                await self._append_log(entry.id, "download one")
                try:
                    async with semaphore:
                        if chunk.completed:
                            return True
                        # Check pause signal before starting
                        if entry.id in self.pause_events:
                            await self._append_log(
                                entry.id,
                                f"entry is in pause events: {self.pause_events}",
                            )
                            await self.pause_events[entry.id].wait()

                        temp_dir = Path(entry.dest_folder) / f".dm_{entry.id}"
                        temp_dir.mkdir(parents=True, exist_ok=True)
                        part_path = temp_dir / f"chunk_{chunk.index}.part"
                        chunk_file = str(part_path)
                        await self._append_log(entry.id, f"{part_path = }")

                        async def progress_cb(idx, downloaded):
                            try:
                                chunk.downloaded = downloaded
                                entry.downloaded_bytes = sum(
                                    c.downloaded for c in entry.chunks if c.completed
                                )

                                if entry.id in self.progress_callbacks:
                                    if not self.has_printed:
                                        print(
                                            f"Entry id {entry.id} is progreess_callbacks"
                                        )
                                        self.has_printed = True
                                    callback = self.progress_callbacks[entry.id]
                                    if inspect.iscoroutinefunction(callback):
                                        asyncio.create_task(callback(entry))
                                    else:
                                        callback(entry)
                                else:
                                    if not self.has_printed:
                                        print(
                                            f"Entry id {entry.id} is NOT progreess_callbacks"
                                        )
                                        self.has_printed = True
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
                        )
                        if success:
                            chunk.completed = True
                            chunk.downloaded = chunk.length()
                            entry.downloaded_bytes = sum(
                                c.downloaded for c in entry.chunks if c.completed
                            )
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
                entry.status = DownloadStatus.COMPLETED
                logger.info(f"Download completed: {entry.filename}")
                await self._append_log(entry.id, "Download completed successfully")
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
        proxy_override: str | None = None,
        entry: DownloadEntry | None = None,
    ) -> None:
        logger.info(f"resume_failed  {entry_id = }, {proxy_override = }, {entry = }")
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
            await self.start_download(entry, proxy_override)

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
