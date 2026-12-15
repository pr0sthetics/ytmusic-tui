"""Testes do download pinado do ffmpeg (``desktop.deps.install_ffmpeg``).

Sem rede e sem PySide6: ``urlopen`` é mockado com um zip em memória e o
hash esperado é monkeypatchado na constante do módulo. Importar
``ytmusic_tui.desktop.deps`` não arrasta Qt — o ``desktop/__init__.py`` só
importa ``app`` sob demanda (dentro de ``main()``) e ``deps`` depende apenas
de ``deps_status`` (sem Qt).
"""

import hashlib
import io
import zipfile
from pathlib import Path

import pytest

from ytmusic_tui.desktop import deps

_FFMPEG_BYTES = b"fake ffmpeg.exe\r\n"
_FFPROBE_BYTES = b"fake ffprobe.exe\r\n"


def _make_zip() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("ffmpeg-test/bin/ffmpeg.exe", _FFMPEG_BYTES)
        archive.writestr("ffmpeg-test/bin/ffprobe.exe", _FFPROBE_BYTES)
        archive.writestr("ffmpeg-test/LICENSE.txt", "não deve ser extraído")
    return buffer.getvalue()


class _FakeResponse:
    def __init__(self, data: bytes):
        self.headers = {"Content-Length": str(len(data))}
        self._data = data
        self._offset = 0

    def read(self, size: int = -1) -> bytes:
        if self._offset >= len(self._data):
            return b""
        end = len(self._data) if size < 0 else min(len(self._data), self._offset + size)
        chunk = self._data[self._offset : end]
        self._offset = end
        return chunk

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _FailingResponse:
    """Entrega um chunk e depois levanta no meio do stream."""

    def __init__(self, prefix: bytes):
        self.headers = {"Content-Length": str(len(prefix) + 1024)}
        self._prefix = prefix
        self._sent = False

    def read(self, size: int = -1) -> bytes:
        if not self._sent:
            self._sent = True
            return self._prefix
        raise RuntimeError("falha simulada no meio do stream")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _capture_temporary(monkeypatch, path: Path) -> Path:
    """Faz ``NamedTemporaryFile`` de ``deps`` escrever num caminho conhecido."""

    def fake_named_temporary_file(suffix: str = "", delete: bool = True, **_kwargs):
        return open(path, "w+b")

    monkeypatch.setattr(deps.tempfile, "NamedTemporaryFile", fake_named_temporary_file)
    return path


@pytest.fixture
def harness(tmp_path, monkeypatch):
    """Aponta bin_dir/ensure para tmp_path e registra as chamadas a ensure."""
    destination = tmp_path / "bin"
    ensure_calls = []

    monkeypatch.setattr(deps, "bin_dir", lambda: destination)
    monkeypatch.setattr(deps, "ensure_ffmpeg_on_path", lambda: ensure_calls.append(True))

    def serve(data: bytes) -> None:
        monkeypatch.setattr(
            "urllib.request.urlopen", lambda request, timeout=None: _FakeResponse(data)
        )

    return destination, ensure_calls, serve


def test_install_ffmpeg_extracts_when_hash_matches(harness, monkeypatch):
    destination, ensure_calls, serve = harness
    payload = _make_zip()
    serve(payload)
    monkeypatch.setattr(deps, "FFMPEG_ZIP_SHA256", hashlib.sha256(payload).hexdigest())

    result = deps.install_ffmpeg()

    assert result == destination / "ffmpeg.exe"
    assert (destination / "ffmpeg.exe").read_bytes() == _FFMPEG_BYTES
    assert (destination / "ffprobe.exe").read_bytes() == _FFPROBE_BYTES
    assert not (destination / "LICENSE.txt").exists()
    assert ensure_calls == [True]


def test_install_ffmpeg_rejects_when_hash_mismatches(harness, monkeypatch):
    destination, ensure_calls, serve = harness
    serve(_make_zip())
    monkeypatch.setattr(deps, "FFMPEG_ZIP_SHA256", "0" * 64)

    with pytest.raises(RuntimeError, match="integridade"):
        deps.install_ffmpeg()

    assert not (destination / "ffmpeg.exe").exists()
    assert not (destination / "ffprobe.exe").exists()
    assert ensure_calls == []


def test_pinned_url_and_hash_shape():
    assert "latest" not in deps.FFMPEG_ZIP_URL
    assert "autobuild-" in deps.FFMPEG_ZIP_URL
    assert deps.FFMPEG_ZIP_URL.endswith("win64-gpl.zip")
    assert len(deps.FFMPEG_ZIP_SHA256) == 64
    assert all(c in "0123456789abcdef" for c in deps.FFMPEG_ZIP_SHA256)
    assert Path(deps.FFMPEG_ZIP_URL).name.endswith(".zip")


def test_install_ffmpeg_deletes_temp_when_stream_fails_mid_download(harness, tmp_path, monkeypatch):
    destination, ensure_calls, _serve = harness
    known_temp = _capture_temporary(monkeypatch, tmp_path / "partial.zip")
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda request, timeout=None: _FailingResponse(b"chunk-parcial"),
    )

    with pytest.raises(RuntimeError, match="falha simulada"):
        deps.install_ffmpeg()

    assert not known_temp.exists()
    assert not (destination / "ffmpeg.exe").exists()
    assert ensure_calls == []


def test_install_ffmpeg_extracts_with_explicit_expected_sha256(harness):
    destination, ensure_calls, serve = harness
    payload = _make_zip()
    serve(payload)

    result = deps.install_ffmpeg(expected_sha256=hashlib.sha256(payload).hexdigest())

    assert result == destination / "ffmpeg.exe"
    assert (destination / "ffmpeg.exe").read_bytes() == _FFMPEG_BYTES
    assert (destination / "ffprobe.exe").read_bytes() == _FFPROBE_BYTES
    assert ensure_calls == [True]


@pytest.mark.parametrize("bad_hash", ["0" * 64, ""])
def test_install_ffmpeg_rejects_explicit_bad_sha256(harness, bad_hash):
    destination, ensure_calls, serve = harness
    serve(_make_zip())

    with pytest.raises(RuntimeError, match="integridade"):
        deps.install_ffmpeg(expected_sha256=bad_hash)

    assert not (destination / "ffmpeg.exe").exists()
    assert not (destination / "ffprobe.exe").exists()
    assert ensure_calls == []


def test_install_ffmpeg_preserves_existing_binary_on_hash_mismatch(harness):
    destination, ensure_calls, serve = harness
    destination.mkdir(parents=True, exist_ok=True)
    sentinel = b"ffmpeg pre-existente bom\r\n\x00\xff"
    (destination / "ffmpeg.exe").write_bytes(sentinel)
    serve(_make_zip())

    with pytest.raises(RuntimeError, match="integridade"):
        deps.install_ffmpeg(expected_sha256="0" * 64)

    assert (destination / "ffmpeg.exe").read_bytes() == sentinel
    assert ensure_calls == []


def test_install_ffmpeg_bad_zip_with_matching_hash_cleans_temp(harness, tmp_path, monkeypatch):
    destination, ensure_calls, serve = harness
    known_temp = _capture_temporary(monkeypatch, tmp_path / "not-a-zip.zip")
    payload = b"isto nao e um zip, mas o hash vai casar"
    serve(payload)
    monkeypatch.setattr(deps, "FFMPEG_ZIP_SHA256", hashlib.sha256(payload).hexdigest())

    with pytest.raises(zipfile.BadZipFile):
        deps.install_ffmpeg()

    assert not known_temp.exists()
    assert not (destination / "ffmpeg.exe").exists()
    assert ensure_calls == []
