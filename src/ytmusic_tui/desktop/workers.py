"""Execução de chamadas bloqueantes fora da thread da UI.

Busca, abertura de álbum, consultas ao SQLite e enfileiramento de downloads
rodam em um ``QThreadPool``; o resultado volta como sinal para a thread da UI.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

__all__ = ["AsyncRunner"]

logger = logging.getLogger("ytmusic_tui.desktop.workers")


class _Signals(QObject):
    """Sinais de uma tarefa (vive até o fim da execução)."""

    result = Signal(object)
    error = Signal(str)
    done = Signal()


class _Task(QRunnable):
    """Executa ``fn`` e publica o resultado (ou o erro legível)."""

    def __init__(self, fn: Callable[[], Any], signals: _Signals) -> None:
        super().__init__()
        self._fn = fn
        self._signals = signals

    def run(self) -> None:
        try:
            value = self._fn()
        except Exception as exc:  # noqa: BLE001 - a página mostra a mensagem
            logger.warning("tarefa falhou: %s", exc)
            self._emit(self._signals.error, str(exc) or type(exc).__name__)
        else:
            self._emit(self._signals.result, value)
        finally:
            self._emit(self._signals.done)

    @staticmethod
    def _emit(signal: Any, *args: Any) -> None:
        """Emite ignorando o caso da janela já fechada (fim do app com tarefa no meio)."""
        try:
            signal.emit(*args)
        except RuntimeError:
            logger.debug("resultado descartado: janela já foi fechada")


class AsyncRunner(QObject):
    """Fachada mínima sobre o pool de threads da aplicação."""

    def __init__(self, parent: QObject | None = None, max_threads: int = 6) -> None:
        super().__init__(parent)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(max_threads)
        self._live: set[_Signals] = set()

    def run(
        self,
        fn: Callable[[], Any],
        *,
        on_result: Callable[[Any], None] | None = None,
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        """Agenda ``fn``; os callbacks rodam na thread da UI."""
        signals = _Signals()
        if on_result is not None:
            signals.result.connect(on_result)
        if on_error is not None:
            signals.error.connect(on_error)
        signals.done.connect(lambda: self._live.discard(signals))
        self._live.add(signals)
        self._pool.start(_Task(fn, signals))

    def shutdown(self, timeout_ms: int = 1500) -> None:
        """Descarta tarefas pendentes e espera as em voo por um instante."""
        self._pool.clear()
        self._pool.waitForDone(timeout_ms)
