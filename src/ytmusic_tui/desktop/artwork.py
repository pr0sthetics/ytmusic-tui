"""Capas de álbum: download assíncrono, cache em disco e cantos retos.

A UI precisa de capas em vários tamanhos (cartão, barra do player, lista). O
loader baixa cada URL uma única vez por sessão, grava uma cópia em disco para a
próxima abertura e entrega o ``QPixmap`` para todos os widgets que pediram a
mesma imagem. Nada disso bloqueia a thread da interface.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QRect, Qt, QUrl, Signal
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtNetwork import (
    QNetworkAccessManager,
    QNetworkDiskCache,
    QNetworkReply,
    QNetworkRequest,
)
from PySide6.QtWidgets import QWidget

from ytmusic_tui.desktop import icons

logger = logging.getLogger("ytmusic_tui.desktop.artwork")

_CACHE_DIR = Path.home() / ".local" / "share" / "ytmusic-tui" / "artwork-cache"


def _clamp_dim(value: int) -> int:
    return max(24, min(1024, int(value or 48)))


class ArtworkLoader(QObject):
    """Baixa e cacheia capas. Emite ``ready(url, pixmap)`` quando termina."""

    ready = Signal(str, QPixmap)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._network = QNetworkAccessManager(self)
        cache = QNetworkDiskCache(self)
        _CACHE_DIR.mkdir(parents=True, exist_ok=True)
        cache.setCacheDirectory(str(_CACHE_DIR))
        cache.setMaximumCacheSize(64 * 1024 * 1024)
        self._network.setCache(cache)
        self._pixmaps: dict[str, QPixmap] = {}
        self._pending: set[str] = set()
        self._callbacks: dict[str, list] = {}

    def pixmap_for(self, url: str) -> QPixmap | None:
        key = (url or "").strip()
        if not key:
            return None
        pix = self._pixmaps.get(key)
        if pix is not None and not pix.isNull():
            return pix
        return None

    def request(self, url: str, size_or_callback: Any = 0, callback: Any = None) -> QPixmap | None:
        """Solicita uma capa. Retorna do cache se ja houver; senao baixa.

        Compativel com:
        - request(url)
        - request(url, callback)          (uso interno legado)
        - request(url, size, callback)

        ``callback`` e chamado com ``(url, pixmap)`` quando pronta.
        """
        key = (url or "").strip()
        if not key:
            return None

        # assinatura flexivel
        cb = callback
        if callable(size_or_callback) and cb is None:
            cb = size_or_callback

        cached = self.pixmap_for(key)
        if cached is not None:
            if callable(cb):
                cb(key, cached)
            return cached

        # evita disparar request duplicado; acumula callbacks
        # Os callbacks de cada URL ficam sempre numa lista: _on_reply itera sobre ela.
        if callable(cb):
            waiting = self._callbacks.setdefault(key, [])
            if cb not in waiting:
                waiting.append(cb)

        if key in self._pending:
            return None

        self._pending.add(key)
        req = QNetworkRequest(QUrl(key))
        req.setAttribute(
            QNetworkRequest.Attribute.CacheLoadControlAttribute,
            QNetworkRequest.CacheLoadControl.PreferCache,
        )
        req.setAttribute(QNetworkRequest.Attribute.CacheSaveControlAttribute, True)
        req.setAttribute(
            QNetworkRequest.Attribute.RedirectPolicyAttribute,
            QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy,
        )
        reply = self._network.get(req)
        reply.finished.connect(lambda u=key, r=reply: self._on_reply(u, r))
        return None

    def load(self, url: str, target: Any, seed: str = "") -> None:
        """Compatibilidade: carrega URL e aplica no widget alvo.

        O ``target`` pode ter ``set_cover(pixmap_or_none, seed)`` ou ser
        atualizado via callback. ``seed`` é repassado ao widget quando possível.
        """
        key = (url or "").strip()
        if hasattr(target, "set_url"):
            # deixa o próprio widget controlar o estado/seed
            try:
                target.set_url(key, seed)
                return
            except Exception:
                pass

        def _apply(u: str, pix: QPixmap) -> None:
            if target is None:
                return
            try:
                if hasattr(target, "set_pixmap"):
                    target.set_pixmap(pix)
                elif hasattr(target, "set_cover"):
                    target.set_cover(key, seed)
                elif hasattr(target, "setPixmap"):
                    target.setPixmap(pix)
            except RuntimeError:
                # widget já foi destruído
                return

        pix = self.request(key, 0, _apply)
        if pix is not None:
            _apply(key, pix)

    def _on_reply(self, url: str, reply: QNetworkReply) -> None:
        self._pending.discard(url)
        pixmap = QPixmap()
        error = reply.error()
        if error == QNetworkReply.NetworkError.NoError:
            data = bytes(reply.readAll())
            pixmap.loadFromData(data)
        reply.deleteLater()
        if not pixmap.isNull():
            self._pixmaps[url] = pixmap
        callbacks = self._callbacks.pop(url, [])
        for cb in callbacks:
            try:
                cb(url, pixmap)
            except Exception:  # noqa: BLE001 - um widget destruído não derruba os outros
                logger.debug("callback de capa falhou", exc_info=True)
        self.ready.emit(url, pixmap)


class CoverLabel(QWidget):
    """Capa com cantos retos e placeholder colorido quando não há imagem.

    O argumento histórico ``radius`` é aceito por compatibilidade mas
    ignorado: o clip é quadrado (regra square), exceto o ramo ``circle``.

    Compatível com dois estilos de uso:
    - Novo (widgets/pages): ``CoverLabel(loader, 176, icon_name="music", parent=self)``
      e depois ``set_source(url)`` / ``set_cover(url, seed)``.
    - Legado (player bar): ``CoverLabel(56)`` e depois
      ``set_placeholder("note")``; o loader chama ``set_cover(pixmap, seed)``.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        # Detecta forma antiga: CoverLabel(size, radius=..., parent=None)
        loader = None
        size = 48
        radius = 8
        circle = False
        icon_name = "music"
        diameter = 0
        parent = None

        # Extrai kwargs conhecidos
        if "loader" in kwargs:
            loader = kwargs.pop("loader")
        if "size" in kwargs:
            size = kwargs.pop("size")
        if "radius" in kwargs:
            radius = kwargs.pop("radius")
        if "circle" in kwargs:
            circle = kwargs.pop("circle")
        if "icon_name" in kwargs:
            icon_name = kwargs.pop("icon_name")
        if "diameter" in kwargs:
            diameter = kwargs.pop("diameter")
        if "parent" in kwargs:
            parent = kwargs.pop("parent")

        # Args posicionais
        remaining = list(args)
        # Se o primeiro arg é um QObject parent (caso raro), tratar
        if remaining and isinstance(remaining[0], QWidget):
            parent = remaining.pop(0)
        elif remaining and isinstance(remaining[0], int):
            # Forma antiga: CoverLabel(size, ...)
            size = int(remaining.pop(0))
            if remaining and isinstance(remaining[0], int):
                radius = int(remaining.pop(0))
        else:
            # Forma nova: CoverLabel(loader, size, radius?, ...)
            if remaining:
                loader = remaining.pop(0)
            if remaining and isinstance(remaining[0], int):
                size = int(remaining.pop(0))
            if remaining and isinstance(remaining[0], int):
                radius = int(remaining.pop(0))

        # Se sobrou algo e parece parent
        if remaining and isinstance(remaining[0], QWidget):
            parent = remaining.pop(0)
        # Se sobrou um QObject como parent (posição final comum)
        if remaining and parent is None and isinstance(remaining[-1], QWidget):
            parent = remaining.pop(-1)

        # ``radius`` segue parseado (assinatura histórica) mas nunca usado:
        # o raio efetivo é sempre 0 (ver self._radius abaixo).
        _ = radius
        super().__init__(parent)
        self.setObjectName("CardArt")
        self._loader = loader
        self._pixmap: QPixmap | None = None
        self._url = ""
        self._seed = ""
        # Cantos retos (regra square do DESIGN.md): o argumento histórico
        # ``radius`` é ignorado — capas quadradas não perdem nada com o
        # clip quadrado. O ramo ``circle`` (avatar de artista) segue o
        # único formato circular do desktop, por semântica, não decoração.
        self._radius = 0
        self._circle = bool(circle)
        self._icon_name = icon_name or "music"
        dim = _clamp_dim(diameter or size)
        self.setFixedSize(dim, dim)

    def _apply_size(self, size: int) -> None:
        dim = _clamp_dim(size)
        if self.width() != dim or self.height() != dim:
            self.setFixedSize(dim, dim)
            self.update()

    def set_placeholder(self, name: str = "music") -> None:
        self._icon_name = name or "music"
        self._pixmap = None
        self._url = ""
        self.update()

    def set_icon_name(self, name: str) -> None:
        self._icon_name = name or "music"
        if self._pixmap is None:
            self.update()

    def set_url(self, url: str | None, seed: str = "") -> None:
        """Compat: define URL e carrega via loader se disponível."""
        if seed:
            self._seed = seed
        self.set_source(url or "")

    def set_source(self, url: str | None) -> None:
        url = (url or "").strip()
        if url == self._url and (self._pixmap is not None or not url):
            return
        self._url = url
        self._seed = url or self._seed
        if not url:
            self._pixmap = None
            self.update()
            return
        if self._loader is None:
            # sem loader, não há como baixar; mantém placeholder
            self.update()
            return
        cached = self._loader.pixmap_for(url)
        if cached is not None and not cached.isNull():
            self._pixmap = cached
            self.update()
            return
        self._pixmap = None
        self.update()
        self._loader.request(url, self._on_ready)

    def set_cover(self, url_or_pixmap: Any, seed: str = "") -> None:
        """API flexível usada por código novo e legado.

        - ``set_cover(url, seed)`` (widgets novos / compat)
        - ``set_cover(pixmap, seed)`` ou ``set_cover(None, seed)`` (loader legado)
        """
        if isinstance(url_or_pixmap, QPixmap):
            self._pixmap = None if url_or_pixmap.isNull() else url_or_pixmap
            if seed:
                self._seed = seed
            self.update()
            return
        if url_or_pixmap is None:
            self._pixmap = None
            if seed:
                self._seed = seed
            self.update()
            return
        # string URL
        self._seed = seed or str(url_or_pixmap)
        self.set_source(str(url_or_pixmap))

    def _on_ready(self, url: str, pixmap: QPixmap | None) -> None:
        if url != self._url:
            return
        self._pixmap = pixmap
        self.update()

    def paintEvent(self, event: Any) -> None:  # noqa: N802
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        rect = self.rect()
        radius = min(self._radius, rect.width() // 2, rect.height() // 2)
        if self._circle:
            radius = rect.width() // 2

        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        painter.setClipPath(path)

        if self._pixmap is not None and not self._pixmap.isNull():
            self._paint_pixmap(painter, rect)
            painter.end()
            return

        # Placeholder gradiente determinístico (hash estável entre sessões)
        # e dessaturado: capas ausentes devem recuar, não competir com as reais.
        seed = self._seed or self._url or self._icon_name or "ytmusic"
        hue = int.from_bytes(hashlib.md5(seed.encode("utf-8", "ignore")).digest()[:2], "big") % 360
        c1 = QColor.fromHsl(hue, 42, 44)
        c2 = QColor.fromHsl((hue + 35) % 360, 48, 27)
        grad = QLinearGradient(0, 0, rect.width(), rect.height())
        grad.setColorAt(0.0, c1)
        grad.setColorAt(1.0, c2)
        painter.fillPath(path, QBrush(grad))

        # Ícone central
        icon_size = max(18, min(rect.width(), rect.height()) // 3)
        icon_rect = QRect(
            rect.center().x() - icon_size // 2,
            rect.center().y() - icon_size // 2,
            icon_size,
            icon_size,
        )
        icon = icons.icon(self._icon_name, QColor(255, 255, 255, 210), icon_size)
        icon.paint(painter, icon_rect)

        painter.end()

    def _paint_pixmap(self, painter: QPainter, rect: QRect) -> None:
        pix = self._pixmap
        if pix is None or pix.isNull():
            return
        scaled = pix.scaled(
            rect.size() * self.devicePixelRatioF(),
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        # Central crop
        x = max(0, (scaled.width() - int(rect.width() * self.devicePixelRatioF())) // 2)
        y = max(0, (scaled.height() - int(rect.height() * self.devicePixelRatioF())) // 2)
        scaled = scaled.copy(
            x,
            y,
            min(scaled.width(), int(rect.width() * self.devicePixelRatioF())),
            min(scaled.height(), int(rect.height() * self.devicePixelRatioF())),
        )
        scaled.setDevicePixelRatio(self.devicePixelRatioF())
        painter.drawPixmap(rect, scaled)


# Compatibilidade: a main window/pages usam o nome ArtworkCache.
ArtworkCache = ArtworkLoader
