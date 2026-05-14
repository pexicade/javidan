from textual.screen import ModalScreen
from textual.containers import Container, Horizontal
from textual.widgets import Label, Button


class ProxyPromptModal(ModalScreen):
    CSS = """
    #dialog {
        width: 80;
        height: auto;
        padding: 1;
        border: solid $primary;
        background: $surface;
    }
    """

    def __init__(self, proxy_url: str, callback):
        super().__init__()
        self.proxy_url = proxy_url
        self.callback = callback

    def compose(self):
        yield Container(
            Label("System proxy detected. Use it?"),
            Horizontal(Button("Yes", id="yes"), Button("No", id="no")),
            id="dialog",
        )

    async def on_button_pressed(self, event):
        if event.button.id == "yes":
            await self.callback(self.proxy_url)
        else:
            await self.callback(None)
        self.dismiss()
