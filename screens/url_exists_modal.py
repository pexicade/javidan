from textual.screen import ModalScreen
from textual.containers import Container, Horizontal
from textual.widgets import Label, Button


class UrlExistsModal(ModalScreen):
    CSS = """
    #dialog {
        width: 80;
        height: auto;
        padding: 1;
        border: solid $primary;
        background: $surface;
    }
    """

    def __init__(self, existing_path: str, callback):
        super().__init__()
        self.existing_path = existing_path
        self.callback = callback

    def compose(self):
        yield Container(
            Label(f"This URL was already downloaded to:\n{self.existing_path}"),
            Label("What would you like to do?"),
            Horizontal(
                Button("Open Location", id="open", variant="primary"),
                Button("Download Again & Replace", id="replace", variant="warning"),
                Button("Download as New File", id="new", variant="default"),
                Button("Cancel", id="cancel"),
            ),
            id="dialog",
        )

    async def on_button_pressed(self, event):
        await self.callback(event.button.id)
        self.dismiss()
