"""Testes do wrapper da API (fronteira tipada do T10-R1).

O transporte é sempre falso (sem rede): prova-se aqui a forma da saída
(modelos internos, nunca dict cru do ytmusicapi), a validação de forma do
T08 (lista/dict, mensagens preservadas), a regra de fronteira — nenhum
módulo acima de ``api/`` importa ytmusicapi (teste de fonte, A5) — e a URL
de watch única no módulo-folha ``urls`` (teste de fonte, T11-R1).
"""

import re
import threading
import time
from pathlib import Path

import pytest
import requests

import ytmusic_tui
import ytmusic_tui.api as api_module
from ytmusic_tui.api import SearchResult, YTMusicAPI
from ytmusic_tui.api.cache import cache_key
from ytmusic_tui.api.models import Album, AlbumDetail, ArtistDetail, Track
from ytmusic_tui.errors import InvalidResponseError, NetworkError
from ytmusic_tui.urls import watch_url


class _FakeYTMusic:
    """Substituto de YTMusic que não toca a rede."""

    def __init__(self, *args, **kwargs):
        self.searches = []
        self.watch_calls = []

    def search(self, query, filter=None, limit=None, ignore_spelling=False):
        self.searches.append(filter)
        result_type = {
            "songs": "song",
            "artists": "artist",
            "albums": "album",
            "playlists": "playlist",
            "videos": "video",
        }.get(filter, "song")
        item = {"resultType": result_type, "title": f"{filter}-{query}"}
        if result_type == "song":
            item["videoId"] = f"vid-{query}"
        elif result_type == "video":
            item["videoId"] = f"vidv-{query}"
        elif result_type == "album":
            item["browseId"] = f"MPREb-{query}"
        return [item]

    def get_album(self, browse_id):
        return {
            "browseId": browse_id,
            "title": "Álbum teste",
            "artists": [{"name": "Artista"}],
            "year": "2020",
            "trackCount": 1,
            "tracks": [
                {"videoId": "t1", "title": "Faixa", "artists": [{"name": "Artista"}]},
            ],
        }

    def get_watch_playlist(self, videoId=None, radio=False, limit=25):
        self.watch_calls.append((videoId, radio, limit))
        return {
            "tracks": [
                {
                    "videoId": "radio-1",
                    "title": "Parecida",
                    "length": "3:00",
                    "artists": [{"name": "Artista"}],
                    "thumbnail": [{"url": "http://x/radio.jpg"}],
                }
            ]
        }


@pytest.fixture
def fake_ytmusic(monkeypatch):
    monkeypatch.setattr(api_module, "YTMusic", _FakeYTMusic)


def test_initialize_anonymous_returns_true(fake_ytmusic):
    """Sem credenciais, o cliente é criado anônimo e inicializado."""
    api = YTMusicAPI()
    assert api.initialize() is True
    assert isinstance(api._require_client(), _FakeYTMusic)

    # reentrância: já inicializado
    assert api.initialize() is True

    api.reset()
    assert api._client is None


def test_client_requires_initialize(monkeypatch):
    """Se a inicialização falhar, acessar o cliente deve levantar erro claro."""
    monkeypatch.setattr(
        api_module,
        "YTMusic",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    api = YTMusicAPI()
    assert api.initialize() is False

    with pytest.raises(RuntimeError):
        api._require_client()


def test_initialize_failure_returns_false(monkeypatch):
    """Se YTMusic() falhar, initialize() deve retornar False, não quebrar."""
    monkeypatch.setattr(
        api_module,
        "YTMusic",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    api = YTMusicAPI()
    assert api.initialize() is False
    assert api._client is None


def test_search_catalog_parallel_songs_videos_albums_typed(fake_ytmusic):
    """search_catalog devolve modelos internos (dict cru não sai da api/)."""
    api = YTMusicAPI()
    assert api.initialize() is True

    result = api.search_catalog("coldplay", songs_limit=5, albums_limit=3)

    assert isinstance(result, SearchResult)
    assert len(result.tracks) == 1
    track = result.tracks[0]
    assert isinstance(track, Track)
    assert track.video_id == "vid-coldplay"
    assert track.title == "songs-coldplay"
    # Ausente é explícito: o fake não manda artistas/duração.
    assert track.artists == ()
    assert track.duration_seconds is None

    assert len(result.albums) == 1
    album = result.albums[0]
    assert isinstance(album, Album)
    assert album.browse_id == "MPREb-coldplay"
    assert album.title == "albums-coldplay"

    # F10: vídeos chegam tipados como Track (tocam/baixam pelo pipeline de áudio).
    assert len(result.videos) == 1
    video = result.videos[0]
    assert isinstance(video, Track)
    assert video.video_id == "vidv-coldplay"
    assert video.title == "videos-coldplay"

    # A14: cada worker de busca tem o próprio cliente; o conjunto de filtros
    # consultados é a união dos clientes das threads.
    searches = sorted(search for client in api._clients for search in client.searches)
    assert searches == ["albums", "songs", "videos"]


def test_get_album_returns_typed_detail(fake_ytmusic):
    """get_album devolve AlbumDetail com faixas tipadas (T10-R1)."""
    api = YTMusicAPI()
    api.initialize()

    details = api.get_album("MPREb-1")

    assert isinstance(details, AlbumDetail)
    assert details.browse_id == "MPREb-1"
    assert details.title == "Álbum teste"
    assert details.track_count == 1
    assert [t.video_id for t in details.tracks] == ["t1"]


def test_get_radio_tracks_typed_and_passes_radio_parameters(fake_ytmusic):
    """P05: a rádio sai tipada e o wrapper pede ``radio=True`` à watch playlist."""
    api = YTMusicAPI()
    assert api.initialize() is True
    client = api._require_client()

    tracks = api.get_radio_tracks("seed", limit=7)

    assert isinstance(tracks, tuple)
    assert len(tracks) == 1
    assert isinstance(tracks[0], Track)
    assert tracks[0].video_id == "radio-1"
    assert tracks[0].duration_seconds == 180
    assert tracks[0].thumbnail_url == "http://x/radio.jpg"
    assert client.watch_calls == [("seed", True, 7)]


def test_get_stream_url_delega_para_o_modulo_folha():
    """Q-A + T11-R1: get_stream_url é o seam público e delega a ``urls``."""
    api = YTMusicAPI()
    assert api.get_stream_url("X") == watch_url("X")
    assert api.get_stream_url("X") == "https://music.youtube.com/watch?v=X"


def test_metodos_sem_consumidor_removidos():
    """Q-A: os métodos mortos saíram da superfície pública (T10-R1).

    ``get_artist`` voltou à API: a página de artista do app desktop o consome.
    """
    for name in (
        "search",
        "get_song",
        "get_playlist",
        "get_watch_playlist",
        "get_home",
        "get_mood_categories",
        "get_mood_playlists",
    ):
        assert not hasattr(YTMusicAPI, name), name


# ===== validação de forma da busca (T08 · §10.1, movida p/ api/adapt) =====


def _client_factory(songs: object, albums: object, videos: object = ()):
    """Cliente falso que devolve formas controladas por filtro (T08)."""

    class _ShapedClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def search(self, query, filter=None, limit=None, ignore_spelling=False):
            return {"songs": songs, "albums": albums, "videos": videos}[filter]

    return _ShapedClient


def test_search_catalog_rejects_non_list_songs(monkeypatch):
    """Músicas fora do contrato (dict) → InvalidResponseError (T08 · §10.1)."""
    monkeypatch.setattr(api_module, "YTMusic", _client_factory({"videoId": "x"}, []))
    api = YTMusicAPI()
    assert api.initialize() is True

    with pytest.raises(InvalidResponseError, match="esperado lista, recebido dict"):
        api.search_catalog("q")


def test_search_catalog_rejects_non_list_albums(monkeypatch):
    """Álbuns fora do contrato (None) → InvalidResponseError (T08 · §10.1)."""
    monkeypatch.setattr(api_module, "YTMusic", _client_factory([], None))
    api = YTMusicAPI()
    api.initialize()

    with pytest.raises(InvalidResponseError, match="esperado lista, recebido NoneType"):
        api.search_catalog("q")


def test_search_catalog_rejects_non_dict_item(monkeypatch):
    """Item não-dict na lista → InvalidResponseError (T08 · §10.1)."""
    monkeypatch.setattr(api_module, "YTMusic", _client_factory([{"videoId": "ok"}, "lixo"], []))
    api = YTMusicAPI()
    api.initialize()

    with pytest.raises(InvalidResponseError, match="esperado dict, recebido str"):
        api.search_catalog("q")


def test_get_album_rejects_non_dict(monkeypatch):
    """get_album fora do contrato (lista) → InvalidResponseError (T10-R1)."""

    class _BadAlbumClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def get_album(self, browse_id):
            return [{"videoId": "x"}]

    monkeypatch.setattr(api_module, "YTMusic", _BadAlbumClient)
    api = YTMusicAPI()
    api.initialize()

    with pytest.raises(InvalidResponseError, match="esperado dict, recebido list"):
        api.get_album("MPREb-x")


# ===== Artista: get_artist / find_artist_id / find_album_id =====


class _MemoryCache:
    """Cache em memória: ``get_artist`` sem tocar disco nem ``settings``."""

    def __init__(self, initial=None):
        self.store = dict(initial or {})
        self.puts = []

    def get(self, scope, key):
        return self.store.get((scope, key))

    def put(self, scope, key, payload):
        self.puts.append((scope, key, payload))
        self.store[(scope, key)] = payload


class _FakeArtistClient:
    """Transporte falso controlável (busca/watch/artista), sempre sem rede."""

    def __init__(
        self,
        *,
        search_results=(),
        watch_raw=None,
        artist_raw=None,
        search_error=None,
        watch_error=None,
    ):
        self._search_results = search_results
        self._watch_raw = watch_raw
        self._artist_raw = artist_raw
        self._search_error = search_error
        self._watch_error = watch_error
        self.search_calls = []
        self.watch_calls = []
        self.artist_calls = []

    def search(self, query, filter=None, limit=None, ignore_spelling=False):
        self.search_calls.append((query, filter, limit))
        if self._search_error is not None:
            raise self._search_error
        return self._search_results

    def get_watch_playlist(self, videoId=None, radio=False, limit=25):
        self.watch_calls.append((videoId, radio, limit))
        if self._watch_error is not None:
            raise self._watch_error
        return self._watch_raw

    def get_artist(self, browse_id):
        self.artist_calls.append(browse_id)
        return self._artist_raw


def _api_with_artist_client(monkeypatch, client, cache=None):
    """``YTMusicAPI`` ligada à instância falsa única (nenhum cliente real)."""
    monkeypatch.setattr(api_module, "YTMusic", lambda *args, **kwargs: client)
    api = YTMusicAPI(cache=cache, sleep=lambda _seconds: None)
    assert api.initialize() is True
    return api


def _artist_raw(albums=(), singles=()):
    """``get_artist`` cru mínimo, com as listas parametrizáveis."""
    return {
        "channelId": "UC9",
        "name": "Artista",
        "albums": {"results": list(albums)},
        "singles": {"results": list(singles)},
    }


def _watch_with_artist(artist_id="UC9"):
    """Watch playlist crua com o canal do artista na primeira faixa."""
    return {"tracks": [{"videoId": "vid1", "artists": [{"name": "Artista", "id": artist_id}]}]}


def test_get_artist_returns_typed_detail(monkeypatch):
    """get_artist devolve ArtistDetail tipado e grava o payload no cache."""
    client = _FakeArtistClient(
        artist_raw={
            "channelId": "UC1",
            "name": "Artista X",
            "subscribers": "10 mi",
            "description": "Desc",
            "songs": {"results": [{"videoId": "v1", "title": "Popular", "artist": "Artista X"}]},
            "albums": {
                "results": [
                    {"browseId": "MPREb1", "title": "Álbum Y", "year": "2019", "type": "Album"}
                ]
            },
        }
    )
    cache = _MemoryCache()
    api = _api_with_artist_client(monkeypatch, client, cache=cache)

    detail = api.get_artist("UC1")

    assert isinstance(detail, ArtistDetail)
    assert detail.browse_id == "UC1"
    assert detail.name == "Artista X"
    assert [t.video_id for t in detail.tracks] == ["v1"]
    assert [a.browse_id for a in detail.albums] == ["MPREb1"]
    assert client.artist_calls == ["UC1"]
    assert cache.puts == [("artist", cache_key("UC1"), detail.to_payload())]


def test_get_artist_usa_cache_e_nao_chama_transporte_no_hit(monkeypatch):
    """Cache hit do artista devolve o modelo sem tocar no transporte."""
    cached = ArtistDetail(
        browse_id="UC1",
        name="Em cache",
        tracks=(Track(video_id="v1", title="T"),),
    )
    cache = _MemoryCache({("artist", cache_key("UC1")): cached.to_payload()})
    # artist_raw=None explodiria no adaptador se o transporte fosse chamado.
    client = _FakeArtistClient(artist_raw=None)
    api = _api_with_artist_client(monkeypatch, client, cache=cache)

    assert api.get_artist("UC1") == cached
    assert client.artist_calls == []
    assert cache.puts == []


def test_get_artist_cacheia_primeira_chamada_e_reusa_na_segunda(monkeypatch):
    """Miss grava no cache; a segunda chamada pelo mesmo id não vai à rede."""
    client = _FakeArtistClient(artist_raw=_artist_raw())
    cache = _MemoryCache()
    api = _api_with_artist_client(monkeypatch, client, cache=cache)

    first = api.get_artist("UC9")
    second = api.get_artist("UC9")

    assert second == first
    assert client.artist_calls == ["UC9"]
    assert len(cache.puts) == 1

    api.get_artist("UC-outro")
    assert client.artist_calls == ["UC9", "UC-outro"]  # id novo = transporte


def test_get_artist_rejects_non_dict(monkeypatch):
    """get_artist fora do contrato (lista) → InvalidResponseError."""
    client = _FakeArtistClient(artist_raw=[{"channelId": "UC1"}])
    api = _api_with_artist_client(monkeypatch, client, cache=_MemoryCache())

    with pytest.raises(InvalidResponseError, match="esperado dict, recebido list"):
        api.get_artist("UC1")


def test_find_artist_id_devolve_id_do_primeiro_artista(monkeypatch):
    """O canal vem do 1º artista da 1ª faixa da watch playlist (limit=1)."""
    client = _FakeArtistClient(
        watch_raw={
            "tracks": [
                {
                    "videoId": "vid1",
                    "artists": [
                        {"name": "Artista", "id": "UC9"},
                        {"name": "Outro", "id": "UCx"},
                    ],
                }
            ]
        }
    )
    api = _api_with_artist_client(monkeypatch, client, cache=_MemoryCache())

    assert api.find_artist_id("vid1") == "UC9"
    assert client.watch_calls == [("vid1", False, 1)]


@pytest.mark.parametrize(
    "raw, snippet",
    [
        ({}, "faixa sem artista associado"),
        ({"tracks": []}, "faixa sem artista associado"),
        ({"tracks": [{"videoId": "v1"}]}, "faixa sem artista associado"),
        ({"tracks": [{"artists": []}]}, "faixa sem artista associado"),
        ({"tracks": "x"}, "faixa sem artista associado"),
        (None, "faixa sem artista associado"),
        ({"tracks": [{"artists": [{"name": "Artista"}]}]}, "artista sem id de canal"),
        ({"tracks": [{"artists": [{"id": ""}]}]}, "artista sem id de canal"),
        ({"tracks": [{"artists": [{"id": 123}]}]}, "artista sem id de canal"),
    ],
    ids=[
        "sem-tracks",
        "tracks-vazio",
        "sem-artists",
        "artists-vazio",
        "tracks-nao-lista",
        "raw-none",
        "sem-id",
        "id-vazio",
        "id-int",
    ],
)
def test_find_artist_id_resposta_invalida_levanta(monkeypatch, raw, snippet):
    """Watch sem artista/canal não inventa id: levanta InvalidResponseError."""
    client = _FakeArtistClient(watch_raw=raw)
    api = _api_with_artist_client(monkeypatch, client, cache=_MemoryCache())

    with pytest.raises(InvalidResponseError, match=re.escape(snippet)):
        api.find_artist_id("vid1")


def test_find_album_id_match_exato_normalizado_na_busca(monkeypatch):
    """Busca por álbuns: só o título exatamente igual (caixa/espaço fora)."""
    client = _FakeArtistClient(
        search_results=[
            {"browseId": "MPREb-remaster", "title": "Meu Álbum (Remaster)"},  # não exato
            {"browseId": "MPREb-sem-titulo", "title": 5},  # título inválido: pula
            "lixo",  # não-dict: pula
            {"browseId": "", "title": "Meu Álbum"},  # sem id: pula
            {"title": "Meu Álbum"},  # sem browseId: pula
            {"browseId": 123, "title": "Meu Álbum"},  # id não-str: pula
            {"browseId": "MPREb9", "title": "  meu   ÁLBUM "},  # casa normalizado
            {"browseId": "MPREb-tarde", "title": "Meu Álbum"},  # 1º match vence
        ]
    )
    api = _api_with_artist_client(monkeypatch, client, cache=_MemoryCache())

    assert api.find_album_id("Meu Álbum", artist="Artista X") == "MPREb9"
    assert client.search_calls == [("Meu Álbum Artista X", "albums", 10)]
    assert client.watch_calls == []  # match na busca dispensa o fallback
    assert client.artist_calls == []


@pytest.mark.parametrize(
    "search_results",
    [
        # Só parecidos (sufixo a mais, acento a menos) não contam como match.
        [
            {"browseId": "b1", "title": "Outro Álbum"},
            {"browseId": "b2", "title": "Meu Álbum Deluxe"},
            {"browseId": "b3", "title": "Meu Album"},
        ],
        [],
        {"browseId": "b1", "title": "Meu Álbum"},  # forma não-lista: ignorada
        None,
    ],
    ids=["so-parecidos", "lista-vazia", "dict-nao-lista", "none"],
)
def test_find_album_id_sem_match_devolve_vazio_sem_video_id(monkeypatch, search_results):
    """Sem correspondência exata (e sem video_id p/ fallback) → ""."""
    client = _FakeArtistClient(search_results=search_results)
    api = _api_with_artist_client(monkeypatch, client, cache=_MemoryCache())

    assert api.find_album_id("Meu Álbum") == ""
    assert client.search_calls == [("Meu Álbum", "albums", 10)]
    assert client.watch_calls == []
    assert client.artist_calls == []


def test_find_album_id_nome_vazio_devolve_vazio_sem_rede(monkeypatch):
    """Nome vazio/só espaços não consulta nada e devolve ""."""
    client = _FakeArtistClient(search_results=[{"browseId": "b1", "title": "Meu Álbum"}])
    api = _api_with_artist_client(monkeypatch, client, cache=_MemoryCache())

    assert api.find_album_id("") == ""
    assert api.find_album_id("   ") == ""
    assert client.search_calls == []


@pytest.mark.parametrize(
    "albums, singles, expected",
    [
        (
            [{"browseId": "MPREb-art", "title": "Meu Álbum", "year": "2019", "type": "Album"}],
            [],
            "MPREb-art",
        ),
        (
            [],
            [{"browseId": "MPREb-single", "title": "Meu Álbum", "year": "2020", "type": "Single"}],
            "MPREb-single",
        ),
    ],
    ids=["nos-albuns", "nos-singles"],
)
def test_find_album_id_fallback_nos_albuns_do_artista(monkeypatch, albums, singles, expected):
    """Sem match na busca, o fallback procura nos álbuns+singles do artista."""
    client = _FakeArtistClient(
        search_results=[{"browseId": "MPREb-x", "title": "Outro Álbum"}],
        watch_raw=_watch_with_artist("UC9"),
        artist_raw=_artist_raw(albums=albums, singles=singles),
    )
    api = _api_with_artist_client(monkeypatch, client, cache=_MemoryCache())

    # Caixa diferente no pedido: a comparação do fallback também normaliza.
    assert api.find_album_id("meu álbum", artist="Artista", video_id="vid1") == expected
    assert client.search_calls == [("meu álbum Artista", "albums", 10)]
    assert client.watch_calls == [("vid1", False, 1)]
    assert client.artist_calls == ["UC9"]


def test_find_album_id_fallback_sem_match_devolve_vazio(monkeypatch):
    """Fallback tentado (watch+artista) sem o título no artista → ""."""
    client = _FakeArtistClient(
        search_results=[],
        watch_raw=_watch_with_artist("UC9"),
        artist_raw=_artist_raw(
            albums=[{"browseId": "b1", "title": "Outro Álbum", "year": "2019", "type": "Album"}]
        ),
    )
    api = _api_with_artist_client(monkeypatch, client, cache=_MemoryCache())

    assert api.find_album_id("Meu Álbum", video_id="vid1") == ""
    assert client.watch_calls == [("vid1", False, 1)]
    assert client.artist_calls == ["UC9"]


def test_find_album_id_busca_invalida_cai_no_fallback(monkeypatch):
    """Resposta fora do contrato na busca = sem match; o fallback ainda acha."""
    client = _FakeArtistClient(
        search_error=InvalidResponseError("formato mudou"),
        watch_raw=_watch_with_artist("UC9"),
        artist_raw=_artist_raw(
            albums=[
                {"browseId": "MPREb-art", "title": "Meu Álbum", "year": "2019", "type": "Album"}
            ]
        ),
    )
    api = _api_with_artist_client(monkeypatch, client, cache=_MemoryCache())

    assert api.find_album_id("Meu Álbum", video_id="vid1") == "MPREb-art"
    assert len(client.search_calls) == 1  # não-retentável: sem retry de formato
    assert client.watch_calls == [("vid1", False, 1)]
    assert client.artist_calls == ["UC9"]


@pytest.mark.parametrize(
    "watch_raw,artist_raw",
    [({"tracks": []}, None), (_watch_with_artist("UC9"), [])],
    ids=["watch-sem-artista", "artista-nao-dict"],
)
def test_find_album_id_fallback_resposta_invalida_devolve_vazio(monkeypatch, watch_raw, artist_raw):
    """Fallback com resposta fora do contrato -> "" (branch do except)."""
    client = _FakeArtistClient(search_results=[], watch_raw=watch_raw, artist_raw=artist_raw)
    api = _api_with_artist_client(monkeypatch, client, cache=_MemoryCache())

    assert api.find_album_id("Meu Álbum", video_id="vid1") == ""


def test_find_album_id_erro_de_rede_na_busca_propaga(monkeypatch):
    """Falha de rede na busca propaga tipada — "" não pode fingir 'não achou'."""
    client = _FakeArtistClient(search_error=requests.exceptions.ConnectionError("caiu"))
    api = _api_with_artist_client(monkeypatch, client, cache=_MemoryCache())

    with pytest.raises(NetworkError, match="falha de rede"):
        api.find_album_id("Meu Álbum", video_id="vid1")
    assert len(client.search_calls) == 3  # RetryPolicy default esgotado no _call
    assert client.watch_calls == []  # não mascara falha de rede com fallback


def test_find_album_id_erro_de_rede_no_fallback_propaga(monkeypatch):
    """Falha de rede no fallback (watch do artista) também propaga tipada."""
    client = _FakeArtistClient(
        search_results=[],
        watch_error=requests.exceptions.ConnectionError("caiu"),
    )
    api = _api_with_artist_client(monkeypatch, client, cache=_MemoryCache())

    with pytest.raises(NetworkError, match="falha de rede"):
        api.find_album_id("Meu Álbum", video_id="vid1")
    assert len(client.watch_calls) == 3


# ===== fronteira "nada de ytmusicapi acima de api/" (R1; A5) =====

#: Import de ytmusicapi (com subpacote) — NÃO casa "ytmusic_tui" nem o
#: singleton ``ytmusic`` (A5: a regra de fonte não pode pegá-los de tabela).
_YT_MUSICAPI_IMPORT = re.compile(
    r"^\s*(?:import\s+ytmusicapi\b|from\s+ytmusicapi(?:\.|\s|$))", re.MULTILINE
)


def test_fronteira_ytmusicapi_so_no_pacote_api():
    """Só módulos dentro de ``api/`` importam ytmusicapi (R1; A5)."""
    src = Path(ytmusic_tui.__file__).parent
    violations = []
    for path in sorted(src.rglob("*.py")):
        if path.parent == src / "api":
            continue
        if _YT_MUSICAPI_IMPORT.search(path.read_text(encoding="utf-8")):
            violations.append(str(path.relative_to(src)))

    assert violations == [], f"módulos fora de api/ importando ytmusicapi: {violations}"

    # Auto-prova do regex (A5): o singleton do projeto e os imports internos
    # não casam; o import/from de ytmusicapi (com subpacote) casam.
    assert not _YT_MUSICAPI_IMPORT.search("from ytmusic_tui.api import ytmusic\n")
    assert not _YT_MUSICAPI_IMPORT.search("from ytmusic_tui.api.models import Track\n")
    assert not _YT_MUSICAPI_IMPORT.search("import ytmusic_tui\n")
    assert _YT_MUSICAPI_IMPORT.search("from ytmusicapi import YTMusic\n")
    assert _YT_MUSICAPI_IMPORT.search("from ytmusicapi.exceptions import YTMusicError\n")
    assert _YT_MUSICAPI_IMPORT.search("    import ytmusicapi\n")


# ===== URL de watch única no módulo-folha ``urls`` (T11-R1) =====

#: Literal da URL de watch: desde o T11-R1 só pode existir em ``urls.py``.
_WATCH_LITERAL = "https://music.youtube.com/watch?v="


def _watch_literal_offenders(root: Path) -> list[str]:
    """Módulos (fora de ``urls.py``) que ainda montam o literal da URL."""
    offenders = []
    for path in sorted(root.rglob("*.py")):
        if path.name == "urls.py":
            continue
        if _WATCH_LITERAL in path.read_text(encoding="utf-8"):
            offenders.append(str(path.relative_to(root)))
    return offenders


def test_literal_da_url_de_watch_so_existe_no_modulo_folha(tmp_path):
    """T11-R1: o literal da URL de watch só existe em ``urls.py``.

    Controles +/− do detector: um arquivo plantado com o literal (mesmo em
    f-string) é pego; arquivo limpo e o próprio ``urls.py`` não são; depois,
    a varredura de verdade sobre ``src/`` — f-string montada fora de
    ``urls.py`` faria o teste falhar.
    """
    (tmp_path / "dirty.py").write_text(f'X = f"{_WATCH_LITERAL}{{video_id}}"', encoding="utf-8")
    (tmp_path / "clean.py").write_text('X = "https://example.com"', encoding="utf-8")
    (tmp_path / "urls.py").write_text(f'X = "{_WATCH_LITERAL}"', encoding="utf-8")

    assert _watch_literal_offenders(tmp_path) == ["dirty.py"]

    src = Path(ytmusic_tui.__file__).parent
    assert _watch_literal_offenders(src) == []


def test_busca_reusa_clientes_sem_uso_concorrente(monkeypatch):
    """A14: o pool serve um cliente por request — nunca dois ao mesmo tempo.

    ``requests.Session``/``YTMusic`` não têm garantia de thread-safety para
    uso concorrente, mas migrar de thread entre requests sequenciais é
    seguro: é isso que o checkout garante. O fake conta usuários ativos por
    cliente (inclusive sob contenção, com sleep dentro do request) e o
    total de clientes prova o reuso — 10 buscas, 3 clientes, não 30.
    """

    class _ThreadFake:
        def __init__(self, *args, **kwargs):  # noqa: ANN002, ANN003 - fake
            self.active = 0
            self.max_active = 0
            self._lock = threading.Lock()

        def search(self, query, filter=None, limit=None, ignore_spelling=False):
            with self._lock:
                self.active += 1
                self.max_active = max(self.max_active, self.active)
            try:
                time.sleep(0.01)
                if filter == "albums":
                    return [{"resultType": "album", "title": "A", "browseId": "b"}]
                if filter == "videos":
                    return [{"resultType": "video", "title": "V", "videoId": "v"}]
                return [{"resultType": "song", "title": "S", "videoId": "s"}]
            finally:
                with self._lock:
                    self.active -= 1

    monkeypatch.setattr(api_module, "YTMusic", _ThreadFake)
    api = YTMusicAPI()

    for index in range(10):
        api.search_catalog(f"consulta-{index}", songs_limit=1, albums_limit=1, videos_limit=1)

    assert len(api._clients) == 3  # o pool inteiro, reusado nas 10 buscas
    assert all(client.max_active == 1 for client in api._clients)


def test_warm_search_clients_reusa_os_mesmos_clientes(fake_ytmusic):
    """O warm-up do preload cria o pool uma vez; a busca reusa esses clientes."""
    api = YTMusicAPI()

    api.warm_search_clients()
    api.warm_search_clients()

    assert len(api._clients) == 3
    result = api.search_catalog("coldplay", songs_limit=1, albums_limit=1, videos_limit=1)
    assert result.tracks[0].video_id == "vid-coldplay"
    assert len(api._clients) == 3  # nenhum cliente novo na primeira busca


def test_falha_na_busca_nao_espera_as_chamadas_lentas(monkeypatch):
    """A14: a primeira falha propaga sem aguardar as outras três chamadas."""

    class _Fake:
        def __init__(self, *args, **kwargs):  # noqa: ANN002, ANN003 - fake
            pass

        def search(self, query, filter=None, limit=None, ignore_spelling=False):
            if filter == "songs":
                raise InvalidResponseError("formato inesperado")
            time.sleep(1.0)
            return []

    monkeypatch.setattr(api_module, "YTMusic", _Fake)
    api = YTMusicAPI()

    started = time.monotonic()
    with pytest.raises(InvalidResponseError):
        api.search_catalog("lenta")
    elapsed = time.monotonic() - started

    assert elapsed < 0.6, f"a falha esperou as chamadas lentas ({elapsed:.2f}s)"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
