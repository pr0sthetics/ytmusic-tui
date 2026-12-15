"""Núcleo puro do MPRIS: estado -> propriedades da especificação.

Sem ``dbus``, sem Textual, sem mpv: tudo aqui é função de dados, testável
sem barramento sessão. O transporte (``service.py``) converte os tipos
puros (``str``/``int``/``bool``/``list[str]``) para os variantes do D-Bus
na borda.

Regras que este módulo garante:

- **Cópias, nunca referência**: o ``TrackInfo`` do player é mutável e os
  observers do mpv atualizam posição/duração in-place; o snapshot copia
  via :func:`dataclasses.replace` antes de cruzar para a thread D-Bus.
- **Trackid monotônico por processo**: incrementa a cada faixa nova, para
  ``SetPosition`` validar a faixa certa e para clientes (journal,
  ``playerctl``) verem troca de faixa mesmo quando a mesma música se
  repete (repeat-one gera trackid novo — comportamento aceito).
- **Omissões honestas**: campo vazio/0 sai do dicionário em vez de entrar
  como ``""``/``0`` — ``length`` sem duração conhecida não vira mentira.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal

from ytmusic_tui.player import PlayerState, TrackInfo

#: Status do MPRIS (``org.mpris.MediaPlayer2.Player.PlaybackStatus``).
PlaybackStatus = Literal["Playing", "Paused", "Stopped"]

LOOP_NONE = "None"
LOOP_PLAYLIST = "Playlist"
LOOP_TRACK = "Track"

#: Object path da "faixa vazia" (nada tocando): o spec exige um trackid
#: sempre presente em Metadata, mesmo parado.
EMPTY_TRACK_ID = "/org/mpris/MediaPlayer2/track/0"

_TRACK_PATH_PREFIX = "/org/mpris/MediaPlayer2/track/"


def status_from_state(state: PlayerState) -> PlaybackStatus:
    """Mapeia o estado do player para o ``PlaybackStatus`` do MPRIS.

    O spec não tem "Loading": durante o load, a faixa nova aparece com
    status ``Stopped`` até o ``play`` chegar (segundos depois).
    """
    if state is PlayerState.PLAYING:
        return "Playing"
    if state is PlayerState.PAUSED:
        return "Paused"
    return "Stopped"


def seconds_to_us(seconds: float) -> int:
    """Segundos (float) -> microssegundos (int64 do D-Bus)."""
    return int(round(float(seconds) * 1_000_000))


def loop_status_from_repeat(repeat: str) -> str:
    """``RepeatMode`` da fila -> ``LoopStatus`` do MPRIS."""
    return {
        "off": LOOP_NONE,
        "all": LOOP_PLAYLIST,
        "one": LOOP_TRACK,
    }.get(str(repeat), LOOP_NONE)


def repeat_from_loop_status(loop_status: str) -> str | None:
    """``LoopStatus`` do MPRIS -> valor de ``RepeatMode`` (``None`` se estranho)."""
    return {
        LOOP_NONE: "off",
        LOOP_PLAYLIST: "all",
        LOOP_TRACK: "one",
    }.get(loop_status)


def artists_list(artist: str) -> list[str]:
    """Artista único do ``TrackInfo`` (``", "``-joinado) -> lista MPRIS.

    Artista com vírgula no nome é raríssimo no YouTube Music; o split é o
    compromisso aceito no MVP (matching perfeito exigiria mudar o modelo).
    """
    return [part.strip() for part in str(artist or "").split(", ") if part.strip()]


def url_from_track(track: TrackInfo) -> str:
    """URL pública da faixa: watch http, ou ``file://`` quando local.

    Faixa de biblioteca baixada guarda o caminho cru em ``source_url``
    (``playback_controller._track_info_from_library``); stream guarda a
    URL http(s) do serviço.
    """
    source = str(track.source_url or "")
    if source.startswith(("http://", "https://")):
        return source
    if source:
        try:
            return Path(source).as_uri()
        except ValueError:
            # Caminho relativo nao tem URI file://: omitir xesam:url e
            # seguir — metadata nunca deve derrubar quem publica.
            return ""
    if track.video_id:
        return f"https://www.youtube.com/watch?v={track.video_id}"
    return ""


@dataclass(frozen=True)
class PlaybackSnapshot:
    """Fotografia imutável do estado anunciável pelo MPRIS.

    Construída na thread da UI (a partir dos eventos do player) e lida na
    thread D-Bus; congelada e só com tipos puros, dispensa lock de leitura
    — a troca do snapshot é a publicação.
    """

    status: PlaybackStatus = "Stopped"
    track: TrackInfo | None = None
    track_id: str = EMPTY_TRACK_ID
    position_us: int = 0
    volume: float = 0.0
    shuffle: bool = False
    loop_status: str = LOOP_NONE
    can_go_next: bool = False
    can_go_previous: bool = False
    can_seek: bool = False


def snapshot_track(track: TrackInfo | None) -> TrackInfo | None:
    """Cópia defensiva da faixa (o original é mutado pelos observers)."""
    return replace(track) if track is not None else None


class TrackIdAllocator:
    """Trackids monotônicos: novo a cada troca de faixa, estável entre ticks."""

    def __init__(self) -> None:
        self._counter = 0
        self._current = EMPTY_TRACK_ID

    @property
    def current(self) -> str:
        return self._current

    def advance(self) -> str:
        """Gera o próximo trackid (primeira faixa = ``.../track/1``)."""
        self._counter += 1
        self._current = f"{_TRACK_PATH_PREFIX}{self._counter}"
        return self._current


def metadata_from_snapshot(snapshot: PlaybackSnapshot) -> dict[str, object]:
    """Dicionário ``a{sv}`` de ``Metadata`` em tipos puros do D-Bus.

    A conversão para ``dbus.String``/``dbus.Int64``/``dbus.ObjectPath``
    acontece só no transporte. Campos vazios são omitidos (ver docstring
    do módulo).
    """
    metadata: dict[str, object] = {"mpris:trackid": snapshot.track_id}
    track = snapshot.track
    if track is None:
        return metadata
    if track.title:
        metadata["xesam:title"] = track.title
    artists = artists_list(track.artist)
    if artists:
        metadata["xesam:artist"] = artists
    if track.album:
        metadata["xesam:album"] = track.album
    url = url_from_track(track)
    if url:
        metadata["xesam:url"] = url
    if track.thumbnail_url:
        metadata["mpris:artUrl"] = track.thumbnail_url
    duration_us = seconds_to_us(track.duration or 0.0)
    if duration_us > 0:
        metadata["length"] = duration_us
    return metadata


def changed_properties(
    previous: PlaybackSnapshot, current: PlaybackSnapshot
) -> dict[str, object]:
    """Propriedades cujo valor mudou entre dois snapshots (dif mínimo).

    É o payload do sinal ``PropertiesChanged``: só o que mudou entra, para
    clientes como ``playerctl`` e o applet de som não redesenharem à toa.
    ``Position`` muda a cada tick e por isso nunca entra aqui — ela é lida
    sob demanda (e ``Seeked`` cobre o seek explícito).
    """
    changed: dict[str, object] = {}
    if previous.status != current.status:
        changed["PlaybackStatus"] = current.status
    prev_meta = metadata_from_snapshot(previous)
    curr_meta = metadata_from_snapshot(current)
    if prev_meta != curr_meta:
        changed["Metadata"] = curr_meta
    if previous.shuffle != current.shuffle:
        changed["Shuffle"] = current.shuffle
    if previous.loop_status != current.loop_status:
        changed["LoopStatus"] = current.loop_status
    if previous.volume != current.volume:
        changed["Volume"] = current.volume
    if previous.can_go_next != current.can_go_next:
        changed["CanGoNext"] = current.can_go_next
    if previous.can_go_previous != current.can_go_previous:
        changed["CanGoPrevious"] = current.can_go_previous
    if previous.can_seek != current.can_seek:
        changed["CanSeek"] = current.can_seek
    return changed
