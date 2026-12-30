"""Objetivo (quem plantou ou desativou) de lives reais com o que o analista disse de cada round.

Cada caso em ``tests/objetivo_reais`` é um ``leituras.json.gz`` de verdade, cortado para os mapas
conferidos, com ``"gabarito_objetivo"`` (mapa -> round -> [jogador, "plant" ou "defuse"]; round que
não está ali = ninguém do nosso time plantou nem desativou) e quantos nomes a versão que gravou o
caso acertou (``"acertos"``). A conta é refeita só com as leituras (sem o vídeo). O que nenhuma
versão pode fazer: marcar TRUE no jogador errado, marcar Objetivo num round sem plant nem
desativação nossa, deixar de ver um plant ou uma desativação nossa, ou acertar menos nomes.

Com ``"outros_rounds": "não conferidos"`` o analista conferiu só os rounds do gabarito (os que o
programa tinha marcado): os outros rounds do caso não são cobrados. O nome do 5F 26/8 Villa round 9 (o Hotancold) não
veio do analista: são as pistas do próprio programa, e falta ele confirmar (o ``"obs"`` do caso diz).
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


def test_the_defuser_whose_icon_went_dim_comes_from_the_replay_or_is_a_doubt():
    """DZ 12/1 Kafe round 1: a 0.17.57 dizia que o Spiritz desativou (foi o GMZ). O nome vem do replay do fim do round; na leitura
    sem ele, "?"."""
    data = readings.load(CASES / "dz_12_1.json.gz")
    first = readings.replay(data)[0].rounds[0]
    assert first.kills.objective == ("GMZ", "defuse")
    assert first.kills.objective_note == "pelo card WATCHING do replay na grade (7 de 7 leituras, 3 telas)"
    data = readings.load(CASES / "dz_12_1.json.gz")
    del data["kills"]["replay_grade"]
    assert readings.replay(data)[0].rounds[0].kills.objective == (None, "defuse")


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


def test_maio_o_que_o_analista_conferiu_no_replay_do_fim_do_round():
    """Respostas do analista (18/12) sobre as bolas laranjas de maio, conferidas no replay do fim do
    round. Desativações sem nome até a 0.17.30 que o aviso amarelo de desativar, sozinho na tela de
    quem desativava, resolve (``objective.prompted_defuser``): M80 5/26 Fortress round 3 (o
    Hotancold) e Scarz 5/27 Lair round 7 (o Kason). Rounds em que "não teve nada" e o programa
    dava desativação nossa, pelo losango que o placar mostra nos rounds refeitos de uma partida
    recriada sem lobby no vídeo (``rounds._refilled``): M80 5/26 Border round 3 e Weibo 5/6 Border
    rounds 2, 3 e 4. O Weibo 5/6 Lair round 11 (o Atom; a tela do Kason, vivo, não é conhecida) ganha
    o nome pelo card WATCHING do replay lido na grade (0.17.33, ``kills.replay_grade``); sem essa
    chave (leitura gravada antes da 0.17.33) fica sem nome, como antes."""
    m80 = {m.name: m for m in readings.replay(readings.load(CASES / "m80_5_26.json.gz"))}
    assert m80["Fortress"].rounds[2].kills.objective == ("Hotancold", "defuse")
    assert m80["Border"].rounds[2].kills.objective == ()
    assert m80["Border"].rounds[0].cause == "kills"            # a mira dos placares de antes da recriação
    scarz = {m.name: m for m in readings.replay(readings.load(CASES / "scarz_5_27.json.gz"))}
    assert scarz["Lair"].rounds[6].kills.objective == ("Kason", "defuse")
    weibo = {m.name: m for m in readings.replay(readings.load(CASES / "weibo_5_6.json.gz"))}
    assert [weibo["Border"].rounds[n].kills.objective for n in (1, 2, 3)] == [(), (), ()]
    assert [ev.cause for ev in weibo["Border"].rounds[:4]] == ["kills"] * 4
    assert weibo["Lair"].rounds[10].kills.objective == ("Atom", "defuse")
    assert weibo["Lair"].rounds[10].kills.objective_note.startswith("pelo card WATCHING do replay na grade")
    old = readings.load(CASES / "weibo_5_6.json.gz")
    del old["kills"]["replay_grade"]
    assert {m.name: m for m in readings.replay(old)}["Lair"].rounds[10].kills.objective == (None, "defuse")


def test_packer_8_19_a_desativacao_com_o_motivo_do_banner_borrado():
    """Packer 8/19 Chalet round 6: plant deles, o Atom, o único vivo, matou os 2 últimos e desativou. O banner foi lido
    "UERUSER OISARL" e o ícone do placar não foi lido; o aparelho está nas 5 telas até o banner e o replay do fim do round
    traz o nome dele. Os outros rounds ganhos na defesa (1 e 4 no tempo, 2 por eliminação) ficam sem Objetivo, e o 6 sai
    "?", e não "ninguém", se a tentativa tivesse sido largada antes do fim: houve plant deles e o round é nosso."""
    data = readings.load(CASES / "packer_8_19.json.gz")
    chalet, = readings.replay(data)
    assert (chalet.name, chalet.letters, [ev.side for ev in chalet.rounds]) == ("Chalet", "WWLWLW", ["DEF"] * 6)
    r6 = chalet.rounds[5]
    assert (r6.reason_text, r6.cause, sorted(r6.kills.died)) == ("UERUSER OISARL", None, ["GMZ", "Hotancold", "Kason", "Spiritz"])
    assert r6.kills.objective == ("Atom", "defuse")
    assert "confirmado pelo card WATCHING do replay na grade" in r6.kills.objective_note
    assert [ev.cause for ev in chalet.rounds[:5]] == ["tempo", "kills", "kills", "tempo", "kills"]
    assert [ev.kills.objective for ev in chalet.rounds[:5]] == [()] * 5
    device = data["kills"]["desarme"]
    assert len({k for t, k, nota in device if nota >= 0.65 and r6.t_start - 9 <= t <= r6.t_start}) == 5
    gave_up = dict(data, kills=dict(data["kills"], desarme=[[t - 12, *rest] for t, *rest in device],
                                    plant_aviso=[[t - 12, *rest] for t, *rest in data["kills"]["plant_aviso"]]))
    chalet, = readings.replay(gave_up)
    assert chalet.rounds[5].kills.objective == (None, "defuse")


def _objectives(data: dict) -> list:
    return [(m.name, ev.round_no, ev.result, ev.kills.objective if ev.kills else None,
             ev.kills.objective_note if ev.kills else None) for m in readings.replay(data) for ev in m.rounds]


def test_falcons_5_5_o_replay_da_grade_da_o_nome_de_quem_desativou_e_so_isso():
    """Falcons 5/5 (título "Tryout Kason, Hotancold and Vivas"), conferido pelo analista em 18/12:
    Lair round 9 desativado pelo GMZ e Border round 5 pelo Hotancold, os dois vistos no replay do fim
    do round; Border round 8 plantado pelo Atom (round de ataque). Os cards WATCHING lidos na grade
    (``kills.replay_grade``) dão o GMZ no Lair r9 e confirmam o Hotancold no Border r5 (o dono que o
    card da escolha de operador já dava). O replay do Border r8 (lido forçando o banner dele como
    candidato) mostra o Hotancold, outro jogador: round de ataque não usa o replay, e o Atom vem do
    aviso de plantar na tela dele (``objective.end_prompt_gone``)."""
    from r6rounds import replaycard

    data = readings.load(CASES / "falcons_5_5.json.gz")
    maps = {m.name: m for m in readings.replay(data)}
    lair, border = maps["Lair"].rounds, maps["Border"].rounds
    assert lair[8].kills.objective == ("GMZ", "defuse")
    assert lair[8].kills.objective_note == "pelo card WATCHING do replay na grade (15 de 15 leituras, 5 telas)"
    assert border[4].kills.objective == ("Hotancold", "defuse")
    assert "confirmado pelo card WATCHING do replay na grade" in border[4].kills.objective_note
    r8 = border[7]
    assert r8.kills.objective == ("Atom", "plant") and "replay" not in r8.kills.objective_note
    # o replay do round de ataque é do Hotancold: se ele contasse, o nome sairia errado
    reads = data["kills"]["replay_grade"]["leituras"]
    near = [r for r in reads if r8.t_start - 2 <= r["t"] <= r8.t_start + 20]
    assert len(near) >= 3 and replaycard.grid_defuser(near, r8.t_start, r8.t_start + 20, set())[0] == "Hotancold"
    # só esses rounds mudam com a chave; sem ela, o Lair r9 volta a ficar sem nome
    old = readings.load(CASES / "falcons_5_5.json.gz")
    del old["kills"]["replay_grade"]
    before, after = _objectives(old), _objectives(data)
    changed = [(a[0], a[1], a[3], b[3]) for a, b in zip(before, after) if a != b]
    assert changed == [("Lair", 9, (None, "defuse"), ("GMZ", "defuse")), ("Border", 5, ("Hotancold", "defuse"),
                                                                        ("Hotancold", "defuse"))]


def test_leitura_sem_a_chave_do_replay_da_grade_nao_muda(monkeypatch):
    """As leituras gravadas antes da 0.17.33 não têm ``kills.replay_grade``: a conta não passa pelo
    replay da grade e sai igual (os nomes congelados nos testes acima e em test_lives_reais)."""
    from r6rounds import replaycard

    def boom(*_a, **_k):
        raise AssertionError("apply_grid sem a chave replay_grade")

    monkeypatch.setattr(replaycard, "apply_grid", boom)
    for path in sorted(CASES.glob("*.json.gz")):
        data = readings.load(path)
        data["kills"].pop("replay_grade", None)
        assert readings.replay(data)
        data["kills"]["replay_grade"] = {}                  # a chave vazia também não muda nada
        assert readings.replay(data)
