"""Guarda global: nenhuma string literal do core/TUI pode conter VS16.

Por que: o Textual conta VS16 (U+FE0F) como largura 2, mas o VTE o
desenha com largura 1 (apresentação de texto). A divergência desloca
em 1 célula o que vem depois na mesma linha física em repaint
incremental. A forma correta é VS15 (U+FE0E) ou um emoji plano de
largura 2.

``desktop/`` fica fora porque o Qt não usa o modelo de células do
Textual/VTE. Só constantes ``str`` do AST entram (caractere literal ou
escapado, incluindo as partes constantes de f-strings); comentários
não são constantes e ficam fora.
"""

import ast
from pathlib import Path

_VS16 = "\ufe0f"

_REPO = Path(__file__).resolve().parents[1]
_SRC = _REPO / "src" / "ytmusic_tui"


def test_nenhuma_string_literal_contem_vs16():
    """Toda constante ``str`` de ``src/ytmusic_tui/`` (exceto ``desktop/``)
    não pode conter U+FE0F, nem como caractere nem como escape."""
    arquivos = [
        caminho
        for caminho in sorted(_SRC.rglob("*.py"))
        if caminho.relative_to(_SRC).parts[0] != "desktop"
    ]
    # Guarda contra caminho errado/vácuo: sem arquivos ou sem strings
    # coletadas o teste não pode passar em branco.
    assert arquivos, f"nenhum .py encontrado em {_SRC}"

    ofensas: list[str] = []
    total = 0
    for caminho in arquivos:
        arvore = ast.parse(caminho.read_text(encoding="utf-8"), filename=str(caminho))
        for no in ast.walk(arvore):
            if isinstance(no, ast.Constant) and isinstance(no.value, str):
                total += 1
                if _VS16 in no.value:
                    relativo = caminho.relative_to(_REPO)
                    ofensas.append(f"{relativo}:{no.lineno}: {no.value[:60]!r}")
    assert total > 0, f"nenhuma constante str coletada em {_SRC}"

    assert not ofensas, (
        "VS16 (U+FE0F) em string literal — use VS15 (U+FE0E) ou emoji "
        "plano de largura 2:\n" + "\n".join(ofensas)
    )
