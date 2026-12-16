"""Aplicação TUI principal usando Textual.

A estrutura da TUI é dividida em módulos:

- ``widgets.py``: widgets personalizados;
- ``screens.py``: ``MainScreen`` (layout, atalhos e navegação);
- ``playback_controller.py``, ``download_controller.py`` e
  ``library_controller.py``: mixins de comportamento da tela principal.

Este módulo fica com a classe ``YTMusicTUI`` (ciclo de vida do app) e o
ponto de entrada ``main()``.
"""

import logging
import threading
from typing import Any

from textual.app import App, ComposeResult, ScreenStackError
from textual.binding import Binding
from textual.message import Message
from textual.timer import Timer
from textual.widgets import TabbedContent

from ytmusic_tui.config import settings
from ytmusic_tui.download import download_manager
from ytmusic_tui.library import db_manager
from ytmusic_tui.library.errors import LibraryError
from ytmusic_tui.log import log_event, setup_logging
from ytmusic_tui.mpris.core import repeat_from_loop_status
from ytmusic_tui.player import PlayerEvent, PlayerState, TrackInfo, player
from ytmusic_tui.tui.dialogs import HelpScreen
from ytmusic_tui.tui.messages import player_error
from ytmusic_tui.tui.queue import RepeatMode
from ytmusic_tui.tui.screens import MainScreen
from ytmusic_tui.tui.themes import register_custom_themes, resolve_theme
from ytmusic_tui.tui.widgets import NowPlayingBar
from ytmusic_tui.versions import versions_summary

logger = logging.getLogger(__name__)


class MainScreenControl:
    """Adaptador ``PlaybackControl`` (MPRIS) sobre a ``MainScreen``.

    Resolve a tela por chamada via ``_current_main_screen()`` — robusto a
    modal no topo e a remount no mesmo processo (testes). Todos os
    métodos são invocados já na thread da UI pelo despachante do serviço
    (``call_from_thread``), então podem tocar a fila e os widgets.

    Sem tela montada (teardown), viram no-op: comando D-Bus tardio não
    derruba o encerramento.
    """

    def __init__(self, app: "YTMusicTUI") -> None:
        self._app = app

    def _screen(self) -> MainScreen | None:
        return self._app._current_main_screen()

    def play(self) -> None:
        """Retomar: pausado volta a tocar; parado retoma a fila.

        PLAYING/LOADING são no-op (Play durante o load não pode virar
        toggle_pause e pausar a faixa nova); ERROR retoma a fila como o
        STOPPED, via action_play_pause.
        """
        screen = self._screen()
        if screen is None:
            return
        if player.state in (PlayerState.PLAYING, PlayerState.LOADING):
            return
        if player.state is PlayerState.PAUSED:
            player.resume()
            return
        screen.action_play_pause()

    def pause(self) -> None:
        screen = self._screen()
        if screen is not None:
            player.pause()

    def play_pause(self) -> None:
        screen = self._screen()
        if screen is not None:
            screen.action_play_pause()

    def stop(self) -> None:
        screen = self._screen()
        if screen is not None:
            screen.action_stop()

    def next(self) -> None:
        screen = self._screen()
        if screen is not None:
            screen.action_next()

    def previous(self) -> None:
        screen = self._screen()
        if screen is not None:
            screen.action_previous()

    def seek_to(self, position_us: int) -> None:
        screen = self._screen()
        if screen is None:
            return
        player.seek(max(0.0, position_us / 1_000_000))

    def seek_by(self, offset_us: int) -> None:
        screen = self._screen()
        if screen is None:
            return
        player.seek_relative(offset_us / 1_000_000)

    def set_position(self, track_id: str, position_us: int) -> None:
        # O spec manda validar o trackid: posição de faixa velha é
        # ignorada em silêncio (o cliente pediu para onde não estamos).
        service = self._app._mpris
        if service is None or service.snapshot().track_id != track_id:
            return
        self.seek_to(position_us)

    def set_volume(self, volume: float) -> None:
        screen = self._screen()
        if screen is None:
            return
        applied = player.set_volume(round(max(0.0, min(1.0, volume)) * 100))
        screen._sync_volume_bar(applied)

    def set_loop_status(self, loop_status: str) -> None:
        screen = self._screen()
        if screen is None:
            return
        mode = repeat_from_loop_status(loop_status)
        if mode is None:
            return
        screen.queue.set_repeat(RepeatMode(mode))
        screen._sync_modes()

    def set_shuffle(self, shuffle: bool) -> None:
        screen = self._screen()
        if screen is None:
            return
        screen.queue.set_shuffle(bool(shuffle))
        screen._sync_modes()

    def quit(self) -> None:
        self._app.exit()

    def raise_(self) -> None:
        """No-op honesto: a TUI não tem janela para trazer à frente."""


class PlayerEventMessage(Message):
    """Evento do player entregue à thread da UI (T11.1/Q14).

    Nasce na thread de eventos do libmpv: entra na fila do app por
    ``post_message`` (thread-safe e não bloqueante) e o handler roda na
    thread principal — onde os widgets podem ser tocados.
    """

    def __init__(self, event: PlayerEvent) -> None:
        super().__init__()
        self.event = event


class YTMusicTUI(App):
    """Aplicação principal."""

    TITLE = "YouTube Music TUI"
    CSS_PATH = "app.tcss"
    BINDINGS = [
        Binding("ctrl+q", "quit", "Sair", show=True),
        Binding("f1", "help", "Ajuda", show=True),
    ]

    def __init__(self) -> None:
        super().__init__()
        self._ui_timer: Timer | None = None
        #: Tela principal criada no mount (A03): os eventos do player são
        #: dela, não da tela ativa — um modal aberto (ajuda/confirmação/
        #: picker) não pode engolir auto-next nem a atualização da barra.
        self._main_screen: MainScreen | None = None
        #: Serviço MPRIS (D-Bus): ``None`` quando o extra [mpris] não está
        #: instalado, não há barramento, ou ``mpris_enabled=false``.
        self._mpris: Any = None
        #: Erro tipado da abertura do banco (T05): a UI mostra a mensagem
        #: específica do caso; falha de banco nunca derruba o app.
        self.db_error: LibraryError | None = None

    def compose(self) -> ComposeResult:
        # Nada a compor: as telas são instaladas em on_mount. Retornar uma
        # `Screen` aqui a tornaria filha da tela padrão, e não a tela ativa.
        return
        yield  # pragma: no cover

    def on_mount(self) -> None:
        """Inicialização após montagem."""
        # T18: registrar os temas do projeto e aplicar o tema salvo ANTES
        # de montar a MainScreen — a interface nasce já com as cores certas.
        # Um nome desconhecido no TOML cai no padrão sem impedir a abertura.
        register_custom_themes(self)
        self.theme = resolve_theme(settings.theme)
        # T13 (§13.1): primeiro registro da sessão — com versões, para o
        # log dizer sozinho QUAL combinação de app/Python/dependências rodou.
        log_event("tui.app", "app_start", versions_summary())
        # Abrir o banco na versão do esquema (T05-R1/R2): banco novo nasce
        # no esquema atual; legado ganha backup e migra; incompatível vira
        # erro tipado — nunca create_all silencioso. Falha não derruba o
        # app: a aba Biblioteca mostra o caso (T05-R4).
        # T12-R3 (inventário): migração/recuperação ficam no loop de
        # propósito — são uma vez por sessão e precisam terminar antes de
        # qualquer operação de banco (mover criaria janela de corrida).
        try:
            db_manager.migrate()
        except LibraryError as error:
            self.db_error = error
            log_event(
                "tui.app",
                "db_open_failed",
                f"Falha ao preparar o banco da biblioteca: {error}",
                level=logging.ERROR,
                error_code=type(error).__name__,
            )

        # T04-R2: tarefas deixadas por uma execução anterior viram INTERRUPTED
        # e entram na fila, para a UI oferecer retomar (r) / descartar (d).
        # Depois da migração: a tabela do espelho precisa existir.
        if self.db_error is None:
            download_manager.recover_interrupted()

        # A API inicializa preguiçosa na primeira chamada real (busca/play
        # em worker): importar requests/ytmusicapi aqui custava ~200ms
        # antes do primeiro frame para quem só abriu a TUI.

        # Configurar callbacks do player
        player.on_event(self._on_player_event)

        # Timer único da UI: a tabela de downloads muda sem gerar eventos;
        # a barra de reprodução é atualizada por eventos do player.
        self._ui_timer = self.set_interval(0.5, self._refresh_downloads_ui)

        # Instalar a tela principal
        main_screen = MainScreen()
        self._main_screen = main_screen
        self.push_screen(main_screen)

        # MPRIS: anunciar org.mpris.MediaPlayer2.* no barramento de sessão
        # (teclas de mídia, applet de som, playerctl). Opcional e
        # silencioso: sem o extra [mpris] ou sem barramento, try_* devolve
        # None e a TUI roda unchanged. Sobe DEPOIS do push_screen porque o
        # adaptador resolve a tela por chamada, e para no on_unmount ANTES
        # do shutdown do player (ordem T11-R2).
        if settings.mpris_enabled:
            try:
                from ytmusic_tui.mpris import try_mpris_service

                self._mpris = try_mpris_service(
                    app=self,
                    control=MainScreenControl(self),
                    player=player,
                    queue=main_screen.queue,
                )
            except Exception as exc:  # nunca derrubar a TUI por anúncio
                log_event("tui.app", "mpris_unavailable", f"MPRIS indisponível: {exc}")
                self._mpris = None

    def action_help(self) -> None:
        """Ajuda via ``App.BINDINGS`` (T12-R1): a MainScreen também a define.

        O binding ``f1`` do app só é alcançado quando nenhuma tela com o
        próprio ``f1`` está no topo (ex.: outra modal aberta); garantir a
        action aqui evita "atalho anunciado sem ação".
        """
        self.push_screen(HelpScreen([*self.BINDINGS, *MainScreen.BINDINGS]))

    def _on_player_event(self, event: PlayerEvent) -> None:
        """Callback de eventos do player (pode vir da thread do libmpv)."""
        if threading.current_thread() is threading.main_thread():
            self._handle_player_event(event)
            return
        # Observers/eventos do mpv rodam na thread de eventos do libmpv;
        # widgets do Textual só podem ser tocados na thread principal.
        # T11.1 (Q14): entrega por `post_message` — thread-safe e NÃO
        # bloqueante. O `call_from_thread` anterior prendia a thread do
        # libmpv até o loop processar o evento; se a entrega caísse na
        # janela do encerramento (loop parado no `on_unmount`), o `join()`
        # do `terminate()` esperava para sempre essa thread — o deadlock
        # dos dumps do CI (2026-10-17). Evento em voo durante o teardown
        # pode ser descartado pela guarda de fechamento do `post_message`,
        # como manda a semântica do T11-R2.
        self.post_message(PlayerEventMessage(event))

    def on_player_event_message(self, message: PlayerEventMessage) -> None:
        """Entrega na thread da UI o evento que nasceu na thread do libmpv.

        T17.1/Q20: durante o teardown a fila ainda drena por um instante,
        mas a árvore já foi podada — o evento tardio é descartado; não há
        UI para atualizar (a blindagem da ``NowPlayingBar`` cobre o resto).
        """
        if self._is_shutting_down():
            return
        self._handle_player_event(message.event)

    def _is_shutting_down(self) -> bool:
        """True quando o app está fechando (Q20/T17.1).

        No teardown do Textual ``_running`` vira ``False`` no início do
        ``_shutdown``, antes de as telas serem podadas — é o discriminador
        exato da janela em que a mensagem não tem mais onde pintar.
        """
        return not self.is_running

    def _current_main_screen(self) -> MainScreen | None:
        """Tela principal da pilha, mesmo com um modal no topo (A03).

        A tela ativa pode ser ``HelpScreen``/``ConfirmScreen``/``NameInput``
        /``PlaylistPicker``; os eventos do player continuam pertencendo à
        ``MainScreen`` que está **abaixo** do modal. Antes, só a tela ativa
        era considerada e um ``track_ended`` com a ajuda aberta não avançava
        a fila (0 chamadas de auto-next). A referência do mount é a via
        principal; a varredura da pilha cobre reentrâncias (ex.: outro mount
        no mesmo processo, como nos testes).

        O timer da UI e os observers do player podem disparar durante o
        encerramento — entre o fechamento das telas e o ``stop`` do timer em
        ``on_unmount``. Nesse instante ``self.screen`` levanta
        ``ScreenStackError``; o app não pode morrer no teardown (flake
        reproduzido pela suíte completa na corrida baseline do T08).
        """
        if self._is_shutting_down():
            return None
        if self._main_screen is not None and self._main_screen.is_mounted:
            return self._main_screen
        try:
            for screen in reversed(self.screen_stack):
                if isinstance(screen, MainScreen) and screen.is_mounted:
                    return screen
        except ScreenStackError:
            return None
        return None

    def _handle_player_event(self, event: PlayerEvent) -> None:
        """Atualiza a UI em resposta a um evento do player."""
        screen = self._current_main_screen()
        if screen is None:
            return
        try:
            np_bar = screen.query_one("#now-playing", NowPlayingBar)
        except Exception:
            return

        name = event.event
        if name == "loading":
            # §12.2 (T12): "carregando" é estado visível — o player emite
            # antes de abrir o stream; "play" chega em seguida com a faixa.
            np_bar.update_state(PlayerState.LOADING)
        elif name == "play":
            np_bar.update_track(event.data.get("track", TrackInfo()))
            np_bar.update_state(PlayerState.PLAYING)
            np_bar.update_volume(player.get_volume(), muted=player.is_muted())
        elif name == "pause":
            np_bar.update_state(PlayerState.PAUSED)
        elif name == "resume":
            np_bar.update_state(PlayerState.PLAYING)
        elif name == "stop":
            np_bar.update_track(TrackInfo())
            np_bar.update_state(PlayerState.STOPPED)
        elif name == "ended":
            # Se o auto-play já iniciou outra faixa, não limpar a barra.
            if player.current_track is None:
                np_bar.update_track(TrackInfo())
                np_bar.update_state(PlayerState.STOPPED)
        elif name == "track_ended":
            screen._maybe_auto_next()
        elif name == "next":
            screen._play_relative(1)
        elif name == "previous":
            screen._play_relative(-1)
        elif name == "position":
            np_bar.update_position(
                event.data.get("position", 0),
                event.data.get("duration", 0),
            )
        elif name == "volume":
            # P02: o mudo acompanha o volume no mesmo indicador — o evento
            # carrega os dois para a barra não mostrar um estado só.
            np_bar.update_volume(
                int(event.data.get("volume", 0)),
                muted=bool(event.data.get("muted", False)),
            )
        elif name == "mute":
            np_bar.update_volume(player.get_volume(), muted=bool(event.data.get("muted", False)))
        elif name == "error":
            np_bar.update_state(PlayerState.ERROR)
            # T12-R5: falha do player em 3 partes (o detalhe já vem mascarado
            # do ``_emit``; o formatador reaplica §8.3 de qualquer forma).
            screen._toast(player_error(str(event.data.get("message", ""))))

    def _refresh_downloads_ui(self) -> None:
        """Atualiza a tabela de downloads (somente quando a aba está ativa)."""
        screen = self._current_main_screen()
        if screen is None:
            return
        try:
            tabs = screen.query_one("#main-tabs", TabbedContent)
            if tabs.active == "tab-downloads":
                screen.update_downloads_table()
        except Exception:
            pass

    def on_unmount(self) -> None:
        """Limpeza ao sair."""
        if self._ui_timer:
            self._ui_timer.stop()
        # A03: nenhum evento tardio deve tocar a tela já desmontada.
        self._main_screen = None
        # MPRIS antes do player (T11-R2): desassina os callbacks e para a
        # thread GLib com o motor ainda vivo — join nela depois do
        # shutdown recriaria a janela de deadlock do Q14.
        if self._mpris is not None:
            self._mpris.stop()
            self._mpris = None
        # T11-R2: sai da lista antes de encerrar — um app desmontado não pode
        # voltar a receber eventos se o player for reiniciado (novo mount no
        # mesmo processo, como nos testes).
        player.remove_callback(self._on_player_event)
        player.shutdown()
        download_manager.shutdown()
        db_manager.close()
        # T13 (§13.1): o "app_stop" fecha a sessão do log — e fica no FIM do
        # unmount de propósito: nada é registrado depois dele. (O
        # posicionamento também estreitava a janela de deadlock do
        # `call_from_thread`; o T11.1/Q14 fechou a janela na raiz — a
        # entrega player→UI não bloqueia mais a thread do libmpv.)
        log_event("tui.app", "app_stop", versions_summary())


def main() -> None:
    """Ponto de entrada principal."""
    try:
        setup_logging()
    except OSError:
        # Sem permissão para gravar o log, o app segue funcionando; o
        # NullHandler evita que mensagens caiam no stderr e sujem a TUI.
        logging.getLogger("ytmusic_tui").addHandler(logging.NullHandler())
    app = YTMusicTUI()
    app.run()


if __name__ == "__main__":
    main()
