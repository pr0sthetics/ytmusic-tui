"""Testes do catálogo de temas e da prévia da aba 🎨."""

import re
from pathlib import Path

from textual.theme import Theme

from ytmusic_tui.config import DEFAULT_THEME
from ytmusic_tui.tui.themes import (
    CUSTOM_THEMES,
    THEME_BY_KEY,
    THEME_CATALOG,
    register_custom_themes,
    render_theme_preview,
    resolve_theme,
    theme_definition,
    theme_label,
)


def test_catalogo_cobre_temas_variados_e_sem_duplicatas():
    """O catálogo inclui os temas pedidos e não repete chaves."""
    keys = [info.key for info in THEME_CATALOG]
    assert len(keys) == len(set(keys))
    assert len(keys) >= 20
    assert {
        "catppuccin-mocha",
        "nord",
        "monokai",
        "solarized-dark",
        "solarized-light",
    } <= set(keys)
    assert sum(info.custom for info in THEME_CATALOG) >= 6


def test_temas_personalizados_tem_cores_completas():
    """Temas do projeto declaram todas as cores que o CSS usa."""
    assert DEFAULT_THEME in CUSTOM_THEMES
    for key, theme in CUSTOM_THEMES.items():
        assert theme.name == key
        for field in (
            "primary",
            "secondary",
            "accent",
            "foreground",
            "background",
            "surface",
            "panel",
            "success",
            "warning",
            "error",
        ):
            assert getattr(theme, field), f"{key}.{field} vazio"
        assert theme.dark is not None


def _luminancia(hex_color: str) -> float:
    def channel(offset: int) -> float:
        srgb = int(hex_color[offset : offset + 2], 16) / 255
        return srgb / 12.92 if srgb <= 0.04045 else ((srgb + 0.055) / 1.055) ** 2.4

    return 0.2126 * channel(1) + 0.7152 * channel(3) + 0.0722 * channel(5)


def _contraste(a: str, b: str) -> float:
    l1, l2 = sorted((_luminancia(a), _luminancia(b)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


def test_temas_customizados_tem_contraste_minimo():
    """primary/success/warning/error/foreground >= 4.5 vs bg e surface.

    Regressão: oito pares estavam abaixo de 4.5 (gruvbox-light em
    primary/success/warning/error; kanagawa, everforest, nightfox e
    monokai-pro em error) — texto de status e de realce ilegível nos
    fundos do próprio tema. ``secondary``/``accent``/``panel`` ficam
    fora: no CSS são bordas/superfícies, não texto. Os temas embutidos
    do Textual também ficam fora (paleta do framework).
    """
    for key, theme in CUSTOM_THEMES.items():
        fg_colors = {
            field: getattr(theme, field)
            for field in ("primary", "success", "warning", "error", "foreground")
        }
        for var in ("text", "text-muted"):
            value = theme.variables.get(var) if theme.variables else None
            if value:
                fg_colors[var] = value
        for field, fg in fg_colors.items():
            for bg_field in ("background", "surface"):
                bg = getattr(theme, bg_field)
                ratio = _contraste(fg, bg)
                assert ratio >= 4.5, (
                    f"{key}.{field} {fg} vs {bg_field} {bg}: contraste {ratio:.2f} < 4.5"
                )


def test_catalogo_resolve_para_definicao_textual():
    """Toda entrada do catálogo existe como tema do Textual."""
    for info in THEME_CATALOG:
        theme = theme_definition(info.key)
        assert theme is not None
        assert theme.name == info.key
        assert theme.dark == info.dark
        assert info.custom == (info.key in CUSTOM_THEMES)


def test_resolve_theme_cai_no_padrao_para_nome_desconhecido():
    assert resolve_theme(None) == DEFAULT_THEME
    assert resolve_theme("") == DEFAULT_THEME
    assert resolve_theme("  ") == DEFAULT_THEME
    assert resolve_theme("nao-existe") == DEFAULT_THEME
    # Embutido fora da galeria também cai no padrão: todo tema aplicado
    # precisa aparecer na lista (com ✓) para a aba não "pular" de tema.
    assert resolve_theme("ansi-dark") == DEFAULT_THEME
    assert resolve_theme("nord") == "nord"
    assert resolve_theme("  catppuccin-mocha  ") == "catppuccin-mocha"


def test_register_custom_themes_registra_todos():
    class FakeApp:
        def __init__(self) -> None:
            self.themes: list[str] = []

        def register_theme(self, theme: Theme) -> None:
            self.themes.append(theme.name)

    app = FakeApp()
    register_custom_themes(app)  # type: ignore[arg-type]
    assert set(app.themes) == set(CUSTOM_THEMES)


def test_theme_label_mostra_amostras_e_marcador_do_ativo():
    info = THEME_BY_KEY["nord"]
    label = theme_label(info)
    assert "Nord" in label
    assert "🌙" in label
    assert label.count("●") == 3
    assert "✓" not in label
    assert "✓" in theme_label(info, active=True)

    light = THEME_BY_KEY["solarized-light"]
    assert "☀︎" in theme_label(light)

    # Sem VS16 (U+FE0F): o Textual conta glifos emoji como largura 2, mas
    # emuladores como o VTE os desenham com largura 1 (apresentação de
    # texto). A divergência desloca textos seguintes na mesma linha física.
    for item in THEME_CATALOG:
        assert "\ufe0f" not in theme_label(item)


def test_preview_de_cada_tema_renderiza_nome_e_descricao():
    for info in THEME_CATALOG:
        preview = render_theme_preview(info)
        assert info.label in preview.plain
        assert info.description in preview.plain
        assert "Título da faixa" in preview.plain
        assert "Salvar" in preview.plain
        # Sem glifos geométricos na amostra: Rich e emuladores (VTE)
        # divergem na largura deles e as linhas nascem deslocadas.
        assert "▶" not in preview.plain
        assert "▰" not in preview.plain and "▱" not in preview.plain
        # Sem VS16 (U+FE0F), pela mesma razão do theme_label acima.
        assert "\ufe0f" not in preview.plain


def test_preview_muted_difere_do_foreground():
    """Textos secundários da prévia são esmaecidos, não o foreground cheio.

    Regressão: ``with_alpha(0.65).hex6`` descartava o alfa, então a prévia
    pintava descrição, "Artista · Álbum" e tempos com a cor integral.
    """
    info = THEME_BY_KEY["github-dark"]
    theme = theme_definition(info.key)
    assert theme is not None
    colors = theme.to_color_system()
    assert colors.foreground is not None and colors.background is not None
    expected = "#{:02X}{:02X}{:02X}".format(
        *(
            round(f * 0.65 + b * 0.35)
            for f, b in zip(colors.foreground.rgb, colors.background.rgb, strict=True)
        )
    )
    assert expected != colors.foreground.hex6

    preview = render_theme_preview(info)
    styles = {preview.plain[span.start : span.end]: span.style for span in preview.spans}
    assert styles["Artista · Álbum"] == expected
    assert styles["  2:31 / 4:12"] == expected
    assert styles["Artista · Álbum"] != colors.foreground.hex6


def test_app_tcss_nao_fixa_cores_do_tema():
    """A interface inteira precisa seguir o tema ativo (regressão do T18)."""
    css = (
        Path(__file__).resolve().parents[1] / "src" / "ytmusic_tui" / "tui" / "app.tcss"
    ).read_text(encoding="utf-8")
    for variable in (
        "background",
        "surface",
        "primary",
        "secondary",
        "text",
        "text-muted",
        "error",
        "success",
        "warning",
    ):
        assert f"${variable}:" not in css, f"app.tcss fixa ${variable}"


def test_app_tcss_aba_focada_usa_par_block_cursor():
    """Aba ativa com ``Tabs`` focado não pode ficar fg == bg (contraste 1.00).

    Regressão: sem uma regra focada com o par ``$block-cursor-*``, o
    ``color: $primary`` de ``Tabs Tab.-active`` vencia sobre o fundo focado
    ``$primary`` do Textual e o rótulo da aba sumia. A busca é tolerante a
    espaços/quebras de linha e a declarações repartidas entre regras
    focadas, sem depender do texto integral de nenhuma regra.
    """
    css = (
        Path(__file__).resolve().parents[1] / "src" / "ytmusic_tui" / "tui" / "app.tcss"
    ).read_text(encoding="utf-8")
    # Sem comentários: eles citam os tokens e dariam falso positivo.
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    rules = re.findall(r"([^{}]+)\{([^{}]*)\}", css, flags=re.DOTALL)

    def token(body: str, prop: str) -> str | None:
        match = re.search(rf"(?<![-\w]){prop}\s*:\s*\$([a-z0-9-]+)", body)
        return match.group(1) if match else None

    def is_focused_active(selector: str) -> bool:
        normalized = " ".join(selector.split())
        return bool(
            re.search(r"Tabs\s*:\s*focus\b", normalized)
            and re.search(r"\bTab\s*\.-active\b", normalized)
        )

    focused = " ".join(
        " ".join(body.split()) for selector, body in rules if is_focused_active(selector)
    )
    assert focused, "app.tcss sem regra Tabs:focus ... Tab.-active"
    assert token(focused, "color") == "block-cursor-foreground", (
        "aba focada sem color: $block-cursor-foreground"
    )
    assert token(focused, r"background(?:-color)?") == "block-cursor-background", (
        "aba focada sem background: $block-cursor-background"
    )
    # O par focado nunca pode ser o mesmo token (fg == bg = invisível).
    assert token(focused, "color") != token(focused, r"background(?:-color)?")

    # A regra geral da aba ativa também não pode declarar fg e bg iguais:
    # se ela ganhasse um background igual ao color, recolocaria o defeito
    # caso a regra focada fosse removida ou alterada.
    for selector, body in rules:
        normalized = " ".join(selector.split())
        if "Tab.-active" not in normalized or ":focus" in normalized:
            continue
        body = " ".join(body.split())
        fg, bg = token(body, "color"), token(body, r"background(?:-color)?")
        if fg is not None and bg is not None:
            assert fg != bg, f"{normalized} declara fg == bg (${fg})"
