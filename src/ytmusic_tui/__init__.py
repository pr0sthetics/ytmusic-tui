"""Pacote ytmusic_tui.

Este pacote não reexporta instâncias (``player``, ``library`` etc.) para
evitar que ``ytmusic_tui.player`` seja sombreado pela instância do player.
Importe sempre dos submódulos, por exemplo::

    from ytmusic_tui.player import player
"""

import logging

__version__ = "0.5.0"

# Uso como biblioteca/doctor sem ``setup_logging()``: sem handler algum, o
# logging cairia no ``lastResort`` (stderr, WARNING+, sem máscara). O
# NullHandler silencia esse caminho; quem configura handlers depois (ex.:
# ``setup_logging``) coexiste com ele — ele não emite nada.
logging.getLogger(__name__).addHandler(logging.NullHandler())
