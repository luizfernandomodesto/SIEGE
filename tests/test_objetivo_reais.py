"""Objetivo (quem plantou ou desativou) de lives reais com o que o analista disse de cada round.

Cada caso em ``tests/objetivo_reais`` é um ``leituras.json.gz`` de verdade, cortado para os mapas
conferidos, com ``"gabarito_objetivo"`` (mapa -> round -> [jogador, "plant" ou "defuse"]; round que
não está ali = ninguém do nosso time plantou nem desativou) e quantos nomes a versão que gravou o
caso acertou (``"acertos"``). A conta é refeita só com as leituras (sem o vídeo). O que nenhuma
versão pode fazer: marcar TRUE no jogador errado, marcar Objetivo num round sem plant nem
desativação nossa, deixar de ver um plant ou uma desativação nossa, ou acertar menos nomes.

Com ``"outros_rounds": "não conferidos"`` o analista conferiu só os rounds do gabarito (os que o
programa tinha marcado): os outros rounds do caso não são cobrados.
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
                if data.get("outros_rounds") == "não conferidos":
                    continue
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


def test_os_rounds_que_o_analista_conferiu_no_ssg_6_16_e_no_m80_6_15():
    """Os 8 rounds com Objetivo dessas duas lives, conferidos pelo analista um a um (com print das
    duas desativações): todos com o nome. O Labs round 6 do SSG 6/16 saía "desativação sem nome"
    até a 0.17.10: 2 vivos (Spiritz e GMZ) e a tela do Spiritz com o aparelho abaixo do limite; o
    nome vem das telas dos mortos, que assistiam o Spiritz (``objective._watched_defuser``)."""
    ssg, m80 = readings.load(CASES / "ssg_6_16.json.gz"), readings.load(CASES / "m80_6_15.json.gz")
    assert ssg["gabarito_objetivo"] == {"Consulate": {"4": ["Spiritz", "plant"], "5": ["Hotancold", "plant"]},
                                        "Fortress": {"2": ["Hotancold", "plant"], "3": ["Hotancold", "plant"]},
                                        "Nighthaven Labs": {"6": ["Spiritz", "defuse"], "8": ["GMZ", "plant"]}}
    assert m80["gabarito_objetivo"] == {"Consulate": {"8": ["Kason", "plant"]},
                                        "Nighthaven Labs": {"5": ["Spiritz", "defuse"]}}
    for data, names in ((ssg, 6), (m80, 2)):
        assert data["outros_rounds"] == "não conferidos" and "gabarito_kills" not in data
        assert data["acertos"] == {"objetivo": names}
        right, wrong, unknown = check(data)
        assert (right, wrong, unknown) == (names, [], [])


def test_a_shifted_scoreboard_does_not_invent_a_plant():
    """JJ 12/11 na leitura da 0.17.10 (a primeira com o ícone do placar): o placar 6-5 do Labs saiu
    deslocado uma coluna e, sozinho no round 11, dava "plantou: ?" num round que acabou na
    eliminação (a 0.17.10 errou esse round). O placar com célula de outro resultado não vota: o
    round 11 fica sem ícone e sem Objetivo, e os 5 plants de verdade continuam com o nome."""
    data = readings.load(CASES / "jj_12_11_tab.json.gz")
    shifted = [p for p in data["placares"] if p.get("causas_wl") == "WLWWLLWLLWW"]
    assert [(p["us"], p["them"], p["causas"], p.get("lado")) for p in shifted] == [(6, 5, "TOKKKKK?KKO", "ATK")]
    labs = next(m for m in readings.replay(data) if m.name == "Nighthaven Labs")
    assert labs.letters == "LWWLLWLLWWWW"
    r10, r11 = labs.rounds[9], labs.rounds[10]
    assert (r10.cause, r10.cause_votes, r10.kills.objective) == ("objetivo", (3, 3), ("GMZ", "plant"))
    assert (r11.cause, r11.kills.objective) == (None, ())
    assert [ev.side for ev in labs.rounds] == ["DEF"] * 6 + ["ATK"] * 6
    assert check(data) == (5, [], [])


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


def test_a_plant_at_the_same_time_as_the_last_kill_gets_the_name_from_the_defuse_prompt():
    """WC 6/14 Consulate, conferido pelo analista: no round 9 o Spiritz plantou praticamente na
    hora da última kill nossa (5654,5 s): o round acabou antes do retângulo vermelho do plant e só
    o ícone do placar diz plant nosso. O nome vem do aviso "(F) DEFUSE" na tela dele até 0,5 s
    antes do banner (``objective.end_prompt_planter``); sem o aviso fica "?". No round 8 o plant
    ficou em 99%: o aviso também vai até o banner, mas o round foi perdido sem o ícone de plant e
    fica sem Objetivo."""
    data = readings.load(CASES / "wc_6_14.json.gz")
    assert data["gabarito_objetivo"] == {"Consulate": {"9": ["Spiritz", "plant"]}}
    assert data["outros_rounds"] == "não conferidos" and "gabarito_kills" not in data
    assert data["acertos"] == {"objetivo": 1} and check(data) == (1, [], [])
    consulate = next(m for m in readings.replay(data) if m.name == "Consulate")
    r8, r9 = consulate.rounds[7], consulate.rounds[8]
    assert (r8.result, r8.cause, r8.kills.objective) == ("L", "kills", ())
    assert (r9.result, r9.cause, r9.side, r9.kills.objective) == ("W", "objetivo", "ATK", ("Spiritz", "plant"))
    assert not [o for o in data["kills"]["objetivo"] if r9.t_start - 60 <= o["t"] <= r9.t_start]
    without = dict(data, kills=dict(data["kills"], plant_aviso=[]))
    consulate = next(m for m in readings.replay(without) if m.name == "Consulate")
    assert consulate.rounds[8].kills.objective == (None, "plant")


def test_the_planter_whose_screen_was_flickering_is_the_one_left_alive():
    """SSG 7/31 Bank, conferido pelo analista: no round 7 o Hotancold plantou (perdido com
    "FAILED TO PROTECT THE DEFUSER"). A tela dele (9) piscava e não foi lida de 32 s antes do plant
    até o fim do round; na hora do plant os vivos eram o GMZ e ele, e a tela do GMZ (10) mostrava o
    quadradinho no ícone de outro jogador sumindo no plant. Sobra o Hotancold, sem tela lida
    (``objective._by_elimination``); até a 0.17.24 saía "?"."""
    data = readings.load(CASES / "ssg_7_31.json.gz")
    assert data["gabarito_objetivo"] == {"Bank": {"7": ["Hotancold", "plant"]}}
    assert data["outros_rounds"] == "não conferidos" and "gabarito_kills" not in data
    assert data["acertos"] == {"objetivo": 1} and check(data) == (1, [], [])
    bank = next(m for m in readings.replay(data) if m.name == "Bank")
    r7 = bank.rounds[6]
    assert (r7.result, r7.kills.objective) == ("L", ("Hotancold", "plant"))
    rec = next(o for o in data["kills"]["objetivo"] if bank.rounds[5].t_start < o["t"] < r7.t_start and o["apoio"] >= 20)
    assert not rec["telas"].get("9", {}).get("quadros")          # a tela do Hotancold não foi lida
    assert not [p for p in data["kills"]["presenca"] if p[0] == 9 and p[1] <= rec["t"] <= p[2]]


def test_a_weak_defuse_with_the_yellow_prompt_on_the_same_screen():
    """faze 11/4 Fortress, conferido pelo analista: no round 11 o Hotancold desativou, com o GMZ
    vivo (dá para ver no replay do fim do round). Nenhuma tela mostrou o aparelho forte, e as dos
    mortos não mostraram nada; nos 9 s finais a tela do Hotancold mostrou o aparelho fraco e o
    aviso amarelo "(F)" nos mesmos segundos, e a do GMZ nenhum dos dois
    (``objective._weak_defuser``). Sem o aviso fica "?", como até a 0.17.24."""
    data = readings.load(CASES / "faze_11_4.json.gz")
    assert data["gabarito_objetivo"] == {"Fortress": {"11": ["Hotancold", "defuse"]}}
    assert data["outros_rounds"] == "não conferidos" and "gabarito_kills" not in data
    assert data["acertos"] == {"objetivo": 1} and check(data) == (1, [], [])
    fortress = next(m for m in readings.replay(data) if m.name == "Fortress")
    assert (fortress.rounds[10].result, fortress.rounds[10].kills.objective) == ("W", ("Hotancold", "defuse"))
    without = dict(data, kills=dict(data["kills"], plant_aviso=[]))
    fortress = next(m for m in readings.replay(without) if m.name == "Fortress")
    assert fortress.rounds[10].kills.objective == (None, "defuse")
