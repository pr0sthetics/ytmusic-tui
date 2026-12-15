"""Downloads (yt-dlp) com progresso em tempo real."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ytmusic_tui.config import settings
from ytmusic_tui.deps_status import ffmpeg_available
from ytmusic_tui.desktop import theme
from ytmusic_tui.desktop.artwork import ArtworkLoader, CoverLabel
from ytmusic_tui.desktop.deps import install_ffmpeg
from ytmusic_tui.desktop.widgets import (
    ElidedLabel,
    EmptyState,
    IconButton,
    PageHeader,
    refresh_style,
    scroll_column,
)
from ytmusic_tui.desktop.workers import AsyncRunner
from ytmusic_tui.download import download_manager
from ytmusic_tui.download.task import TERMINAL_STATUSES, DownloadStatus, DownloadTask

__all__ = ["DownloadsPage"]

STATUS_LABELS = {
    DownloadStatus.PENDING: ("na fila", ""),
    DownloadStatus.RUNNING: ("baixando", "amber"),
    DownloadStatus.VALIDATING: ("validando", "amber"),
    DownloadStatus.COMPLETED: ("concluído", "ok"),
    DownloadStatus.FAILED: ("falhou", "bad"),
    DownloadStatus.CANCELLED: ("cancelado", "bad"),
    DownloadStatus.INTERRUPTED: ("interrompido", "bad"),
}

_ACTIVE = (
    DownloadStatus.PENDING,
    DownloadStatus.RUNNING,
    DownloadStatus.VALIDATING,
)
_RETRYABLE = (DownloadStatus.INTERRUPTED, DownloadStatus.FAILED)


class DownloadRow(QFrame):
    """Uma tarefa da fila, com capa, estado, progresso e ações."""

    retryRequested = Signal(object)
    cancelRequested = Signal(object)

    def __init__(
        self,
        loader: ArtworkLoader,
        task: DownloadTask,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("DownloadRow")
        self.setFixedHeight(78)
        self.task = task

        self._cover = CoverLabel(loader, 46, 8)
        self._title = ElidedLabel(task.title or task.video_id)
        self._title.setObjectName("TrackTitle")
        self._meta = ElidedLabel(task.artist or "—")
        self._meta.setObjectName("TrackMeta")
        texts = QVBoxLayout()
        texts.setContentsMargins(0, 0, 0, 0)
        texts.setSpacing(2)
        texts.addWidget(self._title)
        texts.addWidget(self._meta)

        self._status = QLabel("")
        self._status.setObjectName("Pill")
        self._status.setFixedWidth(92)
        self._status.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._progress = QProgressBar()
        self._progress.setObjectName("DownloadProgress")
        self._progress.setRange(0, 100)
        self._progress.setTextVisible(False)
        self._progress.setMinimumWidth(120)

        self._percent = QLabel("")
        self._percent.setObjectName("Faint")
        self._percent.setFixedWidth(42)
        self._percent.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self._speed = QLabel("")
        self._speed.setObjectName("Faint")
        self._speed.setFixedWidth(86)
        self._speed.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self._retry = IconButton(
            "refresh",
            color=theme.MUTED,
            size=15,
            box=30,
            tooltip="Tentar de novo",
        )
        self._retry.clicked.connect(lambda: self.retryRequested.emit(self.task))
        self._cancel = IconButton(
            "close",
            color=theme.MUTED,
            size=15,
            box=30,
            tooltip="Cancelar",
        )
        self._cancel.clicked.connect(lambda: self.cancelRequested.emit(self.task))

        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(2)
        actions.addWidget(self._retry)
        actions.addWidget(self._cancel)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(12)
        layout.addWidget(self._cover)
        layout.addLayout(texts, 3)
        layout.addWidget(self._status, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self._progress, 4)
        layout.addWidget(self._percent)
        layout.addWidget(self._speed)
        layout.addLayout(actions)

        self.update_task(task)

    def update_task(self, task: DownloadTask) -> None:
        """Sincroniza a linha com o estado atual da tarefa."""
        self.task = task
        self._cover.set_cover(task.thumbnail_url or "", task.title or task.video_id)

        label, state = STATUS_LABELS.get(task.status, (task.status.value, ""))
        self._status.setText(label)
        self._status.setProperty("state", state)
        refresh_style(self._status)

        progress = task.progress if isinstance(task.progress, (int, float)) else 0.0
        progress = max(0.0, min(100.0, float(progress)))
        if task.status == DownloadStatus.COMPLETED:
            progress = 100.0
        elif task.status == DownloadStatus.PENDING:
            progress = 0.0
        self._progress.setValue(int(progress))
        show_progress = (
            task.status not in TERMINAL_STATUSES or task.status == DownloadStatus.COMPLETED
        )
        self._progress.setVisible(show_progress)
        self._percent.setText(f"{progress:.0f}%" if progress > 0 else "")
        self._percent.setVisible(show_progress)

        if task.error and task.status in _RETRYABLE + (DownloadStatus.CANCELLED,):
            self._meta.setText(task.error)
            self._meta.setToolTip(task.error)
        else:
            self._meta.setText(task.artist or "—")
            self._meta.setToolTip("")

        self._speed.setText(task.speed or "")
        self._retry.setVisible(task.status in _RETRYABLE)
        self._cancel.setVisible(task.status in _ACTIVE)


class DownloadsPage(QWidget):
    """Fila de downloads com cancelamento, limpeza e aviso de dependência."""

    statusMessage = Signal(str)
    libraryChanged = Signal()

    def __init__(
        self,
        runner: AsyncRunner,
        loader: ArtworkLoader,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._runner = runner
        self._loader = loader
        self._completed_seen: set[str] = set()
        self._rows: dict[str, DownloadRow] = {}

        self._retry = QPushButton("Retomar falhas")
        self._retry.setObjectName("GhostButton")
        self._retry.setCursor(Qt.CursorShape.PointingHandCursor)
        self._retry.setToolTip("Refaz downloads interrompidos ou que falharam")
        self._retry.clicked.connect(self._retry_all)
        clear = QPushButton("Limpar concluídos")
        clear.setObjectName("GhostButton")
        clear.setCursor(Qt.CursorShape.PointingHandCursor)
        clear.clicked.connect(self._clear_completed)
        folder = QPushButton("Abrir pasta")
        folder.setObjectName("GhostButton")
        folder.setCursor(Qt.CursorShape.PointingHandCursor)
        folder.clicked.connect(self._open_folder)

        self._header = PageHeader("Downloads", "carregando…", eyebrow="OFFLINE")
        self._header.add_action(self._retry)
        self._header.add_action(clear)
        self._header.add_action(folder)

        self._scroll, _body, self._list_layout = scroll_column()
        self._empty = EmptyState(
            "Nenhum download na fila",
            "Escolha uma faixa ou um álbum na busca e use “Baixar”. "
            "O progresso aparece aqui em tempo real.",
            glyph="download",
        )
        self._list_layout.addWidget(self._empty)
        self._list_layout.addStretch(1)

        self._banner = QFrame()
        self._banner.setObjectName("Banner")
        banner_layout = QHBoxLayout(self._banner)
        banner_layout.setContentsMargins(14, 10, 12, 10)
        self._ffmpeg = QLabel("")
        self._ffmpeg.setObjectName("BannerText")
        self._ffmpeg.setWordWrap(True)
        self._install = QPushButton("Instalar ffmpeg")
        self._install.setObjectName("GhostButton")
        self._install.setCursor(Qt.CursorShape.PointingHandCursor)
        self._install.clicked.connect(self._install_ffmpeg)
        banner_layout.addWidget(self._ffmpeg, 1)
        banner_layout.addWidget(self._install)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(30, 22, 30, 14)
        outer.setSpacing(14)
        outer.addWidget(self._header)
        outer.addWidget(self._scroll, 1)
        outer.addWidget(self._banner)

        self._timer = QTimer(self)
        self._timer.setInterval(700)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()

        self._update_dependency_row()
        self.refresh()

    # ------------------------------------------------------------------ API
    def refresh(self) -> None:
        """Sincroniza as linhas com o estado do gerenciador."""
        tasks = download_manager.get_queue()
        seen: set[str] = set()
        finished_new: list[DownloadTask] = []
        active = 0
        completed = 0

        self._empty.setVisible(not tasks)
        for index, task in enumerate(tasks):
            seen.add(task.id)
            if task.status in _ACTIVE:
                active += 1
            if task.status == DownloadStatus.COMPLETED:
                completed += 1
                if task.id not in self._completed_seen:
                    self._completed_seen.add(task.id)
                    finished_new.append(task)

            row = self._rows.get(task.id)
            if row is None:
                row = DownloadRow(self._loader, task)
                row.retryRequested.connect(self._retry_task)
                row.cancelRequested.connect(self._cancel_task)
                self._rows[task.id] = row
                self._list_layout.insertWidget(index, row)
            row.update_task(task)

        for task_id in list(self._rows):
            if task_id in seen:
                continue
            row = self._rows.pop(task_id)
            row.setParent(None)
            row.deleteLater()

        self._header.set_subtitle(
            f"{len(tasks)} na fila · {active} em andamento · {completed} concluídos"
        )
        self._retry.setEnabled(any(task.status in _RETRYABLE for task in tasks))
        if finished_new:
            self.libraryChanged.emit()

    def mark_all_seen(self) -> None:
        """Evita que downloads anteriores disparem atualização de biblioteca."""
        for task in download_manager.get_queue():
            if task.status in TERMINAL_STATUSES:
                self._completed_seen.add(task.id)

    # ------------------------------------------------------------- internos
    def _retry_all(self) -> None:
        retried = 0
        for task in list(download_manager.get_queue()):
            if task.status == DownloadStatus.INTERRUPTED:
                if download_manager.retry_interrupted(task.id) is not None:
                    retried += 1
            elif (
                task.status == DownloadStatus.FAILED
                and download_manager.retry_failed(task.id) is not None
            ):
                retried += 1
        if retried:
            self.statusMessage.emit(f"{retried} download(s) reagendado(s)")
            self.refresh()
        else:
            self.statusMessage.emit("nenhum download interrompido ou com falha na fila")

    def _retry_task(self, task: DownloadTask) -> None:
        if task.status == DownloadStatus.INTERRUPTED:
            new_task = download_manager.retry_interrupted(task.id)
        elif task.status == DownloadStatus.FAILED:
            new_task = download_manager.retry_failed(task.id)
        else:
            new_task = None
        if new_task is not None:
            self.statusMessage.emit(f"“{task.title or task.video_id}” reagendado")
            self.refresh()

    def _cancel_task(self, task: DownloadTask) -> None:
        if download_manager.cancel_download(task.video_id):
            self.statusMessage.emit(f"“{task.title or task.video_id}” cancelado")
            self.refresh()

    def _clear_completed(self) -> None:
        download_manager.clear_completed()
        self.refresh()

    def _open_folder(self) -> None:
        directory = Path(settings.download_dir)
        try:
            directory.mkdir(parents=True, exist_ok=True)
            os.startfile(str(directory))  # type: ignore[attr-defined]
        except (OSError, AttributeError) as error:
            self.statusMessage.emit(f"não foi possível abrir {directory}: {error}")

    def _update_dependency_row(self) -> None:
        if ffmpeg_available():
            self._banner.setVisible(False)
            return
        self._ffmpeg.setText(
            "ffmpeg não encontrado: o yt-dlp precisa dele para converter e etiquetar o áudio."
        )
        self._install.setVisible(True)
        self._banner.setVisible(True)

    def _install_ffmpeg(self) -> None:
        self._install.setEnabled(False)
        self._ffmpeg.setText("instalando ffmpeg…")

        def progress(message: str) -> None:
            self.statusMessage.emit(message)

        def done(path: object) -> None:
            self._install.setEnabled(True)
            self.statusMessage.emit(f"ffmpeg instalado em {path}")
            self._update_dependency_row()

        def failed(message: str) -> None:
            self._install.setEnabled(True)
            self.statusMessage.emit(f"falha ao instalar o ffmpeg: {message}")
            self._update_dependency_row()

        self._runner.run(lambda: install_ffmpeg(progress), on_result=done, on_error=failed)
