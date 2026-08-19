from pathlib import Path

from textual.screen import ModalScreen
from textual.containers import Container, Horizontal
from textual.widgets import Label, Button, Switch, Input, Static

from screens import FolderModal
from proxy_utils import get_windows_proxy, normalize_proxy_url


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
    #proxy_url_input {
        width: 1fr;
    }
    #sys_proxy_section {
        margin: 1 0 0 2;
    }
    #session_proxy_label {
        margin: 1 0 0 2;
        color: $warning;
    }
    """

    def compose(self):
        s = self.app.settings
        enabled, sys_raw = get_windows_proxy()
        sys_url = normalize_proxy_url(sys_raw) if enabled and sys_raw else None

        session_proxy = self.app.download_manager.session_proxy
        yield Container(
            Label("Settings", id="title"),
            Static(f"Max connections: {s.get('max_connections')}", id="max_conn_label", classes="label_value"),
            Horizontal(Button("-", id="dec_conn"), Button("+", id="inc_conn")),
            Static(f"Default download folder: {s.get('default_download_dir')}", id="folder_label", classes="label_value"),
            Button("Change folder", id="change_folder", variant="default"),
            Static(f"Retry count: {s.get('retry_count')}", id="retry_label", classes="label_value"),
            Horizontal(Button("-", id="dec_retry"), Button("+", id="inc_retry")),
            Label("Proxy Default:"),
            Switch(value=s.get("proxy_default_enabled", False), id="proxy_switch"),
            Horizontal(
                Input(
                    value=s.get("proxy_default_url") or "",
                    placeholder="Proxy URL (e.g., http://proxy:8080)",
                    id="proxy_url_input",
                ),
                Button("Clear", id="clear_proxy", variant="default"),
            ),
            Static(f"System proxy: {sys_url or 'Not detected'}", id="sys_proxy_label", classes="label_value"),
            (Static(f"Session Override Active: {session_proxy}", id="session_proxy_label", classes="label_value") if session_proxy else Static("", id="session_proxy_label")),
            Label("Enable notifications:"),
            Switch(value=s.get("enable_notifications", True), id="notif_switch"),
            Button("Save & Close", variant="primary", id="close"),
            id="settings_dialog",
        )

    def on_mount(self) -> None:
        s = self.app.settings
        enabled = s.get("proxy_default_enabled", False)
        self.query_one("#proxy_url_input", Input).disabled = not enabled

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
        elif event.button.id == "clear_proxy":
            s.set("proxy_default_url", None)
            s.set("proxy_default_enabled", False)
            self.query_one("#proxy_url_input", Input).value = ""
            self.query_one("#proxy_url_input", Input).disabled = True
            self.query_one("#proxy_switch", Switch).value = False
            self.app.download_manager.refresh_settings(s)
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

    async def on_switch_changed(self, event):
        s = self.app.settings
        if event.switch.id == "proxy_switch":
            s.set("proxy_default_enabled", event.value)
            self.query_one("#proxy_url_input", Input).disabled = not event.value
            self.app.download_manager.refresh_settings(s)
        elif event.switch.id == "notif_switch":
            s.set("enable_notifications", event.value)

    async def on_input_changed(self, event):
        if event.input.id == "proxy_url_input":
            s = self.app.settings
            s.set("proxy_default_url", event.value.strip() or None)
            self.app.download_manager.refresh_settings(s)
