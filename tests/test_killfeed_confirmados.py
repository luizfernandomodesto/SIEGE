"""Rounds que o analista conferiu no vídeo e confirmou (25/12): a kill repetida que saiu na 0.17.57 era mesmo repetida, e a
que entrou no lugar dela é mesmo do Kason. O resultado do round tem que ficar igual em toda versão."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from r6rounds import killfeed as KF
from r6rounds.rounds import MatchMap, RoundEvent

with gzip.open(Path(__file__).parent / "data" / "feed_confirmados.json.gz", "rt", encoding="utf-8") as _fh:
    CASES = json.load(_fh)


@pytest.mark.parametrize("name", sorted(CASES))
def test_the_round_the_analyst_confirmed(name):
    """SR 14/7 Consulate round 5, 5F 1/7 Border round 2 e C9 16/6 Bank round 10 (a abertura é a do Kason)."""
    case = CASES[name]
    ev = RoundEvent(t_start=case["banner"], t_end=case["banner"] + 3, round_no=1, result="W", how="", confidence=1.0, cause="kills")
    KF.decide([MatchMap(1, [ev], name="Mapa")], [KF.Line.from_dict(d) for d in case["linhas"]])
    assert ev.kills.kills == case["certo"] and sum(ev.kills.kills.values()) == 5
    if name == "c9_6_16_bank_r10":
        assert [(e.kind, e.who) for e in ev.kills.events][0] == ("kill", "Kason")
