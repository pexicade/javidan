from textual.screen import ModalScreen
from textual.containers import Container, Horizontal
from textual.widgets import Label, Button, Input

class ProxyUrlModal(ModalScreen):
    CSS = """
    #dialog {
        width: 80;
        height: auto;
        padding: 1;
        border: solid $primary;
        background: $surface;
    }
    """

    def __init__(self, current_proxy: str, callback):
        super().__init__()
        self.current_proxy = current_proxy
        self.callback = callback

    def compose(self):
        yield Container(
            Label("Enter proxy URL (e.g., http://proxy:8080):"),
            Input(value=self.current_proxy, placeholder="http://...", id="proxy_url"),
            Horizontal(Button("OK", id="ok", variant="primary"), Button("Cancel", id="cancel")),
            id="dialog",
        )

    async def on_mount(self):
        self.query_one("#proxy_url", Input).focus()

    async def on_button_pressed(self, event):
        if event.button.id == "ok":
            new_proxy = self.query_one("#proxy_url", Input).value.strip()
            await self.callback(new_proxy or None)
        else:
            await self.callback(None)
        self.dismiss()