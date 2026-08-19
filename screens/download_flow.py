import asyncio
import os
import subprocess
from pathlib import Path

from models import DownloadEntry, DownloadStatus
from download_helpers import derive_default_filename, ensure_extension
from screens import UrlExistsModal, FileExistsModal, RenameModal


class DownloadEntryFlow:
    """Shared prepare/save logic for single and bulk download screens."""

    def __init__(self, host, on_progress=None):
        self.host = host
        self.app = host.app
        self.on_progress = on_progress

    async def prepare_entry(
        self,
        url: str,
        folder: str,
        filename: str | None = None,
        *,
        skip_on_user_cancel: bool = False,
    ) -> DownloadEntry | None:
        fname = filename.strip() if filename else derive_default_filename(url)
        if filename:
            fname = ensure_extension(fname, url)

        existing = await asyncio.to_thread(self.app.storage.get_download_by_url, url)
        if existing and existing.status == DownloadStatus.COMPLETED:
            action = await self._prompt_url_exists(existing)
            if action == "open":
                subprocess.Popen(
                    f'explorer /select,"{Path(existing.dest_folder) / existing.filename}"'
                )
                return None
            if action == "replace":
                await asyncio.to_thread(self.app.storage.delete_download, existing.id)
                file_path = Path(existing.dest_folder) / existing.filename
                if file_path.exists():
                    file_path.unlink()
            elif action == "cancel":
                if skip_on_user_cancel:
                    return None
                return None

        final_fname, proceed = await self._resolve_filename_collision(
            folder, fname, skip_on_user_cancel=skip_on_user_cancel
        )
        if not proceed:
            return None

        entry = DownloadEntry(
            url=url,
            dest_folder=folder,
            filename=final_fname,
            status=DownloadStatus.PENDING,
        )
        await asyncio.to_thread(self.app.storage.save_download, entry)
        return entry

    async def start_entry(self, entry: DownloadEntry, proxy: str | None) -> None:
        if self.on_progress and entry.id is not None:
            self.app.download_manager.register_progress_callback(
                entry.id, self.on_progress
            )
        await self.app.download_manager.start_download(entry, one_off_proxy=proxy)

    async def _prompt_url_exists(self, existing: DownloadEntry) -> str:
        existing_path = f"{existing.dest_folder}/{existing.filename}"
        result = None

        async def on_choice(choice):
            nonlocal result
            result = choice

        worker = self.host.run_worker(
            self.app.push_screen_wait(UrlExistsModal(existing_path, on_choice)),
            exclusive=True,
        )
        await worker.wait()
        return result

    async def _resolve_filename_collision(
        self,
        folder: str,
        filename: str,
        *,
        skip_on_user_cancel: bool = False,
    ) -> tuple[str, bool]:
        target = Path(folder) / filename
        if not target.exists():
            return filename, True

        result = None

        async def on_choice(choice):
            nonlocal result
            result = choice

        worker = self.host.run_worker(
            self.app.push_screen_wait(FileExistsModal(filename, folder, on_choice)),
            exclusive=True,
        )
        await worker.wait()

        if result == "rename":
            new_name = await self._get_renamed_filename(filename)
            if new_name:
                return await self._resolve_filename_collision(
                    folder, new_name, skip_on_user_cancel=skip_on_user_cancel
                )
            return filename, False
        if result == "auto":
            return self._get_unique_filename(folder, filename), True
        if result == "replace":
            target.unlink()
            return filename, True
        return filename, False

    async def _get_renamed_filename(self, current_name: str) -> str | None:
        new_name = None

        async def on_choice(name):
            nonlocal new_name
            new_name = name

        worker = self.host.run_worker(
            self.app.push_screen_wait(RenameModal(current_name, on_choice)),
            exclusive=True,
        )
        await worker.wait()
        return new_name

    def _get_unique_filename(self, folder: str, base_name: str) -> str:
        name, ext = os.path.splitext(base_name)
        counter = 1
        new_name = base_name
        while (Path(folder) / new_name).exists():
            new_name = f"{name} ({counter}){ext}"
            counter += 1
        return new_name
