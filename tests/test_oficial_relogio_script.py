"""A aba "Relógio das kills" da planilha oficial: o script do Google de verdade (``assets/oficial.gs``, rodado em Node contra
a planilha de mentira de ``oficial_falso.js``) e o cliente dele (``Oficial.read_clock`` e ``write_clock``).

O que não pode acontecer nunca: perder ou trocar de lugar alguma coisa do analista, duplicar linhas e apagar linha que não
esteja em branco."""

from __future__ import annotations

import copy
import datetime as dt
import itertools
import json
import time

import pytest

from r6rounds import oficial_rede
from r6rounds.oficial_rede import Oficial, OficialError
from test_oficial_rede import KEY, URL, Google, day, needs_node, script_before_the_picks, sheet, values

pytestmark = needs_node

TAB = "Relógio das kills"
HEAD = ["Data", "Team", "Mapa", "Round", "Side", "W/L", "Bomb", "Jogador", "Evento", "Relógio", "Pós-plant", "Link"]
CLOCK = "[m]:ss"
ZONES = [("America/Sao_Paulo", "Asia/Tokyo"), ("Asia/Tokyo", "America/Los_Angeles"), ("Pacific/Auckland", "Etc/GMT")]


def line(number=1, who="Spiritz", event="Kill", clock="2:20", after="", *, team="Five Fears", when="2026-07-01", map_="Bank",
         bomb="2F CEO", side="ATK", wl="W", t=100) -> list:
    link = f"https://www.youtube.com/watch?v=abcdefghijk&t={t}s" if t is not None else ""
    return [when, team, map_, number, side, wl, bomb, who, event, clock, after, link]


def round_(number=1, **other) -> list[list]:
    """Quatro linhas de um round: a kill, a morte, o plant e a kill de depois dele."""
    base = number * 200
    return [line(number, t=base, **other), line(number, "Atom", "Morreu", "1:05", t=base + 75, **other),
            line(number, "GMZ", "Plant", "0:41", t=base + 99, **other), line(number, "Kason", "Kill", "", "0:12", t=base + 111, **other)]


ROUNDS = {n: round_(n) for n in range(1, 6)}
FULL = [row for n in ROUNDS for row in ROUNDS[n]]            # as linhas 2 a 21


def seconds(text: str) -> float | str:
    minutes, _, rest = text.partition(":")
    return (int(minutes) * 60 + int(rest)) / 86400 if rest else text


def cells(row: list) -> list:
    """A linha como o Google a guarda."""
    link = {"v": "Link", "link": row[11], "n": "@"} if row[11] else {"v": "", "n": "@"}
    return [day(row[0], "mm/dd/yy"), *({"v": v, "n": "0" if i == 2 else "@"} for i, v in enumerate(row[1:9])),
            {"v": seconds(row[9]), "n": CLOCK}, {"v": seconds(row[10]), "n": CLOCK}, link]


def clock_tab(rows=FULL, *, blank=10, right=4, notes=None, head=HEAD) -> dict:
    """A planilha com a aba dos horários já cheia. ``notes``: {linha: o que o analista escreveu na coluna 13}."""
    lines = [[*head, *[""] * right]] + [[*cells(row), *({"v": ""} for _ in range(right))] for row in rows]
    lines += [[*({"v": "", "n": c["n"]} for c in cells(line())), *({"v": ""} for _ in range(right))] for _ in range(blank)]
    for at, text in (notes or {}).items():
        lines[at - 1][12] = text if isinstance(text, dict) else {"v": text}
    book = sheet()
    book["abas"].append({"nome": TAB, "linhas": lines, "congeladas": 1,
                         "filtro": {"l": 1, "c": 1, "nl": len(lines), "nc": 12, "criterios": {}}})
    return book


def tab(google: Google) -> dict:
    return next(t for t in google.sheet["abas"] if t["nome"] == TAB)


def v(cell) -> object:
    return cell["v"] if isinstance(cell, dict) else cell


def written(google: Google) -> list[list]:
    """As linhas preenchidas da aba, lidas das células (sem passar pelo script), do jeito que o programa as conhece."""
    def shown(i: int, cell: object) -> object:
        value = v(cell)
        if i == 0 and isinstance(value, int | float):
            return (dt.date(1899, 12, 30) + dt.timedelta(days=value)).isoformat()
        if i in (9, 10) and isinstance(value, int | float):
            return "{}:{:02d}".format(*divmod(round(value * 86400), 60))
        return (cell.get("link") or value) if i == 11 and isinstance(cell, dict) else value

    rows = [[shown(i, cell) for i, cell in enumerate(row[:12])] for row in tab(google)["linhas"][1:]]
    return [row for row in rows if any(value != "" for value in row)]


def at(rows: list[list], first: int) -> list[list]:
    return [[first + i, *row] for i, row in enumerate(rows)]


def save(google: Google, new=(), swaps=(), free=22, create=False) -> dict:
    return google.ask(acao="gravar_relogio", versao_da_aba="nova" if create else "existe", livre=free, novas=list(new),
                      trocas=[{"antes": a, "depois": b} for a, b in swaps])


def swapped(n: int, rows: list[list]) -> list[list]:
    return [row for k in ROUNDS for row in (rows if k == n else ROUNDS[k])]


# ------------------------------------------------------------------ a aba nova

@pytest.mark.parametrize("sheet_zone, script_zone", ZONES)
def test_the_tab_is_created_at_the_end_with_everything_in_place(sheet_zone, script_zone):
    google = Google(sheet(zone=sheet_zone), script_zone)
    others = copy.deepcopy(values(google.sheet))
    assert google.ask(acao="ler_relogio") == {"ok": True, "versao": 3, "existe": False} and not google.touched
    rows = [*FULL, line(6, "?", "Plant", "?", bomb="", wl="?", side="", t=None), line(6, "Adversário", "Plant", "0:00"),
            line(7, clock="3:59", map_="Nighthaven Labs")]
    assert save(google, rows, create=True) == {"ok": True, "gravadas": 23, "primeira": 2, "nao_conferidas": [], "aviso": ""}
    assert set(google.opened) == {TAB} and not google.deleted      # nenhuma outra aba é aberta
    assert [t["nome"] for t in google.sheet["abas"]] == ["Outra", "Dados das Taticas", TAB]
    assert values(google.sheet) == others
    new = tab(google)
    assert [v(c) for c in new["linhas"][0]] == HEAD + [""] * 14
    assert all(c["peso"] == "bold" for c in new["linhas"][0][:12]) and "peso" not in new["linhas"][1][0]
    assert new["congeladas"] == 1 and (len(new["linhas"]), len(new["linhas"][0])) == (1000, 26)
    assert {k: new["filtro"][k] for k in ("l", "c", "nl", "nc")} == {"l": 1, "c": 1, "nl": 1000, "nc": 12}
    assert sorted(map(int, new["larguras"])) == list(range(1, 13))
    first = new["linhas"][1]
    assert first[0] == {"v": 46204, "n": "mm/dd/yy"} and first[3] == {"v": 1, "n": "0"}
    assert first[9] == {"v": 140 / 86400, "n": CLOCK} and first[10]["v"] == ""       # duração de verdade: dá para tirar a média
    assert (first[11]["v"], first[11]["link"]) == ("Link", rows[0][11])
    assert new["linhas"][4][10] == {"v": 12 / 86400, "n": CLOCK} and new["linhas"][21][9] == {"v": "?", "n": CLOCK}
    reply = google.ask(acao="ler_relogio")
    assert reply == {"ok": True, "versao": 3, "existe": True, "cabecalho": HEAD, "linhas": at(rows, 2), "livre": 25}
    assert not google.touched and google.sheet["abas"][2] == new


def test_the_same_request_twice_never_repeats_a_row():
    google = Google(sheet())
    assert save(google, FULL, free=2, create=True)["ok"]
    assert save(google, FULL, free=2, create=True)["erro"] == "mudou"                 # a aba já existe
    more = [line(6), line(6, "Atom", "Morreu", "?")]
    assert save(google, more)["gravadas"] == 2
    reply = save(google, more)
    assert reply["erro"] == "mudou" and "a primeira linha livre agora é a 24" in reply["mensagem"] and not google.touched
    # a troca que só acrescenta uma linha também: as de antes continuam iguais no lugar delas
    swap = (at(ROUNDS[2], 6), [*ROUNDS[2], line(2, "Atom", clock="?")])
    assert save(google, swaps=[swap], free=24)["gravadas"] == 5
    assert save(google, swaps=[swap], free=24)["erro"] == "mudou" and not google.touched
    # e a que tira uma, e a que só muda um valor
    swap = (at(swap[1], 6), ROUNDS[2][1:])
    assert save(google, swaps=[swap], free=25)["gravadas"] == 3
    assert save(google, swaps=[swap], free=25)["erro"] == "mudou"
    assert written(google) == [*swapped(2, ROUNDS[2][1:]), *more]


def test_a_tab_that_failed_to_be_born_leaves_nothing_behind():
    """Uma queda do Google em qualquer chamada: ou a aba está inteira, ou não há aba nenhuma."""
    small = {**sheet(), "nova": {"linhas": 40, "colunas": 20}}
    google = Google(copy.deepcopy(small))
    assert save(google, ROUNDS[1], create=True)["ok"]
    calls = google.order
    for n in range(1, len(calls) + 1):
        google = Google(copy.deepcopy(small), falhas={"queda": {"chamada": n, "seguidas": 1}})
        before = values(copy.deepcopy(google.sheet))
        reply = save(google, ROUNDS[1], create=True)
        names = [t["nome"] for t in google.sheet["abas"]]
        if reply["ok"]:
            assert written(google) == ROUNDS[1], (n, calls[n - 1])
        else:
            assert names == ["Outra", "Dados das Taticas"] and reply["erro"] == "interno", (n, calls[n - 1])
            assert reply.get("desfeito", True) is True
        assert values(google.sheet) == before


def test_a_tab_that_could_not_be_taken_away_is_said():
    google = Google(sheet(), falhas={"do_metodo": {"nome": "createFilter", "vez": 1, "seguidas": 9}})
    assert save(google, ROUNDS[1], create=True)["desfeito"] is True and len(google.sheet["abas"]) == 2
    google = Google(sheet(), falhas={"do_metodo": {"nome": "deleteSheet", "vez": 1, "seguidas": 9}, "gravacoes": {"2": "x"}})
    reply = save(google, ROUNDS[1], create=True)
    assert reply["desfeito"] is False and "apague essa aba" in reply["mensagem"]


@pytest.mark.parametrize("name", ["Relogio das kills", "RELÓGIO DAS KILLS", "Relógio das kills "])
def test_only_the_exact_name(name):
    """Uma aba de nome parecido não é mexida, e também não se cria outra ao lado dela."""
    book = clock_tab()
    book["abas"][2]["nome"] = name
    google = Google(book)
    for reply in (google.ask(acao="ler_relogio"), save(google, ROUNDS[1], create=True), save(google, ROUNDS[1])):
        assert reply["erro"] == "aba" and "escreva exatamente" in reply["mensagem"] and not google.touched
    assert len(google.sheet["abas"]) == 3


def test_another_header_is_refused_and_explained():
    moved = ["Data", "Team", "Minha coluna", *HEAD[2:]]
    for head in (moved, [""] * 12, HEAD[:11] + ["Vídeo"]):
        google = Google(clock_tab(head=head, right=16 - len(head)))
        for reply in (google.ask(acao="ler_relogio"), save(google, ROUNDS[1])):
            assert reply["erro"] == "cabecalho" and "Data, Team, Mapa, Round, Side" in reply["mensagem"], head
        assert not google.touched
    google = Google(clock_tab(head=["data", "TEAM", "Mapa ", "round", "Side", "W / L", "Bomb", "Jogador", "Evento", "Relogio",
                                    "Pos plant", "LINK"]))
    assert google.ask(acao="ler_relogio")["livre"] == 22                              # maiúscula, acento e espaço não contam
    narrow = clock_tab()
    narrow["abas"][2]["linhas"] = [r[:8] for r in narrow["abas"][2]["linhas"]]
    assert Google(narrow).ask(acao="ler_relogio")["erro"] == "cabecalho"


# ------------------------------------------------------------------ ler

@pytest.mark.parametrize("sheet_zone, script_zone", ZONES)
def test_reads_the_clock_whatever_the_format_and_the_zone(sheet_zone, script_zone):
    book = clock_tab(blank=3)
    book["fuso"] = sheet_zone
    lines = book["abas"][2]["linhas"]
    for i, fmt in ((1, "[mm]:ss"), (2, "h:mm:ss"), (3, "h:mm"), (5, "General"), (6, "[m]:ss.00")):       # o analista mudou o formato
        lines[i][9]["n"] = fmt
    lines[1][0]["n"] = "dd/mm/yyyy"
    rows = [row[1:] for row in Google(book, script_zone).ask(acao="ler_relogio")["linhas"]]
    assert rows == FULL


def test_what_the_analyst_typed_comes_as_text():
    book = clock_tab(blank=3)
    lines = book["abas"][2]["linhas"]
    lines[1][9] = {"v": 140 / 1440, "n": CLOCK}                      # "2:20" digitado: são 2 horas e 20
    lines[2][9] = {"v": 140 / 1440, "n": "h:mm"}
    lines[3][3] = {"v": "3 (refeito)"}
    lines[4][0] = {"v": "ontem"}
    lines[5][7] = {"v": 9}
    lines[6][6] = {"v": "2F CEO", "f": "=G6"}
    lines[7][11] = {"v": "Link", "link": [["Li", "https://youtu.be/a"], ["nk", None]]}
    lines[8] = [{"v": ""} for _ in lines[8]]                         # linha em branco no meio
    google = Google(book)
    reply = google.ask(acao="ler_relogio")
    rows = {row[0]: row[1:] for row in reply["linhas"]}
    assert rows[2][9] == "140:00" and rows[3][9] == "02:20:00" and rows[4][3] == "3 (refeito)" and rows[5][0] == "ontem"
    assert rows[6][7] == "9" and rows[7][6] == "=G6" and rows[8][11] == "https://youtu.be/a"
    assert 9 not in rows and reply["livre"] == 22 and len(rows) == 19


# ------------------------------------------------------------------ as linhas novas

def test_new_rows_go_below_the_last_one_and_the_text_stays_text():
    google = Google(clock_tab(notes={3: "boa", 30: "resumo"}))
    others = values(google.sheet)
    rows = [line(1, team="1907", bomb="3-2", map_="Kafe"), line(1, team="1907", bomb="2:20", who="GMZ", clock="0:07"),
            line(2, team="100 Thieves", bomb="TRUE", who="?", clock="?")]
    assert save(google, rows) == {"ok": True, "gravadas": 3, "primeira": 22, "nao_conferidas": [], "aviso": ""}
    assert {tuple(c) for c in google.touched} == set(itertools.product(range(22, 25), range(1, 13)))
    assert written(google) == FULL + rows and values(google.sheet) == others
    lines = tab(google)["linhas"]
    assert (lines[21][1], lines[21][6]["v"], lines[22][6]["v"]) == ({"v": "1907", "n": "@"}, "3-2", "2:20")
    assert lines[2][12]["v"] == "boa" and lines[29][12]["v"] == "resumo"


def test_his_formats_stay_and_the_ones_that_do_not_serve_are_fixed():
    book = clock_tab()
    for row in book["abas"][2]["linhas"][21:]:
        row[0]["n"], row[1]["n"], row[3]["n"], row[9]["n"], row[10]["n"] = "dd/mm/yyyy", "General", "mm/dd/yy", "[mm]:ss", "h:mm"
    google = Google(book)
    assert save(google, [line(3, team="1907")])["ok"]
    assert [c["n"] for c in tab(google)["linhas"][21][:12]] == ["dd/mm/yyyy", "@", "@", "0", "@", "@", "@", "@", "@", "[mm]:ss", CLOCK, "@"]
    assert written(google)[-1] == line(3, team="1907")


def test_a_full_tab_grows_and_the_filter_goes_with_it():
    book = clock_tab(blank=2)
    book["abas"][2]["filtro"]["criterios"] = {"8": "só o Atom"}
    google = Google(book)
    rows = [row for n in range(6, 9) for row in round_(n)]
    assert save(google, rows) == {"ok": True, "gravadas": 12, "primeira": 22, "nao_conferidas": [], "aviso": ""}
    grown = tab(google)
    assert len(grown["linhas"]) == 33 + 500 and written(google) == FULL + rows          # sobra folga para os próximos envios
    assert grown["filtro"] == {"l": 1, "c": 1, "nl": 533, "nc": 12, "criterios": {"8": "só o Atom"}}
    assert [c.get("n") for c in grown["linhas"][532][:12]] == [c["n"] for c in cells(line())]
    # o filtro que ele fez só até a última linha cresce também; sem filtro, nada; e o que o Google negar é só um aviso
    for faults, notice in (({}, ""), ({"do_metodo": {"nome": "createFilter", "vez": 1}}, "vai só até a linha 21: estenda até a 22"),
                           ({"do_metodo": {"nome": "getFilter", "vez": 1}}, "não consegui ver se o filtro")):
        book = clock_tab()
        book["abas"][2]["filtro"]["nl"] = 21
        google = Google(book, falhas=faults)
        reply = save(google, [line(6)])
        assert reply["ok"] and notice in reply["aviso"] and bool(notice) is bool(reply["aviso"])
        assert tab(google)["filtro"]["nl"] == (21 if notice else 31)
    book = clock_tab(blank=0)
    book["abas"][2]["filtro"] = None
    google = Google(book)
    assert save(google, [line(6)])["ok"] and tab(google)["filtro"] is None and written(google) == [*FULL, line(6)]


def test_many_rows_in_few_calls():
    google = Google(clock_tab(blank=5))
    rows = [row for n in range(150) for row in round_(n % 12 + 1, team=f"Time {n // 12}")]
    start = time.monotonic()
    assert save(google, rows)["gravadas"] == 600
    assert time.monotonic() - start < 20 and sum(google.calls.values()) < 60
    # muitas trocas de uma vez também: a conferência lê a aba uma vez só
    swaps = [([[2 + 4 * i + j, *row] for j, row in enumerate(old)], [[*old[0][:9], "1:11", *old[0][10:]], *old[1:]])
             for i, old in enumerate([FULL[k:k + 4] for k in range(0, 20, 4)] + [rows[k:k + 4] for k in range(0, 600, 4)])]
    assert save(google, swaps=swaps, free=622)["gravadas"] == 620
    assert google.calls["getDisplayValues"] == 2 and google.calls["setValues"] == 155


# ------------------------------------------------------------------ as trocas

def test_a_swap_changes_only_the_rows_that_changed():
    book = clock_tab(notes={6: "a", 7: "b", 8: "c", 9: "d"})
    book["abas"][2]["linhas"][6][9]["v"] = "?"
    old = [list(row) for row in ROUNDS[2]]
    old[1][9] = "?"
    google = Google(book)
    assert save(google, swaps=[(at(old, 6), ROUNDS[2])]) == {"ok": True, "gravadas": 4, "primeira": 0, "nao_conferidas": [], "aviso": ""}
    assert {c[0] for c in google.touched} == {7} and "insertRowsAfter" not in google.calls and "deleteRow" not in google.calls
    assert written(google) == FULL and [r[12]["v"] for r in tab(google)["linhas"][5:9]] == list("abcd")


def test_a_kill_that_enters_goes_below_the_one_before_it():
    """As linhas de baixo descem inteiras, com o que o analista escreveu ao lado de cada uma."""
    google = Google(clock_tab(notes={6: "a", 7: "b", 8: "c", 9: "d", 10: "round 3"}))
    more = [ROUNDS[2][0], line(2, "Hotancold", clock="1:30"), *ROUNDS[2][1:], line(2, "Atom", clock="?")]
    assert save(google, swaps=[(at(ROUNDS[2], 6), more)])["gravadas"] == 6
    assert written(google) == swapped(2, more)
    assert [v(r[12]) for r in tab(google)["linhas"][5:12]] == ["a", "", "b", "c", "d", "", "round 3"]
    assert tab(google)["filtro"]["nl"] == 33 and not google.deleted
    # a que entra em primeiro: nunca embaixo do título (a linha nova herda o formato da de cima)
    first = [line(1, "Hotancold", clock="2:50"), *ROUNDS[1]]
    google = Google(clock_tab())
    assert save(google, swaps=[(at(ROUNDS[1], 2), first)])["ok"]
    assert written(google) == swapped(1, first) and "peso" not in tab(google)["linhas"][1][0]


@pytest.mark.parametrize("out", range(4))
def test_a_kill_that_leaves_takes_only_its_own_row(out):
    notes = {6 + i: text for i, text in enumerate("abcd") if i != out}
    google = Google(clock_tab(notes={**notes, 10: "round 3"}))
    less = [row for i, row in enumerate(ROUNDS[2]) if i != out]
    reply = save(google, swaps=[(at(ROUNDS[2], 6), less)])
    assert reply == {"ok": True, "gravadas": 3, "primeira": 0, "nao_conferidas": [], "aviso": ""}
    assert written(google) == swapped(2, less)
    assert google.deleted == [[""] * 16]                             # o que saiu já estava em branco
    assert [v(r[12]) for r in tab(google)["linhas"][5:9]] == [*notes.values(), "round 3"]
    assert (len(tab(google)["linhas"]), tab(google)["filtro"]["nl"]) == (30, 30)


@pytest.mark.parametrize("mine", ["bela jogada", 7, True, {"v": "", "nota": "ver de novo"}, {"v": "", "f": '=IF(1;"";"")'},
                                  {"v": 0.5, "f": "=J7*2"}])
def test_a_row_with_something_of_his_is_never_deleted(mine):
    google = Google(clock_tab(notes={7: mine}))
    less = [ROUNDS[2][0], *ROUNDS[2][2:]]                            # a morte do Atom, na linha 7, saiu
    more = [*ROUNDS[1], line(1, "Atom", clock="?")]                  # (e o round 1 ganhou uma: tudo desce um)
    reply = save(google, [line(6)], [(at(ROUNDS[2], 6), less), (at(ROUNDS[1], 2), more)])
    assert reply["ok"] and (reply["gravadas"], reply["primeira"]) == (9, 23) and not google.deleted
    assert "a linha 8 da aba" in reply["aviso"] and "ficou em branco: tem algo seu à direita" in reply["aviso"]
    row = tab(google)["linhas"][7]
    want = mine if isinstance(mine, dict) else {"v": mine}
    assert {k: row[12][k] for k in want} == want and {v(c) for c in row[:12]} == {""}
    assert written(google) == [*more, *less, *FULL[8:], line(6)]     # a linha em branco não é de round nenhum


def test_of_two_equal_rows_the_one_without_a_note_leaves():
    two = [line(1, clock="?"), line(1, clock="?")]
    google = Google(clock_tab(two, notes={3: "esta"}))
    assert save(google, swaps=[(at(two, 2), two[:1])], free=4)["aviso"] == ""
    assert written(google) == two[:1] and v(tab(google)["linhas"][1][12]) == "esta"
    # a caixinha desmarcada não é nada escrito
    box = {"v": False, "regra": {"tipo": "CHECKBOX"}}
    google = Google(clock_tab(two, notes={2: box, 3: dict(box)}))
    assert save(google, swaps=[(at(two, 2), two[:1])], free=4)["aviso"] == "" and len(google.deleted) == 1


def test_many_swaps_and_new_rows_at_once():
    google = Google(clock_tab(notes={n: f"linha {n}" for n in (2, 6, 13, 14, 21)}))
    a = [*ROUNDS[1], line(1, "Atom", clock="0:50"), line(1, "GMZ", "Morreu", "0:49")]
    b = ROUNDS[2][:1]
    c = [*ROUNDS[3][:1], line(3, "Atom", clock="?"), *ROUNDS[3][1:]]
    e = [line(5, "Atom", clock="2:01"), *ROUNDS[5][1:]]
    new = round_(6)
    swaps = [(at(ROUNDS[5], 18), e), (at(ROUNDS[1], 2), a), (at(ROUNDS[3], 10)[::-1], c), (at(ROUNDS[2], 6), b)]
    # (entram três linhas e saem três: as novas começam onde começariam)
    assert save(google, new, swaps) == {"ok": True, "gravadas": 20, "primeira": 22, "nao_conferidas": [], "aviso": ""}
    want = [*a, *b, *c, *ROUNDS[4], *e, *new]
    assert written(google) == want and google.deleted == [[""] * 16] * 3
    right = {v(r[12]): [v(r[7]), v(r[3])] for r in tab(google)["linhas"] if v(r[12])}
    assert right == {"linha 2": ["Spiritz", 1], "linha 6": ["Spiritz", 2], "linha 13": ["Kason", 3], "linha 14": ["Spiritz", 4],
                     "linha 21": ["Kason", 5]}


def test_the_same_map_twice_in_a_day_only_changes_the_match_asked():
    """Dois rounds com a mesma Data, Team, Mapa e Round: o programa separa pelo link, e o script só mexe nas linhas pedidas."""
    other = [[*row[:11], row[11].replace("abcdefghijk", "outro_video")] for row in ROUNDS[2]]
    google = Google(clock_tab([*ROUNDS[2], *other]))
    more = [*other, line(2, "Atom", clock="?")]
    assert save(google, [line(3)], [(at(other, 6), more)], free=10)["primeira"] == 11
    assert written(google) == [*ROUNDS[2], *more, line(3)]
    google = Google(clock_tab([*ROUNDS[2], *other]))
    assert save(google, [line(3)], [(at(ROUNDS[2], 2), ROUNDS[2][:2])], free=10)["primeira"] == 8
    assert written(google) == [*ROUNDS[2][:2], *other, line(3)]


def test_the_rows_of_a_round_may_be_far_apart():
    """Ele ordenou a aba por jogador: cada kill continua na linha dela, e a que entra vai embaixo da última do round."""
    rows = sorted(FULL, key=lambda row: (row[7], row[3]))
    lines = {tuple(row): i for i, row in enumerate(rows, 2)}
    google = Google(clock_tab(rows, notes={lines[tuple(ROUNDS[2][0])]: "a", lines[tuple(ROUNDS[2][3])]: "b"}))
    before = sorted([lines[tuple(row)], *row] for row in ROUNDS[2])
    more = [line(2, "Hotancold", clock="2:59"), [*ROUNDS[2][0][:9], "2:19", *ROUNDS[2][0][10:]], *ROUNDS[2][1:]]
    assert save(google, swaps=[(before, more)])["ok"]
    after = [[*more[1]] if row == ROUNDS[2][0] else row for row in rows]
    after.insert(max(b[0] for b in before) - 1, more[0])
    assert written(google) == after
    notes = {v(r[12]): v(r[7]) for r in tab(google)["linhas"] if v(r[12])}
    assert notes == {"a": "Spiritz", "b": "Kason"} and {c[0] for c in google.touched} == {
        lines[tuple(ROUNDS[2][0])], max(b[0] for b in before) + 1}
    # e a que sai: só a linha dela
    google = Google(clock_tab(rows))
    assert save(google, swaps=[(before, ROUNDS[2][1:])])["ok"]
    assert written(google) == [row for row in rows if row != ROUNDS[2][0]] and len(google.deleted) == 1


# ------------------------------------------------------------------ o que é recusado

def test_nothing_is_written_when_a_row_is_not_the_one_he_saw():
    for col, value in ((1, {"v": "outro"}), (0, day("2026-07-02")), (9, {"v": 141 / 86400, "n": CLOCK}), (10, {"v": "x"}),
                       (11, {"v": "Link", "link": "https://youtu.be/outro"}), (3, {"v": 9})):
        book = clock_tab()
        book["abas"][2]["linhas"][6][col] = value
        google = Google(book)
        reply = save(google, [line(6)], [(at(ROUNDS[2], 6), ROUNDS[2][:2])])
        assert reply["erro"] == "mudou" and [d[:2] for d in reply["diferentes"]] == [[7, col + 1]], col
        assert not google.touched and "insertRowsAfter" not in google.calls and "deleteRow" not in google.calls
    # uma linha a mais no meio, ou a aba mais curta
    book = clock_tab()
    book["abas"][2]["linhas"].insert(3, book["abas"][2]["linhas"][3])
    assert save(Google(book), swaps=[(at(ROUNDS[2], 6), ROUNDS[2][:2])])["erro"] == "mudou"
    assert save(Google(clock_tab()), swaps=[(at(ROUNDS[2], 60), ROUNDS[2][:2])])["erro"] == "mudou"
    assert save(Google(clock_tab()), swaps=[([[60, *[""] * 12]], ROUNDS[2][:2])])["erro"] == "mudou"
    assert save(Google(sheet()), [line(6)])["erro"] == "mudou"                        # a aba não existe mais


def test_values_have_a_closed_rule_per_column():
    bad = {0: ["", "07/01/26", "2026-02-30", 46204], 1: ["", "=A1", "+1", "-", "@x", "'x", " x", "a\nb", "x" * 61, 1907],
           2: ["", "=1"], 3: [0, 16, 1.5, "3", ""], 4: ["=1", 1], 5: ["w", "V", 1], 6: ["=1", 32], 7: ["", "=1"],
           8: ["", "kill", "Morte"], 9: ["4:00", "02:20", "2:60", "2:2", "-", 140, "plant +0:12"], 10: ["?", "4:00", 12],
           11: ["http://www.youtube.com/watch?v=a", "https://exemplo.com/a", "https://youtube.com.mal.com/a", "Link", "=1", 1]}
    google = Google(clock_tab())
    tried = [line(6, clock="2:20", after="0:10"), line(6, clock="", after="")]        # o relógio ou o depois do plant
    for col, value in ((col, value) for col, tries in bad.items() for value in tries):
        tried.append([*line(6)[:9], "" if col == 10 else "2:20", *line(6)[10:]])
        tried[-1][col] = value
    asked = [{"novas": [line(6), row], "trocas": []} for row in tried]
    asked += [{"novas": [], "trocas": [{"antes": at(ROUNDS[2], 6), "depois": [row]}]} for row in tried]
    replies = google.run(*(json.dumps({"chave": KEY, "acao": "gravar_relogio", "versao_da_aba": "existe", "livre": 22, **a})
                           for a in asked))
    assert len(replies) == 2 * len(tried) > 100
    for a, reply in zip(asked, replies, strict=True):
        assert json.loads(reply["texto"])["erro"] == "valor", a
    assert not google.touched and "openById" not in google.calls     # nem abre a planilha
    for link in ("https://youtu.be/abc?t=1", "https://youtube.com/live/abc", "https://m.youtube.com/watch?v=abc"):
        assert save(Google(clock_tab()), [[*line(6)[:11], link]])["ok"], link


def test_broken_requests_are_refused():
    google = Google(clock_tab())
    good = at(ROUNDS[2], 6)
    mixed = [*ROUNDS[2][:1], *ROUNDS[3][:1]]
    for new, swaps in (("x", []), ([None], []), ([line()[:11]], []), ([[*line(), ""]], []), ([], [([], ROUNDS[2])]),
                       ([], [(good, [])]), ([], [(good, mixed)]), ([], [([*good, [10, *ROUNDS[3][0]]], ROUNDS[2])]),
                       ([], [(good, ROUNDS[2]), (good[:1], ROUNDS[2][:1])]), ([], [([[1, *line()]], ROUNDS[2])]),
                       ([], [([["6", *line()]], ROUNDS[2])]), ([], [([line()], ROUNDS[2])]), ([[{"a": 1}, *line()[1:]]], []),
                       ([line()] * 1700, [])):
        reply = google.ask(acao="gravar_relogio", versao_da_aba="existe", livre=22, novas=new,
                           trocas=[{"antes": a, "depois": b} for a, b in swaps])
        assert reply["erro"] == "valor", (new, swaps)
    for extra in ({"versao_da_aba": "outra"}, {"livre": None}, {"livre": "22"},
                  {"versao_da_aba": "nova", "trocas": [{"antes": good, "depois": ROUNDS[2]}]}, {"trocas": [None]}):
        reply = google.ask(**{"acao": "gravar_relogio", "versao_da_aba": "existe", "livre": 22, "novas": [line(6)], **extra})
        assert reply["erro"] == "valor", extra
    assert not google.touched
    assert google.ask(acao="gravar_relogio") == {"ok": True, "gravadas": 0, "primeira": 0, "nao_conferidas": [], "aviso": ""}
    assert "openById" not in google.calls


def test_a_formula_in_the_columns_of_the_program_is_not_erased():
    book = clock_tab()
    book["abas"][2]["linhas"][6][6] = {"v": "2F CEO", "f": "=G6"}
    google = Google(book)
    before = google.ask(acao="ler_relogio")["linhas"][4:8]
    assert before[1][7] == "=G6"
    reply = save(google, swaps=[(before, ROUNDS[2])])
    assert reply["erro"] == "formula" and "linha 7" in reply["mensagem"] and not google.touched
    assert save(google, [line(6)])["ok"]                             # (nas linhas novas ela não atrapalha)
    for at_line, text in ((0, '=IMPORTRANGE("x";"y")'), (1, "=ARRAYFORMULA(1)")):
        book = clock_tab()
        book["abas"][2]["linhas"][at_line][0] = {**(day("2026-07-01") if at_line else {"v": "Data"}), "f": text}
        google = Google(book)
        assert save(google, [line(6)])["erro"] == "formula" and not google.touched


# ------------------------------------------------------------------ o Google falha ou alguém digita no meio

CHANGE = ([line(6), line(6, "Atom", "Morreu", "?")],
          [(at(ROUNDS[1], 2), [*ROUNDS[1][:2], line(1, "Hotancold", clock="1:00"), *ROUNDS[1][2:]]),
           (at(ROUNDS[3], 10), ROUNDS[3][1:3]), (at(ROUNDS[4], 14), [[*row[:5], "L", *row[6:]] for row in ROUNDS[4]])])
DONE = [*CHANGE[1][0][1], *ROUNDS[2], *CHANGE[1][1][1], *CHANGE[1][2][1], *ROUNDS[5], *CHANGE[0]]
NOTES = {3: "a", 8: "b", 15: "c", 21: "d"}


def right_side(google: Google) -> dict:
    """O que o analista escreveu à direita, e de quem é a linha."""
    return {v(r[12]): [v(r[7]), v(r[3])] for r in tab(google)["linhas"] if v(r[12])}


def test_what_someone_types_during_the_checks_is_not_erased():
    google = Google(clock_tab(notes=NOTES))
    assert save(google, *CHANGE)["ok"] and written(google) == DONE
    google = Google(clock_tab(notes=NOTES))
    save(google, *CHANGE)
    before_write = google.order[:next(i for i, name in enumerate(google.order) if name in ("setNumberFormats", "setValues"))]
    assert before_write[-2:] == ["getValues", "flush"] and before_write.count("insertRowsAfter") == 1
    opened = before_write.index("insertRowsAfter")
    for n in range(1, len(before_write) + 1):
        for spot, col in ((3, 2), (3, 10)):                         # (acima da linha que entra: o número é o mesmo)
            google = Google(clock_tab(notes=NOTES), falhas={"edicao": {"antes_da": n, "l": spot, "c": col, "v": "dele", "aba": 2}})
            reply = save(google, *CHANGE)
            assert reply["erro"] == "mudou", (n, before_write[n - 1], col)
            want = [list(row) for row in FULL]
            want[1][col - 1] = "dele"
            assert written(google) == want and len(tab(google)["linhas"]) == 31
            assert right_side(google) == {"a": ["Atom", 1], "b": ["GMZ", 2], "c": ["Atom", 4], "d": ["Kason", 5]}
    assert opened < len(before_write) - 1


@pytest.mark.parametrize("length", [1, 4, 999])
def test_a_failure_in_any_call_leaves_all_or_nothing(length):
    """O Google cai na n-ésima chamada (e nas seguintes): a aba fica como estava ou com tudo, e a resposta diz qual das
    duas. Só quando ele não volta mais é que pode sobrar algo pela metade, e aí a resposta diz isso. Nenhuma linha com
    alguma coisa é apagada, e o que está à direita continua ao lado da kill dele, em qualquer caso."""
    google = Google(clock_tab(notes=NOTES))
    assert save(google, *CHANGE)["ok"]
    calls = google.order
    halves = 0
    for n in range(1, len(calls) + 1):
        google = Google(clock_tab(notes=NOTES), falhas={"queda": {"chamada": n, "seguidas": length}})
        others = values(copy.deepcopy(google.sheet))
        reply = save(google, *CHANGE)
        assert all(set(row) == {""} for row in google.deleted), (n, calls[n - 1])
        rows = written(google)
        if reply["ok"]:
            assert rows == DONE and reply["gravadas"] == 13, (n, calls[n - 1])
        elif reply.get("desfeito", True):
            assert rows == FULL, (n, calls[n - 1], reply)
        else:
            halves += 1
            assert length > 4, (n, calls[n - 1], reply)
        assert set(right_side(google)) == set("abcd") and values(google.sheet) == others
        if rows in (DONE, FULL):
            assert [who for who, _ in right_side(google).values()] == ["Atom", "GMZ", "Atom", "Kason"]
    assert bool(halves) is (length > 4)


def test_the_undo_puts_everything_back_as_it_was():
    """Um valor recusado no fim da gravação: valores, formatos, textos com link, linhas e filtro iguais aos de antes."""
    for faults in ({"gravacoes": {"4": "recusado"}}, {"link": "recusado"}):
        book = clock_tab(notes=NOTES)
        lines = book["abas"][2]["linhas"]
        for row in lines[13:17]:
            row[1] = {"v": "1907", "n": "General"}                   # um número guardado como texto
        lines[14][6] = {"v": "2F CEO", "n": "General"}
        lines[15][9]["n"] = "[mm]:ss"
        lines[13][11]["estilo"] = "vermelho"
        old = round_(4, team="1907")
        google = Google(copy.deepcopy(book), falhas=faults)
        reply = save(google, CHANGE[0], [*CHANGE[1][:2], (at(old, 14), CHANGE[1][2][1])])
        if "link" in faults:                                         # (o Google recusa todo link, até o da volta)
            assert reply["desfeito"] is False and reply["diferentes"]
            continue
        assert reply["erro"] == "interno" and reply["desfeito"] is True and "nada ficou gravado" in reply["mensagem"]
        plain = Google(copy.deepcopy(book))
        plain.ask(acao="ler_relogio")                                # (as células por extenso, sem gravar nada)

        def clean(b):
            return [[{k: x for k, x in c.items() if x is not None} for c in r] for r in tab(b)["linhas"]]
        assert clean(google) == clean(plain) and tab(google)["filtro"] == tab(plain)["filtro"]


def test_a_value_read_back_different_undoes_everything():
    """Se o Google entendesse o relógio de outro jeito, nada ficaria na aba. O link que ele reescreve é só avisado."""
    google = Google(clock_tab(), falhas={"edicao": {"antes_da": 0, "l": 22, "c": 10, "v": 0.5, "aba": 2}})
    save(google, [line(6)])
    after = google.order.index("setRichTextValues") + 3
    google = Google(clock_tab(), falhas={"edicao": {"antes_da": after, "l": 22, "c": 10, "v": 0.5, "aba": 2}})
    reply = save(google, [line(6)])
    assert reply["desfeito"] is True and "a célula J22 ficou com outro valor" in reply["mensagem"]
    assert written(google) == FULL
    google = Google(clock_tab(), falhas={"troca_link": "&x=1"})
    reply = save(google, [line(6)], [(at(ROUNDS[2], 6), ROUNDS[2][1:])])
    assert reply["ok"] and reply["nao_conferidas"] == [[21, 12, line(6)[11] + "&x=1"]]


def test_a_blank_row_that_did_not_leave_is_only_a_notice():
    google = Google(clock_tab(), falhas={"do_metodo": {"nome": "deleteRow", "vez": 1}})
    less = ROUNDS[2][1:3]
    reply = save(google, swaps=[(at(ROUNDS[2], 6), less)])
    assert reply["ok"] and reply["aviso"].count("ficou em branco") == 1 and "o Google não deixou apagar" in reply["aviso"]
    assert written(google) == swapped(2, less)
    line_ = int(reply["aviso"].split("a linha ")[1].split()[0])
    assert {v(c) for c in tab(google)["linhas"][line_ - 1]} == {""}


# ------------------------------------------------------------------ o cliente

def test_client_reads_writes_and_reads_again():
    google = Google(sheet())
    link = Oficial(URL, KEY, post=google)
    with pytest.raises(OficialError) as err:
        link.write_clock([line()], create=True)
    assert err.value.code == "mudou" and not google.order            # sem ler antes, nem vai ao Google
    assert link.read_clock()["existe"] is False
    rows = [[dt.date(2026, 7, 1), *row[1:]] for row in ROUNDS[1]]
    assert link.write_clock(rows, create=True) == 4 and (link.unverified, link.notice) == ([], "")
    with pytest.raises(OficialError) as err:
        link.write_clock(rows, create=True)
    assert err.value.code == "mudou" and not err.value.unsure
    seen = link.read_clock()
    assert seen["linhas"] == at(ROUNDS[1], 2) and seen["livre"] == 6
    more = [*ROUNDS[1], line(1, "Atom", clock="?")]
    assert link.write_clock(ROUNDS[2], [(seen["linhas"], more)]) == 9 and link.clock_first == 7
    with pytest.raises(OficialError) as err:                         # a leitura de antes não vale mais
        link.write_clock(ROUNDS[2])
    assert err.value.code == "mudou"
    assert [row[1:] for row in link.read_clock()["linhas"]] == [*more, *ROUNDS[2]]
    google.order = []
    assert link.write_clock([]) == 0 and not google.order
    tab(google)["linhas"][3][13] = {"v": "minha"}
    seen = link.read_clock()["linhas"]
    assert link.write_clock([], [(seen[:5], [r[1:] for r in seen[:5] if r[0] != 4])]) == 4
    assert "a linha 4 da aba" in link.notice
    google.faults = {"troca_link": "&x=1"}
    link.read_clock()
    link.write_clock([line(3)])
    assert [c[:2] for c in link.unverified] == [(11, 12)]


def test_client_says_when_the_script_is_older_or_answers_garbage():
    google = Google(sheet())
    google.code = script_before_the_picks(google.code)
    link = Oficial(URL, KEY, post=google)
    with pytest.raises(OficialError) as err:
        link.read_clock()
    assert err.value.code == "versao" and str(err.value) == oficial_rede.UPDATE_CLOCK
    link._clock_free = 2
    with pytest.raises(OficialError) as err:
        link.write_clock([line()], create=True)
    assert err.value.code == "versao" and not err.value.unsure
    assert link.read()["ok"]                                         # o resto da ligação continua igual
    for answer in (b'{"ok":true}', b'{"ok":true,"existe":true,"cabecalho":[],"linhas":[[1]],"livre":2}',
                   b'{"ok":true,"existe":true,"cabecalho":[],"linhas":[]}'):
        with pytest.raises(OficialError) as err:
            Oficial(URL, KEY, post=lambda *_, answer=answer: answer).read_clock()
        assert err.value.code == "resposta"


def test_a_lost_answer_is_in_doubt_and_the_second_try_is_refused():
    google = Google(clock_tab())
    lost = []

    def post(url, body, timeout):
        reply = google(url, body, timeout)
        if b"gravar_relogio" in body and not lost:
            lost.append(1)
            raise oficial_rede._ReplyLost
        return reply

    link = Oficial(URL, KEY, post=post)
    link.read_clock()
    with pytest.raises(OficialError) as err:
        link.write_clock([line(6)])
    assert err.value.unsure and err.value.code == "resposta"
    with pytest.raises(OficialError) as err:
        link.write_clock([line(6)])
    assert err.value.code == "mudou"
    assert [row[1:] for row in link.read_clock()["linhas"]] == [*FULL, line(6)]
