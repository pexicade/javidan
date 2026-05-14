from pathlib import Path

from textual.screen import ModalScreen
from textual.containers import Container, Horizontal
from textual.widgets import Label, Button, Switch, Input, Static

from screens import FolderModal, ProxyUrlModal


class SettingsScreen(ModalScreen):
    CSS = """
    #settings_dialog {
        width: 80;
        height: auto;
        min-height: 20;
        padding: 1;
        border: solid $primary;
        background: $surface;
    }
    #settings_dialog Horizontal {
        align: center middle;
        margin: 1 0;
    }
    #settings_dialog Button {
        margin: 0 1;
    }
    #settings_dialog Switch {
        margin: 1 0;
    }
    .label_value {
        margin: 0 0 0 2;
    }
    """

    def compose(self):
        s = self.app.settings
        yield Container(
            Label("Settings", id="title"),
            Static(f"Max connections: {s.get('max_connections')}", id="max_conn_label", classes="label_value"),
            Horizontal(Button("-", id="dec_conn"), Button("+", id="inc_conn")),
            Static(f"Default download folder: {s.get('default_download_dir')}", id="folder_label", classes="label_value"),
            Button("Change folder", id="change_folder", variant="default"),
            Static(f"Retry count: {s.get('retry_count')}", id="retry_label", classes="label_value"),
            Horizontal(Button("-", id="dec_retry"), Button("+", id="inc_retry")),
            Label("Use proxy:"),
            Switch(value=s.get("use_proxy"), id="proxy_switch"),
            Static(f"Proxy URL: {s.get('proxy_url') or 'None'}", id="proxy_url_label", classes="label_value"),
            Button("Change proxy URL", id="change_proxy", variant="default"),
            Label("Enable notifications:"),
            Switch(value=s.get("enable_notifications", True), id="notif_switch"),
            Button("Save & Close", variant="primary", id="close"),
            id="settings_dialog",
        )

    async def on_button_pressed(self, event):
        s = self.app.settings
        if event.button.id == "dec_conn":
            val = max(1, s.get("max_connections") - 1)
            s.set("max_connections", val)
            self.query_one("#max_conn_label", Static).update(f"Max connections: {val}")
        elif event.button.id == "inc_conn":
            val = min(16, s.get("max_connections") + 1)
            s.set("max_connections", val)
            self.query_one("#max_conn_label", Static).update(f"Max connections: {val}")
        elif event.button.id == "dec_retry":
            val = max(1, s.get("retry_count") - 1)
            s.set("retry_count", val)
            self.query_one("#retry_label", Static).update(f"Retry count: {val}")
        elif event.button.id == "inc_retry":
            val = min(10, s.get("retry_count") + 1)
            s.set("retry_count", val)
            self.query_one("#retry_label", Static).update(f"Retry count: {val}")
        elif event.button.id == "change_folder":
            await self._change_folder()
        elif event.button.id == "change_proxy":
            await self._change_proxy()
        elif event.button.id == "close":
            self.dismiss()

    async def _change_folder(self):
        result = None
        async def on_choice(path):
            nonlocal result
            result = path

        worker = self.run_worker(
            self.app.push_screen_wait(FolderModal(on_choice)),
            exclusive=True
        )
        await worker.wait()
        if result:
            path = Path(result)
            if path.exists() and path.is_dir():
                self.app.settings.set("default_download_dir", str(path))
                self.query_one("#folder_label", Static).update(f"Default download folder: {path}")
                self.app.notify(f"Folder changed to {path}", severity="information")
            else:
                self.app.notify("Invalid folder path.", severity="error")

    async def _change_proxy(self):
        current = self.app.settings.get("proxy_url") or ""
        result = None
        async def on_choice(proxy):
            nonlocal result
            result = proxy

        worker = self.run_worker(
            self.app.push_screen_wait(ProxyUrlModal(current, on_choice)),
            exclusive=True
        )
        await worker.wait()
        if result is not None:
            self.app.settings.set("proxy_url", result)
            self.query_one("#proxy_url_label", Static).update(f"Proxy URL: {result or 'None'}")
            self.app.notify("Proxy URL updated.", severity="information")

    async def on_switch_changed(self, event):
        s = self.app.settings
        if event.switch.id == "proxy_switch":
            s.set("use_proxy", event.value)
            self.app._setup_http_client()
        elif event.switch.id == "notif_switch":
            s.set("enable_notifications", event.value)