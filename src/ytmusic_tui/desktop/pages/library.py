"""Biblioteca local (SQLite): cartões de álbuns/playlists e listas de faixas."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ytmusic_tui.desktop import icons, theme
from ytmusic_tui.desktop.artwork import ArtworkLoader, CoverLabel
from ytmusic_tui.desktop.models import PlayItem, from_library_track
from ytmusic_tui.desktop.widgets import (
    EmptyState,
    FlowLayout,
    IconButton,
    MediaCard,
    PageHeader,
    SectionHeader,
    TrackList,
    add_queue_actions,
    scroll_column,
)
from ytmusic_tui.library import library
from ytmusic_tui.library.errors import LibraryError


def _album_cover(album: Any) -> str:
    """Capa do álbum; sem ela, a capa da primeira faixa que tiver uma."""
    if album.thumbnail_url:
        return str(album.thumbnail_url)
    try:
        for track in library.list_album_tracks(int(album.id)):
            if track.thumbnail_url:
                return str(track.thumbnail_url)
    except Exception:  # noqa: BLE001 - capa é cosmética
        pass
    return ""


__all__ = ["LibraryPage"]


def _clear_layout(layout: QVBoxLayout) -> None:
    """Remove tudo do layout antes de redesenhar a visão."""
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


class LibraryPage(QWidget):
    """Visão geral da biblioteca e detalhes de álbum/playlist."""

    playRequested = Signal(list, int)
    downloadRequested = Signal(object)
    statusMessage = Signal(str)

    def __init__(
        self,
        loader: ArtworkLoader,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._loader = loader
        self._albums: list[Any] = []
        self._playlists: list[Any] = []
        self._standalone: list[Any] = []
        self._detail: tuple[str, int] | None = None

        refresh = IconButton(
            "refresh",
            color=theme.MUTED,
            size=16,
            box=34,
            tooltip="Atualizar biblioteca",
        )
        refresh.clicked.connect(self.reload)

        self._header = PageHeader("Sua biblioteca", "carregando…", eyebrow="COLEÇÃO")
        self._header.add_action(refresh)

        self._stack = QStackedWidget()
        self._overview_scroll, _obody, self._overview_layout = scroll_column()
        self._stack.addWidget(self._overview_scroll)
        self._detail_scroll, _dbody, self._detail_layout = scroll_column()
        self._stack.addWidget(self._detail_scroll)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(30, 22, 30, 14)
        outer.setSpacing(16)
        outer.addWidget(self._header)
        outer.addWidget(self._stack, 1)

        self.reload()

    # ------------------------------------------------------------------ API
    def reload(self) -> None:
        """Recarrega a árvore a partir do banco local."""
        try:
            self._albums = library.list_library_albums()
            self._playlists = library.list_playlists()
            self._standalone = library.list_standalone_tracks()
        except LibraryError as error:
            self._header.set_subtitle("biblioteca indisponível")
            _clear_layout(self._overview_layout)
            self._overview_layout.addWidget(
                EmptyState(
                    "Biblioteca indisponível",
                    str(error),
                    glyph="library",
                )
            )
            return

        self._header.set_subtitle(
            f"{len(self._albums)} álbuns · {len(self._playlists)} playlists · "
            f"{len(self._standalone)} faixas avulsas"
        )
        self._render_overview()
        if self._detail is not None:
            kind, identifier = self._detail
            if kind == "album":
                self._open_album(identifier, keep_scroll=True)
            elif kind == "playlist":
                self._open_playlist(identifier, keep_scroll=True)
            elif kind == "liked":
                self.show_liked()
            elif kind == "recent":
                self.show_recent()

    def reveal_playlist(self, playlist_id: int) -> None:
        """Abre uma playlist (menu da faixa em reprodução)."""
        self.reload()
        self._open_playlist(playlist_id)

    def reveal_album(self, album_id: int) -> None:
        """Abre um álbum (cartões da página inicial)."""
        self.reload()
        self._open_album(album_id)

    def show_liked(self) -> None:
        """Lista as faixas curtidas (botão da barra lateral)."""
        try:
            tracks = library.get_liked_tracks()
        except LibraryError as error:
            self.statusMessage.emit(f"não foi possível abrir as curtidas: {error}")
            return
        self._detail = ("liked", 0)
        self._render_track_collection(
            "Músicas curtidas",
            [from_library_track(track) for track in tracks],
            empty="Nada curtido por aqui ainda. Use o coração na barra do player.",
        )

    def show_recent(self) -> None:
        """Lista o que foi tocado/adicionado recentemente."""
        try:
            tracks = library.get_recently_played()
            if not tracks:
                tracks = library.get_recent_tracks()
        except LibraryError as error:
            self.statusMessage.emit(f"não foi possível abrir as recentes: {error}")
            return
        self._detail = ("recent", 0)
        self._render_track_collection(
            "Tocadas recentemente",
            [from_library_track(track) for track in tracks],
            empty="Nenhuma faixa tocada ainda. É só apertar o play em qualquer busca.",
        )

    def _render_track_collection(self, title: str, tracks: list[PlayItem], *, empty: str) -> None:
        _clear_layout(self._detail_layout)
        self._detail_layout.addWidget(self._back_row())
        self._detail_layout.addWidget(
            SectionHeader(title, hint=f"{len(tracks)} faixa(s)" if tracks else "")
        )
        if tracks:
            listing = TrackList(self._loader, allow_download=False)
            listing.set_tracks(tracks)
            listing.playRequested.connect(self.playRequested)
            listing.menuRequested.connect(self._show_track_menu)
            self._detail_layout.addWidget(listing)
        else:
            self._detail_layout.addWidget(self._muted(empty))
        self._detail_layout.addStretch(1)
        self._stack.setCurrentIndex(1)
        self._detail_scroll.verticalScrollBar().setValue(0)

    # ------------------------------------------------------------- overview
    def _render_overview(self) -> None:
        _clear_layout(self._overview_layout)
        if not (self._albums or self._playlists or self._standalone):
            self._overview_layout.addWidget(
                EmptyState(
                    "Sua biblioteca está vazia",
                    "Busque uma música ou um álbum e use “Baixar”. O que você baixar aparece aqui.",
                    glyph="music",
                )
            )
            self._overview_layout.addStretch(1)
            self._stack.setCurrentIndex(0)
            return

        if self._albums:
            self._overview_layout.addWidget(
                SectionHeader("Álbuns", hint=f"{len(self._albums)} na biblioteca")
            )
            self._overview_layout.addWidget(self._album_grid())

        if self._playlists:
            self._overview_layout.addSpacing(4)
            self._overview_layout.addWidget(SectionHeader("Playlists"))
            self._overview_layout.addWidget(self._playlist_grid())

        if self._standalone:
            self._overview_layout.addSpacing(4)
            self._overview_layout.addWidget(
                SectionHeader("Faixas avulsas", hint=f"{len(self._standalone)} faixas")
            )
            tracks = TrackList(self._loader, allow_download=False)
            tracks.set_tracks([from_library_track(track) for track in self._standalone])
            tracks.playRequested.connect(self.playRequested)
            tracks.menuRequested.connect(self._show_track_menu)
            self._overview_layout.addWidget(tracks)

        self._overview_layout.addStretch(1)
        self._stack.setCurrentIndex(0)

    def _album_grid(self) -> QWidget:
        holder = QWidget()
        flow = FlowLayout(holder, 0, 16, 18)
        for summary in self._albums:
            album = summary.album
            downloaded = int(summary.downloaded_count or 0)
            subtitle = summary.primary_artist_name
            progress = f"{downloaded}/{summary.track_count}"
            subtitle = f"{subtitle} · {progress}" if subtitle else progress
            card = MediaCard(
                self._loader,
                title=album.title,
                subtitle=subtitle,
                url=_album_cover(album),
                seed=album.title,
            )
            card.activated.connect(
                lambda _checked=False, album_id=int(album.id): self._open_album(album_id)
            )
            card.playRequested.connect(
                lambda _checked=False, album_id=int(album.id): self._play_album(album_id)
            )
            flow.addWidget(card)
        return holder

    def _playlist_grid(self) -> QWidget:
        holder = QWidget()
        flow = FlowLayout(holder, 0, 16, 18)
        for playlist in self._playlists:
            count = len(playlist.tracks or [])
            card = MediaCard(
                self._loader,
                title=playlist.name,
                subtitle=f"{count} faixa(s)",
                url=playlist.thumbnail_url or "",
                seed=playlist.name,
            )
            card.activated.connect(
                lambda _checked=False, pid=int(playlist.id): self._open_playlist(pid)
            )
            card.playRequested.connect(
                lambda _checked=False, pid=int(playlist.id): self._play_playlist(pid)
            )
            flow.addWidget(card)
        return holder

    # --------------------------------------------------------------- álbum
    def _open_album(self, album_id: int, *, keep_scroll: bool = False) -> None:
        """Carrega e exibe o álbum da biblioteca."""
        summary = next(
            (item for item in self._albums if int(item.album.id) == album_id),
            None,
        )
        if summary is None:
            return
        try:
            tracks = library.list_album_tracks(album_id)
        except LibraryError as error:
            self.statusMessage.emit(f"não foi possível abrir o álbum: {error}")
            return
        self._detail = ("album", album_id)
        self._render_album(summary, [from_library_track(track) for track in tracks])
        if not keep_scroll:
            self._detail_scroll.verticalScrollBar().setValue(0)

    def _render_album(self, summary: Any, tracks: list[PlayItem]) -> None:
        _clear_layout(self._detail_layout)
        album = summary.album
        self._detail_layout.addWidget(self._back_row())
        self._detail_layout.addWidget(
            self._detail_header(
                title=album.title,
                subtitle=summary.primary_artist_name,
                badge="ÁLBUM",
                url=album.thumbnail_url
                or next((t.thumbnail_url for t in tracks if t.thumbnail_url), ""),
                seed=album.title,
                meta=(
                    f"{int(summary.downloaded_count or 0)} de {summary.track_count} faixas baixadas"
                ),
                play=lambda: self._play_tracks(tracks),
            )
        )

        if tracks:
            listing = TrackList(self._loader, allow_download=False)
            listing.set_tracks(tracks)
            listing.playRequested.connect(self.playRequested)
            listing.menuRequested.connect(self._show_track_menu)
            self._detail_layout.addWidget(listing)
        else:
            self._detail_layout.addWidget(self._muted("Nenhuma faixa baixada deste álbum."))

        if summary.missing_count:
            self._detail_layout.addWidget(
                self._muted(
                    f"{summary.missing_count} faixa(s) baixada(s) não encontrada(s) no disco."
                )
            )
        self._detail_layout.addStretch(1)
        self._stack.setCurrentIndex(1)

    def _play_album(self, album_id: int) -> None:
        try:
            raw = library.list_album_tracks(album_id)
        except LibraryError as error:
            self.statusMessage.emit(f"não foi possível tocar o álbum: {error}")
            return
        tracks = [from_library_track(track) for track in raw]
        self._play_tracks(tracks)

    # ------------------------------------------------------------ playlist
    def _open_playlist(self, playlist_id: int, *, keep_scroll: bool = False) -> None:
        """Carrega e exibe uma playlist local."""
        try:
            playlist = library.get_playlist(playlist_id)
        except LibraryError as error:
            self.statusMessage.emit(f"não foi possível abrir a playlist: {error}")
            return
        if playlist is None:
            return
        tracks = [
            from_library_track(entry.track)
            for entry in sorted(playlist.tracks or [], key=lambda entry: entry.position)
            if entry.track is not None
        ]
        self._detail = ("playlist", playlist_id)
        self._render_playlist(playlist, tracks)
        if not keep_scroll:
            self._detail_scroll.verticalScrollBar().setValue(0)

    def _render_playlist(self, playlist: Any, tracks: list[PlayItem]) -> None:
        _clear_layout(self._detail_layout)
        self._detail_layout.addWidget(self._back_row())
        self._detail_layout.addWidget(
            self._detail_header(
                title=playlist.name,
                subtitle="Playlist local",
                badge="PLAYLIST",
                url=playlist.thumbnail_url or "",
                seed=playlist.name,
                meta=f"{len(tracks)} faixa(s)",
                play=lambda: self._play_tracks(tracks),
            )
        )

        if tracks:
            listing = TrackList(self._loader, allow_download=False)
            listing.set_tracks(tracks)
            listing.playRequested.connect(self.playRequested)
            listing.menuRequested.connect(self._show_track_menu)
            self._detail_layout.addWidget(listing)
        else:
            self._detail_layout.addWidget(self._muted("Esta playlist ainda não tem faixas."))
        self._detail_layout.addStretch(1)
        self._stack.setCurrentIndex(1)

    def _play_playlist(self, playlist_id: int) -> None:
        try:
            playlist = library.get_playlist(playlist_id)
        except LibraryError as error:
            self.statusMessage.emit(f"não foi possível tocar a playlist: {error}")
            return
        if playlist is None:
            return
        tracks = [
            from_library_track(entry.track)
            for entry in sorted(playlist.tracks or [], key=lambda entry: entry.position)
            if entry.track is not None
        ]
        self._play_tracks(tracks)

    # ------------------------------------------------------------- comuns
    def _play_tracks(self, tracks: list[PlayItem]) -> None:
        if tracks:
            self.playRequested.emit(tracks, 0)
        else:
            self.statusMessage.emit("não há faixas tocáveis nesta seleção")

    def _back_row(self) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        back = QPushButton("Voltar")
        back.setObjectName("GhostButton")
        back.setIcon(icons.icon("back", theme.MUTED, 15))
        back.setCursor(Qt.CursorShape.PointingHandCursor)
        back.clicked.connect(self._close_detail)
        layout.addWidget(back)
        layout.addStretch(1)
        return row

    def _close_detail(self) -> None:
        self._detail = None
        self._stack.setCurrentIndex(0)

    def _detail_header(
        self,
        *,
        title: str,
        subtitle: str,
        badge: str,
        url: str,
        seed: str,
        meta: str,
        play: Any,
    ) -> QWidget:
        cover = CoverLabel(self._loader, 176, 15)
        cover.set_cover(url, seed)

        badge_label = QLabel(badge)
        badge_label.setObjectName("Badge")

        title_label = QLabel(title)
        title_label.setObjectName("HeroTitle")
        title_label.setWordWrap(True)

        subtitle_label = QLabel(subtitle or "—")
        subtitle_label.setObjectName("DetailSubtitle")

        meta_label = QLabel(meta)
        meta_label.setObjectName("Faint")

        play_button = QPushButton("Tocar")
        play_button.setObjectName("PrimaryButton")
        play_button.setIcon(icons.icon("play", theme.ACCENT_TEXT, 14))
        play_button.setCursor(Qt.CursorShape.PointingHandCursor)
        play_button.clicked.connect(play)

        texts = QVBoxLayout()
        texts.setContentsMargins(0, 2, 0, 0)
        texts.setSpacing(7)
        texts.addWidget(badge_label, 0, Qt.AlignmentFlag.AlignLeft)
        texts.addWidget(title_label)
        texts.addWidget(subtitle_label)
        texts.addWidget(meta_label)
        texts.addSpacing(8)
        texts.addWidget(play_button, 0, Qt.AlignmentFlag.AlignLeft)
        texts.addStretch(1)

        header = QWidget()
        layout = QHBoxLayout(header)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(24)
        layout.addWidget(cover, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(texts, 1)
        return header

    def _muted(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("Muted")
        return label

    def _show_track_menu(self, item: PlayItem, position: QPoint) -> None:
        menu = QMenu(self)
        play = QAction("Tocar", self)
        play.triggered.connect(lambda: self.playRequested.emit([item], 0))
        menu.addAction(play)
        add_queue_actions(menu, item)
        if item.track_id:
            menu.addSeparator()
            download = menu.addAction("Baixar de novo")
            download.triggered.connect(lambda: self.downloadRequested.emit(item))
        menu.exec(position)
