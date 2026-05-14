from textual.screen import ModalScreen
from textual.containers import Container, Horizontal
from textual.widgets import Label, Button, Input

class FolderModal(ModalScreen):
    CSS = """
    #dialog {
        width: 80;
        height: auto;
        padding: 1;
        border: solid $primary;
        background: $surface;
    }
    """

    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def compose(self):
        yield Container(
            Label("Enter new download folder path:"),
            Input(placeholder="C:\\Users\\...\\Downloads", id="folder_path"),
            Horizontal(Button("OK", id="ok", variant="primary"), Button("Cancel", id="cancel")),
            id="dialog",
        )

    async def on_mount(self):
        self.query_one("#folder_path", Input).focus()

    async def on_button_pressed(self, event):
        if event.button.id == "ok":
            new_path = self.query_one("#folder_path", Input).value.strip()
            await self.callback(new_path if new_path else None)
        else:
            await self.callback(None)
        self.dismiss()