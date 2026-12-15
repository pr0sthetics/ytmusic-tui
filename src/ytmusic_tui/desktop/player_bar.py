"""Barra de reprodução fixa na base da janela."""

from __future__ import annotations

from html import escape
from typing import Any

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ytmusic_tui.desktop import theme
from ytmusic_tui.desktop.artwork import ArtworkLoader, CoverLabel
from ytmusic_tui.desktop.models import PlayItem
from ytmusic_tui.desktop.widgets import ElidedLabel, IconButton, PlayButton


class _ClickSlider(QSlider):
    """Slider que pula diretamente para o ponto clicado (estilo player web)."""

    jumpRequested = Signal(int)

    def mousePressEvent(self, event: Any) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            # Calcula posição proporcional.
            if self.orientation() == Qt.Orientation.Horizontal:
                value = self.minimum() + (
                    self.maximum() - self.minimum()
                ) * event.position().x() / max(1, self.width())
            else:
                value = self.minimum() + (self.maximum() - self.minimum()) * (
                    self.height() - event.position().y()
                ) / max(1, self.height())
            value = int(max(self.minimum(), min(self.maximum(), round(value))))
            self.jumpRequested.emit(value)
            self.setValue(value)
            event.accept()
            return
        super().mousePressEvent(event)


class PlayerBar(QFrame):
    """Controles de transporte, seek e volume."""

    playPauseRequested = Signal()
    nextRequested = Signal()
    prevRequested = Signal()
    shuffleToggled = Signal(bool)
    repeatToggled = Signal()
    likeToggled = Signal()
    seekRequested = Signal(int)
    volumeChanged = Signal(int)
    metadataRequested = Signal(str)
    moreRequested = Signal(object)  # QPoint global
    queueToggled = Signal(bool)

    def __init__(self, loader: ArtworkLoader, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("PlayerBar")
        self.setFixedHeight(theme.PLAYER_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self._loader = loader
        self._duration = 0
        self._scrubbing = False
        self._is_playing = False
        self._muted = False
        self._volume_before_mute = 80

        # ----- faixa atual -----
        self._cover = CoverLabel(loader, 48, radius=6)
        self._cover.setObjectName("NowPlayingArt")
        self._cover.set_placeholder("music")
        self._title = ElidedLabel("Nada tocando")
        self._title.setObjectName("NowPlayingTitle")
        self._artist = QLabel("Selecione uma faixa")
        self._artist.setTextFormat(Qt.TextFormat.RichText)
        self._artist.setTextInteractionFlags(
            Qt.TextInteractionFlag.LinksAccessibleByMouse
            | Qt.TextInteractionFlag.LinksAccessibleByKeyboard
        )
        self._artist.linkActivated.connect(self.metadataRequested)
        self._artist.setObjectName("NowPlayingMeta")
        for label in (self._title, self._artist):
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

        meta = QVBoxLayout()
        meta.setContentsMargins(0, 0, 0, 0)
        meta.setSpacing(2)
        meta.addStretch(1)
        meta.addWidget(self._title)
        meta.addWidget(self._artist)
        meta.addStretch(1)

        self._heart = IconButton("heart", "Curtir", size=34)
        self._heart.setFixedSize(34, 34)
        self._heart.clicked.connect(self.likeToggled)

        left = QHBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(14)
        left.addWidget(self._cover, 0, Qt.AlignmentFlag.AlignVCenter)
        left.addLayout(meta, 1)
        left.addWidget(self._heart, 0, Qt.AlignmentFlag.AlignVCenter)

        # ----- transporte -----
        self._shuffle = IconButton("shuffle", "Aleatório", checkable=True, size=32)
        self._shuffle.setFixedSize(32, 32)
        self._shuffle.toggled.connect(self.shuffleToggled)

        self._prev = IconButton("prev", "Anterior", size=34)
        self._prev.setFixedSize(34, 34)
        self._prev.clicked.connect(self.prevRequested)

        self._play = PlayButton(diameter=38, glyph="play")
        self._play.setToolTip("Reproduzir")
        self._play.setAccessibleName("Reproduzir")
        self._play.clicked.connect(self.playPauseRequested)

        self._next = IconButton("next", "Próxima", size=34)
        self._next.setFixedSize(34, 34)
        self._next.clicked.connect(self.nextRequested)

        self._repeat = IconButton("repeat", "Repetir", size=32, checkable=True)
        self._repeat.setFixedSize(32, 32)
        self._repeat.clicked.connect(self.repeatToggled)

        transport = QHBoxLayout()
        transport.setContentsMargins(0, 0, 0, 0)
        transport.setSpacing(10)
        transport.addStretch(1)
        transport.addWidget(self._shuffle)
        transport.addWidget(self._prev)
        transport.addWidget(self._play)
        transport.addWidget(self._next)
        transport.addWidget(self._repeat)
        transport.addStretch(1)

        self._elapsed = QLabel("0:00")
        self._elapsed.setObjectName("TimeLabel")
        self._elapsed.setMinimumWidth(40)
        self._elapsed.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self._seek = _ClickSlider(Qt.Orientation.Horizontal)
        self._seek.setObjectName("SeekSlider")
        self._seek.setRange(0, 0)
        self._seek.setCursor(Qt.CursorShape.PointingHandCursor)
        self._seek.sliderPressed.connect(self._on_scrub_start)
        self._seek.sliderReleased.connect(self._on_scrub_end)
        self._seek.sliderMoved.connect(self._on_scrub_move)
        self._seek.jumpRequested.connect(self._on_jump)

        self._total = QLabel("0:00")
        self._total.setObjectName("TimeLabel")
        self._total.setMinimumWidth(40)
        self._total.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        seek_row = QHBoxLayout()
        seek_row.setContentsMargins(0, 0, 0, 0)
        seek_row.setSpacing(10)
        seek_row.addWidget(self._elapsed)
        seek_row.addWidget(self._seek, 1)
        seek_row.addWidget(self._total)

        center = QVBoxLayout()
        center.setContentsMargins(0, 0, 0, 0)
        center.setSpacing(3)
        center.addLayout(transport)
        center.addLayout(seek_row)

        # ----- volume / mais -----
        self._volume_icon = IconButton("volume", "Silenciar", size=32)
        self._volume_icon.setFixedSize(32, 32)
        self._volume_icon.clicked.connect(self._toggle_mute)

        self._volume = _ClickSlider(Qt.Orientation.Horizontal)
        self._volume.setObjectName("VolumeSlider")
        self._volume.setRange(0, 100)
        self._volume.setValue(80)
        self._volume.setFixedWidth(100)
        self._volume.setCursor(Qt.CursorShape.PointingHandCursor)
        self._volume.valueChanged.connect(self._on_volume)

        self._queue = IconButton("queue", "Fila", checkable=True, size=32)
        self._queue.setFixedSize(32, 32)
        self._queue.toggled.connect(self.queueToggled)

        self._more = IconButton("more", "Mais opções da faixa atual", size=32)
        self._more.setFixedSize(32, 32)
        self._more.clicked.connect(self._emit_more)

        right = QHBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(8)
        right.addStretch(1)
        right.addWidget(self._queue)
        right.addSpacing(6)
        right.addWidget(self._volume_icon)
        right.addWidget(self._volume)
        right.addSpacing(6)
        right.addWidget(self._more)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(18, 6, 18, 6)
        outer.setSpacing(24)
        track_controls = QWidget()
        track_controls.setMinimumWidth(194)
        track_controls.setLayout(left)
        volume_controls = QWidget()
        volume_controls.setMinimumWidth(194)
        volume_controls.setLayout(right)

        outer.addWidget(track_controls, 3)
        outer.addLayout(center, 5)
        outer.addWidget(volume_controls, 3)

    # ------------------------------------------------------------------ API
    def set_track(self, item: PlayItem | None) -> None:
        """Atualiza capa, título e artista exibidos."""
        if item is None:
            self._title.setText("Nada tocando")
            self._artist.setText("Selecione uma faixa")
            self._artist.setToolTip("")
            self._cover.set_placeholder("music")
            return
        self._title.setText(item.title or "Faixa sem nome")
        self._title.setToolTip(item.title or "")
        links = [
            f'<a href="{kind}" style="color:{theme.MUTED}">{escape(name)}</a>'
            for kind, name in (("artist", item.artist), ("album", item.album))
            if name
        ]
        self._artist.setText(" · ".join(links) or "Artista desconhecido")
        self._artist.setToolTip(item.subtitle)
        self._cover.set_cover(item.thumbnail_url or "", item.video_id or item.title)

    def set_playing(self, playing: bool) -> None:
        self._is_playing = bool(playing)
        self._play.set_glyph("pause" if playing else "play")
        self._play.setToolTip("Pausar" if playing else "Reproduzir")
        self._play.setAccessibleName(self._play.toolTip())

    def sync_playing(self, playing: bool) -> None:
        self.set_playing(playing)

    def sync_repeat(self, mode: str) -> None:
        glyph = "repeat-one" if mode == "one" else "repeat"
        active = mode != "off"
        color = theme.ACCENT if active else theme.MUTED
        self._repeat.blockSignals(True)
        self._repeat.setChecked(active)
        self._repeat.blockSignals(False)
        self._repeat.set_icon_name(glyph, color)
        self._repeat.setToolTip(
            {"off": "Repetir: desligado", "all": "Repetir: fila", "one": "Repetir: faixa"}.get(
                mode, "Repetir"
            )
        )

    def sync_like(self, liked: bool) -> None:
        enabled = bool(liked)
        self._heart.set_icon_name("heart", theme.ACCENT if enabled else theme.MUTED)
        self._heart.setToolTip("Remover dos favoritos" if enabled else "Curtir")

    def sync_shuffle(self, enabled: bool) -> None:
        checked = bool(enabled)
        self._shuffle.blockSignals(True)
        self._shuffle.setChecked(checked)
        self._shuffle.blockSignals(False)
        self._shuffle.set_icon_name("shuffle", theme.ACCENT if checked else theme.MUTED)

    def sync_volume(self, volume: int) -> None:
        vol = max(0, min(100, int(volume)))
        self._volume.blockSignals(True)
        self._volume.setValue(vol)
        self._volume.blockSignals(False)
        self._update_volume_icon(vol)

    def sync_position(self, position: float, duration: float) -> None:
        self._duration = max(0, int(duration))
        self._seek.blockSignals(True)
        self._seek.setRange(0, self._duration)
        if not self._scrubbing:
            self._seek.setValue(max(0, min(self._duration, int(position))))
            self._elapsed.setText(_format_time(position))
        self._seek.blockSignals(False)
        self._total.setText(_format_time(duration))

    def set_position(self, position: float, duration: float) -> None:
        """Posição/duração em segundos (contrato de ``AudioPlayer.positionChanged``)."""
        self.sync_position(float(position), float(duration))

    def set_duration(self, duration: float) -> None:
        """Duração em segundos (contrato de ``AudioPlayer.durationChanged``)."""
        self._duration = max(0, int(float(duration)))
        self._seek.setRange(0, self._duration)
        self._total.setText(_format_time(self._duration))

    def set_repeat_mode(self, mode: str) -> None:
        self.sync_repeat(mode)

    def set_liked(self, liked: bool) -> None:
        self.sync_like(liked)

    def set_shuffle(self, enabled: bool) -> None:
        self.sync_shuffle(enabled)

    def set_volume(self, volume: int) -> None:
        self.sync_volume(volume)

    # ----------------------------------------------------------------- events
    def _on_scrub_start(self) -> None:
        self._scrubbing = True

    def _on_scrub_move(self, value: int) -> None:
        self._elapsed.setText(_format_time(value))

    def _on_scrub_end(self) -> None:
        self._scrubbing = False
        self.seekRequested.emit(int(self._seek.value()))

    def _on_jump(self, value: int) -> None:
        # Clique direto (não é drag): emite seek.
        if not self._scrubbing:
            self.seekRequested.emit(int(value))

    def _on_volume(self, value: int) -> None:
        if value > 0:
            self._muted = False
            self._volume_before_mute = int(value)
        self._update_volume_icon(value)
        self.volumeChanged.emit(int(value))

    def _toggle_mute(self) -> None:
        if self._muted:
            self._muted = False
            restored = max(1, self._volume_before_mute)
            self.sync_volume(restored)
            self.volumeChanged.emit(restored)
        else:
            current = int(self._volume.value())
            if current > 0:
                self._volume_before_mute = current
            self._muted = True
            self.sync_volume(0)
            self.volumeChanged.emit(0)
        self._volume_icon.setToolTip("Ativar som" if self._muted else "Silenciar")

    def _update_volume_icon(self, value: int) -> None:
        if value <= 0:
            glyph = "volume-mute"
        elif value < 50:
            glyph = "volume-low"
        else:
            glyph = "volume"
        self._volume_icon.set_icon_name(glyph, theme.MUTED)

    def set_queue_open(self, opened: bool) -> None:
        """Sincroniza o botão da fila sem reemitir o sinal."""
        self._queue.blockSignals(True)
        self._queue.setChecked(opened)
        self._queue.blockSignals(False)

    def _emit_more(self) -> None:
        self.moreRequested.emit(self._more.mapToGlobal(QPoint(0, self._more.height())))


def _format_time(seconds: float) -> str:
    total = int(max(0.0, seconds))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"
