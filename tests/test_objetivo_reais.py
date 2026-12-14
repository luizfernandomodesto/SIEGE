"""Objetivo (quem plantou ou desativou) de lives reais com o que o analista disse de cada round.

Cada caso em ``tests/objetivo_reais`` é um ``leituras.json.gz`` de verdade, cortado para os mapas
conferidos, com ``"gabarito_objetivo"`` (mapa -> round -> [jogador, "plant" ou "defuse"]; round que
não está ali = ninguém do nosso time plantou nem desativou) e quantos nomes a versão que gravou o
caso acertou (``"acertos"``). A conta é refeita só com as leituras (sem o vídeo). O que nenhuma
versão pode fazer: marcar TRUE no jogador errado, marcar Objetivo num round sem plant nem
desativação nossa, deixar de ver um plant ou uma desativação nossa, ou acertar menos nomes.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from r6rounds import cause, readings
from r6rounds import killfeed as KF
from r6rounds.killfeed import NAMES
from r6rounds.report import objective_values

CASES = Path(__file__).parent / "objetivo_reais"


def check(data: dict) -> tuple[int, list[str], list[str]]:
    """(nomes certos, erros graves, rounds nossos sem nome ("?"))."""
    truth = data["gabarito_objetivo"]
    maps = [m for m in readings.replay(data) if m.name in truth]
    assert {m.name for m in maps} == set(truth)
    right, wrong, unknown = 0, [], []
    for match in maps:
        for ev in match.rounds:
            where = f"{match.name} round {ev.round_no}"
            key = truth[match.name].get(str(ev.round_no))
            cells = objective_values(ev)
            assert len(cells) == len(NAMES), f"{where}: Objetivo não lido"
            marked = [who for who, cell in zip(NAMES, cells) if cell == "TRUE"]
            if key is None:
                if set(cells) != {"FALSE"}:
                    wrong.append(f"{where}: {ev.kills.objective} num round sem plant nem desativação nossa")
                continue
            who, kind = key
            if not ev.kills.objective or ev.kills.objective[1] != kind:
                wrong.append(f"{where}: {ev.kills.objective} (o {who} {'plantou' if kind == 'plant' else 'desativou'})")
            elif marked == [who]:
                right += 1
            elif marked:
                wrong.append(f"{where}: TRUE no {marked[0]} (foi o {who})")
            else:
                unknown.append(f"{where} ({who})")
    return right, wrong, unknown


@pytest.mark.parametrize("path", sorted(CASES.glob("*.json.gz")), ids=lambda p: p.name.split(".")[0])
def test_objective_of_real_lives(path):
    data = readings.load(path)
    right, wrong, unknown = check(data)
    assert not wrong, f"{path.name}: " + "; ".join(wrong)
    assert right >= data["acertos"]["objetivo"], (
        f"{path.name}: {right} nomes certos (eram {data['acertos']['objetivo']}); sem nome: " + "; ".join(unknown))


def test_the_case_holds_what_the_analyst_said_and_nothing_from_the_answer_sheet():
    """O caso do JJ 12/11: os 5 plants que o analista disse (os outros 31 rounds dos 3 mapas sem
    plant nem desativação nossa), sem os kills da planilha dele."""
    data = readings.load(CASES / "jj_12_11.json.gz")
    assert data["gabarito_objetivo"] == {"Border": {"3": ["Hotancold", "plant"]},
                                         "Nighthaven Labs": {"10": ["GMZ", "plant"], "12": ["Atom", "plant"]},
                                         "Lair": {"8": ["GMZ", "plant"], "9": ["Hotancold", "plant"]}}
    assert "gabarito_kills" not in data and data["acertos"] == {"objetivo": 5}
    maps = readings.replay(data)
    assert [(m.name, len(m.rounds)) for m in maps] == [("Border", 12), ("Nighthaven Labs", 12), ("Lair", 12)]


def test_the_scoreboard_icons_of_the_analyst_agree_with_the_top_bar():
    """Os ícones da linha do tempo do placar nos prints que o analista mandou do JJ 12/11 (Labs
    6-5: LWWLLWLLWWW com OKKKKKKKKOK; Lair 9-3: WLWWWWLWWWLW com KOKKKKTOOKKK; começamos
    defendendo nos dois), postos nas leituras como se fossem lidos pelo programa: o Objetivo sai
    igual (os mesmos 4 plants com o nome; ninguém nos outros rounds, também nos do plant deles),
    os rounds perdidos com a mira têm os 5 mortos e o perdido no tempo não."""
    data = readings.load(CASES / "jj_12_11.json.gz")
    maps = readings.replay(data)
    icons = {"Nighthaven Labs": "OKKKKKKKKOK", "Lair": "KOKKKKTOOKKK"}
    before = {m.name: [ev.kills.objective for ev in m.rounds] for m in maps}
    for match in maps:
        for ev, icon in zip(match.rounds, icons.get(match.name, "")):
            ev.cause, ev.side = cause.FROM_LETTER[icon], "DEF" if ev.round_no <= 6 else "ATK"
    kills = data["kills"]
    KF.decide(maps, KF.from_readings(kills), kills["objetivo"], kills["desarme"], kills["dono"])
    assert {m.name: [ev.kills.objective for ev in m.rounds] for m in maps} == before
    lair = next(m for m in maps if m.name == "Lair")
    labs = next(m for m in maps if m.name == "Nighthaven Labs")
    assert all(len(labs.rounds[n - 1].kills.died) == 5 for n in (4, 5, 7, 8)) and len(lair.rounds[10].kills.died) == 5
    assert lair.rounds[6].cause == "tempo" and len(lair.rounds[6].kills.died) == 4
