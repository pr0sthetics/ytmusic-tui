"""Janela principal: navegação lateral, páginas e fila de reprodução."""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any

from PySide6.QtCore import QPoint, QSize, Qt, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ytmusic_tui.api import ytmusic
from ytmusic_tui.config import settings
from ytmusic_tui.desktop import icons, theme
from ytmusic_tui.desktop.artwork import ArtworkCache
from ytmusic_tui.desktop.audio import AudioPlayer
from ytmusic_tui.desktop.download_scheduler import DownloadScheduler
from ytmusic_tui.desktop.models import PlayItem, from_api_track
from ytmusic_tui.desktop.pages import (
    DownloadsPage,
    HomePage,
    LibraryPage,
    SearchPage,
    SettingsPage,
)
from ytmusic_tui.desktop.player_bar import PlayerBar
from ytmusic_tui.desktop.queue_panel import QueuePanel
from ytmusic_tui.desktop.widgets import Toast, track_actions
from ytmusic_tui.desktop.workers import AsyncRunner
from ytmusic_tui.download import download_manager
from ytmusic_tui.library import library
from ytmusic_tui.library.database import db_manager
from ytmusic_tui.tui.similar import SimilarPicker
from ytmusic_tui.urls import watch_url


class _NavButton(QPushButton):
    """Botão de navegação da sidebar, com ícone vetorial."""

    def __init__(self, glyph: str, label: str, parent: QWidget | None = None) -> None:
        super().__init__(label, parent)
        self.setObjectName("NavButton")
        self._glyph = glyph
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIconSize(QSize(20, 20))
        self.setMinimumHeight(36)
        self._sync_icon(False)
        self.toggled.connect(self._sync_icon)

    def _sync_icon(self, active: bool) -> None:
        self.setIcon(
            icons.make(
                self._glyph, active=active, size=20, color=theme.ACCENT_TEXT if active else None
            )
        )


class MainWindow(QMainWindow):
    """Shell principal da aplicação desktop."""

    def __init__(
        self,
        *,
        smoke: bool = False,
        autostart_video_id: str | None = None,
    ) -> None:
        super().__init__()
        self._smoke = smoke
        self._autostart_video_id = autostart_video_id
        self._runner = AsyncRunner(self)
        self._artwork = ArtworkCache(self)
        self._player = AudioPlayer(self)
        self._downloads_scheduler = DownloadScheduler(self)
        self._downloads_scheduler.message.connect(self._toast_message)
        self._downloads_scheduler.finished.connect(self._on_download_finished)
        # Retoma o que ficou em voo na execução anterior antes de bombear a fila.
        recovered = 0
        try:
            recovered = download_manager.recover_interrupted()
        except Exception:  # noqa: BLE001 - recuperação nunca impede o app de abrir
            recovered = 0
        self._downloads_scheduler.start()

        self._queue: list[PlayItem] = []
        self._queue_index = -1
        self._shuffle = False
        self._repeat = "off"
        self._liked_ids: set[str] = set()
        self._history: list[int] = [0]
        self._history_index = 0
        # Modo "rádio": faixa avulsa da busca continua com músicas parecidas.
        self._similar = SimilarPicker()
        self._radio_mode = False
        self._radio_token = 0
        self._radio_next: tuple[str, PlayItem] | None = None  # (semente, parecida já escolhida)

        self.setWindowTitle("YTMusic Desktop")
        self.setWindowIcon(icons.make("play", active=True, size=64))
        self.resize(1280, 800)
        self.setMinimumSize(980, 640)

        self._build_ui()
        self._build_shortcuts()
        self._connect_signals()

        self.home_page.reload()
        self.library_page.reload()
        self.downloads_page.refresh()
        self.settings_page.refresh()
        self._sync_like_state()
        self.player_bar.sync_volume(self._player.volume())
        if recovered and not self._smoke:
            self._toast_message(
                f"{recovered} download(s) interrompido(s) na última sessão — veja em Downloads."
            )
        if self._autostart_video_id and not self._smoke:
            self.play_items(
                [PlayItem(video_id=self._autostart_video_id, title=self._autostart_video_id)],
                0,
            )

    # ------------------------------------------------------------------
    # Montagem da interface
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)

        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        workspace = QWidget()
        workspace_layout = QHBoxLayout(workspace)
        workspace_layout.setContentsMargins(0, 0, 0, 0)
        workspace_layout.setSpacing(0)
        root_layout.addWidget(workspace, 1)

        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)

        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(theme.SIDEBAR_WIDTH)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(12, 16, 12, 12)
        side_layout.setSpacing(4)

        # Brand
        brand_row = QWidget()
        brand_row.setObjectName("SidebarBrand")
        brand_row_layout = QHBoxLayout(brand_row)
        brand_row_layout.setContentsMargins(12, 0, 8, 0)
        brand_row_layout.setSpacing(10)

        brand_name = QLabel("YTMusic")
        brand_name.setObjectName("BrandName")

        brand_row_layout.addWidget(brand_name, 1, Qt.AlignmentFlag.AlignVCenter)
        side_layout.addWidget(brand_row)
        side_layout.addSpacing(14)

        self._nav_buttons: list[_NavButton] = []
        nav_items = [
            ("Início", "home"),
            ("Buscar", "search"),
            ("Biblioteca", "library"),
            ("Downloads", "downloads"),
        ]
        for index, (label, glyph) in enumerate(nav_items):
            button = self._make_nav(label, glyph, index)
            side_layout.addWidget(button)

        side_layout.addSpacing(8)
        self._liked_button = QPushButton("Curtidas")
        self._liked_button.setObjectName("SidebarLink")
        self._liked_button.setIcon(icons.make("heart", size=18))
        self._liked_button.setIconSize(QSize(18, 18))
        self._liked_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._liked_button.clicked.connect(self._show_liked)
        side_layout.addWidget(self._liked_button)

        side_layout.addStretch(1)

        self._settings_button = self._make_nav("Configurações", "settings", 4)
        side_layout.addWidget(self._settings_button)

        workspace_layout.addWidget(sidebar)

        # Área principal
        main_column = QWidget()
        main_column.setObjectName("MainColumn")
        main_layout = QVBoxLayout(main_column)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        topbar = QFrame()
        topbar.setObjectName("TopBar")
        topbar_layout = QHBoxLayout(topbar)
        topbar_layout.setContentsMargins(28, 10, 28, 10)
        topbar_layout.setSpacing(10)

        self._back_button = QPushButton()
        self._back_button.setObjectName("GhostIcon")
        self._back_button.setIcon(icons.make("back", size=18))
        self._back_button.setIconSize(QSize(18, 18))
        self._back_button.setFixedSize(38, 38)
        self._back_button.setToolTip("Voltar (Alt+Left)")
        self._back_button.setCursor(Qt.CursorShape.PointingHandCursor)

        self._forward_button = QPushButton()
        self._forward_button.setObjectName("GhostIcon")
        self._forward_button.setIcon(icons.make("forward", size=18))
        self._forward_button.setIconSize(QSize(18, 18))
        self._forward_button.setFixedSize(38, 38)
        self._forward_button.setToolTip("Avançar (Alt+Right)")
        self._forward_button.setCursor(Qt.CursorShape.PointingHandCursor)

        self._search_field = QFrame()
        self._search_field.setObjectName("TopSearch")
        self._search_field.setFixedHeight(36)
        self._search_field.setMinimumWidth(220)
        self._search_field.setMaximumWidth(560)
        search_field_layout = QHBoxLayout(self._search_field)
        search_field_layout.setContentsMargins(14, 0, 14, 0)
        search_field_layout.setSpacing(10)
        search_icon = QLabel()
        search_icon.setPixmap(icons.pixmap("search-muted", size=18))
        search_icon.setFixedSize(18, 18)
        search_field_layout.addWidget(search_icon, 0, Qt.AlignmentFlag.AlignVCenter)

        self._search_input = QLineEdit()
        self._search_input.setObjectName("TopSearchInput")
        self._search_input.setPlaceholderText("Buscar músicas, álbuns e artistas...")
        self._search_input.setClearButtonEnabled(True)
        self._search_input.setAccessibleName("Buscar no YouTube Music")
        search_field_layout.addWidget(self._search_input, 1)

        shortcut = QLabel("Ctrl+K")
        shortcut.setObjectName("SearchShortcut")
        search_field_layout.addWidget(shortcut, 0, Qt.AlignmentFlag.AlignVCenter)

        topbar_layout.addWidget(self._back_button)
        topbar_layout.addWidget(self._forward_button)
        topbar_layout.addSpacing(8)
        topbar_layout.addWidget(self._search_field, 1)
        topbar_layout.addStretch()
        main_layout.addWidget(topbar)

        # Páginas
        self._stack = QStackedWidget()
        self._stack.setObjectName("ContentStack")

        self.home_page = HomePage(self._artwork)
        self.search_page = SearchPage(self._runner, self._artwork)
        self.library_page = LibraryPage(self._artwork)
        self.downloads_page = DownloadsPage(self._runner, self._artwork)
        self.settings_page = SettingsPage(self._runner)

        self._stack.addWidget(self.home_page)  # 0
        self._stack.addWidget(self.search_page)  # 1
        self._stack.addWidget(self.library_page)  # 2
        self._stack.addWidget(self.downloads_page)  # 3
        self._stack.addWidget(self.settings_page)  # 4
        main_layout.addWidget(self._stack, 1)

        # Player
        self.player_bar = PlayerBar(self._artwork)
        workspace_layout.addWidget(main_column, 1)

        # Fila: painel à direita, aberto pelo botão da barra do player.
        self.queue_panel = QueuePanel(self._artwork)
        self.queue_panel.setVisible(False)
        workspace_layout.addWidget(self.queue_panel)
        root_layout.addWidget(self.player_bar)

        self._toast = Toast(root)

        self._nav_buttons[0].setChecked(True)
        self._sync_nav_history()

    def _make_nav(self, label: str, glyph: str, index: int) -> _NavButton:
        button = _NavButton(glyph, label)
        button.clicked.connect(lambda checked, i=index: self.goto(i))
        self._nav_group.addButton(button, index)
        self._nav_buttons.append(button)
        return button

    def _build_shortcuts(self) -> None:
        shortcuts: list[tuple[str, Any]] = [
            ("Ctrl+K", self._focus_search),
            ("Ctrl+F", self._focus_search),
            ("Space", self.toggle_playback),
            ("Media Play", self.toggle_playback),
            ("Media Next", self.next_track),
            ("Media Previous", self.previous_track),
            ("Ctrl+Right", self.next_track),
            ("Ctrl+Left", self.previous_track),
            ("Alt+Left", self._go_back),
            ("Alt+Right", self._go_forward),
        ]
        for key, handler in shortcuts:
            action = QAction(self)
            action.setShortcut(QKeySequence(key))
            action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
            action.triggered.connect(handler)
            self.addAction(action)

    def _connect_signals(self) -> None:
        self._search_input.returnPressed.connect(self._trigger_search)
        self._search_input.textEdited.connect(self._on_search_edited)
        self._back_button.clicked.connect(self._go_back)
        self._forward_button.clicked.connect(self._go_forward)

        self.home_page.searchRequested.connect(self._focus_search)
        self.search_page.searchRequested.connect(self._search_for)
        self.home_page.playRequested.connect(self.play_items)
        self.home_page.albumRequested.connect(self._open_home_album)
        self.home_page.openLibraryRequested.connect(lambda: self.goto(2))
        self.home_page.statusMessage.connect(self._toast_message)

        self.search_page.playRequested.connect(self.play_items)
        self.search_page.playSimilarRequested.connect(self.play_standalone)
        self.search_page.downloadRequested.connect(self.download_item)
        self.search_page.albumDownloadRequested.connect(self.download_album)
        self.search_page.statusMessage.connect(self._toast_message)

        self.library_page.playRequested.connect(self.play_items)
        self.library_page.statusMessage.connect(self._toast_message)

        self.downloads_page.statusMessage.connect(self._toast_message)
        self.downloads_page.libraryChanged.connect(self._on_download_finished)
        self.settings_page.statusMessage.connect(self._toast_message)
        self.settings_page.settingsChanged.connect(self._on_settings_changed)
        self.settings_page.volumeChanged.connect(self._on_volume_changed)

        self.player_bar.playPauseRequested.connect(self.toggle_playback)
        self.player_bar.nextRequested.connect(self.next_track)
        self.player_bar.prevRequested.connect(self.previous_track)
        self.player_bar.seekRequested.connect(self._player.seek)
        self.player_bar.volumeChanged.connect(self._on_volume_changed)
        self.player_bar.shuffleToggled.connect(self._toggle_shuffle)
        self.player_bar.repeatToggled.connect(self._cycle_repeat)
        self.player_bar.likeToggled.connect(self._toggle_like)
        self.player_bar.metadataRequested.connect(self._open_player_metadata)
        self.player_bar.moreRequested.connect(self._show_player_menu)
        self.player_bar.queueToggled.connect(self._set_queue_open)
        track_actions.enqueue.connect(self._enqueue_track)
        track_actions.playNext.connect(self._play_next)
        self.queue_panel.closeRequested.connect(lambda: self._set_queue_open(False))
        self.queue_panel.playIndexRequested.connect(self._queue_play_index)
        self.queue_panel.removeIndexRequested.connect(self._queue_remove)
        self.queue_panel.moveRequested.connect(self._queue_move)
        self.queue_panel.clearRequested.connect(self._queue_clear)

        self._player.positionChanged.connect(self.player_bar.set_position)
        self._player.durationChanged.connect(self.player_bar.set_duration)
        self._player.stateChanged.connect(self._on_player_state)
        self._player.trackChanged.connect(self._on_track_changed)
        self._player.errorRaised.connect(self._on_player_error)
        self._player.finished.connect(self._on_player_finished)

    # ------------------------------------------------------------------
    # Navegação
    # ------------------------------------------------------------------
    def goto(self, index: int) -> None:
        if not 0 <= index < self._stack.count():
            return
        self._stack.setCurrentIndex(index)
        if 0 <= index < len(self._nav_buttons):
            self._nav_buttons[index].setChecked(True)
        if index == self._history[self._history_index]:
            self._sync_nav_history()
            return
        self._history = self._history[: self._history_index + 1]
        self._history.append(index)
        self._history_index = len(self._history) - 1
        self._sync_nav_history()

    def _sync_nav_history(self) -> None:
        self._back_button.setEnabled(self._history_index > 0)
        self._forward_button.setEnabled(self._history_index < len(self._history) - 1)

    def _go_back(self) -> None:
        if self._history_index <= 0:
            return
        self._history_index -= 1
        self.goto(self._history[self._history_index])

    def _go_forward(self) -> None:
        if self._history_index >= len(self._history) - 1:
            return
        self._history_index += 1
        self.goto(self._history[self._history_index])

    def _focus_search(self) -> None:
        self.goto(1)
        self._search_input.setFocus()
        self._search_input.selectAll()

    def _on_search_edited(self, text: str) -> None:
        if not text.strip():
            self.search_page.search("")

    def _trigger_search(self) -> None:
        query = self._search_input.text().strip()
        if not query:
            self._focus_search()
            return
        self._search_for(query)

    def _search_for(self, query: str) -> None:
        self._search_input.setText(query)
        self.goto(1)
        self.search_page.search(query)

    # ------------------------------------------------------------------
    # Reprodução
    # ------------------------------------------------------------------
    def play_items(self, items: list[PlayItem], index: int) -> None:
        if not items or not (0 <= index < len(items)):
            return
        self._radio_mode = False
        self._radio_next = None
        self._radio_token += 1  # descarta qualquer busca de parecida em andamento
        self._queue = list(items)
        self._queue_index = index
        self._player.play(self._queue[self._queue_index])
        self._sync_like_state()

    def play_standalone(self, item: PlayItem) -> None:
        """Toca uma faixa avulsa; depois dela vêm músicas parecidas, não a lista da busca."""
        # O modo rádio liga antes de tocar: assim a pré-busca da parecida já começa.
        self._radio_token += 1
        self._radio_next = None
        self._radio_mode = True
        self._queue = [item]
        self._queue_index = 0
        self._player.play(item)
        self._sync_like_state()

    def _play_similar(self) -> None:
        """Busca a rádio da faixa atual (fora da UI) e toca a primeira parecida elegível."""
        if not (0 <= self._queue_index < len(self._queue)):
            return
        seed = self._queue[self._queue_index]
        if not seed.video_id:
            self._player.stop()
            return
        ready = self._radio_next
        self._radio_next = None
        if ready and ready[0] == seed.video_id and ready[1].video_id not in self._similar.recent:
            # A parecida já foi escolhida enquanto a faixa atual tocava: troca na hora.
            self._queue.append(ready[1])
            self._queue_index = len(self._queue) - 1
            self._player.play(ready[1])
            self._sync_like_state()
            return
        self._radio_token += 1
        token = self._radio_token

        def on_result(candidates: Any) -> None:
            if token != self._radio_token or not self._radio_mode:
                return  # o usuário já escolheu outra coisa
            track = self._similar.pick(candidates, seed.video_id)
            if track is None:
                self._toast_message("Não achei uma música parecida.")
                self._player.stop()
                return
            item = from_api_track(track)
            self._queue.append(item)
            self._queue_index = len(self._queue) - 1
            self._player.play(item)
            self._sync_like_state()

        def on_error(_message: str) -> None:
            if token == self._radio_token:
                self._toast_message("Não consegui buscar uma música parecida agora.")

        self._runner.run(
            lambda: ytmusic.get_radio_tracks(seed.video_id),
            on_result=on_result,
            on_error=on_error,
        )

    def _prefetch_next(self) -> None:
        """Enquanto a faixa toca, prepara a próxima para o pulo ser rápido."""
        if not (0 <= self._queue_index < len(self._queue)):
            return
        prefetch = getattr(self._player, "prefetch", None)
        if prefetch is None:
            return
        nxt = self._queue_index + 1
        if nxt < len(self._queue):
            if not self._shuffle or self._radio_mode:
                prefetch(self._queue[nxt])
            return
        if not (self._radio_mode and settings.auto_similar):
            if self._repeat == "all" and self._queue:
                prefetch(self._queue[0])
            return
        seed = self._queue[self._queue_index]
        if not seed.video_id or (self._radio_next and self._radio_next[0] == seed.video_id):
            return
        token = self._radio_token

        def on_result(candidates: Any) -> None:
            if token != self._radio_token or not self._radio_mode:
                return
            current = (
                self._queue[self._queue_index]
                if 0 <= self._queue_index < len(self._queue)
                else None
            )
            if current is None or current.video_id != seed.video_id:
                return
            track = self._similar.pick(candidates, seed.video_id)
            if track is None:
                return
            item = from_api_track(track)
            self._radio_next = (seed.video_id, item)
            prefetch(item)

        self._runner.run(
            lambda: ytmusic.get_radio_tracks(seed.video_id),
            on_result=on_result,
            on_error=lambda _msg: None,
        )

    def toggle_playback(self) -> None:
        if not self._player.current():
            if self._queue and 0 <= self._queue_index < len(self._queue):
                self._player.play(self._queue[self._queue_index])
            elif self._queue:
                radio = self._radio_mode
                self.play_items(self._queue, 0)
                self._radio_mode = radio
            return
        self._player.toggle_pause()

    def next_track(self, auto: bool = False) -> None:
        if not self._queue:
            return
        if self._repeat == "one" and auto:
            self._player.play(self._queue[self._queue_index])
            return
        if self._radio_mode:
            # Faixa avulsa: avança pelo histórico da rádio e, no fim dele, pede outra parecida.
            if self._queue_index + 1 < len(self._queue):
                self._queue_index += 1
                self._player.play(self._queue[self._queue_index])
                self._sync_like_state()
            elif settings.auto_similar:
                self._play_similar()
            else:
                self._player.stop()
            return
        if self._shuffle and len(self._queue) > 1:
            choices = [i for i in range(len(self._queue)) if i != self._queue_index]
            self._queue_index = random.choice(choices)
        else:
            next_index = self._queue_index + 1
            if next_index >= len(self._queue):
                if self._repeat == "all":
                    next_index = 0
                else:
                    self._player.stop()
                    return
            self._queue_index = next_index
        self._player.play(self._queue[self._queue_index])
        self._sync_like_state()

    def previous_track(self) -> None:
        if not self._queue:
            return
        if self._player.position_ms > 3000:
            self._player.seek(0)
            return
        if self._radio_mode:
            if self._queue_index == 0:
                self._player.seek(0)
                return
            self._queue_index -= 1
        elif self._shuffle and len(self._queue) > 1:
            choices = [i for i in range(len(self._queue)) if i != self._queue_index]
            self._queue_index = random.choice(choices)
        else:
            self._queue_index = (self._queue_index - 1) % len(self._queue)
        self._player.play(self._queue[self._queue_index])
        self._sync_like_state()

    def _on_player_state(self, state: str) -> None:
        self.player_bar.set_playing(state == "playing")
        if state == "error":
            self.player_bar.set_playing(False)

    def _on_player_finished(self) -> None:
        # Fim natural da faixa (sinal EndOfMedia do player).
        if self._player.current():
            self.next_track(auto=True)

    def _on_track_changed(self, item: object) -> None:
        if isinstance(item, PlayItem):
            self._similar.remember(item.video_id)
            self._prefetch_next()
            self._refresh_queue_panel()
            self.player_bar.set_track(item)
            self._sync_like_state()
            self._register_play(item)

    def _on_player_error(self, message: str) -> None:
        broken = self._player.current()
        if broken and broken in self._queue:
            # remove faixa quebrada da fila para não travar a navegação
            broken_index = self._queue.index(broken)
            self._queue.pop(broken_index)
            if self._queue:
                if broken_index < self._queue_index:
                    self._queue_index -= 1
                self._queue_index = min(self._queue_index, len(self._queue) - 1)
        self._toast_message(message)
        self._refresh_queue_panel()
        if broken and self._radio_mode and self._queue:
            # Parecida indisponível: tenta outra em vez de parar a rádio.
            self.next_track(auto=True)

    def _register_play(self, item: PlayItem) -> None:
        """Registra a reprodução no histórico local (melhor esforço)."""

        def work() -> None:
            track_id = item.track_id or self._ensure_track_id(item) or 0
            if not track_id:
                return
            path = Path(item.local_path) if item.local_path else None
            history = getattr(library, "add_playback_history", None)
            if history is not None:
                history(track_id, duration_played=0, completed=False, source="desktop")
            elif path is not None and path.is_file():
                library.update_track_file(
                    track_id, path, 0, "", 0, download_dir=settings.download_dir
                )

        self._runner.run(work, on_error=lambda _msg: None)

    def _ensure_track_id(self, item: PlayItem) -> int | None:
        """ID local da faixa, criando o registro quando ainda não existe."""
        existing = library.get_track_by_source_id(item.video_id)
        if existing is not None:
            return int(existing.id or 0)
        return library.ensure_track(
            source_id=item.video_id,
            title=item.title,
            artist=item.artist or "Artista desconhecido",
            album=item.album or "",
            thumbnail_url=item.thumbnail_url,
            duration_seconds=int(item.duration or 0),
        )

    # ------------------------------------------------------------------
    # Fila / contexto / curtir
    # ------------------------------------------------------------------
    def _enqueue_track(self, item: PlayItem) -> None:
        if not (0 <= self._queue_index < len(self._queue)):
            self.play_items([item], 0)  # nada tocando: a fila começa por ela
            return
        self._queue.append(item)
        self._toast_message(f"Adicionado à fila: {item.title}")
        self._queue_changed()

    def _play_next(self, item: PlayItem) -> None:
        """Coloca a faixa logo depois da atual."""
        if not (0 <= self._queue_index < len(self._queue)):
            self.play_items([item], 0)
            return
        self._queue.insert(self._queue_index + 1, item)
        self._toast_message(f"Toca a seguir: {item.title}")
        self._queue_changed()

    # ------------------------------------------------------------------
    # Painel da fila
    # ------------------------------------------------------------------
    def _set_queue_open(self, opened: bool) -> None:
        self.queue_panel.setVisible(opened)
        self.player_bar.set_queue_open(opened)
        if opened:
            self._refresh_queue_panel()

    def _refresh_queue_panel(self) -> None:
        if not self.queue_panel.isVisible():
            return
        self.queue_panel.set_queue(
            self._queue, self._queue_index, radio=self._radio_mode, shuffle=self._shuffle
        )

    def _queue_changed(self) -> None:
        """A fila mudou: atualiza o painel e prepara a nova próxima faixa."""
        self._refresh_queue_panel()
        self._prefetch_next()

    def _queue_play_index(self, index: int) -> None:
        if not (0 <= index < len(self._queue)) or index == self._queue_index:
            return
        self._queue_index = index
        self._player.play(self._queue[index])
        self._sync_like_state()

    def _queue_remove(self, index: int) -> None:
        if not (0 <= index < len(self._queue)) or index == self._queue_index:
            return
        self._queue.pop(index)
        if index < self._queue_index:
            self._queue_index -= 1
        self._queue_changed()

    def _queue_move(self, source: int, target: int) -> None:
        # Só reordena as próximas: a atual e o que já tocou ficam onde estão.
        low = self._queue_index + 1
        if not (low <= source < len(self._queue) and low <= target < len(self._queue)):
            return
        item = self._queue.pop(source)
        self._queue.insert(target, item)
        self._queue_changed()

    def _queue_clear(self) -> None:
        if 0 <= self._queue_index < len(self._queue):
            del self._queue[self._queue_index + 1 :]
            self._queue_changed()

    def _toggle_shuffle(self, enabled: bool) -> None:
        self._shuffle = enabled
        self.player_bar.set_shuffle(enabled)
        self._refresh_queue_panel()
        state = "ativada" if enabled else "desativada"
        self._toast_message(f"Ordem aleatória {state}")

    def _cycle_repeat(self) -> None:
        order = ["off", "all", "one"]
        self._repeat = order[(order.index(self._repeat) + 1) % len(order)]
        self.player_bar.set_repeat_mode(self._repeat)
        labels = {"off": "Repetição desligada", "all": "Repetir fila", "one": "Repetir faixa"}
        self._toast_message(labels[self._repeat])

    def _toggle_like(self) -> None:
        current = self._player.current()
        if not current:
            self._toast_message("Nada tocando para curtir.")
            return

        def work() -> bool:
            track_id = self._ensure_track_id(current)
            if not track_id:
                raise RuntimeError("não foi possível registrar a faixa")
            return bool(library.toggle_like(track_id))

        def done(is_favorite: bool) -> None:
            if is_favorite:
                self._liked_ids.add(current.video_id)
                self._toast_message("Salvo em Músicas curtidas")
            else:
                self._liked_ids.discard(current.video_id)
                self._toast_message("Removido de Músicas curtidas")
            self.player_bar.set_liked(is_favorite)
            self.library_page.reload()
            self.home_page.reload()

        self._runner.run(work, on_result=done, on_error=lambda m: self._toast_message(m))

    def _sync_like_state(self) -> None:
        current = self._player.current()
        if not current:
            self.player_bar.set_liked(False)
            return
        try:
            track = library.get_track_by_source_id(current.video_id)
        except Exception:  # noqa: BLE001 - curtida nunca derruba a UI
            track = None
        liked = bool(track is not None and getattr(track, "is_liked", False))
        if liked:
            self._liked_ids.add(current.video_id)
        else:
            self._liked_ids.discard(current.video_id)
        self.player_bar.set_liked(liked)

    def _show_liked(self) -> None:
        self.goto(2)
        self.library_page.show_liked()

    def _show_recent(self) -> None:
        self.goto(2)
        self.library_page.show_recent()

    def _open_home_album(self, album_id: int) -> None:
        """Álbum da grade da Início → detalhe na Biblioteca."""
        self.goto(2)
        self.library_page.reveal_album(album_id)

    def _open_album_by_id(self, album_id: str) -> None:
        """Abre o álbum do catálogo na página de busca (sem trocar a fila)."""
        if not album_id:
            return
        self._show_search_album(album_id)

    def _show_search_album(self, browse_id: str) -> None:
        """Pede à busca que abra o álbum, mantendo a fila atual intacta."""
        if not browse_id:
            return
        self.goto(1)
        opener = getattr(self.search_page, "open_album", None)
        if callable(opener):
            opener(browse_id)
            return
        self._run_search(lambda: ytmusic.get_album(browse_id))

    def _run_search(self, fn: Any) -> None:
        self._toast_message("Abrindo álbum...")
        self._runner.run(fn, on_error=lambda m: self._toast_message(f"Não foi possível abrir: {m}"))

    def _open_player_metadata(self, kind: str) -> None:
        current = self._player.current()
        if current is None:
            return
        if kind == "artist":
            if current.artist_id:
                self._open_search_artist(current)
            elif current.artist:
                self._search_for(current.artist)
        elif kind == "album":
            if current.album_id:
                self._open_album_by_id(current.album_id)
            elif current.album:
                self._search_for(" ".join(filter(None, (current.album, current.artist))))

    def _show_player_menu(self, position: QPoint) -> None:
        """Menu de contexto da faixa em reprodução (botão ⋯ da barra)."""
        current = self._player.current()
        menu = QMenu(self)
        if current is None:
            action = menu.addAction("Nada tocando")
            action.setEnabled(False)
            menu.exec(position)
            return

        copy = menu.addAction("Copiar link")
        copy.triggered.connect(lambda: self._copy_link(current))

        album = menu.addAction("Abrir álbum")
        album.setEnabled(bool(current.album_id))
        album.triggered.connect(lambda: self._open_album_by_id(current.album_id))

        artist = menu.addAction("Abrir artista")
        artist.setEnabled(bool(current.artist_id or current.video_id))
        artist.triggered.connect(lambda: self._open_search_artist(current))

        menu.addSeparator()
        download = menu.addAction("Baixar esta faixa")
        download.triggered.connect(lambda: self.download_item(current))

        menu.addSeparator()
        queue = menu.addAction("Adicionar à fila")
        queue.triggered.connect(lambda: self._enqueue_track(current))

        reveal = menu.addAction("Mostrar arquivo baixado")
        reveal.setEnabled(bool(current.local_path and Path(current.local_path).is_file()))
        reveal.triggered.connect(lambda: self._reveal_local_file(current))

        menu.exec(position)

    def _copy_link(self, item: PlayItem) -> None:
        from PySide6.QtWidgets import QApplication

        url = watch_url(item.video_id)
        QApplication.clipboard().setText(url)
        self._toast_message("Link copiado")

    def _open_search_artist(self, item: PlayItem) -> None:
        if item.artist_id:
            self.goto(1)
            self.search_page.open_artist(item.artist_id)
            return
        self._toast_message("Não foi possível identificar o artista desta faixa.")

    def _reveal_local_file(self, item: PlayItem) -> None:
        path = Path(item.local_path)
        if not path.is_file():
            self._toast_message("O arquivo não está mais no disco.")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))

    # ------------------------------------------------------------------
    # Downloads
    # ------------------------------------------------------------------
    def download_item(self, item: PlayItem) -> None:
        ok = self._enqueue(item)
        if not ok:
            self._toast_message("Essa faixa já está na biblioteca ou na fila de downloads.")
            return
        self.downloads_page.refresh()
        self._toast_message(f"Download enfileirado: {item.title}")

    def download_album(self, album: Any) -> None:
        tracks = list(getattr(album, "tracks", []) or [])
        if not tracks:
            self._toast_message("Este álbum não tem faixas para baixar.")
            return

        def work() -> int:
            queued = 0
            seen: set[str] = set()
            for track in tracks:
                video_id = str(getattr(track, "video_id", "") or "")
                if not video_id or video_id in seen:
                    continue
                seen.add(video_id)
                item = PlayItem(
                    video_id=video_id,
                    title=str(getattr(track, "title", "") or "Faixa"),
                    artist=", ".join(getattr(track, "artists", []) or [])
                    or ", ".join(getattr(album, "artists", []) or []),
                    album=str(getattr(album, "title", "") or ""),
                    duration=int(getattr(track, "duration_seconds", 0) or 0),
                    thumbnail_url=str(getattr(track, "thumbnail_url", "") or ""),
                )
                if self._enqueue(item):
                    queued += 1
            return queued

        def done(queued: int) -> None:
            self.downloads_page.refresh()
            if queued:
                self._toast_message(f"{queued} faixa(s) adicionadas à fila de downloads.")
            else:
                self._toast_message(
                    "Nenhuma faixa nova para baixar (todas já estavam na fila ou na biblioteca)."
                )

        self._runner.run(work, on_result=done, on_error=lambda m: self._toast_message(m))

    def _enqueue(
        self,
        item: PlayItem,
        *,
        track_number: int | None = None,
        disc_number: int | None = None,
        album_track_count: int | None = None,
    ) -> bool:
        """Registra a faixa e agenda o download na fila persistida."""
        if not item.video_id:
            return False
        # Já em voo (ou colidiria no arquivo final) → não duplica.
        if download_manager.is_active_or_pending(
            item.video_id, title=item.title, artist=item.artist, album=item.album or ""
        ):
            return False
        track = library.get_track_by_source_id(item.video_id)
        local = str(getattr(track, "local_path", "") or "").strip() if track else ""
        if local and Path(local).is_file():
            return False
        track_id = int(track.id or 0) if track is not None else 0
        if not track_id:
            track_id = (
                library.ensure_track(
                    source_id=item.video_id,
                    title=item.title,
                    artist=item.artist or "Artista desconhecido",
                    album=item.album or "",
                    thumbnail_url=item.thumbnail_url,
                    duration_seconds=int(item.duration or 0),
                    track_number=track_number,
                    disc_number=disc_number,
                    album_track_count=album_track_count,
                )
                or 0
            )
        if not track_id:
            return False
        try:
            download_manager.queue_download(
                video_id=item.video_id,
                title=item.title,
                artist=item.artist,
                album=item.album or "",
                thumbnail_url=item.thumbnail_url,
                track_id=track_id,
                track_number=track_number,
                disc_number=disc_number,
                album_track_count=album_track_count,
            )
        except Exception as error:  # noqa: BLE001 - a mensagem vai para a UI
            self._toast_message(f"Não foi possível enfileirar: {error}")
            return False
        self._downloads_scheduler.kick()
        return True

    # ------------------------------------------------------------------
    # Volume / ajustes / utilitários
    # ------------------------------------------------------------------
    def _on_volume_changed(self, volume: int) -> None:
        self._player.set_volume(volume)
        self.player_bar.sync_volume(volume)
        from ytmusic_tui.config import settings

        if hasattr(settings, "mpv_volume"):
            settings.mpv_volume = int(volume)

    def _on_settings_changed(self) -> None:
        self.player_bar.sync_volume(self._player.volume())
        self._toast_message("Configurações salvas.")

    def _warn_interrupted(self) -> None:
        try:
            interrupted = download_manager.recover_interrupted()
        except Exception:  # noqa: BLE001 - recuperação nunca impede o app de abrir
            interrupted = 0
        if interrupted:
            self._toast_message(
                f"{interrupted} download(s) interrompido(s) foram marcados para retomar."
            )

    def _on_download_finished(self) -> None:
        self.downloads_page.refresh()
        self.library_page.reload()
        self.home_page.reload()

    def _toast_message(self, message: str) -> None:
        text = (message or "").strip()
        if not text:
            return
        self._toast.show_message(text)

    def resizeEvent(self, event: Any) -> None:  # noqa: N802 - API do Qt
        super().resizeEvent(event)
        self._toast.parent_resized()

    def closeEvent(self, event: Any) -> None:  # noqa: N802 - API do Qt
        """Encerra player, fila de downloads e banco com segurança ao fechar a janela."""
        self._downloads_scheduler.stop()
        self._player.shutdown()
        self._runner.shutdown()
        download_manager.shutdown()
        db_manager.close()
        super().closeEvent(event)
