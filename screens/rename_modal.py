from textual.screen import ModalScreen
from textual.containers import Container, Horizontal
from textual.widgets import Label, Button, Input

class RenameModal(ModalScreen):
    CSS = """
    #dialog {
        width: 80;
        height: auto;
        padding: 1;
        border: solid $primary;
        background: $surface;
    }
    """

    def __init__(self, current_filename: str, callback):
        super().__init__()
        self.current_filename = current_filename
        self.callback = callback

    def compose(self):
        yield Container(
            Label("Enter new filename:"),
            Input(value=self.current_filename, id="new_name"),
            Horizontal(Button("OK", id="ok"), Button("Cancel", id="cancel")),
            id="dialog",
        )

    async def on_mount(self):
        self.query_one("#new_name", Input).focus()

    async def on_button_pressed(self, event):
        if event.button.id == "ok":
            new_name = self.query_one("#new_name", Input).value.strip()
            await self.callback(new_name if new_name else None)
        else:
            await self.callback(None)
        self.dismiss()