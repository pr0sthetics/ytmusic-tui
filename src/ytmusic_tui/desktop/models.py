"""Modelo de item reproduzível, comum a busca, biblioteca e playlists."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

__all__ = ["PlayItem", "from_api_track", "from_library_track"]


@dataclass(frozen=True, slots=True)
class PlayItem:
    """Uma faixa pronta para tocar (stream remoto ou arquivo local)."""

    video_id: str
    title: str
    artist: str = ""
    album: str = ""
    duration: int = 0  # segundos; 0 = desconhecido
    thumbnail_url: str = ""
    local_path: str = ""
    track_id: int = 0  # ID na biblioteca local (0 = ainda não registrada)
    album_id: str = ""  # browseId do álbum no catálogo ("" = desconhecido)
    artist_id: str = ""  # canal do artista no catálogo ("" = desconhecido)

    @property
    def is_local(self) -> bool:
        """True quando existe um arquivo em disco para tocar."""
        return bool(self.local_path)

    @property
    def subtitle(self) -> str:
        """Linha secundária curta (artista · álbum)."""
        parts = [part for part in (self.artist, self.album) if part]
        return " · ".join(parts)

    @property
    def duration_text(self) -> str:
        """Duração como ``m:ss`` (vazio quando desconhecida)."""
        if self.duration <= 0:
            return ""
        minutes, seconds = divmod(int(self.duration), 60)
        return f"{minutes}:{seconds:02d}"


def from_api_track(track: Any) -> PlayItem:
    """Converte ``api.models.Track`` (busca/vídeo) em ``PlayItem``."""
    return PlayItem(
        video_id=track.video_id,
        title=track.title,
        artist=", ".join(track.artists),
        album=track.album_name,
        duration=track.duration_seconds or 0,
        thumbnail_url=track.thumbnail_url,
        album_id=track.album_id or "",
    )


def _library_artists(track: Any) -> str:
    """Nome dos artistas da faixa da biblioteca, principal primeiro."""
    links = list(getattr(track, "artists", []) or [])

    def order(link: Any) -> tuple[int, int]:
        return (0 if getattr(link, "is_primary", False) else 1, 0)

    names = [str(link.artist.name) for link in sorted(links, key=order) if link.artist]
    return ", ".join(names)


def _catalog_id(value: Any) -> str:
    """ID de catálogo utilizável (``local:...`` não abre página no serviço)."""
    identifier = str(value or "")
    return "" if identifier.startswith("local:") else identifier


def _library_artist_id(track: Any) -> str:
    """Canal do artista principal da faixa (``""`` quando não há)."""
    links = list(getattr(track, "artists", []) or [])
    primary = sorted(links, key=lambda link: 0 if getattr(link, "is_primary", False) else 1)
    for link in primary:
        artist = getattr(link, "artist", None)
        source_id = _catalog_id(getattr(artist, "source_id", "") if artist else "")
        if source_id:
            return source_id
    return ""


def from_library_track(track: Any) -> PlayItem:
    """Converte ``library.models.Track`` (biblioteca/playlist) em ``PlayItem``."""
    album = getattr(track, "album", None)
    return PlayItem(
        video_id=str(track.source_id or ""),
        title=str(track.title or ""),
        artist=_library_artists(track),
        album=str(album.title) if album is not None else "",
        duration=int(track.duration_seconds or 0),
        thumbnail_url=str(track.thumbnail_url or ""),
        local_path=str(track.local_path or ""),
        track_id=int(track.id or 0),
        album_id=_catalog_id(getattr(album, "source_id", "")),
        artist_id=_library_artist_id(track),
    )
