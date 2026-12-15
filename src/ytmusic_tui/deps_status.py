"""Dependências externas compartilhadas pelas interfaces (sem Qt).

A reprodução no app desktop não precisa de nada externo (o Qt toca o stream),
mas o pós-processamento do yt-dlp — converter para mp3/opus/flac e embutir
capa — exige ``ffmpeg``. A busca do binário acontece na ordem:

1. o PATH do sistema (o usuário já tem ffmpeg instalado);
2. ``<data_dir>/bin`` — onde a instalação automática publica o binário.

Mora fora de ``desktop`` porque a TUI e o app desktop fazem a mesma pergunta.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from ytmusic_tui.config import settings

__all__ = ["bin_dir", "ensure_ffmpeg_on_path", "ffmpeg_available", "find_ffmpeg"]


def bin_dir() -> Path:
    """Diretório onde a instalação automática coloca os binários."""
    return Path(settings.data_dir) / "bin"


def _local_ffmpeg() -> Path | None:
    """O candidato local em ``<data_dir>/bin``, se for um binário utilizável.

    No POSIX exige permissão de execução — um arquivo comum chamado
    ``ffmpeg`` não basta. No Windows vale só ser arquivo (``ffmpeg.exe``).
    """
    candidate = bin_dir() / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    if not candidate.is_file():
        return None
    if os.name != "nt" and not os.access(candidate, os.X_OK):
        return None
    return candidate


def find_ffmpeg() -> str | None:
    """Caminho do ffmpeg utilizável, ou ``None``."""
    found = shutil.which("ffmpeg")
    if found:
        return found
    local = _local_ffmpeg()
    return str(local) if local is not None else None


def ensure_ffmpeg_on_path() -> str | None:
    """Põe ``<data_dir>/bin`` no PATH para o yt-dlp achar o ffmpeg local.

    Só prepende quando há um binário local utilizável — sem ele, o PATH
    fica intacto e vale o ffmpeg do PATH do sistema. Entradas vazias do
    PATH atual (``PATH=""`` ou terminando em ``":"``) são filtradas ao
    montar a nova lista: uma entrada vazia significaria o diretório atual.
    """
    local = _local_ffmpeg()
    if local is not None:
        directory = local.parent
        entries = [e for e in os.environ.get("PATH", "").split(os.pathsep) if e]
        if str(directory) not in entries:
            entries.insert(0, str(directory))
            os.environ["PATH"] = os.pathsep.join(entries)
    return find_ffmpeg()


def ffmpeg_available() -> bool:
    """True quando existe um ffmpeg utilizável (PATH ou instalação local)."""
    return find_ffmpeg() is not None
