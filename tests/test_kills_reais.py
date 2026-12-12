"""Kills e mortes de lives reais conferidas com o gabarito do analista.

Cada caso em ``tests/kills_reais`` é um ``leituras.json.gz`` de verdade (banners,
placares e as notas das linhas do kill feed, ``"kills"``) com o gabarito dos
kills do mapa (``"gabarito_kills"``: Kills e Died de cada jogador em cada round, e
``"primeiro_duelo"``: Nome + OPK/OPD de cada round) e quantas células a versão que
gravou o caso acertou (``"acertos"``). A conta é refeita só com as leituras (sem o
vídeo): nenhuma versão nova pode acertar menos.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from r6rounds import readings
from r6rounds.killfeed import NAMES

CASES = Path(__file__).parent / "kills_reais"


def score(data: dict) -> tuple[int, int, list[str]]:
    maps = readings.replay(data)
    truth = data["gabarito_kills"]
    match = next(m for m in maps if m.number == truth["mapa"])
    kills_ok = died_ok = 0
    wrong = []
    for ev in match.rounds:
        key = truth["rounds"].get(str(ev.round_no))
        if key is None:
            continue
        rk = ev.kills
        for who in NAMES:
            k = rk.kills_of(who) if rk is not None else None
            d = (who in rk.died) if rk is not None else None
            if k == key["kills"].get(who, 0):
                kills_ok += 1
            else:
                wrong.append(f"R{ev.round_no} {who} kills {k} (gabarito {key['kills'].get(who, 0)})")
            if d == (who in key["died"]):
                died_ok += 1
            else:
                wrong.append(f"R{ev.round_no} {who} {'morreu' if d else 'vivo'} (gabarito "
                             f"{'morreu' if who in key['died'] else 'vivo'})")
    return kills_ok, died_ok, wrong


def opening_score(data: dict) -> tuple[int, list[str]]:
    """Rounds com o primeiro duelo (Nome + OPK/OPD) certo."""
    maps = readings.replay(data)
    truth = data["gabarito_kills"]
    match = next(m for m in maps if m.number == truth["mapa"])
    ok, wrong = 0, []
    for ev in match.rounds:
        key = truth.get("primeiro_duelo", {}).get(str(ev.round_no))
        if key is None:
            continue
        got = ev.kills.opening if ev.kills is not None else None
        if got is not None and list(got) == key:
            ok += 1
        else:
            wrong.append(f"R{ev.round_no} {' '.join(got) if got else 'nada'} (gabarito {' '.join(key)})")
    return ok, wrong


@pytest.mark.parametrize("path", sorted(CASES.glob("*.json.gz")), ids=lambda p: p.name.split(".")[0])
def test_kills_never_get_worse(path):
    data = readings.load(path)
    kills_ok, died_ok, wrong = score(data)
    best = data["acertos"]
    assert kills_ok >= best["kills"] and died_ok >= best["died"], (
        f"{path.name}: kills certos {kills_ok} (eram {best['kills']}), mortes certas {died_ok} (eram {best['died']}): "
        + "; ".join(wrong))


@pytest.mark.parametrize("path", sorted(CASES.glob("*.json.gz")), ids=lambda p: p.name.split(".")[0])
def test_opening_duel_never_gets_worse(path):
    data = readings.load(path)
    ok, wrong = opening_score(data)
    assert ok >= data["acertos"]["primeiro_duelo"], f"{path.name}: {ok} certos: " + "; ".join(wrong)
