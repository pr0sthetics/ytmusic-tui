"""Transporte D-Bus do MPRIS (``org.mpris.MediaPlayer2``).

O ``dbus-python`` só é importado aqui dentro: sem o extra opcional
``[mpris]`` instalado (ou fora do Linux, ou sem barramento de sessão), o
pacote ``ytmusic_tui.mpris`` importa normalmente e
:func:`try_mpris_service` devolve ``None`` — degradação silenciosa, como
o ``NullHandler`` do pacote em ``ytmusic_tui/__init__.py``.

Threading (a regra que não pode quebrar — ver Q14/T11.1 em ``tui/app.py``):

1. **Métodos recebidos na thread GLib jamais executam playback ali.**
   Eles despacham para a thread da UI com ``app.call_from_thread`` e
   retornam; o load do mpv é assíncrono (``loading`` -> ``play`` chegam
   depois), então nenhuma chamada D-Bus espera o motor.
2. **Estado UI -> D-Bus** chega por dois assinantes que *não* bloqueiam
   quem chama: o callback de ``player.on_event`` (roda na thread do
   libmpv) só atualiza o snapshot sob lock e agenda o ``PropertiesChanged``
   via ``GLib.idle_add``; o listener da fila (thread da UI) faz o mesmo
   para ``LoopStatus``/``Shuffle``. Não dependemos de
   ``_handle_player_event`` porque ele pode descartar eventos no teardown.
3. **Shutdown** para o MPRIS antes de ``player.shutdown()`` e remove os
   assinantes antes do ``join`` da thread GLib — mesma ordem T11-R2.

As leituras (``Get``/``GetAll``) leem o snapshot imutável publicado pela
thread da UI: a thread D-Bus nunca chama o player nem toca widgets.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from ytmusic_tui.log import log_event
from ytmusic_tui.mpris.core import (
    EMPTY_TRACK_ID,
    PlaybackSnapshot,
    TrackIdAllocator,
    changed_properties,
    loop_status_from_repeat,
    metadata_from_snapshot,
    seconds_to_us,
    snapshot_track,
    status_from_state,
)
from ytmusic_tui.player import PlayerEvent

if TYPE_CHECKING:
    from ytmusic_tui.mpris.control import PlaybackControl
    from ytmusic_tui.player import MPVPlayer
    from ytmusic_tui.tui.queue import PlaybackQueue

logger = logging.getLogger(__name__)

BUS_NAME = "org.mpris.MediaPlayer2.ytmusic_tui"
OBJECT_PATH = "/org/mpris/MediaPlayer2"
PLAYER_INTERFACE = "org.mpris.MediaPlayer2.Player"
ROOT_INTERFACE = "org.mpris.MediaPlayer2"
PROPERTIES_INTERFACE = "org.freedesktop.DBus.Properties"
IDENTITY = "ytmusic-tui"

#: Assinante de eventos do player: recebe ``PlayerEvent`` (thread libmpv).
PlayerEventCallback = Callable[[PlayerEvent], None]
#: Listener da fila: sem argumentos (thread da UI).
QueueListener = Callable[[], None]
#: Despachante thread-safe para a thread da UI (``app.call_from_thread``).
Dispatcher = Callable[..., None]


def _load_dbus() -> tuple[Any, Any, Any]:
    """Importa (``dbus``, ``dbus.service``, ``GLib``) ou levanta ``ImportError``."""
    import dbus
    import dbus.service
    from gi.repository import GLib

    return dbus, dbus.service, GLib


class MprisService:
    """Serviço MPRIS: uma thread GLib, um nome no barramento, um objeto.

    Instanciar não sobe nada: :meth:`start` adquire o nome e dispara a
    thread; :meth:`stop` é idempotente. Quem monta é
    :func:`try_mpris_service`.
    """

    def __init__(
        self,
        *,
        dispatch: Dispatcher,
        control: PlaybackControl,
        player: MPVPlayer,
        queue: PlaybackQueue,
        bus_factory: Callable[[Any], Any] | None = None,
        mainloop_factory: Callable[[], Any] | None = None,
    ) -> None:
        self._dispatch = dispatch
        self._control = control
        self._player = player
        self._queue = queue
        self._bus_factory = bus_factory
        self._mainloop_factory = mainloop_factory
        self._lock = threading.Lock()
        self._track_ids = TrackIdAllocator()
        self._snapshot = PlaybackSnapshot(loop_status="None")
        self._pending: dict[str, Any] = {}
        self._object: Any = None
        self._bus_name: Any = None
        self._glib_loop: Any = None
        self._glib: Any = None
        self._thread: threading.Thread | None = None
        self._started = False
        self._stopped = False
        #: Setado na thread GLib só DEPOIS de BusName+objeto existirem:
        #: start() só devolve True (e só assina player/fila) com o nome
        #: realmente adquirido — nunca anuncia um serviço inalcançável.
        self._ready = threading.Event()

    # ===== Ciclo de vida =====

    def start(self) -> bool:
        """Adquire o nome no barramento e sobe a thread GLib.

        Devolve ``False`` (sem exceção) quando o barramento não responde
        ou o nome já está ocupado — duas instâncias da TUI: a segunda
        fica muda, em vez de roubar o nome da primeira.
        """
        if self._started or self._stopped:
            return self._started
        try:
            dbus, dbus_service, glib = _load_dbus()
        except Exception as exc:  # extra ausente / gi indisponível
            log_event("mpris.service", "mpris_unavailable", f"dbus indisponível: {exc}")
            return False

        self._glib = glib

        def _run() -> None:
            try:
                from dbus.mainloop.glib import DBusGMainLoop

                mainloop = DBusGMainLoop(set_as_default=True)
                bus = (
                    self._bus_factory(mainloop)
                    if self._bus_factory is not None
                    else dbus.SessionBus(mainloop=mainloop)
                )
                # do_not_queue: conflito vira NameExistsException em vez de
                # enfileirar calado — a segunda instância fica muda de
                # verdade, como promete a docstring de start().
                self._bus_name = dbus_service.BusName(
                    BUS_NAME, bus, do_not_queue=True
                )
                object_class = _build_object_class(dbus, dbus_service)
                self._object = object_class(bus, OBJECT_PATH, service=self)
                self._glib_loop = (
                    self._mainloop_factory()
                    if self._mainloop_factory is not None
                    else glib.MainLoop()
                )
                self._ready.set()
                self._glib_loop.run()
            except Exception as exc:  # sem barramento, nome ocupado etc.
                log_event(
                    "mpris.service", "mpris_unavailable", f"barramento indisponível: {exc}"
                )

        self._thread = threading.Thread(target=_run, name="mpris-dbus", daemon=True)
        self._thread.start()
        if not self._ready.wait(timeout=2.0):
            log_event(
                "mpris.service",
                "mpris_unavailable",
                "nome org.mpris.MediaPlayer2.ytmusic_tui não adquirido em 2s",
            )
            return False
        self._started = True
        # Assina só com o nome adquirido: evento que chegar a partir daqui
        # encontra o loop rodando e o idle_add enfileira — nada se perde.
        self._player.on_event(self._on_player_event)
        self._queue.add_listener(self._on_queue_changed)
        self._publish_snapshot(self._snapshot_from_player())
        return True

    def stop(self) -> None:
        """Para o serviço (idempotente): desassina, sai do loop, libera o nome.

        Só faz quit/join se o nome foi adquirido (``_ready``): parar um
        serviço que nunca subiu não pode deixar a thread GLib nascer
        depois do quit e virar zumbi segurando o nome.
        """
        if self._stopped:
            return
        self._stopped = True
        self._player.remove_callback(self._on_player_event)
        self._queue.remove_listener(self._on_queue_changed)
        if self._ready.is_set():
            loop = self._glib_loop
            if loop is not None:
                try:
                    # Acorda um poll bloqueado (barramento idle) para o
                    # quit fazer efeito na hora, não no próximo evento.
                    if self._glib is not None:
                        self._glib.idle_add(lambda: False)
                    loop.quit()
                except Exception:
                    logger.debug("falha ao sair do loop GLib do MPRIS", exc_info=True)
            thread = self._thread
            if thread is not None and thread is not threading.current_thread():
                thread.join(timeout=2.0)
                if thread.is_alive():
                    # Thread presa: NÃO soltar _bus_name/_object — a ref
                    # viva evita release_name cross-thread contra um loop
                    # ainda rodando. A thread é daemon: não trava a saída.
                    logger.debug("thread GLib do MPRIS não encerrou em 2s; refs mantidas")
                    self._started = False
                    return
        # O BusName é liberado só depois que o loop parou — nunca feche o
        # SessionBus de outra thread.
        self._bus_name = None
        self._object = None
        self._started = False

    # ===== Snapshot (publicado pela thread da UI / eventos) =====

    def snapshot(self) -> PlaybackSnapshot:
        """Snapshot corrente (leitura segura de qualquer thread)."""
        with self._lock:
            return self._snapshot

    def _publish_snapshot(self, snapshot: PlaybackSnapshot) -> dict[str, Any]:
        """Troca o snapshot e devolve o diff para ``PropertiesChanged``."""
        with self._lock:
            previous = self._snapshot
            self._snapshot = snapshot
            changed = changed_properties(previous, snapshot)
            if changed:
                self._pending = {**self._pending, **changed}
            return changed

    def _snapshot_from_player(self) -> PlaybackSnapshot:
        """Estado atual lido do player/fila (chamar na thread da UI/eventos).

        Leituras escalares sob o GIL; ``queue.current`` é check-then-index
        sem lock (dono único na UI) — corrida benigna possível se a UI
        encolher a fila no meio, engolida pelos callbacks do player.
        """
        track = snapshot_track(self._player.current_track)
        has_track = track is not None
        if has_track and self._track_ids.current == EMPTY_TRACK_ID:
            # Serviço iniciado no meio da reprodução: a faixa presente
            # precisa de trackid real, não do track/0 de "nada tocando".
            self._track_ids.advance()
        current = self._queue.current
        return PlaybackSnapshot(
            status=status_from_state(self._player.state),
            track=track,
            track_id=self._track_ids.current if has_track else EMPTY_TRACK_ID,
            position_us=seconds_to_us(self._player.get_position()),
            volume=self._player.get_volume() / 100.0,
            shuffle=self._queue.shuffle,
            loop_status=loop_status_from_repeat(str(self._queue.repeat.value)),
            can_go_next=current is not None,
            can_go_previous=current is not None,
            can_seek=track is not None and (track.duration or 0) > 0,
        )

    # ===== Assinantes (nunca bloqueiam quem chama) =====

    def _on_player_event(self, event: PlayerEvent) -> None:
        """Callback do player (thread do libmpv): só atualiza e agenda."""
        if self._stopped:
            return
        name = event.event
        if name in ("next", "previous", "track_ended", "loading"):
            # Pedidos/emissão, não fatos: quem executa é a MainScreen e o
            # fato chega como play seguinte. "loading" nem pode publicar:
            # o player o emite ANTES de trocar _current_track — publicar
            # aqui mostraria a faixa anterior por um instante (flicker).
            # "position" NÃO está aqui: cai no publish abaixo para a
            # Position avançar; changed_properties exclui Position, então
            # não sai PropertiesChanged a cada tick (~4x/s no player).
            return
        if name == "play":
            self._track_ids.advance()
        snapshot = self._snapshot_from_player()
        changed = self._publish_snapshot(snapshot)
        if name == "seeked":
            self._emit_seeked(seconds_to_us(event.data.get("position", 0.0)))
        if changed:
            self._schedule_flush()

    def _on_queue_changed(self) -> None:
        """Listener da fila (thread da UI): modos e navegação mudaram."""
        if self._stopped:
            return
        snapshot = self._snapshot_from_player()
        if self._publish_snapshot(snapshot):
            self._schedule_flush()

    # ===== Emissão na thread GLib =====

    def _schedule_flush(self) -> None:
        if self._object is None or self._glib is None:
            return
        self._glib.idle_add(self._flush_pending)

    def _flush_pending(self) -> bool:
        with self._lock:
            pending = self._pending
            self._pending = {}
        obj = self._object
        if obj is not None and pending:
            try:
                obj.emit_properties_changed(PLAYER_INTERFACE, pending)
            except Exception:
                logger.debug("falha ao emitir PropertiesChanged do MPRIS", exc_info=True)
        return False  # idle_add: remover o callback

    def _emit_seeked(self, position_us: int) -> None:
        if self._object is None or self._glib is None:
            return
        self._glib.idle_add(lambda: self._idle_emit_seeked(position_us))

    def _idle_emit_seeked(self, position_us: int) -> bool:
        """Callback idle do GLib: emite Seeked e pede remoção (False)."""
        self._emit_seeked_now(position_us)
        return False

    def _emit_seeked_now(self, position_us: int) -> None:
        obj = self._object
        if obj is not None:
            try:
                obj.emit_seeked(position_us)
            except Exception:
                logger.debug("falha ao emitir Seeked do MPRIS", exc_info=True)

    # ===== Comandos (thread GLib -> thread da UI) =====

    def _call(self, method: Callable[..., Any], *args: Any) -> None:
        """Despacha para a thread da UI sem bloquear a GLib no mpv.

        ``call_from_thread`` bloqueia até a UI responder — aceitável para
        estas ações curtas (o load é assíncrono). Nunca usar no caminho
        de eventos do player (recriaria o deadlock Q14).
        """
        try:
            self._dispatch(method, *args)
        except Exception:
            logger.debug("falha ao despachar comando MPRIS para a UI", exc_info=True)


def _build_object_class(dbus: Any, dbus_service: Any) -> type:
    """Monta a classe concreta do objeto D-Bus (interfaces Player+Root+Properties)."""

    class MprisObject(dbus_service.Object):
        def __init__(self, conn: Any, path: str, *, service: MprisService, **kwargs: Any) -> None:
            dbus_service.Object.__init__(self, conn, path, **kwargs)
            self._service = service
            self._dbus = dbus

        # --- helpers de variantes ---

        def _variant(self, value: Any) -> Any:
            if isinstance(value, bool):
                return dbus.Boolean(value)
            if isinstance(value, int):
                return dbus.Int64(value)
            if isinstance(value, float):
                return dbus.Double(value)
            if isinstance(value, str):
                return dbus.String(value)
            if isinstance(value, (list, tuple)):
                return dbus.Array([dbus.String(str(v)) for v in value], signature="s")
            if isinstance(value, dict):
                return dbus.Dictionary(
                    {dbus.String(str(k)): self._variant(v) for k, v in value.items()},
                    signature="sv",
                )
            return value

        def _metadata_variant(self, snapshot: PlaybackSnapshot) -> Any:
            meta = metadata_from_snapshot(snapshot)
            out: dict[Any, Any] = {}
            for key, value in meta.items():
                if key == "mpris:trackid":
                    out[dbus.String(key)] = dbus.ObjectPath(str(value))
                elif key == "length":
                    # metadata_from_snapshot so emite length como int (us).
                    assert isinstance(value, int)
                    out[dbus.String(key)] = dbus.Int64(value)
                else:
                    out[dbus.String(key)] = self._variant(value)
            return dbus.Dictionary(out, signature="sv")

        def _player_properties(self, snapshot: PlaybackSnapshot) -> dict[str, Any]:
            track = snapshot.track
            has_track = track is not None
            return {
                "PlaybackStatus": dbus.String(snapshot.status),
                "LoopStatus": dbus.String(snapshot.loop_status),
                "Shuffle": dbus.Boolean(snapshot.shuffle),
                "Metadata": self._metadata_variant(snapshot),
                "Volume": dbus.Double(snapshot.volume),
                "Position": dbus.Int64(snapshot.position_us),
                "MinimumRate": dbus.Double(1.0),
                "MaximumRate": dbus.Double(1.0),
                "CanPlay": dbus.Boolean(True),
                "CanPause": dbus.Boolean(has_track),
                "CanSeek": dbus.Boolean(snapshot.can_seek),
                "CanGoNext": dbus.Boolean(snapshot.can_go_next),
                "CanGoPrevious": dbus.Boolean(snapshot.can_go_previous),
                "CanControl": dbus.Boolean(True),
                "Rate": dbus.Double(1.0),
            }

        def _root_properties(self) -> dict[str, Any]:
            return {
                "CanQuit": dbus.Boolean(True),
                "CanRaise": dbus.Boolean(True),
                "HasTrackList": dbus.Boolean(False),
                "Identity": dbus.String(IDENTITY),
                "DesktopEntry": dbus.String(IDENTITY),
                "SupportedUriSchemes": dbus.Array([], signature="s"),
                "SupportedMimeTypes": dbus.Array([], signature="s"),
            }

        # --- org.freedesktop.DBus.Properties ---

        @dbus_service.method(
            PROPERTIES_INTERFACE, in_signature="ss", out_signature="v"
        )
        def Get(self, interface: str, prop: str) -> Any:  # noqa: N802 - nome do spec
            snapshot = self._service.snapshot()
            props: dict[str, Any] = {}
            if interface == PLAYER_INTERFACE:
                props = self._player_properties(snapshot)
            elif interface == ROOT_INTERFACE:
                props = self._root_properties()
            if prop not in props:
                raise dbus.exceptions.DBusException(
                    f"unknown property {prop}",
                    name="org.freedesktop.DBus.Error.InvalidArgs",
                )
            return props[prop]

        @dbus_service.method(PROPERTIES_INTERFACE, in_signature="s", out_signature="a{sv}")
        def GetAll(self, interface: str) -> Any:  # noqa: N802 - nome do spec
            snapshot = self._service.snapshot()
            if interface == PLAYER_INTERFACE:
                return self._player_properties(snapshot)
            if interface == ROOT_INTERFACE:
                return self._root_properties()
            if interface == "":
                # Spec: "" significa todas as interfaces do objeto.
                return {**self._root_properties(), **self._player_properties(snapshot)}
            return {}

        @dbus_service.method(PROPERTIES_INTERFACE, in_signature="ssv", out_signature="")
        def Set(  # noqa: N802 - nome do spec
            self, interface: str, prop: str, value: Any
        ) -> None:
            service = self._service
            invalid = "org.freedesktop.DBus.Error.InvalidArgs"
            if interface != PLAYER_INTERFACE:
                raise dbus.exceptions.DBusException(
                    f"unknown interface {interface}", name=invalid
                )
            if prop == "Volume":
                service._call(service._control.set_volume, float(value))
            elif prop == "LoopStatus":
                service._call(service._control.set_loop_status, str(value))
            elif prop == "Shuffle":
                service._call(service._control.set_shuffle, bool(value))
            elif prop in self._player_properties(service.snapshot()):
                # Conhecida mas somente-leitura (Position, Rate, ...): o
                # spec pede erro — cliente nao deve achar que gravou.
                raise dbus.exceptions.DBusException(
                    f"property {prop} is read-only", name=invalid
                )
            else:
                raise dbus.exceptions.DBusException(
                    f"unknown property {prop}", name=invalid
                )

        @dbus_service.signal(PROPERTIES_INTERFACE, signature="sa{sv}as")
        def PropertiesChanged(  # noqa: N802 - nome do spec
            self, interface: str, changed: Any, invalidated: Any
        ) -> None:
            pass

        def emit_properties_changed(
            self, interface: str, changed: dict[str, Any]
        ) -> None:
            variant_changed: dict[Any, Any] = {}
            for key, value in changed.items():
                if key == "Metadata":
                    variant_changed[dbus.String(key)] = self._metadata_variant(
                        self._service.snapshot()
                    )
                elif key == "Position":
                    variant_changed[dbus.String(key)] = dbus.Int64(int(value))
                else:
                    variant_changed[dbus.String(key)] = self._variant(value)
            self.PropertiesChanged(
                interface,
                variant_changed,
                dbus.Array([], signature="s"),
            )

        # --- org.mpris.MediaPlayer2.Player: métodos ---

        @dbus_service.method(PLAYER_INTERFACE, in_signature="", out_signature="")
        def Play(self) -> None:  # noqa: N802 - nome do spec
            self._service._call(self._service._control.play)

        @dbus_service.method(PLAYER_INTERFACE, in_signature="", out_signature="")
        def Pause(self) -> None:  # noqa: N802 - nome do spec
            self._service._call(self._service._control.pause)

        @dbus_service.method(PLAYER_INTERFACE, in_signature="", out_signature="")
        def PlayPause(self) -> None:  # noqa: N802 - nome do spec
            self._service._call(self._service._control.play_pause)

        @dbus_service.method(PLAYER_INTERFACE, in_signature="", out_signature="")
        def Stop(self) -> None:  # noqa: N802 - nome do spec
            self._service._call(self._service._control.stop)

        @dbus_service.method(PLAYER_INTERFACE, in_signature="", out_signature="")
        def Next(self) -> None:  # noqa: N802 - nome do spec
            self._service._call(self._service._control.next)

        @dbus_service.method(PLAYER_INTERFACE, in_signature="", out_signature="")
        def Previous(self) -> None:  # noqa: N802 - nome do spec
            self._service._call(self._service._control.previous)

        @dbus_service.method(PLAYER_INTERFACE, in_signature="x", out_signature="")
        def Seek(self, offset_us: Any) -> None:  # noqa: N802 - nome do spec
            self._service._call(self._service._control.seek_by, int(offset_us))

        @dbus_service.method(PLAYER_INTERFACE, in_signature="ox", out_signature="")
        def SetPosition(self, track_id: Any, position_us: Any) -> None:  # noqa: N802
            self._service._call(
                self._service._control.set_position,
                str(track_id),
                int(position_us),
            )

        @dbus_service.signal(PLAYER_INTERFACE, signature="x")
        def Seeked(self, position_us: Any) -> None:  # noqa: N802 - nome do spec
            pass

        def emit_seeked(self, position_us: int) -> None:
            self.Seeked(dbus.Int64(position_us))

        # --- org.mpris.MediaPlayer2 (root): métodos ---

        @dbus_service.method(ROOT_INTERFACE, in_signature="", out_signature="")
        def Quit(self) -> None:  # noqa: N802 - nome do spec
            self._service._call(self._service._control.quit)

        @dbus_service.method(ROOT_INTERFACE, in_signature="", out_signature="")
        def Raise(self) -> None:  # noqa: N802 - nome do spec
            self._service._call(self._service._control.raise_)

    return MprisObject
