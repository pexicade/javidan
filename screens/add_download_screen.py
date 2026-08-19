import asyncio
from pathlib import Path

from textual.screen import ModalScreen
from textual.containers import Container, Horizontal
from textual.widgets import Label, Button, Input

from download_helpers import derive_default_filename, ensure_extension
from proxy_utils import get_windows_proxy
from screens.download_flow import DownloadEntryFlow
import logging

logger = logging.getLogger("download_manager")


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
        proxy = self.query_one("#proxy", Input).value.strip() or None

        flow = DownloadEntryFlow(self, on_progress=self.on_progress)
        entry = await flow.prepare_entry(url, folder, filename=fname or None)
        if not entry:
            self.dismiss()
            return

        await flow.start_entry(entry, proxy)
        self.dismiss()
        await self.app.refresh_downloads()
