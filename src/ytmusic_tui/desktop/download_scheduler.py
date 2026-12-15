"""Agendador da fila de downloads do app desktop.

Na TUI cada download roda dentro de um worker do Textual, que faz
``await download_manager.download(task)``. A interface Qt não tem esses
workers: sem um agendador, ``queue_download`` só empilhava tarefas em
``PENDING`` e nada saía do lugar.

Aqui a fila é bombeada na cadência de ``download_concurrent``: cada tarefa
ganha uma thread própria com seu event loop (é o que ``download()`` exige) e,
ao terminar, libera a vaga. A página de downloads continua só observando o
estado do gerenciador — nenhuma mudança de contrato no pacote ``download``.
"""

from __future__ import annotations

import asyncio
import logging
import threading

from PySide6.QtCore import QObject, QTimer, Signal

from ytmusic_tui.config import settings
from ytmusic_tui.download import download_manager
from ytmusic_tui.download.task import DownloadStatus, DownloadTask

__all__ = ["DownloadScheduler"]

logger = logging.getLogger("ytmusic_tui.desktop.downloads")


class DownloadScheduler(QObject):
    """Inicia as tarefas ``PENDING`` respeitando o limite de simultâneas."""

    message = Signal(str)
    finished = Signal()

    def __init__(self, parent: QObject | None = None, interval_ms: int = 500) -> None:
        super().__init__(parent)
        self._running: set[str] = set()
        self._lock = threading.Lock()
        self._timer = QTimer(self)
        self._timer.setInterval(interval_ms)
        self._timer.timeout.connect(self.pump)

    # ------------------------------------------------------------------ API
    def start(self) -> None:
        """Liga o bombeamento e já tenta iniciar o que está na fila."""
        self._timer.start()
        self.pump()

    def stop(self) -> None:
        """Para de aceitar tarefas novas (as em voo seguem até o fim)."""
        self._timer.stop()

    def pump(self) -> None:
        """Enche as vagas livres com as próximas tarefas pendentes."""
        try:
            active = len(download_manager.get_active_downloads())
            queue = download_manager.get_queue()
        except Exception:  # noqa: BLE001 - agendador nunca derruba a UI
            logger.warning("fila de downloads indisponível", exc_info=True)
            return

        limit = max(1, int(settings.download_concurrent))
        for task in queue:
            if active >= limit:
                break
            if task.status != DownloadStatus.PENDING:
                continue
            if not self._claim(task.id):
                continue
            self._launch(task)
            active += 1

    # ------------------------------------------------------------- internos
    def _claim(self, task_id: str) -> bool:
        """Reserva a tarefa para esta rodada (evita disparo duplo)."""
        with self._lock:
            if task_id in self._running:
                return False
            self._running.add(task_id)
            return True

    def _release(self, task_id: str) -> None:
        with self._lock:
            self._running.discard(task_id)

    def kick(self) -> None:
        """Compatibilidade: força uma rodada imediata."""
        self.pump()

    def _launch(self, task: DownloadTask) -> None:
        """Roda ``download()`` numa thread com event loop próprio."""

        def work() -> None:
            try:
                asyncio.run(download_manager.download(task))
            except Exception:  # noqa: BLE001 - a tarefa já registra o estado
                logger.exception("download %s falhou no worker", task.id)
                self.message.emit(f"Falha no download: {task.title}")
            finally:
                self._release(task.id)
                self.finished.emit()
                self.pump()

        thread = threading.Thread(
            target=work,
            name=f"download-{task.id[:8]}",
            daemon=True,
        )
        thread.start()
