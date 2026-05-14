# Add these imports at the top if not already present
import pyperclip
from textual.widgets import RichLog
from textual.containers import Container, Horizontal
from textual.screen import ModalScreen
from textual.widgets import Button, Label


class DetailScreen(ModalScreen):
    """Screen to show detailed information about a download, including stored logs."""

    CSS = """
    #detail_dialog {
        width: 100%;
        height: 100%;
        padding: 1;
        border: solid $primary;
        background: $surface;
    }
    #detail_title {
        text-style: bold;
        color: $primary;
        padding-bottom: 1;
    }
    #detail_content {
        height: 75%;
        overflow-y: auto;
        border: solid $panel;
        padding: 1;
    }
    Horizontal {
        height: 25%;
        margin-top: 1;
        align: center middle;
    }
    Button {
        margin: 0 1;
    }
    """

    def __init__(self, entry):
        super().__init__()
        self.entry = entry

    def compose(self):
        yield Container(
            Label(f"Download Details - ID: {self.entry.id}", id="detail_title"),
            RichLog(id="detail_content", markup=True, wrap=True, highlight=True),
            Horizontal(
                Button("Copy All", variant="primary", id="copy_all"),
                Button("Close", variant="default", id="close_detail"),
            ),
            id="detail_dialog",
        )

    async def on_mount(self):
        log = self.query_one("#detail_content", RichLog)

        # Metadata
        log.write(f"[bold cyan]URL:[/bold cyan] {self.entry.url}")
        log.write(f"[bold cyan]Destination:[/bold cyan] {self.entry.dest_folder}")
        log.write(f"[bold cyan]Filename:[/bold cyan] {self.entry.filename}")
        log.write(f"[bold cyan]Total Size:[/bold cyan] {self.entry.total_size:,} bytes")
        log.write(
            f"[bold cyan]Downloaded:[/bold cyan] {self.entry.downloaded_bytes:,} bytes"
        )
        if self.entry.total_size > 0:
            percent = (self.entry.downloaded_bytes / self.entry.total_size) * 100
            log.write(f"[bold cyan]Progress:[/bold cyan] {percent:.1f}%")
        log.write(f"[bold cyan]Status:[/bold cyan] {self.entry.status.value}")
        log.write(
            f"[bold cyan]Created:[/bold cyan] {self.entry.created_at.strftime('%Y-%m-%d %H:%M:%S')}"
        )
        log.write(f"[bold cyan]Chunks:[/bold cyan] {len(self.entry.chunks)}")
        completed_chunks = sum(1 for ch in self.entry.chunks if ch.completed)
        log.write(
            f"[bold cyan]Completed Chunks:[/bold cyan] {completed_chunks}/{len(self.entry.chunks)}"
        )

        # Error traceback if any
        if self.entry.error_message:
            log.write("")
            log.write("[bold red]--- ERROR TRACEBACK ---[/bold red]")
            log.write(self.entry.error_message)
        else:
            log.write("")
            log.write("[green]✓ No errors recorded for this download[/green]")

        # Stored logs
        if self.entry.log_entries:
            log.write("")
            log.write("[bold cyan]--- DOWNLOAD LOGS ---[/bold cyan]")
            for line in self.entry.log_entries:
                log.write(line)
        else:
            log.write("")
            log.write("[dim]No additional logs[/dim]")

    async def on_button_pressed(self, event):
        if event.button.id == "copy_all":
            # Build plain text from the entry
            lines = []
            lines.append(f"URL: {self.entry.url}")
            lines.append(f"Destination: {self.entry.dest_folder}")
            lines.append(f"Filename: {self.entry.filename}")
            lines.append(f"Total Size: {self.entry.total_size} bytes")
            lines.append(f"Downloaded: {self.entry.downloaded_bytes} bytes")
            lines.append(f"Status: {self.entry.status.value}")
            lines.append(f"Created: {self.entry.created_at}")
            if self.entry.error_message:
                lines.append(f"\nERROR TRACEBACK:\n{self.entry.error_message}")
            if self.entry.log_entries:
                lines.append("\nDOWNLOAD LOGS:")
                lines.extend(self.entry.log_entries)
            pyperclip.copy("\n".join(lines))
            self.app.notify("Copied to clipboard!", severity="information")
        elif event.button.id == "close_detail":
            self.dismiss()
