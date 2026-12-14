"""Mascaramento de diagnóstico na UI (§8.3/§8.4 · T06).

Checklist coberta aqui:

- ``mask_home``/``mask_urls`` (funções puras): HOME vira ``~``; URL perde
  query, fragment e credenciais; texto comum passa intacto;
- ``mask_secrets`` (§13.2/T13): cabeçalhos ``Authorization``/``Cookie``/
  ``Set-Cookie`` perdem o valor, mantendo o nome (aplicado no formatter do
  log — prova de ponta a ponta em ``tests/test_log.py``), inclusive em repr
  de dict com aspas; token ``Bearer`` cru em texto livre também é redigido,
  mas a palavra ``Bearer`` sozinha fica intacta;
- importar o pacote instala um ``NullHandler`` (sem handler de arquivo):
  uso como biblioteca/doctor sem ``setup_logging()`` não cai no stderr
  (``lastResort``) sem máscara;
- ``_set_failed`` é o ponto ÚNICO em que ``task.error`` recebe texto de
  terceiro — a tabela de downloads e o toast de falha leem daí, então já
  nascem mascarados (teste de ponta a ponta na TUI em ``test_tui.py``);
- ``describe_library_error`` (toasts e estado "biblioteca indisponível")
  mascara o detalhe do erro tipado;
- eventos de **erro** do player mascaram a mensagem, mas eventos de faixa
  NUNCA são tocados (dado do usuário não é diagnóstico).
"""

import os
import subprocess
import sys
from pathlib import Path

from ytmusic_tui.diagnostics import mask_diagnostics, mask_home, mask_secrets, mask_urls
from ytmusic_tui.download import DownloadManager, DownloadStatus, DownloadTask
from ytmusic_tui.library.errors import DatabaseInaccessibleError, describe_library_error
from ytmusic_tui.player import MPVPlayer

player_mod = sys.modules["ytmusic_tui.player"]

HOME = str(Path.home())
SIGNED_URL = "https://rr1---sn-xyz.googlevideo.com/videoplayback?expire=1&sig=SEGREDO123&x=2"


def test_mask_home_replaces_home_only():
    """HOME literal vira ``~``; resto do texto fica igual."""
    assert mask_home(f"falha em {HOME}/Music/f.mp3") == "falha em ~/Music/f.mp3"
    assert mask_home("sem nada sensível") == "sem nada sensível"


def test_mask_urls_strips_query_fragment_and_credentials():
    """URL assinada perde token; userinfo (usuário:senha) some."""
    masked = mask_urls(f"erro em {SIGNED_URL}")
    assert "SEGREDO123" not in masked
    assert "sig=" not in masked
    assert "googlevideo.com/videoplayback" in masked
    assert masked.endswith("?…")  # marca que havia parâmetros

    with_userinfo = mask_urls("http://usuario:senha@exemplo.com/video.mp4#trecho")
    assert "senha" not in with_userinfo
    assert with_userinfo == "http://exemplo.com/video.mp4?…"


def test_mask_urls_keeps_clean_url_and_trailing_punctuation():
    """URL sem query passa intacta; pontuação do texto não é engolida."""
    assert mask_urls("veja https://music.youtube.com/watch") == (
        "veja https://music.youtube.com/watch"
    )
    assert mask_urls("falhou (https://a.example/v, tente de novo)") == (
        "falhou (https://a.example/v, tente de novo)"
    )


def test_mask_diagnostics_combines_both():
    """O texto final não tem HOME nem token, mas mantém o contexto útil."""
    masked = mask_diagnostics(f"erro: {HOME}/dl.mp3 {SIGNED_URL}")
    assert HOME not in masked
    assert "SEGREDO123" not in masked
    assert "~/dl.mp3" in masked


def test_mask_secrets_redige_cabecalhos_de_credencial():
    """Authorization/Cookie/Set-Cookie perdem o valor; o nome do header fica."""
    text = (
        "Authorization: Bearer abc123\n"
        "cookie: sess=xyz; csrf=1\n"
        "Set-Cookie: id=a3f; Path=/\n"
        "sem header sensível aqui"
    )
    masked = mask_secrets(text)

    assert "abc123" not in masked
    assert "sess=xyz" not in masked
    assert "id=a3f" not in masked
    assert masked.splitlines()[:3] == [
        "Authorization: [REDACTED]",
        "cookie: [REDACTED]",
        "Set-Cookie: [REDACTED]",
    ]
    assert masked.splitlines()[3] == "sem header sensível aqui"


def test_mask_secrets_redige_header_em_repr_de_dict():
    """Repr de dict do yt-dlp: aspas simples/duplas no nome não deixam vazar."""
    simples = mask_secrets("{'Authorization': 'Bearer xyz123', 'User-Agent': 'Mo'}")
    assert "xyz123" not in simples
    assert simples == "{'Authorization': '[REDACTED]', 'User-Agent': 'Mo'}"

    duplas = mask_secrets('{"Cookie": "sess=xyz; csrf=1"}')
    assert "sess=xyz" not in duplas
    assert duplas == '{"Cookie": "[REDACTED]"}'


def test_mask_secrets_redige_bearer_cru_no_meio_de_frase():
    """Bearer sem nome de header: o token no meio da frase é redigido."""
    masked = mask_secrets("erro 401: token Bearer xyz123 rejeitado (de novo)")

    assert "xyz123" not in masked
    assert masked == "erro 401: token Bearer [REDACTED] rejeitado (de novo)"


def test_mask_secrets_nao_altera_bearer_sem_token():
    """A palavra Bearer sozinha (sem token na mesma linha) passa intacta."""
    assert mask_secrets("a palavra Bearer") == "a palavra Bearer"
    assert mask_secrets("Bearer") == "Bearer"
    assert mask_secrets("menciona Bearer.") == "menciona Bearer."
    assert mask_secrets("Bearer\nfoi rejeitado") == "Bearer\nfoi rejeitado"


def test_pipeline_mask_diagnostics_e_secrets_corta_url_e_header():
    """Como log/doctor aplicam: URL perde o token e header simples é redigido."""
    masked = mask_secrets(mask_diagnostics(f"falha em {SIGNED_URL}\nAuthorization: Bearer abc123"))

    assert "SEGREDO123" not in masked
    assert "sig=" not in masked
    assert masked.splitlines()[0].endswith("googlevideo.com/videoplayback?…")
    assert masked.splitlines()[1] == "Authorization: [REDACTED]"


def test_importar_pacote_instala_nullhandler_sem_escrever_em_stderr():
    """Library/doctor sem setup_logging: nada vai ao stderr pelo lastResort.

    Subprocesso limpo (como em ``test_package.py``): importar o pacote deve
    deixar um ``NullHandler`` no logger do pacote, nenhum handler de arquivo,
    e um WARNING não pode aparecer em stderr.
    """
    repo = Path(__file__).resolve().parents[2]
    env = {key: value for key, value in os.environ.items() if not key.startswith("YTMUSIC_")}
    env["PYTHONPATH"] = str(repo / "src")
    codigo = (
        "import logging\n"
        "import ytmusic_tui\n"
        "tipos = [type(h).__name__ for h in logging.getLogger('ytmusic_tui').handlers]\n"
        "assert 'NullHandler' in tipos, tipos\n"
        "assert not any('FileHandler' in tipo for tipo in tipos), tipos\n"
        "logging.getLogger('ytmusic_tui.teste').warning('Bearer xyz123')\n"
    )

    result = subprocess.run(
        [sys.executable, "-c", codigo],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert "xyz123" not in result.stderr


def test_set_failed_masks_download_errors():
    """Ponto único dos erros de download: ``task.error`` nasce mascarado."""
    task = DownloadTask(video_id="v", title="T")
    task.transition_to(DownloadStatus.RUNNING)

    DownloadManager._set_failed(task, f"403 em {HOME}/Music/f.mp3 ({SIGNED_URL})")

    assert task.status is DownloadStatus.FAILED
    assert task.error is not None
    assert HOME not in task.error
    assert "SEGREDO123" not in task.error


def test_describe_library_error_masks_detail():
    """O detalhe do erro tipado (caminho/URL) chega mascarado ao toast."""
    error = DatabaseInaccessibleError(
        f"não foi possível abrir {HOME}/.local/share/library.db ({SIGNED_URL})"
    )
    described = describe_library_error(error)

    assert HOME not in described
    assert "SEGREDO123" not in described
    assert "~/.local/share/library.db" in described


def test_player_error_event_is_masked_but_track_data_is_not(monkeypatch):
    """Erro do mpv sai mascarado; eventos de faixa/posição passam intactos."""
    monkeypatch.setattr(player_mod.settings, "mpv_volume", 30)
    player = MPVPlayer()
    seen: list = []
    player.on_event(seen.append)

    player._emit("error", {"message": f"falha ao abrir {SIGNED_URL} em {HOME}"})
    player._emit("track_changed", {"title": f"{HOME}/não mascarar isto"})

    error_message = seen[0].data["message"]
    assert "SEGREDO123" not in error_message
    assert HOME not in error_message
    assert "googlevideo.com" in error_message  # contexto continua legível
    assert seen[1].data["title"] == f"{HOME}/não mascarar isto"
