"""A ligação com a planilha oficial: o script do Google (rodado de verdade em Node, contra uma planilha
inventada em ``oficial_falso.js``) e o cliente (contra um servidor local que imita o Google)."""

from __future__ import annotations

import copy
import json
import logging
import os
import shutil
import subprocess
import threading
import time
import traceback
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from r6rounds import gui, oficial_rede
from r6rounds.oficial_rede import Oficial, OficialError

HERE = Path(__file__).resolve().parent
NODE = shutil.which("node") or ("/opt/node22/bin/node" if os.path.exists("/opt/node22/bin/node") else None)
needs_node = pytest.mark.skipif(NODE is None, reason="precisa do Node para rodar o script do Google")

SHEET = "planilha_de_mentira_0123456789_abcdefghijklm"
LINK = f"https://docs.google.com/spreadsheets/d/{SHEET}/edit?gid=1#gid=1"
KEY = "chave-de-teste_" + "k" * 28
URL = "https://script.google.com/macros/s/AKfycb_endereco_de_teste/exec"

HEAD = ["Team Name", "HIGHLIGHT", "Round URL", "Round \nNumber", "Ban 1 Nosso", "Tier", "Map", "Bomb", "Side", "Strat",
        "W OR L", "Date", "OPK OR \nOPD", "Nome", "", "Atom\nKills", "Atom\nDied", "Atom\nObjetive",
        "Kason\nKills", "Kason\nDied", "Kason\nObjetivo", "Atom\nOP", "Gomez\nOP", "Hot\nOP", "Spi\nOP", "Kas\nOP", "Atom\n1vX"]
OPS = ("AtomOP", "GomezOP", "HotOP", "SpiOP", "KasOP")
COL = {t.replace("\n", ""): i for i, t in enumerate(HEAD, 1)}
MAPS = {"tipo": "VALUE_IN_LIST", "valores": ["Bank", "Border", "Villa"]}
CHECK = {"tipo": "CHECKBOX"}


def day(text: str, fmt: str = "MM/dd/yy") -> dict:
    """Célula de data: número de série com formato de data, como o Google guarda."""
    import datetime as dt

    return {"v": (dt.date.fromisoformat(text) - dt.date(1899, 12, 30)).days, "n": fmt}


def row(number, team="", when=None, map_="", wl="", **other) -> list:
    line = [""] * len(HEAD)
    line[COL["Team Name"] - 1], line[COL["Round Number"] - 1] = team, number
    line[COL["Date"] - 1] = day(when) if when else {"v": "", "n": "MM/dd/yy"}
    line[COL["Map"] - 1] = {"v": map_, "regra": MAPS}
    line[COL["W OR L"] - 1] = wl
    for name in ("Atom", "Kason"):
        for what in ("Died", "Objetive" if name == "Atom" else "Objetivo"):
            line[COL[name + what] - 1] = {"v": False, "regra": CHECK}
    for title, value in other.items():
        line[COL[title.replace("_", " ")] - 1] = value
    return line


def sheet(blocks=((("Time A", "2026-07-01", "Bank"), 12),), blank=2, zone="America/Sao_Paulo", head=HEAD) -> dict:
    """Aba com os blocos ((time, dia, mapa), quantas linhas preenchidas) e ``blank`` blocos em branco."""
    lines = [list(head)]
    for (team, when, map_), filled in blocks:
        for n in range(1, 13):
            lines.append(row(n, team, when, map_, "W" if n <= filled else ""))
    for _ in range(blank):
        lines += [row(n) for n in range(1, 13)]
    return {"fuso": zone, "abas": [{"nome": "Outra", "linhas": [["x"]]},
                                   {"nome": "Dados das Taticas", "linhas": lines}]}


class Google:
    """O script de verdade contra a planilha de mentira. Serve de ``post`` para o cliente."""

    def __init__(self, planilha: dict, script_zone: str = "Asia/Tokyo", falhas: dict | None = None) -> None:
        self.sheet, self.zone, self.faults = planilha, script_zone, falhas or {}
        self.code = oficial_rede.script_text(LINK, KEY)
        self.touched: list = []
        self.calls: dict = {}
        self.order: list[str] = []
        self.deleted: list = []                              # os valores das linhas apagadas, e o nome das abas pedidas
        self.opened: list[str] = []

    def run(self, *bodies) -> list[dict]:
        data = {"codigo": self.code, "planilha": self.sheet, "pedidos": list(bodies), "falhas": self.faults}
        out = subprocess.run([NODE, str(HERE / "oficial_falso.js")], input=json.dumps(data).encode(),
                             capture_output=True, timeout=60, env={**os.environ, "TZ": self.zone})
        assert out.returncode == 0, out.stderr.decode()
        reply = json.loads(out.stdout)
        self.sheet, self.touched, self.calls = reply["planilha"], reply["tocadas"], reply["chamadas"]
        self.order, self.deleted, self.opened = reply["ordem"], reply["apagadas"], reply["abertas"]
        for r in reply["respostas"]:
            assert KEY not in r["texto"] and SHEET not in r["texto"]
        return reply["respostas"]

    def ask(self, **request) -> dict:
        [reply] = self.run(json.dumps({"chave": KEY, **request}))
        assert reply["tipo"] == "JSON"
        return json.loads(reply["texto"])

    def write(self, cells, titles=None, **extra) -> dict:
        titles = titles or {str(c[1]): HEAD[c[1] - 1] for c in cells}
        return self.ask(acao="gravar", titulos=titles, celulas=cells, **extra)

    def __call__(self, url, body, timeout) -> bytes:
        replies = self.run(body.decode("utf-8"))
        if not replies:                                      # (``falhas`` "morre": o Google cortou o script)
            raise TimeoutError("demorou")
        return replies[0]["texto"].encode("utf-8")

    def cell(self, line: int, col: int) -> object:
        return self.sheet["abas"][1]["linhas"][line - 1][col - 1]["v"]


def values(planilha: dict) -> list:
    """Só os valores, os formatos e as fórmulas (a planilha de mentira volta com as células por extenso)."""
    return [[(c["v"], c.get("n"), c.get("f")) if isinstance(c, dict) else (c, None, None) for c in line]
            for line in planilha["abas"][1]["linhas"]]


# ------------------------------------------------------------------ o script: ler

@needs_node
@pytest.mark.parametrize("sheet_zone, script_zone", [("America/Sao_Paulo", "Asia/Tokyo"), ("Asia/Tokyo", "America/Los_Angeles"),
                                                     ("Pacific/Auckland", "Etc/GMT"), ("Etc/GMT", "Pacific/Auckland")])
def test_read_gives_typed_values_and_the_day_of_the_sheet(sheet_zone, script_zone):
    book = sheet(blocks=[(("Time A", "2026-07-01", "Bank"), 12), (("Time B", "2026-12-31", "Villa"), 12)], zone=sheet_zone)
    lines = book["abas"][1]["linhas"]
    lines[1][COL["AtomKills"] - 1] = 2
    lines[1][COL["AtomDied"] - 1] = {"v": True, "regra": CHECK}
    lines[2][COL["Bomb"] - 1] = day("2026-03-02")                  # o "3-2" que o Google virou data sozinho
    lines[3][COL["Round URL"] - 1] = {"v": "abc", "f": "=A1"}
    lines[4][COL["Ban 1 Nosso"] - 1] = {"v": "x", "f": "=ARRAYFORMULA(1)"}
    lines[0][COL["Tier"] - 1] = {"v": "Tier", "f": '={"Tier";1}'}
    reply = Google(book, script_zone).ask(acao="ler")
    assert reply["ok"] and reply["versao"] == 6 and reply["aba"] == "Dados das Taticas" and reply["primeira"] == 2
    assert reply["cabecalho"] == HEAD
    assert reply["maximo"] == 49 and len(reply["linhas"]) == 48     # menos que 360 linhas a mais: vai até o fim da aba
    first = reply["linhas"][0]
    assert first[COL["Date"] - 1] == "2026-07-01" and reply["linhas"][12][COL["Date"] - 1] == "2026-12-31"
    assert first[COL["Round Number"] - 1] == 1 and first[COL["AtomKills"] - 1] == 2
    assert first[COL["AtomDied"] - 1] is True and first[COL["KasonDied"] - 1] is False
    assert first[COL["Bomb"] - 1] == "" and reply["linhas"][1][COL["Bomb"] - 1] == "2026-03-02"
    assert reply["linhas"][40][COL["Date"] - 1] == ""
    assert reply["formulas"] == [[1, COL["Tier"]], [4, COL["Round URL"]]]   # só as das colunas em que o programa escreve


@needs_node
def test_read_stops_360_rows_after_the_last_team():
    google = Google(sheet(blank=60))
    reply = google.ask(acao="ler")
    assert reply["maximo"] == 733 and len(reply["linhas"]) == 12 + 360
    assert sum(google.calls.values()) < 15                          # lê de uma vez, não célula por célula


@needs_node
def test_the_tab_may_change_accents_but_not_the_name():
    book = sheet()
    book["abas"][1]["nome"] = "Dados das Táticas "
    assert Google(book).ask(acao="ler")["aba"] == "Dados das Táticas "
    book = sheet()
    book["abas"][1]["nome"] = "Rounds"
    reply = Google(book).ask(acao="ler")
    assert (reply["ok"], reply["erro"]) == (False, "aba") and "Dados das Taticas" in reply["mensagem"]


def translated(book: dict, name="Round Data") -> dict:
    """A aba como ficou em 23/12: títulos e lado em inglês. (O nome da aba muda depois.)"""
    lines = book["abas"][1]["linhas"]
    new = {"Nome": "Player", "Atom\nObjetive": "Atom\nObjective", "Kason\nObjetivo": "Kason\nObjective", "Ban 1 Nosso": "Ban 1 100T"}
    lines[0] = [new.get(title, title) for title in lines[0]]
    for line in lines[1:]:
        line[COL["Side"] - 1] = {"v": "", "regra": {"tipo": "VALUE_IN_LIST", "valores": ["Attack", "Defense"]}}
    book["abas"][1]["nome"] = name
    return book


@needs_node
@pytest.mark.parametrize("name", ["Dados das Taticas", "Round Data", "ROUND DATA"])
def test_the_tab_in_english(name):
    """Só o nome da aba, "Player" e "Objective" são novos: o resto continua fechado, e a lista do lado só tem as duas palavras."""
    google = Google(translated(sheet(), name))
    reply = google.ask(acao="ler")
    assert reply["aba"] == name and reply["cabecalho"][COL["Nome"] - 1] == "Player" and reply["versao"] == 6
    titles = {str(COL[old]): new for old, new in (("Nome", "Player"), ("AtomObjetive", "Atom\nObjective"),
                                                  ("KasonObjetivo", "Kason\nObjective"), ("Side", "Side"))}
    cells = [[14, COL["Nome"], "", "Atom"], [14, COL["AtomObjetive"], False, True], [14, COL["KasonObjetivo"], False, True],
             [14, COL["Side"], "", "Attack"]]
    assert google.write(cells, titles)["ok"] and google.cell(14, COL["Nome"]) == "Atom" and google.cell(14, COL["Side"]) == "Attack"
    for col, title, value in (("Side", "Side", "Ataque"), ("Ban 1 Nosso", "Ban 1 100T", "MIR"), ("Strat", "Strat", "x")):
        reply = google.write([[15, COL[col], "", value]], {str(COL[col]): title})
        assert reply["erro"] == ("valor" if col == "Side" else "coluna"), title


@needs_node
def test_two_tabs_with_the_old_and_the_new_name_are_refused():
    book = sheet()
    book["abas"].append({"nome": "Round Data", "linhas": copy.deepcopy(book["abas"][1]["linhas"])})
    google = Google(book)
    for reply in (google.ask(acao="ler"), google.write([[14, COL["Nome"], "", "Atom"]])):
        assert reply["erro"] == "aba" and '"Dados das Taticas" e "Round Data"' in reply["mensagem"] and not google.touched


@needs_node
def test_the_older_script_is_said_before_writing_the_english_titles():
    """O código da 0.17.52 recusaria a coluna "Player" com uma frase que não diz o que fazer."""
    google = Google(translated(sheet(), "Dados das Taticas"))
    google.code = script_before_the_picks(google.code)
    link = Oficial(URL, KEY, post=google)
    link.read()
    titles = {COL["Nome"]: "Player", COL["AtomObjetive"]: "Atom\nObjective", COL["Bomb"]: "Bomb"}
    for cell in ((14, COL["Nome"], "", "Atom"), (14, COL["AtomObjetive"], False, True)):
        with pytest.raises(OficialError) as err:
            link.write(titles, [cell])
        assert err.value.code == "versao" and str(err.value) == oficial_rede.UPDATE_TITLES and not google.touched
    assert link.write(titles, [(14, COL["Bomb"], "", "CEO")]) == 1                    # o que não mudou de nome vai
    google.code = oficial_rede.script_text(LINK, KEY)
    link.read()
    assert link.write(titles, [(14, COL["Nome"], "", "Atom"), (14, COL["AtomObjetive"], False, True)]) == 2


@needs_node
def test_without_the_key_the_script_says_nothing_and_does_nothing():
    google = Google(sheet())
    before = values(copy.deepcopy(google.sheet))
    cell = {"titulos": {"3": "Round URL"}, "celulas": [[14, 3, "", "x"]]}
    replies = google.run("GET", None, "", "{torto", "[]", "null", '"texto"', json.dumps({"acao": "ler"}),
                         json.dumps({"chave": KEY[:-1] + "x", "acao": "ler"}), json.dumps({"chave": KEY + "x", "acao": "gravar", **cell}),
                         json.dumps({"chave": [KEY], "acao": "gravar", **cell}))
    assert replies[0] == {"tipo": "TEXT", "texto": "ok"}            # aberto no navegador: resposta neutra
    assert {json.loads(r["texto"])["erro"] for r in replies[1:]} == {"chave"}
    assert "openById" not in google.calls and not google.touched
    assert values(google.sheet) == before

    google.code = oficial_rede.SCRIPT_FILE.read_text(encoding="utf-8")   # script sem a chave trocada: recusa tudo
    [reply] = google.run(json.dumps({"chave": "__CHAVE__", "acao": "ler"}))
    assert json.loads(reply["texto"])["erro"] == "chave"


@needs_node
def test_errors_never_show_the_sheet():
    google = Google(sheet(), falhas={"abrir": "No item with id {id} at https://docs.google.com/spreadsheets/d/{id}/edit"})
    reply = google.ask(acao="ler")                                  # (o Google.run confere a chave e o id)
    assert reply["erro"] == "interno" and "https" not in reply["mensagem"]
    assert Google(sheet()).ask(acao="apagar")["erro"] == "interno"


# ------------------------------------------------------------------ o script: gravar

def new_block(first: int) -> list:
    """Um bloco inteiro (12 rounds) nas linhas em branco."""
    cells = []
    for i in range(12):
        line = first + i
        cells += [[line, COL["Team Name"], "", "Time Ã"], [line, COL["Map"], "", "Villa"],
                  [line, COL["Date"], "", "2026-11-05"], [line, COL["W OR L"], "", "WL"[i % 2]],
                  [line, COL["Round URL"], "", f"https://www.youtube.com/watch?v=abcdefghijk&t={i * 200}s"],
                  [line, COL["AtomDied"], False, bool(i % 3)], [line, COL["KasonObjetivo"], False, i == 4]]
        if i % 2:
            cells.append([line, COL["AtomKills"], "", 3])
    return cells


@needs_node
@pytest.mark.parametrize("sheet_zone, script_zone", [("America/Sao_Paulo", "Asia/Tokyo"), ("Asia/Tokyo", "America/Los_Angeles")])
def test_write_fills_only_what_was_asked(sheet_zone, script_zone):
    google = Google(sheet(zone=sheet_zone), script_zone)
    before = values(copy.deepcopy(google.sheet))
    cells = new_block(14)
    assert google.write(cells) == {"ok": True, "gravadas": len(cells), "nao_conferidas": []}
    asked = {(c[0], c[1]): c[3] for c in cells}
    assert {tuple(t) for t in google.touched} == set(asked) and len(google.touched) == len(asked)
    after = values(google.sheet)
    for r, line in enumerate(after, 1):
        for c, (value, fmt, formula) in enumerate(line, 1):
            if (r, c) not in asked:
                assert (value, fmt, formula) == before[r - 1][c - 1], (r, c)
            elif c != COL["Date"]:
                assert value == asked[r, c] and type(value) is type(asked[r, c])
    assert google.cell(14, COL["Date"]) == 46331                    # 05/11/2026 em dias desde 30/12/1899
    again = google.ask(acao="ler")["linhas"][12]
    assert again[COL["Date"] - 1] == "2026-11-05" and again[0] == "Time Ã"


@needs_node
def test_nothing_is_written_when_one_cell_changed():
    book = sheet()
    book["abas"][1]["linhas"][19][COL["W OR L"] - 1] = "L"          # o analista digitou depois da leitura
    book["abas"][1]["linhas"][20][COL["Date"] - 1] = day("2026-11-04")
    google = Google(book)
    before = values(copy.deepcopy(book))
    reply = google.write(new_block(14))
    assert (reply["ok"], reply["erro"]) == (False, "mudou")
    assert sorted(reply["diferentes"]) == [[20, COL["W OR L"], "L"], [21, COL["Date"], "2026-11-04"]]
    assert not google.touched and values(google.sheet) == before


@needs_node
def test_what_someone_types_during_the_checks_is_not_erased():
    """Os valores são a última coisa lida: em qualquer hora antes da primeira gravação, a edição é vista."""
    google = Google(sheet())
    assert google.write(new_block(14))["ok"]
    before_write = google.order[:google.order.index("setValues")]
    assert len(before_write) > 8
    for n in range(1, len(before_write) + 1):
        google = Google(sheet(), falhas={"edicao": {"antes_da": n, "l": 16, "c": 3, "v": "de outra pessoa"}})
        reply = google.write(new_block(14))
        assert reply["erro"] == "mudou" and reply["diferentes"] == [[16, 3, "de outra pessoa"]], (n, before_write[n - 1])
        assert not google.touched and google.cell(16, 3) == "de outra pessoa"


@needs_node
def test_a_copy_that_updates_itself_is_never_written():
    """O IMPORTRANGE da A1 enche a aba inteira: a leitura diz, e a gravação recusa, em qualquer coluna."""
    book = sheet()
    book["abas"][1]["linhas"][0][COL["HIGHLIGHT"] - 1] = {"v": "HIGHLIGHT", "f": '=IMPORTRANGE("x";"y")'}
    assert Google(copy.deepcopy(book)).ask(acao="ler")["formulas"] == [[1, COL["HIGHLIGHT"]]]
    google = Google(book)
    reply = google.write([[14, 3, "", "x"]])
    assert reply["erro"] == "formula" and "cópia" in reply["mensagem"] and not google.touched


@needs_node
def test_replaced_date_in_a_text_column():
    book = sheet()
    book["abas"][1]["linhas"][2][COL["Bomb"] - 1] = day("2026-03-02")
    google = Google(book)
    reply = google.write([[3, COL["Bomb"], "2026-03-02", "2F CEO"]])
    assert reply["ok"] and google.cell(3, COL["Bomb"]) == "2F CEO"


@needs_node
def test_columns_have_to_be_allowed_and_in_the_same_place():
    google = Google(sheet())
    for title in ("Strat", "HIGHLIGHT", "Round Number", "Ban 1 Nosso", "Atom1vX", ""):
        reply = google.write([[14, 3, "", "x"], [14, COL[title], "", "x"]])
        assert reply["erro"] == "coluna", title
        assert reply["diferentes"] == [[14, COL[title], ""]]
    # (o Tier só a versão 0.17.50 manda: com o código novo, ela tem que continuar funcionando)
    assert Google(sheet()).write([[14, 3, "", "x"], [14, COL["Tier"], "", 2]])["ok"]
    # o pedido diz um título permitido, mas na planilha a coluna é outra
    assert google.write([[14, COL["Strat"], "", "x"]], {str(COL["Strat"]): "Bomb"})["erro"] == "cabecalho"
    assert google.write([[14, 3, "", "x"]], {"9": "Side"})["erro"] == "coluna"           # sem o título da coluna
    assert google.write([[14, 99, "", "x"]], {"99": "Side"})["erro"] == "cabecalho"
    assert not google.touched
    # o analista pôs uma coluna no meio: o que o programa leu antes não vale mais, e a leitura nova mostra as colunas certas
    book = sheet()
    for line in book["abas"][1]["linhas"]:
        line.insert(5, "Coluna nova" if line[0] == "Team Name" else "")
    google = Google(book)
    reply = google.write(new_block(14))
    assert reply["erro"] == "cabecalho" and not google.touched
    assert google.ask(acao="ler")["cabecalho"][5:7] == ["Coluna nova", "Tier"]
    # título com outra maiúscula, acento ou quebra de linha é o mesmo
    assert Google(sheet()).write([[14, COL["OPK OR OPD"], "", "OPK"]], {str(COL["OPK OR OPD"]): "Opk or Opd"})["ok"]


@needs_node
def test_the_script_writes_the_picks():
    """As cinco colunas dos personagens (a versão 3): a sigla e o "?" entram como texto, a leitura diz onde há fórmula, e a
    do "1vX" continua fechada."""
    google = Google(sheet())
    cells = [[14, COL[title], "", pick] for title, pick in zip(OPS, ("mir", "sen", "sent", "?", "bb"), strict=True)]
    assert google.write(cells) == {"ok": True, "gravadas": 5, "nao_conferidas": []}
    assert [google.cell(14, COL[title]) for title in OPS] == ["mir", "sen", "sent", "?", "bb"]
    titles = {str(COL[title]): HEAD[COL[title] - 1] for title in ("SpiOP", "AtomOP")}
    assert google.write([[14, COL["SpiOP"], "?", "ela"]], titles, conferir=[[14, COL["AtomOP"], "mir"]])["ok"]
    assert google.write([[14, COL["SpiOP"], "ela", "sol"]], titles, conferir=[[14, COL["AtomOP"], "aza"]])["erro"] == "mudou"
    book = sheet()
    book["abas"][1]["linhas"][3][COL["HotOP"] - 1] = {"v": "mir", "f": '="mir"'}
    google = Google(book)
    assert google.ask(acao="ler")["formulas"] == [[4, COL["HotOP"]]]
    assert google.write([[4, COL["HotOP"], "mir", "aza"]])["erro"] == "formula" and not google.touched


def script_before_the_picks(code: str) -> str:
    """O código do Google da 0.17.51 e da 0.17.52, de antes dos personagens, da aba dos horários e dos nomes em inglês."""
    for new, old in (("const VERSAO = 6;", "const VERSAO = 2;"), (",\n    'atomop', 'gomezop', 'hotop', 'spiop', 'kasop']", "]"),
                     ("'nome', 'player'", "'nome'"), ("'objetivo', 'objective']", "'objetivo']"), (", 'Round Data']", "]")):
        assert code.count(new) == 1
        code = code.replace(new, old)
    for name in ("ler_relogio", "gravar_relogio"):                   # nem conhece a aba "Kill Timings"
        assert code.count(f"pedido.acao === '{name}'") == 1
        code = code.replace(f"pedido.acao === '{name}'", "false")
    return code


@needs_node
@pytest.mark.parametrize("old", [False, True])
def test_the_whole_send_with_the_new_and_with_the_old_script(old):
    """O envio contra o código de verdade. Com o de antes, que recusaria o pedido inteiro por uma coluna que ele não
    conhece, vai tudo menos os personagens."""
    from test_oficial import FIVE, HEADER, WLS, block, map_out
    from test_oficial import OPS as TITLES

    from r6rounds import oficial_envio as E

    rows = block("Shopify", "2027-03-01", "Bank", 1, WLS) + block("Five Fears", "2027-03-05", "Border", 1, WLS) + block()
    google = Google({"fuso": "America/Sao_Paulo", "abas": [{"nome": "Dados das Taticas", "linhas": [HEADER, *rows]}]})
    if old:
        google.code = script_before_the_picks(google.code)
        cell = [[14, HEADER.index("Atom\nOP") + 1, "", "mir"]]
        assert google.write(cell, {str(cell[0][1]): "Atom\nOP"})["erro"] == "coluna"
    ours = map_out(picks=FIVE, changes={4: {"picks": {}}})
    s = E.Sending(Oficial(URL, KEY, post=google), [E.Item(ours)], pause=0)
    s.send()
    assert (s.error, s.left, s.warnings, s.clashes) == ("", 0, [], []) and s.no_picks == (oficial_rede.UPDATE_PICKS if old else "")
    lines = google.sheet["abas"][0]["linhas"]
    at = [HEADER.index(title.replace(" ", "\n")) for title in TITLES]
    got = [[line[i]["v"] if isinstance(line[i], dict) else line[i] for i in at] for line in lines[13:25]]
    assert got == [[""] * 5 if old else ["?"] * 5 if n == 4 else list(FIVE.values()) for n in range(1, 13)]
    assert lines[13][HEADER.index("Atom\nKills")]["v"] == 2
    again = E.Sending(Oficial(URL, KEY, post=google), [E.Item(ours)], pause=0)
    again.send()
    assert not again.filled and not again.error


@needs_node
def test_rows_formulas_and_repeated_cells_are_refused():
    google = Google(sheet())
    for line in (0, 1, 99):
        assert google.write([[line, 3, "", "x"]])["erro"] == "linha"
    assert google.write([[14, 3, "", "x"], [14, 3, "", "y"]])["erro"] == "valor"
    for broken in ([[14, 3, ""]], [["14", 3, "", "x"]], [[14.5, 3, "", "x"]], "x", [None]):
        assert google.ask(acao="gravar", titulos={"3": "Round URL"}, celulas=broken)["erro"] == "valor"
    book = sheet()
    book["abas"][1]["linhas"][15][COL["Nome"] - 1] = {"v": "", "f": '=IF(1;"";"")'}
    google = Google(book)
    reply = google.write([[14, COL["Nome"], "", "Atom"], [16, COL["Nome"], "", "Kason"]])
    assert reply["erro"] == "formula" and reply["diferentes"] == [[16, COL["Nome"], ""]] and not google.touched
    # ARRAYFORMULA na linha 2 (ou no título) enche a coluna: as células de baixo não têm fórmula, mas não são livres
    for top in (0, 1):
        book = sheet()
        book["abas"][1]["linhas"][top][COL["Bomb"] - 1] = {"v": "Bomb" if not top else 1, "f": "=ARRAYFORMULA(1)"}
        assert Google(book).write([[14, COL["Bomb"], "", "2F CEO"]])["erro"] == "formula"


@needs_node
def test_values_that_would_become_something_else_are_refused():
    google = Google(sheet())
    bad = [(3, "=1+1"), (3, "+55"), (3, " -x"), (3, "@x"), (3, "x" * 301), (3, {"a": 1}), (3, [1]), (COL["Bomb"], "2026-07-01"),
           (COL["Date"], "2026-02-30"), (COL["Date"], "07/01/26"), (COL["Date"], 46204), (COL["Date"], True), (COL["Date"], "0026-07-01")]
    for col, value in bad:
        reply = google.write([[14, COL["Side"], "", "Ataque"], [14, col, "", value]])
        assert reply["erro"] == "valor" and [14, col, ""] in reply["diferentes"], value
    assert not google.touched
    # lista fechada: avisa antes de gravar qualquer coisa
    reply = google.write([[14, COL["Side"], "", "Ataque"], [15, COL["Map"], "", "Oregon"]])
    assert reply["erro"] == "valor" and "Oregon" in reply["mensagem"] and reply["diferentes"] == [[15, COL["Map"], ""]]
    book = sheet()
    book["abas"][1]["linhas"][13][COL["Side"] - 1] = {"v": "", "regra": {"tipo": "VALUE_IN_RANGE", "intervalo": ["Ataque", "Defesa"]}}
    book["abas"][1]["linhas"][14][COL["Side"] - 1] = {"v": "", "regra": {"tipo": "VALUE_IN_LIST", "valores": ["A"], "avisa": True}}
    google = Google(book)
    assert google.write([[14, COL["Side"], "", "Meio"]])["erro"] == "valor"
    assert google.write([[14, COL["Side"], "", "Defesa"], [15, COL["Side"], "", "Ataque"]])["ok"]    # a que só avisa aceita


@needs_node
def test_text_that_the_sheet_changes_is_reported():
    google = Google(sheet())
    reply = google.write([[14, 1, "", "1907"], [14, 3, "", "x"]])      # texto só com números vira número
    assert reply["ok"] and reply["gravadas"] == 2 and reply["nao_conferidas"] == [[14, 1, 1907]]


@needs_node
@pytest.mark.parametrize("model", [True, False])
def test_date_cell_without_a_date_format_gets_one(model):
    book = sheet()
    for line in book["abas"][1]["linhas"][1:]:
        cell = line[COL["Date"] - 1]
        if cell["v"] == "":
            line[COL["Date"] - 1] = ""                              # sem formato: a data apareceria como 46331
        elif not model:
            line[COL["Date"] - 1] = "sem data"
    google = Google(book)
    assert google.write(new_block(14)) == {"ok": True, "gravadas": len(new_block(14)), "nao_conferidas": []}
    assert google.sheet["abas"][1]["linhas"][13][COL["Date"] - 1] == {"v": 46331, "n": "MM/dd/yy" if model else "mm/dd/yy"}


def block_with_a_refusal() -> dict:
    """A lista da linha 20 só aceita "bank" minúsculo: passa na conferência do script e o Google recusa no flush."""
    book = sheet()
    book["abas"][1]["linhas"][19][COL["Map"] - 1] = {"v": "", "regra": {"tipo": "VALUE_IN_LIST", "valores": ["villa"]}}
    return book


@needs_node
def test_a_refused_value_undoes_everything():
    google = Google(block_with_a_refusal())
    # junto, a troca de células já preenchidas: a data, um número e um texto que parece fórmula
    line = google.sheet["abas"][1]["linhas"][1]
    line[COL["Bomb"] - 1], line[COL["AtomKills"] - 1] = "=nada", 2
    before = values(copy.deepcopy(google.sheet))
    swaps = [[2, COL["Date"], "2026-07-01", "2026-07-02"], [2, COL["Bomb"], "=nada", "CEO"], [2, COL["AtomKills"], 2, ""]]
    reply = google.write(swaps + new_block(14))
    assert (reply["ok"], reply["erro"], reply["desfeito"]) == (False, "interno", True)
    assert reply["diferentes"] == [[20, COL["Map"], ""]] and "G20" in reply["mensagem"]
    assert google.touched                                           # gravou uma parte e voltou
    assert values(google.sheet) == before
    assert google.calls["tryLock"] == google.calls["releaseLock"] == 1


@needs_node
def test_protected_cell_and_google_failures_undo_too():
    book = sheet()
    book["abas"][1]["linhas"][18][COL["KasonObjetivo"] - 1] = {"v": False, "protegida": True}
    google = Google(book)
    before = values(copy.deepcopy(book))
    assert google.write(new_block(14))["desfeito"] is True and values(google.sheet) == before
    google = Google(sheet(), falhas={"gravacoes": {"3": "Service Spreadsheets failed while accessing document with id " + SHEET}})
    reply = google.write(new_block(14))
    assert reply["desfeito"] is True and values(google.sheet) == before


@needs_node
def test_says_so_when_it_cannot_undo():
    book = block_with_a_refusal()
    # "Not Played" não está na lista de mapas (foi digitado antes dela): trocado por "Bank", não volta mais
    book["abas"][1]["linhas"][5][COL["Map"] - 1] = {"v": "Not Played", "regra": MAPS}
    google = Google(book)
    reply = google.write([[6, COL["Map"], "Not Played", "Bank"]] + new_block(14))
    assert (reply["erro"], reply["desfeito"]) == ("interno", False)
    assert reply["diferentes"] == [[6, COL["Map"], "Bank"]]
    assert all(v[0] == "" for v in values(google.sheet)[13][5:11])   # o resto voltou
    with pytest.raises(OficialError) as err:
        Oficial(URL, KEY, post=lambda *_: json.dumps(reply).encode()).write({7: "Map"}, [(6, 7, "Not Played", "Bank")])
    assert err.value.unsure and err.value.changed == [(6, 7, "Bank")]


@needs_node
def test_one_write_at_a_time():
    google = Google(sheet(), falhas={"ocupado": True})
    reply = google.write(new_block(14))
    assert reply["erro"] == "ocupado" and not google.touched
    # a leitura também espera: no meio da gravação de outro, veria um mapa pela metade
    assert google.ask(acao="ler")["erro"] == "ocupado" and "getValues" not in google.calls
    google.faults = {}
    assert google.ask(acao="ler")["ok"] and google.calls["tryLock"] == google.calls["releaseLock"] == 1


@needs_node
def test_two_thousand_cells_in_few_calls():
    google = Google(sheet(blank=20))
    cells = [c for b in range(19) for c in new_block(14 + 12 * b)]
    assert len(cells) > 1700
    start = time.monotonic()
    assert google.write(cells)["gravadas"] == len(cells)
    assert time.monotonic() - start < 30
    assert google.calls["setValues"] < 300 and google.calls["getValues"] < 8     # lê tudo de uma vez, grava em blocos
    assert google.calls["getDataValidations"] == 1


# ------------------------------------------------------------------ o cliente com o script

@needs_node
def test_client_reads_and_writes():
    google = Google(sheet())
    link = Oficial(URL, KEY, post=google)
    reply = link.read()
    assert reply["cabecalho"] == HEAD and reply["linhas"][0][0] == "Time A"
    cells = [tuple(c) for c in new_block(14)]
    titles = {c[1]: HEAD[c[1] - 1] for c in cells}
    assert link.write(titles, cells) == len(cells) and link.unverified == []
    # segunda gravação nas mesmas linhas, sem ler de novo: o time, o dia e o mapa de agora são os que ele gravou
    assert link.write({COL["Side"]: "Side"}, [(14, COL["Side"], None, "Ataque")]) == 1
    assert link.write({1: "Team Name"}, [(26, 1, "", "1907")]) == 1 and link.unverified == [(26, 1, 1907)]
    assert link.write({3: "Round URL"}, [(26, 3, "", "x")]) == 1      # e vale o que a planilha mostrou (1907)
    google.calls = {}
    assert link.write({}, []) == 0 and google.calls == {}
    with pytest.raises(OficialError) as err:
        link.write({COL["Side"]: "Side"}, [(14, COL["Side"], "", "Defesa")])
    assert err.value.code == "mudou" and err.value.changed == [(14, COL["Side"], "Ataque")] and not err.value.unsure


@needs_node
def test_row_that_moved_after_the_read_is_not_written():
    """Uma linha nova no meio empurra as outras: a célula vazia de antes agora é de outro round."""
    google = Google(sheet(blocks=[(("Time A", "2026-07-01", "Bank"), 12), (("Time B", "2026-07-02", "Villa"), 12)]))
    link = Oficial(URL, KEY, post=google)
    link.read()
    google.sheet["abas"][1]["linhas"].insert(3, row(3, "Time A", "2026-07-01", "Bank"))
    with pytest.raises(OficialError) as err:
        link.write({3: "Round URL"}, [(16, 3, "", "https://www.youtube.com/watch?v=abcdefghijk&t=1s")])
    assert err.value.code == "mudou" and not google.touched
    assert (16, COL["Round Number"], 2) in err.value.changed
    link.read()
    assert link.write({3: "Round URL"}, [(17, 3, "", "x")]) == 1


@needs_node
def test_the_zero_is_a_number_and_the_other_kills_of_the_round_have_to_be_the_same():
    google = Google(sheet())
    link = Oficial(URL, KEY, post=google)
    link.read()
    atom, kason = COL["AtomKills"], COL["KasonKills"]
    kills = {atom: HEAD[atom - 1], kason: HEAD[kason - 1]}
    assert link.write(kills, [(14, atom, "", 0), (14, kason, "", 2)]) == 2 and link.unverified == []
    assert google.cell(14, atom) == 0 and type(google.cell(14, atom)) is int
    google.sheet["abas"][1]["linhas"][13][kason - 1] = {"v": 5}        # alguém pôs outra kill depois da leitura
    with pytest.raises(OficialError) as err:
        link.write(kills, [(14, atom, 0, 1)])
    assert err.value.code == "mudou" and err.value.changed == [(14, kason, 5)] and google.cell(14, atom) == 0
    assert link.write({COL["Side"]: "Side"}, [(14, COL["Side"], "", "Defesa")]) == 1       # (as kills não são conta dele)
    link.read()
    assert link.write(kills, [(14, atom, 0, 4), (14, kason, 5, 1)]) == 2


@needs_node
def test_no_write_leaves_a_round_with_more_than_five_kills():
    book = sheet()
    atom, kason = COL["AtomKills"], COL["KasonKills"]
    book["abas"][1]["linhas"][1][kason - 1], book["abas"][1]["linhas"][2][kason - 1] = 5, 6
    google = Google(book)
    link = Oficial(URL, KEY, post=google)
    link.read()
    google.touched = []
    with pytest.raises(OficialError) as err:
        link.write({atom: HEAD[atom - 1]}, [(3, atom, "", 0), (2, atom, "", 1)])
    assert err.value.code == "valor" and "6 kills no round da linha 2" in str(err.value) and not google.touched
    assert link.write({atom: HEAD[atom - 1]}, [(3, atom, "", 0)]) == 1         # (o 6 que ele digitou não é daqui)


# ------------------------------------------------------------------ o cliente contra um "Google" local

class FakeGoogle(BaseHTTPRequestHandler):
    """Como o script.google.com: responde ao POST com 302 para um endereço de uso único, lido com GET."""

    seen: list = []
    reply = {"ok": True, "cabecalho": ["Team Name"], "linhas": [["Time Ã"]], "maximo": 2, "primeira": 2}

    def log_message(self, *args):
        pass

    def _send(self, code, body=b"", location=None, kind="text/html; charset=utf-8"):
        self.send_response(code)
        if location:
            self.send_header("Location", location)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.seen.append(("POST", self.path, dict(self.headers), body))
        kind = self.path.split("/")[1]
        if kind == "ok":
            return self._send(302, b"<HTML>Moved Temporarily</HTML>", "/echo?user_content_key=unico")
        if kind == "echo":
            return self._send(405)
        if kind == "login":
            return self._send(302, location="/ServiceLogin?continue=x")
        if kind == "perdida":
            return self._send(302, location="/some")
        if kind == "pagina":
            return self._send(200, "<html><title>Erro</title>Script function not found: doPost</html>".encode())
        if kind == "outra":
            return self._send(200, b"<html>Google Drive</html>")
        if kind == "entrar":
            return self._send(200, b'<html><a href="https://accounts.google.com/x">Sign in</a></html>')
        if kind == "volta":
            return self._send(302, location="/volta2")
        if kind == "lento":
            time.sleep(1.5)
            return self._send(200, b"{}")
        if kind == "corta":
            self.connection.close()
            return None
        return self._send(int(kind))

    def do_GET(self):
        self.seen.append(("GET", self.path, dict(self.headers), b""))
        if self.path.startswith("/echo"):
            return self._send(200, json.dumps(self.reply, ensure_ascii=False).encode("utf-8"), kind="application/json; charset=utf-8")
        if self.path.startswith("/volta"):
            return self._send(302, location="/volta2")
        return self._send(500)


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    FakeGoogle.seen = []
    srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeGoogle)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()
    srv.server_close()


def failure(call) -> OficialError:
    """O erro, conferindo que nada nele (texto, repr, causa, traceback) mostra a chave ou o endereço."""
    with pytest.raises(OficialError) as err:
        call()
    exc = err.value
    shown = "".join(traceback.format_exception(type(exc), exc, None)) + repr(exc) + str(exc) + repr(vars(exc))
    assert KEY not in shown and "segredo" not in shown and "127.0.0.1" not in shown and "script.google.com/macros" not in shown
    assert exc.__cause__ is None and exc.__context__ is None
    return exc


def test_follows_the_redirect_with_get_and_the_key_goes_only_in_the_post(server):
    link = Oficial(server + "/ok/segredo/exec", KEY)
    assert link.read()["linhas"] == [["Time Ã"]]
    post, get = FakeGoogle.seen
    assert (post[0], get[0]) == ("POST", "GET")
    assert json.loads(post[3]) == {"chave": KEY, "acao": "ler"}
    assert KEY not in post[1] + str(post[2]) + get[1] + str(get[2])
    assert "segredo" not in str(get)
    FakeGoogle.seen.clear()
    assert link.write({3: "Round URL"}, [(2, 3, "", "ação")]) == 1
    sent = json.loads(FakeGoogle.seen[0][3])
    assert sent["celulas"] == [[2, 3, "", "ação"]] and sent["conferir"] == [[2, 1, "Time Ã"]]
    assert sent["titulos"] == {"1": "Team Name", "3": "Round URL"}


@pytest.mark.parametrize("path, code, unsure, text", [
    ("404", "endereco", True, "/exec"), ("403", "login", True, "Qualquer pessoa"), ("401", "login", True, "Qualquer pessoa"),
    ("login", "login", True, "Qualquer pessoa"), ("entrar", "login", True, "Qualquer pessoa"),
    ("500", "resposta", True, "500"), ("perdida", "resposta", True, "não chegou"), ("volta", "resposta", True, "não chegou"),
    ("outra", "resposta", True, "página"), ("pagina", "resposta", False, "Nova versão"),
    ("lento", "tempo", True, "demorou"), ("corta", "rede", True, "caiu"),
])
def test_network_problems_in_plain_words(server, monkeypatch, path, code, unsure, text):
    monkeypatch.setattr(oficial_rede, "TIMEOUT_S", 0.4 if path == "lento" else 10)
    link = Oficial(f"{server}/{path}/segredo/exec", KEY)
    exc = failure(link.read)
    assert (exc.code, exc.unsure) == (code, False) and text in str(exc) and "gravação" not in str(exc)
    # na gravação, o endereço e a permissão estão certos (a leitura funcionou): é o Google, e o script pode ter rodado
    exc = failure(lambda: link.write({3: "Round URL"}, [(2, 3, "", "x")]))
    assert (exc.code, exc.unsure) == ("resposta" if code in ("endereco", "login") else code, unsure)
    assert ("não sei se a gravação" in str(exc).lower()) == unsure and "Qualquer pessoa" not in str(exc)


def test_no_internet_never_leaves_a_doubt():
    link = Oficial("http://127.0.0.1:9/segredo/exec", KEY)
    exc = failure(lambda: link.write({3: "Round URL"}, [(2, 3, "", "x")]))
    assert (exc.code, exc.unsure) == ("rede", False) and "internet" in str(exc)

    import socket

    def no_name(url, body, timeout):
        raise urllib.error.URLError(socket.gaierror(11001, f"getaddrinfo failed {url}"))
    exc = failure(lambda: Oficial(URL + "?segredo", KEY, post=no_name).write({3: "Round URL"}, [(2, 3, "", "x")]))
    assert (exc.code, exc.unsure) == ("rede", False)


def test_script_answers_become_errors_without_the_secrets(caplog, capsys):
    caplog.set_level(logging.DEBUG)

    def answer(**reply):
        return Oficial(URL + "?segredo", KEY, post=lambda *_: json.dumps({"ok": False, **reply}).encode())

    exc = failure(answer(erro="chave", mensagem="x").read)
    assert exc.code == "chave" and "Nova versão" in str(exc)
    exc = failure(answer(erro="cabecalho", mensagem='a coluna "Map" mudou').read)
    assert exc.code == "cabecalho" and str(exc) == 'a coluna "Map" mudou'
    exc = failure(answer(erro="mudou", mensagem="m", diferentes=[[3, 4, "x"], "torto"]).read)
    assert exc.changed == [(3, 4, "x")]
    exc = failure(answer(erro="interno", mensagem=f"falhou {KEY} em {URL}?segredo https://outro.lugar/x", desfeito=False).read)
    assert exc.unsure and "outro.lugar" not in str(exc)
    assert failure(answer().read).code == "interno"
    for raw in (b"[]", b"", b"\xff\xfe", b"nada"):
        assert failure(Oficial(URL, KEY, post=lambda *_, r=raw: r).read).code == "resposta"
    assert failure(Oficial(URL, KEY, post=lambda *_: b'{"ok": true}').read).code == "resposta"
    assert repr(Oficial(URL, KEY)) == "Oficial(endereço e chave escondidos)"
    shown = caplog.text + "".join(capsys.readouterr())
    assert KEY not in shown and "segredo" not in shown


# ------------------------------------------------------------------ o código, a chave e o que fica salvo

def test_script_text_carries_the_sheet_and_the_key():
    key = oficial_rede.new_key()
    assert len(key) >= 32 and key != oficial_rede.new_key()
    text = oficial_rede.script_text(LINK, key)
    assert f"const PLANILHA = '{SHEET}';" in text and f"const CHAVE = '{key}';" in text
    assert "__PLANILHA__" not in text and "__CHAVE__" not in text and "\r" not in text
    for link in ("", "https://www.google.com", "https://docs.google.com/document/d/" + SHEET,
                 f"https://docs.google.com/spreadsheets/d/e/2PACX-{SHEET}/pubhtml", f"https://docs.google.com/spreadsheets/d/{SHEET}'x"):
        with pytest.raises(ValueError):
            oficial_rede.script_text(link, key)
    for bad in ("", "curta", "x" * 40 + "';alert('"):
        with pytest.raises(ValueError) as err:
            oficial_rede.script_text(LINK, bad)
        assert not bad or bad not in str(err.value)
    assert oficial_rede.script_text(f"docs.google.com/spreadsheets/u/1/d/{SHEET}", key) == text


@pytest.mark.parametrize("text, ok", [
    (URL, True), (f"  {URL}\n", True), (URL.replace("/exec", "/dev"), False), (URL + "?x=1", False), ("", False),
    ("https://script.google.com/a/macros/empresa.com.br/s/AKfycb_endereco/exec", True),
    ("https://script.google.com/a/empresa.com.br/macros/s/AKfycb_endereco/exec", True),
    ("https://script.google.com/macros/u/1/s/AKfycb_endereco/exec", True),
    ("http://script.google.com/macros/s/AKfycb_endereco/exec", False), (LINK, False),
    ("https://script.google.com/home/projects/AKfycb_endereco/edit", False),
    ("https://script.google.com.mal.com/macros/s/AKfycb_endereco/exec", False),
])
def test_script_url(text, ok):
    assert oficial_rede.script_url_ok(text) is ok


def test_settings_live_in_the_program_config(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert not oficial_rede.configured() and oficial_rede.load_settings() == oficial_rede.Settings()
    gui._save_config({"dark_mode": True})
    oficial_rede.save_settings("", KEY, LINK)                        # a ligação pela metade: a chave não muda até acabar
    assert not oficial_rede.configured() and oficial_rede.load_settings().key == KEY
    oficial_rede.save_settings(" https://script.google.com/macros/u/1/s/AKfycb_endereco/exec ", KEY, LINK)
    saved = oficial_rede.load_settings()
    assert oficial_rede.configured() and saved.url == "https://script.google.com/macros/s/AKfycb_endereco/exec"
    assert (saved.key, saved.link) == (KEY, LINK) and KEY not in repr(saved) and SHEET not in repr(saved)
    assert gui._load_config()["dark_mode"] is True
    gui._save_config({"oficial": "torto"})
    assert not oficial_rede.configured()
    (tmp_path / "R6 Rounds" / "config.json").unlink()
    (tmp_path / "R6 Rounds" / "config.json").mkdir()                 # não dá para gravar: avisa em vez de fingir
    with pytest.raises(OSError) as err:
        oficial_rede.save_settings(URL, KEY, LINK)
    assert KEY not in str(err.value) and URL not in str(err.value)


def test_the_installer_carries_the_script():
    """O pacote leva a pasta assets inteira; o autoteste do instalador confere que o script veio."""
    root = HERE.parent
    assert 'os.path.join(ROOT, "r6rounds", "assets")' in (root / "packaging" / "r6rounds.spec").read_text(encoding="utf-8")
    assert oficial_rede.SCRIPT_FILE == root / "r6rounds" / "assets" / "oficial.gs" and oficial_rede.SCRIPT_FILE.is_file()
    assert "oficial_rede" in (root / "r6rounds" / "selftest.py").read_text(encoding="utf-8")


@needs_node
def test_protected_picks_with_the_real_script():
    """As cinco colunas protegidas: o script desfaz tudo e não sabe dizer a célula. Vai o resto do vídeo, sem os
    personagens."""
    from test_oficial import FIVE, HEADER, WLS, block, map_out
    from test_oficial import OPS as TITLES

    from r6rounds import oficial_envio as E

    at = [HEADER.index(title.replace(" ", "\n")) for title in TITLES]
    rows = block("Five Fears", "2027-03-05", "Border", 1, WLS)
    for row in rows:
        for i in at:
            row[i] = {"v": "", "protegida": True}
    google = Google({"fuso": "America/Sao_Paulo", "abas": [{"nome": "Dados das Taticas", "linhas": [HEADER, *rows]}]})
    ours = map_out(picks=FIVE, changes={4: {"picks": {}, "bomb": ""}})
    s = E.Sending(Oficial(URL, KEY, post=google), [E.Item(ours)], pause=0)
    s.send()
    assert (s.error, s.left, s.warnings, [m.refused for m in s.maps]) == ("", 0, [], [""])
    assert s.no_picks.startswith("os personagens não foram, porque a planilha não aceitou (")
    lines = [[c["v"] if isinstance(c, dict) else c for c in line] for line in google.sheet["abas"][0]["linhas"]]
    assert {line[i] for line in lines[1:] for i in at} == {""}
    assert [line[HEADER.index("Bomb")] for line in lines[1:]] == ["?" if n == 4 else "(Border) Armory" for n in range(1, 13)]
