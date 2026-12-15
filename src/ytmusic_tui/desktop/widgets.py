"""Widgets reutilizáveis do app desktop.

Contém: botões, cards, cabeçalhos, listas de faixas, estados vazios e toast.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import (
    QEvent,
    QObject,
    QPoint,
    QRect,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLayoutItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ytmusic_tui.desktop import icons, theme
from ytmusic_tui.desktop.artwork import ArtworkLoader, CoverLabel


def _format_duration(seconds: float | None) -> str:
    if not seconds:
        return ""
    total = int(max(0.0, float(seconds)))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def _soft_shadow(parent: QWidget, *, blur: int = 28, y: int = 8, alpha: int = 70) -> None:
    effect = QGraphicsDropShadowEffect(parent)
    effect.setBlurRadius(blur)
    effect.setOffset(0, y)
    effect.setColor(QColor(0, 0, 0, alpha))
    parent.setGraphicsEffect(effect)


def refresh_style(widget: QWidget) -> None:
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


def make_icon_label(name: str, size: int = 20, color: str | QColor | None = None) -> QLabel:
    """Label quadrado com um ícone vetorial (estados vazios, toast)."""
    label = QLabel()
    label.setFixedSize(size, size)
    label.setPixmap(icons.pixmap(name, size, color if color is not None else theme.MUTED))
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return label


# ---------------------------------------------------------------------------
# Buttons
# ---------------------------------------------------------------------------


class IconButton(QPushButton):
    """Botão de ícone com variante e tamanho consistentes."""

    def __init__(
        self,
        icon_name: str = "",
        tooltip_or_size: object = None,
        *,
        tooltip: str = "",
        tip: str = "",
        size: int = 36,
        icon_size: int = 18,
        box: int | None = None,
        color: str | QColor | None = None,
        variant: str = "ghost",
        checkable: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        # Compat: IconButton("heart", "Curtir", size=34) (tooltip posicional)
        if isinstance(tooltip_or_size, str) and not tooltip and not tip:
            tooltip = tooltip_or_size
        elif isinstance(tooltip_or_size, int) and box is None:
            # Compat legado: segundo arg numérico era tamanho/box.
            size = tooltip_or_size

        if tip and not tooltip:
            tooltip = tip

        # Compat: algumas chamadas usam size=icon_size e box=lado do botão.
        if box is not None:
            button_size = int(box)
            # Se icon_size não foi explicitado de forma "nova", preserva o size como icon_size.
            if icon_size == 18 and size != 36:
                icon_size = int(size)
        else:
            button_size = int(size)

        super().__init__(parent)
        self._icon_name = icon_name
        self._icon_size = int(icon_size)
        self._variant = variant
        self._base_color = QColor(theme.INK)
        self._hover_color = QColor(theme.INK)
        self._active_color = QColor(theme.ACCENT)
        if color is not None:
            self._base_color = QColor(color)
            self._hover_color = QColor(color)
        self.setObjectName("IconButton")
        self.setProperty("variant", variant)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setCheckable(checkable)
        self.setFixedSize(button_size, button_size)
        self.setIconSize(QSize(self._icon_size, self._icon_size))
        if tooltip:
            self.setToolTip(tooltip)
        self._sync_icon()
        self.toggled.connect(lambda _checked: self._sync_icon())

    def set_icon_name(self, name: str, color: str | QColor | None = None) -> None:
        self._icon_name = name
        if color is not None:
            self._base_color = QColor(color)
        self._sync_icon()

    def set_colors(
        self,
        *,
        base: str | QColor | None = None,
        hover: str | QColor | None = None,
        active: str | QColor | None = None,
    ) -> None:
        if base is not None:
            self._base_color = QColor(base)
        if hover is not None:
            self._hover_color = QColor(hover)
        if active is not None:
            self._active_color = QColor(active)
        self._sync_icon()

    def _current_color(self) -> QColor:
        if self.isChecked():
            return QColor(self._active_color)
        if self.underMouse() and self.isEnabled():
            return QColor(self._hover_color)
        if not self.isEnabled():
            color = QColor(self._base_color)
            color.setAlpha(110)
            return color
        return QColor(self._base_color)

    def _sync_icon(self) -> None:
        if self._icon_name:
            self.setIcon(icons.icon(self._icon_name, self._current_color(), self._icon_size))
        else:
            self.setIcon(icons.icon("music", QColor(0, 0, 0, 0), self._icon_size))

    def enterEvent(self, event: Any) -> None:  # type: ignore[override]
        self._sync_icon()
        super().enterEvent(event)

    def leaveEvent(self, event: Any) -> None:  # type: ignore[override]
        self._sync_icon()
        super().leaveEvent(event)

    def changeEvent(self, event: Any) -> None:  # type: ignore[override]
        super().changeEvent(event)
        if event.type() in (QEvent.Type.EnabledChange, QEvent.Type.PaletteChange):
            self._sync_icon()


class PlayButton(QAbstractButton):
    """Botão de play quadrado com desenho vetorial (não depende de ícone externo)."""

    def __init__(
        self,
        diameter: int = 46,
        glyph: str = "play",
        *,
        with_shadow: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        # compat: allow PlayButton(parent) or PlayButton(diameter, parent)
        if isinstance(diameter, QWidget):
            parent = diameter
            diameter = 46
        super().__init__(parent)
        self._diameter = int(diameter)
        self._glyph = glyph  # play | pause
        self._hover = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(self._diameter, self._diameter)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        if with_shadow:
            _soft_shadow(self, blur=24, y=8, alpha=120)

    def set_glyph(self, glyph: str) -> None:
        self._glyph = glyph
        self.update()

    def sizeHint(self) -> QSize:  # type: ignore[override]
        return QSize(self._diameter, self._diameter)

    def enterEvent(self, event: Any) -> None:  # type: ignore[override]
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: Any) -> None:  # type: ignore[override]
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event: Any) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self.rect().adjusted(1, 1, -1, -1)

        bg = QColor(theme.ACCENT_HOVER if self._hover else theme.ACCENT)
        if self.isDown():
            bg = bg.darker(115)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)
        # Cantos retos (regra square): era drawRoundedRect 5px — a TUI não
        # tem nenhum raio e o DESIGN.md proíbe pills/cartões arredondados.
        painter.drawRect(rect)

        painter.setBrush(QColor(theme.ACCENT_TEXT))
        painter.setPen(Qt.PenStyle.NoPen)
        if self._glyph == "pause":
            bar_w = max(3, rect.width() // 9)
            gap = max(3, rect.width() // 8)
            h = max(10, int(rect.height() * 0.34))
            top = rect.center().y() - h // 2
            left = rect.center().x() - gap // 2 - bar_w
            painter.drawRect(QRect(int(left), int(top), int(bar_w), int(h)))
            painter.drawRect(QRect(int(left + bar_w + gap), int(top), int(bar_w), int(h)))
        else:
            # triângulo play
            side = rect.width() * 0.28
            cx = rect.center().x() + rect.width() * 0.04
            cy = rect.center().y()
            path = QPainterPath()
            path.moveTo(cx - side * 0.45, cy - side)
            path.lineTo(cx - side * 0.45, cy + side)
            path.lineTo(cx + side * 0.75, cy)
            path.closeSubpath()
            painter.drawPath(path)


# ---------------------------------------------------------------------------
# Text / pills
# ---------------------------------------------------------------------------


class Tag(QLabel):
    """Pílula pequena para metadados (tipo, ano, duração)."""

    def __init__(
        self, text: str = "", *, accent: bool = False, parent: QWidget | None = None
    ) -> None:
        super().__init__(text, parent)
        self.setObjectName("Pill")
        self.setProperty("accent", accent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)


class ElidedLabel(QLabel):
    """Label de linha única que elide com reticências."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self._full_text = text
        self._mode = Qt.TextElideMode.ElideRight

    def setText(self, text: str) -> None:  # type: ignore[override]
        self._full_text = text or ""
        self._apply_elision()
        self.setToolTip(
            self._full_text
            if self.fontMetrics().horizontalAdvance(self._full_text) > max(0, self.width() - 4)
            else ""
        )

    def full_text(self) -> str:
        return self._full_text

    def resizeEvent(self, event: Any) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._apply_elision()

    def _apply_elision(self) -> None:
        metrics = self.fontMetrics()
        width = max(0, self.contentsRect().width())
        super().setText(metrics.elidedText(self._full_text, self._mode, width))


# ---------------------------------------------------------------------------
# Page structure
# ---------------------------------------------------------------------------


class PageHeader(QWidget):
    """Título de página com ações opcionais."""

    def __init__(
        self,
        title: str,
        subtitle: str = "",
        *,
        badge: str = "",
        eyebrow: str = "YOUTUBE MUSIC",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("PageHeader")

        self._eyebrow = QLabel(eyebrow)
        self._eyebrow.setObjectName("PageKicker")
        self._eyebrow.setVisible(bool(eyebrow))

        self._title = QLabel(title)
        self._title.setObjectName("PageTitle")

        self._subtitle = QLabel(subtitle)
        self._subtitle.setObjectName("PageSubtitle")
        self._subtitle.setWordWrap(True)
        self._subtitle.setVisible(bool(subtitle))

        self._badge = Tag(badge) if badge else None
        if self._badge:
            self._badge.setVisible(bool(badge))

        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(4)
        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(10)
        top_row.addWidget(self._eyebrow)
        if self._badge:
            top_row.addWidget(self._badge)
        top_row.addStretch(1)
        left.addLayout(top_row)
        left.addWidget(self._title)
        left.addWidget(self._subtitle)

        self._actions = QHBoxLayout()
        self._actions.setContentsMargins(0, 0, 0, 0)
        self._actions.setSpacing(10)
        self._actions.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        layout.addLayout(left, 1)
        layout.addLayout(self._actions)

    def set_subtitle(self, text: str) -> None:
        self._subtitle.setText(text)
        self._subtitle.setVisible(bool(text))

    def set_title(self, text: str) -> None:
        self._title.setText(text)

    def add_action(self, widget: QWidget) -> None:
        self._actions.addWidget(widget)


class SectionHeader(QWidget):
    """Título de seção dentro de uma página."""

    actionClicked = Signal()

    def __init__(
        self,
        title: str,
        hint: str = "",
        action: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._title = QLabel(title)
        self._title.setObjectName("SectionTitle")
        self._hint = QLabel(hint)
        self._hint.setObjectName("SectionSubtitle")
        self._hint.setVisible(bool(hint))

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(self._title)
        layout.addWidget(self._hint, 1)
        layout.addStretch(1)

        self._action = QPushButton(action)
        self._action.setObjectName("GhostButton")
        self._action.setCursor(Qt.CursorShape.PointingHandCursor)
        self._action.setVisible(bool(action))
        self._action.clicked.connect(self.actionClicked.emit)
        layout.addWidget(self._action)

    def set_hint(self, text: str) -> None:
        self._hint.setText(text)
        self._hint.setVisible(bool(text))

    def set_action(self, text: str) -> None:
        self._action.setText(text)
        self._action.setVisible(bool(text))


class Chip(QPushButton):
    """Chip clicável (sugestões de busca etc.)."""

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("Chip")
        self.setCursor(Qt.CursorShape.PointingHandCursor)


def scroll_column(
    *, margins: tuple[int, int, int, int] = (0, 0, 0, 0), spacing: int = 18
) -> tuple[QScrollArea, QWidget, QVBoxLayout]:
    """Cria um QScrollArea com coluna vertical padrão."""
    scroll = QScrollArea()
    scroll.setObjectName("PageScroll")
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)

    body = QWidget()
    body.setObjectName("ScrollBody")
    layout = QVBoxLayout(body)
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    layout.setAlignment(Qt.AlignmentFlag.AlignTop)
    scroll.setWidget(body)
    return scroll, body, layout


# ---------------------------------------------------------------------------
# Flow layout (para grids de cards responsivos)
# ---------------------------------------------------------------------------


class FlowLayout(QLayout):
    """Layout que quebra linha automaticamente (para cards)."""

    def __init__(
        self,
        parent: QWidget | None = None,
        margin: int = 0,
        h: int = 18,
        v: int = 18,
        *,
        hspacing: int | None = None,
        vspacing: int | None = None,
    ) -> None:
        # Compat: FlowLayout(parent, margin, hspacing, vspacing) (estilo Qt)
        #      e FlowLayout(parent, *, h=..., v=...)
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        if hspacing is not None:
            h = hspacing
        if vspacing is not None:
            v = vspacing
        self._h = int(h)
        self._v = int(v)
        try:
            m = int(margin)
        except Exception:
            m = 0
        self.setContentsMargins(m, m, m, m)

    def addItem(self, item: QLayoutItem) -> None:  # type: ignore[override]
        self._items.append(item)

    def addWidget(self, widget: QWidget) -> None:  # noqa: N802 (Qt API)
        super().addWidget(widget)

    def count(self) -> int:  # type: ignore[override]
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:  # type: ignore[override]
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> QLayoutItem | None:  # type: ignore[override]
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientation:  # type: ignore[override]
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # type: ignore[override]
        return True

    def heightForWidth(self, width: int) -> int:  # type: ignore[override]
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:  # type: ignore[override]
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:  # type: ignore[override]
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # type: ignore[override]
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        size += QSize(margins.left() + margins.right(), margins.top() + margins.bottom())
        return size

    def _do_layout(self, rect: QRect, *, test_only: bool) -> int:
        margins = self.contentsMargins()
        effective = rect.adjusted(
            margins.left(), margins.top(), -margins.right(), -margins.bottom()
        )
        x = effective.x()
        y = effective.y()
        row_height = 0
        right_limit = effective.right()

        for item in self._items:
            hint = item.sizeHint()
            next_x = x + hint.width() + self._h
            if next_x - self._h > right_limit + 1 and row_height > 0:
                x = effective.x()
                y = y + row_height + self._v
                next_x = x + hint.width() + self._h
                row_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            row_height = max(row_height, hint.height())

        return int(y + row_height - rect.y() + margins.bottom())


# Alias de compatibilidade
FlowGrid = FlowLayout


# ---------------------------------------------------------------------------
# Cards
# ---------------------------------------------------------------------------


class MediaCard(QFrame):
    """Card de álbum/playlist/artista/canal."""

    activated = Signal()
    playRequested = Signal()

    def __init__(
        self,
        loader: ArtworkLoader,
        title: str,
        subtitle: str = "",
        *,
        url: str = "",
        icon_name: str = "music",
        badge: str = "",
        playable: bool = True,
        diameter: int = 0,
        cover_size: int = 176,
        seed: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("MediaCard")
        self.setProperty("clickable", True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        self.setFixedWidth(cover_size + 32)

        self._cover = CoverLabel(
            loader, cover_size, icon_name=icon_name, diameter=diameter, radius=6, parent=self
        )
        self._cover.set_cover(url, seed or title)

        self._badge = QLabel(badge, self._cover)
        self._badge.setObjectName("CardBadge")
        self._badge.setVisible(bool(badge))
        self._badge.adjustSize()
        self._badge.move(10, 10)

        self._play = PlayButton(diameter=44, glyph="play", with_shadow=True, parent=self._cover)
        self._play.setVisible(False)
        self._play.clicked.connect(self.playRequested.emit)

        title_label = ElidedLabel(title)
        title_label.setObjectName("CardTitle")
        title_label.setToolTip(title)

        subtitle_label = ElidedLabel(subtitle)
        subtitle_label.setObjectName("CardMeta")
        subtitle_label.setToolTip(subtitle)
        subtitle_label.setVisible(bool(subtitle))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 14)
        layout.setSpacing(10)
        layout.addWidget(self._cover, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(2)
        layout.addWidget(title_label)
        layout.addWidget(subtitle_label)
        layout.addStretch(1)

        self._playable = playable
        self._play.setEnabled(playable)

    def _place_play_button(self) -> None:
        margin = 12
        self._play.move(
            self._cover.width() - self._play.width() - margin,
            self._cover.height() - self._play.height() - margin,
        )
        if self._badge.isVisible():
            self._badge.adjustSize()
            self._badge.move(10, 10)

    def resizeEvent(self, event: Any) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._place_play_button()

    def enterEvent(self, event: Any) -> None:  # type: ignore[override]
        if self._playable:
            self._play.setVisible(True)
        super().enterEvent(event)

    def leaveEvent(self, event: Any) -> None:  # type: ignore[override]
        self._play.setVisible(False)
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event: Any) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            child = self.childAt(event.position().toPoint())
            if child is not self._play:
                self.activated.emit()
        super().mouseReleaseEvent(event)


class SpotlightCard(QFrame):
    """Hero card grande (destaque da home / detalhe em destaque)."""

    activated = Signal()
    cta_clicked = Signal()

    def __init__(
        self,
        loader: ArtworkLoader,
        *,
        badge: str = "DESTAQUE",
        title: str = "",
        subtitle: str = "",
        url: str = "",
        icon_name: str = "wave",
        cta: str = "Reproduzir",
        seed: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("SpotlightCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(280)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        self._loader = loader
        self._cover = CoverLabel(loader, 220, icon_name=icon_name, radius=16, parent=self)
        self._cover.set_cover(url, seed or title)

        self._eyebrow = QLabel(badge.upper())
        self._eyebrow.setObjectName("HeroEyebrow")

        self._title = QLabel(title)
        self._title.setObjectName("HeroTitle")
        self._title.setWordWrap(True)

        self._subtitle = QLabel(subtitle)
        self._subtitle.setObjectName("HeroSubtitle")
        self._subtitle.setWordWrap(True)

        self._cta = QPushButton(cta)
        self._cta.setObjectName("PrimaryButton")
        self._cta.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cta.setIcon(icons.tinted("play", theme.ACCENT_TEXT, 16))
        self._cta.setIconSize(QSize(16, 16))
        self._cta.clicked.connect(self.cta_clicked.emit)

        self._secondary = QPushButton("Abrir")
        self._secondary.setObjectName("GhostButton")
        self._secondary.setCursor(Qt.CursorShape.PointingHandCursor)
        self._secondary.clicked.connect(self.activated.emit)

        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(10)
        actions.addWidget(self._cta)
        actions.addWidget(self._secondary)
        actions.addStretch(1)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(10)
        text_col.addWidget(self._eyebrow)
        text_col.addWidget(self._title)
        text_col.addWidget(self._subtitle)
        text_col.addSpacing(10)
        text_col.addLayout(actions)
        text_col.addStretch(1)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(28)
        layout.addLayout(text_col, 1)
        layout.addWidget(
            self._cover, 0, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight
        )

    def set_content(
        self,
        *,
        badge: str | None = None,
        title: str | None = None,
        subtitle: str | None = None,
        url: str | None = None,
        cta: str | None = None,
    ) -> None:
        if badge is not None:
            self._eyebrow.setText(badge.upper())
        if title is not None:
            self._title.setText(title)
        if subtitle is not None:
            self._subtitle.setText(subtitle)
        if url is not None:
            self._cover.set_source(url)
        if cta is not None:
            self._cta.setText(cta)

    def mouseReleaseEvent(self, event: Any) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            child = self.childAt(event.position().toPoint())
            if not isinstance(child, QPushButton):
                self.activated.emit()
        super().mouseReleaseEvent(event)

    # ---------------------------------------------------------------------------
    # Track list
    # ---------------------------------------------------------------------------

    def set_secondary(self, text: str, callback: Any = None) -> None:
        """Troca o texto/ação do botão secundário; texto vazio oculta o botão."""
        self._secondary.setVisible(bool(text))
        if not text:
            return
        self._secondary.setText(text)
        if callback is not None:
            self._secondary.clicked.disconnect()
            self._secondary.clicked.connect(callback)

    def set_cta(self, text: str, callback: Any) -> None:
        """Troca o texto/ação do botão principal."""
        self._cta.setText(text)
        self._cta.setIcon(QIcon())
        self._cta.clicked.disconnect()
        self._cta.clicked.connect(callback)


class _TrackRow(QFrame):
    activated = Signal()
    downloadRequested = Signal()
    menuRequested = Signal(object)

    def __init__(
        self,
        loader: ArtworkLoader,
        index: int,
        item: Any,
        *,
        show_album: bool,
        allow_download: bool,
        show_menu: bool,
        dense: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("TrackRow")
        self.setProperty("playing", False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.item = item
        self._index = index

        self._index_label = QLabel(str(index))
        self._index_label.setObjectName("TrackIndex")
        self._index_label.setFixedWidth(28)
        self._index_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._cover = CoverLabel(
            loader, 34 if dense else 42, icon_name="music", radius=5, parent=self
        )
        self._cover.set_source(getattr(item, "thumbnail_url", ""))

        title_text = getattr(item, "title", "") or "Faixa sem nome"
        artist_text = (
            ", ".join(getattr(item, "artists", []) or [])
            or getattr(item, "artist", "")
            or "Artista desconhecido"
        )

        self._title = ElidedLabel(title_text)
        self._title.setObjectName("TrackTitle")
        self._title.setToolTip(title_text)

        self._artist = ElidedLabel(artist_text)
        self._artist.setObjectName("TrackMeta")
        self._artist.setToolTip(artist_text)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(2)
        title_col.addWidget(self._title)
        title_col.addWidget(self._artist)

        title_wrap = QWidget()
        title_wrap.setLayout(title_col)
        title_wrap.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        self._album = ElidedLabel(getattr(item, "album", "") or "")
        self._album.setObjectName("TrackMeta")
        self._album.setToolTip(getattr(item, "album", "") or "")
        self._album.setVisible(show_album)
        self._album.setMinimumWidth(140)

        duration_text = getattr(item, "duration_text", "") or _format_duration(
            getattr(item, "duration", None)
        )
        self._duration = QLabel(duration_text or "")
        self._duration.setObjectName("TrackDuration")
        self._duration.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._duration.setMinimumWidth(52)

        self._download = IconButton("download", tip="Baixar", box=30, icon_size=16)
        self._download.setObjectName("TrackAction")
        self._download.setVisible(False)
        self._download.clicked.connect(self.downloadRequested.emit)

        self._menu = IconButton("more-h", tip="Mais ações", box=30, icon_size=16)
        self._menu.setObjectName("TrackAction")
        self._menu.setVisible(False)
        self._menu.clicked.connect(self._emit_menu)

        layout = QHBoxLayout(self)
        vertical_margin = 4 if dense else 8
        layout.setContentsMargins(10, vertical_margin, 10, vertical_margin)
        layout.setSpacing(12)
        layout.addWidget(self._index_label)
        layout.addWidget(self._cover)
        layout.addWidget(title_wrap, 4)
        if show_album:
            layout.addWidget(self._album, 2)
        layout.addStretch(1)
        layout.addWidget(self._download)
        layout.addWidget(self._menu)
        layout.addWidget(self._duration)

        self._allow_download = allow_download
        self._show_menu = show_menu
        self._show_album = show_album

    def _set_action_visibility(self, visible: bool) -> None:
        self._download.setVisible(self._allow_download and (visible or self._download.underMouse()))
        self._menu.setVisible(self._show_menu and (visible or self._menu.underMouse()))

    def _emit_menu(self) -> None:
        self.menuRequested.emit(self._menu.mapToGlobal(self._menu.rect().bottomLeft()))

    def set_now_playing(self, active: bool) -> None:
        self.setProperty("playing", active)
        self._index_label.setText("♪" if active else str(self._index))
        refresh_style(self)
        refresh_style(self._index_label)
        refresh_style(self._title)

    def enterEvent(self, event: Any) -> None:  # type: ignore[override]
        self._set_action_visibility(True)
        super().enterEvent(event)

    def leaveEvent(self, event: Any) -> None:  # type: ignore[override]
        self._set_action_visibility(False)
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event: Any) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            child = self.childAt(event.position().toPoint())
            if not isinstance(child, QPushButton):
                self.activated.emit()
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: Any) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self.activated.emit()
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event: Any) -> None:  # type: ignore[override]
        # Botão direito em qualquer ponto da linha abre o mesmo menu do "⋯".
        if self._show_menu:
            self.menuRequested.emit(event.globalPos())
            event.accept()
            return
        super().contextMenuEvent(event)


class TrackActions(QObject):
    """Ações de fila disparadas de qualquer lista de faixas (a janela principal ouve)."""

    playNext = Signal(object)
    enqueue = Signal(object)


#: Instância única: menus de qualquer página emitem aqui, a janela conecta uma vez.
track_actions = TrackActions()


def add_queue_actions(menu: Any, item: Any) -> None:
    """Acrescenta "Tocar a seguir" e "Adicionar à fila" a um menu de faixa."""
    play_next = menu.addAction("Tocar a seguir")
    play_next.triggered.connect(lambda: track_actions.playNext.emit(item))
    enqueue = menu.addAction("Adicionar à fila")
    enqueue.triggered.connect(lambda: track_actions.enqueue.emit(item))


class TrackList(QFrame):
    """Lista de faixas com cabeçalho opcional."""

    playRequested = Signal(list, int)
    downloadRequested = Signal(object)
    menuRequested = Signal(object, object)  # item, global QPoint

    def __init__(
        self,
        loader: ArtworkLoader,
        *,
        show_album: bool = False,
        show_header: bool = False,
        allow_download: bool = False,
        show_menu: bool = True,
        dense: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("TrackList")
        self._loader = loader
        self._show_album = show_album
        self._show_header = show_header
        self._allow_download = allow_download
        self._show_menu = show_menu
        self._dense = dense
        self._items: list[Any] = []
        self._rows: list[_TrackRow] = []
        self._now_playing_id: str | None = None

        self._layout = QVBoxLayout(self)
        margin = 0 if dense else 8
        self._layout.setContentsMargins(margin, margin, margin, margin)
        self._layout.setSpacing(2)

        if show_header:
            self._layout.addWidget(self._build_header())

    def _build_header(self) -> QWidget:
        header = QFrame()
        header.setObjectName("TrackListHeader")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(12)

        idx = QLabel("#")
        idx.setFixedWidth(28)
        idx.setAlignment(Qt.AlignmentFlag.AlignCenter)

        title = QLabel("TÍTULO")
        album = QLabel("ÁLBUM")
        album.setMinimumWidth(140)
        album.setVisible(self._show_album)
        dur = QLabel("DURAÇÃO")
        dur.setObjectName("TrackListHeaderLabel")
        dur.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        dur.setMinimumWidth(52)

        spacer = QWidget()
        spacer.setFixedWidth(42)  # cover space

        layout.addWidget(idx)
        layout.addWidget(spacer)
        layout.addWidget(title, 4)
        if self._show_album:
            layout.addWidget(album, 2)
        layout.addStretch(1)
        layout.addSpacing(60)
        layout.addWidget(dur)
        return header

    def clear(self) -> None:
        while self._layout.count() > (1 if self._show_header else 0):
            item = self._layout.takeAt(self._layout.count() - 1)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._items = []
        self._rows = []

    def set_tracks(self, items: list[Any]) -> None:
        self.clear()
        self._items = list(items)
        for index, entry in enumerate(self._items, start=1):
            row = _TrackRow(
                self._loader,
                index,
                entry,
                show_album=self._show_album,
                allow_download=self._allow_download,
                show_menu=self._show_menu,
                dense=self._dense,
            )
            row.activated.connect(lambda i=index - 1: self.playRequested.emit(list(self._items), i))
            row.downloadRequested.connect(lambda it=entry: self.downloadRequested.emit(it))
            row.menuRequested.connect(lambda pos, it=entry: self.menuRequested.emit(it, pos))
            self._layout.addWidget(row)
            self._rows.append(row)
        self._apply_now_playing()

    def set_now_playing(self, video_id: str | None) -> None:
        self._now_playing_id = video_id
        self._apply_now_playing()

    def _apply_now_playing(self) -> None:
        for row in self._rows:
            vid = getattr(row.item, "video_id", None)
            row.set_now_playing(bool(self._now_playing_id and vid == self._now_playing_id))

    def count(self) -> int:
        return len(self._items)


# ---------------------------------------------------------------------------
# Empty state / feedback / toggle
# ---------------------------------------------------------------------------


class EmptyState(QFrame):
    """Estado vazio amigável, com ação opcional."""

    actionRequested = Signal()

    def __init__(
        self,
        title: str,
        message: str,
        *,
        glyph: str = "music",
        action: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("EmptyState")
        self.setMinimumHeight(220)

        icon_wrap = QFrame()
        icon_wrap.setObjectName("EmptyStateIconWrap")
        icon_wrap.setFixedSize(72, 72)
        icon_layout = QVBoxLayout(icon_wrap)
        icon_layout.setContentsMargins(0, 0, 0, 0)
        icon_layout.addWidget(
            make_icon_label(glyph, 30, theme.MUTED), 0, Qt.AlignmentFlag.AlignCenter
        )

        self._title = QLabel(title)
        self._title.setObjectName("EmptyStateTitle")
        self._title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._message = QLabel(message)
        self._message.setObjectName("EmptyStateBody")
        self._message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._message.setWordWrap(True)
        # O rótulo ocupa a largura toda (texto centralizado dentro dele); as margens
        # laterais limitam a medida da linha sem quebrar a altura do word-wrap.
        self._message.setContentsMargins(80, 0, 80, 0)
        self._message.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 32, 28, 32)
        layout.setSpacing(10)
        layout.addStretch(1)
        layout.addWidget(icon_wrap, 0, Qt.AlignmentFlag.AlignCenter)
        layout.addSpacing(6)
        layout.addWidget(self._title)
        layout.addWidget(self._message)

        if action:
            self._action = QPushButton(action)
            self._action.setObjectName("PrimaryButton")
            self._action.setCursor(Qt.CursorShape.PointingHandCursor)
            self._action.clicked.connect(self.actionRequested.emit)
            layout.addSpacing(8)
            layout.addWidget(self._action, 0, Qt.AlignmentFlag.AlignCenter)

        layout.addStretch(1)


class Toast(QFrame):
    """Notificação discreta no canto inferior direito."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Toast")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setVisible(False)
        self.setFixedWidth(360)

        self._icon = make_icon_label("info", 18, theme.ACCENT)

        self._label = QLabel("")
        self._label.setObjectName("ToastText")
        self._label.setWordWrap(True)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(12)
        layout.addWidget(self._icon, 0, Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self._label, 1)

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 8)
        shadow.setColor(QColor(0, 0, 0, 120))
        self.setGraphicsEffect(shadow)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_message(self, message: str, *, timeout_ms: int = 2600, glyph: str = "info") -> None:
        self._icon.setPixmap(icons.pixmap(glyph, 18, theme.ACCENT))
        self._label.setText(message)
        self.adjustSize()
        self.setFixedWidth(min(420, max(280, self.sizeHint().width())))
        self.adjustSize()
        self._reposition()
        self.show()
        self.raise_()
        self._timer.start(timeout_ms)

    def _reposition(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        margin = 24
        x = parent.width() - self.width() - margin
        y = parent.height() - self.height() - 120
        self.move(max(12, x), max(12, y))

    def parent_resized(self) -> None:
        if self.isVisible():
            self._reposition()


class ToggleSwitch(QPushButton):
    """Switch simples (on/off) compatível com a página de Ajustes."""

    def __init__(self, checked: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ToggleSwitch")
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(44, 26)
        self.setText("")

    def paintEvent(self, event: Any) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        track = self.rect().adjusted(1, 1, -1, -1)
        on = self.isChecked()

        track_color = QColor(theme.ACCENT) if on else QColor(theme.RULE_STRONG)
        if not self.isEnabled():
            track_color = QColor(theme.RULE)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(track_color)
        # Cantos retos (regra square): trilho e knob quadrados.
        painter.drawRect(track)

        margin = 3
        diameter = track.height() - margin * 2
        x = track.right() - diameter - margin + 1 if on else track.left() + margin
        knob_rect = QRect(int(x), int(track.top() + margin), int(diameter), int(diameter))

        painter.setBrush(QColor(theme.ACCENT_TEXT) if on else QColor(theme.INK))
        if not self.isEnabled():
            painter.setBrush(QColor(theme.DISABLED))
        painter.drawRect(knob_rect)
        painter.end()
