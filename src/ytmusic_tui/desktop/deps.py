"""Instalação automática do ffmpeg no Windows.

A descoberta do binário vive em :mod:`ytmusic_tui.deps_status` (sem Qt); aqui
fica só o download do build estático oficial do projeto BtbN (GPL, win64),
extraindo ``ffmpeg.exe`` e ``ffprobe.exe`` para ``<data_dir>/bin``.
"""

from __future__ import annotations

import hashlib
import hmac
import shutil
import tempfile
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path

from ytmusic_tui.deps_status import (
    bin_dir,
    ensure_ffmpeg_on_path,
    ffmpeg_available,
    find_ffmpeg,
)

__all__ = [
    "FFMPEG_ZIP_SHA256",
    "FFMPEG_ZIP_URL",
    "bin_dir",
    "ensure_ffmpeg_on_path",
    "ffmpeg_available",
    "find_ffmpeg",
    "install_ffmpeg",
]

#: Release pinada e imutável (tag ``autobuild-AAAA-MM-DD-HH-MM``) do build
#: estático win64-gpl. O SHA256 abaixo é o desse asset na release, conferido
#: com o ``checksums.sha256`` publicado ao lado. Para atualizar, troque a tag
#: (URL e nome do asset) e ``FFMPEG_ZIP_SHA256`` JUNTOS, conferindo o novo
#: hash da mesma forma — atualizar só a URL anularia a verificação.
FFMPEG_ZIP_URL = (
    "https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/"
    "autobuild-2026-12-14-12-45/ffmpeg-N-129980-g60a52807d7-win64-gpl.zip"
)
FFMPEG_ZIP_SHA256 = "c161229e3f27315f0749fb5e88ecf9f7773c713cf3c62a8228e56e57c75707c0"

_USER_AGENT = "ytmusic-tui-desktop/0.5 (+https://github.com/pr0sthetics/ytmusic-tui)"


def install_ffmpeg(
    progress: Callable[[str], None] | None = None,
    *,
    url: str = FFMPEG_ZIP_URL,
    expected_sha256: str | None = None,
) -> Path:
    """Baixa e extrai o ffmpeg para :func:`bin_dir` (bloqueante; use worker).

    O download é verificado contra ``FFMPEG_ZIP_SHA256`` (ou ``expected_sha256``)
    ANTES de qualquer extração; divergindo, o temporário é apagado e nada é
    instalado. Devolve o caminho do executável instalado. Erros de
    rede/zíper/integridade sobem como exceção — quem chama transforma em
    mensagem na interface.
    """
    destination = bin_dir()
    destination.mkdir(parents=True, exist_ok=True)
    expected = (
        (expected_sha256 if expected_sha256 is not None else FFMPEG_ZIP_SHA256).strip().lower()
    )

    def report(message: str) -> None:
        if progress is not None:
            progress(message)

    report("Conectando ao servidor de downloads…")
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    hasher = hashlib.sha256()
    temporary: Path | None = None
    extracted: set[str] = set()
    try:
        with (
            urllib.request.urlopen(request, timeout=60) as response,
            tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as handle,
        ):
            temporary = Path(handle.name)
            total = int(response.headers.get("Content-Length") or 0)
            downloaded = 0
            while True:
                chunk = response.read(256 * 1024)
                if not chunk:
                    break
                handle.write(chunk)
                hasher.update(chunk)
                downloaded += len(chunk)
                if total:
                    report(f"baixando ffmpeg… {downloaded * 100 // total}%")

        actual = hasher.hexdigest().lower()
        if not hmac.compare_digest(actual, expected):
            raise RuntimeError(
                "verificação de integridade do ffmpeg falhou "
                f"(SHA256 esperado {expected}, recebido {actual}); "
                "download descartado sem extrair"
            )
        report("extraindo…")
        wanted = {
            "ffmpeg.exe": destination / "ffmpeg.exe",
            "ffprobe.exe": destination / "ffprobe.exe",
        }
        with zipfile.ZipFile(temporary) as archive:
            for member in archive.namelist():
                name = Path(member).name.lower()
                if name not in wanted or name in extracted:
                    continue
                with archive.open(member) as source, open(wanted[name], "wb") as output:
                    shutil.copyfileobj(source, output)
                extracted.add(name)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)

    executable = destination / "ffmpeg.exe"
    if "ffmpeg.exe" not in extracted or not executable.is_file():
        raise RuntimeError("o pacote baixado não contém ffmpeg.exe")
    ensure_ffmpeg_on_path()
    report("ffmpeg instalado")
    return executable
