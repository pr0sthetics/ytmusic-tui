"""Busca anônima (ytmusicapi) com resultados em cartões e vistas de detalhe."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ytmusic_tui.api import ytmusic
from ytmusic_tui.api.models import AlbumDetail, ArtistDetail, SearchResult
from ytmusic_tui.desktop import icons, theme
from ytmusic_tui.desktop.artwork import ArtworkLoader, CoverLabel
from ytmusic_tui.desktop.models import PlayItem, from_api_track
from ytmusic_tui.desktop.widgets import (
    Chip,
    EmptyState,
    FlowLayout,
    MediaCard,
    PageHeader,
    SectionHeader,
    SpotlightCard,
    TrackList,
    add_queue_actions,
    scroll_column,
)
from ytmusic_tui.desktop.workers import AsyncRunner

__all__ = ["SearchPage"]

SUGGESTIONS = (
    "Rock",
    "MPB",
    "Pop",
    "Sertanejo",
    "Hip-hop",
    "Lo-fi",
    "Jazz",
    "Clássicos",
)


def _clear_layout(layout: QVBoxLayout | QHBoxLayout) -> None:
    """Remove widgets e sublayouts de um layout antes de redesenhar."""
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


class SearchPage(QWidget):
    """Busca músicas, álbuns e vídeos; abre álbum e artista em vistas próprias."""

    playRequested = Signal(list, int)
    # Faixa avulsa: ao acabar/pular, o app continua com uma música parecida.
    playSimilarRequested = Signal(object)
    downloadRequested = Signal(object)
    albumDownloadRequested = Signal(object)
    statusMessage = Signal(str)
    searchRequested = Signal(str)

    def __init__(
        self,
        runner: AsyncRunner,
        loader: ArtworkLoader,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._runner = runner
        self._loader = loader
        self._tracks: list[PlayItem] = []
        self._videos: list[PlayItem] = []
        self._albums: list[Any] = []
        self._album: AlbumDetail | None = None
        self._album_tracks: list[PlayItem] = []
        self._artist: ArtistDetail | None = None
        self._artist_tracks: list[PlayItem] = []
        self._artist_albums: list[Any] = []
        self._token = 0
        self._album_token = 0
        self._artist_token = 0
        self._detail_back: Any = None

        self._header = PageHeader("Buscar", eyebrow="")

        self._stack = QStackedWidget()
        self._stack.addWidget(self._build_idle())
        self._results_scroll, _body, self._results_layout = scroll_column()
        self._stack.addWidget(self._results_scroll)
        self._detail_scroll, _dbody, self._detail_layout = scroll_column()
        self._stack.addWidget(self._detail_scroll)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(30, 22, 30, 14)
        outer.setSpacing(16)
        outer.addWidget(self._header)
        outer.addWidget(self._stack, 1)

    # ------------------------------------------------------------------ API
    def open_album(self, browse_id: str) -> None:
        """Abre o álbum de uma faixa em reprodução (menu da barra)."""
        self._open_album(browse_id)

    def open_artist(self, browse_id: str) -> None:
        """Abre a página do artista de uma faixa em reprodução."""
        if not browse_id:
            return
        self._artist_token += 1
        token = self._artist_token
        self._show_detail_message("Abrindo artista…")
        self._runner.run(
            lambda: ytmusic.get_artist(browse_id),
            on_result=lambda artist: self._on_artist_loaded(token, artist),
            on_error=lambda message: self._on_artist_error(token, message),
        )

    def search(self, query: str) -> None:
        """Busca no catálogo usando o campo da janela principal."""
        query = query.strip()
        self._token += 1
        if not query:
            self._header.set_subtitle("")
            self._stack.setCurrentIndex(0)
            return
        token = self._token
        self._header.set_subtitle(f"Buscando “{query}”…")
        _clear_layout(self._results_layout)
        self._stack.setCurrentIndex(1)
        self._runner.run(
            lambda: ytmusic.search_catalog(query),
            on_result=lambda result: self._on_search_result(token, query, result),
            on_error=lambda message: self._on_search_error(token, message),
        )

    # ------------------------------------------------------------- montagem
    def _build_idle(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(0)

        hero = QFrame()
        hero.setObjectName("SearchSuggestions")
        inner = QVBoxLayout(hero)
        inner.setContentsMargins(22, 20, 22, 20)
        inner.setSpacing(12)

        title = QLabel("Experimente buscar por")
        title.setObjectName("SectionTitle")

        chips = QWidget()
        chips.setObjectName("SearchSuggestionChips")
        chip_layout = FlowLayout(chips, 0, 9, 9)
        for suggestion in SUGGESTIONS:
            chip = Chip(suggestion)
            chip.clicked.connect(
                lambda _checked=False, value=suggestion: self.searchRequested.emit(value)
            )
            chip_layout.addWidget(chip)

        inner.addWidget(title)
        inner.addWidget(chips)
        layout.addWidget(hero)
        layout.addStretch(1)
        return page

    # --------------------------------------------------------------- busca
    def _on_search_result(self, token: int, query: str, result: SearchResult) -> None:
        if token != self._token:
            return
        self._tracks = [from_api_track(track) for track in result.tracks]
        self._videos = [from_api_track(video) for video in result.videos]
        self._albums = list(result.albums)

        if not (self._tracks or self._videos or self._albums):
            self._header.set_subtitle(f"nada encontrado para “{query}”")
            self._render_empty_results(query)
            return

        self._header.set_subtitle(
            f"{len(self._tracks)} músicas · {len(self._albums)} álbuns · "
            f"{len(self._videos)} vídeos para “{query}”"
        )
        self._render_results()
        self._stack.setCurrentIndex(1)

    def _on_search_error(self, token: int, message: str) -> None:
        if token != self._token:
            return
        self._header.set_subtitle("falha na busca")
        self.statusMessage.emit(f"falha na busca: {message}")
        _clear_layout(self._results_layout)
        self._results_layout.addWidget(
            EmptyState("Não foi possível buscar", message, glyph="search")
        )
        self._results_layout.addStretch(1)
        self._stack.setCurrentIndex(1)

    def _render_empty_results(self, query: str) -> None:
        _clear_layout(self._results_layout)
        label = QLabel(f"Nada encontrado para “{query}”. Tente outro termo.")
        label.setObjectName("Muted")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._results_layout.addStretch(1)
        self._results_layout.addWidget(label)
        self._results_layout.addStretch(1)
        self._stack.setCurrentIndex(1)

    def _render_results(self) -> None:
        _clear_layout(self._results_layout)
        if self._tracks:
            self._results_layout.addWidget(self._build_top_row())
        elif self._albums:
            album = self._albums[0]
            self._results_layout.addWidget(
                SpotlightCard(
                    self._loader,
                    title=album.title,
                    subtitle=" · ".join(
                        part for part in (", ".join(album.artists), album.year) if part
                    ),
                    url=album.thumbnail_url,
                    seed=album.title,
                )
            )
            spotlight = self._results_layout.itemAt(self._results_layout.count() - 1).widget()
            spotlight.set_cta("Ver álbum", lambda: self._open_album(album.browse_id))
            spotlight.set_secondary("")
            spotlight.activated.connect(lambda: self._open_album(album.browse_id))

        if self._albums:
            self._results_layout.addSpacing(6)
            self._results_layout.addWidget(SectionHeader("Álbuns e singles"))
            self._results_layout.addWidget(self._album_grid(self._albums))

        if self._videos:
            self._results_layout.addSpacing(6)
            self._results_layout.addWidget(SectionHeader("Vídeos"))
            videos = TrackList(self._loader, allow_download=True)
            videos.set_tracks(self._videos)
            videos.playRequested.connect(self._play_standalone)
            videos.downloadRequested.connect(self.downloadRequested)
            videos.menuRequested.connect(self._show_track_menu)
            self._results_layout.addWidget(videos)

        self._results_layout.addStretch(1)

    def _build_top_row(self) -> QWidget:
        first = self._tracks[0]
        card = SpotlightCard(
            self._loader,
            title=first.title,
            subtitle=first.artist or "—",
            url=first.thumbnail_url,
            seed=first.title,
        )
        card.cta_clicked.connect(lambda: self._play_standalone(self._tracks, 0))
        if first.album_id:
            # "Ver álbum" abre o álbum da faixa; "Reproduzir" toca a faixa.
            card.set_secondary("Ver álbum", lambda: self._open_album(first.album_id))
        else:
            card.set_secondary("")
        card.activated.connect(lambda: self._play_standalone(self._tracks, 0))

        songs = TrackList(self._loader, allow_download=True)
        songs.set_tracks(self._tracks[:5])
        songs.playRequested.connect(self._play_standalone)
        songs.downloadRequested.connect(self.downloadRequested)
        songs.menuRequested.connect(self._show_track_menu)

        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(22)
        layout.addWidget(card, 0, Qt.AlignmentFlag.AlignTop)
        layout.addWidget(songs, 1)
        return row

    def _album_grid(self, albums: list[Any]) -> QWidget:
        holder = QWidget()
        flow = FlowLayout(holder, 0, 16, 18)
        for album in albums:
            card = MediaCard(
                self._loader,
                title=album.title,
                subtitle=" · ".join(
                    part for part in (", ".join(album.artists), album.year) if part
                ),
                url=album.thumbnail_url,
                seed=album.title,
                playable=False,
            )
            card.activated.connect(
                lambda browse_id=str(album.browse_id): self._open_album(browse_id)
            )
            flow.addWidget(card)
        return holder

    # ------------------------------------------------------------- detalhes
    def _show_detail_message(self, message: str) -> None:
        _clear_layout(self._detail_layout)
        label = QLabel(message)
        label.setObjectName("Muted")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._detail_layout.addStretch(1)
        self._detail_layout.addWidget(label)
        self._detail_layout.addStretch(1)
        self._stack.setCurrentIndex(2)

    def _back_row(self, text: str) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        back = QPushButton(text)
        back.setObjectName("GhostButton")
        back.setIcon(icons.icon("back", theme.MUTED, 15))
        back.setCursor(Qt.CursorShape.PointingHandCursor)
        back.clicked.connect(self._go_back)
        layout.addWidget(back)
        layout.addStretch(1)
        return row

    def _go_back(self) -> None:
        """Volta da vista de detalhe para o que estava aberto antes."""
        if callable(self._detail_back):
            self._detail_back()
        else:
            self._show_results()

    def _show_results(self) -> None:
        if self._tracks or self._videos or self._albums:
            self._stack.setCurrentIndex(1)
        else:
            self._stack.setCurrentIndex(0)

    def _open_album(self, browse_id: str) -> None:
        if not browse_id:
            return
        self._album_token += 1
        token = self._album_token
        self._detail_back = self._show_results
        self._show_detail_message("Abrindo álbum…")
        self._runner.run(
            lambda: ytmusic.get_album(browse_id),
            on_result=lambda album: self._on_album_loaded(token, album),
            on_error=lambda message: self._on_album_error(token, message),
        )

    def _on_album_loaded(self, token: int, album: AlbumDetail) -> None:
        if token != self._album_token:
            return
        self._album = album
        self._album_tracks = [
            PlayItem(
                video_id=track.video_id,
                title=track.title,
                artist=", ".join(track.artists) or ", ".join(album.artists),
                album=album.title,
                duration=track.duration_seconds or 0,
                thumbnail_url=track.thumbnail_url or album.thumbnail_url,
            )
            for track in album.tracks
            if track.is_available
        ]
        self._render_album()
        self._stack.setCurrentIndex(2)

    def _on_album_error(self, token: int, message: str) -> None:
        if token != self._album_token:
            return
        self.statusMessage.emit(f"não foi possível abrir o álbum: {message}")
        self._show_results()

    def _render_album(self) -> None:
        album = self._album
        if album is None:
            return
        _clear_layout(self._detail_layout)
        self._detail_layout.addWidget(self._back_row("Voltar"))
        self._detail_layout.addWidget(self._album_header())
        self._detail_layout.addSpacing(4)

        if self._album_tracks:
            tracks = TrackList(self._loader, allow_download=True)
            tracks.set_tracks(self._album_tracks)
            tracks.playRequested.connect(self.playRequested)
            tracks.downloadRequested.connect(self.downloadRequested)
            tracks.menuRequested.connect(self._show_track_menu)
            self._detail_layout.addWidget(tracks)
        else:
            empty = QLabel("Nenhuma faixa disponível neste álbum.")
            empty.setObjectName("Muted")
            self._detail_layout.addWidget(empty)
        self._detail_layout.addStretch(1)

    def _album_header(self) -> QWidget:
        album = self._album
        assert album is not None
        cover = CoverLabel(self._loader, 188, 16)
        cover.set_cover(album.thumbnail_url, album.title)

        badge = QLabel((album.kind or "ÁLBUM").upper())
        badge.setObjectName("Pill")

        title = QLabel(album.title)
        title.setObjectName("HeroTitle")
        title.setWordWrap(True)

        artists = QLabel(", ".join(album.artists) or "—")
        artists.setObjectName("DetailSubtitle")

        meta_parts = [part for part in (album.year, f"{len(self._album_tracks)} faixas") if part]
        meta = QLabel(" · ".join(meta_parts))
        meta.setObjectName("Faint")

        play = QPushButton("Tocar álbum")
        play.setObjectName("PrimaryButton")
        play.setIcon(icons.icon("play", theme.ACCENT_TEXT, 14))
        play.setCursor(Qt.CursorShape.PointingHandCursor)
        play.clicked.connect(self._play_whole_album)
        play.setEnabled(bool(self._album_tracks))

        download = QPushButton("Baixar álbum")
        download.setObjectName("GhostButton")
        download.setIcon(icons.icon("download", theme.INK, 14))
        download.setCursor(Qt.CursorShape.PointingHandCursor)
        download.clicked.connect(
            lambda: self._album is not None and self.albumDownloadRequested.emit(self._album)
        )
        download.setEnabled(bool(self._album_tracks))

        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(10)
        actions.addWidget(play)
        actions.addWidget(download)
        actions.addStretch(1)

        texts = QVBoxLayout()
        texts.setContentsMargins(0, 2, 0, 0)
        texts.setSpacing(7)
        texts.addWidget(badge, 0, Qt.AlignmentFlag.AlignLeft)
        texts.addWidget(title)
        texts.addWidget(artists)
        texts.addWidget(meta)
        texts.addSpacing(8)
        texts.addLayout(actions)
        texts.addStretch(1)

        header = QWidget()
        layout = QHBoxLayout(header)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(24)
        layout.addWidget(cover, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(texts, 1)
        return header

    def _play_whole_album(self) -> None:
        if self._album_tracks:
            self.playRequested.emit(self._album_tracks, 0)

    # ------------------------------------------------------------- artista
    def _on_artist_loaded(self, token: int, artist: ArtistDetail) -> None:
        if token != self._artist_token:
            return
        self._artist = artist
        self._artist_tracks = [from_api_track(track) for track in artist.tracks]
        self._artist_albums = list(artist.albums)
        self._detail_back = self._show_results
        self._render_artist()
        self._stack.setCurrentIndex(2)

    def _on_artist_error(self, token: int, message: str) -> None:
        if token != self._artist_token:
            return
        self.statusMessage.emit(f"não foi possível abrir o artista: {message}")
        self._show_results()

    def _render_artist(self) -> None:
        artist = self._artist
        if artist is None:
            return
        _clear_layout(self._detail_layout)
        self._detail_layout.addWidget(self._back_row("Voltar"))

        art = artist.albums[0].thumbnail_url if artist.albums else ""
        cover = CoverLabel(self._loader, 176, circle=True)
        cover.set_cover(art, artist.name)

        badge = QLabel("ARTISTA")
        badge.setObjectName("Pill")
        name = QLabel(artist.name or "Artista")
        name.setObjectName("HeroTitle")
        name.setWordWrap(True)
        meta = QLabel(
            " · ".join(
                part
                for part in (
                    artist.subscribers,
                    f"{len(self._artist_tracks)} faixas populares" if self._artist_tracks else "",
                )
                if part
            )
        )
        meta.setObjectName("Faint")

        play = QPushButton("Tocar principais")
        play.setObjectName("PrimaryButton")
        play.setIcon(icons.icon("play", theme.ACCENT_TEXT, 14))
        play.setCursor(Qt.CursorShape.PointingHandCursor)
        play.clicked.connect(self._play_artist_top)
        play.setEnabled(bool(self._artist_tracks))

        texts = QVBoxLayout()
        texts.setContentsMargins(0, 4, 0, 0)
        texts.setSpacing(7)
        texts.addWidget(badge, 0, Qt.AlignmentFlag.AlignLeft)
        texts.addWidget(name)
        texts.addWidget(meta)
        if artist.description:
            description = QLabel(artist.description)
            description.setObjectName("Muted")
            description.setWordWrap(True)
            description.setMaximumHeight(48)
            texts.addWidget(description)
        texts.addSpacing(6)
        texts.addWidget(play, 0, Qt.AlignmentFlag.AlignLeft)
        texts.addStretch(1)

        header = QWidget()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(22)
        header_layout.addWidget(cover, 0, Qt.AlignmentFlag.AlignTop)
        header_layout.addLayout(texts, 1)
        self._detail_layout.addWidget(header)

        if self._artist_tracks:
            self._detail_layout.addWidget(SectionHeader("Populares"))
            tracks = TrackList(self._loader, allow_download=True)
            tracks.set_tracks(self._artist_tracks)
            tracks.playRequested.connect(self.playRequested)
            tracks.downloadRequested.connect(self.downloadRequested)
            tracks.menuRequested.connect(self._show_track_menu)
            self._detail_layout.addWidget(tracks)

        if self._artist_albums:
            self._detail_layout.addWidget(SectionHeader("Álbuns e singles"))
            self._detail_layout.addWidget(self._album_grid(self._artist_albums))

        self._detail_layout.addStretch(1)

    def _play_artist_top(self) -> None:
        if self._artist_tracks:
            self.playRequested.emit(self._artist_tracks, 0)

    def _play_standalone(self, items: list, index: int) -> None:
        """Toca uma faixa dos resultados sem usar o resto da busca como fila."""
        if items and 0 <= index < len(items):
            self.playSimilarRequested.emit(items[index])

    # --------------------------------------------------------------- menus
    def _show_track_menu(self, item: PlayItem, position: QPoint) -> None:
        menu = QMenu(self)
        play = QAction("Tocar agora", self)
        play.triggered.connect(lambda: self.playSimilarRequested.emit(item))
        download = QAction("Baixar", self)
        download.triggered.connect(lambda: self.downloadRequested.emit(item))
        menu.addAction(play)
        add_queue_actions(menu, item)
        menu.addSeparator()
        menu.addAction(download)

        artist_action = menu.addAction("Abrir artista")
        artist_action.setEnabled(bool(item.artist_id or item.video_id))
        artist_action.triggered.connect(lambda: self._open_artist_for(item))

        album_action = menu.addAction("Abrir álbum")
        album_action.setEnabled(bool(item.album_id))
        album_action.triggered.connect(lambda: self._open_album(item.album_id))

        menu.exec(position)

    def _open_artist_for(self, item: PlayItem) -> None:
        if item.artist_id:
            self.open_artist(item.artist_id)
            return
        if not item.video_id:
            self.statusMessage.emit("não foi possível identificar o artista desta faixa")
            return
        self.statusMessage.emit("abrindo artista…")
        self._runner.run(
            lambda: ytmusic.find_artist_id(item.video_id),
            on_result=self.open_artist,
            on_error=lambda message: self.statusMessage.emit(
                f"não foi possível abrir o artista: {message}"
            ),
        )
