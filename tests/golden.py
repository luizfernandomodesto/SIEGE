"""Resultado completo congelado ("gabarito congelado") dos vídeos de teste.

Guarda, para cada mapa e cada round, tudo o que entra nas decisões (letra,
placar, como foi decidido, telas, notas, remake, descartes). Se uma mudança
(por exemplo, de velocidade) alterar qualquer decisão, o teste falha.

Para regravar depois de uma mudança INTENCIONAL nas decisões:
    R6_REGRAVAR_GABARITO=1 python -m pytest tests/test_end_to_end.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

GOLDEN = Path(__file__).parent / "data" / "golden"


def fingerprint(maps) -> list[dict]:
    def event(ev) -> dict:
        return {
            "round": ev.round_no, "result": ev.result, "how": ev.how,
            "t": round(ev.t_start, 1), "score_after": list(ev.score_after) if ev.score_after else None,
            "score_checked": ev.score_checked, "tiles": [ev.tiles_agree, ev.tiles_total],
            "placeholder": ev.placeholder, "before_recording": ev.before_recording, "notes": list(ev.notes),
        }
    return [{"name": m.name, "remake": m.remake, "letters": m.letters,
             "rounds": [event(ev) for ev in m.rounds], "discarded": [event(ev) for ev in m.discarded],
             "lobbies": [round(t, 1) for t, _ in m.lobby_shots]} for m in maps]


def check(name: str, maps) -> None:
    """Compara com o gabarito congelado. Só no Linux: o OCR pode variar um
    pouco entre sistemas, e o gabarito foi gravado no Linux."""
    if not sys.platform.startswith("linux"):
        return
    path = GOLDEN / f"{name}.json"
    current = fingerprint(maps)
    if os.environ.get("R6_REGRAVAR_GABARITO") or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(current, ensure_ascii=False, indent=1), encoding="utf-8")
        return
    expected = json.loads(path.read_text(encoding="utf-8"))
    assert current == expected, f"decisões diferentes do gabarito congelado {path.name}"
