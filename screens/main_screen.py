import asyncio
from dataclasses import replace
from textual.screen import Screen
from textual.widgets import DataTable, Header, Footer
from textual import events
import aiofiles

from models import DownloadEntry, DownloadStatus
from screens import (
    AddDownloadScreen,
    BulkDownloadScreen,
    DetailScreen,
    ProxyChoiceModal,
    ConfirmDeleteModal,
)
import logging

logger = logging.getLogger("download_manager")


class DownloadTable(DataTable):
    pass


class MainScreen(Screen):
    BINDINGS = [
        ("a", "add_download", "Add Download"),
        ("b", "bulk_download", "Bulk Download"),
        ("d", "delete_entry", "Delete Entry"),
        ("p", "pause_download", "Pause Download"),
        ("r", "resume_failed", "Resume Failed"),
        ("R", "resume_last_failed", "Resume Last Failed"),
        ("s", "open_settings", "Settings"),
        ("l", "show_details", "Show Details"),
        ("q", "quit", "Quit"),
    ]

    def __init__(self):
        super().__init__()
        self.row_keys: dict[int, str] = {}  # Maps entry.id -> row_key
        self._pending_updates: dict[int, DownloadEntry] = {}
        self._update_task: asyncio.Task | None = None
        self.log_file = "main_screen.logs"

    async def write(self, contents: str) -> None:
        async with aiofiles.open(self.log_file, "a", encoding="utf-8") as f:
            await f.write(f"{contents}\n")

    def compose(self):
        yield Header()
        yield DownloadTable()
        yield Footer()

    def _make_progress_callback(self):
        """Return an async callback that schedules a throttled update."""

        async def callback(entry: DownloadEntry):
            # Schedule update, don't update immediately
            await self.write(f"callback {entry.id = }")
            self._pending_updates[entry.id] = self._snapshot_entry(entry)
            await self.write(f"{self._update_task = }")
            if self._update_task is None or self._update_task.done():
                await self.write("None or done")
                self._update_task = asyncio.create_task(self._throttled_update())

        return callback

    def _snapshot_entry(self, entry: DownloadEntry) -> DownloadEntry:
        return replace(
            entry,
            chunks=list(entry.chunks),
            log_entries=list(entry.log_entries),
        )

    async def _throttled_update(self):
        """Update rows at most every 0.5 seconds (2 FPS)."""
        await asyncio.sleep(0.5)
        to_update = self._pending_updates.copy()
        self._pending_updates.clear()
        await self.write(f"{self.row_keys = }")
        for entry in to_update.values():
            await self.write(f"throttled: {entry.id = }")
            if entry.id in self.row_keys:
                await self._update_row(entry)

    async def on_mount(self):
        self.table = self.query_one(DownloadTable)
        (
            self.id_key,
            self.filename_key,
            self.status_key,
            self.progress_key,
            self.size_key,
            self.url_key,
        ) = self.table.add_columns(
            ("ID", "ID"),
            ("Filename", "Filename"),
            ("Status", "Status"),
            ("Progress", "Progress"),
            ("Size", "Size"),
            ("URL", "URL"),
        )
        await self.refresh_downloads()
        self.table.focus()

    async def refresh_downloads(self):
        """Load all downloads and populate the table from scratch."""
        entries = await asyncio.to_thread(self.app.storage.get_all_downloads)  # type: ignore
        self.table.clear()
        self.row_keys.clear()
        for e in entries:
            await self._add_row(e)

    async def _add_row(self, entry: DownloadEntry):
        """Add a single row with a proper string key."""
        row_key = f"row_{entry.id}"
        self.row_keys[entry.id] = row_key

        if entry.total_size > 0:
            percent = (entry.downloaded_bytes / entry.total_size) * 100
            progress = f"{percent:.1f}% ({entry.downloaded_bytes}/{entry.total_size})"
        else:
            progress = "Unknown"

        self.table.add_row(
            str(entry.id),
            entry.filename[:50],
            entry.status.value,
            progress,
            f"{entry.total_size:,}" if entry.total_size else "Unknown",
            entry.url[:50],
            key=row_key,  # Use string key, not integer
        )

    async def _update_row(self, entry: DownloadEntry):
        """Update an existing row using its stored string key."""
        row_key = self.row_keys.get(entry.id)
        await self.write(f"##_update_row, {entry.id = }, {row_key = }")
        if not row_key:
            return  # Row not found

        if entry.total_size > 0:
            percent = (entry.downloaded_bytes / entry.total_size) * 100
            progress = f"{percent:.1f}% ({entry.downloaded_bytes}/{entry.total_size})"
        else:
            progress = "Unknown"

        try:
            await self.write("\t##_update_row updating cells")
            self.table.update_cell(row_key, self.filename_key, entry.filename[:50])
            await self.write("\t##_update_row A")
            self.table.update_cell(row_key, self.status_key, entry.status.value)
            await self.write("\t##_update_row B")
            self.table.update_cell(row_key, self.progress_key, progress)
            await self.write("\t##_update_row C")
            self.table.update_cell(
                row_key,
                self.size_key,
                f"{entry.total_size:,}" if entry.total_size else "Unknown",
            )
            await self.write("\t##_update_row D")
            self.table.update_cell(row_key, self.url_key, entry.url[:50])
            await self.write("\t##_update_row cells updated")
        except Exception as e:
            # If update fails, refresh the whole table
            logger.warning(
                f"Failed to update row for entry {entry.id}, refreshing table: {e}"
            )
            await self.refresh_downloads()

    async def action_add_download(self):
        add_screen = AddDownloadScreen(on_progress=self._make_progress_callback())
        await self.app.push_screen(add_screen)  # type: ignore

    async def action_bulk_download(self):
        bulk_screen = BulkDownloadScreen(on_progress=self._make_progress_callback())
        await self.app.push_screen(bulk_screen)  # type: ignore

    async def action_delete_entry(self):
        row = self.table.cursor_row
        if row is None:
            return
        entry_id = int(self.table.get_row_at(row)[0])
        entries = await asyncio.to_thread(self.app.storage.get_all_downloads)  # type: ignore
        entry = next((e for e in entries if e.id == entry_id), None)
        if not entry:
            return

        async def on_delete_choice(choice):
            if choice == "yes_all":
                await self.app.download_manager.delete_download_completely(  # type: ignore
                    entry_id, delete_file=True
                )
            elif choice == "yes_keep":
                await self.app.download_manager.delete_download_completely(  # type: ignore
                    entry_id, delete_file=False
                )
            await self.refresh_downloads()

        await self.app.push_screen(ConfirmDeleteModal(entry.filename, on_delete_choice))  # type: ignore

    async def action_pause_download(self):
        row = self.table.cursor_row
        if row is None:
            return
        entry_id = int(self.table.get_row_at(row)[0])
        entries = await asyncio.to_thread(self.app.storage.get_all_downloads)  # type: ignore
        entry = next((e for e in entries if e.id == entry_id), None)
        if entry and entry.status in (DownloadStatus.RUNNING, DownloadStatus.PENDING):
            await self.app.download_manager.pause_download(entry_id)  # type: ignore
            refreshed_entries = await asyncio.to_thread(self.app.storage.get_all_downloads)  # type: ignore
            refreshed_entry = next((e for e in refreshed_entries if e.id == entry_id), None)
            if refreshed_entry:
                await self._update_row(refreshed_entry)

    async def action_resume_failed(self):
        row = self.table.cursor_row
        if row is None:
            return
        entry_id = int(self.table.get_row_at(row)[0])
        entries = await asyncio.to_thread(self.app.storage.get_all_downloads)  # type: ignore
        entry = next((e for e in entries if e.id == entry_id), None)
        if not entry:
            return

        async def on_proxy_selected(proxy):
            callback = self._make_progress_callback()
            if proxy is None:
                await self.app.download_manager.resume_download(  # type: ignore
                    entry_id, callback=callback
                )
            else:
                await self.app.download_manager.resume_download(  # type: ignore
                    entry_id, one_off_proxy=proxy, callback=callback
                )

        await self.app.push_screen(ProxyChoiceModal(entry.filename, on_proxy_selected))  # type: ignore

    async def action_resume_last_failed(self):
        await self.app.download_manager.resume_last_failed()  # type: ignore

    async def action_open_settings(self):
        from screens import SettingsScreen

        await self.app.push_screen(SettingsScreen())  # type: ignore

    async def action_show_details(self):
        row = self.table.cursor_row
        if row is None:
            return
        entry_id = int(self.table.get_row_at(row)[0])
        entries = await asyncio.to_thread(self.app.storage.get_all_downloads)  # type: ignore
        entry = next((e for e in entries if e.id == entry_id), None)
        if entry:
            await self.app.push_screen(DetailScreen(entry))  # type: ignore

    async def key(self, event: events.Key):
        if event.key == "r":
            await self.action_resume_failed()
        elif event.key == "R":
            await self.action_resume_last_failed()
        elif event.key == "l":
            await self.action_show_details()
        elif event.key == "delete":
            await self.action_delete_entry()

    async def on_screen_resume(self):
        await self.refresh_downloads()
        self.table.focus()
