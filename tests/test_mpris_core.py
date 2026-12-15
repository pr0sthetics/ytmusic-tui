"""Testes do núcleo puro do MPRIS (sem D-Bus, sem barramento).

O transporte (``mpris/service.py``) depende de ``dbus-python`` e de um
barramento de sessão; o núcleo (``mpris/core.py``) é função pura de
dados e concentra toda a regra da especificação — estado -> propriedades,
trackid, conversões. É aqui que a correção mora.
"""

from ytmusic_tui.mpris.core import (
    EMPTY_TRACK_ID,
    PlaybackSnapshot,
    TrackIdAllocator,
    artists_list,
    changed_properties,
    loop_status_from_repeat,
    metadata_from_snapshot,
    repeat_from_loop_status,
    seconds_to_us,
    snapshot_track,
    status_from_state,
    url_from_track,
)
from ytmusic_tui.player import PlayerState, TrackInfo


def _track(**overrides: object) -> TrackInfo:
    base: dict[str, object] = {
        "video_id": "vid123",
        "title": "Música",
        "artist": "Artista Um, Artista Dois",
        "album": "Álbum",
        "duration": 200.0,
        "thumbnail_url": "https://i.ytimg.com/vi/vid123/maxres.jpg",
        "source_url": "https://www.youtube.com/watch?v=vid123",
    }
    base.update(overrides)
    return TrackInfo(**base)  # type: ignore[arg-type]


# ===== Conversões básicas =====


def test_status_from_state_mapeia_os_cinco_estados():
    assert status_from_state(PlayerState.PLAYING) == "Playing"
    assert status_from_state(PlayerState.PAUSED) == "Paused"
    assert status_from_state(PlayerState.STOPPED) == "Stopped"
    assert status_from_state(PlayerState.ERROR) == "Stopped"
    # O spec nao tem Loading: comeca Stopped ate o play chegar.
    assert status_from_state(PlayerState.LOADING) == "Stopped"


def test_seconds_to_us_arredonda_para_inteiro():
    assert seconds_to_us(200.0) == 200_000_000
    assert seconds_to_us(0) == 0
    assert seconds_to_us(1.5) == 1_500_000
    assert seconds_to_us(-1) == -1_000_000


def test_loop_status_mapeia_repeat_nos_dois_sentidos():
    assert loop_status_from_repeat("off") == "None"
    assert loop_status_from_repeat("all") == "Playlist"
    assert loop_status_from_repeat("one") == "Track"
    assert loop_status_from_repeat("desconhecido") == "None"
    assert repeat_from_loop_status("None") == "off"
    assert repeat_from_loop_status("Playlist") == "all"
    assert repeat_from_loop_status("Track") == "one"
    assert repeat_from_loop_status("bogus") is None


def test_artists_list_faz_split_por_virgula_espaco():
    assert artists_list("Artista Um, Artista Dois") == ["Artista Um", "Artista Dois"]
    assert artists_list("Solo") == ["Solo"]
    assert artists_list("") == []
    assert artists_list("  A  ,  B ") == ["A", "B"]


def test_url_from_track_distinque_stream_local_e_fallback():
    assert url_from_track(_track()) == "https://www.youtube.com/watch?v=vid123"
    local = _track(source_url="/home/user/Music/musica.mp3")
    assert url_from_track(local) == "file:///home/user/Music/musica.mp3"
    sem_url = _track(source_url="")
    assert url_from_track(sem_url) == "https://www.youtube.com/watch?v=vid123"
    vazia = _track(source_url="", video_id="")
    assert url_from_track(vazia) == ""


# ===== Snapshot / cópia =====


def test_snapshot_track_copia_sem_referencia():
    track = _track()
    copia = snapshot_track(track)
    assert copia == track
    assert copia is not track
    copia.title = "Outra"  # type: ignore[misc]
    assert track.title == "Música"
    assert snapshot_track(None) is None


# ===== Metadata =====


def test_metadata_completa_tem_todos_os_campos():
    snap = PlaybackSnapshot(
        status="Playing",
        track=_track(),
        track_id="/org/mpris/MediaPlayer2/track/7",
        position_us=5_000_000,
        volume=0.5,
    )
    meta = metadata_from_snapshot(snap)
    assert meta["mpris:trackid"] == "/org/mpris/MediaPlayer2/track/7"
    assert meta["xesam:title"] == "Música"
    assert meta["xesam:artist"] == ["Artista Um", "Artista Dois"]
    assert meta["xesam:album"] == "Álbum"
    assert meta["xesam:url"] == "https://www.youtube.com/watch?v=vid123"
    assert meta["mpris:artUrl"] == "https://i.ytimg.com/vi/vid123/maxres.jpg"
    assert meta["length"] == 200_000_000


def test_metadata_omite_campos_vazios_e_duracao_zero():
    snap = PlaybackSnapshot(
        track=_track(artist="", album="", thumbnail_url="", duration=0.0),
        track_id=EMPTY_TRACK_ID,
    )
    meta = metadata_from_snapshot(snap)
    assert set(meta) == {"mpris:trackid", "xesam:title", "xesam:url"}
    assert "length" not in meta


def test_metadata_sem_faixa_so_tem_trackid():
    snap = PlaybackSnapshot(track=None, track_id=EMPTY_TRACK_ID)
    assert metadata_from_snapshot(snap) == {"mpris:trackid": EMPTY_TRACK_ID}


def test_trackid_monotonico_e_estavel_entre_ticks():
    alloc = TrackIdAllocator()
    assert alloc.current == EMPTY_TRACK_ID
    first = alloc.advance()
    assert first == "/org/mpris/MediaPlayer2/track/1"
    assert alloc.current == first  # estavel: position nao avanca
    second = alloc.advance()
    assert second == "/org/mpris/MediaPlayer2/track/2"
    assert second != first


# ===== Diff para PropertiesChanged =====


def test_changed_properties_detecta_status_e_metadata():
    before = PlaybackSnapshot(track=_track(), track_id="/org/mpris/MediaPlayer2/track/1")
    after = PlaybackSnapshot(
        status="Paused",
        track=_track(),
        track_id="/org/mpris/MediaPlayer2/track/1",
    )
    changed = changed_properties(before, after)
    assert changed["PlaybackStatus"] == "Paused"
    assert "Metadata" not in changed  # mesma faixa: metadata igual


def test_changed_properties_detecta_troca_de_faixa_pelo_trackid():
    before = PlaybackSnapshot(track=_track(), track_id="/org/mpris/MediaPlayer2/track/1")
    after = PlaybackSnapshot(
        track=_track(title="Outra faixa"),
        track_id="/org/mpris/MediaPlayer2/track/2",
    )
    changed = changed_properties(before, after)
    assert "Metadata" in changed
    assert changed["Metadata"]["mpris:trackid"] == "/org/mpris/MediaPlayer2/track/2"


def test_changed_properties_ignora_position_e_volume_igual():
    before = PlaybackSnapshot(position_us=1_000_000, volume=0.5)
    after = PlaybackSnapshot(position_us=9_000_000, volume=0.5)
    assert changed_properties(before, after) == {}


def test_changed_properties_detecta_modos_e_volume():
    before = PlaybackSnapshot()
    after = PlaybackSnapshot(volume=0.8, shuffle=True, loop_status="Playlist")
    changed = changed_properties(before, after)
    assert changed == {"Volume": 0.8, "Shuffle": True, "LoopStatus": "Playlist"}
