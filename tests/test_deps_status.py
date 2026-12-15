"""Testes de ``deps_status`` (descoberta do ffmpeg, sem Qt, sem rede).

O contrato: o ffmpeg é procurado primeiro no PATH (``shutil.which``) e
depois em ``<data_dir>/bin`` (no POSIX, só conta se for executável);
``ensure_ffmpeg_on_path`` prepende esse ``bin`` ao PATH uma única vez —
só quando há binário local utilizável — sem produzir entradas vazias
(e não quebra se ele não existir); sem ffmpeg em lugar nenhum,
``find_ffmpeg`` é ``None`` e ``ffmpeg_available()`` é ``False``. Tudo com
``shutil.which`` mockado, ``settings.data_dir`` em tmp e PATH controlado
— o ambiente real não entra.
"""

import os
from pathlib import Path

import pytest

from ytmusic_tui import deps_status
from ytmusic_tui.config import settings

_FFMPEG_NO_PATH = "/usr/bin/ffmpeg"


@pytest.fixture
def ambiente(tmp_path, monkeypatch):
    """``data_dir`` em tmp + PATH sentinela: nada do ambiente real entra."""
    monkeypatch.setattr(settings, "data_dir", tmp_path / "data")
    monkeypatch.setenv("PATH", "/usr/bin")
    return tmp_path


def _mockar_which(monkeypatch, caminho):
    """Fixa o resultado de ``shutil.which`` (o seam é o módulo ``shutil``)."""
    monkeypatch.setattr(deps_status.shutil, "which", lambda _cmd: caminho)


def _criar_ffmpeg_fake(data_dir: Path) -> Path:
    """Cria um ``ffmpeg`` fake (executável, fora do Windows) em ``<data_dir>/bin``."""
    destino = data_dir / "bin"
    destino.mkdir(parents=True, exist_ok=True)
    nome = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    fake = destino / nome
    fake.write_bytes(b"fake ffmpeg\n")
    if os.name != "nt":
        fake.chmod(0o755)
    return fake


def _criar_ffmpeg_fake_sem_execucao(data_dir: Path) -> Path:
    """Cria um ``ffmpeg`` fake SEM permissão de execução em ``<data_dir>/bin``."""
    destino = data_dir / "bin"
    destino.mkdir(parents=True, exist_ok=True)
    nome = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    fake = destino / nome
    fake.write_bytes(b"fake ffmpeg\n")
    if os.name != "nt":
        fake.chmod(0o644)
    return fake


def _entradas_do_path() -> list[str]:
    return os.environ.get("PATH", "").split(os.pathsep)


def test_bin_dir_deriva_do_data_dir(ambiente):
    """``bin_dir()`` é ``<data_dir>/bin`` — onde a instalação local publica o binário."""
    assert deps_status.bin_dir() == ambiente / "data" / "bin"


def test_find_ffmpeg_encontra_no_path(ambiente, monkeypatch):
    """Com ffmpeg no PATH, a descoberta o devolve e ``ffmpeg_available`` é True."""
    _mockar_which(monkeypatch, _FFMPEG_NO_PATH)

    assert deps_status.find_ffmpeg() == _FFMPEG_NO_PATH
    assert deps_status.ffmpeg_available() is True


def test_find_ffmpeg_prefere_path_ao_bin_local(ambiente, monkeypatch):
    """O PATH vence o ``bin`` local: a ordem de busca é PATH, depois ``<data_dir>/bin``."""
    _criar_ffmpeg_fake(ambiente / "data")
    _mockar_which(monkeypatch, _FFMPEG_NO_PATH)

    assert deps_status.find_ffmpeg() == _FFMPEG_NO_PATH


def test_find_ffmpeg_encontra_no_bin_local(ambiente, monkeypatch):
    """Sem ffmpeg no PATH, o binário de ``<data_dir>/bin`` é encontrado."""
    fake = _criar_ffmpeg_fake(ambiente / "data")
    _mockar_which(monkeypatch, None)

    assert deps_status.find_ffmpeg() == str(fake)
    assert deps_status.ffmpeg_available() is True


def test_find_ffmpeg_ausente_em_todo_lugar(ambiente, monkeypatch):
    """Nada encontrado (sem PATH, sem bin, bin vazio): ``None``/``False``, sem erro."""
    _mockar_which(monkeypatch, None)

    # bin_dir nem existe ainda.
    assert deps_status.find_ffmpeg() is None
    assert deps_status.ffmpeg_available() is False

    # bin_dir existe, mas vazio.
    (ambiente / "data" / "bin").mkdir(parents=True)
    assert deps_status.find_ffmpeg() is None
    assert deps_status.ffmpeg_available() is False


def test_find_ffmpeg_ignora_diretorio_com_nome_do_binario(ambiente, monkeypatch):
    """Um diretório chamado ``ffmpeg`` em ``bin`` não conta como binário."""
    nome = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    (ambiente / "data" / "bin" / nome).mkdir(parents=True)
    _mockar_which(monkeypatch, None)

    assert deps_status.find_ffmpeg() is None
    assert deps_status.ffmpeg_available() is False


def test_ensure_ffmpeg_on_path_prepende_bin_dir(ambiente, monkeypatch):
    """Com ``bin`` existente, ele vai para o começo do PATH e o retorno é o fake local."""
    fake = _criar_ffmpeg_fake(ambiente / "data")
    _mockar_which(monkeypatch, None)

    resultado = deps_status.ensure_ffmpeg_on_path()

    assert resultado == str(fake)
    assert _entradas_do_path() == [str(ambiente / "data" / "bin"), "/usr/bin"]


def test_ensure_ffmpeg_on_path_duas_chamadas_nao_duplicam(ambiente, monkeypatch):
    """Chamar ``ensure_ffmpeg_on_path`` de novo não duplica o ``bin`` no PATH."""
    _criar_ffmpeg_fake(ambiente / "data")
    _mockar_which(monkeypatch, None)

    deps_status.ensure_ffmpeg_on_path()
    depois_da_primeira = os.environ["PATH"]
    deps_status.ensure_ffmpeg_on_path()

    assert os.environ["PATH"] == depois_da_primeira
    assert _entradas_do_path().count(str(ambiente / "data" / "bin")) == 1


def test_ensure_ffmpeg_on_path_respeita_bin_dir_ja_no_path(ambiente, monkeypatch):
    """Se o ``bin`` já está no PATH (mesmo que não no começo), nada muda."""
    fake = _criar_ffmpeg_fake(ambiente / "data")
    _mockar_which(monkeypatch, None)
    caminho = os.pathsep.join(["/usr/bin", str(ambiente / "data" / "bin"), "/bin"])
    monkeypatch.setenv("PATH", caminho)

    resultado = deps_status.ensure_ffmpeg_on_path()

    assert resultado == str(fake)
    assert os.environ["PATH"] == caminho


def test_ensure_ffmpeg_on_path_sem_bin_dir_nao_altera_o_path(ambiente, monkeypatch):
    """Sem ``bin`` local, o PATH fica intacto e vale o ffmpeg do PATH do sistema."""
    _mockar_which(monkeypatch, _FFMPEG_NO_PATH)

    resultado = deps_status.ensure_ffmpeg_on_path()

    assert resultado == _FFMPEG_NO_PATH
    assert _entradas_do_path() == ["/usr/bin"]
    assert not (ambiente / "data" / "bin").exists()


def test_ensure_ffmpeg_on_path_sem_bin_dir_e_sem_ffmpeg_retorna_none(ambiente, monkeypatch):
    """Sem bin local e sem PATH: retorna ``None``, não cria diretório nem quebra."""
    _mockar_which(monkeypatch, None)

    resultado = deps_status.ensure_ffmpeg_on_path()

    assert resultado is None
    assert deps_status.ffmpeg_available() is False
    assert _entradas_do_path() == ["/usr/bin"]
    assert not (ambiente / "data" / "bin").exists()


@pytest.mark.skipif(os.name == "nt", reason="permissão de execução é conceito POSIX")
def test_find_ffmpeg_ignora_binario_local_sem_permissao_de_execucao(ambiente, monkeypatch):
    """Um ``ffmpeg`` local comum, sem +x, não é utilizável: ``None``/``False``."""
    _criar_ffmpeg_fake_sem_execucao(ambiente / "data")
    _mockar_which(monkeypatch, None)

    assert deps_status.find_ffmpeg() is None
    assert deps_status.ffmpeg_available() is False


def test_ensure_ffmpeg_on_path_bin_vazio_nao_altera_o_path(ambiente, monkeypatch):
    """Com ``bin`` existente mas vazio, nada é prependido: vale o ffmpeg do PATH."""
    (ambiente / "data" / "bin").mkdir(parents=True)
    _mockar_which(monkeypatch, _FFMPEG_NO_PATH)

    resultado = deps_status.ensure_ffmpeg_on_path()

    assert resultado == _FFMPEG_NO_PATH
    assert _entradas_do_path() == ["/usr/bin"]


def test_ensure_ffmpeg_on_path_path_vazio_nao_produz_entrada_vazia(ambiente, monkeypatch):
    """``PATH=""`` ou terminando em separador não gera entrada ``""`` (diretório atual)."""
    fake = _criar_ffmpeg_fake(ambiente / "data")
    _mockar_which(monkeypatch, None)
    bin_local = str(ambiente / "data" / "bin")

    monkeypatch.setenv("PATH", "")
    resultado = deps_status.ensure_ffmpeg_on_path()

    assert resultado == str(fake)
    assert _entradas_do_path() == [bin_local]
    assert "" not in _entradas_do_path()

    monkeypatch.setenv("PATH", "/usr/bin" + os.pathsep)
    resultado = deps_status.ensure_ffmpeg_on_path()

    assert resultado == str(fake)
    assert _entradas_do_path() == [bin_local, "/usr/bin"]
    assert "" not in _entradas_do_path()
