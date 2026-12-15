"""Ícones vetoriais do app desktop.

Os ícones padrão do Qt são glifos monocromáticos pensados para tema claro e
somem no fundo escuro. Aqui cada ícone é desenhado com ``QPainter`` numa grade
de 24×24 e renderizado com 3× de densidade, o que mantém as linhas nítidas em
qualquer escala do Windows sem depender de um pacote de ícones externo.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

from ytmusic_tui.desktop import theme

__all__ = ["icon", "pixmap"]


def _stroke(painter: QPainter, color: QColor, width: float = 1.7) -> None:
    pen = QPen(color, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)


def _fill(painter: QPainter, color: QColor) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)


def _rounded(painter: QPainter, rect: QRectF, radius: float = 0.0) -> None:
    # Cantos retos (regra square): o raio é ignorado — glifos quadrados
    # como as barras do pause do PlayButton. Assinatura mantida.
    _ = radius
    painter.drawRect(rect)


def _chevron(painter: QPainter, points: tuple[tuple[float, float], ...]) -> None:
    path = QPainterPath()
    path.moveTo(QPointF(*points[0]))
    for point in points[1:]:
        path.lineTo(QPointF(*point))
    painter.drawPath(path)


def _draw(painter: QPainter, name: str, color: QColor) -> None:
    """Desenha o ícone ``name`` na grade 24×24."""
    name = _normalize_name(name)
    _stroke(painter, color)

    if name == "play":
        _fill(painter, color)
        path = QPainterPath()
        path.moveTo(QPointF(7.5, 5.2))
        path.lineTo(QPointF(19.0, 12.0))
        path.lineTo(QPointF(7.5, 18.8))
        path.closeSubpath()
        painter.drawPath(path)
        return

    if name == "pause":
        _fill(painter, color)
        _rounded(painter, QRectF(6.8, 5.0, 3.8, 14.0), 1.4)
        _rounded(painter, QRectF(13.4, 5.0, 3.8, 14.0), 1.4)
        return

    if name == "next":
        _fill(painter, color)
        path = QPainterPath()
        path.moveTo(QPointF(5.6, 5.2))
        path.lineTo(QPointF(15.4, 12.0))
        path.lineTo(QPointF(5.6, 18.8))
        path.closeSubpath()
        painter.drawPath(path)
        _rounded(painter, QRectF(16.2, 5.0, 2.6, 14.0), 1.2)
        return

    if name == "previous":
        _fill(painter, color)
        _rounded(painter, QRectF(5.2, 5.0, 2.6, 14.0), 1.2)
        path = QPainterPath()
        path.moveTo(QPointF(18.4, 5.2))
        path.lineTo(QPointF(8.6, 12.0))
        path.lineTo(QPointF(18.4, 18.8))
        path.closeSubpath()
        painter.drawPath(path)
        return

    if name == "search":
        painter.drawEllipse(QPointF(10.8, 10.8), 6.1, 6.1)
        _chevron(painter, ((15.4, 15.4), (20.2, 20.2)))
        return

    if name == "home":
        _chevron(painter, ((3.6, 11.4), (12.0, 4.0), (20.4, 11.4)))
        _chevron(
            painter,
            ((6.4, 9.6), (6.4, 19.6), (17.6, 19.6), (17.6, 9.6)),
        )
        _chevron(painter, ((10.0, 19.6), (10.0, 14.2), (14.0, 14.2), (14.0, 19.6)))
        return

    if name == "library":
        painter.drawEllipse(QPointF(12.0, 12.0), 8.3, 8.3)
        _fill(painter, color)
        painter.drawEllipse(QPointF(12.0, 12.0), 2.3, 2.3)
        return

    if name == "download":
        _chevron(painter, ((12.0, 3.8), (12.0, 15.2)))
        _chevron(painter, ((7.2, 10.6), (12.0, 15.4), (16.8, 10.6)))
        _chevron(painter, ((4.6, 18.6), (4.6, 20.2), (19.4, 20.2), (19.4, 18.6)))
        return

    if name == "settings":
        for y, knob in ((6.4, 9.2), (12.0, 15.0), (17.6, 8.2)):
            _chevron(painter, ((3.6, y), (20.4, y)))
            _fill(painter, color)
            painter.setBrush(QColor(theme.WINDOW))
            painter.setPen(QPen(color, 1.6))
            painter.drawEllipse(QPointF(knob, y), 2.2, 2.2)
            _stroke(painter, color)
        return

    if name == "volume":
        _fill(painter, color)
        path = QPainterPath()
        path.moveTo(QPointF(3.8, 9.4))
        path.lineTo(QPointF(7.8, 9.4))
        path.lineTo(QPointF(12.4, 5.2))
        path.lineTo(QPointF(12.4, 18.8))
        path.lineTo(QPointF(7.8, 14.6))
        path.lineTo(QPointF(3.8, 14.6))
        path.closeSubpath()
        painter.drawPath(path)
        _stroke(painter, color, 1.6)
        painter.drawArc(QRectF(12.0, 6.8, 5.0, 10.4), -70 * 16, 140 * 16)
        painter.drawArc(QRectF(13.6, 4.2, 8.2, 15.6), -70 * 16, 140 * 16)
        return

    if name == "volume-mute":
        _fill(painter, color)
        path = QPainterPath()
        path.moveTo(QPointF(3.8, 9.4))
        path.lineTo(QPointF(7.8, 9.4))
        path.lineTo(QPointF(12.4, 5.2))
        path.lineTo(QPointF(12.4, 18.8))
        path.lineTo(QPointF(7.8, 14.6))
        path.lineTo(QPointF(3.8, 14.6))
        path.closeSubpath()
        painter.drawPath(path)
        _stroke(painter, color, 1.6)
        _chevron(painter, ((15.2, 9.2), (20.2, 14.8)))
        _chevron(painter, ((20.2, 9.2), (15.2, 14.8)))
        return

    if name in ("heart", "heart-filled"):
        path = QPainterPath()
        path.moveTo(QPointF(12.0, 20.2))
        path.cubicTo(QPointF(6.2, 16.4), QPointF(3.2, 13.0), QPointF(3.2, 9.0))
        path.cubicTo(QPointF(3.2, 5.8), QPointF(5.7, 3.8), QPointF(8.4, 3.8))
        path.cubicTo(QPointF(10.1, 3.8), QPointF(11.3, 4.7), QPointF(12.0, 5.7))
        path.cubicTo(QPointF(12.7, 4.7), QPointF(13.9, 3.8), QPointF(15.6, 3.8))
        path.cubicTo(QPointF(18.3, 3.8), QPointF(20.8, 5.8), QPointF(20.8, 9.0))
        path.cubicTo(QPointF(20.8, 13.0), QPointF(17.8, 16.4), QPointF(12.0, 20.2))
        path.closeSubpath()
        if name == "heart-filled":
            _fill(painter, color)
        painter.drawPath(path)
        return

    if name == "more":
        _fill(painter, color)
        for x in (5.4, 12.0, 18.6):
            painter.drawEllipse(QPointF(x, 12.0), 1.7, 1.7)
        return

    if name == "back":
        _chevron(painter, ((15.0, 4.8), (7.8, 12.0), (15.0, 19.2)))
        return

    if name == "forward":
        _chevron(painter, ((9.0, 4.8), (16.2, 12.0), (9.0, 19.2)))
        return

    if name == "info":
        painter.drawEllipse(QPointF(12.0, 12.0), 8.3, 8.3)
        _fill(painter, color)
        painter.drawEllipse(QPointF(12.0, 8.2), 1.1, 1.1)
        _stroke(painter, color, 1.9)
        _chevron(painter, ((12.0, 11.4), (12.0, 16.4)))
        return

    if name == "wave":
        _stroke(painter, color, 2.0)
        for x, height in ((5.4, 6.0), (9.2, 11.0), (12.8, 15.0), (16.4, 9.0), (19.6, 5.0)):
            _chevron(painter, ((x, 12.0 - height / 2), (x, 12.0 + height / 2)))
        return

    if name == "volume-low":
        _fill(painter, color)
        path = QPainterPath()
        path.moveTo(QPointF(3.8, 9.4))
        path.lineTo(QPointF(7.8, 9.4))
        path.lineTo(QPointF(12.4, 5.2))
        path.lineTo(QPointF(12.4, 18.8))
        path.lineTo(QPointF(7.8, 14.6))
        path.lineTo(QPointF(3.8, 14.6))
        path.closeSubpath()
        painter.drawPath(path)
        _stroke(painter, color, 1.6)
        painter.drawArc(QRectF(12.0, 6.8, 5.0, 10.4), -70 * 16, 140 * 16)
        return

    if name == "plus":
        _chevron(painter, ((12.0, 4.7), (12.0, 19.3)))
        _chevron(painter, ((4.7, 12.0), (19.3, 12.0)))
        return

    if name == "check":
        _chevron(painter, ((4.8, 12.6), (9.8, 17.6), (19.2, 6.8)))
        return

    if name == "close":
        _chevron(painter, ((6.2, 6.2), (17.8, 17.8)))
        _chevron(painter, ((17.8, 6.2), (6.2, 17.8)))
        return

    if name == "shuffle":
        _chevron(painter, ((3.6, 7.0), (7.4, 7.0), (16.4, 17.0), (20.4, 17.0)))
        _chevron(painter, ((17.2, 14.2), (20.4, 17.0), (17.2, 19.8)))
        _chevron(painter, ((3.6, 17.0), (7.4, 17.0), (16.4, 7.0), (20.4, 7.0)))
        _chevron(painter, ((17.2, 4.2), (20.4, 7.0), (17.2, 9.8)))
        return

    if name in ("repeat", "repeat-one"):
        _chevron(
            painter,
            ((7.0, 5.6), (17.0, 5.6)),
        )
        painter.drawArc(QRectF(13.4, 5.6, 7.2, 7.2), 0, -90 * 16)
        _chevron(painter, ((14.6, 2.8), (17.4, 5.6), (14.6, 8.4)))
        _chevron(painter, ((17.0, 18.4), (7.0, 18.4)))
        painter.drawArc(QRectF(3.4, 11.2, 7.2, 7.2), 180 * 16, -90 * 16)
        _chevron(painter, ((9.4, 15.6), (6.6, 18.4), (9.4, 21.2)))
        if name == "repeat-one":
            _chevron(painter, ((11.2, 9.4), (12.4, 8.6), (12.4, 15.4)))
            _chevron(painter, ((11.2, 15.4), (13.6, 15.4)))
        return

    if name == "clock":
        painter.drawEllipse(QPointF(12.0, 12.0), 8.3, 8.3)
        _chevron(painter, ((12.0, 6.8), (12.0, 12.2), (15.6, 14.2)))
        return

    if name == "folder":
        _chevron(
            painter,
            (
                (3.6, 18.8),
                (3.6, 6.2),
                (9.8, 6.2),
                (11.6, 8.4),
                (20.4, 8.4),
                (20.4, 18.8),
                (3.6, 18.8),
            ),
        )
        return

    if name == "refresh":
        painter.drawArc(QRectF(4.2, 4.2, 15.6, 15.6), 40 * 16, 290 * 16)
        _chevron(painter, ((15.4, 3.6), (19.6, 5.4), (18.2, 9.4)))
        return

    if name == "music":
        _fill(painter, color)
        painter.drawEllipse(QPointF(7.6, 17.0), 3.0, 2.4)
        painter.drawEllipse(QPointF(17.4, 15.2), 3.0, 2.4)
        _stroke(painter, color, 1.8)
        _chevron(painter, ((10.6, 17.0), (10.6, 6.4), (20.4, 4.6), (20.4, 15.2)))
        return

    if name == "queue":
        _chevron(painter, ((4.0, 6.6), (20.0, 6.6)))
        _chevron(painter, ((4.0, 12.0), (20.0, 12.0)))
        _chevron(painter, ((4.0, 17.4), (13.0, 17.4)))
        _chevron(painter, ((16.6, 15.0), (16.6, 20.2)))
        _chevron(painter, ((14.0, 17.6), (19.2, 17.6)))
        return

    if name == "link":
        path = QPainterPath()
        path.moveTo(QPointF(10.0, 14.0))
        path.lineTo(QPointF(14.0, 10.0))
        painter.drawPath(path)
        painter.drawArc(QRectF(3.4, 8.8, 7.0, 7.0), 90 * 16, -180 * 16)
        painter.drawArc(QRectF(13.6, 8.8, 7.0, 7.0), 90 * 16, 180 * 16)
        return

    # fallback: a neutral dot so unknown names never crash the UI
    _fill(painter, color)
    painter.drawEllipse(QPointF(12.0, 12.0), 3.0, 3.0)


def _normalize_name(name: str) -> str:
    name = (name or "").strip().lower().replace("_", "-")
    aliases = {
        "play-filled": "play",
        "search-muted": "search",
        "heart-outline": "heart",
        "heart-filled": "heart",
        "thumb-up": "like",
        "thumb-down": "dislike",
        "arrow-left": "back",
        "arrow-right": "forward",
        "trash": "delete",
        "x": "close",
        "settings-gear": "settings",
        "library-music": "library",
        "cloud-download": "download",
        "clock-time": "clock",
        "note": "music",
        "prev": "previous",
        "downloads": "download",
        "more-h": "more",
    }
    return aliases.get(name, name)


def _coerce_color(value: object, *, active: bool = False, muted: bool = False) -> QColor:
    if isinstance(value, QColor):
        return QColor(value)
    if isinstance(value, str) and value.strip():
        return QColor(value)
    if muted:
        return QColor(theme.SUBTLE)
    if active:
        return QColor(theme.ACCENT)
    return QColor(theme.INK)


def icon(
    name: str,
    color: object = None,
    size: object = 20,
    *,
    active: bool = False,
    muted: bool = False,
) -> QIcon:
    """Retorna um QIcon vetorial.

    Compatível com chamadas antigas:
      - icon("play", "#fff", 16)
      - icon("play", size=18, active=True)
    """
    # Compat: icon(name, size, color)
    if isinstance(color, int) and isinstance(size, (str, QColor)):
        color, size = size, color
    # Compat: icon(name, 18) where size passed as color
    if isinstance(color, int) and not isinstance(size, int):
        size = color
        color = None

    resolved = _normalize_name(name)
    if resolved == "search" and (name or "").lower().endswith("muted"):
        muted = True
    qcolor = _coerce_color(color, active=active, muted=muted)
    actual_size = int(size) if isinstance(size, int) else 20

    px = QPixmap(actual_size * 3, actual_size * 3)
    px.fill(Qt.transparent)
    painter = QPainter(px)
    painter.setRenderHint(QPainter.Antialiasing, True)
    scale = actual_size * 3 / 24.0
    painter.scale(scale, scale)
    painter.setPen(QPen(qcolor, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    painter.setBrush(Qt.NoBrush)
    _draw(painter, resolved, qcolor)
    painter.end()
    px.setDevicePixelRatio(3.0)
    return QIcon(px)


def pixmap(
    name: str,
    size: object = 20,
    color: object = None,
    *,
    active: bool = False,
    muted: bool = False,
) -> QPixmap:
    """Retorna um QPixmap vetorial.

    Compatível com:
      - pixmap("play", 18, theme.ACCENT)
      - pixmap("play", size=18, active=True)
      - pixmap("search-muted", size=18)
    """
    # compat: pixmap(name, color, size)
    if isinstance(size, (str, QColor)) and isinstance(color, int):
        size, color = color, size
    # compat: pixmap(name, "#fff", 18) or pixmap(name, "#fff")
    if isinstance(size, (str, QColor)) and (color is None or isinstance(color, int)):
        if isinstance(color, int):
            actual_size = color
            actual_color = size
        else:
            actual_size = 20
            actual_color = size
        return icon(name, actual_color, actual_size, active=active, muted=muted).pixmap(
            actual_size, actual_size
        )

    actual_size = int(size) if isinstance(size, int) else 20
    return icon(name, color, actual_size, active=active, muted=muted).pixmap(
        actual_size, actual_size
    )


def tinted(name: str, color: object = None, size: int = 20) -> QIcon:
    """Alias compatível: tinted(name, color, size)."""
    if isinstance(color, int):
        return icon(name, None, color)
    return icon(name, color, size)


def make(
    name: str, *, active: bool = False, muted: bool = False, color: object = None, size: int = 20
) -> QIcon:
    """Alias compatível usado pela navegação antiga."""
    resolved_color = color
    if resolved_color is None:
        if active:
            resolved_color = theme.ACCENT
        elif muted:
            resolved_color = theme.SUBTLE
        else:
            resolved_color = theme.MUTED
    return icon(name, resolved_color, size, active=active, muted=muted)
