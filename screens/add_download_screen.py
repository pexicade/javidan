import os
import asyncio
from pathlib import Path
import subprocess
from urllib.parse import unquote

from textual.screen import ModalScreen
from textual.containers import Container, Horizontal
from textual.widgets import Label, Button, Input

from models import DownloadEntry, DownloadStatus
from proxy_utils import get_windows_proxy
from screens import UrlExistsModal, FileExistsModal, RenameModal
import logging

logger = logging.getLogger("download_manager")


def decode_url_filename(filename: str) -> str:
    """
    Decode a URL-encoded filename.

    Example:
        >>> decode_url_filename("hello%20world.txt")
        'hello world.txt'
    """
    return unquote(filename)


def ensure_extension(name: str, url: str) -> str:
    """
    Append a file extension from the URL to the given name if the name has no extension.

    The extension is extracted from the last segment of the URL's path (after decoding).
    If the name already contains an extension (e.g., '.txt'), it is returned unchanged.

    Example:
        >>> ensure_extension("myfile", "https://example.com/archive/document.pdf")
        'myfile.pdf'
        >>> ensure_extension("myfile.txt", "https://example.com/archive/document.pdf")
        'myfile.txt'
    """
    # If name already has an extension, return it as is
    if os.path.splitext(name)[1]:
        return name

    # Extract basename from URL (ignore query parameters)
    basename = url.split("/")[-1].split("?")[0]
    # Decode the basename to handle any percent‑encoded characters
    decoded_basename = unquote(basename)
    # Get the extension including the leading dot (e.g., '.pdf')
    ext = os.path.splitext(decoded_basename)[1]

    return name + ext if ext else name


class AddDownloadScreen(ModalScreen):
    CSS = """
    #add_dialog {
        width: 80;
        height: auto;
        min-height: 20;
        padding: 1;
        border: solid $primary;
        background: $surface;
    }
    #add_dialog Input, #add_dialog Button {
        margin: 1;
        width: 100%;
    }
    #proxy_row {
        width: 100%;
        height: auto;
    }
    """

    def __init__(self, on_progress=None, **kwargs):
        super().__init__(**kwargs)
        self.on_progress = on_progress
        logger.info(f"AddDownloadScreen {on_progress = }")

    def compose(self):
        yield Container(
            Label("New Download", id="title"),
            Input(placeholder="URL (required)", id="url"),
            Input(
                placeholder="Destination folder (optional)",
                id="folder",
                value=self.app.settings.get("default_download_dir"),  # type: ignore
            ),
            Input(placeholder="Filename (optional)", id="fname"),
            Horizontal(
                Input(
                    placeholder="Proxy URL (optional, e.g., http://proxy:8080)",
                    id="proxy",
                    value="",
                ),
                Button("Detect System Proxy", id="detect_proxy", variant="default"),
                id="proxy_row",
            ),
            Horizontal(
                Button("Start Download", variant="primary", id="start"),
                Button("Cancel", variant="default", id="cancel"),
            ),
            id="add_dialog",
        )

    async def on_button_pressed(self, event):
        if event.button.id == "start":
            await self._start_download()
        elif event.button.id == "detect_proxy":
            self._detect_system_proxy()
        else:
            self.app.pop_screen()

    def _detect_system_proxy(self):
        enabled, proxy_url = get_windows_proxy()
        if enabled and proxy_url:
            self.query_one("#proxy", Input).value = proxy_url
            self.app.notify(f"Proxy detected: {proxy_url}", severity="information")
        else:
            self.app.notify("No system proxy found", severity="warning")

    async def _start_download(self):
        url = self.query_one("#url", Input).value.strip()
        if not url:
            self.query_one("#url", Input).placeholder = "URL required!"
            return

        folder = self.query_one("#folder", Input).value or str(
            Path.home() / "Downloads"
        )
        fname = self.query_one("#fname", Input).value.strip()

        if not fname:
            # No user name: derive from URL, then decode it
            derived = url.split("/")[-1].split("?")[0] or "untitled"
            fname = decode_url_filename(derived)
        else:
            # User provided a name: add extension from URL if missing
            fname = ensure_extension(fname, url)

        proxy = self.query_one("#proxy", Input).value.strip() or None

        # 1. Check if URL already downloaded
        existing = await asyncio.to_thread(self.app.storage.get_download_by_url, url)
        if existing and existing.status == DownloadStatus.COMPLETED:
            action = await self._prompt_url_exists(existing)
            if action == "open":
                subprocess.Popen(
                    f'explorer /select,"{Path(existing.dest_folder) / existing.filename}"'
                )
                self.dismiss()
                return
            elif action == "replace":
                await asyncio.to_thread(self.app.storage.delete_download, existing.id)
                file_path = Path(existing.dest_folder) / existing.filename
                if file_path.exists():
                    file_path.unlink()
            elif action == "cancel":
                self.dismiss()
                return

        # 2. Check filename collision
        final_fname, proceed = await self._resolve_filename_collision(folder, fname)
        if not proceed:
            self.dismiss()
            return

        # 3. Create download entry
        entry = DownloadEntry(
            url=url,
            dest_folder=folder,
            filename=final_fname,
            status=DownloadStatus.PENDING,
        )
        await asyncio.to_thread(self.app.storage.save_download, entry)

        if self.on_progress:
            logger.info(f"have on_progress, will register, {entry.id}")
            self.app.download_manager.register_progress_callback(
                entry.id, self.on_progress
            )

        await self.app.download_manager.start_download(entry, one_off_proxy=proxy)

        self.dismiss()
        await self.app.refresh_downloads()

    async def _prompt_url_exists(self, existing: DownloadEntry) -> str:
        existing_path = f"{existing.dest_folder}/{existing.filename}"
        result = None

        async def on_choice(choice):
            nonlocal result
            result = choice

        worker = self.run_worker(
            self.app.push_screen_wait(UrlExistsModal(existing_path, on_choice)),
            exclusive=True,
        )
        await worker.wait()
        return result

    async def _resolve_filename_collision(
        self, folder: str, filename: str
    ) -> tuple[str, bool]:
        target = Path(folder) / filename
        if not target.exists():
            return filename, True

        result = None

        async def on_choice(choice):
            nonlocal result
            result = choice

        worker = self.run_worker(
            self.app.push_screen_wait(FileExistsModal(filename, folder, on_choice)),
            exclusive=True,
        )
        await worker.wait()

        if result == "rename":
            new_name = await self._get_renamed_filename(filename)
            if new_name:
                return await self._resolve_filename_collision(folder, new_name)
            else:
                return filename, False
        elif result == "auto":
            new_name = self._get_unique_filename(folder, filename)
            return new_name, True
        elif result == "replace":
            target.unlink()
            return filename, True
        else:
            return filename, False

    async def _get_renamed_filename(self, current_name: str) -> str | None:
        new_name = None

        async def on_choice(name):
            nonlocal new_name
            new_name = name

        worker = self.run_worker(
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

