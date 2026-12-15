"""Testes dos adaptadores cru → modelo interno (T10-R1).

Cobrem a regra ausente × inválido campo a campo, as formas duplas que o
serviço usa de fato (A2: ``artists`` lista OU ``artist`` string; ``album``
dict OU str), a filtragem por ``resultType`` e o round-trip dos payloads
que o cache do T10-R4 vai gravar. Tudo offline, sem transporte.
"""

import json
import re

import pytest

from ytmusic_tui.api.adapt import (
    _ensure_result_list,
    album_detail_from_raw,
    album_from_raw,
    artist_detail_from_raw,
    radio_tracks_from_raw,
    search_result_from_raws,
    track_from_raw,
)
from ytmusic_tui.api.models import Album, AlbumDetail, ArtistDetail, SearchResult, Track
from ytmusic_tui.errors import InvalidResponseError

# ===== Track =====


def test_track_completo_do_catalogo():
    """Uma faixa completa vira o modelo com todos os campos (thumb = maior)."""
    track = track_from_raw(
        {
            "videoId": "vid1",
            "title": "Música",
            "resultType": "song",
            "artists": [{"name": "A", "id": "a1"}, {"name": "B", "id": "b1"}],
            "duration": "3:20",
            "duration_seconds": 200,
            "album": {"name": "Álbum Y", "id": "MPREb1"},
            "thumbnails": [{"url": "http://x/small.jpg"}, {"url": "http://x/big.jpg"}],
            "isAvailable": True,
        }
    )

    assert track == Track(
        video_id="vid1",
        title="Música",
        artists=("A", "B"),
        duration_text="3:20",
        duration_seconds=200,
        album_name="Álbum Y",
        album_id="MPREb1",
        thumbnail_url="http://x/big.jpg",
        is_available=True,
    )


def test_track_campos_ausentes_sao_explicitos():
    """Ausente vira valor explícito — nada de KeyError nem default mágico."""
    track = track_from_raw({})

    assert track == Track(video_id="", title="")
    assert track.artists == ()
    assert track.duration_seconds is None  # ausente ≠ 0 (regra T10-R1)
    assert track.is_available is True


def test_track_album_dict_ou_str():
    """A2: ``album`` da faixa vem como dict (busca) ou str (get_album)."""
    named = track_from_raw({"videoId": "v", "album": "Só o nome"})
    assert named.album_name == "Só o nome"
    assert named.album_id == ""

    structured = track_from_raw({"videoId": "v", "album": {"name": "N", "id": "I"}})
    assert structured.album_name == "N"
    assert structured.album_id == "I"


def test_track_artists_lista_ou_str():
    """A2: artistas vêm como lista de dicts ou campo singular string."""
    listed = track_from_raw({"videoId": "v", "artists": [{"name": "A"}, {"name": "B"}]})
    assert listed.artists == ("A", "B")

    single = track_from_raw({"videoId": "v", "artist": "Solo"})
    assert single.artists == ("Solo",)

    # Entradas sem nome (ausente explícito) são ignoradas, sem sujar a lista.
    partial = track_from_raw({"videoId": "v", "artists": [{"id": "x"}, {"name": "C"}]})
    assert partial.artists == ("C",)


INVALID_TRACKS: list[tuple[dict, str]] = [
    ({"title": 5}, "campo 'title' esperado str, recebido int"),
    ({"videoId": []}, "campo 'videoId' esperado str, recebido list"),
    ({"artists": "Rock"}, "campo 'artists' esperado lista, recebido str"),
    ({"artists": ["A"]}, "campo 'artists[]' esperado dict, recebido str"),
    ({"artists": [{"name": 5}]}, "campo 'artists[].name' esperado str, recebido int"),
    ({"artist": 5}, "campo 'artist' esperado str, recebido int"),
    ({"duration_seconds": "abc"}, "campo 'duration_seconds' esperado int, recebido str"),
    ({"duration_seconds": True}, "campo 'duration_seconds' esperado int, recebido bool"),
    ({"isAvailable": "sim"}, "campo 'isAvailable' esperado bool, recebido str"),
    ({"album": 5}, "campo 'album' esperado dict ou str, recebido int"),
    ({"album": {"name": 5}}, "campo 'album.name' esperado str, recebido int"),
    ({"album": {"id": 5}}, "campo 'album.id' esperado str, recebido int"),
    ({"thumbnails": "x"}, "campo 'thumbnails' esperado lista, recebido str"),
    ({"thumbnails": [{"url": 5}]}, "campo 'thumbnails[].url' esperado str, recebido int"),
]


@pytest.mark.parametrize(
    "raw, snippet",
    INVALID_TRACKS,
    ids=[snippet.split(" esperado")[0].replace("campo ", "") for _, snippet in INVALID_TRACKS],
)
def test_track_campo_invalido(raw, snippet):
    """Presente-com-tipo-errado é resposta fora do contrato, com o detalhe."""
    with pytest.raises(InvalidResponseError, match=re.escape(snippet)):
        track_from_raw(raw)


def test_track_parseia_duracao_quando_segundos_ausentes():
    """``duration`` textual vira segundos quando o serviço não manda o int."""
    track = track_from_raw({"videoId": "v", "duration": "1:02:03"})

    assert track.duration_text == "1:02:03"
    assert track.duration_seconds == 3723


def test_track_duracao_textual_invalida_vira_none():
    track = track_from_raw({"videoId": "v", "duration": "abc"})

    assert track.duration_seconds is None


# ===== Rádio (P05) =====


def test_radio_tracks_from_raw_adapts_length_and_singular_thumbnail():
    """A rádio usa ``length`` e ``thumbnail``; o modelo sai igual ao da busca."""
    tracks = radio_tracks_from_raw(
        {
            "tracks": [
                {
                    "videoId": "rv1",
                    "title": "Parecida",
                    "length": "4:04",
                    "artists": [{"name": "a-ha"}],
                    "thumbnail": [{"url": "http://x/small.jpg"}, {"url": "http://x/big.jpg"}],
                },
                {"title": "sem videoId"},  # não tocável
            ]
        }
    )

    assert tracks == (
        Track(
            video_id="rv1",
            title="Parecida",
            artists=("a-ha",),
            duration_text="4:04",
            duration_seconds=244,
            thumbnail_url="http://x/big.jpg",
        ),
    )


def test_radio_tracks_from_raw_sem_tracks_e_lista_vazia():
    """Campo ausente é explícito (tupla vazia), como no resto da fronteira."""
    assert radio_tracks_from_raw({}) == ()
    assert radio_tracks_from_raw({"tracks": None}) == ()
    assert radio_tracks_from_raw({"tracks": []}) == ()


@pytest.mark.parametrize(
    "raw, snippet",
    [
        ([], "esperado dict, recebido list"),
        ({"tracks": "x"}, "campo 'tracks' esperado lista, recebido str"),
        ({"tracks": [1]}, "campo 'tracks[]' esperado dict, recebido int"),
    ],
)
def test_radio_tracks_from_raw_forma_invalida(raw, snippet):
    with pytest.raises(InvalidResponseError, match=re.escape(snippet)):
        radio_tracks_from_raw(raw)


# ===== Album e AlbumDetail =====


def test_album_completo_com_coercoes():
    """Ano int vira str e trackCount digitado vira int (sem perder o dado)."""
    album = album_from_raw(
        {
            "browseId": "MPREb1",
            "title": "Álbum",
            "type": "Single",
            "year": 2019,
            "trackCount": "3",
            "artists": [{"name": "A"}],
        }
    )

    assert album == Album(
        browse_id="MPREb1",
        title="Álbum",
        artists=("A",),
        year="2019",
        kind="Single",
        track_count=3,
    )


INVALID_ALBUMS: list[tuple[dict, str]] = [
    ({"year": 20.5}, "campo 'year' esperado str ou int, recebido float"),
    ({"trackCount": True}, "campo 'trackCount' esperado int, recebido bool"),
    ({"trackCount": 2.5}, "campo 'trackCount' esperado int, recebido float"),
]


@pytest.mark.parametrize(
    "raw, snippet",
    INVALID_ALBUMS,
    ids=[snippet.split(" esperado")[0].replace("campo ", "") for _, snippet in INVALID_ALBUMS],
)
def test_album_campo_invalido(raw, snippet):
    with pytest.raises(InvalidResponseError, match=re.escape(snippet)):
        album_from_raw(raw)


def test_album_detail_completo():
    """get_album cru vira AlbumDetail com as faixas tipadas na ordem."""
    detail = album_detail_from_raw(
        {
            "browseId": "MPREb1",
            "title": "Álbum teste",
            "type": "Album",
            "year": "2019",
            "trackCount": 2,
            "artists": [{"name": "Artista X"}],
            "tracks": [
                {"videoId": "t1", "title": "Faixa 1", "album": "Álbum teste"},
                {"videoId": "t2", "title": "Faixa 2", "album": "Álbum teste"},
            ],
        }
    )

    assert isinstance(detail, AlbumDetail)
    assert detail.title == "Álbum teste"
    assert detail.track_count == 2
    assert [t.video_id for t in detail.tracks] == ["t1", "t2"]
    assert detail.tracks[0].album_name == "Álbum teste"  # forma str (A2)


def test_album_detail_sem_tracks_e_explicito():
    """Ausência de faixas vira tupla vazia; trackCount ausente fica None."""
    detail = album_detail_from_raw({"browseId": "b", "title": "Vazio"})

    assert detail.tracks == ()
    assert detail.track_count is None


def test_album_detail_tracks_invalidos():
    with pytest.raises(InvalidResponseError, match="campo 'tracks' esperado lista, recebido str"):
        album_detail_from_raw({"browseId": "b", "title": "x", "tracks": "t1,t2"})

    with pytest.raises(InvalidResponseError, match="campo 'tracks\\[\\]' esperado dict"):
        album_detail_from_raw({"browseId": "b", "title": "x", "tracks": [1]})


# ===== ArtistDetail e artist_detail_from_raw (get_artist) =====


def test_artist_detail_from_raw_completo():
    """``get_artist`` cru vira ArtistDetail: populares + álbuns/singles."""
    detail = artist_detail_from_raw(
        {
            "channelId": "UC-artista",
            "name": "Artista X",
            "subscribers": "1,2 mi",
            "description": "Descrição do canal",
            "songs": {
                "results": [
                    {
                        "videoId": "v1",
                        "title": "Popular 1",
                        "artist": "Artista X",  # forma singular do get_artist (A2)
                        "duration": "3:00",
                        "duration_seconds": 180,
                        "album": {"name": "Álbum Y", "id": "MPREb1"},
                        "thumbnails": [
                            {"url": "http://x/small.jpg"},
                            {"url": "http://x/big.jpg"},
                        ],
                    },
                    {"videoId": "v2", "title": "Popular 2", "duration": "2:30"},
                    {"title": "sem videoId"},  # não tocável: descartada
                    "lixo",  # não-dict: ignorado
                ]
            },
            "albums": {
                "results": [
                    {
                        "browseId": "MPREb1",
                        "title": "Álbum Y",
                        "year": "2019",
                        "type": "Album",
                        "artists": [{"name": "Artista X"}],
                        "thumbnails": [
                            {"url": "http://x/album-small.jpg"},
                            {"url": "http://x/album-big.jpg"},
                        ],
                    },
                    {"browseId": "MPREb2", "title": "EP Z", "year": "2020", "type": "EP"},
                ]
            },
            "singles": {
                "results": [
                    # browseId repetido entre álbuns e singles: fica a 1ª ocorrência.
                    {
                        "browseId": "MPREb1",
                        "title": "Álbum Y (rep)",
                        "year": "2019",
                        "type": "Single",
                    },
                    {
                        "browseId": "MPREs1",
                        "title": "Single S",
                        "year": "2021",
                        "type": "Single",
                        "artists": [{"name": "Artista X"}],
                        "thumbnails": [{"url": "http://x/single.jpg"}],
                    },
                ]
            },
        }
    )

    assert detail == ArtistDetail(
        browse_id="UC-artista",
        name="Artista X",
        subscribers="1,2 mi",
        description="Descrição do canal",
        tracks=(
            Track(
                video_id="v1",
                title="Popular 1",
                artists=("Artista X",),
                duration_text="3:00",
                duration_seconds=180,
                album_name="Álbum Y",
                album_id="MPREb1",
                thumbnail_url="http://x/big.jpg",
            ),
            Track(
                video_id="v2",
                title="Popular 2",
                duration_text="2:30",
                duration_seconds=150,
            ),
        ),
        albums=(
            Album(
                browse_id="MPREb1",
                title="Álbum Y",
                artists=("Artista X",),
                year="2019",
                kind="Album",
                thumbnail_url="http://x/album-big.jpg",
            ),
            Album(browse_id="MPREb2", title="EP Z", year="2020", kind="EP"),
            Album(
                browse_id="MPREs1",
                title="Single S",
                artists=("Artista X",),
                year="2021",
                kind="Single",
                thumbnail_url="http://x/single.jpg",
            ),
        ),
    )


def test_artist_detail_album_year_int_vira_str():
    """``year`` int do artista coage para str, como em ``album_from_raw``."""
    detail = artist_detail_from_raw(
        {
            "channelId": "UC1",
            "name": "Artista",
            "albums": {
                "results": [
                    {"browseId": "b1", "title": "Antigo", "year": 2019, "type": "Album"},
                ]
            },
        }
    )

    assert detail.albums == (Album(browse_id="b1", title="Antigo", year="2019", kind="Album"),)


def test_artist_detail_deduplica_albuns_e_singles_por_browse_id():
    """Repetição dentro e entre as listas colapsa no primeiro browseId visto."""
    detail = artist_detail_from_raw(
        {
            "channelId": "UC1",
            "name": "Artista",
            "albums": {
                "results": [
                    {"browseId": "b1", "title": "Primeiro", "year": "2019", "type": "Album"},
                    {"browseId": "b2", "title": "Segundo", "year": "2020", "type": "Album"},
                    {
                        "browseId": "b1",
                        "title": "Primeiro repetido",
                        "year": "2019",
                        "type": "Album",
                    },
                    {"title": "Sem browseId"},  # não navegável: descartado
                    {"browseId": "", "title": "Id vazio"},  # idem
                    "lixo",
                ]
            },
            "singles": {
                "results": [
                    {"browseId": "b2", "title": "Segundo como single", "type": "Single"},
                    {"browseId": "b3", "title": "Terceiro", "type": "Single"},
                ]
            },
        }
    )

    assert [(album.browse_id, album.title) for album in detail.albums] == [
        ("b1", "Primeiro"),
        ("b2", "Segundo"),
        ("b3", "Terceiro"),
    ]
    assert detail.albums[0].kind == "Album"  # 1ª ocorrência vence a repetição


@pytest.mark.parametrize(
    "raw, expected",
    [
        ({}, ArtistDetail(browse_id="", name="")),
        (
            {"channelId": "UC1", "name": "Artista"},
            ArtistDetail(browse_id="UC1", name="Artista"),
        ),
        (
            {"songs": {}, "albums": {}, "singles": {}},
            ArtistDetail(browse_id="", name=""),
        ),
        (
            {"songs": {"results": []}, "albums": {"results": []}, "singles": {"results": []}},
            ArtistDetail(browse_id="", name=""),
        ),
        (
            {"songs": None, "albums": None, "singles": None},
            ArtistDetail(browse_id="", name=""),
        ),
        (
            # ``results`` presente mas não-lista é ignorado, sem crashar.
            {"songs": {"results": "x"}, "albums": {"results": None}, "singles": {"results": 42}},
            ArtistDetail(browse_id="", name=""),
        ),
        (
            # None em campo do perfil vale como ausente (valor explícito "").
            {"name": None, "subscribers": None, "description": None},
            ArtistDetail(browse_id="", name=""),
        ),
    ],
    ids=[
        "vazio",
        "so-perfil",
        "blocos-vazios",
        "resultados-vazios",
        "blocos-none",
        "resultados-nao-lista",
        "perfil-none",
    ],
)
def test_artist_detail_from_raw_minimo_ou_vazio_nao_quebra(raw, expected):
    """Payload mínimo/vazio vira modelo explícito — nada de KeyError."""
    assert artist_detail_from_raw(raw) == expected


@pytest.mark.parametrize(
    "raw, snippet",
    [
        ([], "esperado dict, recebido list"),
        ("x", "esperado dict, recebido str"),
        (None, "esperado dict, recebido NoneType"),
        (42, "esperado dict, recebido int"),
    ],
    ids=["lista", "str", "none", "int"],
)
def test_artist_detail_from_raw_rejeita_nao_dict(raw, snippet):
    with pytest.raises(InvalidResponseError, match=re.escape(snippet)):
        artist_detail_from_raw(raw)


INVALID_ARTISTS: list[tuple[dict, str]] = [
    ({"channelId": 5}, "campo 'channelId' esperado str, recebido int"),
    ({"name": 5}, "campo 'name' esperado str, recebido int"),
    ({"subscribers": 123}, "campo 'subscribers' esperado str, recebido int"),
    ({"description": 5}, "campo 'description' esperado str, recebido int"),
    (
        {"albums": {"results": [{"browseId": 5, "title": "T"}]}},
        "campo 'browseId' esperado str, recebido int",
    ),
    (
        {"songs": {"results": [{"videoId": 5}]}},
        "campo 'videoId' esperado str, recebido int",
    ),
]


@pytest.mark.parametrize(
    "raw, snippet",
    INVALID_ARTISTS,
    ids=[snippet.split(" esperado")[0].replace("campo ", "") for _, snippet in INVALID_ARTISTS],
)
def test_artist_detail_campo_invalido(raw, snippet):
    """Presente-com-tipo-errado é fora do contrato (regra ausente × inválido)."""
    with pytest.raises(InvalidResponseError, match=re.escape(snippet)):
        artist_detail_from_raw(raw)


def test_artist_detail_payload_round_trip_e_json_safe():
    """ArtistDetail fecha o ciclo to_payload/from_payload via JSON (cache)."""
    detail = ArtistDetail(
        browse_id="UC1",
        name="Artista",
        subscribers="10 mi",
        description="Desc",
        tracks=(Track(video_id="v1", title="T", artists=("A",), duration_seconds=60),),
        albums=(
            Album(
                browse_id="b1",
                title="Álbum",
                year="2019",
                kind="Single",
                thumbnail_url="http://x/capa.jpg",
            ),
        ),
    )

    payload = json.loads(json.dumps(detail.to_payload()))  # precisa ser JSON-safe

    assert ArtistDetail.from_payload(payload) == detail


def test_artist_detail_from_payload_tolera_extras_e_ausentes():
    """Leitura do cache: extra é ignorado, lixo é filtrado, ausente é ""/()."""
    assert ArtistDetail.from_payload({}) == ArtistDetail(browse_id="", name="")
    assert ArtistDetail.from_payload(
        {
            "browse_id": "UC1",
            "name": "Artista",
            "extra": 1,
            "tracks": [{"video_id": "v1"}, "lixo"],
            "albums": [{"browse_id": "b1"}, 7],
        }
    ) == ArtistDetail(
        browse_id="UC1",
        name="Artista",
        tracks=(Track(video_id="v1", title=""),),
        albums=(Album(browse_id="b1", title=""),),
    )
    # Tipo errado no payload (cache nosso, mas leitura não explode) vira default.
    assert ArtistDetail.from_payload(
        {"browse_id": 1, "name": None, "tracks": "x", "albums": None}
    ) == ArtistDetail(browse_id="", name="")


# ===== SearchResult =====


def test_search_result_filtra_tipos_e_ids_ausentes():
    """Só entram song/video com videoId e album com browseId (T08 preservado)."""
    result = search_result_from_raws(
        [
            {"resultType": "song", "videoId": "v1", "title": "ok"},
            {"resultType": "video", "videoId": "v2", "title": "vídeo fora"},
            {"resultType": "song", "title": "sem id"},
        ],
        [
            {"resultType": "album", "browseId": "b1", "title": "ok"},
            {"resultType": "artist", "browseId": "b2", "title": "artista fora"},
        ],
        [
            {"resultType": "video", "videoId": "v3", "title": "ok"},
            {"resultType": "song", "videoId": "v4", "title": "canção fora"},
            {"resultType": "video", "title": "sem id"},
        ],
    )

    assert isinstance(result, SearchResult)
    assert [t.video_id for t in result.tracks] == ["v1"]
    assert [a.browse_id for a in result.albums] == ["b1"]
    assert [v.video_id for v in result.videos] == ["v3"]


def test_search_result_id_invalido_em_item_filtrado():
    """videoId presente com tipo errado é fora do contrato (não é 'ausente')."""
    with pytest.raises(InvalidResponseError, match="campo 'videoId' esperado str"):
        search_result_from_raws([{"resultType": "song", "videoId": 5}], [], [])


def test_search_result_valida_formas_do_t08():
    """As mensagens do T08 seguem idênticas (L2 e unit dependem delas)."""
    with pytest.raises(InvalidResponseError, match="esperado lista, recebido dict"):
        search_result_from_raws({"videoId": "x"}, [], [])

    with pytest.raises(InvalidResponseError, match="esperado lista, recebido NoneType"):
        search_result_from_raws([], None, [])

    with pytest.raises(InvalidResponseError, match="esperado lista, recebido NoneType"):
        search_result_from_raws([], [], None)

    with pytest.raises(InvalidResponseError, match="esperado dict, recebido str"):
        _ensure_result_list([{"videoId": "ok"}, "lixo"])


# ===== Payload (formato do cache do T10-R4) =====


def test_payload_round_trip_e_json_safe():
    """to_payload/from_payload fecham o ciclo e o payload passa por JSON."""
    track = Track(
        video_id="v",
        title="T",
        artists=("A", "B"),
        duration_text="1:00",
        duration_seconds=60,
        album_name="Á",
        album_id="I",
        thumbnail_url="u",
        is_available=False,
    )
    album = Album(
        browse_id="b",
        title="Á",
        artists=("A",),
        year="2019",
        kind="EP",
        track_count=2,
        thumbnail_url="u",
    )
    detail = AlbumDetail(
        browse_id="b",
        title="Á",
        artists=("A",),
        year="2019",
        kind="EP",
        track_count=2,
        thumbnail_url="u",
        tracks=(track,),
    )
    result = SearchResult(tracks=(track,), albums=(album,), videos=(track,))

    for model in (track, album, detail, result):
        payload = json.loads(json.dumps(model.to_payload()))  # precisa ser JSON-safe
        assert type(model).from_payload(payload) == model


def test_from_payload_tolera_campos_extras_e_ausentes():
    """O payload é nosso (envelope versionado); a leitura não explode."""
    assert Track.from_payload({"video_id": "v", "extra": 1}) == Track(video_id="v", title="")
    assert AlbumDetail.from_payload(
        {"browse_id": "b", "tracks": [{"video_id": "t1"}, "lixo"]}
    ) == AlbumDetail(browse_id="b", title="", tracks=(Track(video_id="t1", title=""),))
    assert SearchResult.from_payload({"videos": [{"video_id": "vi"}, "lixo"]}) == SearchResult(
        videos=(Track(video_id="vi", title=""),)
    )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
