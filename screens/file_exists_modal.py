from textual.screen import ModalScreen
from textual.containers import Container, Horizontal
from textual.widgets import Label, Button

class FileExistsModal(ModalScreen):
    CSS = """
    #dialog {
        width: 80;
        height: auto;
        padding: 1;
        border: solid $primary;
        background: $surface;
    }
    """

    def __init__(self, filename: str, folder: str, callback):
        super().__init__()
        self.filename = filename
        self.folder = folder
        self.callback = callback

    def compose(self):
        yield Container(
            Label(f"File '{self.filename}' already exists in {self.folder}."),
            Label("Choose action:"),
            Horizontal(
                Button("Rename Manually", id="rename", variant="primary"),
                Button("Auto‑Rename (append number)", id="auto", variant="default"),
                Button("Replace", id="replace", variant="warning"),
                Button("Cancel", id="cancel"),
            ),
            id="dialog",
        )

    async def on_button_pressed(self, event):
        await self.callback(event.button.id)
        self.dismiss()