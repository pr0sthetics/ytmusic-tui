"""Player de áudio do app desktop: QtMultimedia + URL resolvida pelo yt-dlp.

Por que não reutilizar ``ytmusic_tui.player``: ele depende de libmpv
(``python-mpv``), que no Windows exige a DLL do mpv instalada — justamente a
dependência que um app desktop próprio não deve impor. Aqui o yt-dlp resolve a
URL de áudio e o ``QMediaPlayer`` toca direto pelo backend nativo do Windows
(Media Foundation).

Consequência prática: o formato preferido é m4a/AAC. O Media Foundation
decodifica mp4a nativamente; webm/opus não é garantido, então o formato
aparece por último na cadeia de fallback.
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

from ytmusic_tui.desktop.models import PlayItem
from ytmusic_tui.urls import watch_url

__all__ = ["AudioPlayer", "QUALITY_FORMATS", "resolve_stream_url"]

logger = logging.getLogger("ytmusic_tui.desktop.audio")

#: Cadeias de formato por qualidade. Em todas elas o m4a vem primeiro porque o
#: backend do Windows toca AAC nativo; o resto é fallback.
QUALITY_FORMATS: dict[str, str] = {
    "low": "worstaudio[ext=m4a]/worstaudio/worst",
    "medium": "bestaudio[abr<=128][ext=m4a]/bestaudio[ext=m4a]/bestaudio[abr<=128]/bestaudio",
    "high": "bestaudio[ext=m4a]/bestaudio[acodec^=mp4a]/bestaudio",
    "best": "bestaudio[ext=m4a]/bestaudio",
}


#: URLs já resolvidas: (video_id, formato) -> (url, instante em que expira).
#: As URLs do YouTube valem ~6 h; guardamos por 4 h para ter folga.
_URL_TTL_SECONDS = 4 * 60 * 60
_url_cache: dict[tuple[str, str], tuple[str, float]] = {}
_cache_lock = threading.Lock()
_key_locks: dict[tuple[str, str], threading.Lock] = {}


def cached_stream_url(video_id: str, audio_format: str) -> str | None:
    """URL ainda válida no cache (ou ``None``)."""
    with _cache_lock:
        entry = _url_cache.get((video_id, audio_format))
    if entry and entry[1] > time.monotonic():
        return entry[0]
    return None


def resolve_stream_url(video_id: str, audio_format: str = "bestaudio[ext=m4a]/bestaudio") -> str:
    """URL de áudio de ``video_id``: do cache, ou resolvida pelo yt-dlp (sem baixar).

    Roda em thread de trabalho. Se uma pré-busca da mesma faixa já está em
    andamento, espera por ela em vez de repetir a consulta.
    """
    key = (video_id, audio_format)
    with _cache_lock:
        key_lock = _key_locks.setdefault(key, threading.Lock())
    with key_lock:
        cached = cached_stream_url(video_id, audio_format)
        if cached:
            return cached
        url = _extract_stream_url(video_id, audio_format)
        with _cache_lock:
            _url_cache[key] = (url, time.monotonic() + _URL_TTL_SECONDS)
        return url


def _extract_stream_url(video_id: str, audio_format: str) -> str:
    """Consulta o yt-dlp (bloqueante, alguns segundos)."""
    import yt_dlp

    options: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "format": audio_format,
        "socket_timeout": 20,
    }
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(watch_url(video_id), download=False)

    if not isinstance(info, dict):
        raise RuntimeError("resposta inesperada do yt-dlp")

    url = info.get("url")
    if isinstance(url, str) and url:
        return url

    # ``format`` com fallback devolve o escolhido; quando vem uma lista de
    # formatos, procura o último somente-áudio com URL.
    for candidate in reversed(info.get("formats") or []):
        if not isinstance(candidate, dict):
            continue
        if candidate.get("vcodec") in (None, "none") and candidate.get("url"):
            return str(candidate["url"])
    raise RuntimeError("nenhum stream de áudio disponível para esta faixa")


class _ResolveSignals(QObject):
    """Sinais do resolvedor (vive no objeto, atravessa threads via Qt)."""

    resolved = Signal(int, str)
    failed = Signal(int, str)


class _ResolveJob(QRunnable):
    """Resolve a URL de uma faixa em uma thread do pool."""

    def __init__(self, token: int, video_id: str, audio_format: str, signals: _ResolveSignals):
        super().__init__()
        self._token = token
        self._video_id = video_id
        self._format = audio_format
        self._signals = signals

    def run(self) -> None:  # pragma: no cover - depende de rede
        try:
            url = resolve_stream_url(self._video_id, self._format)
        except Exception as exc:  # noqa: BLE001 - a UI mostra a mensagem
            logger.warning("falha ao resolver stream de %s: %s", self._video_id, exc)
            self._signals.failed.emit(self._token, str(exc))
            return
        self._signals.resolved.emit(self._token, url)


class _PrefetchJob(QRunnable):
    """Resolve a URL de uma faixa futura e só guarda no cache."""

    def __init__(self, video_id: str, audio_format: str) -> None:
        super().__init__()
        self._video_id = video_id
        self._format = audio_format

    def run(self) -> None:  # pragma: no cover - depende de rede
        try:
            if self._video_id:
                resolve_stream_url(self._video_id, self._format)
            else:
                import yt_dlp  # noqa: F401 - aquece o import (lento na 1ª vez)
        except Exception as exc:  # noqa: BLE001 - pré-busca é só otimização
            logger.debug("pré-busca falhou para %s: %s", self._video_id, exc)


class _CallableValue:
    """Valor que funciona tanto como atributo quanto como chamada.

    Permite ``player.current`` e ``player.current()`` sem quebrar nenhum
    chamador — o ``main_window`` usa estilo de método, enquanto o acesso por
    atributo também continua válido.
    """

    __slots__ = ("_value",)

    def __init__(self, value: Any) -> None:
        self._value = value

    def __call__(self) -> Any:
        return self._value

    def __getattr__(self, name: str) -> Any:
        return getattr(self._value, name)

    def __bool__(self) -> bool:
        return bool(self._value)

    def __eq__(self, other: object) -> bool:
        if isinstance(other, _CallableValue):
            return bool(self._value == other._value)
        return bool(self._value == other)

    def __ne__(self, other: object) -> bool:
        return not self.__eq__(other)

    def __hash__(self) -> int:
        try:
            return hash(self._value)
        except TypeError:
            return id(self)

    def __repr__(self) -> str:
        return repr(self._value)

    def __str__(self) -> str:
        return str(self._value)


class _CallableInt(int):
    """``int`` que também pode ser chamado (``player.volume()``)."""

    def __new__(cls, value: Any) -> _CallableInt:
        return int.__new__(cls, int(value))

    def __call__(self) -> int:
        return int(self)


class AudioPlayer(QObject):
    """Wrapper do ``QMediaPlayer`` com a API que as páginas consomem.

    Sinais:

    - ``trackStarted(PlayItem)``: a faixa entrou em reprodução (ou carregando);
    - ``playbackStateChanged(str)``: ``loading``/``playing``/``paused``/``stopped``;
    - ``positionChanged(float, float)``: posição e duração em segundos;
    - ``errorRaised(str)``: falha legível para o usuário;
    - ``finished()``: fim natural da faixa (a fila decide o que vem depois).
    """

    trackStarted = Signal(object)
    trackChanged = Signal(object)  # alias compat
    playbackStateChanged = Signal(str)
    stateChanged = Signal(str)  # alias compat
    positionChanged = Signal(float, float)
    durationChanged = Signal(float)
    errorRaised = Signal(str)
    finished = Signal()

    def __init__(
        self,
        parent: QObject | None = None,
        quality: str = "high",
        volume: int = 60,
        *args: Any,
        **kwargs: Any,
    ) -> None:
        # Aceita chamadas posicionais/keyword mistas usadas pela janela:
        # AudioPlayer(self), AudioPlayer(self, "high", 60), AudioPlayer(parent=self, ...)
        if "parent" in kwargs and parent is None:
            parent = kwargs.pop("parent")
        if "quality" in kwargs:
            quality = kwargs.pop("quality")
        if "volume" in kwargs:
            volume = kwargs.pop("volume")
        if args:
            # compat: AudioPlayer(parent, quality, volume?) legado posicional
            if len(args) >= 1 and isinstance(args[0], str):
                quality = args[0]
            if len(args) >= 2 and isinstance(args[1], int):
                volume = args[1]
        if isinstance(parent, str):
            quality = parent
            parent = None
        super().__init__(parent)
        self._format = QUALITY_FORMATS.get(quality, QUALITY_FORMATS["high"])
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(3)
        # Importa o yt-dlp em segundo plano já na abertura: a 1ª música não paga esse custo.
        self._pool.start(_PrefetchJob("", self._format))
        self._live: set[_ResolveSignals] = set()
        self._token = 0
        self._item: PlayItem | None = None
        self._duration_hint = 0.0
        self._volume = max(0, min(100, volume))
        self._muted = False

        self._output = QAudioOutput(self)
        self._output.setVolume(self._volume / 100)
        self._player = QMediaPlayer(self)
        self._player.setAudioOutput(self._output)
        self._player.positionChanged.connect(self._on_position)
        self._player.durationChanged.connect(self._on_duration)
        self._player.playbackStateChanged.connect(self._on_state)
        self._player.mediaStatusChanged.connect(self._on_status)
        self._player.errorOccurred.connect(self._on_error)

    # ------------------------------------------------------------------ API
    @property
    def current_item(self) -> _CallableValue:
        """Faixa atual (``None`` quando nada foi pedido ainda).

        Retorna um wrapper chamável: funciona como ``player.current_item`` e
        como ``player.current_item()``.
        """
        return _CallableValue(self._item)

    @property
    def current(self) -> _CallableValue:
        """Faixa atual (``None`` quando nada foi pedido ainda).

        Retorna um wrapper chamável: funciona como ``player.current`` e como
        ``player.current()`` (a main window chama como método).
        """
        return _CallableValue(self._item)

    @property
    def volume(self) -> _CallableInt:
        """Volume atual 0-100.

        Retorna um int chamável: funciona como ``player.volume`` e como
        ``player.volume()`` (a main window chama como método).
        """
        return _CallableInt(self._volume)

    @property
    def position_ms(self) -> _CallableInt:
        """Posição atual em ms (acessível como propriedade ou chamada)."""
        return _CallableInt(self._player.position())

    @property
    def duration_ms(self) -> _CallableInt:
        """Duração conhecida em ms (acessível como propriedade ou chamada)."""
        d = self._player.duration()
        if d and d > 0:
            return _CallableInt(d)
        return _CallableInt(int(self._duration_hint * 1000))

    def play(self, item: PlayItem) -> None:
        """Toca ``item``: arquivo local direto, stream resolvido em background."""
        self._token += 1
        token = self._token
        self._item = item
        self._duration_hint = float(item.duration or 0)
        self._player.stop()
        self._player.setSource(QUrl())
        self.trackStarted.emit(item)
        self.trackChanged.emit(item)

        if item.local_path and Path(item.local_path).is_file():
            self.playbackStateChanged.emit("loading")
            self.stateChanged.emit("loading")
            self._start_source(QUrl.fromLocalFile(item.local_path))
            return

        if not item.video_id:
            self.playbackStateChanged.emit("stopped")
            self.stateChanged.emit("stopped")
            self.errorRaised.emit("faixa sem arquivo local e sem identificador remoto")
            return

        self.playbackStateChanged.emit("loading")
        self.stateChanged.emit("loading")
        cached = cached_stream_url(item.video_id, self._format)
        if cached:
            self._start_source(QUrl(cached))
            return
        signals = _ResolveSignals()
        signals.resolved.connect(lambda t, url: self._on_resolved(token, t, url))
        signals.failed.connect(lambda t, msg: self._on_resolve_failed(token, t, msg))
        self._live.add(signals)
        self._pool.start(_ResolveJob(token, item.video_id, self._format, signals))

    def prefetch(self, item: PlayItem | None) -> None:
        """Resolve antes a URL de uma faixa que deve tocar em seguida."""
        if item is None or not item.video_id:
            return
        if item.local_path and Path(item.local_path).is_file():
            return
        if cached_stream_url(item.video_id, self._format):
            return
        self._pool.start(_PrefetchJob(item.video_id, self._format))

    def toggle(self) -> None:
        """Alterna play/pause."""
        if self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self._player.pause()
        else:
            self._player.play()

    def toggle_pause(self) -> None:
        """Alias de toggle() usado pela UI."""
        self.toggle()

    def stop(self) -> None:
        """Para a reprodução e descarta a faixa atual."""
        self._token += 1
        self._player.stop()
        self._player.setSource(QUrl())
        self._item = None
        self._duration_hint = 0.0
        self.playbackStateChanged.emit("stopped")
        self.stateChanged.emit("stopped")

    def seek(self, seconds: float) -> None:
        """Pula para ``seconds`` (o player ignora fora do intervalo)."""
        self._player.setPosition(max(0, int(seconds * 1000)))

    def duration(self) -> float:
        """Duração conhecida da faixa em segundos (0 quando desconhecida)."""
        player_duration = self._player.duration()
        if player_duration and player_duration > 0:
            return float(player_duration) / 1000
        return self._duration_hint

    def position(self) -> float:
        """Posição atual em segundos."""
        return float(self._player.position()) / 1000

    def set_volume(self, volume: int) -> None:
        """Volume 0-100 aplicado na saída de áudio."""
        self._volume = max(0, min(100, int(volume)))
        self._output.setVolume(self._volume / 100)

    def get_volume(self) -> int:
        """Volume atual 0-100 (alias de ``volume()``)."""
        return self._volume

    def set_muted(self, muted: bool) -> None:
        """Liga/desliga o mudo."""
        self._muted = bool(muted)
        self._output.setMuted(self._muted)

    def is_muted(self) -> bool:
        """True com a saída muda."""
        return self._muted

    def is_playing(self) -> bool:
        """True quando o backend está tocando de fato."""
        return bool(self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState)

    def shutdown(self) -> None:
        """Para o player e o pool (chamado ao fechar a janela)."""
        self._token += 1
        self._player.stop()
        self._pool.clear()
        self._pool.waitForDone(1500)

    # ------------------------------------------------------------- internos
    def _start_source(self, url: QUrl) -> None:
        self._player.setSource(url)
        self._player.play()

    def _on_resolved(self, token: int, resolved_token: int, url: str) -> None:
        """Chegou uma URL; descarta se a faixa já mudou (token obsoleto)."""
        self._live = {s for s in self._live if s is not self.sender()}
        if resolved_token != token:
            return
        self._start_source(QUrl(url))

    def _on_resolve_failed(self, token: int, failed_token: int, message: str) -> None:
        """Falha ao resolver o stream."""
        self._live = {s for s in self._live if s is not self.sender()}
        if failed_token != token:
            return
        self.playbackStateChanged.emit("stopped")
        self.stateChanged.emit("stopped")
        self.errorRaised.emit(f"não foi possível abrir o áudio: {message}")

    def _on_state(self, state: QMediaPlayer.PlaybackState) -> None:
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.playbackStateChanged.emit("playing")
            self.stateChanged.emit("playing")
        elif state == QMediaPlayer.PlaybackState.PausedState:
            self.playbackStateChanged.emit("paused")
            self.stateChanged.emit("paused")
        elif self._item is not None:
            self.playbackStateChanged.emit("stopped")
            self.stateChanged.emit("stopped")

    def _on_status(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.finished.emit()

    def _on_position(self, position_ms: int) -> None:
        duration = self._duration_hint
        player_duration = self._player.duration()
        if player_duration and player_duration > 0:
            duration = player_duration / 1000
        self.positionChanged.emit(position_ms / 1000, duration)

    def _on_duration(self, duration_ms: int) -> None:
        if duration_ms and duration_ms > 0:
            self._duration_hint = duration_ms / 1000
            self.durationChanged.emit(self._duration_hint)
            self.positionChanged.emit(self._player.position() / 1000, self._duration_hint)

    def _on_error(self, *_args: Any) -> None:
        message = self._player.errorString() or "erro desconhecido do player"
        self.playbackStateChanged.emit("stopped")
        self.stateChanged.emit("stopped")
        self.errorRaised.emit(f"falha na reprodução: {message}")
