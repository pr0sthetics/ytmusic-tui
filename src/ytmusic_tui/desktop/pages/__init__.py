"""Páginas do app desktop (uma por seção da navegação)."""

from ytmusic_tui.desktop.pages.downloads import DownloadsPage
from ytmusic_tui.desktop.pages.home import HomePage
from ytmusic_tui.desktop.pages.library import LibraryPage
from ytmusic_tui.desktop.pages.search import SearchPage
from ytmusic_tui.desktop.pages.settings_page import SettingsPage

__all__ = ["DownloadsPage", "HomePage", "LibraryPage", "SearchPage", "SettingsPage"]
