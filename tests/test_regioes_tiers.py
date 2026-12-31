"""Regiões e Tiers: os períodos de cada time, o arquivo e o que vai para a planilha. Os times são inventados; o script do Google é
o de verdade, rodado em Node contra uma planilha de mentira."""

from __future__ import annotations

import copy
import datetime as dt
import re

import pytest
import test_homepage as home_tests
from test_homepage import FEARS, FIRST, NAMES, SSG, Script, book, his, line, ours, request
from test_homepage import read as read_home
from test_homepage import sending as send_home
from test_oficial import HEADER, WLS, block, map_out
from test_oficial_rede import KEY, URL, Google, needs_node

from r6rounds import homepage as H
from r6rounds import oficial as O
from r6rounds import oficial_envio as E
from r6rounds import regioes_tiers as R
from r6rounds.oficial_rede import UPDATE_TAGS, Oficial
from r6rounds.regioes_tiers import Period, Team, Times, TimesProblem

D = dt.date
REGION = 39                                    # a coluna Region da Homepage inventada (ao lado do link)
TITLES = {**home_tests.TITLES, REGION: "Region"}
GAME = D(2027, 3, 5)                           # o dia do jogo de ``ours()`` e de ``map_out()``


def times(tier="2", region="EU", name="Five Fears") -> Times:
    team = Team(name)
    if tier:
        team.put("tier", tier)
    if region:
        team.put("region", region)
    return Times([team])


# --------------------------------------------------------------------------
# Os períodos
# --------------------------------------------------------------------------

def test_the_period_of_the_day_of_the_game_is_the_one_that_counts():
    """O caso que ele contou: tier 1 até outro dia, tier 2 dali em diante."""
    team = Team("Os Packers")
    team.put("tier", "1")
    team.put("tier", "2", D(2027, 3, 5))
    t = Times([team])
    assert [t.tier("os packers", day) for day in (D(2020, 1, 1), D(2027, 3, 4), D(2027, 3, 5), D(2030, 1, 1))] == [1, 1, 2, 2]
    assert team.now("tier") == "2" and t.region("Os Packers", GAME) == "" and t.tier("Outro", GAME) is None
    # os períodos entram em qualquer ordem, e o do meio não mexe nos outros
    team.put("tier", "3", D(2026, 12, 1))
    assert [p.value for p in team.tier] == ["1", "3", "2"] and t.tier("Os Packers", D(2027, 1, 1)) == 3
    # sem o dia, corrige o de agora e deixa a data dele; no mesmo dia, troca
    team.put("tier", "1")
    assert team.tier[-1] == Period(D(2027, 3, 5), "1")
    team.put("tier", "2", D(2027, 3, 5))
    assert len(team.tier) == 3 and team.tier[-1].value == "2"
    with pytest.raises(TimesProblem):
        team.set_periods("tier", [Period(None, "1"), Period(None, "2")])
    with pytest.raises(TimesProblem):
        team.set_periods("tier", [Period(GAME, "1"), Period(GAME, "2")])
    # o jogo de antes do primeiro período não tem resposta: nada é deduzido
    team.set_periods("tier", [Period(GAME, "1")])
    assert t.tier("Os Packers", GAME - dt.timedelta(days=1)) is None


def test_what_he_types():
    today = D(2027, 3, 6)
    for text, day in (("", None), ("sempre", None), ("11/20/26", D(2026, 11, 20)), ("1/5/2027", D(2027, 1, 5)),
                      ("11/20", D(2026, 11, 20)), ("3/6", today), (" 03-05-27 ", GAME)):
        assert R.read_day(text, today) == day, text
    for text in ("20/11/26", "ontem", "2/30/26", "11", "1/1/1999", "2/30"):
        with pytest.raises(TimesProblem):
            R.read_day(text, today)
    assert (R.day_text(GAME), R.day_text(None)) == ("03/05/27", "sempre")
    assert [R.clean("region", v) for v in ("eu", " Mena ", "Ásia Central")] == ["EU", "MENA", "Ásia Central"]
    for kind, value in (("tier", "4"), ("tier", ""), ("tier", "S"), ("region", ""), ("region", "=1+1"), ("region", "x" * 21),
                        ("region", "5")):
        with pytest.raises(TimesProblem):
            R.clean(kind, value)


def test_teams_are_found_by_the_name_and_added_once():
    t = Times()
    assert t.learn(["Five Fears", "five  fears", "", "Not Played", "Shopify", "Shopify Academy"]) == 3 and not t
    assert t.find("FIVE FEARS").name == "Five Fears" and t.find("Shopify Academy").name == "Shopify Academy"
    new = t.add("  Time Novo ")
    assert new.manual and t.find("time novo") is new
    for name in ("", "--", "Time NOVO", "five fears"):
        with pytest.raises(TimesProblem):
            t.add(name)
    new.put("region", "Lua")
    t.find("Shopify").put("tier", "1")
    assert t and t.regions == [*R.REGIONS, "Lua"]
    # a planilha lida inteira: sai o que não está mais lá e não tem nada escrito; o posto à mão e o que ele preencheu ficam
    assert t.learn(["Five Fears"], whole=True) == 0
    assert sorted(x.name for x in t.teams) == ["Five Fears", "Shopify", "Time Novo"]
    assert t.learn([], whole=True) == 0 and len(t.teams) == 3
    t.learn(["Time Novo"])
    assert not new.manual


def test_a_team_added_by_hand_does_not_change_how_the_title_is_read():
    """O time que ele põe na aba não entra no reconhecimento do título do vídeo."""
    from r6rounds import answers

    before = copy.deepcopy({k: v for k, v in vars(answers).items() if isinstance(v, (dict, set, list, tuple, frozenset))
                            and not k.startswith("__")})
    Times().add("Time Bem Novo")
    assert all(getattr(answers, k) == v for k, v in before.items())


# --------------------------------------------------------------------------
# O arquivo
# --------------------------------------------------------------------------

def test_the_file_keeps_everything_and_never_loses_it(tmp_path):
    file = tmp_path / "pasta" / R.FILE
    assert not R.load(file) and R.load(file).teams == []
    t = times("1", "NA")
    t.teams[0].put("tier", "2", GAME)
    t.add("Novo")
    t.home_region = False
    R.save(t, file)
    again = R.load(file)
    assert again.teams == t.teams and again.home_region is False
    t.teams[0].put("region", "SA", GAME)
    R.save(t, file)
    assert not list(file.parent.glob("*.tmp"))
    # estragado: fica guardado ao lado, e vale a cópia da vez anterior
    file.write_text('{"formato": 1, "times": [{"no', encoding="utf-8")
    old = R.load(file)
    assert old.teams == again.teams and (file.parent / "regioes_tiers_estragado.json").exists()
    for broken in ("[]", "null", '{"formato": 1, "times": [{"nome": "X", "tier": [{"desde": "ontem", "valor": "1"}], "regiao": []}]}',
                   '{"formato": 1, "times": [{"nome": "X", "tier": [{"desde": "", "valor": "9"}], "regiao": []}]}'):
        file.write_text(broken, encoding="utf-8")
        assert R.load(file).teams == again.teams
    # de uma versão mais nova: não abre, e ninguém grava por cima
    file.write_text('{"formato": 2, "times": []}', encoding="utf-8")
    with pytest.raises(TimesProblem):
        R.load(file)
    assert file.read_text(encoding="utf-8") == '{"formato": 2, "times": []}'


def test_a_file_that_does_not_open_or_save_says_so(tmp_path, monkeypatch):
    file = tmp_path / R.FILE
    file.mkdir()                                # (não é um arquivo: abrir e gravar falham)
    with pytest.raises(TimesProblem):
        R.load(file)
    with pytest.raises(TimesProblem):
        R.save(times(), file)


# --------------------------------------------------------------------------
# A Homepage
# --------------------------------------------------------------------------

def tags(script, row=FIRST) -> tuple:
    return script.value(row, "tier"), script.value(row, REGION)


@needs_node
def test_the_new_line_of_the_homepage_gets_the_tier_and_the_region():
    script = Script(book(SSG, FEARS, titles=TITLES))
    s = send_home(script, ours(), times=times())
    s.send()
    assert (s.error, s.left, s.clashes, s.notices) == ("", 0, [], []) and tags(script, FIRST) == (2, "EU")
    assert tags(script, FIRST + 1) == tags(script, FIRST + 2) == ("", "")          # as linhas dos outros jogos ficam
    before = home_tests.shape(script)
    again = send_home(script, ours(), times=times())
    again.send()
    assert not again.filled and home_tests.shape(script) == before


@needs_node
def test_without_the_tab_filled_nothing_changes():
    """Nenhum time preenchido (ou nenhum arquivo): o plano é o de sempre."""
    for data in (book(SSG, his(bans=()), titles=TITLES), book(SSG, FEARS, titles=TITLES)):
        home = read_home(data)
        assert H.plan(home, [ours()], times=Times([Team("Five Fears")])) == H.plan(home, [ours()])


@needs_node
def test_a_different_tier_is_asked_and_only_changed_if_he_marks():
    script = Script(book(his(), titles=TITLES))
    script.home["linhas"][FIRST - 1][NAMES["tier"] - 1] = 1
    script.home["linhas"][FIRST - 1][REGION - 1] = "NA"
    s = send_home(script, ours(), times=times())
    s.send()
    assert [(x.what, x.sheet, x.program) for _, x in s.clashes] == [("Tier", "1", "2"), ("Region", "NA", "EU")]
    assert tags(script) == (1, "NA") and "Regiões e Tiers" in s.clashes[0][1].note
    s.replace(s.clashes)
    assert (s.error, s.clashes) == ("", []) and tags(script) == (2, "EU")
    # o mesmo escrito de outro jeito não é diferença
    for same in ("2", "Tier 2", " t2 "):
        script.home["linhas"][FIRST - 1][NAMES["tier"] - 1] = same
        s = send_home(script, ours(), times=times(region="eu"))
        s.send()
        assert not s.clashes and script.value(FIRST, "tier") == same


@needs_node
def test_without_the_region_column_the_rest_goes_and_no_column_is_made():
    script = Script(book(SSG, FEARS))
    width = len(script.home["linhas"][0])
    s = send_home(script, ours(), times=times())
    s.send()
    assert (s.error, s.left, s.clashes, s.notices) == ("", 0, [], []) and script.value(FIRST, "tier") == 2
    assert {len(r) for r in script.home["linhas"]} == {width} and "Region" not in str(script.home["linhas"][home_tests.TITLE_ROW - 1])
    # duas colunas com o mesmo título: não dá para saber qual é, e nenhuma é usada
    script = Script(book(SSG, FEARS, titles={**TITLES, REGION + 1: "REGION"}))
    s = send_home(script, ours(), times=times())
    s.send()
    assert not s.error and script.value(FIRST, REGION) == script.value(FIRST, REGION + 1) == ""
    # em português também vale
    script = Script(book(SSG, FEARS, titles={**TITLES, REGION: "Região"}))
    send_home(script, ours(), times=times()).send()
    assert script.value(FIRST, REGION) == "EU"


@needs_node
@pytest.mark.parametrize("col, text", [(REGION, "=PROCV(C7;$AZ:$BA;2;0)"), (NAMES["tier"], "=SE(C7=\"\";\"\";1)")])
def test_a_formula_of_his_stays(col, text):
    """A coluna dele que se enche por fórmula, também nas linhas livres embaixo da tabela: ela fica, e o resto vai."""
    data = book(SSG, FEARS, titles=TITLES)
    for r in range(FIRST, FIRST + 5):
        data["abas"][2]["linhas"][r - 1][col - 1] = {"v": "", "f": text}
    script = Script(data)
    s = send_home(script, ours(), times=times())
    s.send()
    assert (s.error, s.left, s.clashes) == ("", 0, []) and script.at(FIRST + 2, col)["f"] == text
    assert script.value(FIRST + 2, "result") == "7x5" and script.value(FIRST + 2, NAMES["tier"] if col == REGION else REGION) in (2, "EU")


@needs_node
def test_a_region_written_below_the_table_is_said_and_not_covered():
    data = book(SSG, FEARS, titles=TITLES)
    data["abas"][2]["linhas"][FIRST + 1][REGION - 1] = "SA"
    script = Script(data)
    s = send_home(script, ours(), times=times())
    s.send()
    assert tags(script, FIRST + 2)[1] == "SA" and (s.error or s.warnings or s.clashes or any(m.refused for m in s.maps))


@needs_node
@pytest.mark.parametrize("col, rule", [
    (REGION, {"regra": {"tipo": "VALUE_IN_LIST", "valores": ["NA", "SA"]}}),
    (REGION, {"protegida": True}),
    (NAMES["tier"], {"regra": {"tipo": "VALUE_IN_LIST", "valores": ["S", "A"]}})])
def test_a_tier_or_a_region_that_the_sheet_refuses_does_not_hold_the_rest(col, rule):
    data = book(his(result=""), titles=TITLES)
    data["abas"][2]["linhas"][FIRST - 1][col - 1] = {"v": "", **rule}
    script = Script(data)
    s = send_home(script, ours(), times=times())
    s.send()
    assert (s.error, s.left, s.maps[0].refused) == ("", 0, "") and script.value(FIRST, "result") == "7x5"
    assert tags(script) == ("", "") and any("o Tier e a Region não foram" in n for n in s.notices)


@needs_node
def test_the_code_of_before_sends_all_but_the_two_and_says():
    script = Script(book(SSG, FEARS, titles=TITLES))
    script.code = re.sub(r"const VERSAO = 6;", "const VERSAO = 5;", script.code).replace(
        "  for (const c of p.livres) permitidas.add(nomes[c - 1]);\n", "").replace("  for (const c of p.livres) {", "  for (const c of []) {")
    s = send_home(script, ours(), times=times())
    s.send()
    assert (s.error, s.left, s.notices) == ("", 0, [UPDATE_TAGS]) and script.value(FIRST, "result") == "7x5"
    assert tags(script, FIRST) == ("", "")
    # quem não usa a aba nova não recebe o aviso
    s = send_home(script, ours())
    s.send()
    assert s.notices == []


@needs_node
def test_a_team_without_an_answer_stays_blank_with_a_note():
    t = Times([Team("Shopify", [Period(None, "1")]), Team("Five Fears", [Period(D(2027, 3, 6), "2")])])
    [p] = H.plan(read_home(book(SSG, FEARS, titles=TITLES)), [ours()], times=t)
    assert not any(c.tag for c in p.fills) and sum("Regiões e Tiers" in n for n in p.notes) == 2


@needs_node
def test_the_code_of_google_only_takes_a_tier_and_a_region_that_make_sense():
    script = Script(book(his(), titles=TITLES))
    for col, value in ((NAMES["tier"], 0), (NAMES["tier"], 1.5), (NAMES["tier"], True), (NAMES["tier"], "1"), (REGION, "=1+1"),
                       (REGION, 3), (REGION, True)):
        reply = request(script, [[FIRST, col, "", value]])
        assert (reply["ok"], reply["erro"]) == (False, "valor"), (col, value)
    assert request(script, [[FIRST, NAMES["tier"], "", 3], [FIRST, REGION, "", "Outra"]])["ok"] and tags(script) == (3, "Outra")


# --------------------------------------------------------------------------
# A "Dados das Taticas"
# --------------------------------------------------------------------------

TIER = HEADER.index("Tier") + 1 if "Tier" in HEADER else 0


def tactics(*blocks) -> Google:
    return Google({"fuso": "America/Sao_Paulo", "abas": [{"nome": "Dados das Taticas", "linhas": [list(HEADER), *sum(blocks, [])]}]})


def tiers(google, first=14) -> list:
    rows = google.sheet["abas"][0]["linhas"][first - 1:first + 11]
    return [r[TIER - 1]["v"] if isinstance(r[TIER - 1], dict) else r[TIER - 1] for r in rows]


def send(google, *maps, **kw):
    s = E.Sending(Oficial(URL, KEY, post=google), [E.Item(m) for m in maps or [map_out()]], pause=0, **kw)
    s.send()
    return s


@needs_node
def test_the_tier_goes_to_the_twelve_rows_of_the_map():
    google = tactics(block("Shopify", "2027-03-01", "Bank", "", WLS), block("Five Fears", "2027-03-05", "Border", ""), block())
    s = send(google, times=times())
    assert (s.error, s.left, s.clashes) == ("", 0, []) and tiers(google) == [2] * 12 and tiers(google, 2) == [""] * 12
    again = send(google, times=times())
    assert not again.filled and not again.clashes


@needs_node
def test_a_different_tier_is_one_question_for_the_whole_map():
    google = tactics(block("Five Fears", "2027-03-05", "Border", 1, WLS), block())
    s = send(google, times=times())
    [(_, x)] = [c for c in s.clashes if c[1].what == "Tier"]
    assert (x.sheet, x.program, len(x.cells), x.round) == ("1", "2", 12, "1 a 12") and tiers(google, 2) == [1] * 12
    s.replace([c for c in s.clashes if c[1].what == "Tier"])
    assert tiers(google, 2) == [2] * 12 and not s.error


@needs_node
def test_the_tier_that_comes_from_a_formula_stays_and_without_the_tab_nothing_is_written():
    google = tactics(block("Five Fears", "2027-03-05", "Border", ""), block())
    for r in google.sheet["abas"][0]["linhas"][1:13]:
        r[TIER - 1] = {"v": "", "f": "=PROCV(A2;Homepage!A:D;4;0)"}
    s = send(google, times=times())
    assert (s.error, s.left, s.clashes) == ("", 0, []) and s.filled
    assert all(r[TIER - 1]["f"].startswith("=PROCV") for r in google.sheet["abas"][0]["linhas"][1:13])
    google = tactics(block("Five Fears", "2027-03-05", "Border", ""), block())
    send(google)
    assert tiers(google, 2) == [""] * 12


@needs_node
def test_a_list_that_refuses_the_tier_does_not_hold_the_rounds():
    google = tactics(block("Five Fears", "2027-03-05", "Border", ""), block())
    for r in google.sheet["abas"][0]["linhas"][1:13]:
        r[TIER - 1] = {"v": "", "regra": {"tipo": "VALUE_IN_LIST", "valores": ["S", "A"]}}
    s = send(google, times=times())
    assert (s.error, s.left) == ("", 0) and s.filled and tiers(google, 2) == [""] * 12
    assert any("o Tier e a Region não foram" in n for n in s.notices)


# --------------------------------------------------------------------------
# O que a planilha já diz, e os jogos antigos
# --------------------------------------------------------------------------

def old_home() -> H.Home:
    def game(when, team, tier="", region="", name="Bank"):
        def make(row):
            cells = line(when=when, team=team, name=name, result="7x5", row=row)
            cells[NAMES["tier"] - 1], cells[REGION - 1] = tier, region
            return cells
        return make

    return read_home(book(game("2027-01-01", "Alfa", 1), game("2027-02-01", "Alfa", "Tier 2"), game("2027-03-01", "Alfa"),
                          game("2027-01-01", "Beta", 1), game("2027-01-01", "Beta", 2, name="Border"),
                          game("2027-02-01", "Gama", "", "sa"), game("2027-02-02", "Gama", 3, "EU"), titles=TITLES))


@needs_node
def test_the_tiers_already_written_become_periods_only_when_they_are_clear():
    home = old_home()
    assert R.seen_in(home, None) == ["Alfa", "Gama", "Beta"]
    t = Times()
    t.learn(R.seen_in(home))
    found, mixed = R.tiers_written(home, t)
    assert found == {"Alfa": [Period(None, "1"), Period(D(2027, 2, 1), "2")], "Gama": [Period(None, "3")]} and mixed == ["Beta"]
    t.find("Alfa").put("tier", "3")
    assert "Alfa" not in R.tiers_written(home, t)[0]                   # o que ele já disse não é trocado


@needs_node
def test_the_old_games_fill_only_what_is_empty(tmp_path):
    home = old_home()
    t = Times([Team("Alfa", [Period(None, "1"), Period(D(2027, 2, 1), "2")], [Period(None, "EU")]), Team("Gama", [], [Period(None, "SA")])])
    old = R.old_games(t, home)
    assert [(tab, team, c.row - FIRST, c.column, c.after) for tab, team, _, _, c in old.fills] == [
        ("Homepage", "Alfa", 0, "Region", "EU"), ("Homepage", "Alfa", 1, "Region", "EU"),
        ("Homepage", "Alfa", 2, "Tier", 2), ("Homepage", "Alfa", 2, "Region", "EU")]
    assert old.count("Homepage", ("tier",)) == 1 and old.count("Homepage", ("region", "regiao")) == 3
    assert old.unknown == ["Beta (Region)", "Gama (Tier)"] and len(old.different) == 1 and "EU na planilha, SA aqui" in old.different[0]
    # o registro é um arquivo à parte
    rows = R.log_rows(old.fills, "preenchida", dt.datetime(2027, 3, 6, 21, 30))
    assert R.append_log(tmp_path / "nova", rows) and R.append_log(tmp_path / "nova", rows[:1])
    log = R.read_log(tmp_path / "nova")
    assert len(log) == 5 and (log[2]["time"], log[2]["coluna"], log[2]["antes"], log[2]["depois"]) == ("Alfa", "Tier", "", "2")
    # com o código de antes no Google, a Homepage nem é olhada
    home.script = 5
    assert not R.old_games(t, home).fills


@needs_node
def test_the_old_games_of_the_tactics_tab():
    google = tactics(block("Five Fears", "2027-03-05", "Border", "", WLS), block("Shopify", "2027-03-01", "Bank", 1, WLS), block())
    sheet = O.Sheet.from_reply(google.ask(acao="ler"))
    old = R.old_games(times(), sheet=sheet)
    assert len(old.fills) == 12 and {c.after for *_, c in old.fills} == {2} and not old.different and not old.unknown
