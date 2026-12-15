"""Ajustes: reprodução, downloads, ambiente e sobre."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ytmusic_tui import __version__
from ytmusic_tui.config import settings
from ytmusic_tui.desktop.deps import find_ffmpeg
from ytmusic_tui.desktop.widgets import (
    PageHeader,
    ToggleSwitch,
    scroll_column,
)
from ytmusic_tui.desktop.workers import AsyncRunner
from ytmusic_tui.download import download_manager
from ytmusic_tui.errors import ConfigError

__all__ = ["SettingsPage"]

FORMATS = ("mp3", "opus", "m4a", "flac")
QUALITIES = ("low", "medium", "high", "best")
BITRATES = ("best", "320", "256", "192", "128")


class SettingsPage(QWidget):
    """Formulário de configuração persistida no ``config.toml`` do projeto."""

    statusMessage = Signal(str)
    volumeChanged = Signal(int)
    settingsChanged = Signal()

    def __init__(self, runner: AsyncRunner, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._runner = runner

        save = QPushButton("Salvar ajustes")
        save.setObjectName("PrimaryButton")
        save.setCursor(Qt.CursorShape.PointingHandCursor)
        save.clicked.connect(self.save)

        self._header = PageHeader(
            "Ajustes",
            f"configuração em {settings.config_dir / 'config.toml'}",
            eyebrow="PREFERÊNCIAS",
        )
        self._header.add_action(save)

        # ---------------------------------------------------- reprodução
        self._volume = QSlider(Qt.Orientation.Horizontal)
        self._volume.setObjectName("VolumeSlider")
        self._volume.setRange(0, 100)
        self._volume.setValue(settings.mpv_volume)
        self._volume.setFixedWidth(220)
        self._volume_label = QLabel(f"{settings.mpv_volume}%")
        self._volume_label.setObjectName("Faint")
        self._volume_label.setFixedWidth(40)
        self._volume.valueChanged.connect(lambda value: self._volume_label.setText(f"{value}%"))
        self._volume.valueChanged.connect(self.volumeChanged)
        volume_control = QWidget()
        volume_row = QHBoxLayout(volume_control)
        volume_row.setContentsMargins(0, 0, 0, 0)
        volume_row.setSpacing(8)
        volume_row.addWidget(self._volume)
        volume_row.addWidget(self._volume_label)

        self._quality = QComboBox()
        self._quality.setObjectName("SettingsCombo")
        self._quality.addItems(QUALITIES)
        self._quality.setCurrentText(settings.mpv_audio_quality)
        self._quality.setFixedWidth(150)

        playback_card, playback = self._card(
            "Reprodução",
            "Como o áudio é resolvido e tocado nesta máquina.",
        )
        playback.addWidget(
            self._row(
                "Volume inicial",
                "Aplicado ao abrir o app.",
                volume_control,
            )
        )
        playback.addWidget(
            self._row(
                "Qualidade do áudio",
                "O streaming do YouTube Music raramente passa de 256 kbps.",
                self._quality,
            )
        )

        # ------------------------------------------------------ downloads
        self._format = QComboBox()
        self._format.setObjectName("SettingsCombo")
        self._format.addItems(FORMATS)
        self._format.setCurrentText(settings.download_format)
        self._format.setFixedWidth(150)

        self._bitrate = QComboBox()
        self._bitrate.setObjectName("SettingsCombo")
        self._bitrate.addItems(BITRATES)
        self._bitrate.setCurrentText(settings.download_quality)
        self._bitrate.setFixedWidth(150)

        self._concurrent = QComboBox()
        self._concurrent.setObjectName("SettingsCombo")
        self._concurrent.addItems([str(value) for value in range(1, 11)])
        self._concurrent.setCurrentText(str(settings.download_concurrent))
        self._concurrent.setFixedWidth(90)

        self._embed = ToggleSwitch()
        self._embed.setChecked(bool(settings.embed_metadata))

        self._directory = QLineEdit(str(settings.download_dir))
        self._directory.setObjectName("SettingsInput")
        browse = QPushButton("Escolher…")
        browse.setObjectName("GhostButton")
        browse.setCursor(Qt.CursorShape.PointingHandCursor)
        browse.clicked.connect(self._choose_directory)
        directory_control = QWidget()
        directory_row = QHBoxLayout(directory_control)
        directory_row.setContentsMargins(0, 0, 0, 0)
        directory_row.setSpacing(8)
        directory_row.addWidget(self._directory, 1)
        directory_row.addWidget(browse)
        directory_control.setMinimumWidth(360)

        downloads_card, downloads = self._card(
            "Downloads",
            "O que o yt-dlp grava em disco e com quais padrões.",
        )
        downloads.addWidget(
            self._row("Pasta", "Onde os arquivos baixados ficam.", directory_control)
        )
        downloads.addWidget(
            self._row("Formato", "MP3 320 é conversão, não ganho de qualidade.", self._format)
        )
        downloads.addWidget(
            self._row("Qualidade (kbps)", "Limite de bitrate da conversão.", self._bitrate)
        )
        downloads.addWidget(
            self._row(
                "Downloads simultâneos",
                "Quantas faixas o app baixa ao mesmo tempo.",
                self._concurrent,
            )
        )
        downloads.addWidget(
            self._row(
                "Embutir capa e tags",
                "Grava capa, artista e álbum no arquivo final.",
                self._embed,
            )
        )

        # -------------------------------------------------- dependências
        self._deps = QLabel("")
        self._deps.setWordWrap(True)
        check = QPushButton("Verificar novamente")
        check.setObjectName("GhostButton")
        check.setCursor(Qt.CursorShape.PointingHandCursor)
        check.clicked.connect(self._refresh_dependencies)
        deps_control = QWidget()
        deps_row = QHBoxLayout(deps_control)
        deps_row.setContentsMargins(0, 0, 0, 0)
        deps_row.addWidget(self._deps, 1)
        deps_row.addWidget(check)

        environment_card, environment = self._card(
            "Ambiente",
            "Ferramentas externas usadas na busca, reprodução e conversão.",
        )
        environment.addWidget(deps_control)

        # -------------------------------------------------------- sobre
        about_card, about = self._card(
            "Sobre",
            f"ytmusic desktop · versão {__version__}",
        )
        disclaimer = QLabel(
            "Cliente não oficial de YouTube Music: busca anônima, reprodução e "
            "downloads sem conta. A biblioteca fica em SQLite, na sua máquina. "
            "Sem vínculo com YouTube ou Google."
        )
        disclaimer.setObjectName("Muted")
        disclaimer.setWordWrap(True)
        about.addWidget(disclaimer)

        self._scroll, _body, content = scroll_column()
        content.addWidget(playback_card)
        content.addWidget(downloads_card)
        content.addWidget(environment_card)
        content.addWidget(about_card)
        content.addStretch(1)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(30, 22, 30, 14)
        outer.setSpacing(16)
        outer.addWidget(self._header)
        outer.addWidget(self._scroll, 1)

        self._refresh_dependencies()

    # ------------------------------------------------------------------ API
    def save(self) -> None:
        """Grava os valores no TOML preservando o resto do arquivo."""
        directory = Path(self._directory.text().strip() or str(settings.download_dir))
        try:
            settings.update_and_save(
                mpv_volume=int(self._volume.value()),
                mpv_audio_quality=self._quality.currentText(),
                download_format=self._format.currentText(),
                download_quality=self._bitrate.currentText(),
                download_dir=directory,
                download_concurrent=int(self._concurrent.currentText()),
                embed_metadata=bool(self._embed.isChecked()),
            )
        except (ConfigError, OSError, KeyError) as error:
            self.statusMessage.emit(f"não foi possível salvar: {error}")
            return
        download_manager.set_concurrent(int(self._concurrent.currentText()))
        self.volumeChanged.emit(int(self._volume.value()))
        self.settingsChanged.emit()
        self._refresh_dependencies()
        self.statusMessage.emit(f"ajustes salvos em {settings.config_dir / 'config.toml'}")

    def refresh(self) -> None:
        """Resincroniza os controles com o arquivo de configuração atual."""
        self._volume.blockSignals(True)
        self._volume.setValue(settings.mpv_volume)
        self._volume.blockSignals(False)
        self._volume_label.setText(f"{settings.mpv_volume}%")
        self._quality.setCurrentText(settings.mpv_audio_quality)
        self._format.setCurrentText(settings.download_format)
        self._bitrate.setCurrentText(settings.download_quality)
        self._concurrent.setCurrentText(str(settings.download_concurrent))
        self._embed.setChecked(bool(settings.embed_metadata))
        self._directory.setText(str(settings.download_dir))
        self._refresh_dependencies()

    # ------------------------------------------------------------- internos
    def _card(self, title: str, description: str) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("SettingsCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(14)

        heading = QLabel(title)
        heading.setObjectName("SectionTitle")
        text = QLabel(description)
        text.setObjectName("Faint")
        text.setWordWrap(True)
        layout.addWidget(heading)
        layout.addWidget(text)
        layout.addSpacing(2)
        return card, layout

    def _row(self, label: str, description: str, control: QWidget) -> QWidget:
        """Linha de ajuste: rótulo e ajuda à esquerda, controle à direita."""
        title = QLabel(label)
        title.setObjectName("FieldLabel")
        helper = QLabel(description)
        helper.setObjectName("Faint")
        helper.setWordWrap(True)
        texts = QVBoxLayout()
        texts.setContentsMargins(0, 0, 0, 0)
        texts.setSpacing(2)
        texts.addWidget(title)
        texts.addWidget(helper)

        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 6, 0, 6)
        layout.setSpacing(24)
        layout.addLayout(texts, 1)
        layout.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
        return row

    def _choose_directory(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self,
            "Pasta de downloads",
            self._directory.text() or str(settings.download_dir),
        )
        if chosen:
            self._directory.setText(chosen)

    def _refresh_dependencies(self) -> None:
        ffmpeg = find_ffmpeg()
        if ffmpeg:
            self._deps.setObjectName("StatusOk")
            self._deps.setText(f"ffmpeg: {ffmpeg}")
        else:
            self._deps.setObjectName("StatusBad")
            self._deps.setText(
                "ffmpeg: ausente — necessário para converter o áudio (instale na página Downloads)."
            )
        self._deps.style().unpolish(self._deps)
        self._deps.style().polish(self._deps)
