"""Desfazer um envio (0.17.67): as três abas voltam a ser o que eram antes dele, mais o que alguém mudou depois. O script do Google é
o de verdade, rodado em Node contra a planilha de mentira (``oficial_falso.js``). Tudo aqui é inventado."""

from __future__ import annotations

import copy
import datetime as dt
import random
import re
import shutil
from dataclasses import replace

import pytest
from test_homepage import BAN_COLS, BANS, FIRST, NAMES, OTHER, Script, book, played, vod
from test_oficial import HEADER, WLS, block
from test_oficial_rede import KEY, URL, day, needs_node
from test_oficial_relogio import live
from test_oficial_relogio_script import clock_tab
from test_regioes_tiers import REGION, TITLES, times

from r6rounds import homepage as H
from r6rounds import oficial_desfazer as U
from r6rounds import oficial_envio as E
from r6rounds.oficial_rede import Oficial, OficialError

pytestmark = needs_node

NOW = lambda: dt.datetime(2027, 3, 6, 21, 30)                      # noqa: E731
DATE = HEADER.index("Date") + 1
CLOCK_TAB = "Kill Timings"
LAIR = played(when="2027-03-20", team="Shopify", name="Lair", atk="3x3", dfs="4x2", result="7x5", bans=OTHER, url=vod(10, "outrovideo1"))
VILLA = played(when="2027-02-10", team="Shopify", name="Villa", atk="3x3", dfs="4x2", result="7x5", bans=OTHER, url=vod(10, "outrovideo2"))


def dados(*blocks, blank=2) -> list:
    """As linhas da "Dados das Taticas" como o Google as guarda."""
    rows = [row for b in (*blocks, *[block()] * blank) for row in b]
    head = [t or {"v": ""} for t in HEADER]
    return [head] + [[day(v, "mm/dd/yy") if i == DATE - 1 and v else {"v": v} for i, v in enumerate(row)] for row in rows]


KNOWN = played(when="2027-02-01", team="Five Fears", name="Bank", atk="3x3", dfs="4x2", result="7x5", bans=OTHER, url=vod(10, "outrovideo3"))
OLD = block("Five Fears", "2027-02-01", "Bank", 1, WLS)


def world(*home, blocks=(OLD,), clock=None, cls=Script, **kw) -> Script:
    data = book(*(home or (LAIR, VILLA, KNOWN)), **kw)
    data["abas"][1]["linhas"] = dados(*blocks)
    if clock is not None:
        data["abas"].append(clock_tab(clock)["abas"][-1])
    return cls(data)


def tab(script, name) -> list:
    """O que se vê numa aba: o valor (ou a fórmula) e o link de cada célula, sem as linhas em branco do fim. A caixinha desmarcada
    é como a célula vazia, e a linha da "Kill Timings" em branco não conta."""
    found = next((t for t in script.sheet["abas"] if t["nome"] == name), None)
    out = []
    for row in found["linhas"] if found else ():
        cells = [c if isinstance(c, dict) else {"v": c} for c in row]
        out.append([("=" if c.get("f") else "", (c.get("f") or c["v"]) if c["v"] is not False or c.get("f") else "", c.get("link") or "")
                    for c in cells])
    empty = ("", "", "")
    while out and all(c == empty for c in out[-1]):
        out.pop()
    if name == CLOCK_TAB:
        return [[("", "", "") if i == 6 and c[0] else c for i, c in enumerate(row[:13])] for row in out[1:] if any(c != empty for c in row)]
    return out


def look(script) -> list:
    return [tab(script, name) for name in ("Outra", "Dados das Taticas", "(Scrim) Homepage", CLOCK_TAB)]


def send(script, *maps, folder, new=True, diary=None, yes=(), replace_all=False, title="vs Five Fears", times=None) -> U.Diary:
    """O envio inteiro: a "Dados das Taticas", os horários e, dos vídeos marcados, a Homepage."""
    diary = diary or U.Diary("folha", title, NOW)
    for m in maps:
        (folder / m.video).mkdir(exist_ok=True)
    items = [E.Item(m, folder / m.video, new) for m in maps]
    s = E.Sending(Oficial(URL, KEY, post=script), items, pause=0, now=NOW, diary=diary, times=times)
    s.send()
    assert (s.error, s.no_clock) == ("", "")
    if yes:
        s.confirm(yes)
    if replace_all:
        s.replace([(i, x) for i, m in enumerate(s.maps) for x in m.clashes])
    home = E.Sending(Oficial(URL, KEY, homepage=True, post=script), s.chained(), tab=E.HOMEPAGE, pause=0, now=NOW, diary=diary,
                     times=times)
    if home.maps:
        home.send()
        assert home.error == ""
        if replace_all:
            home.replace([(i, x) for i, m in enumerate(home.maps) for x in m.clashes])
    return diary


def undo(script, diary, folder) -> U.Undo:
    [found] = [x for x in U.all_sends(folder, "folha") if x.id == diary.send]
    out = U.Undo(found, lambda: Oficial(URL, KEY, post=script), lambda: Oficial(URL, KEY, homepage=True, post=script), pause=0, now=NOW)
    out.run()
    return out


def ours(name="Border", video="abcdefghijk", bans=BANS, **kw):
    """Um mapa que o programa leu, com os horários e os bans. ``video``: o id do vídeo e o nome da pasta dele."""
    return replace(live(name, vod=video, video=f"live {video}", **kw), bans=tuple(bans))


def test_three_tabs_come_back(tmp_path):
    script = world()
    before = look(script)
    diary = send(script, ours(), ours("Kafe", "bcdefghijkl", OTHER, date="2027-03-08"), folder=tmp_path)
    assert all(a != b for a, b in zip(look(script)[1:], before[1:]))
    u = undo(script, diary, tmp_path)
    assert (u.error, u.kept, u.warnings, u.left) == ("", [], [], False)
    now = look(script)
    for a, b in zip(before, now):
        assert a == b
    assert U.all_sends(tmp_path, "folha") == []


def cell_of(script, name, row, col) -> dict:
    """A célula por extenso, para mexer nela como ele mexeria."""
    rows = next(t for t in script.sheet["abas"] if t["nome"] == name)["linhas"]
    if not isinstance(rows[row - 1][col - 1], dict):
        rows[row - 1][col - 1] = {"v": rows[row - 1][col - 1]}
    return rows[row - 1][col - 1]


def edit(script, name, row, col, value) -> None:
    cell = cell_of(script, name, row, col)
    cell.pop("f", None)
    cell.pop("link", None)
    cell["v"] = value


HOME_TAB, DADOS_TAB = "(Scrim) Homepage", "Dados das Taticas"
# as colunas que ele preenche à mão em cada aba (as que não dizem de quem é a linha), e um valor para cada uma
FREE = {DADOS_TAB: {i: v for i, t in enumerate(HEADER, start=1)
                    if (v := {"Strat": "a dele", "Nome": "Gomez", "Bomb": "outra", "Tier": "S", "Ban 1 Nosso": "mai", "HIGHLIGHT": "olha"}
                        .get(t, 9 if t.endswith("Kills") else True if t.endswith("Died") else "xyz" if t.endswith("OP") else None))}}


def differ(now, wanted) -> list:
    """As células diferentes: (linha, título, a de agora, a esperada)."""
    return [(n, now[0][i][1], a[:2], b[:2]) for n, rows in enumerate(zip(now, wanted), start=1) for i, (a, b) in enumerate(zip(*rows))
            if a[:2] != b[:2]]


@pytest.mark.parametrize("seed", range(24))
def test_send_edit_at_random_and_undo(tmp_path, seed):
    """O sorteio pedido: enviar, alguém edita ao acaso nas três abas, desfazer. Tem que dar o de antes mais as edições."""
    rng = random.Random(seed)
    part = {n: {"Strat": "minha", **({"Nome": "Atom"} if rng.random() < .5 else {}), **({"W OR L": WLS[n - 1]} if rng.random() < .5 else {})}
            for n in range(1, 13) if rng.random() < .5}
    half = block("Five Fears", "2027-03-05", "Border", 2, "", part)
    mine = [LAIR, VILLA, KNOWN]
    if rng.random() < .5:                                    # (a linha da Homepage já existe, com parte dos bans)
        mine.insert(0, played(when="2027-03-05", team="Five Fears", name="Border", bans=(BANS[0], "", BANS[2]), result="", url=vod(9)))
    script = world(*mine, blocks=(OLD, half) if rng.random() < .6 else (OLD,))
    maps = [ours(), ours("Kafe", rng.choice(["abcdefghijk", "bcdefghijkl"]), OTHER, date="2027-03-08")]
    before = look(script)
    diary = send(script, *maps, folder=tmp_path)
    after = look(script)
    wanted = copy.deepcopy(before)
    # "Dados das Taticas": qualquer célula de linha usada, menos as que dizem de quem é a linha
    for _ in range(rng.choice([0, 1, 5, 20])):
        row, (col, value) = rng.randrange(2, len(after[1]) + 1), rng.choice(list(FREE[DADOS_TAB].items()))
        if row <= len(after[1]) and after[1][row - 1][col - 1][1] == value:
            continue                                         # (igual ao que o envio pôs: ninguém distingue)
        edit(script, DADOS_TAB, row, col, value)
        while len(wanted[1]) < row:
            wanted[1].append([("", "", "")] * len(HEADER))
        wanted[1][row - 1][col - 1] = ("", value, "")
    # Homepage: um ban ou o resultado
    touched = set()
    for _ in range(rng.choice([0, 0, 1, 3])):
        row, col = rng.randrange(FIRST, len(after[2]) + 1), rng.choice([*BAN_COLS, NAMES["result"]])
        edit(script, HOME_TAB, row, col, "deu")
        touched.add((row, col))
    # "Kill Timings": o relógio, a Bomb ou uma linha apagada
    for _ in range(rng.choice([0, 0, 1, 4])):
        rows = next(t for t in script.sheet["abas"] if t["nome"] == CLOCK_TAB)["linhas"]
        edit(script, CLOCK_TAB, rng.randrange(2, len(rows) + 1), rng.choice([7, 11]), "1:11")
    left = [row for row in tab(script, CLOCK_TAB) if any(v == "1:11" for _, v, _ in row)]
    edited = look(script)
    u = undo(script, diary, tmp_path)
    assert (u.error, u.warnings, u.left) == ("", [], False)
    now = look(script)
    while wanted[1] and all(c[1] == "" for c in wanted[1][-1]):
        wanted[1].pop()
    assert (len(now[1]), differ(now[1], wanted[1])) == (len(wanted[1]), [])
    assert sorted(map(str, now[3])) == sorted(map(str, before[3] + left))
    # a linha nova da Homepage em que ele mexeu fica inteira; as outras saem; na que já existia voltam só as células do envio
    icons = {c + 1 for c in BAN_COLS}
    seen = lambda row: [c for i, c in enumerate(row, start=1) if i not in icons]                    # noqa: E731
    ends = {(r[1][1], r[2][1], r[4][1]): r for r in before[2][FIRST - 1:]}
    want = []
    for row in range(FIRST, len(after[2]) + 1):
        now_row = edited[2][row - 1]
        old = ends.get((now_row[1][1], now_row[2][1], now_row[4][1]))
        his_cols = {c for r, c in touched if r == row}
        if old is not None:
            want.append([("", "deu", "") if i in his_cols else c for i, c in enumerate(old, start=1)])
        elif his_cols:
            want.append(now_row)
    assert [seen(r) for r in now[2][FIRST - 1:]] == [seen(r) for r in want]
    assert not any(row[2][1] for row in left) or any(x.tab == U.CLOCK for x in u.kept)
    assert U.all_sends(tmp_path, "folha") == []


@pytest.mark.parametrize("known", [False, True, "outro"], ids=["linha nova", "linha dele", "trocados"])
def test_the_tier_and_the_region_come_back_too(tmp_path, known):
    """Com a aba "Regiões e Tiers" preenchida: a linha nova sai inteira, e na dele o Tier e a Region voltam ao que eram (em branco, ou
    os que ele mandou trocar). O que ele escreve depois do envio fica."""
    mine = played(when="2027-03-05", team="Five Fears", name="Border", bans=(BANS[0], "", BANS[2]), result="", url=vod(9))
    half = block("Five Fears", "2027-03-05", "Border", 2, "", {n: {"Tier": 1} for n in range(1, 13)} if known == "outro" else {})
    script = world(*([mine] if known else []), LAIR, VILLA, KNOWN, blocks=(OLD, half) if known else (OLD,), titles=TITLES)
    if known == "outro":
        edit(script, HOME_TAB, FIRST, NAMES["tier"], 1)
        edit(script, HOME_TAB, FIRST, REGION, "NA")
    before = look(script)
    tags = lambda row: tuple(cell_of(script, HOME_TAB, row, c)["v"] for c in (NAMES["tier"], REGION))            # noqa: E731
    was = tags(FIRST)
    diary = send(script, ours(), folder=tmp_path, times=times("2", "EU"), replace_all=known == "outro")
    [row] = [n for n, r in enumerate(look(script)[2], start=1) if r[NAMES["map"] - 1][1] == "Border"]
    assert tags(row) == (2, "EU") and sum(r[HEADER.index("Tier")][1] == 2 for r in look(script)[1]) == 12
    kept = copy.deepcopy(script.sheet)
    u = undo(script, diary, tmp_path)
    assert (u.error, u.kept, u.warnings, u.left) == ("", [], [], False)
    assert look(script) == before
    if known:                                                # (outra vez, com ele mexendo no Tier depois do envio)
        assert tags(row) == was
        script.sheet = kept
        diary = send(script, ours("Kafe", "bcdefghijkl", OTHER, date="2027-03-08"), folder=tmp_path, times=times("3", "SA"))
        edit(script, DADOS_TAB, 26, HEADER.index("Tier") + 1, 1)
        [row] = [n for n, r in enumerate(look(script)[2], start=1) if r[NAMES["map"] - 1][1] == "Kafe"]
        assert tags(row) == (3, "SA")
        edit(script, HOME_TAB, row, NAMES["tier"], 1)
        u = undo(script, diary, tmp_path)
        assert (u.error, u.left) == ("", False) and len(u.kept) == 2
        assert tags(row) == (1, "SA")                        # (a linha em que ele mexeu fica inteira)
        assert [v for r in look(script)[1][25:] if (v := r[HEADER.index("Tier")][1]) != ""] == [1]


def test_two_sends_come_back_one_at_a_time(tmp_path):
    """O 1º envio não tinha os horários de alguns rounds nem os personagens; o 2º completou. Cada um volta sozinho."""
    script = world()
    start = look(script)
    whole = ours()
    poor = replace(whole, rounds=tuple(replace(r, moments=r.moments[:2] if r.round % 3 else (), bomb="") for r in whole.rounds))
    first = send(script, poor, folder=tmp_path, title="1")
    middle = look(script)
    second = send(script, whole, folder=tmp_path, title="2")
    assert look(script) != middle
    assert [x.title for x in U.all_sends(tmp_path, "folha")] == ["2", "1"] or len(U.all_sends(tmp_path, "folha")) == 2
    u = undo(script, second, tmp_path)
    assert (u.error, u.kept) == ("", [])
    assert look(script) == middle
    u = undo(script, first, tmp_path)
    assert (u.error, u.kept) == ("", [])
    assert look(script) == start


# --------------------------------------------------------------------------
# Os tropeços e o que alguém mudou no meio (consertos 2, 3, 4 e 6)
# --------------------------------------------------------------------------

@pytest.fixture(scope="module")
def sent(tmp_path_factory):
    """Um envio pronto nas três abas: (a planilha de antes, a de depois, o diário, a pasta). Cada teste usa uma cópia."""
    folder = tmp_path_factory.mktemp("lives")
    script = world(played(when="2027-03-05", team="Five Fears", name="Border", bans=(BANS[0], "", BANS[2])), LAIR, KNOWN)
    start = copy.deepcopy(script.sheet)
    diary = send(script, ours(), ours("Kafe", "bcdefghijkl", OTHER, date="2027-03-08"), folder=folder)
    return start, script.sheet, diary, folder


@pytest.fixture
def after(sent, tmp_path):
    """(o script com o envio feito, o que se via antes, o diário, a pasta)"""
    start, done, diary, folder = sent
    shutil.copytree(folder, tmp_path / "lives")
    return Script(copy.deepcopy(done)), look(Script(copy.deepcopy(start))), diary, tmp_path / "lives"


def row_of(script, name) -> int:
    """A linha da Homepage com este mapa."""
    return next(i for i, r in enumerate(script.home["linhas"], start=1) if i >= FIRST and isinstance(r[4], dict) and r[4]["v"] == name)


@pytest.mark.parametrize("name, times", [("setValues", 1), ("setValue", 2), ("flush", 1), ("sort", 1), ("getValues", 2)])
def test_a_google_hiccup_is_tried_again(after, name, times):
    """Conserto 2: um tropeço no meio não deixa o desfazer pela metade."""
    script, before, diary, folder = after

    class Hiccup(Script):
        n = 0

        def __call__(self, url, body, timeout):
            if '"gravar' in body.decode() or '"tirar_homepage' in body.decode():
                self.n += 1
                self.faults = {"do_metodo": {"nome": name, "vez": 1, "seguidas": 9}} if self.n <= times else {}
            else:
                self.faults = {}
            return super().__call__(url, body, timeout)

    script = Hiccup(script.sheet)
    u = undo(script, diary, folder)
    for _ in range(3):                                       # ("Tentar de novo")
        if u.error or u.left:
            assert U.all_sends(folder, "folha")
            u = undo(script, diary, folder)
    assert (u.error, u.left) == ("", False)
    assert look(script) == before
    assert U.all_sends(folder, "folha") == []


def test_a_protected_cell_stays_and_the_rest_comes_back(after):
    """Conserto 2: só a célula recusada fica, o envio continua na lista e "Tentar de novo" termina quando ela é liberada."""
    script, before, diary, folder = after
    col = HEADER.index("Bomb") + 1
    cell_of(script, DADOS_TAB, 20, col)["protegida"] = True
    cell_of(script, HOME_TAB, row_of(script, "Border"), BAN_COLS[1])["protegida"] = True
    u = undo(script, diary, folder)
    assert u.error == "" and u.left and [x.refused for x in u.kept] == [True, True]
    assert {x.tab for x in u.kept} == {U.HOME, U.DADOS}
    [again] = U.all_sends(folder, "folha")
    assert again.tried
    now = look(script)
    assert differ(now[1], before[1] + [[("", "", "")] * len(HEADER)] * 30) == [(20, "Bomb", ("", "(Border) Armory"), ("", ""))]
    del cell_of(script, DADOS_TAB, 20, col)["protegida"], cell_of(script, HOME_TAB, row_of(script, "Border"), BAN_COLS[1])["protegida"]
    u = undo(script, diary, folder)
    assert (u.error, u.left, u.kept) == ("", False, [])
    assert look(script) == before and not U.all_sends(folder, "folha")


def test_his_icon_formulas_in_another_line_stay(after):
    """Conserto 3: depois do envio ele apagou o ban e pôs a fórmula do ícone em outra linha. Ela é dele, e fica."""
    script, before, diary, folder = after
    row, col = row_of(script, "Lair"), BAN_COLS[4] + 1
    edit(script, HOME_TAB, row, col - 1, "")
    cell_of(script, HOME_TAB, row, col)["f"] = f"=ICONE(MINHA{row})"
    kafe = row_of(script, "Border")
    cell_of(script, HOME_TAB, kafe, BAN_COLS[1] + 1)["f"] = "=OUTRA(1)"
    u = undo(script, diary, folder)
    assert (u.error, u.left) == ("", False)
    now = tab(script, HOME_TAB)
    assert now[row_of(script, "Lair") - 1][col - 1][1].startswith("=ICONE(MINHA")
    assert now[row_of(script, "Border") - 1][BAN_COLS[1]][1] == "=OUTRA(1)"


def test_a_typed_bomb_stays_with_a_warning(after):
    """Conserto 4: a Bomb que ele digitou na Kill Timings depois do envio é dele. A linha fica, e a janela diz."""
    script, before, diary, folder = after
    edit(script, CLOCK_TAB, 3, U.BOMB + 1, "(Border) Tellers")
    u = undo(script, diary, folder)
    assert (u.error, u.left) == ("", False)
    now = tab(script, CLOCK_TAB)
    assert len(now) == 1 and now[0][U.BOMB][1] == "(Border) Tellers"
    [kept] = u.kept
    assert kept.tab == U.CLOCK and not kept.refused and "Bomb" in kept.text
    assert look(script)[:3] == before[:3]


def test_the_bomb_of_the_formula_changes_alone(tmp_path):
    """A Bomb "?" da Kill Timings é a fórmula que copia a da outra aba: ela mudou sozinha, e a linha sai. A Bomb que ele pôs na
    "Dados das Taticas" fica lá."""
    script = world()
    before = look(script)
    changes = {n: {"bomb": "?"} for n in range(1, 13)}
    diary = send(script, ours(changes=changes), folder=tmp_path)
    clock = next(t for t in script.sheet["abas"] if t["nome"] == CLOCK_TAB)["linhas"]
    linked = [row for row in clock[1:] if row[U.BOMB].get("f")]
    assert len(linked) == 60
    col = HEADER.index("Bomb") + 1
    edit(script, DADOS_TAB, 14, col, "(Border) Tellers")
    for row in linked[:5]:
        row[U.BOMB]["v"] = "(Border) Tellers"
    u = undo(script, diary, tmp_path)
    assert (u.error, u.left) == ("", False) and [x.tab for x in u.kept] == [U.DADOS]
    assert tab(script, DADOS_TAB)[13][col - 1][1] == "(Border) Tellers" and tab(script, CLOCK_TAB) == []
    edit(script, DADOS_TAB, 14, col, "")
    assert look(script) == before


def test_an_old_script_undoes_nothing(after):
    """Conserto 6: o código do Google é de antes: nada é desfeito, e a janela diz o que fazer."""
    script, _, diary, folder = after
    now = look(script)
    script.code = script.code.replace("var VERSAO = 6", "var VERSAO = 5").replace("const VERSAO = 6", "const VERSAO = 5")
    assert script.ask(acao="ler_homepage")["versao"] == 5
    u = undo(script, diary, folder)
    assert u.code == "versao" and u.error.startswith("não desfiz nada") and "Ligação com a planilha..." in u.error
    assert look(script) == now and not u.changed
    assert len(U.all_sends(folder, "folha")) == 1


@pytest.mark.parametrize("name, order", [(HOME_TAB, "sort"), (DADOS_TAB, "insert"), (CLOCK_TAB, "sort")])
def test_lines_that_moved_are_found(after, name, order):
    """A linha é achada pelo dia, time, mapa, round e link, e não pelo número."""
    script, before, diary, folder = after
    lines = next(t for t in script.sheet["abas"] if t["nome"] == name)["linhas"]
    head = FIRST - 1 if name == HOME_TAB else 1
    at = {HOME_TAB: 1, DADOS_TAB: 3, CLOCK_TAB: 0}[name]
    if order == "sort":
        used = [r for r in lines[head:] if isinstance(r[2], dict) and r[2]["v"]]
        lines[head:head + len(used)] = used[::-1]
        for n, row in enumerate(used[::-1], start=FIRST) if name == HOME_TAB else ():
            for c in BAN_COLS:                               # (como o Google faz: a fórmula de cada linha olha para ela)
                if row[c].get("f"):
                    row[c]["f"] = re.sub(r"([A-Z]+)\d+;", rf"\g<1>{n};", row[c]["f"])
    else:
        lines[head:head] = [copy.deepcopy(lines[-1]) for _ in range(3)]
        for row in lines[head:head + 3]:
            row[at] = {"v": "minha"}
    u = undo(script, diary, folder)
    assert (u.error, u.kept, u.left) == ("", [], False)
    now = look(script)
    if order == "insert":
        assert [r[at][1] for r in now[1][1:4]] == ["minha"] * 3
        now[1][1:4] = []
    if name == HOME_TAB:
        assert sorted(str([c[0] or c[1] for c in r]) for r in now[2]) == sorted(str([c[0] or c[1] for c in r]) for r in before[2])
    else:
        assert now == before


@pytest.mark.parametrize("lost", [1, 2, 3, 4])
def test_a_lost_reply_while_sending_is_still_undone(tmp_path, lost):
    """O Google gravou e a resposta se perdeu: o diário tem a gravação, e a planilha diz se ela entrou."""
    class Lost(Script):
        n = 0

        def __call__(self, url, body, timeout):
            out = super().__call__(url, body, timeout)
            if '"gravar' in body.decode():
                self.n += 1
                if self.n == lost:
                    raise OSError("caiu a rede")
            return out

    script = world(cls=Lost)
    before = look(script)
    diary = send(script, ours(), ours("Kafe", "bcdefghijkl", OTHER, date="2027-03-08"), folder=tmp_path)
    u = undo(script, diary, tmp_path)
    assert (u.error, u.kept, u.left) == ("", [], False)
    assert look(script) == before


@pytest.mark.parametrize("lost", [1, 2, 3, 4])
def test_a_lost_reply_while_undoing(after, lost):
    script, before, diary, folder = after

    class Lost(Script):
        n = 0

        def __call__(self, url, body, timeout):
            out = super().__call__(url, body, timeout)
            if '"desfazer":true' in body.decode().replace(" ", "") or '"tirar_homepage' in body.decode():
                self.n += 1
                if self.n == lost:
                    raise OSError("caiu a rede")
            return out

    script = Lost(script.sheet)
    u = undo(script, diary, folder)
    assert (u.error, u.kept, u.left) == ("", [], False)
    assert look(script) == before


def test_replaced_values_come_back_as_they_were(tmp_path):
    """As sobreposições que ele mandou trocar voltam ao que ele tinha escrito, com o texto do link."""
    his_rounds = {n: {"Nome": "Atom", "W OR L": WLS[n - 1], "Atom Kills": 7, "Bomb": "(Border) Tellers",
                      "OPK OR OPD": "OPK"} for n in (1, 2, 3)}
    mine = played(when="2027-03-05", team="Five Fears", name="Border", bans=OTHER, result="9x3", url=vod(9))
    script = world(LAIR, mine, KNOWN, blocks=(OLD, block("Five Fears", "2027-03-05", "Border", 1, WLS, his_rounds)))
    cell_of(script, HOME_TAB, row_of(script, "Border"), NAMES["link"])["v"] = "o vídeo"
    before = look(script)
    diary = send(script, ours(), folder=tmp_path, replace_all=True)
    now = look(script)
    assert "Tellers" not in str(now[1][13:]) and "9x3" not in str(now[2])
    u = undo(script, diary, tmp_path)
    assert (u.error, u.kept, u.left) == ("", [], False)
    assert look(script) == before


def test_a_new_line_he_changed_stays_whole(after):
    script, before, diary, folder = after
    row = row_of(script, "Kafe")
    cell_of(script, HOME_TAB, row, NAMES["tier"])["v"] = "S"
    line_now = tab(script, HOME_TAB)[row - 1]
    u = undo(script, diary, folder)
    assert (u.error, u.left) == ("", False)
    [kept] = u.kept
    assert kept.tab == U.HOME and "Tier" in kept.text and "ficou inteira" in kept.text
    assert tab(script, HOME_TAB)[row_of(script, "Kafe") - 1] == line_now
    assert look(script)[1] == before[1]


def counted(script, name, **other) -> int:
    """A linha com as contas que as fórmulas dos títulos da planilha dele enchem ("our points" e as outras); ``other``: o que ele mudou."""
    row = row_of(script, name)
    sides = [[int(n) for n in script.value(row, side).split("x")] for side in ("atk", "def")]
    won, lost = (sum(side[i] for side in sides) for i in (0, 1))
    final = "W" if won > lost else "L" if won < lost else "T"
    for col, title, value in ((6, "our points", sides[0][0]), (7, "Enemy Points", sides[0][1]), (21, "our points", sides[1][0]),
                              (22, "Enemy Points", sides[1][1]), (37, "W L T", final)):
        cell_of(script, HOME_TAB, FIRST - 1, col).update(v=title, f='={"título"; ARRAYFORMULA(H7:H)}')
        cell_of(script, HOME_TAB, row, col)["v"] = other.get(f"c{col}", value)
    return row


def test_the_counts_of_the_title_formulas_are_not_his(after):
    """As contas do placar, que a fórmula do título enche, não são coisa dele: a linha nova sai (01/01/2027, na cópia dele)."""
    script, before, diary, folder = after
    counted(script, "Kafe")
    u = undo(script, diary, folder)
    assert (u.error, u.kept, u.left, u.lines) == ("", [], False, 1)
    assert not [r for r in script.home["linhas"][FIRST - 1:] if isinstance(r[4], dict) and r[4]["v"] == "Kafe"]
    for row in range(FIRST, len(script.home["linhas"]) + 1):           # (a planilha de mentira não refaz a conta quando o placar some)
        for col in (6, 7, 21, 22, 37):
            edit(script, HOME_TAB, row, col, "")
    now, was = look(script), before
    assert (now[1], now[2][FIRST - 1:], now[3]) == (was[1], was[2][FIRST - 1:], was[3])


@pytest.mark.parametrize("col, value, title", [(6, 1, "our points"), (22, 5, "Enemy Points"), (37, "?", "W L T")])
def test_a_count_he_typed_over_keeps_the_line(after, col, value, title):
    script, _, diary, folder = after
    counted(script, "Kafe", **{f"c{col}": value})
    u = undo(script, diary, folder)
    [kept] = u.kept
    assert kept.text.endswith(f"({title})") and row_of(script, "Kafe")


@pytest.mark.parametrize("minutes, error", [(5, ""), (60, "ocupado")])
def test_a_busy_google_is_waited_for(after, minutes, error):
    """O pedido de antes ainda roda no Google (até 6 min): o desfazer espera por ele, e não para sempre."""
    script, before, diary, folder = after
    time, said = [0.0], []

    def post(url, body, timeout):
        time[0] += 23
        if time[0] < minutes * 60:
            return b'{"ok": false, "erro": "ocupado", "mensagem": "outra"}'
        return script(url, body, timeout)

    [found] = [x for x in U.all_sends(folder, "folha") if x.id == diary.send]
    u = U.Undo(found, lambda: Oficial(URL, KEY, post=post), lambda: Oficial(URL, KEY, homepage=True, post=post), pause=0, now=NOW,
               say=said.append, clock=lambda: time[0])
    u.run()
    assert (u.code, u.left, time[0] < 600) == (error, bool(error), True)
    assert any("terminando o pedido de antes" in x for x in said)
    assert error or look(script)[1:] == before[1:]


def test_the_diary_keeps_no_address_of_the_sheet(sent):
    from test_oficial_rede import SHEET
    *_, folder = sent
    text = "".join(p.read_text(encoding="utf-8") for p in folder.glob(f"*/{U.DIARY_FILE}"))
    assert text and SHEET not in text and KEY not in text and URL not in text
    mark = U.sheet_mark(SHEET)
    assert len(mark) == 12 and mark not in SHEET and U.sheet_mark("") == ""


def test_a_send_of_another_sheet_is_not_in_the_list(sent):
    _, _, diary, folder = sent
    assert U.all_sends(folder, "outra") == [] and [x.id for x in U.all_sends(folder, "folha")] == [diary.send]
    [x] = U.all_sends(folder, "folha")
    assert x.maps == ["Five Fears 03/05 Border", "Five Fears 03/08 Kafe"]
    assert x.when.startswith("2027-03-06")


def test_half_a_line_in_the_diary_is_skipped(tmp_path):
    (tmp_path / U.DIARY_FILE).write_text('{"envio":"a","op":1,"estado":"indo","aba":"dados","linhas":[],"celulas":[[2,1,"T","","x"]]}\n{"envio":"a","op', "utf-8")
    [x] = U.read_diary(tmp_path)
    assert x.id == "a" and len(x.ops) == 1


def test_the_undone_homepage_line_is_not_remembered_as_sent(after):
    """Desfeita, a linha não conta mais como "já foi": enviar de novo a põe de novo."""
    script, before, diary, folder = after
    u = undo(script, diary, folder)
    assert not u.left
    items = [E.Item(m, folder / m.video, True) for m in (ours(), ours("Kafe", "bcdefghijkl", OTHER, date="2027-03-08"))]
    again = E.Sending(Oficial(URL, KEY, homepage=True, post=script), items, tab=E.HOMEPAGE, pause=0, now=NOW)
    again.send()
    assert again.error == "" and row_of(script, "Kafe") and not any(m.left or m.waiting for m in again.maps)


# --------------------------------------------------------------------------
# A prévia (``propose`` e ``record``)
# --------------------------------------------------------------------------

def preview(script, *maps, folder, new=True, times=None) -> E.Sending:
    """Um envio parado na prévia, com a Homepage da scrim nova."""
    for m in maps:
        (folder / m.video).mkdir(exist_ok=True)

    def homes(items):
        return E.Sending(Oficial(URL, KEY, homepage=True, post=script), items, tab=E.HOMEPAGE, pause=0, now=NOW,
                         dados=Oficial(URL, KEY, post=script).read, times=times)

    s = E.Sending(Oficial(URL, KEY, post=script), [E.Item(m, folder / m.video, new) for m in maps], pause=0, now=NOW, homes=homes,
                  diary=U.Diary("folha", "t", NOW), times=times)
    s.propose()
    return s


@pytest.mark.parametrize("known", [None, times("2", "EU")], ids=["", "tier e region"])
def test_the_preview_is_what_is_recorded(tmp_path, known):
    """O que a prévia mostra nas três abas é o que o "Gravar" põe."""
    script = world(titles=TITLES)
    before = look(script)
    s = preview(script, ours(), ours("Kafe", "bcdefghijkl", OTHER, date="2027-03-08"), folder=tmp_path, times=known)
    assert s.preview and look(script) == before and not list(tmp_path.glob("*/*"))
    wanted = {(c.row, c.col): c.after for m in s.maps for c in m.left}
    lines, home = [m.clock_will for m in s.maps], s.home
    home_wanted = [sorted((c.title, str(c.after)) for c in m.left) for m in home.maps]
    assert sum(t in ("Tier", "Region") for m in home_wanted for t, _ in m) == (4 if known else 0)
    s.record()
    assert not s.preview and s.error == "" and sum(m.filled for m in s.maps) == len(wanted) == 372 + (24 if known else 0)
    assert [m.clock_new for m in s.maps] == lines == [60, 60]
    assert home.preview
    home.record()
    assert not home.preview and home.error == "" and [m.filled for m in home.maps] == [len(x) for x in home_wanted]
    again = preview(script, ours(), ours("Kafe", "bcdefghijkl", OTHER, date="2027-03-08"), folder=tmp_path, times=known)
    assert not again.preview and not again.home.preview and again.todo is False


def test_an_answer_in_the_preview_goes_with_the_record(tmp_path):
    """Sem a marca, o mapa novo pergunta na prévia. A resposta vai com o "Gravar"; sem ela, o mapa fica de fora."""
    script = world()
    before = look(script)
    s = preview(script, ours(), ours("Kafe", "bcdefghijkl", OTHER, date="2027-03-08"), folder=tmp_path, new=False)
    assert s.waiting == [0, 1] and s.preview and s.home is None
    s.record([0])
    assert s.waiting == [1] and not s.preview and s.maps[0].filled and not s.maps[1].filled
    assert [x.out.map for x in s.chained()] == ["Border"]
    u = undo(script, s.diary, tmp_path)
    assert u.kept == [] and look(script) == before


def test_an_answer_is_asked_again_if_the_sheet_changed(tmp_path):
    script = world()
    s = preview(script, ours(), folder=tmp_path, new=False)
    lines = next(t for t in script.sheet["abas"] if t["nome"] == DADOS_TAB)["linhas"]
    lines.insert(1, [{"v": ""} for _ in lines[1]])
    before = look(script)
    s.record([0])
    assert s.moved and s.preview and s.waiting == [0] and look(script) == before
    s.record([0])
    assert not s.moved and not s.waiting and s.maps[0].filled


@pytest.mark.parametrize("fails", ["read", "write"])
def test_a_failure_in_the_record_keeps_the_answers(tmp_path, fails):
    """A internet cai: antes de gravar, a prévia continua; no meio, "Tentar de novo" termina."""
    class Down(Script):
        down = False

        def __call__(self, url, body, timeout):
            if self.down and ('"gravar"' in body.decode()) == (fails == "write"):
                raise ConnectionRefusedError("sem internet")
            return super().__call__(url, body, timeout)

    script = world(cls=Down)
    before = look(script)
    s = preview(script, ours(), folder=tmp_path, new=False)
    script.down = True
    s.record([0])
    assert s.error and look(script) == before and s.preview is (fails == "read")
    script.down = False
    if s.preview:
        assert s.waiting == [0]
        s.record([0])
    else:
        s.retry([0])
    assert s.error == "" and s.maps[0].filled


def test_lines_out_of_order_of_an_old_send_are_in_the_preview(tmp_path):
    """O envio de antes gravou a linha e não conseguiu pô-la no lugar: a prévia seguinte diz, e o "Gravar" a põe."""
    script = world(LAIR, VILLA)
    items = [E.Item(ours(), tmp_path / "live", True)]
    (tmp_path / "live").mkdir()
    make = lambda: E.Sending(Oficial(URL, KEY, homepage=True, post=script), items, tab=E.HOMEPAGE, pause=0, now=NOW)       # noqa: E731
    s = make()
    s._in_order = lambda: None
    s.send()
    if s.waiting:
        s.confirm([0])
    s = make()
    s.propose()
    assert s.unordered and s.preview and not any(m.left for m in s.maps)
    s.record()
    assert not s.preview and s.error == ""
    s = make()
    s.propose()
    assert not s.unordered and not s.preview


# ---- o Google cai, ou alguém mexe nas linhas, no meio de um pedido do desfazer

class FailsOnce(Script):
    """O script com ``fault`` no primeiro pedido ``target``."""

    target, fault, total, log = "", None, 0, []

    def __call__(self, url, body, timeout):
        mine = f'"{self.target}"' in body.decode()
        self.faults, self.fault = (self.fault or {}, None) if mine else ({}, self.fault)
        out = super().__call__(url, body, timeout)
        if mine:
            self.total, self.log = max((self.total, self.log), (sum(self.calls.values()), list(self.order)))
        return out


def home_lines(rows) -> list[str]:
    """As linhas da tabela da Homepage, em qualquer ordem, sem o número da linha que a fórmula do ícone cita."""
    return sorted(str([("ICONE" if "ICONE" in str(c[1]) else c[1], c[2]) for c in r[:40]]) for r in rows if r[2][1] and r[4][1])


@pytest.fixture(scope="module")
def whole_send(tmp_path_factory):
    """(a pasta, o diário, a planilha de antes, a de depois, chamadas ao Google por pedido do desfazer): a linha de Border já existia
    na Homepage, com ícones; a de Kafe é nova e fica no meio da tabela."""
    folder = tmp_path_factory.mktemp("envio")
    script = world(LAIR, played(when="2027-03-05", team="Five Fears", name="Border", bans=(BANS[0], "", BANS[2])), KNOWN)
    before = look(script)
    diary = send(script, ours(), ours("Kafe", "bcdefghijkl", OTHER, date="2027-03-08"), folder=folder)
    calls = {}
    for target in ("tirar_homepage", "gravar_homepage", "gravar_relogio", "gravar"):
        other = FailsOnce(copy.deepcopy(script.sheet))
        other.target = target
        shutil.copytree(folder, copied := tmp_path_factory.mktemp(target) / "envio")
        undo(other, diary, copied)
        assert look(other) == before
        calls[target] = other.total
        calls[target, "ordem"] = other.log
    return folder, diary, before, script.sheet, calls


# (O limite de toda gravação do script, também a do envio: a linha que alguém põe no instante entre a conferência e a escrita do
# "gravar" não é vista, porque o Google não tem trava contra gente. Só a "tirar_homepage" e a de ordenar conferem de novo depois.)
@pytest.mark.parametrize("part", (0.35, 0.6, 0.8, 0.97))
@pytest.mark.parametrize("target,what", [
    *((target, what) for target in ("tirar_homepage", "gravar_homepage", "gravar_relogio", "gravar") for what in ("falhou uma vez", "caiu")),
    ("tirar_homepage", "insere"), ("tirar_homepage", "apaga")])
def test_a_failure_in_the_middle_of_undoing(whole_send, tmp_path, target, what, part):
    """Repetindo até acabar, tudo volta. A linha que alguém pôs ou tirou na Homepage bem na hora continua posta ou tirada."""
    folder, diary, before, after, calls = whole_send
    at = max(1, round(calls[target] * part))
    script = FailsOnce(copy.deepcopy(after))
    script.target = target
    row = {str(NAMES["day"]): day("2027-03-15", "mm/dd/yy"), str(NAMES["team"]): {"v": "ACME"}, str(NAMES["map"]): {"v": "Villa"}}
    script.fault = {"falhou uma vez": {"queda": {"chamada": at, "seguidas": 1}}, "caiu": {"queda": {"chamada": at, "seguidas": 9999}},
                    "insere": {"mexe": {"antes_da": at, "aba": 2, "insere": FIRST + 1, "celulas": row}},
                    "apaga": {"mexe": {"antes_da": at, "aba": 2, "apaga": FIRST + 3}}}[what]
    shutil.copytree(folder, tmp_path / "envio")
    for _ in range(3):
        done = undo(script, diary, tmp_path / "envio")
        if not done.error and not done.left:
            break
    assert not done.error and not done.left and not done.kept
    now, was = look(script), before
    assert now[:2] == was[:2] and now[3] == was[3]
    new, old = home_lines(now[2]), home_lines(was[2])
    if what == "insere":
        assert [x for x in new if "ACME" not in x] == old and len(new) == len(old) + 1
    elif what == "apaga":
        assert len(new) == len(old) - 1 and set(new) < set(old) or new == old and target == "tirar_homepage"    # (a que saiu era a do envio)
    else:
        assert new == old


@pytest.mark.parametrize("what", ("insere", "apaga"))
def test_a_row_moves_while_the_line_is_erased(whole_send, tmp_path, what):
    """Uma linha entra ou sai no instante em que a do envio é apagada: a vizinha que ficou em branco (ou pela metade) volta inteira."""
    folder, diary, before, after, calls = whole_send
    erased = [n for n, name in enumerate(calls["tirar_homepage", "ordem"], start=1) if name == "clearContent"]
    row = {str(NAMES["day"]): day("2027-03-15", "mm/dd/yy"), str(NAMES["team"]): {"v": "ACME"}, str(NAMES["map"]): {"v": "Villa"}}
    for at in range(erased[0] - 2, erased[-1] + 3):
        script = FailsOnce(copy.deepcopy(after))
        script.target = "tirar_homepage"
        script.fault = {"mexe": {"antes_da": at, "aba": 2, what: FIRST + 1, **({"celulas": row} if what == "insere" else {})}}
        shutil.copytree(folder, tmp_path / str(at))
        done = undo(script, diary, tmp_path / str(at))
        assert not done.error and not done.left, at
        new, old = home_lines(look(script)[2]), home_lines(before[2])
        if what == "insere":
            assert [x for x in new if "ACME" not in x] == old and len(new) == len(old) + 1, at
        else:
            assert len(new) == len(old) - 1 and set(new) < set(old), at


def test_the_preview_does_not_fix_the_days_and_record_does(whole_send, tmp_path):
    """Um desfazer parou no meio da ordenação: os dias ficaram com a marca do script. A prévia só diz; o "Gravar" arruma."""
    folder, diary, _, after, calls = whole_send
    shutil.copytree(folder, tmp_path / "envio")
    for part in (0.5, 0.6, 0.7):
        script = FailsOnce(copy.deepcopy(after))
        script.target, script.fault = "tirar_homepage", {"queda": {"chamada": round(calls["tirar_homepage"] * part), "seguidas": 9999}}
        client = Oficial(URL, KEY, homepage=True, post=script)
        home = H.Home.from_reply(client.read())
        table = [[home.get(x.start, name) for name in ("day", "team", "map")] for x in home.blocks]
        row = next(x.start for x in home.blocks if home.get(x.start, "map") == "Kafe")
        with pytest.raises(OficialError):
            client.remove_lines(table, [(row, [home.cell(row, c) for c in range(1, len(home.header) + 1)], False)])
        if H.Home.from_reply(client.read()).halfway:
            break
    else:
        raise AssertionError("nenhuma queda deixou os dias com a marca")
    held = look(script)
    (tmp_path / "live").mkdir()
    items = [E.Item(ours("Kafe", "bcdefghijkl", OTHER, date="2027-03-08"), tmp_path / "live", True)]
    s = E.Sending(Oficial(URL, KEY, homepage=True, post=script), items, tab=E.HOMEPAGE, pause=0, now=NOW)
    s.propose()
    assert s.preview and s.unordered and look(script) == held
    s.record()
    assert s.error == "" and not H.Home.from_reply(client.read()).halfway
