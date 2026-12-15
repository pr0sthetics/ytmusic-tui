"""Tema do app desktop.

Identidade herdada do terminal (TUI): tema ``github-dark``, cantos retos,
fonte monoespaçada e azul como cor de destaque. O núcleo da paleta abaixo
(``WINDOW``/``SURFACE``/``SURFACE_ALT``, ``ELEVATED``/``RULE``, ``INK``/
``SUBTLE``, ``ACCENT``/``ACCENT_ALT``, ``SUCCESS``/``WARNING``/``DANGER``)
foi copiado literalmente de ``CUSTOM_THEMES["github-dark"]`` em
``ytmusic_tui.tui.themes`` — sem import em runtime — e essa cópia é travada
por ``tests/test_desktop_theme.py``. Os demais tons (``MUTED``, ``DISABLED``,
variantes ``ACCENT_*``, fundos ``*_BG``/``ACCENT_SOFT``, ``RULE_STRONG``,
``SELECTION``, ``SCROLLBAR*``) são derivados dessa família, sem equivalente
no tema da TUI; em particular, ``text-muted`` da TUI corresponde a
``SUBTLE`` aqui, não a ``MUTED``.
"""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

__all__ = ["apply", "build_stylesheet"]

# Fundo e camadas (do mais profundo ao mais próximo) - github-dark do TUI.
WINDOW = "#0d1117"
SIDEBAR = "#161b22"
CANVAS = "#0d1117"
SURFACE = "#161b22"
SURFACE_ALT = "#21262d"
ELEVATED = "#30363d"
INPUT = "#0d1117"

# Texto.
INK = "#e6edf3"
MUTED = "#b1bac4"
SUBTLE = "#8b949e"
DISABLED = "#6e7681"

# Acento (primary do TUI) e bordas.
ACCENT = "#58a6ff"
ACCENT_HOVER = "#79c0ff"
ACCENT_PRESSED = "#388bfd"
ACCENT_SOFT = "#18273a"
ACCENT_SOFT_HOVER = "#1f3350"
ACCENT_LINE = "#1f4e8c"
ACCENT_ALT = "#bc8cff"
DANGER = "#f85149"
DANGER_BG = "#3a2428"
DANGER_LINE = "#8e2f33"

RULE = "#30363d"
RULE_SOFT = "#21262d"
RULE_STRONG = "#484f58"

SELECTION = "#1f3a5f"

# Dimensões.
PLAYER_HEIGHT = 80
SIDEBAR_WIDTH = 184

# Aliases de compatibilidade (nomes usados por widgets/páginas).
BACKGROUND = WINDOW
BG = WINDOW
BG_ELEVATED = ELEVATED
PANEL = SURFACE_ALT
CARD = SURFACE
BORDER = RULE
TEXT = INK
FG = INK
FG_MUTED = MUTED
FAINT = SUBTLE
MUTED_DIM = SUBTLE
ACCENT_TEXT = "#0d1117"
SUCCESS = "#3fb950"
SUCCESS_BG = "#1d3429"
WARNING = "#d29922"
WARNING_BG = "#342f22"
SCROLLBAR = "#484f58"
SCROLLBAR_HOVER = "#6e7681"

# Fontes monoespaçadas, na ordem de preferência (a primeira instalada vence).
MONO_FONTS = ("Cascadia Mono", "Consolas", "JetBrains Mono", "DejaVu Sans Mono", "Courier New")
UI_FONT = "Consolas"


def _resolve_font() -> str:
    """Escolhe a primeira fonte mono instalada; sem QApplication, devolve o padrão."""
    if QGuiApplication.instance() is None:
        return UI_FONT
    installed = set(QFontDatabase.families())
    for family in MONO_FONTS:
        if family in installed:
            return family
    return UI_FONT


def apply(app: QApplication) -> None:
    """Aplica a paleta e a folha de estilos global no aplicativo."""
    app.setStyle("Fusion")
    app.setFont(QFont(_resolve_font(), 10))

    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(WINDOW))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(INK))
    palette.setColor(QPalette.ColorRole.Base, QColor(INPUT))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(SURFACE))
    palette.setColor(QPalette.ColorRole.Text, QColor(INK))
    palette.setColor(QPalette.ColorRole.Button, QColor(SURFACE_ALT))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(INK))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(ELEVATED))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(INK))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(ACCENT))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(ACCENT_TEXT))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(SUBTLE))
    palette.setColor(QPalette.ColorRole.Mid, QColor(RULE))
    palette.setColor(QPalette.ColorRole.Dark, QColor(WINDOW))
    palette.setColor(QPalette.ColorRole.Light, QColor(ELEVATED))
    palette.setColor(QPalette.ColorRole.Link, QColor(ACCENT))
    palette.setColor(QPalette.ColorRole.BrightText, QColor("#ffffff"))

    disabled_text = QColor(DISABLED)
    for role in (
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
        QPalette.ColorRole.WindowText,
    ):
        palette.setColor(QPalette.ColorGroup.Disabled, role, disabled_text)

    app.setPalette(palette)
    app.setStyleSheet(build_stylesheet())


def build_stylesheet() -> str:
    """QSS global: hierarquia tipográfica, superfícies e estados de interação."""
    font = _resolve_font()
    return f"""
QWidget {{
    background-color: {WINDOW};
    color: {INK};
    font-family: "{font}";
    font-size: 10pt;
    outline: none;
}}

/* Rótulos nunca pintam fundo próprio: herdam o do cartão onde estão. */
QLabel {{
    background-color: transparent;
}}

/* Contêineres dentro de cartões também herdam o fundo do cartão. */
QFrame#SettingsCard .QWidget,
QFrame#DownloadRow .QWidget,
QFrame#SurfaceCard .QWidget,
QFrame#EmptyState .QWidget,
QFrame#SidebarFooter .QWidget,
QFrame#Toast .QWidget,
QFrame#SpotlightCard .QWidget,
QWidget#HeroBanner .QWidget,
QFrame#MediaCard .QWidget {{
    background-color: transparent;
}}

QMainWindow {{
    background-color: {WINDOW};
}}

QFrame#Sidebar {{
    background-color: {SIDEBAR};
    border: none;
    border-right: 1px solid {RULE_SOFT};
}}

QWidget#SidebarBrand {{
    background-color: transparent;
}}

QLabel#BrandMark {{
    background-color: {ACCENT};
    color: {ACCENT_TEXT};
    border-radius: 0px;
    font-size: 11pt;
    font-weight: 800;
    padding: 0px;
}}

QLabel#BrandName {{
    background-color: transparent;
    color: {INK};
    font-size: 13pt;
    font-weight: 800;
}}

QLabel#BrandSub {{
    background-color: transparent;
    color: {SUBTLE};
    font-size: 8pt;
    font-weight: 600;
}}

QLabel#NavSectionLabel {{
    background-color: transparent;
    color: {SUBTLE};
    font-size: 8pt;
    font-weight: 700;
    padding: 10px 10px 6px 10px;
}}

QPushButton#NavButton,
QPushButton#SidebarLink {{
    background-color: transparent;
    color: {MUTED};
    border: none;
    border-radius: 0px;
    padding: 7px 10px;
    text-align: left;
    font-size: 10pt;
    font-weight: 600;
}}

QPushButton#NavButton:hover,
QPushButton#SidebarLink:hover {{
    background-color: {SURFACE};
    color: {INK};
}}

QPushButton#NavButton:checked {{
    background-color: {ACCENT};
    color: {ACCENT_TEXT};
    font-weight: 700;
    border: none;
}}

QPushButton#NavButton:checked:hover {{
    background-color: {ACCENT_HOVER};
}}

QLabel#SidebarSection {{
    background-color: transparent;
    color: {SUBTLE};
    font-size: 8pt;
    font-weight: 700;
    padding: 14px 10px 6px 10px;
}}

QLabel#SidebarMeta {{
    background-color: transparent;
    color: {MUTED};
    font-size: 9pt;
    padding: 4px 10px;
}}

QFrame#SidebarFooter {{
    background-color: {SURFACE};
    border: 1px solid {RULE};
    border-radius: 0px;
}}

QLabel#SidebarFooterTitle {{
    background-color: transparent;
    color: {INK};
    font-size: 9pt;
    font-weight: 700;
}}

QLabel#SidebarFooterMeta {{
    background-color: transparent;
    color: {SUBTLE};
    font-size: 8pt;
}}

/* --- Navegação e página inicial --- */
QFrame#TopBar, QWidget#MainColumn {{
    background-color: {CANVAS};
}}

QFrame#TopSearch {{
    background-color: {INPUT};
    border: 1px solid {RULE};
    border-radius: 0px;
}}

QLineEdit#TopSearchInput {{
    background-color: transparent;
    border: none;
    padding: 0;
    selection-background-color: {ACCENT};
    selection-color: {ACCENT_TEXT};
}}

QLabel#SearchShortcut {{
    background-color: {SURFACE_ALT};
    color: {MUTED};
    border: 1px solid {RULE};
    border-radius: 0px;
    padding: 2px 5px;
    font-size: 8pt;
}}

QPushButton#GhostIcon {{
    background-color: transparent;
    border: none;
    border-radius: 0px;
}}

QPushButton#GhostIcon:hover, QPushButton#GhostIcon:focus {{
    background-color: {SURFACE_ALT};
}}

QPushButton#GhostIcon:disabled {{
    background-color: transparent;
}}

QWidget#SearchSuggestionChips {{
    background-color: transparent;
}}

QFrame#SearchSuggestions {{
    background-color: {SURFACE};
    border: 1px solid {RULE};
    border-radius: 0px;
}}

/* --- Área de conteúdo / páginas --- */
QScrollArea#PageScroll {{
    background-color: {CANVAS};
    border: none;
}}

QScrollArea#PageScroll > QWidget > QWidget {{
    background-color: {CANVAS};
}}

QWidget#PageRoot {{
    background-color: {CANVAS};
}}

QWidget#HeroBanner {{
    background-color: {SURFACE};
    border: 1px solid {ACCENT_LINE};
    border-radius: 0px;
}}

QLabel#HeroEyebrow {{
    background-color: transparent;
    color: {ACCENT};
    font-size: 8pt;
    font-weight: 700;
}}

QLabel#PageKicker {{
    background-color: transparent;
    color: {ACCENT};
    font-size: 8pt;
    font-weight: 700;
}}

QLabel#PageTitle,
QLabel#HeroTitle {{
    background-color: transparent;
    color: {INK};
    font-size: 30pt;
    font-weight: 800;
}}

QLabel#PageSubtitle,
QLabel#HeroSubtitle {{
    background-color: transparent;
    color: {MUTED};
    font-size: 10.5pt;
}}

QLabel#SectionTitle {{
    background-color: transparent;
    color: {ACCENT};
    font-size: 16pt;
    font-weight: 700;
}}

QLabel#SectionHint {{
    background-color: transparent;
    color: {SUBTLE};
    font-size: 9.5pt;
    font-weight: 500;
    padding-top: 7px;
}}

QLabel#SectionSubtitle {{
    background-color: transparent;
    color: {SUBTLE};
    font-size: 9pt;
}}

QLabel#FieldLabel {{
    background-color: transparent;
    color: {MUTED};
    font-size: 9pt;
    font-weight: 600;
    padding-top: 4px;
}}

QLabel#MetaLabel {{
    background-color: transparent;
    color: {SUBTLE};
    font-size: 9pt;
}}

QLabel#StatusLabel {{
    background-color: transparent;
    color: {MUTED};
    font-size: 9pt;
    padding: 2px 2px;
}}

QLabel#ErrorLabel {{
    background-color: {DANGER_BG};
    color: {DANGER};
    border: 1px solid {DANGER_LINE};
    border-radius: 0px;
    padding: 10px 14px;
    font-size: 9pt;
}}

/* --- Botões --- */
QPushButton#PrimaryButton {{
    background-color: {ACCENT};
    color: {ACCENT_TEXT};
    border: none;
    border-radius: 0px;
    padding: 10px 20px;
    font-size: 10pt;
    font-weight: 700;
}}

QPushButton#PrimaryButton:hover {{
    background-color: {ACCENT_HOVER};
}}

QPushButton#PrimaryButton:pressed {{
    background-color: {ACCENT_PRESSED};
}}

QPushButton#PrimaryButton:disabled {{
    background-color: {ACCENT_SOFT};
    color: {DISABLED};
}}

QPushButton#GhostButton {{
    background-color: transparent;
    color: {MUTED};
    border: 1px solid {RULE};
    border-radius: 0px;
    padding: 9px 16px;
    font-size: 9.5pt;
    font-weight: 600;
}}

QPushButton#GhostButton:hover {{
    background-color: {SURFACE_ALT};
    border-color: {RULE_STRONG};
    color: {INK};
}}

QPushButton#GhostButton:pressed {{
    background-color: {ELEVATED};
}}

QPushButton#GhostButton:disabled {{
    color: {DISABLED};
    border-color: {RULE_SOFT};
}}

QPushButton#DangerButton {{
    background-color: transparent;
    color: {DANGER};
    border: 1px solid {DANGER_LINE};
    border-radius: 0px;
    padding: 9px 16px;
    font-size: 9.5pt;
    font-weight: 600;
}}

QPushButton#DangerButton:hover {{
    background-color: {DANGER_BG};
}}

/* --- Campos --- */
QLineEdit#SearchInput,
QLineEdit#SettingsInput {{
    background-color: {INPUT};
    color: {INK};
    border: 1px solid {RULE};
    border-radius: 0px;
    padding: 11px 14px;
    selection-background-color: {SELECTION};
    font-size: 10pt;
}}

QLineEdit#SearchInput:focus,
QLineEdit#SettingsInput:focus {{
    border: 1px solid {ACCENT};
    background-color: {INPUT};
}}

QLineEdit#SearchInput:hover,
QLineEdit#SettingsInput:hover {{
    border-color: {RULE_STRONG};
}}

QLineEdit#SearchInput:disabled,
QLineEdit#SettingsInput:disabled {{
    color: {DISABLED};
    background-color: {SURFACE};
}}

QComboBox#SettingsCombo {{
    background-color: {INPUT};
    color: {INK};
    border: 1px solid {RULE};
    border-radius: 0px;
    padding: 9px 12px;
    min-width: 160px;
}}

QComboBox#SettingsCombo:hover {{
    border-color: {RULE_STRONG};
}}

QComboBox#SettingsCombo:focus {{
    border: 1px solid {ACCENT};
}}

QComboBox#SettingsCombo::drop-down {{
    border: none;
    width: 28px;
}}

QComboBox#SettingsCombo QAbstractItemView {{
    background-color: {ELEVATED};
    color: {INK};
    border: 1px solid {RULE};
    selection-background-color: {ACCENT_SOFT};
    selection-color: {INK};
    outline: none;
    padding: 4px;
}}

/* --- Cards de mídia --- */
QFrame#MediaCard {{
    background-color: {SURFACE};
    border: 1px solid {RULE_SOFT};
    border-radius: 0px;
}}

QFrame#MediaCard:hover {{
    background-color: {SURFACE_ALT};
    border: 1px solid {RULE_STRONG};
}}

QLabel#CardArt {{
    background-color: {SURFACE_ALT};
    border: none;
    border-radius: 0px;
}}

QLabel#CardTitle {{
    background-color: transparent;
    color: {INK};
    font-size: 10pt;
    font-weight: 700;
}}

QLabel#CardMeta {{
    background-color: transparent;
    color: {SUBTLE};
    font-size: 8.5pt;
}}

QLabel#CardBadge {{
    background-color: {SURFACE_ALT};
    color: {MUTED};
    border: 1px solid {RULE};
    border-radius: 0px;
    padding: 3px 8px;
    font-size: 7.5pt;
    font-weight: 700;
}}

/* --- Lista de faixas --- */
QFrame#TrackRow {{
    background-color: transparent;
    border: none;
    border-bottom: 1px solid {RULE_SOFT};
    border-radius: 0px;
}}

QFrame#TrackRow:hover {{
    background-color: {SURFACE};
    border-bottom: 1px solid transparent;
}}

QFrame#TrackRow[playing="true"] {{
    background-color: {ACCENT_SOFT};
    border: 1px solid {ACCENT_LINE};
}}

QLabel#TrackIndex {{
    background-color: transparent;
    color: {SUBTLE};
    font-size: 9pt;
    font-weight: 600;
}}

QLabel#TrackTitle {{
    background-color: transparent;
    color: {INK};
    font-size: 10pt;
    font-weight: 600;
}}

QLabel#TrackMeta {{
    background-color: transparent;
    color: {SUBTLE};
    font-size: 9pt;
}}

QLabel#TrackDuration {{
    background-color: transparent;
    color: {MUTED};
    font-size: 9pt;
    font-weight: 500;
}}

QPushButton#TrackAction {{
    background-color: transparent;
    color: {MUTED};
    border: 1px solid transparent;
    border-radius: 0px;
    padding: 6px 10px;
    font-size: 8.5pt;
    font-weight: 600;
}}

QPushButton#TrackAction:hover {{
    background-color: {ELEVATED};
    border-color: {RULE};
    color: {INK};
}}

/* --- Estado vazio / pills / cartões de configuração --- */
QFrame#EmptyState {{
    background-color: {SURFACE};
    border: 1px solid {RULE};
    border-radius: 0px;
}}

QFrame#EmptyStateIconWrap {{
    background-color: {ELEVATED};
    border: 1px solid {RULE};
    border-radius: 0px;
}}

QLabel#EmptyStateIcon {{
    background-color: transparent;
    border: none;
    font-size: 18pt;
}}

QLabel#EmptyStateTitle {{
    background-color: transparent;
    color: {INK};
    font-size: 14pt;
    font-weight: 700;
}}

QLabel#EmptyStateBody {{
    background-color: transparent;
    color: {MUTED};
    font-size: 9.5pt;
}}

QPushButton#Chip {{
    background-color: {ELEVATED};
    color: {MUTED};
    border: 1px solid {RULE};
    border-radius: 0px;
    padding: 5px 14px;
    font-size: 9pt;
    font-weight: 600;
}}

QPushButton#Chip:hover {{
    background-color: {ELEVATED};
    color: {INK};
    border-color: {RULE_STRONG};
}}

QLabel#Pill {{
    background-color: {SURFACE_ALT};
    color: {MUTED};
    border: 1px solid {RULE};
    border-radius: 0px;
    padding: 5px 12px;
    font-size: 8pt;
    font-weight: 700;
}}

QLabel#Pill[accent="true"] {{
    background-color: {ACCENT_SOFT};
    color: {ACCENT};
    border: 1px solid {ACCENT_LINE};
}}

QLabel#Pill[muted="true"] {{
    background-color: {SURFACE};
    color: {SUBTLE};
}}

QFrame#SettingsCard,
QFrame#DownloadRow,
QFrame#SurfaceCard {{
    background-color: {SURFACE};
    border: 1px solid {RULE};
    border-radius: 0px;
}}

QLabel#DownloadTitle {{
    background-color: transparent;
    color: {INK};
    font-size: 10pt;
    font-weight: 700;
}}

QLabel#DownloadMeta {{
    background-color: transparent;
    color: {SUBTLE};
    font-size: 8.5pt;
}}

QProgressBar#DownloadProgress {{
    background-color: {INPUT};
    border: 1px solid {RULE_SOFT};
    border-radius: 0px;
    min-height: 8px;
    max-height: 8px;
    text-align: center;
}}

QProgressBar#DownloadProgress::chunk {{
    background-color: {ACCENT};
    border-radius: 0px;
}}

/* --- Barra do player --- */
QFrame#PlayerBar {{
    background-color: {SIDEBAR};
    border: none;
    border-top: 1px solid {RULE};
}}

QFrame#PlayerBar QWidget {{
    background-color: transparent;
}}

QLabel#NowPlayingArt {{
    background-color: {SURFACE_ALT};
    border: 1px solid {RULE};
    border-radius: 0px;
}}

QLabel#NowPlayingTitle {{
    background-color: transparent;
    color: {INK};
    font-size: 10.5pt;
    font-weight: 700;
}}

QLabel#NowPlayingMeta {{
    background-color: transparent;
    color: {MUTED};
    font-size: 8.5pt;
}}

QLabel#TimeLabel {{
    background-color: transparent;
    color: {SUBTLE};
    font-size: 8pt;
    font-weight: 600;
}}

QPushButton#PlayButton {{
    background-color: {ACCENT};
    color: {ACCENT_TEXT};
    border: none;
    border-radius: 0px;
    font-size: 14pt;
    font-weight: 700;
    padding: 0px;
}}

QPushButton#PlayButton:hover {{
    background-color: {ACCENT_HOVER};
}}

QPushButton#PlayButton:pressed {{
    background-color: {ACCENT_PRESSED};
}}

QPushButton#IconButton {{
    background-color: transparent;
    color: {MUTED};
    border: none;
    border-radius: 0px;
    font-size: 10pt;
    font-weight: 700;
}}

QPushButton#IconButton:hover {{
    background-color: {SURFACE_ALT};
    color: {INK};
}}

QPushButton#IconButton:pressed {{
    background-color: {ELEVATED};
}}

QPushButton#IconButton:checked {{
    background-color: {ACCENT_SOFT};
    color: {ACCENT};
    border: 1px solid {ACCENT_LINE};
}}

QPushButton#VolumeButton {{
    background-color: transparent;
    color: {MUTED};
    border: none;
    border-radius: 0px;
    font-size: 10pt;
    font-weight: 700;
}}

QPushButton#VolumeButton:hover {{
    background-color: {SURFACE_ALT};
    color: {INK};
}}

/* --- Sliders --- */
QSlider#SeekSlider::groove:horizontal {{
    border: none;
    height: 5px;
    background: {RULE_STRONG};
    border-radius: 0px;
}}

QSlider#SeekSlider::sub-page:horizontal {{
    background: {ACCENT};
    border-radius: 0px;
}}

QSlider#SeekSlider::add-page:horizontal {{
    background: {RULE_STRONG};
    border-radius: 0px;
}}

QSlider#SeekSlider::handle:horizontal {{
    background: {INK};
    width: 12px;
    height: 12px;
    margin: -4px 0;
    border-radius: 0px;
}}

QSlider#SeekSlider::handle:horizontal:hover {{
    background: {INK};
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 0px;
}}

QSlider#VolumeSlider::groove:horizontal {{
    border: none;
    height: 4px;
    background: {RULE_STRONG};
    border-radius: 0px;
}}

QSlider#VolumeSlider::sub-page:horizontal {{
    background: {MUTED};
    border-radius: 0px;
}}

QSlider#VolumeSlider::add-page:horizontal {{
    background: {RULE_STRONG};
    border-radius: 0px;
}}

QSlider#VolumeSlider::handle:horizontal {{
    background: {INK};
    width: 10px;
    height: 10px;
    margin: -3px 0;
    border-radius: 0px;
}}

QSlider#VolumeSlider::handle:horizontal:hover {{
    background: {INK};
}}


/* --- Objetos que não tinham regra --- */
QLabel#Muted {{
    background-color: transparent;
    color: {MUTED};
    font-size: 9.5pt;
}}

QLabel#Faint {{
    background-color: transparent;
    color: {SUBTLE};
    font-size: 9pt;
}}

QLabel#DetailSubtitle {{
    background-color: transparent;
    color: {MUTED};
    font-size: 11pt;
    font-weight: 600;
}}

QLabel#Badge {{
    background-color: {ACCENT_SOFT};
    color: {ACCENT};
    border: 1px solid {ACCENT_LINE};
    border-radius: 0px;
    padding: 2px 8px;
    font-size: 8pt;
    font-weight: 700;
}}

QFrame#Banner {{
    background-color: {WARNING_BG};
    border: 1px solid {WARNING};
    border-radius: 0px;
}}

QLabel#BannerText {{
    background-color: transparent;
    color: {WARNING};
    font-size: 9.5pt;
}}

QLabel#StatusOk {{
    background-color: {SUCCESS_BG};
    color: {SUCCESS};
    border: 1px solid {SUCCESS};
    border-radius: 0px;
    padding: 8px 12px;
    font-size: 9pt;
}}

QLabel#StatusBad {{
    background-color: {DANGER_BG};
    color: {DANGER};
    border: 1px solid {DANGER_LINE};
    border-radius: 0px;
    padding: 8px 12px;
    font-size: 9pt;
}}

QFrame#Toast {{
    background-color: {ELEVATED};
    border: 1px solid {ACCENT_LINE};
    border-left: 3px solid {ACCENT};
    border-radius: 0px;
}}

QLabel#ToastText {{
    background-color: transparent;
    color: {INK};
    font-size: 9.5pt;
}}

QFrame#TrackListHeader {{
    background-color: transparent;
    border: none;
    border-bottom: 1px solid {RULE};
}}

QFrame#TrackListHeader QLabel {{
    background-color: transparent;
    color: {SUBTLE};
    font-size: 8pt;
    font-weight: 700;
}}

QLabel#TrackListHeaderLabel {{
    background-color: transparent;
    color: {SUBTLE};
    font-size: 8pt;
    font-weight: 700;
}}

QFrame#SpotlightCard {{
    background-color: {SURFACE};
    border: 1px solid {ACCENT_LINE};
    border-radius: 0px;
}}

QFrame#PageHeader, QWidget#PageHeader, QWidget#ScrollBody, QWidget#ContentStack,
QWidget#Root, QFrame#TrackList, QWidget#TrackList {{
    background-color: transparent;
    border: none;
}}

QFrame#QueuePanel {{
    background-color: {SURFACE};
    border: none;
    border-left: 1px solid {RULE};
}}

QFrame#QueuePanel QScrollArea, QFrame#QueuePanel QScrollArea > QWidget > QWidget,
QWidget#QueueBody {{
    background-color: {SURFACE};
}}

QFrame#QueuePanel QPushButton#TrackAction {{
    font-size: 11pt;
    padding: 0px;
}}

QFrame#TrackRow[history="true"] QLabel#TrackTitle {{
    color: {SUBTLE};
}}

QFrame#QueuePanel QPushButton#TrackAction:disabled {{
    color: {RULE_STRONG};
}}

/* --- Scroll / menus / tooltips --- */
QScrollArea {{
    background-color: transparent;
    border: none;
}}

QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 4px 2px 4px 2px;
}}

QScrollBar::handle:vertical {{
    background: {SCROLLBAR};
    border-radius: 0px;
    min-height: 30px;
}}

QScrollBar::handle:vertical:hover {{
    background: {SCROLLBAR_HOVER};
}}

QScrollBar::add-line:vertical,
QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical,
QScrollBar::sub-page:vertical {{
    background: transparent;
    border: none;
    height: 0px;
}}

QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
    margin: 2px 4px 2px 4px;
}}

QScrollBar::handle:horizontal {{
    background: {SCROLLBAR};
    border-radius: 0px;
    min-width: 30px;
}}

QScrollBar::handle:horizontal:hover {{
    background: {SCROLLBAR_HOVER};
}}

QScrollBar::add-line:horizontal,
QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal,
QScrollBar::sub-page:horizontal {{
    background: transparent;
    border: none;
    width: 0px;
}}

QMenu {{
    background-color: {ELEVATED};
    color: {INK};
    border: 1px solid {RULE_STRONG};
    border-radius: 0px;
    padding: 6px;
}}

QMenu::item {{
    padding: 8px 14px;
    border-radius: 0px;
}}

QMenu::item:selected {{
    background-color: {SURFACE_ALT};
}}

QMenu::separator {{
    height: 1px;
    background: {RULE};
    margin: 5px 8px;
}}

QSplitter::handle {{
    background-color: transparent;
}}

QToolTip {{
    background-color: {ELEVATED};
    color: {INK};
    border: 1px solid {RULE_STRONG};
    border-radius: 0px;
    padding: 6px 10px;
}}
"""


# Compat: nome esperado por versões anteriores do app
STYLESHEET = build_stylesheet()
