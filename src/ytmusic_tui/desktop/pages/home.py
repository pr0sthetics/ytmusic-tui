"""Página inicial com acesso à busca e à biblioteca local."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import (
    QLabel,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ytmusic_tui.desktop import icons, theme
from ytmusic_tui.desktop.artwork import ArtworkLoader
from ytmusic_tui.desktop.models import PlayItem, from_library_track
from ytmusic_tui.desktop.widgets import (
    FlowLayout,
    MediaCard,
    SectionHeader,
    TrackList,
    add_queue_actions,
    scroll_column,
)
from ytmusic_tui.library import library
from ytmusic_tui.library.errors import LibraryError

__all__ = ["HomePage"]

_MAX_ALBUMS = 8
_MAX_TRACKS = 8


def _clear_layout(layout: QVBoxLayout) -> None:
    while layout.count():
        entry = layout.takeAt(0)
        if entry is None:
            continue
        widget = entry.widget()
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()
            continue
        child = entry.layout()
        if child is not None:
            _clear_layout(child)  # type: ignore[arg-type]


class HomePage(QWidget):
    """Ponto de entrada do app, montado a partir da biblioteca local."""

    playRequested = Signal(list, int)
    searchRequested = Signal()
    albumRequested = Signal(int)
    openLibraryRequested = Signal()
    statusMessage = Signal(str)

    def __init__(
        self,
        loader: ArtworkLoader,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._loader = loader

        self._scroll, _body, self._layout = scroll_column(margins=(28, 8, 24, 24), spacing=12)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 4, 0)
        outer.addWidget(self._scroll)

        self.reload()

    # ------------------------------------------------------------------ API
    def reload(self) -> None:
        """Recarrega a página inicial com o estado atual da biblioteca."""
        try:
            albums = library.list_library_albums()
            recent = library.get_recent_tracks(_MAX_TRACKS)
        except LibraryError:
            self._render_empty("Biblioteca indisponível", "A busca continua disponível.")
            return

        self._render(albums[:_MAX_ALBUMS], recent)

    def _render(self, albums: list[Any], recent: list[Any]) -> None:
        if not albums and not recent:
            self._render_empty(
                "Sua biblioteca está vazia",
                "As músicas que você baixar aparecem aqui.",
            )
            return

        _clear_layout(self._layout)
        if albums:
            albums_header = SectionHeader("Seus álbuns", action="Ver biblioteca")
            albums_header.actionClicked.connect(self.openLibraryRequested)
            self._layout.addWidget(albums_header)
            self._layout.addWidget(self._album_grid(albums))
            self._layout.addSpacing(10)

        if recent:
            tracks_header = SectionHeader(
                "Adicionadas recentemente", action="" if albums else "Ver biblioteca"
            )
            tracks_header.actionClicked.connect(self.openLibraryRequested)
            self._layout.addWidget(tracks_header)
            tracks = TrackList(self._loader, show_album=True, dense=True)
            tracks.set_tracks([from_library_track(track) for track in recent])
            tracks.playRequested.connect(self.playRequested)
            tracks.menuRequested.connect(self._show_track_menu)
            self._layout.addWidget(tracks)

        self._layout.addStretch(1)

    def _show_track_menu(self, item: PlayItem, position: QPoint) -> None:
        menu = QMenu(self)
        play = menu.addAction("Tocar")
        play.triggered.connect(lambda: self.playRequested.emit([item], 0))
        add_queue_actions(menu, item)
        menu.exec(position)

    def _album_grid(self, albums: list[Any]) -> QWidget:
        holder = QWidget()
        flow = FlowLayout(holder, 0, 12, 12)
        for summary in albums:
            album = summary.album
            subtitle = summary.primary_artist_name
            cover = album.thumbnail_url or next(
                (track.thumbnail_url for track in album.tracks if track.thumbnail_url), ""
            )
            card = MediaCard(
                self._loader,
                title=album.title,
                subtitle=subtitle or "Álbum",
                url=cover,
                cover_size=152,
                seed=album.title,
            )
            card.activated.connect(
                lambda _checked=False, album_id=int(album.id): self.albumRequested.emit(album_id)
            )
            card.playRequested.connect(
                lambda _checked=False, album_id=int(album.id): self._play_album(album_id)
            )
            flow.addWidget(card)
        return holder

    # ------------------------------------------------------------- internos
    def _play_album(self, album_id: int) -> None:
        try:
            raw = library.list_album_tracks(album_id)
        except LibraryError as error:
            self.statusMessage.emit(f"não foi possível tocar o álbum: {error}")
            return
        tracks: list[PlayItem] = [from_library_track(track) for track in raw]
        if tracks:
            self.playRequested.emit(tracks, 0)
        else:
            self.statusMessage.emit("este álbum ainda não tem faixas baixadas")

    def _render_empty(self, title: str, detail: str) -> None:
        _clear_layout(self._layout)
        self._layout.addWidget(SectionHeader(title))
        message = QLabel(detail)
        message.setObjectName("PageSubtitle")
        self._layout.addWidget(message)
        action = QPushButton("Buscar músicas")
        action.setIcon(icons.icon("search", theme.ACCENT_TEXT, 16))
        action.setObjectName("PrimaryButton")
        action.setCursor(Qt.CursorShape.PointingHandCursor)
        action.clicked.connect(self.searchRequested)
        self._layout.addWidget(action, 0, Qt.AlignmentFlag.AlignLeft)
        self._layout.addStretch(1)
