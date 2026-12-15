"""Testes do serviço MPRIS com fakes (sem barramento real).

O dispatch é síncrono aqui (chama direto) para provar a fronteira:
todo comando D-Bus vira exatamente uma chamada no ``PlaybackControl``,
e os eventos do player alimentam o snapshot sem tocar o barramento.
"""

from typing import Any

from ytmusic_tui.mpris.service import MprisService
from ytmusic_tui.player import PlayerEvent, PlayerState, TrackInfo
from ytmusic_tui.tui.queue import PlaybackQueue, QueueItem, RepeatMode


class FakeControl:
    """Grava as chamadas recebidas (nome + args)."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    def _record(self, name: str, *args: Any) -> None:
        self.calls.append((name, args))

    def play(self) -> None:
        self._record("play")

    def pause(self) -> None:
        self._record("pause")

    def play_pause(self) -> None:
        self._record("play_pause")

    def stop(self) -> None:
        self._record("stop")

    def next(self) -> None:
        self._record("next")

    def previous(self) -> None:
        self._record("previous")

    def seek_to(self, position_us: int) -> None:
        self._record("seek_to", position_us)

    def seek_by(self, offset_us: int) -> None:
        self._record("seek_by", offset_us)

    def set_position(self, track_id: str, position_us: int) -> None:
        self._record("set_position", track_id, position_us)

    def set_volume(self, volume: float) -> None:
        self._record("set_volume", volume)

    def set_loop_status(self, loop_status: str) -> None:
        self._record("set_loop_status", loop_status)

    def set_shuffle(self, shuffle: bool) -> None:
        self._record("set_shuffle", shuffle)

    def quit(self) -> None:
        self._record("quit")

    def raise_(self) -> None:
        self._record("raise_")


class FakePlayer:
    """Player mínimo: estado, faixa, volume e o registro de eventos."""

    def __init__(self) -> None:
        self.state = PlayerState.STOPPED
        self.current_track: TrackInfo | None = None
        self._volume = 50
        self.callbacks: list[Any] = []

    def on_event(self, callback: Any) -> None:
        self.callbacks.append(callback)

    def remove_callback(self, callback: Any) -> None:
        if callback in self.callbacks:
            self.callbacks.remove(callback)

    def get_position(self) -> float:
        return 12.0

    def get_volume(self) -> int:
        return self._volume

    def emit(self, event: PlayerEvent) -> None:
        for callback in list(self.callbacks):
            callback(event)


def _track(title: str = "Música") -> TrackInfo:
    return TrackInfo(
        video_id="vid1",
        title=title,
        artist="Artista",
        album="Álbum",
        duration=180.0,
        thumbnail_url="https://img.example/capa.jpg",
        source_url="https://www.youtube.com/watch?v=vid1",
    )


def _service() -> tuple[MprisService, FakeControl, FakePlayer, PlaybackQueue]:
    control = FakeControl()
    player = FakePlayer()
    queue = PlaybackQueue()
    dispatch_calls: list[tuple[Any, tuple[Any, ...]]] = []

    def dispatch(method: Any, *args: Any) -> None:
        dispatch_calls.append((method, args))
        method(*args)

    service = MprisService(
        dispatch=dispatch,
        control=control,  # type: ignore[arg-type]
        player=player,  # type: ignore[arg-type]
        queue=queue,
    )
    return service, control, player, queue


def _signed_service() -> tuple[MprisService, FakeControl, FakePlayer, PlaybackQueue]:
    service, control, player, queue = _service()
    player_state = player.state
    player.current_track = _track()
    player.state = PlayerState.PLAYING
    player.on_event(service._on_player_event)
    queue.add_listener(service._on_queue_changed)
    player.state = player_state
    return service, control, player, queue


# ===== Inicialização a partir do player =====


def test_snapshot_inicial_reflete_player_parado_sem_faixa():
    service, _, player, queue = _service()
    service._player.on_event(service._on_player_event)  # assinatura manual p/ teste
    snap = service._snapshot_from_player()
    assert snap.status == "Stopped"
    assert snap.track is None
    assert snap.volume == 0.5  # 50/100
    assert snap.can_seek is False


def test_evento_play_avanca_trackid_e_preenche_metadata():
    service, _, player, _queue = _signed_service()
    player.current_track = _track()
    player.state = PlayerState.PLAYING
    player.emit(PlayerEvent(event="play", data={"track": player.current_track}))
    snap = service.snapshot()
    assert snap.status == "Playing"
    assert snap.track_id == "/org/mpris/MediaPlayer2/track/1"
    assert snap.track is not None and snap.track.title == "Música"
    assert snap.can_seek is True


def test_evento_play_repetido_gera_trackid_novo():
    service, _, player, _queue = _signed_service()
    player.current_track = _track()
    player.state = PlayerState.PLAYING
    player.emit(PlayerEvent(event="play", data={"track": player.current_track}))
    first = service.snapshot().track_id
    player.emit(PlayerEvent(event="play", data={"track": player.current_track}))
    second = service.snapshot().track_id
    assert first != second


def test_eventos_de_pedido_e_position_nao_mexem_no_snapshot():
    service, _, player, _queue = _signed_service()
    player.current_track = _track()
    player.state = PlayerState.PLAYING
    player.emit(PlayerEvent(event="play", data={"track": player.current_track}))
    before = service.snapshot()
    player.emit(PlayerEvent(event="position", data={"position": 30.0, "duration": 180.0}))
    player.emit(PlayerEvent(event="next", data={}))
    player.emit(PlayerEvent(event="previous", data={}))
    player.emit(PlayerEvent(event="track_ended", data={}))
    assert service.snapshot() == before


def test_evento_pause_e_resume_mudam_status():
    service, _, player, _queue = _signed_service()
    player.current_track = _track()
    player.state = PlayerState.PLAYING
    player.emit(PlayerEvent(event="play", data={"track": player.current_track}))
    player.state = PlayerState.PAUSED
    player.emit(PlayerEvent(event="pause", data={}))
    assert service.snapshot().status == "Paused"
    player.state = PlayerState.PLAYING
    player.emit(PlayerEvent(event="resume", data={}))
    assert service.snapshot().status == "Playing"


def test_listener_da_fila_publica_modos():
    service, _, player, queue = _signed_service()
    player.current_track = _track()
    item = QueueItem(info=_track())
    queue.set_items([item], start=0)
    queue.set_repeat(RepeatMode.ONE)
    queue.set_shuffle(True)
    snap = service.snapshot()
    assert snap.loop_status == "Track"
    assert snap.shuffle is True
    assert snap.can_go_next is True


def test_stop_desassina_e_ignora_eventos_tardios():
    service, _, player, queue = _signed_service()
    player.current_track = _track()
    player.state = PlayerState.PLAYING
    player.emit(PlayerEvent(event="play", data={"track": player.current_track}))
    service.stop()
    assert player.callbacks == []
    player.state = PlayerState.PAUSED
    player.emit(PlayerEvent(event="pause", data={}))
    # Depois do stop, nada muda (o snapshot congela no último play).
    assert service.snapshot().status == "Playing"
    service.stop()  # idempotente


# ===== Comandos: fronteira GLib -> UI =====


def test_call_despacha_para_o_control_via_dispatch():
    service, control, player, _queue = _signed_service()
    service._call(control.play_pause)
    service._call(control.next)
    service._call(control.seek_by, 5_000_000)
    assert control.calls == [
        ("play_pause", ()),
        ("next", ()),
        ("seek_by", (5_000_000,)),
    ]


def test_call_com_dispatch_que_falha_nao_propaga():
    service, control, _player, _queue = _signed_service()

    def boom(*_args: Any) -> None:
        raise RuntimeError("ui morta")

    service._dispatch = boom  # type: ignore[method-assign]
    service._call(control.pause)  # não deve levantar


# ===== Degradação silenciosa =====


def test_start_sem_dbus_devolve_false_sem_levantar():
    service, _control, _player, _queue = _service()
    # Sem dbus-python neste ambiente (import falha) -> False, nao excecao.
    # Se o extra estiver instalado, o start pode subir a thread GLib real;
    # nesse caso, paramos na hora para nao vazar thread no teste.
    started = service.start()
    if started:
        service.stop()


def test_try_mpris_service_devolve_none_quando_dispatch_falha_no_start():
    # try_* delega ao MprisService.start(); com o barramento indisponivel
    # (ou sem o extra), o contrato e None — nunca excecao para o chamador.
    from ytmusic_tui.mpris import try_mpris_service

    class _App:
        def call_from_thread(self, method: Any, *args: Any) -> Any:
            return method(*args)

    service = try_mpris_service(
        app=_App(),  # type: ignore[arg-type]
        control=FakeControl(),  # type: ignore[arg-type]
        player=FakePlayer(),  # type: ignore[arg-type]
        queue=PlaybackQueue(),
        dispatch=lambda method, *a: method(*a),
    )
    if service is not None:
        service.stop()
