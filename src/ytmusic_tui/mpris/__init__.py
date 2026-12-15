"""Interface MPRIS (``org.mpris.MediaPlayer2``) — controle pelo sistema.

O pacote é opcional e Linux-only: sem o extra ``[mpris]`` (``dbus-python``)
instalado, ou sem barramento de sessão, ``import ytmusic_tui`` continua
funcionando — :func:`try_mpris_service` devolve ``None`` e a TUI roda sem
se anunciar. Nenhum import de ``dbus`` acontece neste módulo nem no topo
do pacote: o transporte importa tardiamente em ``service.py``.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from ytmusic_tui.log import log_event
from ytmusic_tui.mpris.core import (
    PlaybackSnapshot,
    metadata_from_snapshot,
    seconds_to_us,
    status_from_state,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from textual.app import App

    from ytmusic_tui.mpris.control import PlaybackControl
    from ytmusic_tui.mpris.service import Dispatcher, MprisService
    from ytmusic_tui.player import MPVPlayer
    from ytmusic_tui.tui.queue import PlaybackQueue

logger = logging.getLogger(__name__)

__all__ = [
    "PlaybackSnapshot",
    "metadata_from_snapshot",
    "seconds_to_us",
    "status_from_state",
    "try_mpris_service",
]


def try_mpris_service(
    *,
    app: App,
    control: PlaybackControl,
    player: MPVPlayer,
    queue: PlaybackQueue,
    dispatch: Dispatcher | None = None,
) -> MprisService | None:
    """Sobe o serviço MPRIS; ``None`` silencioso quando indisponível.

    ``dispatch`` default é ``app.call_from_thread`` (Textual), que executa
    o comando na thread da UI — é por essa fronteira que todo método
    D-Bus entra. Idempotente por instância: quem chama guarda a
    referência e para no ``on_unmount``.
    """
    if dispatch is None:
        dispatch = app.call_from_thread  # type: ignore[assignment]
    try:
        from ytmusic_tui.mpris.service import MprisService
    except Exception as exc:  # extra [mpris] não instalado
        log_event("mpris", "mpris_unavailable", f"MPRIS indisponível: {exc}")
        return None
    service = MprisService(
        dispatch=dispatch,
        control=control,
        player=player,
        queue=queue,
    )
    if not service.start():
        return None
    log_event("mpris", "mpris_started", "org.mpris.MediaPlayer2.ytmusic_tui anunciado")
    return service


def _unused(_callback: Callable[..., object]) -> None:  # pragma: no cover
    """Mantém o import de ``Callable`` usado sob ``TYPE_CHECKING``."""
