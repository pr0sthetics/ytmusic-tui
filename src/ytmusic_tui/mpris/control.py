"""Protocol de comandos do MPRIS, desacoplado da ``MainScreen``.

O serviço D-Bus recebe este protocolo e nunca a tela: assim o transporte
é testável com um fake que grava chamadas, e a fiação (qual tela chamar,
em qual thread) fica num adaptador fino no app.

Todos os métodos são chamados **na thread da UI** (o serviço despacha via
``call_from_thread`` antes de invocar qualquer um deles) — implementações
podem tocar widgets e a fila sem preocupação de sincronização.
"""

from __future__ import annotations

from typing import Protocol


class PlaybackControl(Protocol):
    """Operações que o MPRIS pode pedir ao dono da fila (a MainScreen)."""

    def play(self) -> None:
        """Tocar: retomar se pausado, retomar a fila se parado, no-op se tocando."""
        ...

    def pause(self) -> None:
        """Pausar a reprodução atual."""
        ...

    def play_pause(self) -> None:
        """Alternar play/pause (inclusive retomar a fila quando parado)."""
        ...

    def stop(self) -> None:
        """Parar mantendo a fila (cancelando rádio pendente, como o ``x``)."""
        ...

    def next(self) -> None:
        """Próxima faixa da fila."""
        ...

    def previous(self) -> None:
        """Faixa anterior (respeitando o limiar de reinício da TUI)."""
        ...

    def seek_to(self, position_us: int) -> None:
        """Buscar para a posição absoluta (microssegundos)."""
        ...

    def seek_by(self, offset_us: int) -> None:
        """Buscar relativamente (microssegundos, pode ser negativo)."""
        ...

    def set_position(self, track_id: str, position_us: int) -> None:
        """Buscar se o trackid for o da faixa atual; ignorar o resto."""
        ...

    def set_volume(self, volume: float) -> None:
        """Definir o volume 0.0–1.0."""
        ...

    def set_loop_status(self, loop_status: str) -> None:
        """Definir o repeat a partir do ``LoopStatus`` do MPRIS."""
        ...

    def set_shuffle(self, shuffle: bool) -> None:
        """Ligar/desligar o shuffle com valor explícito."""
        ...

    def quit(self) -> None:
        """Encerrar o app."""
        ...

    def raise_(self) -> None:
        """Trazer à frente — no-op honesto numa TUI (sem janela)."""
        ...
