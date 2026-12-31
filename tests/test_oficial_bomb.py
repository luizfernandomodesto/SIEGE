"""A Bomb com "?" da aba "Kill Timings" acompanha a da "Dados das Taticas": ele preenche numa, e a outra mostra.

O script do Google de verdade roda contra a planilha de mentira, que calcula a fórmula a cada leitura."""

from __future__ import annotations

import copy
import re
from dataclasses import replace

import pytest
from test_oficial import FIVE, HEADER, WLS, block
from test_oficial import reply as dados_reply
from test_oficial_envio import FakeScript, half_done, sending, shopify
from test_oficial_rede import COL, Google, day, needs_node, row, sheet, values
from test_oficial_relogio import BOMB, live, rows_of, sent, timed, twice
from test_oficial_relogio_script import (CHANGE, DONE, FULL, HEAD, NOTES, ROUNDS, TAB, at, clock_tab, good, line, read, right_side, round_,
                                         save, swapped, tab, v, written)

from r6rounds import homepage as H
from r6rounds import oficial_envio as E
from r6rounds import oficial_relogio as C
from r6rounds.oficial_rede import SCRIPT_FILE, UPDATE_LINK

CEO = "2F CEO"
DADOS = "Dados das Taticas"


def formula(n: int, name="Dados das Taticas", cols="ADGHL", sep=",") -> str:
    """A fórmula da linha ``n``. ``cols``: as colunas do time, do round, do mapa, da bomb e da data na aba dos rounds."""
    team, no, map_, bomb, date = (f"'{name}'!${c}:${c}" for c in cols)
    pairs = [(date, f"$A{n}"), (team, f"$B{n}"), (map_, f"$C{n}"), (no, f"$D{n}")]
    text = (f"=IF(COUNTIFS({','.join(','.join(p) for p in pairs)})=1,INDEX({bomb},MATCH(1,INDEX("
            f"{'*'.join('(' + '='.join(p) + ')' for p in pairs)},0),0))&\"\",\"?\")")
    return text.replace(",", sep)


def bomb_cell(google, n: int) -> tuple:
    """(o que a célula da Bomb mostra, o formato, a fórmula) da linha ``n``."""
    cell = tab(google)["linhas"][n - 1][6]
    return cell["v"], cell["n"], cell.get("f")


def book(rows=FULL, bombs=None, **kw) -> dict:
    """A "Dados das Taticas" com o Bank do Five Fears (Bomb "?" em todos os rounds, ou a de ``bombs``) e a aba dos horários, em
    que a Bomb "?" já é a fórmula."""
    out = clock_tab(rows, **kw)
    rounds = sheet(blocks=[(("Time A", "2026-07-01", "Bank"), 12), (("Five Fears", "2026-07-01", "Bank"), 12)])["abas"][1]
    for n in range(1, 13):
        rounds["linhas"][12 + n][COL["Bomb"] - 1] = (bombs or {}).get(n, "?")
    out["abas"][1] = rounds
    for n, r in enumerate(out["abas"][2]["linhas"], 1):
        if v(r[6]) == "?":
            r[6] = {"v": "?", "n": "General", "f": formula(n)}
    return out


def fill(google, no: int, bomb: str) -> None:
    """Ele preenche a Bomb do round na "Dados das Taticas"."""
    google.sheet["abas"][1]["linhas"][12 + no][COL["Bomb"] - 1] = bomb


def lined_up(google, **kw) -> list[int]:
    """As linhas em que a Bomb é a fórmula: em todas ela usa a própria linha."""
    rows = [(n, r[6]["f"]) for n, r in enumerate(tab(google)["linhas"], 1) if isinstance(r[6], dict) and r[6].get("f")]
    assert all(text == formula(n, **kw) for n, text in rows), rows
    return [n for n, _ in rows]


def unknown(n: int, **other) -> list[list]:
    return round_(n, bomb="?", **other)


OPEN = {n: unknown(n) if n in (2, 4) else ROUNDS[n] for n in ROUNDS}         # os rounds 2 e 4 estão com "?"
ROWS = [r for n in OPEN for r in OPEN[n]]
LINKED = [6, 7, 8, 9, 14, 15, 16, 17]


# ------------------------------------------------------------------ gravar

@needs_node
def test_the_formula_is_the_one_written_by_hand():
    """Com as colunas da planilha oficial (A time, D round, L mapa, M bomb, Q data), igual à que foi posta à mão, letra por letra."""
    titles = ["Team Name", "a", "b", "Round \nNumber", *"cdefghi", "Map", "Bomb", "j", "k", "l", "Date"]
    at_col = [COL[t.replace("\n", "")] - 1 if len(t) > 1 else None for t in titles]
    wide = book([ROUNDS[1][0]] * 4217, blank=3)
    lines = wide["abas"][1]["linhas"]
    wide["abas"][1]["linhas"] = [titles, *([r[i] if i is not None else "" for i in at_col] for r in lines[1:])]
    google = Google(wide)
    assert save(google, unknown(6)[:1], free=4219) == good(1, 4219)
    assert bomb_cell(google, 4219) == ("?", "General", (
        "=IF(COUNTIFS('Dados das Taticas'!$Q:$Q,$A4219,'Dados das Taticas'!$A:$A,$B4219,'Dados das Taticas'!$L:$L,$C4219,"
        "'Dados das Taticas'!$D:$D,$D4219)=1,INDEX('Dados das Taticas'!$M:$M,MATCH(1,INDEX(('Dados das Taticas'!$Q:$Q=$A4219)"
        "*('Dados das Taticas'!$A:$A=$B4219)*('Dados das Taticas'!$L:$L=$C4219)*('Dados das Taticas'!$D:$D=$D4219),0),0))"
        '&"","?")'))
    assert formula(4219, cols="ADLMQ") == bomb_cell(google, 4219)[2]


@needs_node
def test_he_fills_one_and_the_other_shows_it():
    google = Google(book())
    others = values(copy.deepcopy(google.sheet))
    assert save(google, [*unknown(6), line(7)]) == good(5, 22)
    assert [bomb_cell(google, n) for n in range(22, 26)] == [("?", "General", formula(n)) for n in range(22, 26)]
    assert bomb_cell(google, 26) == (CEO, "@", None) and bomb_cell(google, 21)[1:] == ("@", None)       # só o "?"
    assert lined_up(google) == [22, 23, 24, 25] and values(google.sheet) == others
    assert [r[7] for r in read(google)["linhas"][-5:]] == ["?"] * 4 + [CEO]
    fill(google, 6, "(Bank) Vault")
    seen = read(google)["linhas"]
    assert [r[7] for r in seen[-5:]] == ["(Bank) Vault"] * 4 + [CEO] and not google.touched
    assert [r[1:] for r in seen[-5:-1]] == round_(6, bomb="(Bank) Vault")
    assert not C._linked(seen[-2][7]) and all(C._row(r[1:]) for r in seen)
    fill(google, 6, "")                                              # (ele apagou: fica em branco, como lá)
    assert read(google)["linhas"][-2][7] == ""


@needs_node
def test_a_new_tab_is_born_with_the_formula():
    whole = {**book(), "nova": {"linhas": 40, "colunas": 20}}
    del whole["abas"][2]
    google = Google(whole)
    assert save(google, ROWS, create=True) == good(20, 2)
    assert lined_up(google) == LINKED and [r[1:] for r in read(google)["linhas"]] == ROWS
    fill(google, 4, CEO)
    assert [r[7] for r in read(google)["linhas"]][12:16] == [CEO] * 4


@needs_node
@pytest.mark.parametrize("name", ["Round Data", "Dados das Táticas ", "Dado's das Taticas"])
def test_the_real_name_of_the_tab_goes_in_the_formula(name):
    whole = book()
    whole["abas"][1]["nome"] = name
    google = Google(whole)
    assert save(google, unknown(6))["ok"]
    assert bomb_cell(google, 22) == ("?", "General", formula(22, name.replace("'", "''")))
    fill(google, 6, CEO)
    assert read(google)["linhas"][-1][7] == CEO


@needs_node
@pytest.mark.parametrize("language, sep", [("en_US", ","), ("en_GB", ","), ("pt_BR", ";"), ("de_DE", ";")])
def test_the_separator_is_the_one_of_the_language(language, sep):
    google = Google({**book(), "idioma": language})
    assert save(google, unknown(6))["ok"] and bomb_cell(google, 22) == ("?", "General", formula(22, sep=sep))
    fill(google, 6, CEO)
    seen = read(google)["linhas"]
    assert seen[-1][7] == CEO and save(google, [], [(seen[-4:], round_(6, opp="Outro"))], free=26)["ok"]
    assert bomb_cell(google, 22) == (CEO, "General", formula(22, sep=sep))


@needs_node
@pytest.mark.parametrize("spoil", ["Date", "Team Name", "Map", "Round Number", "Bomb", "duas", "aba", "duas abas"])
def test_without_a_column_the_mark_goes_as_text(spoil):
    """Falta uma coluna da fórmula, há duas iguais, ou a aba não foi achada: "?" como antes, e os horários vão."""
    whole = book()
    lines = whole["abas"][1]["linhas"]
    if spoil == "duas":
        lines[0][COL["Tier"] - 1] = "bomb"
    elif spoil == "aba":
        whole["abas"][1]["nome"] = "Rounds"
    elif spoil == "duas abas":
        whole["abas"].append({"nome": "Round Data", "linhas": copy.deepcopy(lines)})
    else:
        lines[0][COL[spoil] - 1] = "Outra coisa"
    google = Google(whole)
    assert save(google, unknown(6)) == good(4, 22)
    assert [bomb_cell(google, n) for n in range(22, 26)] == [("?", "@", None)] * 4 and written(google) == [*FULL, *unknown(6)]


@needs_node
def test_a_formula_that_fails_becomes_the_text():
    """O round lá é um texto: a conta acha a linha, mas a comparação não. O "?" fica como texto, e os horários vão."""
    whole = book()
    whole["abas"][1]["linhas"][18][COL["Round Number"] - 1] = "6"
    google = Google(whole)
    assert save(google, [*unknown(6), *unknown(7)]) == good(8, 22)
    assert [bomb_cell(google, n) for n in (22, 25)] == [("?", "@", None)] * 2 and lined_up(google) == [26, 27, 28, 29]
    # e a que passou a dar erro depois é lida como "?"
    google.sheet["abas"][1]["linhas"][19][COL["Round Number"] - 1] = "7"
    assert [r[7] for r in read(google)["linhas"][-4:]] == ["?"] * 4 and bomb_cell(google, 26)[0] == "#N/A"


@needs_node
def test_a_formula_the_sheet_kept_as_text_becomes_the_mark():
    google = Google(book())
    save(google, unknown(6)[:1])
    n = google.order.index("setValues") + 3                          # (logo depois de gravar)
    google = Google(book(), falhas={"edicao": {"antes_da": n, "l": 22, "c": 7, "v": formula(22), "aba": 2}})
    assert save(google, unknown(6)[:1]) == good(1, 22) and bomb_cell(google, 22) == ("?", "@", None)


@needs_node
def test_the_same_map_twice_in_a_day_shows_the_mark():
    """Dois rounds iguais lá: a fórmula não escolhe um."""
    whole = book(bombs={n: CEO for n in range(1, 13)})
    whole["abas"][1]["linhas"] += [row(n, "Five Fears", "2026-07-01", "Bank", "W", Bomb="(Bank) Vault") for n in range(1, 13)]
    google = Google(whole)
    assert save(google, unknown(6))["ok"] and lined_up(google) == [22, 23, 24, 25]
    assert read(google)["linhas"][-1][7] == "?"


# ------------------------------------------------------------------ reconhecer a nossa, e só ela

SAME = [lambda f: f, lambda f: f.replace(",", ";"), lambda f: f.replace(",", " , ").replace("COUNTIFS(", "CountIfs( "),
        lambda f: re.sub(r"(\$[A-D])6", r"\g<1>9", f)]
OTHER = [lambda f: f + '&""', lambda f: f.replace('"?"', '"x"'), lambda f: f.replace("$H:$H", "$G:$G"), lambda f: f.replace("$D6", "$D7", 1),
         lambda f: f.replace(DADOS, "Outra"), lambda f: f.replace("$A6", "A6"), lambda f: f.replace("=1,", "=2,"), lambda f: "=G5",
         lambda f: '=IF(COUNTIFS($A:$A,$A6)=1,"a","?")', lambda f: "=IF(1,\"2F CEO\",\"?\")", lambda f: f.replace("IF(", "IFS(", 1)]


@needs_node
@pytest.mark.parametrize("change", SAME)
def test_our_formula_is_read_by_its_value(change):
    google = Google({**book(ROWS, {2: CEO}), "idioma": "pt_BR" if ";" in change(formula(6)) else "en_US"})
    if google.sheet["idioma"] == "pt_BR":
        for n in LINKED:
            tab(google)["linhas"][n - 1][6]["f"] = formula(n, sep=";")
    tab(google)["linhas"][5][6]["f"] = change(formula(6))
    own = "$A9" not in change(formula(6))                            # (a que ainda usa outra linha não vale: "?")
    seen = read(google)["linhas"][4:8]
    assert [r[7] for r in seen] == [CEO if own else "?", CEO, CEO, CEO]
    assert save(google, [], [(seen, [[*r[:6], "?", *r[7:9], "Outro", *r[10:]] for r in unknown(2)])])["ok"]
    assert lined_up(google, sep=";" if ";" in change(formula(6)) else ",") == LINKED       # (gravada de novo, ela é a da própria linha)


@needs_node
@pytest.mark.parametrize("change", OTHER)
def test_the_formula_of_someone_else_is_his(change):
    text = change(formula(6))
    assert text != formula(6)
    google = Google(book(ROWS))
    tab(google)["linhas"][5][6] = {"v": CEO, "n": "General", "f": text}
    seen = read(google)["linhas"][4:8]
    assert seen[0][7] == text and [r[7] for r in seen[1:]] == ["?"] * 3
    reply = save(google, [], [(seen, round_(2))])
    assert reply["erro"] == "formula" and "linha 6" in reply["mensagem"] and not google.touched
    assert not C._linked(text) or change in (OTHER[2], OTHER[4])     # (o programa não sabe as colunas nem o nome da aba)


def test_the_program_knows_the_formula_that_the_code_before_sends():
    for text in (*(change(formula(6)) for change in SAME), formula(4219, cols="ADLMQ"), formula(12, "Round Data"), formula(9, "Dado''s")):
        assert C._linked(text), text
    for text in ("", "?", CEO, "=G5", "=IF(1)", formula(6)[1:]):
        assert not C._linked(text)


def test_the_formula_has_no_word_that_the_code_refuses():
    code = SCRIPT_FILE.read_text(encoding="utf-8")
    [refused] = re.findall(r"^const ENCHE_A_COLUNA = /(.+)/i;", code, re.M)
    assert re.search(refused, "=ARRAYFORMULA(A1)", re.I) and not re.search(refused, formula(6), re.I)
    [version] = re.findall(r"^const VERSAO = (\d+);", code, re.M)
    assert int(version) == H.TAGS_SCRIPT == C.LINK_SCRIPT + 1 == C.SCRIPT + 2          # (a 6: a ordem, o Tier e a Region da Homepage)


# ------------------------------------------------------------------ enviar de novo

@needs_node
@pytest.mark.parametrize("filled_in", ["", "antes", "depois"])
def test_sending_the_same_round_again_is_not_a_change(filled_in):
    """O "?" que continua, e a Bomb que ele preencheu lá antes ou depois da leitura: nada é gravado."""
    google = Google(book(ROWS))
    if filled_in == "antes":
        fill(google, 2, CEO)
    seen = read(google)["linhas"][4:8]
    if filled_in == "depois":
        fill(google, 2, CEO)
    was = copy.deepcopy(tab(google)["linhas"])
    assert save(google, [], [(seen, [r[1:] for r in seen])]) == good(4) and not google.touched
    for now, before in zip(tab(google)["linhas"], was):
        assert (now[6].get("n"), now[6].get("f")) == (before[6].get("n"), before[6].get("f"))


@needs_node
@pytest.mark.parametrize("bomb, shown", [("?", "?"), ("?", CEO), (CEO, CEO)])
def test_another_change_in_the_round_keeps_the_formula(bomb, shown):
    """Muda a hora de uma kill e entra outra: a Bomb continua acompanhando, com o que o programa sabia na leitura."""
    google = Google(book(ROWS, {2: bomb}))
    seen = read(google)["linhas"][4:8]
    assert {r[7] for r in seen} == {bomb}
    fill(google, 2, shown)
    want = [[*r[:10], "2:21", *r[11:]] if i == 0 else r for i, r in enumerate(round_(2, bomb=bomb))]
    assert save(google, [], [(seen, want)]) == good(4) and lined_up(google) == LINKED
    assert [r[1:] for r in read(google)["linhas"][4:8]] == [[*r[:6], shown, *r[7:]] for r in want]
    more = [*want, line(2, "Atom", clock="0:01", bomb="?")]
    assert save(google, [], [(at([[*r[:6], shown, *r[7:]] for r in want], 6), more)])["ok"]
    assert lined_up(google) == [6, 7, 8, 9, 10, 15, 16, 17, 18]


@needs_node
def test_the_bomb_the_program_now_knows_goes_as_text():
    google = Google(book(ROWS))
    seen = read(google)["linhas"][4:8]
    assert save(google, [], [(seen, round_(2))]) == good(4)
    assert [bomb_cell(google, n) for n in range(6, 10)] == [(CEO, "@", None)] * 4 and lined_up(google) == LINKED[4:]
    fill(google, 2, "outra")
    assert read(google)["linhas"][4][7] == CEO
    # a troca de um nome por outro também (o round com a Bomb que ele preencheu lá e depois o programa trocou aqui)
    fill(google, 4, "(Bank) Vault")
    seen = read(google)["linhas"][12:16]
    assert save(google, [], [(seen, round_(4))])["ok"] and bomb_cell(google, 14) == (CEO, "@", None) and lined_up(google) == []


@needs_node
@pytest.mark.parametrize("read_as, filled_in", [("?", ""), (CEO, ""), ("?", "depois")])
def test_a_line_that_enters_later_follows_with_the_others(read_as, filled_in):
    """Entra uma kill num round com a fórmula, já com a Bomb preenchida lá: a linha nova também é a fórmula. Se ele troca o nome
    na outra aba depois, o round não fica com dois."""
    google = Google(book(ROWS, {2: read_as}))
    seen = read(google)["linhas"][4:8]
    if filled_in:
        fill(google, 2, CEO)
    more = [*(r[1:] for r in seen), line(2, "Atom", clock="0:01", bomb=read_as)]
    assert save(google, [], [(seen, more)])["ok"] and lined_up(google) == [6, 7, 8, 9, 10, 15, 16, 17, 18]
    fill(google, 2, "(Bank) Vault")
    assert [r[7] for r in read(google)["linhas"][4:9]] == ["(Bank) Vault"] * 5
    # e a linha do round que tinha ficado como texto vai junto, quando é gravada
    tab(google)["linhas"][9][6] = {"v": CEO, "n": "@"}
    seen = read(google)["linhas"][4:9]
    assert save(google, [], [(seen, [[*r[1:7], "(Bank) Vault", *r[8:]] for r in seen])], free=23)["ok"]
    assert lined_up(google) == [6, 7, 8, 9, 10, 15, 16, 17, 18]


@needs_node
def test_a_line_that_enters_with_another_bomb_is_text():
    """O programa sabe outra: o round todo vai como texto, sem fórmula em nenhuma linha."""
    google = Google(book(ROWS, {2: "outra"}))
    seen = read(google)["linhas"][4:8]
    assert save(google, [], [(seen, [*round_(2), line(2, "Atom", clock="0:01")])])["ok"]
    assert [bomb_cell(google, n) for n in range(6, 11)] == [(CEO, "@", None)] * 5 and lined_up(google) == [15, 16, 17, 18]


@needs_node
def test_what_he_wrote_there_goes_back_even_if_the_code_would_refuse_it():
    """A Bomb que ele preencheu lá não segue a regra das do programa: ela não pode travar os horários do round."""
    his = "x" * 80
    google = Google(book(ROWS, {2: his}))
    seen = read(google)["linhas"][4:8]
    assert {r[7] for r in seen} == {his}
    rows = [[*r[1:10], "Outro", *r[11:]] for r in seen]
    assert save(google, [], [(seen, rows)])["ok"] and lined_up(google) == LINKED
    assert save(google, [line(7, bomb=his)])["erro"] == "valor"


# ------------------------------------------------------------------ o "?" que o código de antes deixou como texto

def as_text(google, *lines) -> None:
    """A Bomb destas linhas é o "?" de texto que o código de antes gravava."""
    for n in lines:
        tab(google)["linhas"][n - 1][6] = {"v": "?", "n": "@"}


@needs_node
def test_the_mark_left_as_text_becomes_the_formula():
    """A leitura diz as linhas, e o mesmo round mandado igual troca só a célula da Bomb delas: o link clicável dele fica."""
    google = Google(book(ROWS))
    as_text(google, 6, 7, 9, 15)
    his = {"v": "Link", "link": ROWS[4][12]}
    tab(google)["linhas"][5][12] = dict(his)
    before, reply = shape(google), read(google)
    assert reply["sem_formula"] == [6, 7, 9, 15] and not google.touched
    seen = reply["linhas"][4:8]
    assert [r[1:] for r in seen] == OPEN[2]
    assert save(google, [], [(seen, OPEN[2])]) == good(4) and {c for _, c in google.touched} == {7}
    assert {n for n, _ in google.touched} == {6, 7, 9} and lined_up(google) == [6, 7, 8, 9, 14, 16, 17]
    after = shape(google)
    assert {k: after[5][12].get(k) for k in his} == his
    assert [[c for i, c in enumerate(r) if i != 6] for r in after] == [[c for i, c in enumerate(r) if i != 6] for r in before]
    assert save(google, [], [(seen, OPEN[2])]) == good(4) and not google.touched and read(google)["sem_formula"] == [15]
    fill(google, 2, CEO)
    assert [r[7] for r in read(google)["linhas"][4:8]] == [CEO] * 4


@needs_node
def test_the_mark_stays_as_text_where_there_is_no_formula_to_put():
    """Sem a coluna, a leitura não pede nada, e o round igual não é gravado; a fórmula que dá erro volta ao texto."""
    google = Google(book(ROWS))
    google.sheet["abas"][1]["linhas"][0][COL["Bomb"] - 1] = "Outra coisa"
    as_text(google, *LINKED)
    reply = read(google)
    assert reply["sem_formula"] == [] and save(google, [], [(reply["linhas"][4:8], OPEN[2])]) == good(4) and not google.touched
    google = Google(book(ROWS))
    google.sheet["abas"][1]["linhas"][14][COL["Round Number"] - 1] = "2"
    as_text(google, *LINKED)
    seen = read(google)["linhas"][4:8]
    assert save(google, [], [(seen, OPEN[2])]) == good(4)
    assert [bomb_cell(google, n) for n in range(6, 10)] == [("?", "@", None)] * 4 and read(google)["sem_formula"] == LINKED


@needs_node
@pytest.mark.parametrize("length", [1, 999])
def test_a_failure_while_the_mark_becomes_the_formula_leaves_all_or_nothing(length):
    def fresh(**kw):
        google = Google(book(ROWS, notes=NOTES), **kw)
        as_text(google, 6, 7, 9)
        return google

    google = fresh()
    assert save(google, [], [(at(OPEN[2], 6), OPEN[2])])["ok"]
    calls = google.order
    google = fresh()
    google.ask(acao="ler_relogio")
    before = shape(google)
    for n in range(1, len(calls) + 1):
        google = fresh(falhas={"queda": {"chamada": n, "seguidas": length}})
        reply = save(google, [], [(at(OPEN[2], 6), OPEN[2])])
        assert written(google) == ROWS, (n, calls[n - 1])
        if reply["ok"]:
            assert lined_up(google) == LINKED
        elif reply.get("desfeito", True) and length == 1:
            assert shape(google) == before, (n, calls[n - 1], reply)


# ------------------------------------------------------------------ alguém mexe no meio, o Google cai, e o desfazer

CHANGED = ([(9, unknown(7)[:2]), (21, [line(6, bomb="?"), line(6, "Atom", "Died", "?", bomb="?")])],
           [(at(OPEN[2], 6), [*OPEN[2][:2], line(2, "Hotancold", clock="1:00", bomb="?"), *OPEN[2][2:]]),
            (at(OPEN[4], 14), [[*r[:5], "L", *r[6:]] for r in OPEN[4]][1:])])
AFTER = [*OPEN[1], *CHANGED[1][0][1], *CHANGED[0][0][1], *OPEN[3], *CHANGED[1][1][1], *OPEN[5], *CHANGED[0][1][1]]


def shape(google) -> list:
    """Tudo o que está na aba, com a fórmula no lugar do que a Bomb dela mostra."""
    return [[({k: x for k, x in c.items() if x is not None} | ({"v": ""} if c.get("f") else {})) if isinstance(c, dict) else {"v": c}
             for c in r] for r in tab(google)["linhas"]]


def whole_cells(**kw) -> list:
    """A aba de antes, com as células por extenso."""
    google = Google(book(ROWS, notes=NOTES, **kw))
    read(google)
    return shape(google)


@needs_node
def test_he_fills_the_other_tab_at_any_moment_of_the_write():
    """Preencher a Bomb lá durante a gravação não é mexer nesta aba: vai tudo, e a fórmula mostra a que ele pôs."""
    google = Google(book(ROWS, notes=NOTES))
    assert save(google, *CHANGED)["ok"] and [r[1:] for r in read(google)["linhas"]] == AFTER
    save(google := Google(book(ROWS, notes=NOTES)), *CHANGED)
    calls = google.order
    for n in range(1, len(calls) + 1):
        typed = {"antes_da": n, "l": 15, "c": COL["Bomb"], "v": "nova", "aba": 1}
        google = Google(book(ROWS, notes=NOTES), falhas={"edicao": typed})
        reply = save(google, *CHANGED)
        assert reply["ok"] and "enquanto" not in reply["aviso"], (n, calls[n - 1], reply)
        assert [r[1:] for r in read(google)["linhas"]] == [[*r[:6], "nova", *r[7:]] if r[3] == 2 else r for r in AFTER]
        assert len(lined_up(google)) == 12


@needs_node
@pytest.mark.parametrize("length", [1, 999])
def test_a_failure_in_any_call_leaves_all_or_nothing_with_the_formulas(length):
    google = Google(book(ROWS, notes=NOTES))
    assert save(google, *CHANGED)["ok"]
    calls, before = google.order, whole_cells()
    for n in range(1, len(calls) + 1):
        google = Google(book(ROWS, notes=NOTES), falhas={"queda": {"chamada": n, "seguidas": length}})
        reply = save(google, *CHANGED)
        if reply["ok"]:
            assert written(google) == AFTER and len(lined_up(google)) == 12, (n, calls[n - 1])
        elif reply.get("desfeito", True):
            # (sem o Google de volta, a linha que entrou pode ficar em branco no meio)
            assert shape(google) == before if length == 1 else written(google) == ROWS, (n, calls[n - 1], reply)
            assert len(lined_up(google)) == len(LINKED)
        else:
            assert length > 4, (n, calls[n - 1], reply)


@needs_node
def test_the_undo_brings_the_formula_back_even_if_he_fills_the_other_tab():
    """O último valor é recusado: a fórmula volta a ser a fórmula da linha dela, e o "?" de texto volta como texto."""
    asked = (CHANGED[0], [*CHANGED[1][:1], (at(OPEN[4], 14), round_(4)[1:])])      # (e o round 4 ia perder as fórmulas)
    google = Google(book(ROWS, notes=NOTES))
    assert save(google, *asked)["ok"] and len(lined_up(google)) == 9
    before, last = whole_cells(), google.calls["setValues"] + google.calls["setNumberFormats"]
    for writes in (2, 4, last):
        faults = {"gravacoes": {str(writes): "recusado"}}
        google = Google(book(ROWS, notes=NOTES), falhas=faults)
        reply = save(google, *asked)
        if reply["ok"]:
            continue
        assert reply["desfeito"] is True and shape(google) == before and lined_up(google) == LINKED
        for n in range(google.order.index("setNumberFormats"), len(google.order) + 1):
            typed = {"antes_da": n, "l": 17, "c": COL["Bomb"], "v": "nova", "aba": 1}
            other = Google(book(ROWS, notes=NOTES), falhas={**faults, "edicao": typed})
            reply = save(other, *asked)
            assert reply["desfeito"] is True and "nada ficou gravado" in reply["mensagem"], (n, google.order[n - 1], reply)
            assert shape(other) == before and lined_up(other) == LINKED
            assert [r[7] for r in read(other)["linhas"][12:16]] == ["nova"] * 4
        break
    else:
        raise AssertionError("nenhuma gravação foi recusada")


@needs_node
@pytest.mark.parametrize("what", [{"insere": 2}, {"ordena": 8}])
def test_rows_that_move_never_leave_the_formula_in_the_wrong_line(what):
    """Alguém põe uma linha no meio ou ordena a aba em qualquer momento da gravação: a fórmula é sempre a da linha dela, e nenhuma
    linha mostra a Bomb de outro round."""
    names = {2: "dois", 4: "quatro", 6: "seis", 7: "sete"}
    google = Google(book(ROWS, names, notes=NOTES))
    save(google, *CHANGED)
    calls = google.order
    for n in range(1, len(calls) + 1):
        google = Google(book(ROWS, names, notes=NOTES), falhas={"mexe": {"antes_da": n, "aba": 2, **what}})
        reply = save(google, *CHANGED)
        lined_up(google)
        for r in read(google)["linhas"]:
            assert r[7] in (names.get(r[4], CEO), "?") or r[4] is None, (n, calls[n - 1], reply, r)


@needs_node
def test_the_formulas_follow_their_rows_when_he_moves_them_later():
    google = Google(book(ROWS, {2: "dois", 4: "quatro"}))
    assert save(google, [(1, unknown(9))])["ok"] and lined_up(google) == [2, 3, 4, 5, *(n + 4 for n in LINKED)]
    google.faults = {"mexe": {"antes_da": 1, "aba": 2, "ordena": 8}}
    read(google)
    google.faults = {}
    lined_up(google)
    assert {(r[4], r[7]) for r in read(google)["linhas"]} == {(9, "?"), (1, CEO), (2, "dois"), (3, CEO), (4, "quatro"), (5, CEO)}


@needs_node
def test_the_tab_of_before_the_opponent_column():
    """A aba ainda sem a "Opponent": a coluna entra, e a Bomb "?" vai como fórmula."""
    from test_oficial_relogio_script import old_layout, old_request
    google = Google(old_layout(book()))
    assert google.ask(**old_request(unknown(6)))["ok"]
    assert [v(c) for c in tab(google)["linhas"][0][:13]] == HEAD and lined_up(google) == [22, 23, 24, 25]


@needs_node
def test_nothing_changes_where_there_is_no_mark():
    """Sem "?" e sem a fórmula, o script nem olha a aba dos rounds."""
    google = Google(clock_tab(notes=NOTES))
    assert save(google, *CHANGE)["ok"] and written(google) == DONE and set(google.opened) <= {TAB}
    assert right_side(google) == {"a": ["Atom", 1], "b": ["GMZ", 2], "c": ["Atom", 4], "d": ["Kason", 5]}


# ------------------------------------------------------------------ o programa inteiro

@pytest.fixture
def google():
    """A planilha com o Border do Five Fears pela metade, contra o script de verdade."""
    rows = dados_reply(shopify(), half_done())["linhas"]
    when = HEADER.index("Date")
    for r in rows:
        r[when] = day(r[when]) if r[when] else r[when]
    return Google({"fuso": "America/Sao_Paulo", "abas": [{"nome": DADOS, "linhas": [list(HEADER), *rows]}],
                   "nova": {"linhas": 80, "colunas": 20}})


def send(google, *maps):
    s = sending(google, *maps)
    s.send()
    return s


def bombs(google, n: int) -> list:
    """(o que mostra, é fórmula?) da Bomb das linhas do round ``n``."""
    return [(r[6]["v"], bool(r[6].get("f"))) for r in tab(google)["linhas"][1:] if v(r[3]) == n]


def his_bomb(google, n: int, value=None):
    """Lê ou escreve a Bomb do round ``n`` do Border na "Dados das Taticas"."""
    cells = google.sheet["abas"][0]["linhas"][12 + n]
    if value is not None:
        cells[HEADER.index("Bomb")] = value
    return v(cells[HEADER.index("Bomb")])


@needs_node
def test_the_whole_send(google):
    """Envia com a Bomb "?", ele preenche só a "Dados das Taticas", e o reenvio não tem nada a fazer nem a perguntar."""
    ours = live(changes={3: {"bomb": ""}, 8: {"bomb": ""}})
    s = send(google, ours)
    assert (s.error, s.notices, s.clashes) == ("", [], []) and his_bomb(google, 3) == "?"
    assert bombs(google, 3) == bombs(google, 8) == [("?", True)] * 5 and bombs(google, 4) == [(BOMB, False)] * 5
    for value in ("?", "(Border) Vent"):
        his_bomb(google, 3, value)
        s = send(google, ours)
        assert (s.error, s.notices, s.clashes, s.maps[0].clock_new, s.maps[0].clock_changed) == ("", [], [], 0, 0)
        assert bombs(google, 3) == [(value, True)] * 5 and "gravar_relogio" not in str(google.order)
    # a versão nova sabe a do round 8: entra na "Dados das Taticas", e a daqui acompanha; a dele, no 3, continua a dele
    s = send(google, live())
    assert not s.error and his_bomb(google, 8) == BOMB and bombs(google, 8) == [(BOMB, True)] * 5
    assert his_bomb(google, 3) == "(Border) Vent" and {x.what for _, x in s.clashes} == {"Bomb"}
    assert s.maps[0].clock_new == s.maps[0].clock_changed == 0


@needs_node
def test_the_bomb_he_fills_while_the_window_waits_is_not_a_question(google):
    """Com uma pergunta das kills aberta, ele preenche a Bomb lá: as linhas daqui vão atrás da troca do mesmo jeito."""
    at_kills = HEADER.index("Atom\nKills")
    google.sheet["abas"][0]["linhas"][13][at_kills] = 3
    google.sheet["abas"][0]["linhas"][13][HEADER.index("GMZ\nKills")] = 1      # (em branco, as linhas do round esperariam a resposta)
    s = send(google, live(changes={1: {"bomb": ""}}))
    asked = [t for t in s.clashes if t[1].what == "Kills"]
    assert asked and bombs(google, 1)[0] == ("?", True)
    his_bomb(google, 1, "(Border) Vent")
    s.replace(asked)
    assert not s.error and not s.changed and C.WHAT not in {x.what for _, x in s.clashes}
    assert set(bombs(google, 1)) == {("(Border) Vent", True)} and v(google.sheet["abas"][0]["linhas"][13][at_kills]) == 2


@needs_node
def test_a_kill_that_enters_after_he_filled_it_follows_too(google):
    """Ele preenche a Bomb e põe mais uma kill lá: a linha nova acompanha a outra aba como as do lado."""
    ours = live(changes={3: {"bomb": ""}})
    send(google, ours)
    his_bomb(google, 3, "(Border) Vent")
    google.sheet["abas"][0]["linhas"][15][HEADER.index("Spiritz\nKills")] = 1
    s = send(google, ours)
    assert not s.error and bombs(google, 3) == [("(Border) Vent", True)] * 6
    his_bomb(google, 3, "(Border) Outra")
    read(google)
    assert bombs(google, 3) == [("(Border) Outra", True)] * 6


@needs_node
def test_he_changes_the_code_and_sends_the_live_again(google):
    """O "?" que foi como texto com o código de antes passa a ser a fórmula, sem pergunta e sem contar como mudança."""
    ours = live(changes={3: {"bomb": ""}, 8: {"bomb": ""}})
    send(google, ours)
    for r in tab(google)["linhas"][1:]:
        r[6] = {"v": r[6]["v"], "n": "@"}
    at_kills = HEADER.index("Atom\nKills")
    google.sheet["abas"][0]["linhas"][20][at_kills] = 1                             # (no 8, ainda há uma pergunta dos horários)
    s = send(google, ours)
    assert (s.error, s.notices, s.maps[0].clock_new, s.maps[0].clock_changed) == ("", [], 0, 0)
    assert {x.round for _, x in s.clashes} == {8} and bombs(google, 3) == bombs(google, 8) == [("?", True)] * 5
    s = send(google, ours)
    assert "gravar_relogio" not in str(google.order) and not google.touched
    his_bomb(google, 3, "(Border) Vent")
    his_bomb(google, 8, "(Border) Teller")
    read(google)
    assert bombs(google, 3) == [("(Border) Vent", True)] * 5 and bombs(google, 8) == [("(Border) Teller", True)] * 5
    # (a que ele já preencheu antes de trocar o código vai pelo nome, como sempre)
    for r in tab(google)["linhas"][1:]:
        r[6] = {"v": "?" if v(r[3]) == 3 else r[6]["v"], "n": "@"}
    assert send(google, ours).maps[0].clock_changed == 1 and bombs(google, 3) == [("(Border) Vent", False)] * 5


def test_the_formula_that_does_not_hold_is_tried_once_in_each_send(monkeypatch):
    """O Google não deixou a fórmula, e a linha continua como texto: com muitos mapas, o envio não fica tentando para sempre."""
    monkeypatch.setattr(E, "CLOCK_LINES", 1)
    script = FakeScript(shopify(), half_done())
    ours = live(changes={3: {"bomb": ""}, 4: {"bomb": ""}, 8: {"bomb": ""}})
    sent(script, ours)
    whole = FakeScript._relogio

    def with_marks(self, ask):
        reply = whole(self, ask)
        return reply | {"sem_formula": [r[0] for r in reply["linhas"] if r[7] == "?"]} if ask["acao"] == "ler_relogio" else reply

    monkeypatch.setattr(FakeScript, "_relogio", with_marks)
    before, script.log = copy.deepcopy(script.clock), []
    s = sent(script, ours)
    assert script.log.count("gravar_relogio") == 3 and (s.error, s.notices, s.maps[0].clock_changed) == ("", [], 0)
    assert script.clock == before
    # nem com a resposta do Google se perdendo
    script.log, script.clock_plays = [], ["gravou"] * 50
    s = sent(script, ours)
    assert script.log.count("gravar_relogio") <= 3 * E.TRIES and script.clock == before


def test_the_round_with_a_formula_of_his_is_not_touched():
    """A Bomb de uma das linhas vem de uma fórmula dele: o script recusaria a linha, e com ela os horários do vídeo."""
    script = FakeScript(shopify(), half_done())
    ours = live(changes={3: {"bomb": ""}})
    sent(script, ours)
    lines = [n for n, r in enumerate(script.clock, 2) if r[3] == 3]
    script.clock[lines[0] - 2][6] = "=G5"
    whole = script._relogio
    script._relogio = lambda ask: whole(ask) | ({"sem_formula": lines[1:]} if ask["acao"] == "ler_relogio" else {})
    script.log = []
    s = sent(script, ours)
    assert "gravar_relogio" not in script.log and not s.no_clock and not s.maps[0].clock_notes


# ------------------------------------------------------------------ o mesmo mapa contra o mesmo time duas vezes no dia

FLIP = str.maketrans("WL", "LW")
VENT = "(Border) Vent"


def first_game():
    return live(changes={4: {"bomb": ""}, 9: {"bomb": ""}})


def second_game(vod="zzzzzzzzzzz", **kw):
    """A 2ª partida do dia, com os resultados trocados, em outro vídeo."""
    out = live(vod=vod, **kw)
    return replace(out, video=vod, rounds=tuple(replace(r, result=r.result.translate(FLIP)) for r in out.rounds))


def second_block(google) -> list:
    """Ele cria na "Dados das Taticas", embaixo do primeiro, o bloco da 2ª partida igual do dia. Devolve as linhas dele."""
    rows = dados_reply(block("Five Fears", "2027-03-05", "Border", 1, WLS.translate(FLIP)))["linhas"][:12]
    when = HEADER.index("Date")
    lines = google.sheet["abas"][0]["linhas"]
    lines[25:37] = [[{"v": x} for x in (*r[:when], day(r[when])["v"], *r[when + 1:])] for r in rows]
    for r in lines[25:37]:
        r[when]["n"] = day("2027-03-05").get("n")
    return lines[25:37]


@needs_node
@pytest.mark.parametrize("alone", [True, False])
def test_the_second_game_of_the_day_does_not_erase_the_bomb_of_the_first(google, alone):
    """A 1ª já mostrava o nome. Com a 2ª na "Dados das Taticas" (o bloco é dele, ou do programa, com as duas no mesmo envio), a fórmula
    não sabe qual é a dela e volta a "?": o envio da 2ª, mesmo sem a 1ª, põe o nome de volta."""
    send(google, first_game())
    his_bomb(google, 4, VENT)
    read(google)
    assert bombs(google, 4) == [(VENT, True)] * 5
    if alone:
        second_block(google)
        read(google)
        assert bombs(google, 4) == [("?", True)] * 5
    second = second_game() if alone else twice()[1]                  # (a do programa está no mesmo vídeo: são dois Border nele)
    s = send(google, *([] if alone else [first_game()]), second)
    s.confirm(s.waiting)
    assert (s.error, s.notices, s.clashes, s.maps[-1].clock_new) == ("", [], [], 60)
    assert bombs(google, 4) == [(VENT, False)] * 5 + [(BOMB, False)] * 5 and his_bomb(google, 4) == VENT
    assert bombs(google, 9) == [("?", True)] * 5 + [(BOMB, False)] * 5              # (a que ninguém sabe continua a fórmula)
    # a que ele preenche depois entra com o envio de qualquer uma das duas, e sem nada a mais para fazer no outro
    his_bomb(google, 9, "(Border) Teller")
    s = send(google, second)
    assert (s.clashes, s.maps[0].clock_new, s.maps[0].clock_changed) == ([], 0, 1)
    assert bombs(google, 9) == [("(Border) Teller", False)] * 5 + [(BOMB, False)] * 5
    for game in (first_game(), second):
        s = send(google, game)
        assert not s.clashes and not google.touched and s.maps[0].clock_changed == 0


@needs_node
def test_he_is_told_that_the_marks_of_the_two_games_do_not_follow(google):
    send(google, first_game())
    second_block(google)
    s = send(google, second_game(changes={2: {"bomb": ""}, 3: {"bomb": ""}, 7: {"bomb": ""}}))
    assert s.maps[0].clock_notes == ["horários das kills: " + C.TWICE.format("dos rounds 2, 3 e 7", DADOS)]
    assert send(google, first_game()).maps[0].clock_notes == ["horários das kills: " + C.TWICE.format("dos rounds 4 e 9", DADOS)]
    assert send(google, second_game()).maps[0].clock_notes == []


@needs_node
def test_a_question_in_the_round_does_not_hold_the_bomb(google):
    """O round 4 da 1ª tem uma pergunta dos horários: o nome volta assim mesmo, e a pergunta continua."""
    send(google, first_game())
    his_bomb(google, 4, VENT)
    second_block(google)
    google.sheet["abas"][0]["linhas"][16][HEADER.index("Atom\nKills")] = 1
    s = send(google, first_game())
    assert (4, C.WHAT) in {(x.round, x.what) for _, x in s.clashes} and bombs(google, 4) == [(VENT, False)] * 5


def two_games(script):
    """As duas partidas iguais já nas duas abas, com a Bomb do round 4 da 1ª em "?" na dos horários e com nome na outra."""
    ours = [replace(m, opponent="SHOPIFY") for m in twice()]
    s = sent(script, *ours)
    s.confirm(s.waiting)
    lines = [n for n in range(2, len(script.rows) + 2) if (script.get(n, "Map"), script.get(n, "Round Number")) == ("Border", 4)]
    assert len(lines) == 2 and len(script.clock) == 120
    for r in script.clock[15:20]:
        r[6] = "?"
    return ours, lines


def test_only_the_lines_that_are_surely_of_the_other_game_get_the_bomb():
    """As duas no mesmo vídeo: o dono da linha é o do link. Sem os links que dizem onde cada uma começa, a Bomb não entra."""
    def shown(script):
        return [r[6] for r in script.clock if r[3] == 4]

    script = FakeScript(shopify())
    ours, (first, second) = two_games(script)
    s = sent(script, ours[1])
    assert shown(script) == [BOMB] * 10 and not s.clashes
    # a 2ª partida foi curta (nenhum round 4 nela), e o resto dela diz onde ela começa
    script = FakeScript(shopify())
    ours, (first, second) = two_games(script)
    script.clock = [r for r in script.clock if r[3] != 4 or r[5] == "W"]
    script.put(second, "Round URL", "")
    short = replace(ours[1], rounds=tuple(r for r in ours[1].rounds if r.round < 4))
    sent(script, short)
    assert shown(script) == [BOMB] * 5
    # a linha é do round 4 da 2ª, que não tem o link do começo na planilha: não vira a da 1ª
    script = FakeScript(shopify())
    ours, (first, second) = two_games(script)
    script.clock = [r for r in script.clock if r[3] != 4 or r[5] == "L"]
    for r in script.clock:
        r[6] = "?" if r[3] == 4 else r[6]
    script.put(second, "Round URL", "")
    script.put(second, "Bomb", "")
    sent(script, replace(ours[1], rounds=ours[1].rounds[:3]))
    assert shown(script) == ["?"] * 5


def test_with_the_code_of_before_the_two_games_wait_for_the_new_one():
    """A fórmula posta à mão mostra "?" nas duas, e o código de antes não escreve nela: ele fica sabendo que tem que trocar."""
    script = FakeScript(shopify(), versao=4)
    ours, _ = two_games(script)
    by_hand(script, 4)
    before = copy.deepcopy(script.clock)
    s = sent(script, ours[1])
    assert s.notices == [UPDATE_LINK] and script.clock == before
    s = sent(script, *ours)
    assert s.notices == [UPDATE_LINK] and script.clock == before
    assert [m.clock_notes for m in s.maps] == [["horários das kills: " + C.LINKED.format(4)]] * 2


def test_what_he_wrote_over_the_formula_stays_while_the_other_is_a_mark():
    """(o README diz isso com estas palavras)"""
    script = FakeScript(shopify(), half_done())
    ours = live(changes={3: {"bomb": ""}})
    sent(script, ours)
    for r in script.clock:
        r[6] = "Escrita por ele" if r[3] == 3 else r[6]
    s = sent(script, ours)
    assert {r[6] for r in script.clock if r[3] == 3} == {"Escrita por ele"} and not s.clashes
    script.put(16, "Bomb", VENT)
    s = sent(script, ours)                                     # (0.17.67: o que ele escreveu só é trocado se ele marcar)
    assert {r[6] for r in script.clock if r[3] == 3} == {"Escrita por ele"}
    assert [(x.round, x.sheet, x.program) for _, x in s.clashes] == [(3, "Bomb Escrita por ele", f"Bomb {VENT}")]
    s.replace(s.clashes)
    assert {r[6] for r in script.clock if r[3] == 3} == {VENT} and not s.clashes


def test_the_same_map_twice_in_a_day_gets_the_bomb_in_the_next_send():
    """Aí a fórmula fica no "?": o envio de depois de ele preencher põe em cada partida a Bomb dela."""
    script = FakeScript(shopify())
    ours = [replace(m, opponent="SHOPIFY", rounds=tuple(replace(r, bomb="") if r.round == 4 else r for r in m.rounds)) for m in twice()]
    s = sent(script, *ours)
    s.confirm(s.waiting)
    assert {r[6] for r in script.clock if r[3] == 4} == {"?"}
    first, second = (n for n in range(2, len(script.rows) + 2)
                     if (script.get(n, "Map"), script.get(n, "Round Number")) == ("Border", 4))
    script.put(first, "Bomb", "(Border) Vent")
    script.put(second, "Bomb", BOMB)
    s = sent(script, *ours)
    assert not s.clashes and [r[6] for r in script.clock if r[3] == 4] == ["(Border) Vent"] * 5 + [BOMB] * 5


# ------------------------------------------------------------------ o código de antes no Google

def by_hand(script, *rounds) -> None:
    """A Bomb destes rounds é a fórmula posta à mão, que o código de antes manda como texto."""
    for n, r in enumerate(script.clock, 2):
        if r[3] in rounds:
            r[6] = formula(n, cols="ADLMQ")


def test_with_the_code_of_before_the_mark_goes_as_text_and_he_is_told():
    script = FakeScript(shopify(), half_done(), versao=4)
    s = sent(script)
    assert (s.error, s.notices) == ("", []) and len(script.clock) == 60           # (sem "?" na Bomb, nem o aviso)
    script = FakeScript(shopify(), half_done(), versao=4)
    s = sent(script, live(changes={3: {"bomb": ""}}))
    assert (s.error, s.notices, s.no_clock, s.warnings, s.left) == ("", [UPDATE_LINK], "", [], 0) and len(script.clock) == 60
    assert {r[6] for r in script.clock if r[3] == 3} == {"?"} and rows_of(script, 3)
    script.data["versao"] = 5                                                      # ele cola o código novo: o aviso some
    assert sent(script, live(changes={3: {"bomb": ""}})).notices == []


def test_with_the_code_of_before_the_rounds_with_the_formula_wait():
    """O código de antes não escreve na linha com fórmula: o round que está certo não é diferença, e o que precisa mudar espera,
    sem segurar os outros."""
    script = FakeScript(shopify(), half_done(), versao=4)
    ours = live(changes={3: {"bomb": ""}, 4: {"bomb": ""}})
    sent(script, ours)
    by_hand(script, 3, 4)
    tab_ = copy.deepcopy(script.clock)
    s = sent(script, ours)
    assert (s.clashes, s.maps[0].clock_notes, s.maps[0].clock_changed, script.clock) == ([], [], 0, tab_)
    for n in (3, 5):                                                               # falta a hora de uma kill em cada
        next(r for r in script.clock if r[3] == n)[10] = "?"
    s = sent(script, ours)
    assert rows_of(script, 5)[0][2] == "2:20" and rows_of(script, 3)[0][2] == "?" and not s.error
    assert s.maps[0].clock_notes == ["horários das kills: " + C.LINKED.format(3)] and s.notices == [UPDATE_LINK]
    # com o código novo a fórmula vem como o valor dela, e a hora entra
    script.data["versao"] = 5
    for r in script.clock:
        r[6] = "?" if r[6].startswith("=") else r[6]
    s = sent(script, ours)
    assert rows_of(script, 3)[0][2] == "2:20" and (s.notices, s.maps[0].clock_notes) == ([], [])


def test_the_formula_of_someone_else_is_still_his():
    script = FakeScript(shopify(), half_done())
    sent(script)
    for r in script.clock:
        r[6] = "=G5" if r[3] == 3 else r[6]
    script.clock_plays = [{"erro": "formula", "mensagem": "a linha 12 da aba tem uma fórmula"}] * E.TRIES
    s = sent(script)
    assert not s.maps[0].clock_notes and "tem uma fórmula" in s.no_clock


def test_the_oldest_code_is_told_as_before():
    script = FakeScript(shopify(), half_done(), versao=3)
    s = sent(script, live(changes={3: {"bomb": ""}}))
    assert s.no_link == "" and len(s.notices) == 1 and s.notices != [UPDATE_LINK] and script.clock is None


def test_picks_and_kills_do_not_care():
    """O resto do envio é o mesmo com os dois códigos."""
    sheets = []
    for version in (4, 5):
        script = FakeScript(shopify(), half_done(), versao=version)
        sent(script, live(picks=FIVE, changes={2: {"bomb": "", "moments": timed(2)[:3]}}))
        sheets.append((script.rows, script.clock))
    assert sheets[0] == sheets[1]
