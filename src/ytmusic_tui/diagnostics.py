"""Mascaramento de diagnóstico para exibição e log (§8.3/T06 · §13.2/T13).

Erros de terceiros (yt-dlp, mpv, sqlite) trazem caminho absoluto do usuário
e URL assinada com token de sessão. ``mask_diagnostics`` troca o HOME
literal por ``~`` e remove query, fragment e credenciais das URLs http(s);
``mask_secrets`` redige valores de cabeçalhos de credencial. A **TUI**
(toast, tabela, estado de erro) e qualquer relatório aplicam o primeiro
antes de exibir; desde o T13 o **formatter do log** aplica os dois a toda
mensagem e traceback — a política do T06 ("o log preserva o detalhe cru")
foi substituída: credencial não tem motivo para persistir no disco.
``mask_secrets`` também cobre cabeçalhos em repr de dict
(``{'Authorization': 'Bearer …'}``) e token ``Bearer`` cru em texto livre.

O que NÃO é mascarado de propósito: caminhos fora do HOME (ex.: mídia em
outro ponto de montagem) e nomes de arquivo do próprio usuário — são dados
dele, e esconder tudo tornaria a mensagem inútil.
"""

import re
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

__all__ = ["mask_diagnostics", "mask_home", "mask_secrets", "mask_urls"]

#: URL http(s) dentro de texto livre; exclui aspas/parênteses que costumam
#: delimitar o link numa mensagem (``url=https://… (caused by …)``).
_URL_RE = re.compile(r"https?://[^\s\"'<>()\[\]]+", re.IGNORECASE)

#: Pontuação final que pertence ao texto, não à URL.
_URL_TAIL_CHARS = ".,;:!?"

#: Cabeçalho de credencial em texto livre (o traceback do yt-dlp pode conter
#: os headers da requisição, inclusive como repr de dict —
#: ``{'Authorization': 'Bearer …'}``): aspas opcionais ao redor do nome são
#: aceitas (e o valor entre aspas é redigido sem engolir o resto da linha);
#: o nome do cabeçalho fica, o valor vira ``[REDACTED]``.
_SECRET_HEADER_RE = re.compile(
    r"(?i)(['\"]?)\b(authorization|set-cookie|cookie)\b\1\s*:\s*"
    r"(?:(['\"])[^\r\n]*?\3|[^\r\n]*)"
)

#: Token ``Bearer`` cru em texto livre (sem nome de header): exige token após
#: espaços na mesma linha — a palavra ``Bearer`` sozinha fica intacta.
_BEARER_TOKEN_RE = re.compile(r"(?i)\b(Bearer)[ \t]+\S+")


def mask_home(text: str) -> str:
    """Troca o caminho do HOME (literal) por ``~``."""
    home = str(Path.home())
    if len(home) > 1:
        text = text.replace(home, "~")
    return text


def _mask_one_url(match: re.Match[str]) -> str:
    """Devolve a URL sem userinfo/query/fragment (``?…`` marca o corte)."""
    raw = match.group(0)
    tail = ""
    while raw and raw[-1] in _URL_TAIL_CHARS:
        tail = raw[-1] + tail
        raw = raw[:-1]
    try:
        parts = urlsplit(raw)
    except ValueError:
        return match.group(0)
    netloc = parts.netloc.split("@", 1)[1] if "@" in parts.netloc else parts.netloc
    sanitized = urlunsplit((parts.scheme, netloc, parts.path, "", ""))
    if parts.query or parts.fragment:
        sanitized += "?…"
    return sanitized + tail


def mask_urls(text: str) -> str:
    """Remove query/fragment/credenciais de URLs http(s) do texto."""
    return _URL_RE.sub(_mask_one_url, text)


def mask_diagnostics(text: str) -> str:
    """Aplica todo o mascaramento de exibição (HOME + URLs)."""
    return mask_urls(mask_home(text))


def _redact_header(match: re.Match[str]) -> str:
    """Reconstrói o header mantendo nome/aspas e redigindo o valor."""
    quote, name = match.group(1), match.group(2)
    value_quote = match.group(3) or ""
    return f"{quote}{name}{quote}: {value_quote}[REDACTED]{value_quote}"


def mask_secrets(text: str) -> str:
    """Redige valores de ``Authorization``/``Cookie``/``Set-Cookie`` (§13.2).

    Case-insensitive, em texto livre (o traceback do yt-dlp pode conter os
    headers da requisição, como repr de dict com aspas). Mantém o nome do
    cabeçalho e troca o valor por ``[REDACTED]`` — o suficiente para
    diagnosticar sem vazar credencial. Token ``Bearer`` cru em texto livre
    também é redigido, preservando a palavra ``Bearer``.
    """
    text = _SECRET_HEADER_RE.sub(_redact_header, text)
    return _BEARER_TOKEN_RE.sub(r"\1 [REDACTED]", text)
