from .detail_modal import DetailScreen
from .proxy_choice_modal import ProxyChoiceModal
from .url_exists_modal import UrlExistsModal
from .file_exists_modal import FileExistsModal
from .rename_modal import RenameModal
from .folder_modal import FolderModal
from .proxy_url_modal import ProxyUrlModal
from .proxy_prompt_modal import ProxyPromptModal
from .confirm_delete_modal import ConfirmDeleteModal
from .settings_screen import SettingsScreen
from .add_download_screen import AddDownloadScreen
from .bulk_download_screen import BulkDownloadScreen
from .main_screen import MainScreen

__all__ = [
    "MainScreen",
    "AddDownloadScreen",
    "BulkDownloadScreen",
    "SettingsScreen",
    "DetailScreen",
    "ProxyChoiceModal",
    "UrlExistsModal",
    "FileExistsModal",
    "RenameModal",
    "FolderModal",
    "ProxyUrlModal",
    "ProxyPromptModal",
    "ConfirmDeleteModal",
]
