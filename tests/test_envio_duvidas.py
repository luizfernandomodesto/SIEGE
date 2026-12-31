"""O que o envio diz e pergunta antes de gravar (0.17.67): o que falta na Homepage, quem segura a Homepage da scrim nova, qual dos
blocos é o do mapa e a pergunta única da live. O script do Google é o de verdade, rodado em Node contra a planilha de mentira
(``oficial_falso.js``). Tudo aqui é inventado."""

from __future__ import annotations

from dataclasses import replace

import pytest
from test_homepage import BANS, FIRST, his, later, of
from test_oficial import HEADER, WLS, block, link
from test_oficial_desfazer import KNOWN, OLD, preview, world
from test_oficial_rede import needs_node
from test_oficial_relogio import live

from r6rounds import oficial as O

pytestmark = needs_node

DAY = "2027-03-05"
BORDER = block("Five Fears", DAY, "Border", 1, WLS)
RESERVED = block("Five Fears", DAY, tier=1)
MAP = HEADER.index("Map") + 1
SEND = 'para mandar, use o botão "Enviar para a Homepage"'


def ours(name="Border", team="FIVE FEARS", start=0):
    """O mapa que o programa leu; ``start``: quantos segundos depois no vídeo."""
    return later(replace(live(name=name, team=team), bans=BANS), start)


def maps_in_dados(script) -> dict:
    """{a 1ª linha de cada bloco com mapa: o mapa}"""
    rows = script.sheet["abas"][1]["linhas"]
    cell = lambda x: x["v"] if isinstance(x, dict) else x                    # noqa: E731
    return {n + 1: name for n in range(1, len(rows), 12) if (name := cell(rows[n][MAP - 1]))}


def homepage_maps(script) -> list:
    return [m for row in range(FIRST, len(script.home["linhas"]) + 1) if (m := script.value(row, "map"))]


# ------------------------------------------------------------------ a live que não está marcada como scrim nova

@pytest.mark.parametrize("line, said", [
    (None, "na Homepage falta Border"),
    (his(url=link(1)), ""),
    (his(atk="", dfs="", result="", bans=()), "na Homepage falta preencher parte de Border"),
    (his(when="2027-03-04", bans=()), "na Homepage não sei qual é a linha de Border"),
], ids=["sem linha", "completa", "pela metade", "outro dia"])
def test_the_homepage_that_is_missing_the_map_is_said(tmp_path, line, said):
    """O jogo já está na "Dados das Taticas" e a caixinha está desmarcada: a Homepage não recebe nada, e o programa diz o que
    falta nela e como mandar."""
    script = world(*([KNOWN, line] if line else [KNOWN]), blocks=(OLD, BORDER))
    before = homepage_maps(script)
    s = preview(script, ours(), folder=tmp_path, new=False)
    assert not s.waiting and s.home is None and bool(s.home_gaps) == bool(said)
    if said:
        assert s.home_gaps.startswith(said + ". Este envio não mexe na Homepage") and s.home_gaps.endswith(SEND)
        assert s.home_gaps in s.notices
    s.record()
    assert not s.error and homepage_maps(script) == before


def test_the_question_says_that_the_map_is_already_on_the_homepage(tmp_path):
    """O mapa não está na "Dados", mas está na Homepage: a pergunta diz a linha, em vez de só perguntar se é scrim nova."""
    script = world(KNOWN, his(), blocks=(OLD,))
    s = preview(script, ours(), folder=tmp_path, new=False)
    [state] = s.maps
    assert O.ON_HOME.format(FIRST + 1) in state.waiting and O.NEW_SCRIM not in state.waiting


# ------------------------------------------------------------------ a scrim nova com um mapa em dúvida

def test_the_map_that_holds_the_homepage_is_named(tmp_path):
    """Um mapa da scrim nova espera resposta: os outros não vão sozinhos para a Homepage, e o programa diz por causa de quem."""
    half = block("Five Fears", "2027-03-04", "Border", 1)
    script = world(KNOWN, blocks=(OLD, half))
    s = preview(script, ours(), ours("Kafe", start=4000), folder=tmp_path)
    assert s.waiting == [0]
    assert s.home_waits == "a Homepage espera a sua resposta sobre Border: os mapas da live vão juntos para lá"
    assert s.home_waits in s.notices
    s.record([], fresh=[0])
    assert not s.error and not s.waiting and s.home_waits == ""


# ------------------------------------------------------------------ qual dos blocos

@pytest.mark.parametrize("pick, wanted", [(0, {2: "Bank", 14: "Border"}), (1, {2: "Bank", 26: "Border"}),
                                          (None, {2: "Bank", 38: "Border"})], ids=["o 1º", "o 2º", "scrim nova"])
def test_he_says_which_block_and_only_that_one_is_written(tmp_path, pick, wanted):
    """Dois blocos do time e do dia sem o mapa, com strats diferentes dele: ele marca um, e o outro fica como estava."""
    mine = [block("Five Fears", DAY, tier=1, rounds={1: {"Strat": f"Plano {n}"}}) for n in (1, 2)]
    script = world(KNOWN, blocks=(OLD, *mine))
    s = preview(script, ours(), folder=tmp_path)
    [state] = s.maps
    assert state.options == ("É o das linhas 14 a 25", "É o das linhas 26 a 37")
    s.record([], fresh=[0 if pick is None else (0, state.options[pick])])
    assert not s.error and not s.waiting and maps_in_dados(script) == wanted


# ------------------------------------------------------------------ uma pergunta por live

@pytest.mark.parametrize("marked", [False, True], ids=["desmarcada", "marcada"])
def test_the_new_team_is_asked_once_for_the_whole_live(tmp_path, marked):
    """O time que nunca apareceu é a mesma dúvida em todos os mapas da live: uma pergunta, e a resposta vale para todos."""
    names = ("Border", "Bank", "Kafe")
    script = world(KNOWN, blocks=(OLD, block()))
    s = preview(script, *(ours(n, "Lobos", start=i * 4000) for i, n in enumerate(names)), folder=tmp_path, new=marked)
    assert [m.follows for m in s.maps] == [None, 0, 0] and s.maps[0].also == ["Bank", "Kafe"]
    s.record([0])
    assert not s.error and not s.waiting and maps_in_dados(script) == {2: "Bank", 14: "Border", 26: "Bank", 38: "Kafe"}


def test_the_reserved_blocks_of_the_day_are_asked_once(tmp_path):
    """Ele reservou os blocos do dia, sem o mapa: um sim põe cada mapa no seu; um não leva todos para o espaço novo."""
    script = world(KNOWN, blocks=(OLD, RESERVED, RESERVED))
    s = preview(script, ours(), ours("Bank", start=4000), folder=tmp_path)
    assert [m.follows for m in s.maps] == [None, 0] and s.maps[0].also == ["Bank (linhas 26 a 37)"]
    s.record([0])
    assert not s.error and not s.waiting and maps_in_dados(script) == {2: "Bank", 14: "Border", 26: "Bank"}


def test_two_lives_are_two_questions(tmp_path):
    """A resposta de uma live não vale para a outra."""
    script = world(KNOWN, blocks=(OLD,))
    s = preview(script, ours(team="Lobos"), of(replace(ours("Bank", "Lobos"), date="2027-03-06"), "outralive01"), folder=tmp_path)
    assert [m.follows for m in s.maps] == [None, None]


# ------------------------------------------------------------------ o bloco de outro time

@pytest.mark.parametrize("marked", [False, True], ids=["desmarcada", "marcada"])
def test_the_block_of_another_team_is_never_written(tmp_path, marked):
    """O mesmo mapa, no mesmo dia, contra outro time, ainda sem W/L: o sim nunca grava nele."""
    other = block("Shopify", DAY, "Border", 1, rounds={1: {"Strat": "Plano deles"}})
    script = world(KNOWN, blocks=(OLD, other))
    before = str(script.sheet["abas"][1]["linhas"][13:25])
    s = preview(script, ours(), folder=tmp_path, new=marked)
    s.record([0], fresh=[] if marked else [0])
    assert not s.error and maps_in_dados(script) == {2: "Bank", 14: "Border", 26: "Border"}
    assert str(script.sheet["abas"][1]["linhas"][13:25]) == before
