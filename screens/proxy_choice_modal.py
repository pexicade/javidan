# proxy_choice_modal.py
from textual.screen import ModalScreen
from textual.containers import Container, Horizontal
from textual.widgets import Label, Button, Input

from proxy_utils import get_windows_proxy


class ProxyChoiceModal(ModalScreen):
    CSS = """
        ProxyChoiceModal {
            align: center middle;
        }
        #dialog {
            width: 80;
            height: auto;
            padding: 1;
            border: solid $primary;
            background: $surface;
        }
        #dialog > Label {
            margin-bottom: 1;
        }
        #dialog > Input {
            margin: 1 0;
        }
        #dialog > Horizontal {
            align: center middle;
        }
        Button {
            margin: 0 1;
        }
    """

    def __init__(self, filename: str, callback):
        super().__init__()
        self.filename = filename
        self.callback = callback

    def compose(self):
        yield Container(
            Label(f"Resume download: {self.filename}"),
            Label("Proxy to use (leave empty for no proxy, or enter new proxy):"),
            Input(id="proxy", placeholder="http://proxy:8080"),
            Horizontal(
                Button("Use Current System Proxy", id="system", variant="primary"),
                Button("No Proxy", id="none", variant="default"),
                Button("Use Entered", id="entered", variant="warning"),
                Button("Cancel", id="cancel"),
            ),
            id="dialog",
        )

    async def on_mount(self):
        self.query_one("#proxy", Input).focus()

    async def on_button_pressed(self, event):
        proxy = None
        if event.button.id == "system":
            enabled, sys_proxy = get_windows_proxy()
            proxy = sys_proxy if enabled else None
        elif event.button.id == "entered":
            proxy = self.query_one("#proxy", Input).value.strip() or None
        elif event.button.id == "none":
            proxy = None
        else:
            self.dismiss(None)
            return

        # Execute the callback with the proxy result before dismissing
        await self.callback(proxy)
        self.dismiss(proxy)
