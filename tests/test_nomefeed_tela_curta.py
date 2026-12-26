"""O nome do adversário nos lances que só aparecem numa tela que durou um round (``nomegrade._short_screens``).

A grade muda quando alguém cai da chamada: no SSG 5/21 Labs round 3 as telas novas só viveram aquele round, com menos de
``ROW_MIN`` recortes de cada nick nosso, e os oito lances saíam "?". Aqui são os recortes do ``test_nomefeed`` (DZ 12/10): o round 3
passa a existir só numa tela nova, como numa grade que mudou."""

from __future__ import annotations

import numpy as np
import pytest
from test_nomefeed import live

from r6rounds import nomefeed
from r6rounds import oponente as OP
from r6rounds.nomegrade import DEATH, KILL, UNKNOWN, Event, Read, Reading

ROUND, NEW = 3, 9


@pytest.fixture(scope="module")
def short():
    """(os nomes lidos, os certos) dos lances do round que só a tela nova mostra."""
    maps, kills, crops, truth = live()
    crops = {k: np.concatenate([v, v]) for k, v in crops.items()}        # (cada linha fica na tela uns segundos: mais de um recorte)
    at = OP.Lines(kills)
    lances = [(ev.round_no, m) for match in maps for ev in match.rounds for m in ev.kills.moments]
    for no, m in lances:
        if no != ROUND:
            continue
        m.opponent.lines = tuple(ln for ln in m.opponent.lines if ln.tile == 1)
        for ln in m.opponent.lines:
            i = at.find(ln)
            ln.tile = kills["linhas"][i]["tela"] = NEW
            crops["tela"][crops["linha"] == i] = NEW
    got = nomefeed.read(maps, kills, crops)
    names = [name for *_, name in got["lances"]]
    return [(name, true) for (no, _), name, true in zip(lances, names, truth) if no == ROUND]


def test_the_screen_of_one_round_gets_the_names_already_read(short):
    assert len(short) == 7
    assert sum(name != UNKNOWN for name, _ in short) >= 6
    assert [(name, true) for name, true in short if name != UNKNOWN and true is not None and name != true] == []


def _reading(short_reads: list[Read]) -> Reading:
    events = [Event(KILL, "Atom", 0, 1, 10.0, []), Event(KILL, "GMZ", 0, 1, 20.0, []), Event(DEATH, "Atom", 0, 1, 30.0, [])]
    return Reading(events, "", ["Um.X", "Dois.X"], {}, {"Um.X": True, "Dois.X": True}, [Read("Um.X", 300.0, 1.0), Read(), Read()],
                   short=short_reads)


def test_a_late_name_never_takes_the_one_that_was_there():
    """O mesmo adversário não morre duas vezes no round: o nome da tela curta que brigaria com o que já saía é deixado de fora."""
    assert _reading([]).lines()[0] == ["Um.X", UNKNOWN, UNKNOWN]
    assert _reading([Read(), Read("Dois.X", 200.0, 1.0), Read()]).lines()[0] == ["Um.X", "Dois.X", UNKNOWN]
    assert _reading([Read(), Read("Um.X", 900.0, 1.0), Read()]).lines()[0] == ["Um.X", UNKNOWN, UNKNOWN]
