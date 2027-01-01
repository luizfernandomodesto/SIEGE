"""Os avisos do que falhou sem parar o trabalho: vão para o registro (``gui.App`` escuta o ``logging`` do programa)."""

from __future__ import annotations

import logging
import traceback
from pathlib import Path

from .caixapreta import _plain


def say(folder, text: str) -> None:
    logging.getLogger(__name__).warning("Atenção, live %s: %s.", Path(folder).name, text)


def warn(folder, lost: str, exc: BaseException) -> None:
    """Um erro que não para o trabalho: o que ficou sem ler, em que live, o tipo do erro e a linha do programa em que ele deu; ou só o
    arquivo que falta na pasta dela."""
    if isinstance(exc, FileNotFoundError):
        say(folder, f"{lost}. Falta um arquivo na pasta dela ({Path(exc.filename).name if exc.filename else _plain(exc)})")
        return
    steps = traceback.extract_tb(exc.__traceback__)
    at = next((s for s in reversed(steps) if Path(s.filename).parent.name == __package__), steps[-1])
    say(folder, f"{lost}. Foi erro do programa ou arquivo estragado na pasta dela ({_plain(exc)}; {Path(at.filename).name}, linha {at.lineno})")
