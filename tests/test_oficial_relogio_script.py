"""A aba "Kill Timings" da planilha oficial: o script do Google de verdade (``assets/oficial.gs``, rodado em Node contra
a planilha de mentira de ``oficial_falso.js``) e o cliente dele (``Oficial.read_clock`` e ``write_clock``).

O que não pode acontecer nunca: perder ou trocar de lugar alguma coisa do analista, duplicar linhas e apagar linha que não
esteja em branco."""

from __future__ import annotations

import copy
import datetime as dt
import itertools
import json
import re
import time

import pytest

from r6rounds import oficial_rede
from r6rounds import oficial_relogio as C
from r6rounds.oficial_rede import SCRIPT_FILE, Oficial, OficialError
from test_oficial_rede import KEY, URL, Google, day, needs_node, script_before_the_picks, sheet, values

pytestmark = needs_node

TAB = "Kill Timings"
HEAD = ["Date", "Team", "Map", "Round", "Side", "W/L", "Bomb", "Player", "Event", "Opponent", "Clock", "Post-plant", "Link"]
CLOCK = "[h]:mm"
ZONES = [("America/Sao_Paulo", "Asia/Tokyo"), ("Asia/Tokyo", "America/Los_Angeles"), ("Pacific/Auckland", "Etc/GMT")]


def line(number=1, who="Spiritz", event="Kill", clock="2:20", after="", *, team="Five Fears", when="2026-07-01", map_="Bank",
         bomb="2F CEO", side="ATK", wl="W", t=100, opp="Spiff") -> list:
    link = f"https://www.youtube.com/watch?v=abcdefghijk&t={t}s" if t is not None else ""
    return [when, team, map_, number, side, wl, bomb, who, event, opp if event != "Plant" else "", clock, after, link]


def round_(number=1, **other) -> list[list]:
    """Quatro linhas de um round: a kill, a morte, o plant e a kill de depois dele."""
    base = number * 200
    return [line(number, t=base, **other), line(number, "Atom", "Died", "1:05", t=base + 75, **other),
            line(number, "GMZ", "Plant", "0:41", t=base + 99, **other),
            line(number, "Kason", "Kill", "", "0:12", t=base + 111, **other)]


ROUNDS = {n: round_(n) for n in range(1, 6)}
FULL = [row for n in ROUNDS for row in ROUNDS[n]]            # as linhas 2 a 21


def reserved(rows: list[list]) -> list[list]:
    """O lugar guardado de um round: as linhas sem os horários e com o link do começo, por jogador (as kills, depois a morte) e
    os plants no fim, como a aba foi criada."""
    blank = [[*row[:9], "", "", "", rows[0][12]] for row in rows]
    return sorted(blank, key=lambda row: (row[8] == "Plant", row[7], row[8] != "Kill"))


def hour(text: str) -> float | str:
    """"2:20" como o Google guarda: duas horas e vinte."""
    minutes, _, rest = text.partition(":")
    return (int(minutes) * 60 + int(rest)) / 1440 if rest else text


def cells(row: list) -> list:
    """A linha como o Google a guarda."""
    return [day(row[0], "mm/dd/yy"), *({"v": v, "n": "0" if i == 2 else "@"} for i, v in enumerate(row[1:10])),
            {"v": hour(row[10]), "n": CLOCK}, {"v": hour(row[11]), "n": CLOCK}, {"v": row[12], "n": "General"}]


def clock_tab(rows=FULL, *, blank=10, right=4, notes=None, head=HEAD) -> dict:
    """A planilha com a aba dos horários já cheia. ``notes``: {linha: o que o analista escreveu na coluna 14}."""
    lines = [[*head, *[""] * right]] + [[*cells(row), *({"v": ""} for _ in range(right))] for row in rows]
    lines += [[*({"v": "", "n": c["n"]} for c in cells(line())), *({"v": ""} for _ in range(right))] for _ in range(blank)]
    for at, text in (notes or {}).items():
        lines[at - 1][13] = text if isinstance(text, dict) else {"v": text}
    book = sheet()
    book["abas"].append({"nome": TAB, "linhas": lines, "congeladas": 1,
                         "condicional": [{"l": 2, "c": 1, "nl": len(lines) - 1, "nc": 13}],
                         "filtro": {"l": 1, "c": 1, "nl": len(lines), "nc": 13, "criterios": {}}})
    return book


def tab(google: Google) -> dict:
    return next(t for t in google.sheet["abas"] if t["nome"] == TAB)


def v(cell) -> object:
    return cell["v"] if isinstance(cell, dict) else cell


def shown(cells_: list) -> list:
    """As 13 células de uma linha (lidas sem passar pelo script), do jeito que o programa as conhece."""
    row = []
    for i, cell in enumerate(cells_[:13]):
        value = v(cell)
        if i == 0 and isinstance(value, int | float):
            value = (dt.date(1899, 12, 30) + dt.timedelta(days=value)).isoformat()
        elif i in (10, 11) and isinstance(value, int | float):
            value = "{}:{:02d}".format(*divmod(round(value * 1440), 60))
        row.append((cell.get("link") or value) if i == 12 and isinstance(cell, dict) else value)
    return row


def written(google: Google) -> list[list]:
    """As linhas preenchidas da aba."""
    return [row for row in map(shown, tab(google)["linhas"][1:]) if any(value != "" for value in row)]


def at(rows: list[list], first: int) -> list[list]:
    return [[first + i, *row] for i, row in enumerate(rows)]


def request(google: Google, new=(), swaps=(), free=22, create=False) -> dict:
    """O pedido de gravação, com as vizinhas das linhas novas como estão agora. ``new``: linhas (entram embaixo da última) ou
    pares (embaixo de qual, linhas)."""
    lines = next((t["linhas"] for t in google.sheet["abas"] if t["nome"] == TAB), [])
    near = {i: shown(row) for i, row in enumerate(lines, 1)}
    free = 2 if create else free
    blocks = [(free - 1, list(new))] if new and isinstance(new[0], list) else new
    return {"acao": "gravar_relogio", "versao_da_aba": "nova" if create else "existe", "livre": free,
            "novas": [{"depois_de": n, "acima": near.get(n, [""] * 13), "abaixo": near.get(n + 1, [""] * 13), "linhas": rows}
                      for n, rows in blocks],
            "trocas": [{"antes": a, "depois": b} for a, b in swaps]}


def save(google: Google, new=(), swaps=(), free=22, create=False) -> dict:
    return google.ask(**request(google, new, swaps, free, create))


def right_side(google: Google) -> dict:
    """O que o analista escreveu à direita, e de quem é a linha."""
    return {v(r[13]): [v(r[7]), v(r[3])] for r in tab(google)["linhas"] if v(r[13])}


def read(google: Google) -> dict:
    return Oficial(URL, KEY, post=google).read_clock()


def good(rows: int, *first: int) -> dict:
    return {"ok": True, "gravadas": rows, "primeiras": list(first), "aviso": ""}


def swapped(n: int, rows: list[list]) -> list[list]:
    return [row for k in ROUNDS for row in (rows if k == n else ROUNDS[k])]


# ------------------------------------------------------------------ a aba nova

@pytest.mark.parametrize("sheet_zone, script_zone", ZONES)
def test_the_tab_is_created_at_the_end_with_everything_in_place(sheet_zone, script_zone):
    google = Google(sheet(zone=sheet_zone), script_zone)
    others = copy.deepcopy(values(google.sheet))
    assert google.ask(acao="ler_relogio") == {"ok": True, "versao": 5, "existe": False} and not google.touched
    rows = [*FULL, line(6, "?", "Plant", "?", bomb="", wl="?", side="", t=None), line(6, "Enemy", "Plant", "0:00"),
            line(7, clock="3:59", map_="Nighthaven Labs")]
    assert save(google, rows, create=True) == good(23, 2)
    assert set(google.opened) == {TAB} and not google.deleted      # nenhuma outra aba é aberta
    assert [t["nome"] for t in google.sheet["abas"]] == ["Outra", "Dados das Taticas", TAB]
    assert values(google.sheet) == others
    new = tab(google)
    assert [v(c) for c in new["linhas"][0]] == HEAD + [""] * 13 and (len(new["linhas"]), len(new["linhas"][0])) == (1000, 26)
    assert {k: new["filtro"][k] for k in ("l", "c", "nl", "nc")} == {"l": 1, "c": 1, "nl": 1000, "nc": 13}
    assert sorted(map(int, new["larguras"])) == list(range(1, 14))
    assert (new["congeladas"], new["colunas_congeladas"], new["sem_grade"]) == (1, 4, True)
    [rule] = new["condicional"]                                      # a 1ª linha de cada mapa: em toda a tabela
    assert {k: rule[k] for k in ("l", "c", "nl", "nc")} == {"l": 2, "c": 1, "nl": 999, "nc": 13}
    assert not set(",;") & set(rule["formula"])                      # (o separador das fórmulas muda com o idioma)
    top, first, last = new["linhas"][0], new["linhas"][1], new["linhas"][999]
    assert all((c["fundo"], c["peso"], c["tamanho"], c["alinhada"]) == ("#ffd966", "bold", 17, "center") for c in top[:13])
    for row in (first, last):
        assert [c["alinhada"] for c in row[:13]] == ["center"] * 6 + ["left"] + ["center"] * 5 + ["left"]
        assert [c.get("peso") for c in row[:13]] == [None, "bold", "bold"] + [None] * 10
        assert all(c["tamanho"] == 10 and "fundo" not in c and c["bordas"] == {
            "embaixo": "#cccccc SOLID", "lados": "#000000 SOLID_THICK"} for c in row[:13])
    assert [first[i]["n"] for i in (0, 1, 3, 9, 10, 11)] == ["mm/dd/yy", "@", "0", "@", CLOCK, CLOCK]
    assert (first[0]["v"], first[10]["v"], first[11]["v"]) == (46204, 140 / 1440, "")       # número: dá para tirar a média
    assert first[9]["v"] == "Spiff"
    assert first[12]["v"] == rows[0][12] and not first[12].get("link")                      # o endereço escrito
    assert new["linhas"][4][11]["v"] == 12 / 1440 and new["linhas"][21][10]["v"] == "?"
    reply = google.ask(acao="ler_relogio")
    assert reply["linhas"][:2] == [[2, *rows[0]], [3, *[None] * 7, "Atom", "Died", None, "1:05", "", rows[1][12]]]
    assert read(google) == {"ok": True, "versao": 5, "existe": True, "cabecalho": HEAD, "linhas": at(rows, 2), "livre": 25, "sem_coluna": False,
                            "sem_formula": []}
    assert not google.touched and google.sheet["abas"][2] == new


def test_the_same_request_twice_never_repeats_a_row():
    google = Google(sheet())

    def twice(rows, *asked, **kw) -> dict:
        """O mesmo pedido duas vezes: o segundo é recusado, e a aba fica como o primeiro deixou."""
        body = request(google, *asked, **kw)
        reply = google.ask(**body)
        assert reply["ok"] and written(google) == rows
        again = google.ask(**body)
        assert again["erro"] == "mudou" and not google.touched and written(google) == rows
        assert "insertRowsAfter" not in google.calls and "deleteRow" not in google.calls
        return again

    twice(FULL, FULL, free=2, create=True)                                            # a aba já existe
    more = [line(6), line(6, "Atom", "Died", "?")]
    twice([*FULL, *more], more)
    # a troca que só acrescenta uma linha também: as de antes continuam iguais no lugar delas
    longer = [*ROUNDS[2], line(2, "Atom", clock="?")]
    again = twice([*swapped(2, longer), *more], [], [(at(ROUNDS[2], 6), longer)], free=24)
    assert "a primeira linha livre agora é a 25" in again["mensagem"]
    # e a que tira uma, e a que só muda um valor
    twice([*swapped(2, longer[1:]), *more], [], [(at(longer, 6), longer[1:])], free=25)
    other = [[*longer[1][:10], "1:06", *longer[1][11:]], *longer[2:]]
    twice([*swapped(2, other), *more], [], [(at(longer[1:], 6), other)], free=24)
    # entra uma linha e sai outra, em rounds diferentes: a quantidade fica igual, e quem percebe são as vizinhas
    rows = [*swapped(2, other[1:]), *more]
    twice([*rows, line(7)], [line(7)], [(at(other, 6), other[1:])], free=24)
    rows = [*ROUNDS[1], line(1, "Atom", clock="?"), *other[2:], *rows[7:], line(7)]
    twice(rows, [(5, [line(1, "Atom", clock="?")])], [(at(other[1:], 6), other[2:])], free=24)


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


def test_a_new_tab_someone_already_wrote_in_is_not_taken_away():
    google = Google(sheet())
    assert save(google, ROUNDS[1], create=True)["ok"]
    born = google.order.index("createFilter") + 2
    checked = google.order.index("setValues", born)
    assert checked - born > 5
    for n in range(born, checked + 1):
        google = Google(sheet(), falhas={"edicao": {"antes_da": n, "l": 3, "c": 8, "v": "dele", "aba": 2}})
        assert save(google, ROUNDS[1], create=True)["erro"] == "mudou"
        assert written(google) == [["", "", "", "", "", "", "", "dele", "", "", "", "", ""]]
        assert read(google)["livre"] == 4                            # a aba ficou, com os títulos: o programa lê de novo


def test_a_tab_that_could_not_be_taken_away_is_said():
    google = Google(sheet(), falhas={"do_metodo": {"nome": "createFilter", "vez": 1, "seguidas": 9}})
    assert save(google, ROUNDS[1], create=True)["desfeito"] is True and len(google.sheet["abas"]) == 2
    google = Google(sheet(), falhas={"do_metodo": {"nome": "deleteSheet", "vez": 1, "seguidas": 9}, "gravacoes": {"2": "x"}})
    reply = save(google, ROUNDS[1], create=True)
    assert reply["desfeito"] is False and "apague essa aba" in reply["mensagem"]


def test_a_tab_born_without_an_answer_is_taken_away():
    """O Google cria a aba e cai antes de responder: vazia e sem os títulos, ela travaria os envios de depois."""
    google = Google(sheet(), falhas={"criou": True})
    reply = save(google, ROUNDS[1], create=True)
    assert reply["erro"] == "interno" and reply["desfeito"] is True and len(google.sheet["abas"]) == 2
    google = Google(sheet(), falhas={"criou": True, "do_metodo": {"nome": "deleteSheet", "vez": 1, "seguidas": 9}})
    reply = save(google, ROUNDS[1], create=True)
    assert reply["desfeito"] is False and "apague essa aba" in reply["mensagem"]


def test_the_tab_with_another_name_does_not_get_a_twin():
    """Ele mudou o nome da aba: criar outra deixaria os horários divididos em duas."""
    book = clock_tab()
    book["abas"][2]["nome"] = "Kill Times"
    google = Google(book)
    for reply in (google.ask(acao="ler_relogio"), save(google, ROUNDS[1], create=True)):
        assert reply["erro"] == "aba" and 'a aba "Kill Times"' in reply["mensagem"] and "escreva exatamente" in reply["mensagem"]
    assert not google.touched and len(google.sheet["abas"]) == 3


@pytest.mark.parametrize("name", ["kill timings", "KILL TIMINGS", "Kill Timings ", "KillTimings"])
def test_only_the_exact_name(name):
    """Uma aba de nome parecido não é mexida, e também não se cria outra ao lado dela."""
    book = clock_tab()
    book["abas"][2]["nome"] = name
    google = Google(book)
    for reply in (google.ask(acao="ler_relogio"), save(google, ROUNDS[1], create=True), save(google, ROUNDS[1])):
        assert reply["erro"] == "aba" and "escreva exatamente" in reply["mensagem"] and not google.touched
    assert len(google.sheet["abas"]) == 3


def test_another_header_is_refused_and_explained():
    moved = ["Date", "Team", "Minha coluna", *HEAD[2:]]
    for head in (moved, [""] * 13, HEAD[:12] + ["Vídeo"]):
        google = Google(clock_tab(head=head, right=17 - len(head)))
        for reply in (google.ask(acao="ler_relogio"), save(google, ROUNDS[1])):
            assert reply["erro"] == "cabecalho" and "Date, Team, Map, Round, Side" in reply["mensagem"], head
        assert not google.touched
    google = Google(clock_tab(head=["date", "TEAM", "Map ", "round", "Side", "W / L", "Bomb", "Player", "Event", "Oponente", "Clock",
                                    "Póst plant", "LINK"]))
    assert read(google)["livre"] == 22                               # maiúscula, acento e espaço não contam
    narrow = clock_tab()
    narrow["abas"][2]["linhas"] = [r[:8] for r in narrow["abas"][2]["linhas"]]
    assert Google(narrow).ask(acao="ler_relogio")["erro"] == "cabecalho"


# ------------------------------------------------------------------ ler

@pytest.mark.parametrize("sheet_zone, script_zone", ZONES)
def test_reads_the_clock_whatever_the_format_and_the_zone(sheet_zone, script_zone):
    book = clock_tab(blank=3)
    book["fuso"] = sheet_zone
    lines = book["abas"][2]["linhas"]
    for i, fmt in ((1, "hh:mm"), (2, "h:mm:ss"), (3, "h:mm"), (5, "General"), (6, "[hh]:mm:ss")):       # ele mudou o formato
        lines[i][10]["n"] = fmt
    lines[7][10], lines[7][3] = {"v": "00:41", "n": "@"}, {"v": "2", "n": "@"}         # e digitou como texto
    lines[1][0]["n"] = "dd/mm/yyyy"
    google = Google(book, script_zone)
    assert [row[1:] for row in read(google)["linhas"]] == FULL
    # 10 mil linhas a cada envio: o que é lento de ler só é pedido nas colunas que precisam
    assert google.calls["getDisplayValues"] == 2 and not {"getRichTextValues", "getNumberFormats"} & set(google.calls)


def test_the_hour_with_am_and_pm_is_the_same_hour():
    """Formatar > Número > Hora, numa planilha em inglês, mostra "2:20:00 AM"."""
    book = clock_tab(ROUNDS[1])
    lines = book["abas"][2]["linhas"]
    lines[3][10]["v"] = 0.5 + 41 / 1440                              # ("12:41 PM" não é hora de round)
    for row in lines[1:5]:
        row[10]["n"] = row[11]["n"] = "h:mm:ss am/pm"
    google = Google(book)
    seen = read(google)["linhas"]
    assert [row[11:13] for row in seen] == [["2:20", ""], ["1:05", ""], ["12:41", ""], ["", "0:12"]]
    more = [[*ROUNDS[1][0][:10], "2:21", *ROUNDS[1][0][11:]], ROUNDS[1][1], [*ROUNDS[1][2][:10], "0:41", *ROUNDS[1][2][11:]],
            ROUNDS[1][3]]
    assert save(google, swaps=[(seen, more)], free=6) == good(4) and written(google) == more
    assert {row[10]["n"] for row in tab(google)["linhas"][1:5]} == {"h:mm:ss am/pm"}         # (o formato dele fica)


def test_what_the_analyst_typed_comes_as_text():
    book = clock_tab(blank=3)
    lines = book["abas"][2]["linhas"]
    lines[1][10] = {"v": 140 / 1440, "n": "[m]:ss"}
    lines[2][10] = {"v": 2.2, "n": CLOCK}                            # "2.20" digitado: são 52 horas
    lines[3][3] = {"v": "3 (refeito)"}
    lines[4][0] = {"v": "ontem"}
    lines[5][7] = {"v": 9}
    lines[6][6] = {"v": "2F CEO", "f": "=G6"}
    lines[7][12] = {"v": "Link", "link": [["Li", "https://youtu.be/a"], ["nk", None]]}
    lines[8] = [{"v": ""} for _ in lines[8]]                         # linha em branco no meio
    lines[9][10], lines[9][12] = {"v": "não vi"}, {"v": "ver depois"}
    reply = read(Google(book))
    rows = {row[0]: row[1:] for row in reply["linhas"]}
    assert rows[2][10] == "140:00" and rows[3][10] == "52:48" and rows[4][3] == "3 (refeito)" and rows[5][0] == "ontem"
    assert rows[6][7] == "9" and rows[7][6] == "=G6" and rows[8][12] == "https://youtu.be/a"
    assert (rows[10][10], rows[10][12]) == ("não vi", "ver depois")
    assert 9 not in rows and reply["livre"] == 22 and len(rows) == 19


def test_ten_thousand_rows_are_read_in_one_go():
    """A aba do analista: uma linha por kill, morte e plant de cada round da Dados, com os horários em branco."""
    rows = [row for n in range(2625) for row in reserved(round_(n % 12 + 1, team=f"Time {n // 36}"))]
    google = Google(clock_tab(rows))
    [raw] = google.run(json.dumps({"chave": KEY, "acao": "ler_relogio"}))
    assert sum(google.calls.values()) < 20
    assert len(raw["texto"]) < 900_000                               # (sem os null seriam 1,5 milhão)
    start = time.monotonic()
    link = Oficial(URL, KEY, post=lambda *_: raw["texto"].encode())
    assert link.read_clock()["linhas"] == at(rows, 2) and time.monotonic() - start < 2


# ------------------------------------------------------------------ as linhas novas

def test_new_rows_go_below_the_last_one_and_the_text_stays_text():
    google = Google(clock_tab(notes={3: "boa", 30: "resumo"}))
    others = values(google.sheet)
    rows = [line(1, team="1907", bomb="3-2", map_="Kafe"), line(1, team="1907", bomb="2:20", who="GMZ", clock="0:07"),
            line(2, team="100 Thieves", bomb="TRUE", who="?", clock="?")]
    assert save(google, rows) == good(3, 22)
    assert {tuple(c) for c in google.touched} == set(itertools.product(range(22, 25), range(1, 14)))
    assert written(google) == FULL + rows and values(google.sheet) == others
    lines = tab(google)["linhas"]
    assert (lines[21][1], lines[21][6]["v"], lines[22][6]["v"]) == ({"v": "1907", "n": "@"}, "3-2", "2:20")
    assert lines[2][13]["v"] == "boa" and lines[32][13]["v"] == "resumo"


def test_new_rows_go_where_the_program_says():
    """No lugar delas pela ordem da Dados: embaixo do título, no meio e no fim, na mesma chamada que troca outros rounds."""
    google = Google(clock_tab(notes={2: "a", 9: "b", 10: "c", 21: "d"}))
    zero, middle, end = round_(9), round_(10), round_(11)
    more = [*ROUNDS[1], line(1, "Hotancold", clock="0:01")]
    less = ROUNDS[4][:2]
    asked = [(21, end), (1, zero[:3]), (9, middle[:2]), (9, middle[2:]), (5, [zero[3]])]
    assert save(google, asked, [(at(ROUNDS[1], 2), more), (at(ROUNDS[4], 14), less)]) == good(19, 29, 2, 15, 17, 10)
    want = [*zero[:3], *more, zero[3], *ROUNDS[2], *middle, *ROUNDS[3], *less, *ROUNDS[5], *end]
    assert written(google) == want and google.deleted == [[""] * 17] * 2
    assert right_side(google) == {"a": ["Spiritz", 1], "b": ["Kason", 2], "c": ["Spiritz", 3], "d": ["Kason", 5]}
    # um round na última linha da aba, e um em que a troca também acrescenta embaixo da mesma linha: a troca vem antes
    google = Google(clock_tab(blank=0))
    assert save(google, [(21, end)], [(at(ROUNDS[5], 18), [*ROUNDS[5], line(5, "Atom", clock="?")])]) == good(9, 23)
    assert written(google) == [*FULL, line(5, "Atom", clock="?"), *end] and len(tab(google)["linhas"]) == 26


@pytest.mark.parametrize("from_above", [False, True])
def test_a_new_row_has_the_look_of_the_rows_around_it(from_above):
    """Embaixo do título também: nunca o amarelo dele, seja qual for o jeito de o Google escolher o formato ali."""
    google = Google({**sheet(), "nova": {"linhas": 40, "colunas": 20}, "antes_herda_de_cima": from_above})
    assert save(google, FULL, free=2, create=True)["ok"]
    assert save(google, [(1, round_(7)), (9, round_(8)), (21, round_(9))])["ok"]
    lines = tab(google)["linhas"]
    look = [[{k: x for k, x in c.items() if k != "v"} for c in row] for row in lines[1:]]
    assert len(lines) == 52 and all(row == look[-1] for row in look) and look[0][0]["alinhada"] == "center"
    [rule], table = tab(google)["condicional"], tab(google)["filtro"]
    assert (rule["l"], rule["nl"]) == (2, 51) and (table["l"], table["nl"]) == (1, 52)
    # a aba que ele esvaziou usa as linhas em branco dela, e cresce se não couber
    google = Google(clock_tab([], blank=6))
    assert save(google, [(1, FULL[:4]), (1, FULL[4:])], free=2) == good(20, 2, 6)
    assert written(google) == FULL and (len(tab(google)["linhas"]), tab(google)["filtro"]["nl"]) == (21, 21)


def test_his_formats_stay_and_the_ones_that_do_not_serve_are_fixed():
    book = clock_tab()
    row = book["abas"][2]["linhas"][20]                              # a de cima das novas
    for i, fmt in ((0, "dd/mm/yyyy"), (1, "General"), (3, "mm/dd/yy"), (10, "hh:mm"), (11, "[m]:ss"), (12, "@")):
        row[i]["n"] = fmt
    row[3], row[11] = {"v": 5, "n": "General"}, {"v": "", "n": "[m]:ss"}
    google = Google(book)
    assert save(google, [line(3, team="1907")])["ok"]
    assert [c["n"] for c in tab(google)["linhas"][21][:13]] == ["dd/mm/yyyy", "@", "@", "0", *["@"] * 6, "hh:mm", CLOCK, "@"]
    assert written(google)[-1] == line(3, team="1907")


def test_the_filter_goes_with_the_new_rows():
    book = clock_tab(blank=2)
    book["abas"][2]["filtro"]["criterios"] = {"8": "só o Atom"}
    google = Google(book)
    assert save(google, [row for n in range(6, 9) for row in round_(n)]) == good(12, 22)
    assert tab(google)["filtro"] == {"l": 1, "c": 1, "nl": 35, "nc": 13, "criterios": {"8": "só o Atom"}}
    # o filtro que ele fez só até a última linha cresce também; sem filtro, nada; e o que o Google negar é só um aviso
    for faults, notice in (({}, ""),
                           ({"do_metodo": {"nome": "createFilter", "vez": 1}}, "vai só até a linha 21: estenda até a 22"),
                           ({"do_metodo": {"nome": "getFilter", "vez": 1}}, "não consegui ver se o filtro")):
        book = clock_tab()
        book["abas"][2]["filtro"]["nl"] = 21
        google = Google(book, falhas=faults)
        reply = save(google, [line(6)])
        assert reply["ok"] and notice in reply["aviso"] and bool(notice) is bool(reply["aviso"])
        assert tab(google)["filtro"]["nl"] == (21 if notice else 32)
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
    # muitas trocas de uma vez também, cada uma com uma linha a mais: a planilha é lida e esvaziada poucas vezes
    rounds = [FULL[k:k + 4] for k in range(0, 20, 4)] + [rows[k:k + 4] for k in range(0, 600, 4)]
    swaps = [(at(old, 2 + 4 * i), [[*old[0][:10], "1:11", *old[0][11:]], *old[1:], line(old[0][3], "Enemy", "Plant", "?",
              team=old[0][1])]) for i, old in enumerate(rounds)]
    assert save(google, swaps=swaps, free=622)["gravadas"] == 775
    assert google.calls["insertRowsAfter"] == 155 and google.calls["flush"] < 40 and google.calls["getValues"] < 10
    assert written(google) == [row for _, new in swaps for row in new]


# ------------------------------------------------------------------ as trocas

BUSY = [line(2, "Kason", clock="2:41", t=1), line(2, "Atom", clock="2:20", t=2), line(2, "Kason", clock="1:58", t=3),
        line(2, "Atom", "Died", "1:02", t=4), line(2, "GMZ", "Plant", "0:39", t=5),
        line(2, "Atom", clock="", after="0:05", t=6)]


def test_the_reserved_rows_of_a_round_are_filled_in_the_order_of_the_clock():
    rows = [*reserved(ROUNDS[1]), *reserved(BUSY), *reserved(ROUNDS[3])]
    assert [row[7:9] for row in rows[4:10]] == [["Atom", "Kill"], ["Atom", "Kill"], ["Atom", "Died"], ["Kason", "Kill"],
                                                ["Kason", "Kill"], ["GMZ", "Plant"]]
    google = Google(clock_tab(rows))
    seen = read(google)["linhas"]
    assert [row[1:] for row in seen] == rows                         # as linhas em branco vêm na leitura
    assert save(google, swaps=[(seen[4:10], BUSY)], free=16) == good(6)
    assert written(google) == [*rows[:4], *BUSY, *rows[10:]] and {c[0] for c in google.touched} == set(range(6, 12))
    # com o plant deles, que não tinha lugar, e o que o programa não viu; a linha que não serve mais sai
    theirs = line(3, "Enemy", "Plant", "0:30")
    filled = [[*ROUNDS[3][0][:10], "?", "", ROUNDS[3][0][12]], theirs, ROUNDS[3][3]]
    first = [*ROUNDS[1][:2], line(1, "Enemy", "Plant", "0:50"), *ROUNDS[1][2:]]
    assert save(google, swaps=[(seen[10:14], filled), (seen[:4], first)], free=16) == good(8)
    assert written(google) == [*first, *BUSY, *filled] and google.deleted == [[""] * 17]
    # ele digitou uns e deixou outros: um lugar guardado pode continuar em branco
    google = Google(clock_tab([*ROUNDS[1][:2], *reserved(ROUNDS[1])[2:]]))
    assert save(google, [(5, reserved(ROUNDS[2]))], [(at(written(google), 2), reserved(ROUNDS[1]))], free=6) == good(8, 6)
    assert written(google) == [*reserved(ROUNDS[1]), *reserved(ROUNDS[2])]


@pytest.mark.parametrize("mine", [{14: "bela kill"}, {8: {"nota": "rever"}}, {16: 7}])
def test_what_he_wrote_beside_a_kill_stays_beside_it(mine):
    """A ordem do relógio deixaria a anotação dele do lado de outra kill: aí cada linha continua onde está."""
    [(col, what)] = mine.items()
    old = reserved(BUSY)
    book = clock_tab([*reserved(ROUNDS[1]), *old, *reserved(ROUNDS[3])])
    row = book["abas"][2]["linhas"][8]                               # a 1ª kill do Kason
    row[col - 1] = {**(row[col - 1] if col < 14 else {}), **(what if isinstance(what, dict) else {"v": what})}
    google = Google(book)
    more = [*BUSY, line(2, "Enemy", "Plant", "?")]
    reply = save(google, swaps=[(at(old, 6), more), (at(reserved(ROUNDS[1]), 2), ROUNDS[1])], free=16)
    assert reply["ok"] and reply["aviso"].endswith("não ficou na ordem do relógio o round da linha 6")
    kept = [BUSY[1], BUSY[5], BUSY[3], BUSY[0], BUSY[2], BUSY[4], more[6]]
    assert written(google) == [*ROUNDS[1], *kept, *reserved(ROUNDS[3])]
    cell = tab(google)["linhas"][8][col - 1]
    assert (cell["nota"], cell["v"]) == ("rever", "Kason") if col == 8 else cell["v"] == what
    # se ela já fica do lado da mesma kill, o round vai para a ordem do relógio
    google = Google(clock_tab(old, notes={2: "a primeira"}))
    first = [BUSY[1], BUSY[0], *BUSY[2:]]
    assert save(google, swaps=[(at(old, 2), first)], free=8) == good(6) and written(google) == first


def test_a_formula_beside_the_rows_does_not_hold_them():
    """A conta que ele puser do lado de todas as linhas é de cada linha, e não de uma kill."""
    old = reserved(BUSY)
    google = Google(clock_tab(old, notes={n: {"v": n, "f": f"=K{n}*2"} for n in range(2, 8)}))
    assert save(google, swaps=[(at(old, 2), BUSY)], free=8) == good(6) and written(google) == BUSY


def test_an_array_formula_beside_the_rows_does_not_hold_them():
    """Uma fórmula só, no alto da coluna, mostra um valor em cada linha: não é anotação de nenhuma kill."""
    old = reserved(BUSY)
    for top in (1, 2):
        beside = {**{n: {"v": n} for n in range(2, 8)}, top: {"v": "Seg", "f": "=ARRAYFORMULA(K2:K*86400)"}}
        google = Google(clock_tab(old, notes=beside))
        assert save(google, swaps=[(at(old, 2), BUSY)], free=8) == good(6) and written(google) == BUSY
        assert save(google, swaps=[(at(BUSY, 2), BUSY[:-1])], free=8) == good(5) and written(google) == BUSY[:-1]
        assert len(google.deleted) == 1
        # e o que ele escreveu na coluna de depois continua valendo
        book = clock_tab(old, notes=beside)
        book["abas"][2]["linhas"][5][14] = {"v": "bela kill"}
        assert "não ficou na ordem do relógio" in save(Google(book), swaps=[(at(old, 2), BUSY)], free=8)["aviso"]


def test_a_swap_that_changes_nothing_writes_nothing():
    google = Google(clock_tab())
    assert save(google, swaps=[(at(ROUNDS[2], 6), ROUNDS[2])]) == good(4) and not google.touched and written(google) == FULL


def test_a_swap_changes_only_the_rows_that_changed():
    book = clock_tab(notes={6: "a", 7: "b", 8: "c", 9: "d"})
    book["abas"][2]["linhas"][6][10]["v"] = "?"
    old = [list(row) for row in ROUNDS[2]]
    old[1][10] = "?"
    google = Google(book)
    assert save(google, swaps=[(at(old, 6), ROUNDS[2])]) == good(4)
    assert {c[0] for c in google.touched} == {7} and "insertRowsAfter" not in google.calls and "deleteRow" not in google.calls
    assert written(google) == FULL and [r[13]["v"] for r in tab(google)["linhas"][5:9]] == list("abcd")


def test_a_kill_that_enters_goes_below_the_one_before_it():
    """As linhas de baixo descem inteiras, com o que o analista escreveu ao lado de cada uma."""
    google = Google(clock_tab(notes={6: "a", 7: "b", 8: "c", 9: "d", 10: "round 3"}))
    more = [ROUNDS[2][0], line(2, "Hotancold", clock="1:30"), *ROUNDS[2][1:], line(2, "Atom", clock="?")]
    assert save(google, swaps=[(at(ROUNDS[2], 6), more)])["gravadas"] == 6
    assert written(google) == swapped(2, more)
    assert [v(r[13]) for r in tab(google)["linhas"][5:12]] == ["a", "", "b", "c", "d", "", "round 3"]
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
    assert reply == good(3)
    assert written(google) == swapped(2, less)
    assert google.deleted == [[""] * 17]                             # o que saiu já estava em branco
    assert [v(r[13]) for r in tab(google)["linhas"][5:9]] == [*notes.values(), "round 3"]
    assert (len(tab(google)["linhas"]), tab(google)["filtro"]["nl"]) == (30, 30)


@pytest.mark.parametrize("mine", ["bela jogada", 7, True, {"v": "", "nota": "ver de novo"}, {"v": "", "f": '=IF(1;"";"")'},
                                  {"v": 0.5, "f": "=J7*2"}])
def test_a_row_with_something_of_his_is_never_deleted(mine):
    google = Google(clock_tab(notes={7: mine}))
    less = [ROUNDS[2][0], *ROUNDS[2][2:]]                            # a morte do Atom, na linha 7, saiu
    more = [*ROUNDS[1], line(1, "Atom", clock="?")]                  # (e o round 1 ganhou uma: tudo desce um)
    reply = save(google, [line(6)], [(at(ROUNDS[2], 6), less), (at(ROUNDS[1], 2), more)])
    assert reply["ok"] and (reply["gravadas"], reply["primeiras"]) == (9, [23]) and not google.deleted
    assert "a linha 8 da aba" in reply["aviso"] and "ficou em branco: tem algo seu à direita" in reply["aviso"]
    row = tab(google)["linhas"][7]
    want = mine if isinstance(mine, dict) else {"v": mine}
    assert {k: row[13][k] for k in want} == want and {v(c) for c in row[:13]} == {""}
    assert written(google) == [*more, *less, *FULL[8:], line(6)]     # a linha em branco não é de round nenhum


def test_of_two_equal_rows_the_one_without_a_note_leaves():
    two = [line(1, clock="?"), line(1, clock="?")]
    google = Google(clock_tab(two, notes={3: "esta"}))
    assert save(google, swaps=[(at(two, 2), two[:1])], free=4)["aviso"] == ""
    assert written(google) == two[:1] and v(tab(google)["linhas"][1][13]) == "esta"
    # a caixinha desmarcada não é nada escrito
    box = {"v": False, "regra": {"tipo": "CHECKBOX"}}
    google = Google(clock_tab(two, notes={2: box, 3: dict(box)}))
    assert save(google, swaps=[(at(two, 2), two[:1])], free=4)["aviso"] == "" and len(google.deleted) == 1


def test_many_swaps_and_new_rows_at_once():
    google = Google(clock_tab(notes={n: f"linha {n}" for n in (2, 6, 13, 14, 21)}))
    a = [*ROUNDS[1], line(1, "Atom", clock="0:50"), line(1, "GMZ", "Died", "0:49")]
    b = ROUNDS[2][:1]
    c = [*ROUNDS[3][:1], line(3, "Atom", clock="?"), *ROUNDS[3][1:]]
    e = [line(5, "Atom", clock="2:01"), *ROUNDS[5][1:]]
    new = round_(6)
    swaps = [(at(ROUNDS[5], 18), e), (at(ROUNDS[1], 2)[::-1], a), (at(ROUNDS[3], 10)[::-1], c), (at(ROUNDS[2], 6), b)]
    # (entram três linhas e saem três: as novas começam onde começariam)
    assert save(google, new, swaps) == good(20, 22)
    want = [*a, *b, *c, *ROUNDS[4], *e, *new]
    assert written(google) == want and google.deleted == [[""] * 17] * 3
    right = {v(r[13]): [v(r[7]), v(r[3])] for r in tab(google)["linhas"] if v(r[13])}
    assert right == {"linha 2": ["Spiritz", 1], "linha 6": ["Spiritz", 2], "linha 13": ["Kason", 3], "linha 14": ["Spiritz", 4],
                     "linha 21": ["Kason", 5]}


def test_the_same_map_twice_in_a_day_only_changes_the_match_asked():
    """Dois rounds com a mesma Data, Team, Mapa e Round: o programa separa pelo link, e o script só mexe nas linhas pedidas."""
    other = [[*row[:12], row[12].replace("abcdefghijk", "outro_video")] for row in ROUNDS[2]]
    google = Google(clock_tab([*ROUNDS[2], *other]))
    more = [*other, line(2, "Atom", clock="?")]
    assert save(google, [line(3)], [(at(other, 6), more)], free=10)["primeiras"] == [11]
    assert written(google) == [*ROUNDS[2], *more, line(3)]
    google = Google(clock_tab([*ROUNDS[2], *other]))
    assert save(google, [line(3)], [(at(ROUNDS[2], 2), ROUNDS[2][:2])], free=10)["primeiras"] == [8]
    assert written(google) == [*ROUNDS[2][:2], *other, line(3)]


def test_the_rows_of_a_round_may_be_far_apart():
    """Ele ordenou a aba por jogador: cada kill continua na linha dela, e a que entra vai embaixo da última do round."""
    rows = sorted(FULL, key=lambda row: (row[7], row[3]))
    lines = {tuple(row): i for i, row in enumerate(rows, 2)}
    google = Google(clock_tab(rows, notes={lines[tuple(ROUNDS[2][0])]: "a", lines[tuple(ROUNDS[2][3])]: "b"}))
    before = sorted([lines[tuple(row)], *row] for row in ROUNDS[2])
    more = [line(2, "Hotancold", clock="2:59"), [*ROUNDS[2][0][:10], "2:19", *ROUNDS[2][0][11:]], *ROUNDS[2][1:]]
    assert save(google, swaps=[(before, more)])["ok"]
    after = [[*more[1]] if row == ROUNDS[2][0] else row for row in rows]
    after.insert(max(b[0] for b in before) - 1, more[0])
    assert written(google) == after
    notes = {v(r[13]): v(r[7]) for r in tab(google)["linhas"] if v(r[13])}
    assert notes == {"a": "Spiritz", "b": "Kason"} and {c[0] for c in google.touched} == {
        lines[tuple(ROUNDS[2][0])], max(b[0] for b in before) + 1}
    # sem nada ao lado também: a linha é dele, na ordem que ele escolheu
    google = Google(clock_tab(rows))
    turned = [ROUNDS[2][3], ROUNDS[2][2], ROUNDS[2][1], more[1]]
    assert save(google, swaps=[(before, turned)]) == good(4)
    assert written(google) == [more[1] if row == ROUNDS[2][0] else row for row in rows]
    # e a que sai: só a linha dela
    google = Google(clock_tab(rows))
    assert save(google, swaps=[(before, ROUNDS[2][1:])])["ok"]
    assert written(google) == [row for row in rows if row != ROUNDS[2][0]] and len(google.deleted) == 1


# ------------------------------------------------------------------ o que é recusado

def test_nothing_is_written_when_a_row_is_not_the_one_he_saw():
    for col, value in ((1, {"v": "outro"}), (0, day("2026-07-02")), (10, {"v": 141 / 1440, "n": CLOCK}), (11, {"v": "x"}),
                       (12, {"v": "Link", "link": "https://youtu.be/outro"}), (3, {"v": 9}), (9, {"v": "Outro"})):
        book = clock_tab()
        book["abas"][2]["linhas"][6][col] = value
        google = Google(book)
        plain = Google(clock_tab())                                  # (o que o programa viu)
        for asked in (([line(6)], [(at(ROUNDS[2], 6), ROUNDS[2][:2])]), ([(7, [line(6)])],), ([(6, [line(6)])],)):
            reply = google.ask(**request(plain, *asked))             # o round trocado, e a vizinha de cima e a de baixo
            assert reply["erro"] == "mudou" and [d[:2] for d in reply["diferentes"]] == [[7, col + 1]], col
            assert not google.touched and "insertRowsAfter" not in google.calls and "deleteRow" not in google.calls
    # uma linha a mais no meio, ou a aba mais curta
    book = clock_tab()
    book["abas"][2]["linhas"].insert(3, book["abas"][2]["linhas"][3])
    assert save(Google(book), swaps=[(at(ROUNDS[2], 6), ROUNDS[2][:2])])["erro"] == "mudou"
    assert save(Google(clock_tab()), swaps=[(at(ROUNDS[2], 60), ROUNDS[2][:2])])["erro"] == "mudou"
    assert Google(clock_tab([])).ask(**request(Google(clock_tab()), [(1, [line(6)])], free=2))["erro"] == "mudou"
    assert save(Google(sheet()), [line(6)])["erro"] == "mudou"                        # a aba não existe mais


def test_the_links_are_the_same_in_the_program():
    """O programa troca o link que o script recusaria: a regra tem que ser a mesma nos dois lados."""
    code = SCRIPT_FILE.read_text(encoding="utf-8")
    rule = re.search(r"const LINK_DO_YOUTUBE = /\^(.+)\$/;", code)[1]
    assert rule.replace("\\/", "/") == C._LINK_RE.pattern


def test_values_have_a_closed_rule_per_column():
    bad = {0: ["", "07/01/26", "2026-02-30", 46204], 1: ["", "=A1", "+1", "-", "@x", "'x", " x", "a\nb", "x" * 61, 1907],
           2: ["", "=1"], 3: [0, 16, 1.5, "3", ""], 4: ["=1", 1], 5: ["w", "V", 1], 6: ["=1", 32], 7: ["", "=1"],
           8: ["", "kill", "Morte"], 9: ["=1", "@x", "-", 3, "a\nb", "x" * 61],
           10: ["4:00", "02:20", "2:60", "2:2", "-", 140, "plant +0:12"], 11: ["?", "4:00", 12],
           12: ["http://www.youtube.com/watch?v=a", "https://exemplo.com/a", "https://youtube.com.mal.com/a", "Link", "=1", 1]}
    google = Google(clock_tab())
    tried = [line(6, clock="2:20", after="0:10"), line(6, clock="?", after="0:10")]   # o relógio ou o depois do plant
    for col, value in ((col, value) for col, tries in bad.items() for value in tries):
        tried.append([*line(6)[:10], "" if col == 11 else "2:20", *line(6)[11:]])
        tried[-1][col] = value
    near = {"depois_de": 21, "acima": FULL[-1], "abaixo": [""] * 13}
    asked = [{"novas": [{**near, "linhas": [line(6), row]}], "trocas": []} for row in tried]
    asked += [{"novas": [], "trocas": [{"antes": at(ROUNDS[2], 6), "depois": [row]}]} for row in tried]
    replies = google.run(*(json.dumps({"chave": KEY, "acao": "gravar_relogio", "versao_da_aba": "existe", "livre": 22, **a})
                           for a in asked))
    assert len(replies) == 2 * len(tried) > 100
    for a, reply in zip(asked, replies, strict=True):
        assert json.loads(reply["texto"])["erro"] == "valor", a
    assert not google.touched and "openById" not in google.calls     # nem abre a planilha
    for link in ("https://youtu.be/abc?t=1", "https://youtube.com/live/abc", "https://m.youtube.com/watch?v=abc"):
        assert save(Google(clock_tab()), [[*line(6)[:12], link]])["ok"], link
    for link in ("https://www.youtube.com/redirect?q=http://exemplo.com", "https://www.youtube.com/", "https://youtu.be/"):
        assert save(Google(clock_tab()), [[*line(6)[:12], link]])["erro"] == "valor", link      # (o 1º leva a outro site)


def test_broken_requests_are_refused():
    google = Google(clock_tab())
    old = at(ROUNDS[2], 6)
    mixed = [*ROUNDS[2][:1], *ROUNDS[3][:1]]
    end = {"depois_de": 21, "acima": FULL[-1], "abaixo": [""] * 13, "linhas": [line(6)]}
    for swaps in ([([], ROUNDS[2])], [(old, [])], [(old, mixed)], [([*old, [10, *ROUNDS[3][0]]], ROUNDS[2])],
                  [(old, ROUNDS[2]), (old[:1], ROUNDS[2][:1])], [([[1, *line()]], ROUNDS[2])], [([["6", *line()]], ROUNDS[2])],
                  [([line()], ROUNDS[2])], [([[25, *[""] * 13]], ROUNDS[2])]):
        assert save(google, swaps=swaps)["erro"] == "valor", swaps
    for new in ("x", [None], [line(6)], [{**end, "linhas": []}], [{**end, "linhas": [line()[:11]]}], [{**end, "linhas": None}],
                [{**end, "linhas": [[*line(), ""]]}], [{**end, "linhas": [[{"a": 1}, *line()[1:]]]}],
                [{**end, "linhas": [line()] * 1700}],
                [{**end, "depois_de": 0}], [{**end, "depois_de": 22}], [{**end, "depois_de": "21"}], [{**end, "acima": []}],
                [{**end, "abaixo": None}], [end, {**end, "abaixo": [None] * 13}]):
        assert google.ask(**{**request(google), "novas": new})["erro"] == "valor", new
    for extra in ({"versao_da_aba": "outra"}, {"livre": None}, {"livre": "22"}, {"livre": 1}, {"versao_da_aba": "nova"},
                  {"versao_da_aba": "nova", "livre": 2, "novas": [], "trocas": [{"antes": old, "depois": ROUNDS[2]}]},
                  {"trocas": [None]}, {"trocas": "x"}):
        assert google.ask(**{**request(google), "novas": [end], **extra})["erro"] == "valor", extra
    assert not google.touched
    assert google.ask(acao="gravar_relogio") == good(0) and "openById" not in google.calls


def test_a_formula_in_the_columns_of_the_program_is_not_erased():
    book = clock_tab()
    book["abas"][2]["linhas"][6][6] = {"v": "2F CEO", "f": "=G6"}
    google = Google(book)
    before = read(google)["linhas"][4:8]
    assert before[1][7] == "=G6"
    reply = save(google, swaps=[(before, ROUNDS[2])])
    assert reply["erro"] == "formula" and "linha 7" in reply["mensagem"] and not google.touched
    assert save(google, [line(6)])["ok"]                             # (nas linhas novas ela não atrapalha)
    for at_line, text in ((0, '=IMPORTRANGE("x";"y")'), (1, "=ARRAYFORMULA(1)")):
        book = clock_tab()
        book["abas"][2]["linhas"][at_line][0] = {**(day("2026-07-01") if at_line else {"v": "Date"}), "f": text}
        google = Google(book)
        assert save(google, [line(6)])["erro"] == "formula" and not google.touched


# ------------------------------------------------------------------ o Google falha ou alguém digita no meio

CHANGE = ([(9, round_(7)[:2]), (21, [line(6), line(6, "Atom", "Died", "?")])],
          [(at(ROUNDS[1], 2), [*ROUNDS[1][:2], line(1, "Hotancold", clock="1:00"), *ROUNDS[1][2:]]),
           (at(ROUNDS[3], 10), ROUNDS[3][1:3]), (at(ROUNDS[4], 14), [[*row[:5], "L", *row[6:]] for row in ROUNDS[4]])])
DONE = [*CHANGE[1][0][1], *ROUNDS[2], *CHANGE[0][0][1], *CHANGE[1][1][1], *CHANGE[1][2][1], *ROUNDS[5], *CHANGE[0][1][1]]
NOTES = {3: "a", 8: "b", 15: "c", 21: "d"}


def test_what_someone_types_during_the_checks_is_not_erased():
    google = Google(clock_tab(notes=NOTES))
    assert save(google, *CHANGE)["ok"] and written(google) == DONE
    google = Google(clock_tab(notes=NOTES))
    save(google, *CHANGE)
    before_write = google.order[:next(i for i, name in enumerate(google.order) if name in ("setNumberFormats", "setValues"))]
    assert before_write[-2:] == ["getValues", "flush"] and before_write.count("insertRowsAfter") == 3
    opened = before_write.index("insertRowsAfter")
    for n in range(1, len(before_write) + 1):
        for spot, col in ((3, 2), (3, 10)):                         # (acima da linha que entra: o número é o mesmo)
            typed = {"antes_da": n, "l": spot, "c": col, "v": "dele", "aba": 2}
            google = Google(clock_tab(notes=NOTES), falhas={"edicao": typed})
            reply = save(google, *CHANGE)
            assert reply["erro"] == "mudou", (n, before_write[n - 1], col)
            want = [list(row) for row in FULL]
            want[1][col - 1] = "dele"
            assert written(google) == want and len(tab(google)["linhas"]) == 31
            assert right_side(google) == {"a": ["Atom", 1], "b": ["GMZ", 2], "c": ["Atom", 4], "d": ["Kason", 5]}
    assert opened < len(before_write) - 1


@pytest.mark.parametrize("what", [{"ordena": 8}, {"insere": 2}])
def test_someone_who_moves_the_rows_during_the_write_is_told(what):
    """Entre a última leitura e a gravação ninguém segura a aba: se ele a ordena bem ali, linhas de outros rounds podem se
    perder. O que não pode é a resposta dizer que está tudo certo, dizer que desfez sem ter desfeito, ou apagar linha cheia."""
    google = Google(clock_tab(notes=NOTES))
    assert save(google, *CHANGE)["ok"]
    calls, done = google.order, sorted(map(str, DONE))
    seen = set()
    for n in range(1, len(calls) + 1):
        google = Google(clock_tab(notes=NOTES), falhas={"mexe": {"antes_da": n, "aba": 2, **what}})
        reply = save(google, *CHANGE)
        rows, told = sorted(map(str, written(google))), "enquanto o programa gravava" in reply.get("mensagem", "") + reply.get(
            "aviso", "")
        if any(set(row) != {""} for row in google.deleted):          # (bem no instante em que a linha sai: não há o que fazer)
            assert calls[n - 1] == "deleteRow" and told and "confira" in reply["aviso"]
        elif reply["ok"]:
            assert rows == done, (n, calls[n - 1])                   # nada se perdeu
        elif reply["erro"] == "mudou":
            assert rows == sorted(map(str, FULL)), (n, calls[n - 1])
        else:
            assert reply["erro"] == "mexeram" and reply["desfeito"] is False, (n, calls[n - 1], reply)
            assert told and "Histórico de versões" in reply["mensagem"]
        seen.add((reply["ok"], reply.get("erro", ""), told))
    assert {(False, "mudou", False), (False, "mexeram", True), (True, "", True)} <= seen


def test_someone_who_types_in_another_round_during_the_write_changes_nothing():
    google = Google(clock_tab())
    save(google, [line(6)])
    calls = google.order
    for n in range(calls.index("setValues") + 1, len(calls) + 1):
        google = Google(clock_tab(), falhas={"edicao": {"antes_da": n, "l": 7, "c": 11, "v": 66 / 1440, "aba": 2}})
        assert save(google, [line(6)]) == good(1, 22) and written(google)[5][10] == "1:06"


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
            assert rows == DONE and reply["gravadas"] == 15, (n, calls[n - 1])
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
    for faults in ({"gravacoes": {"4": "recusado"}}, {"gravacoes": {"4": "recusado"}, "link": "recusado"}):
        book = clock_tab(notes=NOTES)
        lines = book["abas"][2]["linhas"]
        for row in lines[13:17]:
            row[1] = {"v": "1907", "n": "General"}                   # um número guardado como texto
        lines[14][6] = {"v": "2F CEO", "n": "General"}
        lines[15][10]["n"] = "hh:mm"
        lines[13][12] = {"v": "Link", "link": ROUNDS[4][0][12], "estilo": "vermelho", "n": "@"}      # ele pôs clicável
        old = round_(4, team="1907")
        google = Google(copy.deepcopy(book), falhas=faults)
        reply = save(google, CHANGE[0], [*CHANGE[1][:2], (at(old, 14), CHANGE[1][2][1])])
        if "link" in faults:                                         # (o Google recusa o link clicável na volta)
            assert reply["desfeito"] is False and [d[:2] for d in reply["diferentes"]] == [[17, 13]]
            continue
        assert reply["erro"] == "interno" and reply["desfeito"] is True and "nada ficou gravado" in reply["mensagem"]
        plain = Google(copy.deepcopy(book))
        plain.ask(acao="ler_relogio")                                # (as células por extenso, sem gravar nada)

        def clean(b):
            return [[{k: x for k, x in c.items() if x is not None} for c in r] for r in tab(b)["linhas"]]
        assert clean(google) == clean(plain) and tab(google)["filtro"] == tab(plain)["filtro"]


def test_a_value_read_back_different_undoes_everything():
    """Se o Google entendesse o relógio de outro jeito, nada ficaria na aba."""
    google = Google(clock_tab())
    save(google, [line(6)])
    after = google.order.index("setValues") + 3
    google = Google(clock_tab(), falhas={"edicao": {"antes_da": after, "l": 22, "c": 11, "v": 0.5, "aba": 2}})
    reply = save(google, [line(6)])
    assert reply["desfeito"] is True and "a célula K22 ficou com outro valor" in reply["mensagem"]
    assert written(google) == FULL and len(tab(google)["linhas"]) == 31


@pytest.mark.parametrize("method", ["insertRowsAfter", "insertRowsBefore"])
def test_rows_that_came_in_without_an_answer_leave_again(method):
    """O Google pôs as linhas e caiu antes de responder: elas estão em branco no meio da aba, e saem."""
    asked = [(1, round_(8)), *CHANGE[0]]
    google = Google(clock_tab(notes=NOTES))
    assert save(google, asked, CHANGE[1])["ok"] and written(google) == [*round_(8), *DONE]
    for n in range(1, google.calls[method] + 1):
        for done in (True, False):
            google = Google(clock_tab(notes=NOTES), falhas={"do_metodo": {"nome": method, "vez": n, "feito": done}})
            reply = save(google, asked, CHANGE[1])
            assert reply["erro"] == "interno" and reply["desfeito"] is True and "linha em branco" not in reply["mensagem"]
            assert written(google) == FULL and len(tab(google)["linhas"]) == 31
            assert right_side(google) == {"a": ["Atom", 1], "b": ["GMZ", 2], "c": ["Atom", 4], "d": ["Kason", 5]}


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
        link.write_clock([(1, [line()])], create=True)
    assert err.value.code == "mudou" and not google.order            # sem ler antes, nem vai ao Google
    assert link.read_clock()["existe"] is False
    rows = [[dt.date(2026, 7, 1), *row[1:]] for row in ROUNDS[2]]
    assert link.write_clock([(1, rows)], create=True) == 4 and (link.clock_first, link.notice) == ([2], "")
    with pytest.raises(OficialError) as err:
        link.write_clock([(1, rows)], create=True)
    assert err.value.code == "mudou" and not err.value.unsure
    seen = link.read_clock()
    assert seen["linhas"] == at(ROUNDS[2], 2) and seen["livre"] == 6
    more = [*ROUNDS[2], line(2, "Atom", clock="?")]
    # um round antes, um depois e um que não tinha nada para mandar, junto com uma troca
    asked = [(5, ROUNDS[3]), (5, []), (1, ROUNDS[1])]
    assert link.write_clock(asked, [(seen["linhas"], more)]) == 13 and link.clock_first == [11, 0, 2]
    with pytest.raises(OficialError) as err:                         # a leitura de antes não vale mais
        link.write_clock([(5, ROUNDS[4])])
    assert err.value.code == "mudou"
    assert [row[1:] for row in link.read_clock()["linhas"]] == [*ROUNDS[1], *more, *ROUNDS[3]]
    google.order = []
    assert link.write_clock([]) == link.write_clock([(5, [])]) == 0 and not google.order and link.clock_first == []
    tab(google)["linhas"][3][13] = {"v": "minha"}
    seen = link.read_clock()["linhas"]
    assert link.write_clock([], [(seen[:4], [r[1:] for r in seen[:4] if r[0] != 4])]) == 3
    assert "a linha 4 da aba" in link.notice


def test_client_says_when_the_script_is_older_or_answers_garbage():
    google = Google(sheet())
    google.code = script_before_the_picks(google.code)
    link = Oficial(URL, KEY, post=google)
    with pytest.raises(OficialError) as err:
        link.read_clock()
    assert err.value.code == "versao" and str(err.value) == oficial_rede.UPDATE_CLOCK
    link._clock_free = 2
    with pytest.raises(OficialError) as err:
        link.write_clock([(1, [line()])], create=True)
    assert err.value.code == "versao" and not err.value.unsure
    assert link.read()["ok"]                                         # o resto da ligação continua igual
    for answer in (b'{"ok":true}', b'{"ok":true,"existe":true,"cabecalho":[],"linhas":[[1]],"livre":2}',
                   b'{"ok":true,"existe":true,"cabecalho":[],"linhas":[]}',
                   b'{"ok":true,"existe":true,"cabecalho":[],"linhas":[[2,"","","",1,null,"","","","","","",""]],"livre":3}'):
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
        link.write_clock([(21, [line(6)])])
    assert err.value.unsure and err.value.code == "resposta"
    with pytest.raises(OficialError) as err:
        link.write_clock([(21, [line(6)])])
    assert err.value.code == "mudou"
    assert [row[1:] for row in link.read_clock()["linhas"]] == [*FULL, line(6)]


# ------------------------------------------------------------------ a aba de antes da coluna "Opponent"

def old_layout(book: dict) -> dict:
    """A planilha com a aba como ela era antes da coluna (12 colunas do programa; o resto do analista a partir da 13ª)."""
    old = book["abas"][2]
    old["linhas"] = [row[:9] + row[10:] for row in old["linhas"]]
    old["condicional"] = [{**rule, "nc": 12} for rule in old["condicional"]]
    if old["filtro"]:
        old["filtro"]["nc"] = 12
    return book


def unnamed(rows: list[list]) -> list[list]:
    """As linhas como o programa as vê numa aba sem a coluna: com o adversário vazio."""
    return [[*row[:9], "", *row[10:]] for row in rows]


def old_request(*new, rows=FULL, **kw) -> dict:
    """O pedido de um programa que leu a aba sem a coluna (as linhas dela são ``rows``)."""
    body = request(Google(clock_tab(rows)), *new, **kw)
    for block in body["novas"]:
        block["acima"], block["abaixo"] = unnamed([block["acima"], block["abaixo"]])
    return {**body, "versao_da_aba": "sem_coluna"}


def whole(google: Google) -> list[list]:
    """Tudo o que está escrito na aba, célula por célula."""
    return [[v(c) for c in row] for row in tab(google)["linhas"]]


HIS = {2: "boa", 7: {"v": 12, "f": "=1*12"}, 9: {"v": "rever", "nota": "vídeo"}, 30: "resumo"}


def test_the_old_tab_is_read_with_the_column_empty_and_left_alone():
    google = Google(old_layout(clock_tab(notes=HIS)))
    before = whole(google)
    reply = read(google)
    assert reply["sem_coluna"] is True and reply["cabecalho"] == HEAD and reply["livre"] == 22
    assert [row[1:] for row in reply["linhas"]] == unnamed(FULL)
    assert whole(google) == before and not google.touched and "insertColumnAfter" not in google.calls


def test_the_column_enters_after_event_and_nothing_of_his_is_lost():
    google = Google(old_layout(clock_tab(notes=HIS)))
    before = whole(google)
    link = Oficial(URL, KEY, post=google)
    seen = link.read_clock()["linhas"]
    named = [[*row[:9], "Ashn" if row[8] != "Plant" else "", *row[10:]] for row in ROUNDS[2]]
    assert link.write_clock([], [([list(x) for x in seen if x[4] == 2], named)]) == 4
    assert "ganhou a coluna \"Opponent\" depois de \"Event\" (a coluna J)" in link.notice
    after = whole(google)
    # cada célula de antes está uma coluna para a direita a partir da J, e nada mais mudou além dos nomes do round 2
    for n, (old, new) in enumerate(zip(before, after, strict=True), 1):
        assert new[:9] == old[:9] and new[10:] == old[9:], n
        assert new[9] == ("Opponent" if n == 1 else "Ashn" if n in (6, 7, 9) else ""), n
    assert written(google) == [*unnamed(ROUNDS[1]), *named, *unnamed([r for k in (3, 4, 5) for r in ROUNDS[k]])]
    new = tab(google)
    assert new["linhas"][1][9]["n"] == "@" and new["larguras"]["10"] == 140
    assert new["filtro"]["nc"] == 13 and new["condicional"][0]["nc"] == 13 and not google.deleted
    assert new["linhas"][6][13] == {"v": 12, "f": "=1*12"} and new["linhas"][8][13]["nota"] == "vídeo"
    # agora a aba é a nova: a leitura diz, e o que foi visto sem a coluna não vale mais
    assert link.read_clock()["sem_coluna"] is False
    again = google.ask(**{**request(google, [line(6)]), "versao_da_aba": "sem_coluna"})
    assert again["erro"] == "mudou" and "já está lá" in again["mensagem"] and not google.touched


def test_new_rows_in_the_old_tab_bring_the_column():
    google = Google(old_layout(clock_tab()))
    link = Oficial(URL, KEY, post=google)
    link.read_clock()
    assert link.write_clock([(21, [line(6)])]) == 1
    assert written(google) == [*unnamed(FULL), line(6)] and whole(google)[0][:13] == HEAD


def test_a_narrow_old_tab_and_one_without_rows():
    book = old_layout(clock_tab(right=0))
    google = Google(book)
    link = Oficial(URL, KEY, post=google)
    assert link.read_clock()["sem_coluna"] and link.write_clock([(21, [line(6)])]) == 1
    assert whole(google)[0] == HEAD and written(google)[-1] == line(6)
    google = Google(old_layout(clock_tab([], blank=3)))
    link = Oficial(URL, KEY, post=google)
    assert link.read_clock()["linhas"] == [] and link.write_clock([(1, [line(6)])]) == 1
    assert written(google) == [line(6)]


def test_nothing_changes_when_the_column_can_not_enter():
    # a aba mudou depois da leitura (uma linha a mais): nem a coluna entra
    google = Google(old_layout(clock_tab([*FULL, line(6)], notes=HIS)))
    before = whole(google)
    reply = google.ask(**old_request([line(7)]))
    assert reply["erro"] == "mudou" and whole(google) == before and "insertColumnAfter" not in google.calls
    # o programa viu a coluna e ela não está lá
    reply = google.ask(**request(Google(clock_tab()), [line(6)]))
    assert reply["erro"] == "mudou" and "saiu" in reply["mensagem"] and whole(google) == before
    # a aba é protegida: a planilha recusa a coluna
    google = Google(old_layout(clock_tab(notes=HIS)), falhas={"coluna": True})
    before = whole(google)
    reply = google.ask(**old_request([line(6)]))
    assert reply["erro"] == "interno" and reply["desfeito"] is True and "não deixou criar a coluna" in reply["mensagem"]
    assert whole(google) == before and not google.touched


@pytest.mark.parametrize("title, column", [("Opponent", 12), ("oponente", 14)])
def test_a_column_of_his_with_that_name_elsewhere_is_refused(title, column):
    book = old_layout(clock_tab())
    book["abas"][2]["linhas"][0][column] = {"v": title}
    google = Google(book)
    for reply in (google.ask(acao="ler_relogio"), google.ask(**old_request([line(6)]))):
        assert reply["erro"] == "cabecalho" and "fora do lugar" in reply["mensagem"] and not google.touched
    assert "insertColumnAfter" not in google.calls


def test_the_column_he_made_by_hand_is_used():
    google = Google(clock_tab(head=[*HEAD[:9], "Oponente", *HEAD[10:]]))
    reply = read(google)
    assert reply["sem_coluna"] is False and reply["cabecalho"] == HEAD
    assert save(google, [line(6)]) == good(1, 22) and "insertColumnAfter" not in google.calls


def test_the_opponent_goes_with_its_kill():
    """Duas kills do mesmo jogador na mesma hora: a anotação dele fica com o mesmo adversário."""
    two = [line(1, "Atom", clock="1:00", opp="Ashn"), line(1, "Atom", clock="1:00", opp="Kyno")]
    google = Google(clock_tab(two, notes={2: "no Ashn", 3: "no Kyno"}))
    turned = [two[1], two[0], line(1, "Atom", clock="0:50", opp="?")]
    assert save(google, swaps=[(at(two, 2), turned)], free=4)["ok"]
    assert {v(r[13]): v(r[9]) for r in tab(google)["linhas"][1:] if v(r[13])} == {"no Ashn": "Ashn", "no Kyno": "Kyno"}


@pytest.mark.parametrize("typed", ["-", "+1", "@ashn", "x" * 61, "Ashn\nou Kyno"])
def test_what_he_typed_as_opponent_goes_back_as_it_was(typed):
    # uma anotação dele na "Opponent" de um round que ainda ganha alguma coisa não pode barrar os horários do envio
    rows = [[*row] for row in FULL]
    rows[4][9] = typed                                  # a 1ª linha do round 2 (linha 6 da aba)
    google = Google(clock_tab(rows))
    before = at(rows[4:8], 6)
    after = [[*row] for row in rows[4:8]]
    after[1][9] = "Kyno"
    assert save(google, swaps=[(before, after)])["ok"]
    assert written(google)[4][9] == typed and written(google)[5][9] == "Kyno"
    # o mesmo valor em outra linha do round (ele copiou) também passa; um que não está na aba, não
    again = [[*row] for row in after]
    again[3][9] = "-"
    reply = save(google, swaps=[(at(after, 6), again)])
    assert reply["ok"] if typed == "-" else reply["erro"] == "valor"
    # e o que começa como fórmula o script não grava de volta
    formula = [[*row] for row in FULL]
    formula[4][9] = "=1+1"
    google = Google(clock_tab(formula))
    before = at(formula[4:8], 6)
    assert save(google, swaps=[(before, [[*row] for row in formula[4:8]])])["erro"] == "valor" and not google.touched


def test_a_new_column_left_without_its_title_says_what_to_write():
    google = Google(clock_tab(head=[*HEAD[:9], "", *HEAD[10:]]))
    for reply in (google.ask(acao="ler_relogio"), save(google, [line(6)])):
        assert reply["erro"] == "cabecalho" and 'escreva "Opponent"' in reply["mensagem"] and "coluna J" in reply["mensagem"]
    assert not google.touched


def test_the_opponent_has_the_rule_of_a_short_text():
    google = Google(clock_tab())
    for name in ("Spiff", "?", "TK", "", "a.b"):
        assert save(google, [line(6, opp=name)], free=22)["ok"], name
        google = Google(clock_tab())
    for name in ("=1", "+a", "-a", "@a", " a", "a\nb", "x" * 61, 3):
        assert save(google, [line(6, opp=name)])["erro"] == "valor", name
    assert not google.touched
