from textual.screen import ModalScreen
from textual.containers import Container, Horizontal
from textual.widgets import Label, Button

class ConfirmDeleteModal(ModalScreen):
    CSS = """
    #dialog {
        width: 80;
        height: auto;
        padding: 1;
        border: solid $primary;
        background: $surface;
    }
    """

    def __init__(self, filename: str, callback):
        super().__init__()
        self.filename = filename
        self.callback = callback

    def compose(self):
        yield Container(
            Label(f"Delete '{self.filename}'? Also delete the file and temp chunks?"),
            Horizontal(
                Button("Yes, delete everything", variant="error", id="yes_all"),
                Button("Yes, keep file", variant="warning", id="yes_keep"),
                Button("Cancel", id="cancel"),
            ),
            id="dialog",
        )

    async def on_button_pressed(self, event):
        if event.button.id == "yes_all":
            await self.callback("yes_all")
        elif event.button.id == "yes_keep":
            await self.callback("yes_keep")
        else:
            await self.callback(None)
        self.dismiss()