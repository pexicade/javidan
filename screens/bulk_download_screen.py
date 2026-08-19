import asyncio
from pathlib import Path

from textual.screen import ModalScreen
from textual.containers import Container, Horizontal
from textual.widgets import Label, Button, Input, TextArea

from download_helpers import split_bulk_urls
from proxy_utils import get_windows_proxy
from screens.download_flow import DownloadEntryFlow
import logging

logger = logging.getLogger("download_manager")


class BulkDownloadScreen(ModalScreen):
    CSS = """
    #bulk_dialog {
        width: 80;
        height: auto;
        min-height: 24;
        padding: 1;
        border: solid $primary;
        background: $surface;
    }
    #bulk_dialog Input, #bulk_dialog Button {
        margin: 1;
        width: 100%;
    }
    #urls {
        height: 12;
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

    def compose(self):
        yield Container(
            Label("Bulk Download", id="title"),
            Label("One URL per line:"),
            TextArea(id="urls"),
            Input(
                placeholder="Destination folder (optional)",
                id="folder",
                value=self.app.settings.get("default_download_dir"),  # type: ignore
            ),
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
                Button("Start Downloads", variant="primary", id="start"),
                Button("Cancel", variant="default", id="cancel"),
            ),
            id="bulk_dialog",
        )

    async def on_button_pressed(self, event):
        if event.button.id == "start":
            await self._start_bulk_downloads()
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

    async def _start_bulk_downloads(self):
        raw_text = self.query_one("#urls", TextArea).text
        valid_urls, invalid_lines = split_bulk_urls(raw_text)

        if invalid_lines:
            preview = ", ".join(invalid_lines[:3])
            extra = f" (+{len(invalid_lines) - 3} more)" if len(invalid_lines) > 3 else ""
            self.app.notify(
                f"Invalid URL(s): {preview}{extra}",
                severity="error",
                timeout=6,
            )

        if not valid_urls:
            if not invalid_lines:
                self.app.notify("Enter at least one valid URL", severity="warning")
            return

        folder = self.query_one("#folder", Input).value or str(
            Path.home() / "Downloads"
        )
        proxy = self.query_one("#proxy", Input).value.strip() or None
        flow = DownloadEntryFlow(self, on_progress=self.on_progress)

        entries = []
        for url in valid_urls:
            entry = await flow.prepare_entry(
                url, folder, filename=None, skip_on_user_cancel=True
            )
            if entry:
                entries.append(entry)

        if not entries:
            self.app.notify("No downloads were queued", severity="warning")
            return

        self.dismiss()
        await self.app.refresh_downloads()
        self.app.notify(
            f"Queued {len(entries)} download(s)",
            severity="information",
        )
        asyncio.create_task(
            self.app.download_manager.run_sequential_queue(
                entries, one_off_proxy=proxy, on_progress=self.on_progress
            )
        )
