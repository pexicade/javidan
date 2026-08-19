import logging
from pathlib import Path

from textual.app import App

from screens import MainScreen, SettingsScreen, ProxyPromptModal
from storage import SQLiteStorage, Settings
from manager import DownloadManager
from proxy_utils import get_windows_proxy, normalize_proxy_url

logger = logging.getLogger("download_manager")


class DownloadManagerApp(App):
    CSS = """
    Screen { background: $surface; }
    DownloadTable { height: 1fr; }
    #add_dialog, #bulk_dialog, #settings_dialog, #detail_dialog {
        padding: 1;
        border: solid $primary;
        background: $surface;
        width: 80;
        height: auto;
        min-height: 20;
    }
    #detail_dialog { height: 80%; }
    #title, #detail_title { text-style: bold; color: $primary; padding-bottom: 1; }
    #detail_log { height: 1fr; padding: 1; border: solid $panel; }
    Input, Button { margin: 1; }
    """

    SCREENS = {
        "main": MainScreen,
        "settings": SettingsScreen,
    }

    def __init__(self):
        super().__init__()
        self.data_dir = Path.home() / ".download_manager"
        self.data_dir.mkdir(exist_ok=True)
        self.storage = SQLiteStorage(self.data_dir / "history.db")
        self.settings = Settings(self.data_dir / "settings.json")
        self.download_manager = DownloadManager(
            self.storage, self.settings, http_client=None, session_proxy=None
        )

    async def on_mount(self):
        await self.push_screen("main")
        enabled, sys_raw = get_windows_proxy()
        has_default = self.settings.get("proxy_default_enabled")

        if enabled and sys_raw and not has_default:
            url = normalize_proxy_url(sys_raw)

            async def on_choice(choice: str):
                if choice in ("default", "session"):
                    self.download_manager.session_proxy = url
                if choice == "default":
                    self.settings.set("proxy_default_enabled", True)
                    self.settings.set("proxy_default_url", url)

            await self.push_screen(ProxyPromptModal(url, on_choice))

    async def refresh_downloads(self):
        await self.get_screen("main").refresh_downloads()
