"""Não deixar o Windows suspender (standby) enquanto a fila roda.

Com o PC suspenso tudo para: download e análise. O programa avisa o Windows
que está trabalhando (o mesmo pedido que players de vídeo e programas de
download fazem). A tela ainda pode apagar; isso não atrapalha. Quando a fila
termina, o pedido é retirado e o Windows volta a suspender normalmente.

Não impede suspensão pedida de propósito (menu Iniciar > Suspender, fechar a
tampa do notebook): só a suspensão automática por inatividade.
"""

from __future__ import annotations

import contextlib
import os

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


def _set_state(flags: int) -> bool:
    if os.name != "nt":
        return False
    import ctypes

    try:
        return bool(ctypes.windll.kernel32.SetThreadExecutionState(flags))
    except (AttributeError, OSError):
        return False


def keep_awake(on: bool) -> bool:
    """Liga/desliga o pedido. Vale para a thread que chamou (use a mesma para desligar)."""
    return _set_state(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0))


@contextlib.contextmanager
def stay_awake(log=None):
    """Enquanto o bloco roda, o Windows não entra em suspensão automática."""
    active = keep_awake(True)
    if active and log is not None:
        log("O PC não vai entrar em suspensão enquanto a fila roda (a tela ainda pode apagar).")
    try:
        yield active
    finally:
        if active:
            keep_awake(False)
