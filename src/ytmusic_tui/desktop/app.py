"""Ponto de entrada do app desktop (``ytmusic-desktop`` / ``-m ytmusic_tui.desktop``)."""

from __future__ import annotations

import argparse
import logging
import os
import sys
import traceback
from pathlib import Path
from typing import Any

__all__ = ["main"]

logger = logging.getLogger("ytmusic_tui.desktop")

_DIALOG_TITLE = "ytmusic - falha ao iniciar"


def _build_parser() -> argparse.ArgumentParser:
    """CLI mínima: sem argumentos abre a janela."""
    from ytmusic_tui import __version__

    parser = argparse.ArgumentParser(
        prog="ytmusic-desktop",
        description="YouTube Music no desktop (sem login, biblioteca local).",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="monta a janela em modo offscreen e sai (verificação de instalação)",
    )
    return parser


def _fail(message: str, code: int = 1) -> int:
    """Mensagem curta no stderr, sem traceback."""
    print(f"ytmusic-desktop: {message}", file=sys.stderr)
    return code


def _crash_log_path() -> Path:
    """Onde o rastro da falha é gravado (com fallback se o pacote não importar)."""
    try:
        from platformdirs import user_log_dir

        base = Path(user_log_dir("ytmusic-tui"))
    except Exception:  # noqa: BLE001 - fallback best-effort
        base = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "ytmusic-tui" / "Logs"
    return base / "crash.log"


def _show_crash_dialog(text: str) -> None:
    """Caixa de mensagem nativa: o ``--windowed`` não tem console para mostrar erro."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, text, _DIALOG_TITLE, 0x10)
    except Exception:  # noqa: BLE001 - nunca falhar dentro do handler
        logger.debug("não foi possível exibir a caixa de erro", exc_info=True)


def _apply_dark_title_bar(window: Any) -> None:
    """Pede ao Windows 10/11 a barra de título escura (sem efeito fora dele)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        enabled = ctypes.c_int(1)
        handle = ctypes.c_void_p(int(window.winId()))
        for attribute in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (novo/antigo)
            result = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                handle,
                attribute,
                ctypes.byref(enabled),
                ctypes.sizeof(enabled),
            )
            if result == 0:
                return
    except Exception:  # noqa: BLE001 - cosmético; nunca impede a janela de abrir
        logger.debug("não foi possível escurecer a barra de título", exc_info=True)


def _report_crash(exc: BaseException) -> Path | None:
    """Grava o traceback e mostra o motivo numa caixa de diálogo.

    Sem isso, o executável ``--windowed`` simplesmente desaparece sem dizer
    nada — o usuário vê o app "não abrir" sem pista alguma.
    """
    detail = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    print(detail, file=sys.stderr, end="")

    path: Path | None = None
    try:
        path = _crash_log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(detail)
            handle.write("\n")
    except OSError:
        path = None

    message = f"{type(exc).__name__}: {exc}"
    if len(message) > 600:
        message = message[:600] + "..."
    hint = f"\n\nDetalhes: {path}" if path is not None else ""
    _show_crash_dialog(f"O ytmusic não conseguiu iniciar.\n\n{message}{hint}")
    return path


def main(argv: list[str] | None = None) -> int:
    """Abre a janela principal; qualquer falha vira mensagem visível."""
    try:
        return _main(argv)
    except SystemExit:
        raise
    except BaseException as exc:  # noqa: BLE001 - última barreira do iniciador
        _report_crash(exc)
        return 1


def _main(argv: list[str] | None) -> int:
    """Prepara configuração, banco e dependências e abre a janela."""
    from ytmusic_tui import __version__

    args = _build_parser().parse_args(argv)

    # Configuração inválida é recusada antes de qualquer import de UI.
    from ytmusic_tui.config import configuration_error, settings
    from ytmusic_tui.errors import ConfigError

    try:
        error = configuration_error()
    except ConfigError as exc:  # pragma: no cover - depende do sistema
        return _fail(f"não foi possível preparar os diretórios do usuário: {exc}")

    if error is not None:
        return _fail(f"configuração inválida:\n{error}")

    if args.check:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    try:
        from PySide6.QtWidgets import QApplication, QMessageBox
    except ImportError:
        return _fail(
            "PySide6 não está instalado. Instale com:\n"
            '  pip install -e ".[desktop]"\n'
            "ou: pip install PySide6"
        )

    from ytmusic_tui.desktop import icons, theme

    application = QApplication([sys.argv[0]])
    application.setApplicationName("ytmusic")
    application.setApplicationDisplayName("ytmusic")
    application.setApplicationVersion(__version__)
    theme.apply(application)
    application.setWindowIcon(icons.icon("music", theme.ACCENT, 64))

    try:
        from ytmusic_tui.log import setup_logging

        setup_logging()
    except OSError:
        logging.getLogger("ytmusic_tui").addHandler(logging.NullHandler())

    # ffmpeg instalado pelo app entra no PATH antes de qualquer download.
    from ytmusic_tui.deps_status import ensure_ffmpeg_on_path

    ensure_ffmpeg_on_path()

    from ytmusic_tui.library import db_manager
    from ytmusic_tui.library.errors import LibraryError

    db_error: LibraryError | None = None
    try:
        db_manager.migrate()
    except LibraryError as exc:
        db_error = exc
        logger.error("banco da biblioteca indisponível: %s", exc)

    from ytmusic_tui.download import download_manager

    download_manager.set_concurrent(settings.download_concurrent)
    if db_error is None:
        try:
            download_manager.recover_interrupted()
        except Exception as exc:  # noqa: BLE001 - recuperação é best-effort
            logger.warning("falha ao recuperar downloads interrompidos: %s", exc)

    from ytmusic_tui.api import ytmusic

    ytmusic.initialize()

    from ytmusic_tui.desktop.main_window import MainWindow

    window = MainWindow()
    window.show()
    _apply_dark_title_bar(window)

    if db_error is not None:
        QMessageBox.warning(
            window,
            "Biblioteca indisponível",
            f"Não foi possível abrir a biblioteca local:\n{db_error}\n\n"
            "A busca, a reprodução e os downloads continuam funcionando.",
        )

    if args.check:
        application.processEvents()
        print("ytmusic-desktop: janela montada com sucesso")
        window.close()
        application.processEvents()
        return 0

    return int(application.exec())


if __name__ == "__main__":
    raise SystemExit(main())
