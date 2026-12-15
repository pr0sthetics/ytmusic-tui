"""App desktop (Windows) do ytmusic-tui — interface nativa em PySide6.

Este pacote NÃO reimplementa o produto: reaproveita as camadas já testadas do
projeto (``api`` para busca/álbum, ``library`` para o SQLite local, ``download``
para o yt-dlp) e troca apenas a camada de apresentação (Textual → Qt) e o motor
de áudio (libmpv → QtMultimedia + URL resolvida pelo yt-dlp).

Diferenças deliberadas em relação à TUI:

- o player não depende de libmpv/mpv instalado: o Qt toca o stream direto;
- o formato preferido é m4a/AAC (o backend Media Foundation do Windows
  decodifica nativamente; webm/opus não é garantido).

O ``ytmusic_tui.player`` (python-mpv) não é importado em nenhum caminho daqui.
"""

from __future__ import annotations

__all__ = ["main"]


def main() -> int:
    """Ponto de entrada do app desktop (fachada para ``desktop.app.main``)."""
    from ytmusic_tui.desktop.app import main as _main

    return _main()
