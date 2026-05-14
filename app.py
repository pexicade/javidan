import httpx
import logging
from pathlib import Path

from textual.app import App

from screens import MainScreen, SettingsScreen, ProxyPromptModal
from storage import SQLiteStorage, Settings
from manager import DownloadManager
from proxy_utils import get_windows_proxy

logger = logging.getLogger("download_manager")


class DownloadManagerApp(App):
    CSS = """
    Screen { background: $surface; }
    DownloadTable { height: 1fr; }
    #add_dialog, #settings_dialog, #detail_dialog {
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
        self._setup_http_client()
        self.download_manager = DownloadManager(
            self.storage, self.settings, self.client
        )

    def _setup_http_client(self):
        proxy = None
        if self.settings.get("use_proxy"):
            proxy_url = self.settings.get("proxy_url")
            if proxy_url:
                proxy = proxy_url
        self.client = httpx.AsyncClient(
            proxy=proxy, timeout=30.0, follow_redirects=True
        )

    async def on_mount(self):
        await self.push_screen("main")
        enabled, proxy = get_windows_proxy()
        if enabled and not self.settings.get("use_proxy"):

            async def on_choice(choice):
                if choice:
                    self.settings.set("use_proxy", True)
                    self.settings.set("proxy_url", proxy)
                    self._setup_http_client()

            await self.push_screen(ProxyPromptModal(proxy or "", on_choice))

    async def refresh_downloads(self):
        await self.get_screen("main").refresh_downloads()  # type: ignore
