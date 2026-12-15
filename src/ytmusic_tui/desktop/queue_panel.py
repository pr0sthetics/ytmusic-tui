"""Painel da fila de reprodução (lateral direita, aberto pelo botão do player).

Mostra a faixa atual e as próximas. Cada próxima pode ser tocada (clique),
subir/descer de posição ou sair da fila. O painel não guarda estado: a janela
principal é dona da fila e chama :meth:`QueuePanel.set_queue` a cada mudança.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ytmusic_tui.desktop import icons, theme
from ytmusic_tui.desktop.artwork import ArtworkLoader, CoverLabel
from ytmusic_tui.desktop.models import PlayItem
from ytmusic_tui.desktop.widgets import ElidedLabel

__all__ = ["QueuePanel"]

QUEUE_PANEL_WIDTH = 340


class _QueueRow(QFrame):
    """Uma linha da fila: capa, título/artista e ações."""

    playRequested = Signal(int)
    removeRequested = Signal(int)
    moveRequested = Signal(int, int)

    def __init__(
        self,
        loader: ArtworkLoader,
        index: int,
        item: PlayItem,
        *,
        current: bool,
        can_up: bool,
        can_down: bool,
        history: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("TrackRow")
        self.setProperty("playing", current)
        self._index = index
        self._clickable = not current
        if not current:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setToolTip("Tocar agora")

        cover = CoverLabel(loader, 36, icon_name="music", radius=3, parent=self)
        cover.set_cover(item.thumbnail_url, item.title)

        title = ElidedLabel(item.title or "Sem título")
        title.setObjectName("TrackTitle")
        meta = ElidedLabel(item.artist or "")
        meta.setObjectName("TrackMeta")
        for label in (title, meta):
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(1)
        text.addWidget(title)
        text.addWidget(meta)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 6, 6, 6)
        layout.setSpacing(10)
        layout.addWidget(cover)
        layout.addLayout(text, 1)

        if current:
            return

        def action(label: str, tip: str, enabled: bool = True) -> QPushButton:
            button = QPushButton(label)
            button.setObjectName("TrackAction")
            button.setToolTip(tip)
            button.setFixedSize(26, 26)
            button.setEnabled(enabled)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            layout.addWidget(button)
            return button

        if history:
            self.setToolTip("Tocar de novo")
        else:
            action("↑", "Subir na fila", can_up).clicked.connect(
                lambda: self.moveRequested.emit(self._index, self._index - 1)
            )
            action("↓", "Descer na fila", can_down).clicked.connect(
                lambda: self.moveRequested.emit(self._index, self._index + 1)
            )
        remove = action("", "Tirar da lista" if history else "Tirar da fila")
        remove.setIcon(icons.icon("close", theme.MUTED, 14))
        remove.clicked.connect(lambda: self.removeRequested.emit(self._index))

    def mouseReleaseEvent(self, event: Any) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton and self._clickable:
            self.playRequested.emit(self._index)
        super().mouseReleaseEvent(event)


class QueuePanel(QFrame):
    """Lista da fila com ações de edição."""

    playIndexRequested = Signal(int)
    removeIndexRequested = Signal(int)
    moveRequested = Signal(int, int)
    clearRequested = Signal()
    closeRequested = Signal()

    def __init__(self, loader: ArtworkLoader, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("QueuePanel")
        self.setFixedWidth(QUEUE_PANEL_WIDTH)
        self._loader = loader

        title = QLabel("Fila")
        title.setObjectName("SectionTitle")

        self._clear = QPushButton("Limpar")
        self._clear.setObjectName("GhostButton")
        self._clear.setToolTip("Tirar todas as próximas da fila")
        self._clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear.clicked.connect(self.clearRequested)

        close = QPushButton()
        close.setObjectName("GhostIcon")
        close.setIcon(icons.icon("close", theme.MUTED, 16))
        close.setFixedSize(32, 32)
        close.setToolTip("Fechar a fila")
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.clicked.connect(self.closeRequested)

        header = QHBoxLayout()
        header.setContentsMargins(16, 14, 10, 8)
        header.setSpacing(8)
        header.addWidget(title, 1)
        header.addWidget(self._clear)
        header.addWidget(close)

        self._body = QWidget()
        self._body.setObjectName("QueueBody")
        self._list = QVBoxLayout(self._body)
        self._list.setContentsMargins(10, 0, 10, 12)
        self._list.setSpacing(2)

        scroll = QScrollArea()
        scroll.setObjectName("PageScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(self._body)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(header)
        layout.addWidget(scroll, 1)

    def set_queue(
        self,
        items: list[PlayItem],
        current: int,
        *,
        radio: bool = False,
        shuffle: bool = False,
    ) -> None:
        """Redesenha a lista: faixa atual e as próximas."""
        while self._list.count():
            child = self._list.takeAt(0)
            widget = child.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

        if not (0 <= current < len(items)):
            self._clear.setEnabled(False)
            self._list.addWidget(self._note("A fila está vazia. Toque uma música para começar."))
            self._list.addStretch(1)
            return

        self._list.addWidget(self._section("TOCANDO AGORA"))
        self._list.addWidget(
            _QueueRow(
                self._loader, current, items[current], current=True, can_up=False, can_down=False
            )
        )

        upcoming = range(current + 1, len(items))
        self._clear.setEnabled(len(upcoming) > 0)
        self._list.addSpacing(10)
        self._list.addWidget(self._section(f"A SEGUIR ({len(upcoming)})"))
        if shuffle and len(upcoming) > 1 and not radio:
            self._list.addWidget(self._note("Aleatório ligado: a próxima é sorteada."))
        for index in upcoming:
            row = _QueueRow(
                self._loader,
                index,
                items[index],
                current=False,
                can_up=index > current + 1,
                can_down=index < len(items) - 1,
            )
            row.playRequested.connect(self.playIndexRequested)
            row.removeRequested.connect(self.removeIndexRequested)
            row.moveRequested.connect(self.moveRequested)
            self._list.addWidget(row)

        if radio:
            self._list.addWidget(self._note("Depois disso, o app continua com músicas parecidas."))
        elif not upcoming:
            self._list.addWidget(
                self._note(
                    "Nada na fila. Use “Adicionar à fila” no ⋯ ou no botão direito de uma música."
                )
            )

        if current > 0:
            # Mais recente primeiro: a que acabou de tocar fica no topo da seção.
            self._list.addSpacing(10)
            self._list.addWidget(self._section(f"JÁ TOCADAS ({current})"))
            for index in range(current - 1, -1, -1):
                row = _QueueRow(
                    self._loader,
                    index,
                    items[index],
                    current=False,
                    can_up=False,
                    can_down=False,
                    history=True,
                )
                row.setProperty("history", True)
                row.playRequested.connect(self.playIndexRequested)
                row.removeRequested.connect(self.removeIndexRequested)
                self._list.addWidget(row)
        self._list.addStretch(1)

    @staticmethod
    def _section(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("TrackListHeaderLabel")
        label.setContentsMargins(4, 6, 0, 4)
        return label

    @staticmethod
    def _note(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("Faint")
        label.setWordWrap(True)
        label.setContentsMargins(4, 8, 4, 4)
        return label
