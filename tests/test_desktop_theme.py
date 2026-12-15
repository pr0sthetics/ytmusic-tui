"""Testes do tema do desktop: cantos retos (regra square do DESIGN.md).

O QSS do desktop prometia "cantos retos" na docstring/CHANGELOG mas
declarava 50 ``border-radius`` de 2-6px. Estes testes varrem a fonte
(sem importar Qt — ``theme.py`` importa PySide6 no topo) e travam a
promessa: nenhum raio nao-zero volta ao stylesheet nem a pintura
manual, e a capa (``CoverLabel``) pinta com clip quadrado.
"""

import ast
import re
from pathlib import Path

from ytmusic_tui.tui.themes import CUSTOM_THEMES

ROOT = Path(__file__).resolve().parents[1]
DESKTOP_DIR = ROOT / "src" / "ytmusic_tui" / "desktop"
THEME_PY = DESKTOP_DIR / "theme.py"
ARTWORK_PY = DESKTOP_DIR / "artwork.py"
WIDGETS_PY = DESKTOP_DIR / "widgets.py"
ICONS_PY = DESKTOP_DIR / "icons.py"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_qss_do_desktop_nao_declara_raio_nao_zero():
    css = _read(THEME_PY)
    # Qualquer valor apos border-radius: (inteiro, fracionario, %, lista)
    # so pode ser exatamente 0px — nenhum formato escapa da varredura.
    values = re.findall(r"border-radius\s*:\s*([^;]+);", css)
    assert values, "a varredura precisa encontrar os border-radius zerados"
    offenders = [v.strip() for v in values if v.strip() != "0px"]
    assert not offenders, f"raios nao-zero no QSS: {offenders}"


def test_desktop_sem_drawroundedrect_com_raio():
    """Nenhum drawRoundedRect com raio nao-zero (ou variavel) no desktop.

    Linhas de comentario sao ignoradas (elas citam o desenho antigo).
    O unico addRoundedRect legitimo e o clip da capa em artwork.py
    (radius 0, ou metade da largura no ramo circle do avatar).
    """
    for py in sorted(DESKTOP_DIR.rglob("*.py")):
        for lineno, line in enumerate(_read(py).splitlines(), start=1):
            if line.strip().startswith("#"):
                continue
            for match in re.finditer(r"drawRoundedRect\(([^)]*)\)", line):
                args = [a.strip() for a in match.group(1).split(",")]
                radii = args[1:3]
                for radius in radii:
                    try:
                        value = float(radius)
                    except ValueError:
                        value = None
                    assert value == 0.0, (
                        f"{py.relative_to(ROOT)}:{lineno}: "
                        f"drawRoundedRect com raio {radius!r} (use drawRect)"
                    )


def test_capa_do_desktop_forca_raio_zero():
    source = _read(ARTWORK_PY)
    assert "self._radius = 0" in source
    # O clamp antigo (min(4, ...)) era o que arredondava toda capa pedida >4.
    assert "min(4, max(0, int(radius)))" not in source
    # O ramo circle (avatar de artista) segue existindo por semantica.
    assert "if self._circle:" in source


def test_controles_pintados_a_mao_sem_raio():
    widgets = _read(WIDGETS_PY)
    # PlayButton e o switch desenhavam com drawRoundedRect (5px/3px/2px):
    # a regra square os quer quadrados como o resto do sistema.
    assert "drawRoundedRect(rect, 5, 5)" not in widgets
    assert "drawRoundedRect(track, radius, radius)" not in widgets
    assert "painter.drawRect(rect)" in widgets
    assert "painter.drawRect(track)" in widgets


def test_glifos_do_desktop_sem_raio():
    icons = _read(ICONS_PY)
    # As barras de pause/next/previous usavam _rounded 1.2/1.4; o helper
    # agora desenha quadrado como a barra pause do PlayButton.
    assert "painter.drawRect(rect)" in icons
    assert "drawRoundedRect" not in icons


def test_paleta_desktop_sincronizada_com_github_dark_da_tui():
    """Núcleo da paleta do desktop = github-dark da TUI (cópia travada).

    O desktop não importa a TUI em runtime (PySide6 é extra opcional e a
    TUI, dep-base): as constantes são lidas do fonte via AST e comparadas
    com CUSTOM_THEMES. SUBTLE ↔ text-muted é o par do contrato; MUTED e
    os derivados (*_BG, ACCENT_SOFT...) ficam fora de propósito.
    """
    tui = CUSTOM_THEMES["github-dark"]
    constantes: dict[str, str] = {}
    for node in ast.parse(_read(THEME_PY)).body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        alvo = node.targets[0]
        if (
            isinstance(alvo, ast.Name)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            constantes[alvo.id] = node.value.value
    esperado = {
        "WINDOW": tui.background,
        "SURFACE": tui.surface,
        "SURFACE_ALT": tui.panel,
        "ELEVATED": tui.secondary,
        "INK": tui.foreground,
        "SUBTLE": tui.variables["text-muted"],
        "ACCENT": tui.primary,
        "ACCENT_ALT": tui.accent,
        "SUCCESS": tui.success,
        "WARNING": tui.warning,
        "DANGER": tui.error,
    }
    for nome, valor in esperado.items():
        assert constantes.get(nome, "").lower() == (valor or "").lower(), (
            f"{nome} do desktop divergiu do github-dark da TUI: "
            f"{constantes.get(nome)!r} != {valor!r}"
        )
