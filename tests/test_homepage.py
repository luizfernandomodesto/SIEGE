"""Enviar para a Homepage: uma linha por mapa, escrita como o analista escreve. A planilha, os times e os vídeos são
inventados; o script do Google é o de verdade, rodado em Node contra uma planilha de mentira (``oficial_falso.js``)."""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import replace

import pytest
from test_oficial import VIDEO, WLS, link, map_out
from test_oficial_envio import sent_file
from test_oficial_rede import HEAD, KEY, URL, Google, day, needs_node, sheet
from test_oficial_rede import row as tactics_row

from r6rounds import homepage as H
from r6rounds import oficial_envio as E
from r6rounds import oficial_rede
from r6rounds.answers import canonical_map
from r6rounds.oficial import titles
from r6rounds.oficial_rede import Oficial, OficialError

BANS = ("grim", "iq", "bb", "ash", "-", "zof", "mira", "jag", "azm", "kai", "ban", "smo")
OTHER = ("nok", "dok", "ace", "tha", "yin", "cap", "val", "mel", "wam", "leg", "ela", "goy")
TITLE_ROW = 6                                  # a linha dos títulos na planilha inventada
FIRST = TITLE_ROW + 1
WIDTH = 60
# coluna (1 = A) de cada coisa, e os títulos crus da linha
NAMES = {"day": 2, "team": 3, "tier": 4, "map": 5, "atk": 8, "def": 23, "result": 36, "link": 38, "check": 41}
BAN_COLS = [9, 11, 13, 15, 17, 19, 24, 26, 28, 30, 32, 34]
TITLES = {2: "DAY ", 3: "TEAM", 4: "Tier", 5: " MAP", 6: "Win ATK", 7: "Loss ATK", 8: "ATK", 9: "100T BANS",
          15: "ENEMY BANS", 21: "Win DEF", 22: "Loss DEF", 23: "DEF", 24: "100T BANS", 30: "ENEMY BANS", 36: "RESULT",
          37: "W", 38: "VOD LINK", 41: "OPK & OPD", 46: "Others Ind. Stats", 48: "Strats Stats", 49: "Bomb Stats",
          50: "Homepage Info", 52: "ATK", 54: "DEF"}                       # (52 e 54: as listas dos ícones)
CHECKS = (41, 46, 48, 49, 50)
COLUMN = {c: "ABCDEFGHIJKLMNOPQRSTUVWXYZ"[c - 1] if c <= 26 else "A" + chr(38 + c) for c in BAN_COLS}


def vod(second, video=VIDEO):
    return f"https://www.youtube.com/live/{video}?si=compartilhado&t={second}"


def line(when=None, team="", name="", atk="", dfs="", result="", bans=(), url="", icons=True, boxes=True,
         row=FIRST) -> list:
    """Uma linha como ele deixa: o texto "Link", as fórmulas dos ícones e as caixinhas."""
    cells: list = [""] * WIDTH
    cells[NAMES["day"] - 1] = {**(day(when, "mm/dd/yy") if when else {"v": ""}), "cor": "dele"}
    for key, value in (("team", team), ("map", name), ("atk", atk), ("def", dfs), ("result", result)):
        cells[NAMES[key] - 1] = {"v": value, "cor": "dele"}
    cells[NAMES["link"] - 1] = {"v": "Link", "link": url, "estilo": "branco"} if url else ""
    for col in CHECKS if boxes else ():
        cells[col - 1] = {"v": bool(url), "regra": {"tipo": "CHECKBOX"}, "cor": "dele"}
    for col, value in zip(BAN_COLS, [*bans, *[""] * 12]):
        cells[col - 1] = {"v": value, "cor": "dele"}
        if icons:
            cells[col] = {"v": "", "f": f"=ICONE({'ABCDEFGHIJKLMNOPQRSTUVWXYZ'[col - 1] if col <= 26 else 'A' + chr(38 + col)}"
                                        f"{row};$AZ:$AZ)"}
    return cells


def book(*lines, blank=3, titles=TITLES, filtro=True) -> dict:
    """A planilha de mentira com as duas abas; ``lines``: funções da linha -> as células dela."""
    rows: list = [[""] * WIDTH for _ in range(TITLE_ROW - 1)]
    rows[1][3] = "Time contra todos"
    head: list = [""] * WIDTH
    for col, text in titles.items():
        head[col - 1] = text
    head[5] = {"v": head[5], "f": '={"Win ATK"; ARRAYFORMULA(H7:H)}'}
    rows.append(head)
    rows += [make(FIRST + i) for i, make in enumerate(lines)]
    rows += [[""] * WIDTH for _ in range(blank)]
    data = sheet()
    home = {"nome": "(Scrim) Homepage", "linhas": rows, "alturas": {str(FIRST + len(lines) - 1): 33}}
    if filtro:
        home["filtro"] = {"l": TITLE_ROW, "c": 2, "nl": len(lines) + 1, "nc": 49, "criterios": {"4": "só os 2"}}
    data["abas"].append(home)
    return data


def played(**kw):
    return lambda row: line(row=row, **kw)


SSG = played(when="2027-03-01", team="Shopify", name="Bank", atk="3x3", dfs="4x2", result="7x5", bans=OTHER,
             url=vod(10, "outrovideo1"))
FEARS = played(when="2027-02-01", team="Five Fears", name="Kafe", atk="1x5", dfs="2x4", result="3x9", bans=OTHER,
               url=vod(10, "outrovideo2"))


class Script(Google):
    """O script de verdade; ``home``: a aba da Homepage."""

    @property
    def home(self):
        return self.sheet["abas"][2]

    def at(self, row, name):
        """A célula por extenso; ``name``: o nome da coluna ou o número dela."""
        col = BAN_COLS[int(name[4:])] if str(name).startswith("ban:") else NAMES.get(name, name)
        cell = self.home["linhas"][row - 1][col - 1]
        return cell if isinstance(cell, dict) else {"v": cell}

    def value(self, row, name):
        return self.at(row, name)["v"]


def shape(script) -> list:
    """O que se vê na aba: os valores (ou a fórmula), os links e as caixinhas (célula vazia por extenso ou não)."""
    return [[(c.get("f") or c["v"], c.get("link")) if isinstance(c, dict) else (c, None) for c in row]
            for row in script.home["linhas"]]


def read(data) -> H.Home:
    return H.Home.from_reply(Script(data).ask(acao="ler_homepage"))


def ours(name="Border", team="FIVE FEARS", bans=BANS, **kw):
    """O mapa que o programa leu: 7x5 (3x3 no ATK, 4x2 na DEF), com o round 1 em 5:00 do vídeo."""
    return replace(map_out(name, team, **kw), bans=tuple(bans))


def values(p) -> dict:
    names = {col: name for name, col in NAMES.items()} | {col: f"ban:{i}" for i, col in enumerate(BAN_COLS)}
    return {names[c.col]: c.after for c in p.fills}


def sending(script, *maps, folder=None, new=False, **kw):
    """``new``: os vídeos estão marcados como scrim nova."""
    folders = {m.video: folder / m.video for m in maps} if folder else {}
    for path in folders.values():
        path.mkdir(exist_ok=True)
    return E.Sending(Oficial(URL, KEY, homepage=True, post=script), [E.Item(m, folders.get(m.video), new) for m in maps],
                     tab=E.HOMEPAGE, pause=0, now=lambda: dt.datetime(2027, 3, 6, 21, 30), **kw)


def later(out, by=3600, **kw):
    """O mapa uma hora (ou ``by`` segundos) depois no vídeo."""
    return replace(out, rounds=tuple(replace(r, url=link(r.round, slip=by)) for r in out.rounds), **kw)


def of(out, video):
    """O mapa em outro vídeo."""
    return replace(out, video=video, rounds=tuple(replace(r, url=r.url.replace(VIDEO, video)) for r in out.rounds))


def his(when="2027-03-05", team="Five Fears", name="Border", atk="3x3", dfs="4x2", result="7x5", bans=BANS, **kw):
    """A linha que ele já escreveu para ``ours()``."""
    return played(when=when, team=team, name=name, atk=atk, dfs=dfs, result=result, bans=bans, **kw)


FULL = {"day": "2027-03-05", "team": "Five Fears", "map": "Border", "atk": "3x3", "def": "4x2", "result": "7x5",
        "link": link(1), **{f"ban:{i}": b for i, b in enumerate(BANS)}}


# --------------------------------------------------------------------------
# O plano
# --------------------------------------------------------------------------

@needs_node
def test_reads_the_table_by_the_titles_and_stops_at_the_last_filled_line():
    home = read(book(SSG, FEARS, played(), blank=4))
    assert (home.first, home.next_free, home.filled) == (FIRST, FIRST + 2, 2)      # (a 3ª só tem fórmulas e caixinhas)
    first = home.blocks[0]
    assert (first.team, first.date, first.key, first.bans, first.result) == ("Shopify", dt.date(2027, 3, 1), "Bank", OTHER,
                                                                            "7x5")
    assert first.links == (("outrovideo1", 10),)
    assert home.columns["ban:11"] == BAN_COLS[11] and home.columns["def"] == NAMES["def"]
    moved = {(c + 1 if c > 7 else c): t for c, t in TITLES.items()}
    data = book()
    data["abas"][2]["linhas"][TITLE_ROW - 1] = [moved.get(c, "") for c in range(1, WIDTH + 1)]
    assert read(data).columns["atk"] == NAMES["atk"] + 1                           # uma coluna a mais no meio


@needs_node
@pytest.mark.parametrize("change", [{8: "Ataque"}, {15: "BANS"}, {10: "ícone"}, {39: "RESULT", 38: "", 40: "VOD LINK"}])
def test_a_table_that_changed_is_refused(change):
    reply = Script(book(SSG, titles={**TITLES, **change})).ask(acao="ler_homepage")
    assert (reply["ok"], reply["erro"]) == (False, "cabecalho")
    with pytest.raises(H.SheetProblem):
        H.Home.from_reply(reply)


@needs_node
def test_a_new_map_goes_to_the_first_free_line_written_like_his():
    home = read(book(SSG, FEARS))
    [p] = H.plan(home, [ours()])
    assert (p.kind, p.rows, p.confirm, p.clashes, p.notes) == ("novo", (FIRST + 2,) * 2, "", [], [])
    assert values(p) == FULL                                # sem o Tier e sem as caixinhas
    after = home.apply(p.fills)
    [again] = H.plan(after, [ours()])
    assert (again.kind, again.rows, again.fills, again.clashes) == ("existente", p.rows, [], [])


@needs_node
def test_the_line_he_already_wrote_gets_only_what_is_missing():
    begun = played(when="2027-03-05", team="Five Fears", name="Border", result="7X5", bans=("GRIM ", "", "bb"))
    home = read(book(SSG, begun))
    [p] = H.plan(home, [ours()])
    assert (p.kind, p.rows, p.clashes, p.confirm) == ("existente", (FIRST + 1,) * 2, [], "")
    assert values(p) == {k: v for k, v in FULL.items() if k not in ("day", "team", "map", "result", "ban:0", "ban:2")}
    # reservado só com o dia e o time: ganha o mapa também
    home = read(book(SSG, played(when="2027-03-05", team="Five Fears")))
    [p] = H.plan(home, [ours()])
    assert (p.kind, p.rows) == ("reservado", (FIRST + 1,) * 2) and values(p)["map"] == "Border"


@needs_node
def test_what_is_different_is_asked_and_never_overwritten():
    [p] = H.plan(read(book(his(result="6x6", bans=("grim", "iq", "dok", *BANS[3:]), url=vod(340)))), [ours()])
    assert not p.fills and [(x.what, x.sheet, x.program) for x in p.clashes] == [
        ("RESULT", "6x6", "7x5"), ("Ban 3 nosso (ATK)", "dok", "bb")]
    assert p.clashes[0].url == link(1)
    # o link dele abre outro ponto do mesmo mapa, ou outro vídeo da partida: fica
    for url in (vod(720), vod(3, "outrovideo3")):
        [p] = H.plan(read(book(his(url=url))), [ours()])
        assert not p.clashes and not p.fills and p.rows == (FIRST, FIRST)
    # sem o tempo, num mapa do meio do vídeo: oferece o certo
    [p] = H.plan(read(book(his(url=vod(0)))), [later(ours())])
    assert [(x.what, x.sheet, x.program) for x in p.clashes] == [("VOD LINK", "0:00:00", "1:05:00")]


@needs_node
def test_bans_the_program_did_not_see():
    [p] = H.plan(read(book(SSG)), [ours(bans=("?", *BANS[1:11], "?"))])
    assert values(p)["ban:0"] == values(p)["ban:11"] == "?"
    assert p.notes == ['não deu para ver 2 bans, que vão como "?": Ban 1 nosso (ATK), Ban 3 deles (DEF)']
    # numa linha que já tem os dele, o "?" não discute
    [p] = H.plan(read(book(his(url=vod(340)))), [ours(bans=("?",) * 12)])
    assert not p.fills and not p.clashes
    for none in ((), ("?",) * 12):
        [p] = H.plan(read(book(SSG)), [ours(bans=none)])
        assert not any(k.startswith("ban") for k in values(p)) and "os bans deste mapa não foram lidos" in p.notes


@needs_node
def test_a_score_that_is_not_sure_stays_blank():
    home = read(book(SSG))
    for kw, note in ((dict(results=[*WLS[:3], "", *WLS[4:]]), "placar em branco: W/L do round 4 não lido"),
                     (dict(changes={7: {"side": ""}}), "ATK e DEF em branco: lado do round 7 não lido")):
        [p] = H.plan(home, [ours(**kw)])
        got = values(p)
        assert "atk" not in got and "def" not in got and ("result" in got) == ("ATK" in note) and note in p.notes
    out = ours()
    [p] = H.plan(home, [replace(out, rounds=out.rounds[:4] + out.rounds[5:])])
    assert "result" not in values(p) and "placar em branco: o programa não tem o resultado do round 5" in p.notes
    # menos de 12 rounds: ou acabou ali, ou o vídeo não tem o fim. Só vale o lado que está inteiro
    [p] = H.plan(home, [ours(results="WWWWWW")])
    assert values(p)["atk"] == "6x0" and not {"def", "result"} & set(values(p))
    assert "RESULT em branco: o programa só tem 6 rounds (6x0); confira se o mapa acabou aí" in p.notes
    [p] = H.plan(home, [ours(results=WLS[:11])])
    assert values(p)["atk"] == "3x3" and not {"def", "result"} & set(values(p))
    assert "DEF em branco: o programa tem 5 rounds desse lado (3x2), e não 6" in p.notes
    # a linha que já tem o placar dele não discute com o pedaço do programa
    [p] = H.plan(read(book(his(url=vod(340)))), [ours(results=WLS[:11])])
    assert not p.fills and not p.clashes and not p.notes


@needs_node
def test_doubts_ask_first():
    home = read(book(SSG, FEARS))
    team, place = H.plan(home, [ours(team="ACME"), later(ours("Oregon"))])
    assert team.confirm == 'o time "ACME" nunca apareceu na Homepage, e é com esse nome que ele entra'
    assert 'o mapa "Oregon" não está na lista' in place.confirm
    # os que esperam ficam depois dos certos, sem buraco
    sure, doubt = H.plan(home, [ours("Bank"), later(ours("Labs", team="ACME", date="2027-03-02"))])
    assert (sure.rows[0], doubt.rows[0]) == (FIRST + 2, FIRST + 3) and doubt.confirm and not sure.confirm
    # o time do título não é o da linha com os mesmos bans
    [p] = H.plan(read(book(SSG, FEARS, his(team="Outlast"))), [ours()])
    assert (p.kind, p.rows[0]) == ("existente", FIRST + 2) and 'não é o da planilha ("Outlast")' in p.confirm
    # a mesma partida com outro dia na planilha
    [p] = H.plan(read(book(SSG, his(when="2027-02-20"))), [ours()])
    assert p.kind == "novo" and "pode ser a mesma partida" in p.confirm
    # sem o adversário no título
    known, unknown = H.plan(read(book(his(team="Outlast"))), [ours(team=""), later(ours("Labs", team=""))])
    assert (known.kind, known.confirm) == ("existente", "") and unknown.kind == "fora" and unknown.rows is None


@needs_node
def test_the_next_day_and_the_same_link_are_the_same_match():
    [p] = H.plan(read(book(his(when="2027-03-04"))), [ours()])
    assert (p.kind, p.confirm) == ("existente", "") and "os bans batem" in p.notes[0]
    [p] = H.plan(read(book(his(when="2027-03-09", team="5F", bans=(), url=vod(330)))), [ours()])
    assert (p.kind, p.confirm) == ("existente", "") and "o link é o mesmo" in " ".join(p.notes)
    [p] = H.plan(read(book(his(name="Lair", result="", url=vod(330)))), [ours()])
    assert p.kind == "existente" and p.confirm.endswith("o nome do mapa está certo?")
    [p] = H.plan(read(book(his(name="Lair", bans=(), url=vod(330)))), [ours()])      # (sem os bans: o link pode ser engano)
    assert (p.kind, p.rows[0]) == ("novo", FIRST + 1) and "Se marcar, o Border entra na linha dele" in p.confirm


@needs_node
def test_the_same_map_twice_in_a_video_is_two_lines():
    first, second = ours(), later(ours(bans=OTHER))
    a, b = H.plan(read(book(SSG, FEARS)), [first, second])
    assert (a.kind, b.kind, a.rows[0], b.rows[0]) == ("novo", "novo", FIRST + 2, FIRST + 3)
    # só o primeiro já está lá, com o link: o outro é uma linha nova, e pergunta
    a, b = H.plan(read(book(his(url=vod(320)))), [first, second])
    assert (a.kind, b.kind) == ("existente", "novo") and "é outra partida?" in b.confirm
    # o link longe, mas com os mesmos bans, é a mesma partida
    [p] = H.plan(read(book(his(url=vod(5000)))), [first])
    assert (p.kind, p.confirm, [x.what for x in p.clashes]) == ("existente", "", ["VOD LINK"])
    # o mesmo vídeo analisado em dois conjuntos, com a linha dele já lá e o link longe: não são duas partidas
    a, b = H.plan(read(book(his(url=vod(5000)))), [first, replace(first, video="de novo")])
    assert (a.kind, b.kind, a.rows, b.rows) == ("existente", "existente", (FIRST, FIRST), (FIRST, FIRST))
    # as duas versões da mesma partida (grade e tela única) são uma linha só
    a, b = H.plan(read(book(SSG, FEARS)), [first, ours(video="tela unica")])
    assert a.rows == b.rows and b.kind == "existente" and not b.fills


@needs_node
def test_a_reserved_line_with_the_link_of_another_map():
    begun = played(when="2027-03-05", team="Five Fears", url=vod(3900))              # (o 2º mapa do vídeo)
    first, second = H.plan(read(book(SSG, begun)), [ours(), later(ours("Labs", bans=OTHER))])
    assert (second.kind, second.rows[0], first.kind, first.rows[0]) == ("existente", FIRST + 1, "novo", FIRST + 2)
    [p] = H.plan(read(book(SSG, begun)), [ours()])
    assert (p.kind, p.rows[0]) == ("novo", FIRST + 2)
    # o link sem o tempo não diz de qual mapa é: a linha do Labs não vira a do Border
    labs = his(name="Labs", bans=OTHER, url=vod(0))
    [p] = H.plan(read(book(SSG, labs)), [ours()])
    assert (p.kind, p.rows[0], p.confirm) == ("novo", FIRST + 2, "")


@needs_node
def test_a_line_that_may_be_the_same_match_is_asked():
    def one(*lines, **kw):
        [p] = H.plan(read(book(SSG, *lines)), [ours(**kw)])
        return p

    p = one(his(bans=OTHER, result="8x4", url=vod(10, "outrovideo3")))               # o mesmo time e mapa duas vezes no dia
    assert (p.kind, p.rows[0]) == ("novo", FIRST + 2) and "com outros bans: é outra partida?" in p.confirm
    p = one(his(when="2027-03-04", bans=()))                                         # do dia vizinho, sem os bans
    # (0.17.67) a pergunta deixa dizer "é esta linha", que só completa o que falta nela, ou "usar uma linha nova"
    assert (p.kind, p.rows[0], p.confirm, p.fresh) == (
        "existente", FIRST + 1, f"a linha {FIRST + 1} tem Border contra Five Fears em 03/04, e o vídeo é de 03/05: é a deste mapa?",
        H.NEW_LINE)
    assert not {"day", "team", "map"} & values(p).keys() and values(p)["ban:0"] == BANS[0]
    home, border = read(book(SSG, his(when="2027-03-04", bans=()))), ours()
    [yes], [new] = H.plan(home, [border], yes={0}), H.plan(home, [border], fresh={0})
    assert (yes.kind, yes.rows[0], yes.confirm, yes.fills) == ("existente", FIRST + 1, "", p.fills)
    assert (new.kind, new.rows[0], new.confirm) == ("novo", FIRST + 2, "")
    p = one(his(when="2027-03-04", bans=OTHER))
    assert (p.kind, p.confirm) == ("novo", "")
    p = one(his(when="2027-03-04", result="8x4", url=vod(10, "outrovideo3")))        # os bans de sempre, outro jogo
    assert p.kind == "novo" and "um dia de diferença" in p.confirm
    p = one(his(when="", bans=()))                                                   # sem o dia
    assert (p.kind, p.rows[0]) == ("existente", FIRST + 1) and "sem o dia: é esta partida?" in p.confirm
    p = one(his(team="Outlast", bans=()))                                            # outro time, sem bans para comparar
    assert p.kind == "novo" and "o adversário do título está certo?" in p.confirm
    p = one(played(when="2027-03-05"), team="SHOPIFY")                               # só o dia
    # (0.17.62) a linha começada pode ser de outra scrim: é pergunta, com as duas saídas
    assert (p.kind, p.rows[0], p.confirm, p.fresh) == (
        "reservado", FIRST + 1, f"a linha {FIRST + 1} só tem o dia, sem o mapa: é a deste mapa?", H.NEW_LINE)
    assert values(p)["map"] == "Border"
    p = one(played(when="2027-03-05"), team="ACME")
    assert p.kind == "reservado" and "nunca apareceu na Homepage" in p.confirm
    p = one(played(name="anotação"))
    assert p.rows[0] == FIRST + 2 and f"embaixo do último mapa (até a linha {FIRST + 1})" in p.notes[0]


# --------------------------------------------------------------------------
# Gravar, com o script de verdade
# --------------------------------------------------------------------------

@needs_node
def test_the_new_line_looks_like_his(tmp_path):
    script = Script(book(SSG, FEARS))
    old = shape(script)
    s = sending(script, ours(), later(ours("Labs", date="2027-03-06", video="live 2")), folder=tmp_path)
    s.send()
    assert (s.error, s.warnings, s.waiting, s.clashes, s.left, s.filled) == ("", [], [], [], 0, 38)
    row = FIRST + 1                                         # (0.17.67) em ordem: a do dia 6 em cima, a do dia 5 embaixo dela
    assert [m.plan.rows[0] for m in s.maps] == [row, FIRST] and all(m.in_order for m in s.maps)
    assert script.at(row, "day") == {"v": 46451, "n": "mm/dd/yy", "cor": "dele"}
    assert {k: script.value(row, k) for k in FULL if k not in ("day", "link")} == {
        k: v for k, v in FULL.items() if k not in ("day", "link")}
    assert (script.value(row, "link"), script.at(row, "link")["link"], script.at(row, "link")["estilo"]) == (
        "Link", FULL["link"], "branco")
    assert script.value(row, "tier") == ""
    for new in (FIRST, row):
        assert all(script.at(new, c) == {"v": False, "regra": {"tipo": "CHECKBOX"}, "cor": "dele"} for c in CHECKS)
        assert script.value(new, 52) == script.value(new, 54) == ""
    for i, col in enumerate(BAN_COLS):
        assert script.at(row, f"ban:{i}")["cor"] == "dele"
        assert script.at(row, col + 1)["f"] == f"=ICONE({COLUMN[col]}{row};$AZ:$AZ)"
    assert script.home["alturas"][str(FIRST + 2)] == script.home["alturas"][str(FIRST + 3)] == 33
    assert script.home["filtro"] == {"l": TITLE_ROW, "c": 2, "nl": 5, "nc": 49, "criterios": {"4": "só os 2"}}
    now = shape(script)                                     # o resto da aba fica como estava, e as dele, embaixo das novas
    assert now[:FIRST - 1] == old[:FIRST - 1] and now[FIRST + 3:] == old[FIRST + 3:]
    assert [moved(x, FIRST + 2 + i, FIRST + i) for i, x in enumerate(now[FIRST + 1:FIRST + 3])] == old[FIRST - 1:FIRST + 1]
    lines = sent_file(tmp_path / "live", "enviado_homepage.csv")
    assert len(lines) == 19 and not (tmp_path / "live" / E.SENT_FILE).exists()
    # de novo: nada a fazer
    again = sending(script, ours(), folder=tmp_path)
    again.send()
    assert (again.error, again.filled, again.clashes) == ("", 0, [])


@needs_node
def test_a_full_tab_gets_more_lines_and_a_missing_model_is_no_problem():
    script = Script(book(SSG, FEARS, blank=0))
    s = sending(script, ours(), later(ours("Labs")))
    s.send()
    assert not s.error and len(script.home["linhas"]) == FIRST + 3 and [x[1] for x in teams(script)] == ["Labs", "Border", "Bank", "Kafe"]
    script = Script(book(filtro=False))                    # a tabela vazia
    s = sending(script, ours("Border", team="ACME"))
    s.send()
    assert s.waiting == [0]
    s.confirm([0])
    assert not s.error and script.value(FIRST, "team") == "ACME" and script.at(FIRST, "day")["n"] == "mm/dd/yy"
    assert script.at(FIRST, "link")["link"] == FULL["link"]


@needs_node
def test_a_line_begun_by_hand_gets_the_icons():
    begun = played(when="2027-03-05", team="Five Fears", name="Border", icons=False)
    script = Script(book(SSG, begun))
    s = sending(script, ours())
    s.send()
    assert not s.error and script.value(FIRST + 1, "ban:0") == "grim"
    assert all(script.at(FIRST + 1, col + 1).get("f") for col in BAN_COLS)
    assert script.home["filtro"]["nl"] == 3


@needs_node
def test_the_model_is_a_whole_line():
    """A linha que ele começou só com o dia e o time ganha os ícones, mas não vira o modelo das próximas."""
    def bare(row):
        cells = [""] * WIDTH
        cells[NAMES["day"] - 1], cells[NAMES["team"] - 1] = day("2027-03-05", "mm/dd/yy"), "Five Fears"
        return cells

    script = Script(book(SSG, FEARS, bare))
    for out in (ours(), of(ours("Labs", date="2027-03-08"), "outrovideo8"), of(ours("Bank", date="2027-03-09"), "outrovideo9")):
        s = sending(script, out)
        s.send()
        if out.map == "Border":                              # (0.17.62) a linha que ele começou é pergunta: "é a deste mapa?"
            assert (s.error, s.waiting, s.maps[0].fresh) == ("", [0], H.NEW_LINE)
            s.confirm([0])
        assert (s.error, s.waiting) == ("", [])             # (a linha que ele começou está embaixo de uma mais antiga)
        assert (s.warnings == []) if out.map == "Border" else (f"mais nova para a mais antiga (veja a linha {FIRST + 2})"
                                                               in s.warnings[0] and len(s.warnings) == 1)
    for row in (FIRST + 3, FIRST + 4):
        assert [script.at(row, c)["v"] for c in CHECKS] == [False] * len(CHECKS)
        assert all(script.at(row, c)["regra"]["tipo"] == "CHECKBOX" for c in CHECKS)
        assert script.at(row, "team")["cor"] == "dele" and all(script.at(row, c + 1).get("f") for c in BAN_COLS)
    # sem nenhuma linha inteira, a dos ícones serve, e a janela diz o que falta
    script = Script(book(his("2027-03-04", url=vod(10, "outrovideo1"), boxes=False)))
    s = sending(script, of(ours("Labs", bans=OTHER, date="2027-03-08"), "outrovideo8"))
    s.send()
    assert not s.error and all(script.at(FIRST, c + 1).get("f") for c in BAN_COLS)
    assert s.warnings == ["as linhas novas da Homepage entraram sem as caixinhas: tire o filtro e copie da linha de cima"]


@needs_node
def test_replacing_a_ban_a_score_and_the_link():
    script = Script(book(his(result="6x6", bans=("grim", "iq", "dok", *BANS[3:]))))
    script.home["linhas"][FIRST - 1][NAMES["link"] - 1] = "sem link"
    s = sending(script, ours())
    s.send()
    assert [x.what for _, x in s.clashes] == ["RESULT", "Ban 3 nosso (ATK)", "VOD LINK"] and not s.filled
    s.replace(s.clashes)
    assert (s.error, s.replaced, s.clashes) == ("", 3, [])
    assert (script.value(FIRST, "result"), script.value(FIRST, "ban:2"), script.value(FIRST, "link")) == ("7x5", "bb", "Link")
    assert script.at(FIRST, "link")["link"] == FULL["link"]



@pytest.mark.parametrize("his, new", [(None, "azul sublinhado"), ("preto", "azul sublinhado"), ("branco", "branco")])
def test_the_new_link_is_never_plain_black(tmp_path, his, new):
    """O link dele sem cor dita aparece azul na planilha; copiada assim, a letra do novo saía preta (01/01/2027)."""
    script = Script(book(SSG, FEARS))
    for row in (FIRST, FIRST + 1):
        script.at(row, "link").pop("estilo", None)
        if his:
            script.at(row, "link")["estilo"] = his
    s = sending(script, ours(), folder=tmp_path)
    s.send()
    assert (s.error, s.left) == ("", 0)
    assert script.at(s.maps[0].plan.rows[0], "link")["estilo"] == new

def request(script, cells, novas=(), titles=None) -> dict:
    head = script.ask(acao="ler_homepage")["cabecalho"]
    titles = titles or {str(c[1]): head[c[1] - 1] for c in cells}
    return script.ask(acao="gravar_homepage", titulos=titles, celulas=cells, novas=list(novas))


@needs_node
def test_the_script_refuses_what_is_not_its_job():
    script = Script(book(SSG, FEARS))
    row, d = FIRST + 2, NAMES["day"]
    dated = [row, d, "", "2027-03-05"]
    for cells, novas, code in (
            ([dated, [row, NAMES["tier"], "", 4]], [row], "valor"),                   # o Tier é 1, 2 ou 3
            ([dated, [row, NAMES["tier"], "", "2"]], [row], "valor"),
            *(([dated, [row, c, "", True]], [row], "coluna") for c in CHECKS),
            ([dated, [row, BAN_COLS[0] + 1, "", "x"]], [row], "coluna"),              # a fórmula do ícone
            ([[row + 1, d, "", "2027-03-05"]], [row + 1], "mudou"),                   # deixaria um buraco
            ([dated, [row + 2, d, "", "2027-03-05"]], [row, row + 2], "mudou"),
            ([[FIRST, NAMES["atk"], "3x3", "2x4"]], [FIRST], "mudou"),                # linha dele não é nova
            ([[row, NAMES["team"], "", "X"]], [row], "valor"),                        # sem o dia
            ([dated, [row, NAMES["team"], "", "=1+1"]], [row], "valor"),
            ([dated, [row, NAMES["team"], "", "x" * 61]], [row], "valor"),
            ([dated, [row, NAMES["link"], "", "https://exemplo.com/x"]], [row], "valor"),
            ([dated, [row, NAMES["link"], "", "Link"]], [row], "valor"),
            ([dated], "x", "valor"),
            ([[FIRST - 1, d, "DAY ", "2027-03-05"]], [], "linha")):
        reply = request(script, cells, novas)
        assert (reply["ok"], reply["erro"]) == (False, code), (cells, novas, reply)
        assert not script.touched
    assert script.ask(acao="gravar", titulos={}, celulas=[], novas=[FIRST])["ok"]     # (nada a gravar)
    assert script.ask(acao="gravar", titulos={"3": "Round URL"}, celulas=[[14, 3, "", "x"]], novas=[14])["erro"] == "valor"


@needs_node
def test_a_copy_that_updates_itself_is_refused():
    data = book(SSG)
    data["abas"][2]["linhas"][TITLE_ROW - 1][0] = {"v": "", "f": '=IMPORTRANGE("x";"y")'}
    reply = Script(data).ask(acao="ler_homepage")
    assert reply["erro"] == "formula" and "cópia" in reply["mensagem"]


@needs_node
@pytest.mark.parametrize("faults", [
    {"link": "Service Spreadsheets failed"}, {"copia": {"PASTE_FORMULA": "Service Spreadsheets failed"}},
    {"gravacoes": {"4": "Service Spreadsheets failed"}}])
def test_a_failure_leaves_no_half_line(faults):
    script = Script(book(SSG, FEARS, played(when="2027-03-05", team="Five Fears", name="Border", icons=False), played()))
    script.home["linhas"][FIRST + 2][45] = {"v": False, "regra": {"tipo": "CHECKBOX"}}   # (a livre que ele já preparou)
    before, rules = shape(script), [script.at(FIRST + 3, c).get("regra") for c in range(1, WIDTH + 1)]
    script.faults = faults
    client = Oficial(URL, KEY, homepage=True, post=script)
    home = H.Home.from_reply(client.read())
    plans = H.plan(home, [ours(), later(ours("Labs"))])
    cells = [(c.row, c.col, c.before, c.after) for p in plans for c in p.fills]
    with pytest.raises(OficialError) as err:
        client.write(titles(c for p in plans for c in p.fills), cells)
    assert err.value.undone and not err.value.unsure, str(err.value)
    script.faults = {}
    assert shape(script) == before and script.home["filtro"]["nl"] == 5
    assert [script.at(FIRST + 3, c).get("regra") for c in range(1, WIDTH + 1)] == rules
    assert client.write(titles(c for p in plans for c in p.fills), cells) == len(cells)


@needs_node
def test_a_filter_that_cannot_be_redone_is_said():
    script = Script(book(SSG), falhas={"filtro": 9})
    s = sending(script, ours("Border", team="SHOPIFY"))
    s.send()
    assert not s.error and s.filled == 19 and any("filtro da Homepage" in w for w in s.warnings)
    script = Script(book(SSG), falhas={"filtro": 1})       # falhou uma vez: o de antes volta
    s = sending(script, ours("Border", team="SHOPIFY"))
    s.send()
    assert any("só até a linha" in w for w in s.warnings) and script.home["filtro"]["criterios"] == {"4": "só os 2"}
    script = Script(book(SSG), falhas={"escolha": 1})      # só a escolha de uma coluna se perdeu
    s = sending(script, ours("Border", team="SHOPIFY"))
    s.send()
    assert s.warnings == ["o filtro da Homepage perdeu a escolha da coluna Tier: escolha de novo"]
    assert script.home["filtro"]["nl"] == 3
    script = Script(book(SSG), falhas={"getFilter": True})     # nem deu para olhar: está tudo gravado do mesmo jeito
    s = sending(script, ours("Border", team="SHOPIFY"))
    s.send()
    assert not s.error and s.filled == 19 and any("não consegui ver se o filtro" in w for w in s.warnings)


@needs_node
def test_a_filter_that_hides_lines():
    script = Script(book(SSG, FEARS))
    script.home["escondidas"] = [FIRST + 1]                # o modelo é a linha de cima dela
    s = sending(script, ours())
    s.send()
    row = FIRST                                            # (em ordem: a de 03/05 em cima)
    assert (s.error, s.warnings) == ("", []) and script.at(row, BAN_COLS[0] + 1)["f"] == f"=ICONE(I{row};$AZ:$AZ)"
    script = Script(book(SSG, FEARS))
    script.home["escondidas"] = [FIRST, FIRST + 1]         # todas: o mapa entra, e a janela diz o que faltou
    s = sending(script, ours())
    s.send()
    assert not s.error and s.filled == 19 and script.value(row, "map") == "Border"
    assert len(s.warnings) == 1 and "sem os ícones dos bans e as novas, sem as caixinhas" in s.warnings[0]
    script = Script(book(SSG, FEARS, played(when="2027-03-05", team="Five Fears", name="Border", icons=False)))
    script.home["escondidas"] = [FIRST, FIRST + 1]         # o mesmo na linha que ele começou à mão
    s = sending(script, ours())
    s.send()
    row = FIRST + 2                                        # (a linha é dele: fica onde ele pôs)
    assert not s.error and script.value(row, "ban:0") == "grim" and not script.at(row, BAN_COLS[0] + 1).get("f")
    assert len(s.warnings) == 1 and s.warnings[0].startswith("as linhas da Homepage ficaram sem os ícones dos bans (a tab")


@needs_node
def test_what_someone_types_where_the_icon_goes_stays():
    begun = played(when="2027-03-05", team="Five Fears", name="Border", icons=False)
    script = Script(book(SSG, FEARS, begun))
    client = Oficial(URL, KEY, homepage=True, post=script)
    [p] = H.plan(H.Home.from_reply(client.read()), [ours()])
    body = {"acao": "gravar_homepage", "titulos": titles(p.fills), "novas": [],
            "celulas": [[c.row, c.col, c.before, c.after] for c in p.fills]}
    assert script.ask(**body)["ok"]
    before = script.order[:script.order.index("copyTo PASTE_FORMULA")]
    last = max(n for n, call in enumerate(before, start=1) if call == "getValues")          # a última conferência
    for n in [*range(1, last, 3), last]:
        script = Script(book(SSG, FEARS, begun))
        script.faults = {"edicao": {"antes_da": n, "aba": 2, "l": FIRST + 2, "c": BAN_COLS[0] + 1, "v": "x"}}
        reply = script.ask(**body)
        assert reply["ok"] and script.value(FIRST + 2, "ban:0") == "grim", n
        assert script.value(FIRST + 2, BAN_COLS[0] + 1) == "x", n


@needs_node
def test_a_filter_lost_when_google_goes_down(monkeypatch):
    old = played(when="2027-03-09", team="Shopify", name="Bank", url=vod(10, "outrovideo1"))     # (a nova já fica no lugar)
    script = Script(book(old))
    orders = []
    post = Script.__call__

    def noted(self, *a):
        out = post(self, *a)
        orders.append(self.order)
        return out

    monkeypatch.setattr(Script, "__call__", noted)
    sending(script, ours(team="SHOPIFY")).send()
    at = next(o.index("createFilter") + 1 for o in orders if "createFilter" in o)
    script = Script(book(old), falhas={"queda": {"chamada": at, "seguidas": 3}})
    s = sending(script, ours(team="SHOPIFY"))
    s.send()
    assert not s.error and not script.home["filtro"] and script.value(FIRST + 1, "map") == "Border"
    assert "o filtro da Homepage pode ter saído" in s.warnings[0]


@needs_node
def test_someone_typing_in_the_free_line_is_not_erased():
    script = Script(book(SSG, FEARS))
    client = Oficial(URL, KEY, homepage=True, post=script)
    home = H.Home.from_reply(client.read())
    [p] = H.plan(home, [ours()])
    script.home["linhas"][FIRST + 1][NAMES["team"] - 1] = "G2"
    with pytest.raises(OficialError) as err:
        client.write(titles(p.fills), [(c.row, c.col, c.before, c.after) for c in p.fills])
    assert err.value.code == "mudou" and not script.touched
    s = sending(script, ours())                           # o envio lê de novo e usa a linha seguinte
    s.send()
    assert not s.error and s.maps[0].plan.rows[0] == FIRST + 3 and script.value(FIRST + 2, "team") == "G2"


@needs_node
def test_nothing_typed_during_the_checks_is_erased():
    """O que a linha nova copia é lido antes da última conferência: em qualquer hora até a primeira gravação, o que
    outra pessoa digitar nela é visto."""
    def write(faults=None):
        script = Script(book(SSG, FEARS))
        client = Oficial(URL, KEY, homepage=True, post=script)
        [p] = H.plan(H.Home.from_reply(client.read()), [ours()])
        script.order, script.faults = [], faults or {}
        return script, script.ask(acao="gravar_homepage", titulos=titles(p.fills), novas=[FIRST + 2],
                                  celulas=[[c.row, c.col, c.before, c.after] for c in p.fills])

    script, reply = write()
    assert reply["ok"]
    before = script.order[:next(n for n, call in enumerate(script.order) if call.startswith("copyTo"))]
    assert len(before) > 12
    for n in range(1, len(before) + 1):
        for name in ("team", "tier"):
            col = NAMES[name]
            script, reply = write({"edicao": {"antes_da": n, "aba": 2, "l": FIRST + 2, "c": col, "v": "G2"}})
            assert not reply["ok"] and not script.touched and script.value(FIRST + 2, name) == "G2", (n, before[n - 1])


@needs_node
@pytest.mark.parametrize("col, value, what", [(41, True, "desmarque a caixinha"), (50, True, "desmarque a caixinha"),
                                              (NAMES["team"], " ", "apague"), (45, "obs", "apague")])
def test_something_loose_in_the_free_line_is_said_once(col, value, what):
    """Não é alguém editando agora: esperar não resolve, e o aviso diz a célula."""
    script = Script(book(SSG, FEARS))
    script.home["linhas"][FIRST + 1][col - 1] = value
    s = sending(script, ours())
    s.send()
    assert not script.touched and s.filled == 0
    said = " ".join([s.error, *(m.refused for m in s.maps)])
    assert f"a linha {FIRST + 2} da Homepage, a primeira livre, tem alguma coisa na célula" in said and what in said
    assert "editando" not in said


@needs_node
def test_a_folder_with_an_old_line_and_new_ones():
    """O vídeo de um mapa que já tem linha lá em cima não pode passar na frente do que é dono da 1ª linha livre."""
    script = Script(book(SSG, FEARS, his(when="2027-03-08", bans=(), url=vod(320, "videodia008"))))
    old = of(ours("Bank", date="2027-03-05"), "videodia005")
    begun = of(ours(date="2027-03-08"), "videodia008")
    new = of(later(ours("Labs", date="2027-03-08")), "videodia008")
    s = sending(script, old, begun, new)
    s.send()
    assert (s.error, s.left) == ("", 0)
    assert [script.value(FIRST + n, "map") for n in range(2, 5)] == ["Border", "Bank", "Labs"]


@needs_node
def test_the_maps_left_unmarked_keep_waiting():
    """Ele marca só o segundo: o primeiro não pode ir junto, nem segurar a primeira linha livre."""
    script = Script(book(SSG, FEARS))
    s = sending(script, ours("Bank", team="ACME"), later(ours("Labs", team="ACME")),
                of(ours(team="XYZ", date="2027-03-08"), "videodoxyz1"))
    s.send()
    assert s.waiting == [0, 1, 2]
    s.confirm([1])
    assert (s.error, s.waiting) == ("", [0, 2]) and news(script) == ["Labs"]
    s.confirm([2])
    assert (s.error, s.waiting) == ("", [0]) and news(script) == ["Border", "Labs"]
    s.confirm([0])
    assert (s.error, s.waiting) == ("", []) and news(script) == ["Border", "Labs", "Bank"]


@needs_node
def test_only_one_map_of_the_video():
    """O outro mapa do vídeo não vai, mas ajuda a achar a linha: o mesmo mapa duas vezes no vídeo são duas linhas."""
    first, second = ours(), later(ours(bans=OTHER, results="WWWWLLWWWWLL"))
    script = Script(book(SSG, FEARS, his(bans=(), result="")))                       # (a linha que ele fez para o 1º)
    s = sending(script, first, second, only=1)
    s.send()
    assert not script.touched and (s.error, len(s.maps), s.waiting) == ("", 1, [0])
    assert "é outra partida?" in s.maps[0].waiting and s.maps[0].plan.rows == (FIRST + 3,) * 2
    s.confirm([0])
    assert not s.error and script.value(FIRST + 3, "ban:0") == OTHER[0] and script.value(FIRST + 2, "ban:0") == ""
    s = sending(script, first, second, only=0)                                       # agora o 1º, na linha dele
    s.send()
    assert not s.error and s.maps[0].plan.rows[0] == FIRST + 2 and script.value(FIRST + 2, "ban:0") == BANS[0]
    assert script.value(FIRST + 4, "map") == ""


@needs_node
def test_nothing_goes_before_he_chooses():
    script = Script(book(SSG, FEARS, his("2027-03-04", name="Bank", url=vod(10, "outrovideo4"), result="6x6")))
    maps = [of(ours("Bank", date="2027-03-04"), "outrovideo4"), ours(), later(ours("Labs", bans=OTHER)),
            of(ours("Kafe", team="ACME", date="2027-03-06"), "videodaacme"),
            of(ours("Labs", bans=OTHER, date="2027-03-05", video="tela unica"), "telaunica01")]
    s = sending(script, *maps, choose=True)
    s.send()
    # o que já está lá não espera (só tem o que trocar, e isso ele marca embaixo); o time novo tem a dúvida dele
    assert not script.touched and [m.choice for m in s.maps] == [False, True, True, False, True]
    assert s.waiting == [1, 2, 3, 4] and [x.what for _, x in s.clashes] == ["RESULT"] and "ACME" in s.maps[3].waiting
    assert s.maps[4].notes[-1] == 'vai na mesma linha do vídeo "live": é a mesma partida'
    s.send()                                                  # de novo, sem escolher: continua esperando
    assert not script.touched and s.waiting == [1, 2, 3, 4]
    script.faults = {"abrir": "sem rede"}                     # caiu bem na hora
    s.confirm([4])
    assert s.error and not script.touched
    script.faults = {}
    s.retry([4])                                              # "Tentar de novo": vale o que está marcado agora
    assert not s.error and script.value(FIRST + 3, "map") == "Labs" and script.value(FIRST + 4, "map") == ""
    assert s.waiting == [1, 3]                                # (o Labs do outro vídeo já está todo lá)
    script.home["linhas"][FIRST + 1][NAMES["atk"] - 1] = ""   # apagou uma célula do que não esperava: não vai sozinha
    s.confirm([1])
    assert not s.error and script.value(FIRST + 4, "map") == "Border" and script.value(FIRST + 2, "atk") == ""
    assert s.waiting == [0, 3]


@needs_node
def test_undoing_a_link_puts_back_what_was_there():
    script = Script(book(SSG, played(when="2027-03-05", team="Five Fears", name="Border", icons=False)))
    script.home["linhas"][FIRST][NAMES["link"] - 1] = "-"
    before = shape(script)
    script.faults = {"gravacoes": {"2": "Service Spreadsheets failed"}}
    reply = request(script, [[FIRST + 1, NAMES["link"], "-", link(1)], [FIRST + 1, NAMES["atk"], "", "3x3"],
                             [FIRST + 1, NAMES["result"], "", "7x5"]])
    assert not reply["ok"] and shape(script) == before, reply


def test_an_old_script_says_how_to_update():
    old = {"ok": False, "erro": "interno", "diferentes": [],
           "mensagem": "este script é de uma versão antiga e não conhece o pedido do programa"}
    client = Oficial(URL, KEY, homepage=True, post=lambda *_: json.dumps(old).encode())
    with pytest.raises(OficialError, match="Nova versão") as err:
        client.read()
    assert err.value.code == "versao" and str(err.value) == oficial_rede.UPDATE_SCRIPT


def news(script) -> list:
    """Os mapas das linhas de cima das duas de sempre (``SSG`` e ``FEARS``), que continuam embaixo: as novas, em ordem."""
    names = [x[1] for x in teams(script)]
    assert names[-2:] == ["Bank", "Kafe"]
    return names[:-2]


def drop(script, row) -> None:
    """Ele apaga a linha: as de baixo sobem, com as fórmulas."""
    lines = script.home["linhas"]
    del lines[row - 1]
    for n, cells in enumerate(lines[row - 1:], start=row):
        for c in cells:
            if isinstance(c, dict) and "ICONE" in c.get("f", ""):
                c["f"] = c["f"].replace(f"{n + 1};", f"{n};")


def moved(cells, row, to) -> list:
    """A linha (de ``shape``) com as fórmulas como ficam em outra linha."""
    return [(str(v).replace(f"{row};", f"{to};") if str(v).startswith("=ICONE") else v, url) for v, url in cells]


def teams(script) -> list:
    """O que ficou na tabela: (time, mapa, 1º ban), da primeira linha até a última com alguma coisa."""
    rows = [tuple(script.value(row, name) for name in ("team", "map", "ban:0")) for row in range(FIRST, len(script.home["linhas"]) + 1)]
    return [row for n, row in enumerate(rows) if any(any(r) for r in rows[n:])]


@needs_node
def test_another_team_on_the_same_day_and_map():
    """O time novo que jogou o mesmo mapa no mesmo dia, com outros bans, entra com o nome dele."""
    new = of(ours(team="ACME", bans=OTHER, results="LLLLLLWWWWWW"), "videodoacme")
    script = Script(book(SSG, his(url=vod(300, "videofears1"))))
    s = sending(script, new)
    s.send()
    assert 'o time "ACME" nunca apareceu' in s.maps[0].waiting and "Five Fears" not in s.maps[0].plan.label
    s.confirm([0])
    assert teams(script)[-1] == ("ACME", "Border", OTHER[0]) and len(teams(script)) == 3     # (a tabela não estava em ordem)
    script = Script(book(SSG, FEARS))                         # as duas partidas na mesma pasta: um sim basta
    s = sending(script, of(ours(), "videofears1"), new)
    s.send()
    s.confirm(s.waiting)
    assert not s.waiting and teams(script)[:2] == [("ACME", "Border", OTHER[0]), ("Five Fears", "Border", BANS[0])]


@needs_node
@pytest.mark.parametrize("down", [False, True])
def test_a_yes_does_not_take_the_place_of_another_map(down):
    """A linha do Labs tem o link do Border: o sim no Border vale para a linha nova que ele viu."""
    script = Script(book(SSG, played(when="2027-03-05", team="Five Fears", name="Labs", url=vod(320))))
    s = sending(script, ours(), later(ours("Labs", bans=OTHER)))
    script.faults = {"abrir": "sem rede"} if down else {}
    s.send()
    if down:
        script.faults = {"copia": {"PASTE_FORMULA": "Service Spreadsheets failed"}, "gravacoes": {"1": "falhou"}}
        s.retry()
        assert s.left and not script.touched
        script.faults = {}
    assert s.waiting == [0] and "entra na linha dele" in s.maps[0].waiting and s.maps[0].plan.rows[0] == FIRST + 2
    s.confirm([0])
    assert not s.error and not s.waiting and [x.what for _, x in s.clashes] == ["VOD LINK"]     # (o do Labs, errado)
    assert teams(script)[1:] == [("Five Fears", "Labs", OTHER[0]), ("Five Fears", "Border", BANS[0])]


@needs_node
def test_a_yes_is_only_for_the_question_he_read():
    """A linha sem o dia é a pergunta do 1º Border: o sim no 2º não vale para ela."""
    script = Script(book(SSG, his(when=None, bans=(), result="", atk="", dfs="")))
    s = sending(script, ours(), later(ours(bans=OTHER, results="WWWWLLWWWWLL")))
    s.send()
    assert s.waiting == [0, 1] and "sem o dia: é esta partida?" in s.maps[0].waiting
    read_, row = s.maps[1].waiting, s.maps[1].plan.rows[0]
    assert "é outra partida?" in read_ and row == FIRST + 2
    s.confirm([1])
    assert script.value(FIRST + 1, "ban:0") == "" and (s.waiting == [0, 1] or script.value(row, "ban:0") == OTHER[0])
    s.confirm([0])
    s.confirm(s.waiting)
    assert not s.waiting and [x[2] for x in teams(script)[1:]] == [BANS[0], OTHER[0]]


@needs_node
def test_what_he_erased_does_not_come_back():
    script = Script(book(SSG, FEARS))
    s = sending(script, of(ours("Bank"), "video000001"), of(ours("Kafe", bans=OTHER), "video000002"),
                of(ours("Labs", team="ACME"), "videodaacme"))
    s.send()
    assert s.waiting == [2] and news(script) == ["Kafe", "Bank"]
    script.home["linhas"][FIRST][NAMES["result"] - 1]["v"] = ""      # apagou um placar do Bank
    drop(script, FIRST)                                              # e a linha toda do Kafe
    s.confirm([2])
    assert not s.error and script.value(FIRST + 1, "result") == ""
    assert news(script) == ["Labs", "Bank"]
    assert s.waiting == [1] and s.maps[1].waiting == E.GONE and not s.left
    s.confirm([1])                                                        # se ele quer de novo, é só marcar
    assert news(script) == ["Labs", "Kafe", "Bank"] and script.value(FIRST + 2, "result") == ""


@needs_node
def test_the_yes_works_when_the_other_video_was_refused():
    """A mesma partida em dois vídeos, e a planilha não aceita um mapa do 1º: o sim do 2º tem que valer."""
    new = of(ours(team="ACME", video="grade"), "videodaacme")
    script = Script(book(SSG, FEARS))
    s = sending(script, new, of(later(ours("Labs", team="ACME", video="grade")), "videodaacme"),
                of(ours(team="ACME", video="tela unica"), "telaunica01"))
    s.send()
    assert s.waiting == [0, 1, 2]
    write = s.client.write

    def refuse(head, cells, same=()):
        if any(c[3] == "Labs" for c in cells):
            raise OficialError("valor", "a célula E10 não aceita Labs")
        return write(head, cells, same)

    s.client.write = refuse
    s.confirm([0, 1, 2])
    assert [bool(m.refused) for m in s.maps] == [True, True, False]
    if s.waiting:                                             # (a dúvida dele mudou: agora o 1º está de fora)
        s.confirm([2])
    assert not s.maps[2].waiting and teams(script)[0][:2] == ("ACME", "Border") and len(news(script)) == 1


@needs_node
def test_the_other_video_takes_the_place_of_a_refused_one():
    """O 1º envio parou, e na confirmação a planilha recusa o 1º vídeo: o 2º, da mesma partida, entra no lugar."""
    script = Script(book(SSG, FEARS))
    s = sending(script, of(ours(), "grade000001"), of(ours(), "telaunica01"), of(ours("Labs", team="ACME"), "videodaacme"))
    write = s.client.write

    def offline(head, cells, same=()):
        raise OficialError("rede", "sem internet")

    def refuse(head, cells, same=()):
        if any("grade000001" in str(c[3]) for c in cells):
            raise OficialError("valor", "a célula não aceita")
        return write(head, cells, same)

    s.client.write = offline
    s.send()
    assert s.error and s.left and s.waiting == [2]
    s.client.write = refuse
    s.confirm([2])
    assert not s.error and not s.waiting and [bool(m.refused) for m in s.maps] == [True, False, False]
    assert teams(script)[:-2] == [("ACME", "Labs", BANS[0]), ("Five Fears", "Border", BANS[0])]


@needs_node
def test_a_line_with_the_link_of_another_video():
    """Sem os bans para comparar, só ele sabe se é a mesma partida vista em outro vídeo."""
    line = dict(bans=(), url=vod(300, "outrovideo8"))
    [p] = H.plan(read(book(SSG, his(result="", atk="", dfs="", **line))), [ours()])
    assert p.rows[0] == FIRST + 1 and "tem o link de outro vídeo" in p.confirm and "é a mesma partida?" in p.confirm
    [p] = H.plan(read(book(SSG, his(**line))), [ours()])                 # (o placar é o mesmo)
    assert (p.rows[0], p.confirm) == (FIRST + 1, "")


@needs_node
def test_trying_again_sends_what_is_marked_now():
    """A internet caiu no envio de um mapa, e ele mudou de ideia: vai o que está marcado na hora do "Tentar de novo"."""
    script = Script(book(SSG, FEARS))
    s = sending(script, of(ours("Bank"), "video000001"), of(ours("Kafe", bans=OTHER), "video000002"),
                of(ours("Labs", bans=tuple(reversed(BANS))), "video000003"), choose=True)
    script.faults = {"abrir": "sem rede"}
    s.retry()                                                 # (nem a 1ª leitura deu certo)
    assert s.error and not s.waiting
    script.faults = {}
    s.retry()
    assert s.waiting == [0, 1, 2]
    script.faults = {"abrir": "sem rede"}
    s.confirm([0, 1])
    assert s.error and s.waiting == [0, 1, 2] and not script.touched
    script.faults = {}
    s.retry([1])
    assert not s.error and s.waiting == [0, 2] and news(script) == ["Kafe"]
    # e o que ele apagou não volta: nem com a falha, nem com a pergunta de um mapa que ele nunca mandou
    drop(script, FIRST)
    script.faults = {"abrir": "sem rede"}
    s.confirm([2])
    script.faults = {}
    s.retry([2])
    assert not s.error and news(script) == ["Labs"]
    assert s.waiting == [0, 1] and s.maps[0].choice and s.maps[1].waiting == E.GONE
    s.retry()
    assert s.waiting == [0, 1] and news(script) == ["Labs"]


@needs_node
@pytest.mark.parametrize("choose", [False, True])
def test_the_line_he_saw_is_the_line_that_is_filled(choose):
    """Uma linha começada com o link do outro vídeo da partida: ele marca só o 2º mapa, que a janela diz ir para a linha
    nova. Ele não pode cair na começada, que a janela dava ao 1º."""
    begun = played(when="2027-03-05", team="Five Fears", url=vod(10, "gradegrade1"))
    maps = [ours(), later(ours("Kafe", bans=OTHER)), later(ours("Labs", bans=tuple(reversed(BANS))), by=7200)]
    script = Script(book(SSG, begun))
    s = sending(script, *maps, choose=choose)
    s.send()
    assert s.waiting == [0, 1, 2] and [m.plan.rows[0] for m in s.maps] == [FIRST + 1, FIRST + 2, FIRST + 3]
    assert s.maps[0].waiting == f"a linha {FIRST + 1} está começada com o link de outro vídeo: é deste mapa?"
    assert s.maps[1].waiting == s.maps[2].waiting == \
        f"a linha {FIRST + 1} ficou para o Border: este mapa entra numa linha nova?"
    s.confirm([1])
    assert not s.error and s.waiting == [0, 2] and s.maps[1].plan.rows[0] == FIRST + 2
    assert [x[1] for x in teams(script)[1:]] == ["", "Kafe"] and s.maps[0].plan.rows[0] == FIRST + 1
    s.confirm([0, 2])
    assert not s.waiting and [x[1:] for x in teams(script)[1:]] == [
        ("Border", BANS[0]), ("Kafe", OTHER[0]), ("Labs", BANS[-1])]


@needs_node
def test_the_second_of_two_equal_maps_does_not_take_the_line_of_the_first():
    script = Script(book(SSG, his(bans=(), result="", atk="", dfs="")))
    s = sending(script, ours(), later(ours(bans=OTHER, results="WWWWLLWWWWLL")), choose=True)
    s.send()
    assert [(m.plan.rows[0], m.kind) for m in s.maps] == [(FIRST + 1, "existente"), (FIRST + 2, "novo")]
    s.confirm([1])
    assert not s.error and [x[2] for x in teams(script)[1:]] == ["", OTHER[0]]
    s.confirm([0])
    assert not s.error and [x[2] for x in teams(script)[1:]] == [BANS[0], OTHER[0]]


@needs_node
@pytest.mark.parametrize("line", [dict(result="", atk="", dfs=""), dict(result="7x5"), dict(result="6x6")])
def test_a_line_with_other_bans_is_never_filled_without_asking(line):
    """A linha da outra partida do dia, ainda sem o link: o placar e o link deste mapa não são dela."""
    for others in ([], [later(ours(bans=OTHER, results="WWWWLLWWWWLL"))]):      # (a outra pode ser deste vídeo ou não)
        script = Script(book(SSG, his(bans=OTHER, **line)))
        s = sending(script, ours(), *others, only=0)
        s.send()
        assert not script.touched and "é outra partida?" in s.maps[0].waiting and s.maps[0].kind == "novo"
        assert others or "com outros bans" in s.maps[0].waiting
        s.confirm([0])
        assert [x[2] for x in teams(script)[1:]] == [OTHER[0], BANS[0]] and script.value(FIRST + 1, "link") == ""


@needs_node
def test_two_days_in_a_row_marked_together():
    """O mesmo mapa em dois dias seguidos: a pergunta não pode mudar só porque a linha nova andou uma para cima."""
    script = Script(book(SSG, FEARS))
    s = sending(script, of(ours("Labs", date="2027-03-08"), "video000001"),
                of(ours("Bank", bans=(), date="2027-03-09"), "video000002"),
                of(ours("Bank", bans=OTHER, date="2027-03-10"), "video000003"), choose=True)
    s.send()
    assert s.maps[2].waiting == "você também está enviando Bank contra Five Fears em 03/09, um dia de diferença: é outra partida?"
    s.confirm([1, 2])
    assert not s.error and s.waiting == [0] and news(script) == ["Bank", "Bank"]
    script = Script(book(SSG, FEARS))                         # o do dia 9 já foi quando ele responde: é a mesma pergunta
    s = sending(script, of(ours("Bank", bans=(), date="2027-03-09"), "video000002"),
                of(ours("Bank", bans=OTHER, date="2027-03-10"), "video000003"))
    s.send()
    assert s.waiting == [1] and news(script) == ["Bank"]
    s.confirm([1])
    assert not s.error and not s.waiting and news(script) == ["Bank", "Bank"]


@needs_node
def test_the_yes_takes_even_with_a_refused_video_in_the_middle():
    """O sim é conferido com o plano que ele viu: os outros marcados esperam nele como esperavam na janela."""
    begun = played(when="2027-03-05", team="ACME", url=vod(10, "outrovideo8"))
    script = Script(book(SSG, begun))
    s = sending(script, ours(team="ACME"), later(ours("Kafe", team="ACME", bans=OTHER)),
                of(ours("Labs", team="ACME", bans=tuple(reversed(BANS))), "video000002"))
    s.send()
    assert s.waiting == [0, 1, 2]
    s.confirm([0, 1, 2])
    assert not s.error and not s.waiting
    assert [x[1:] for x in teams(script)[1:]] == [("Border", BANS[0]), ("Kafe", OTHER[0]), ("Labs", BANS[-1])]


@needs_node
@pytest.mark.parametrize("when, said", [("2027-03-06", ""), (None, "sem o dia: é esta partida?")])
def test_the_same_bans_win_over_the_line_of_that_day(when, said):
    """Dois jogos do mesmo mapa e time: a linha dele com os bans deste, no dia errado ou sem dia, é a certa."""
    other = his(bans=OTHER, result="8x4", url=vod(10, "outrovideo3"))
    [p] = H.plan(read(book(SSG, other, his(when=when, result="", atk="", dfs="", url=""))), [ours()])
    assert (p.kind, p.rows[0]) == ("existente", FIRST + 2) and (said in p.confirm if said else not p.confirm)


@needs_node
def test_a_yes_to_a_new_line_never_fills_another_one():
    """A janela dizia "linha nova" (o 1º Border do dia já foi): o sim não leva o mapa à linha sem o dia."""
    first = of(ours(bans=OTHER, results="WWWWLLWWWWLL"), "video000009")
    script = Script(book(SSG, his(when=None, bans=(), result="", atk="", dfs="", url="")))
    s = sending(script, ours(), first)
    s.send()
    s.confirm([1])
    where = s.maps[0].plan.rows[0]
    assert s.waiting == [0]
    s.confirm([0])
    assert not s.error and not s.waiting and script.value(where, "ban:0") == BANS[0]
    assert [r[2] for r in teams(script)].count(BANS[0]) == 1


@needs_node
def test_a_match_already_in_another_line_is_said():
    """A linha começada com o link do 2º vídeo da scrim, sem o mapa: a partida já foi pelo 1º."""
    begun = his(when=None, name="", bans=(), result="", atk="", dfs="", url=vod(300, "video000002"))
    script = Script(book(SSG, begun))
    s = sending(script, ours(), of(ours(), "video000002"))
    s.send()
    assert s.waiting == [1] and "já está em outra linha, com os mesmos bans" in s.maps[1].waiting
    assert [r[2] for r in teams(script)].count(BANS[0]) == 1


@needs_node
def test_a_scrim_in_two_videos():
    """A linha que ele reservou com o link da parte 2 não é do mapa da parte 1."""
    begun = played(when="2027-03-05", team="Five Fears", url=vod(10, "parte2aaaaa"))
    first, second = ours(video="parte 1"), of(ours("Labs", bans=OTHER, video="parte 2"), "parte2aaaaa")
    script = Script(book(SSG, begun))
    s = sending(script, first, second)
    s.send()
    assert not s.error and not s.waiting
    assert teams(script)[1:] == [("Five Fears", "Labs", OTHER[0]), ("Five Fears", "Border", BANS[0])]
    s = sending(Script(book(SSG, begun)), first)              # sem a parte 2 no envio, ele é quem sabe
    s.send()
    assert s.maps[0].waiting == f"a linha {FIRST + 1} está começada com o link de outro vídeo: é deste mapa?"


@needs_node
def test_a_new_warning_does_not_hide_the_old_one():
    script = Script(book(SSG, FEARS))
    s = sending(script, of(ours("Bank"), "video000001"), of(ours("Labs", bans=OTHER), "video000002"))
    write, faults = s.client.write, iter([{"escolha": 1}, {"filtro": 1}])

    def each(*args):
        script.faults = next(faults)
        return write(*args)

    s.client.write = each
    s.send()
    assert len(s.warnings) == 2 and "perdeu a escolha da coluna Tier" in s.warnings[0] and "vai só até" in s.warnings[1]


BLANK = {"result": "", "atk": "", "dfs": "", "url": ""}


@needs_node
@pytest.mark.parametrize("middle", [False, True])
def test_the_same_scrim_in_two_videos_with_a_begun_line(middle):
    """Grade e tela única na mesma pasta: o que falta na linha que a grade ainda vai criar espera por ela."""
    half = [*WLS[:3], "", *WLS[4:]]                           # (a grade não leu o W/L do round 4)
    grid = [ours("Bank", results=half), *([later(ours(bans=OTHER))] if middle else []),
            later(ours("Labs", bans=BANS[::-1], results=half), by=7200)]
    single = [ours("Bank"), later(ours("Labs", bans=BANS[::-1]), by=7200)]
    script = Script(book(SSG, FEARS, played(when="2027-03-05", team="Five Fears", name="Bank")))
    s = sending(script, *(of(replace(m, video="grade"), "gradegrade1") for m in grid),
                *(of(replace(m, video="tela única"), "telaunica01") for m in single), choose=True)
    s.send()
    s.confirm(s.waiting)
    assert not s.error and not s.left and not s.waiting
    assert [r[1] for r in teams(script)[2:]] == ["Bank", *(["Border"] if middle else []), "Labs"]
    assert script.value(FIRST + 2, "result") == script.value(FIRST + 3 + middle, "result") == "7x5"


@needs_node
def test_the_begun_line_is_of_the_match_that_is_not_there_yet():
    """O Border foi jogado 2 vezes no dia: a linha cheia tem outros bans, e a que ele começou é a deste."""
    full = his(bans=OTHER, result="8x4", atk="4x2", url=vod(300, "parte1aaaaa"))
    script = Script(book(SSG, full, his(bans=(), **BLANK)))
    s = sending(script, of(ours(), "parte2aaaaa"))
    s.send()
    assert not s.waiting and s.maps[0].plan.rows[0] == FIRST + 2 and script.value(FIRST + 2, "ban:0") == BANS[0]


@pytest.mark.parametrize("line, missing", [({"when": None}, "o dia"), ({"name": ""}, "o mapa"),
                                           ({"when": None, "team": ""}, "o dia e o time")])
@pytest.mark.parametrize("name", ["", "Border"])
def test_the_line_with_the_same_bans_comes_before_a_begun_one(line, missing, name):
    begun = played(when="2027-03-05", team="Five Fears", name=name)
    [p] = H.plan(read(book(SSG, begun, his(**line))), [ours()])
    assert p.rows[0] == FIRST + 2 and f"a linha {FIRST + 2} tem estes mesmos bans, sem {missing}: é" in p.confirm


@needs_node
def test_a_link_without_the_time_does_not_mix_two_equal_maps():
    """O mapa foi jogado 2 vezes no vídeo, e a linha do 2º tem o link do vídeo sem o ponto."""
    line = his(bans=OTHER, atk="", dfs="", url=vod(0))
    script = Script(book(SSG, line))
    s = sending(script, ours(), later(ours(bans=OTHER)))
    s.send()
    assert s.maps[1].plan.rows[0] == FIRST + 1 and script.value(FIRST + 1, "ban:0") == OTHER[0]
    assert s.waiting == [0] and s.maps[0].plan.rows[0] == FIRST + 2 and "é outra partida?" in s.maps[0].waiting
    s.confirm([0])
    assert not s.waiting and [r[2] for r in teams(script)[1:]] == [OTHER[0], BANS[0]]


def test_a_begun_line_with_the_link_of_the_other_video_is_of_that_match():
    """O Border foi jogado 2 vezes no dia, em 2 vídeos, e ele começou as 2 linhas: uma já tem o link do 2º vídeo."""
    begun = [his(bans=(), **{**BLANK, "url": vod(310, "parte2aaaaa")}), his(bans=(), **BLANK)]
    maps = [of(ours(), "parte1aaaaa"), of(ours(bans=OTHER), "parte2aaaaa")]
    first, second = H.plan(read(book(SSG, *begun)), maps)
    assert (first.rows[0], second.rows[0]) == (FIRST + 2, FIRST + 1) and not first.confirm and not second.confirm


@needs_node
@pytest.mark.parametrize("marks", [[0, 1], [1], [0]])
def test_the_same_match_in_two_videos_goes_to_the_line_shown(marks):
    """Ele só começou a linha, com o link do 2º vídeo em outro ponto: a partida não vira duas linhas."""
    first = later(ours())
    script = Script(book(SSG, played(when="2027-03-05", team="Five Fears", url=vod(300, "video000002"))))
    s = sending(script, first, of(first, "video000002"), choose=True)
    s.send()
    assert [m.plan.rows[0] for m in s.maps] == [FIRST + 1] * 2
    s.confirm(marks)
    assert not s.error and not set(marks) & set(s.waiting) and script.value(FIRST + 1, "ban:0") == BANS[0]
    s.confirm(s.waiting)
    assert not s.waiting and len(teams(script)) == 2


def test_the_yes_holds_when_one_of_the_doubts_is_gone():
    both = "a linha 9 tem Kafe sem o dia: é esta partida?; o time \"ACME\" nunca apareceu na Homepage"
    assert E.was_read(both, both) and E.was_read("", both)
    assert E.was_read("a linha 9 tem Kafe sem o dia: é esta partida?", both)
    assert not E.was_read(both, "a linha 9 tem Kafe sem o dia: é esta partida?")
    assert not E.was_read("a linha 12 tem Kafe sem o dia: é esta partida?", both)


# --------------------------------------------------------------------------
# Scrim nova (0.17.62): a Homepage depois da "Dados das Taticas"


class Logged(Script):
    """O script de verdade, anotando os pedidos que recebeu (``asked``)."""

    def __call__(self, url, body, timeout) -> bytes:
        self.__dict__.setdefault("asked", []).append(json.loads(body)["acao"])
        return super().__call__(url, body, timeout)


def tactics(data: dict, *blocks) -> dict:
    """Troca a "Dados das Taticas" de mentira por estes blocos, todos com o lado: (time, dia, mapa, os bans já apareceram?) e,
    se o bloco tem os links dos rounds, o vídeo deles."""
    lines = [list(HEAD)]
    for team, when, name, pulled, *video in blocks:
        lines += [tactics_row(n, team, when, name, "W", Side="Ataque" if n <= 6 else "Defesa",
                              Ban_1_Nosso="grim" if pulled else "", Round_URL=link(n, *video) if video else "")
                  for n in range(1, 13)]
    data["abas"][1]["linhas"] = lines
    return data


def tactics_of(script):
    """Como o envio da Homepage lê a "Dados das Taticas": a leitura de um cliente dela."""
    return Oficial(URL, KEY, post=script).read


def no_old_script(s) -> bool:
    """O script é o de hoje (versão 5), e nada no envio fala de código antigo no Google."""
    said = [s.error, *s.warnings, *s.notices, *(text for m in s.maps for text in (*m.notes, *m.warnings, m.dados_bans))]
    return s.code != "versao" and not any("antig" in text for text in said)


def test_the_tactics_tab_as_the_homepage_reads_it():
    """Da "Dados das Taticas" a Homepage só quer saber como ela escreve o time de cada dia e mapa, e se os bans dela (fórmulas
    que puxam os da Homepage) apareceram nos rounds com lado."""
    head = ["Team Name", "Round URL", "Round \nNumber", "Ban 1 Nosso", "Ban 2\nInimigo", "Map", "Side", "Date", "W OR L"]

    def block(team, when, name, bans=("", ""), side="Ataque", video=""):
        return [[team, link(n, video) if video else "", n, *bans, name, side, when, "W"] for n in range(1, 13)]

    border, bank, kafe, villa = (canonical_map(name) for name in ("Border", "Bank", "Kafe", "Villa"))
    day5, day4 = dt.date(2027, 3, 5), dt.date(2027, 3, 4)
    dados = H.Dados.from_reply({"cabecalho": head, "linhas": [
        *block("Aurora", "2027-03-05", "Border", video=VIDEO), *block("Shopify", "2027-03-05", "Border")[:5],
        *block("Five Fears", "2027-03-04", "Bank", ("grim", "")), *block("Acme", "2027-03-05", "Kafe", ("#N/A", "")),
        *block("Outlast", "2027-03-05", "Villa", ("grim", "iq"), side=""), *block("", "", "")]})
    assert dados.teams(day5, border) == (["Aurora", "Shopify"], False)
    assert dados.teams(day5, border, VIDEO) == (["Aurora"], True)             # os links deste vídeo: o bloco é o da partida
    assert dados.teams(day5, border, "outrovideo1") == (["Aurora", "Shopify"], False)
    assert dados.teams(day4, border) == ([], False)
    seen, there = dados.bans(day4, bank, "FIVE FEARS")
    assert seen and (there.team, there.date, there.map) == ("Five Fears", day4, "Bank")
    assert dados.bans(day5, kafe, "Acme")[0] is False                           # o erro da fórmula não é um ban
    assert dados.bans(day5, border, "ZENITE")[0] is False                       # (o time escrito de outro jeito: avisa)
    # o bloco do dia vizinho, do mesmo time: os bans não puxam com o dia diferente, e o aviso mostra o dia de lá
    seen, there = dados.bans(day5, bank, "Five Fears")
    assert seen is True and there.date == day4
    # só as linhas com lado contam (sem o lado, os bans ficam vazios de qualquer jeito); mapa que não está lá: nada a dizer
    assert dados.bans(day5, villa, "Outlast") is None and dados.bans(dt.date(2027, 3, 1), kafe, "Acme") is None
    # sem as colunas dos bans não há o que olhar; a resposta que não serve não atrapalha o envio
    plain = H.Dados.from_reply({"cabecalho": ["Team Name", "Map", "Side", "Date"], "linhas": [["Acme", "Kafe", "Ataque",
                                                                                              "2027-03-05"]]})
    assert plain.teams(day5, kafe) == (["Acme"], False) and plain.bans(day5, kafe, "Acme") is None
    # com os nomes de 23/12 ("Ban 1 100T", o Side "Attack"), o mesmo
    english = H.Dados.from_reply({"cabecalho": ["Team Name", "Ban 1 100T", "Ban 1 Enemy", "Map", "Side", "Date"],
                                  "linhas": [["Acme", "", "iq", "Kafe", "Attack", "2027-03-05"]]})
    assert english.bans(day5, kafe, "ACME")[0] is True
    for useless in (None, {}, {"cabecalho": ["Team Name", "Map"], "linhas": []}, {"cabecalho": head, "linhas": "x"}):
        assert H.Dados.from_reply(useless) is None


@needs_node
def test_a_marked_video_that_is_already_there_only_fills_what_is_missing(tmp_path):
    """O vídeo marcado como scrim nova que já tem a linha (achada pelo link) não ganha outra: só o que está vazio é
    preenchido, e o que ele digitou fica como está."""
    begun = his(result="", atk="", bans=("GRIM ", "", "bb"), url=vod(290))
    script = Logged(tactics(book(SSG, begun), ("Five Fears", "2027-03-05", "Border", True, VIDEO)))
    lines = len(script.home["linhas"])
    s = sending(script, ours(), folder=tmp_path, new=True, dados=tactics_of(script))
    s.send()
    assert (s.error, s.warnings, s.waiting, s.clashes, s.left) == ("", [], [], [], 0) and no_old_script(s)
    assert (s.maps[0].kind, s.maps[0].plan.rows) == ("existente", (FIRST + 1,) * 2)
    assert len(script.home["linhas"]) == lines and len(teams(script)) == 2
    assert (script.value(FIRST + 1, "ban:0"), script.value(FIRST + 1, "ban:1"), script.value(FIRST + 1, "result")) == (
        "GRIM ", BANS[1], "7x5")
    assert script.at(FIRST + 1, "link")["link"] == vod(290)                   # o link dele abre o mesmo mapa: fica
    assert s.maps[0].dados_bans == H.BANS_SEEN
    assert script.asked == ["ler", "ler_homepage", "gravar_homepage", "ler"]  # a outra aba: antes de planejar e depois de gravar
    # de novo: nada a gravar, e a outra aba é lida uma vez só
    again = sending(script, ours(), folder=tmp_path, new=True, dados=tactics_of(script))
    again.send()
    assert (again.error, again.filled, again.waiting) == ("", 0, []) and script.asked[4:] == ["ler", "ler_homepage"]
    assert again.maps[0].dados_bans == H.BANS_SEEN


@needs_node
def test_the_new_line_has_the_team_of_the_tactics_tab_and_starts_at_the_first_second(tmp_path):
    """Nada achado: a linha nova entra embaixo da última, com o time escrito como o bloco da "Dados das Taticas" daquele dia e
    mapa (é por ele que os bans de lá puxam os daqui), o link do começo do mapa do segundo 1 para cima e "?" no ban não lido."""
    script = Logged(tactics(book(SSG, FEARS), ("Aurora", "2027-03-05", "Border", True, VIDEO)))
    assert script.ask(acao="ler_homepage")["versao"] == 6
    out = ours(team="ZENITE", bans=(*BANS[:11], ""))
    out = replace(out, rounds=(replace(out.rounds[0], url=link(0)), *out.rounds[1:]))       # o round 1 em 0:00 do vídeo
    s = sending(script, out, folder=tmp_path, new=True, dados=tactics_of(script))
    s.send()
    new = FIRST                                              # (em ordem: é a mais nova)
    assert (s.error, s.warnings, s.waiting, s.left) == ("", [], [], 0) and no_old_script(s)
    assert (s.maps[0].kind, s.maps[0].plan.rows) == ("novo", (new, new)) and s.maps[0].label == "Aurora 03/05 Border"
    assert (script.value(new, "team"), script.value(new, "map"), script.value(new, "result")) == ("Aurora", "Border", "7x5")
    assert script.at(new, "link")["link"] == f"https://www.youtube.com/watch?v={VIDEO}&t=1s"
    assert (script.value(new, "ban:10"), script.value(new, "ban:11")) == (BANS[10], "?")
    assert script.value(new, "tier") == "" and [script.at(new, c)["v"] for c in CHECKS] == [False] * len(CHECKS)
    # (o bloco de lá tem os links deste vídeo: é esta partida, e o nome dele não é pergunta, só um recado)
    assert 'o time vai como "Aurora", igual ao bloco da Dados das Taticas (o título do vídeo diz "ZENITE")' in s.maps[0].notes
    assert s.maps[0].dados_bans == H.BANS_SEEN
    # enviar duas vezes: a segunda não grava nada
    again = sending(script, out, folder=tmp_path, new=True, dados=tactics_of(script))
    again.send()
    assert (again.error, again.filled, again.waiting, again.clashes) == ("", 0, [], [])
    assert script.asked.count("gravar_homepage") == 1 and len(teams(script)) == 3


@needs_node
def test_the_spelling_of_the_tactics_tab_wins_over_the_old_lines_and_both_are_said():
    """O mesmo time escrito de dois jeitos (o caso de "o título diz uma sigla e a planilha o nome"): a linha nova vai com o
    texto do bloco da "Dados das Taticas", e a janela avisa das duas grafias."""
    old = played(when="2027-02-20", team="5 Fears", name="Bank", atk="3x3", dfs="4x2", result="7x5", bans=OTHER,
                 url=vod(10, "outrovideo3"))
    script = Script(tactics(book(SSG, old), ("Five Fears", "2027-03-05", "Border", True)))
    s = sending(script, ours(), new=True, dados=tactics_of(script))
    s.send()
    assert (s.error, s.waiting) == ("", []) and script.value(FIRST, "team") == "Five Fears"
    assert s.maps[0].notes == ['o time vai como "Five Fears", igual ao bloco da Dados das Taticas, para os bans aparecerem lá '
                               '(as outras linhas da Homepage dizem "5 Fears")']
    # sem a outra aba, vale o que a Homepage já usa (como até a 0.17.61)
    script = Script(tactics(book(SSG, old), ("Five Fears", "2027-03-05", "Border", True)))
    s = sending(script, ours(), new=True)
    s.send()
    assert (s.error, s.waiting, s.maps[0].notes, s.maps[0].dados_bans) == ("", [], [], "")
    assert script.value(FIRST, "team") == "5 Fears"


@needs_node
def test_the_title_says_cag_and_the_tactics_tab_says_cyclops():
    """"CAG" no título e "Cyclops" no bloco da "Dados das Taticas" são o mesmo time: a linha nova sai com o texto de lá, sem
    pergunta, mesmo sem nenhuma linha dele na Homepage. E com o filtro ligado, que passa a cobrir a linha nova."""
    script = Script(tactics(book(SSG, FEARS), ("Cyclops", "2027-03-05", "Border", True)))
    assert script.home["filtro"]["nl"] == 3
    s = sending(script, ours(team="CAG"), new=True, dados=tactics_of(script))
    s.send()
    assert (s.error, s.warnings, s.waiting) == ("", [], []) and no_old_script(s)
    assert script.value(FIRST, "team") == "Cyclops" and s.maps[0].dados_bans == H.BANS_SEEN
    assert script.home["filtro"]["nl"] == 4 and script.home["filtro"]["criterios"] == {"4": "só os 2"}
    # sem a outra aba, como até a 0.17.61: o time que a Homepage não conhece é pergunta
    script = Script(tactics(book(SSG, FEARS), ("Cyclops", "2027-03-05", "Border", True)))
    s = sending(script, ours(team="CAG"), new=True)
    s.send()
    assert s.waiting == [0] and 'o time "CAG" nunca apareceu na Homepage' in s.maps[0].waiting


@needs_node
def test_another_team_in_the_tactics_tab_on_that_day_and_map_is_asked():
    """O bloco da "Dados das Taticas" desse dia e mapa é de outro time e não tem os links deste vídeo: pode ser o título errado
    ou outra scrim do dia. Nada é gravado sem a resposta dele."""
    script = Script(tactics(book(SSG, FEARS), ("Aurora", "2027-03-05", "Border", False)))
    before = shape(script)
    s = sending(script, ours(team="ZENITE"), new=True, dados=tactics_of(script))
    s.send()
    assert (s.error, s.waiting) == ("", [0]) and shape(script) == before
    assert s.maps[0].waiting == ('o adversário do título ("ZENITE") não é o da Dados das Taticas nesse dia e mapa ("Aurora"): '
                                 "a linha entra com o nome de lá")
    assert s.maps[0].fresh == ""                             # (só o sim: a outra saída é mandar a outra aba primeiro)
    s.confirm([0])
    assert (s.error, s.waiting) == ("", []) and script.value(FIRST, "team") == "Aurora"
    # dois times nesse dia e mapa, e nenhum é o do título: a outra aba não decide nada
    script = Script(tactics(book(SSG, FEARS), ("Aurora", "2027-03-05", "Border", False),
                            ("Shopify", "2027-03-05", "Border", False)))
    s = sending(script, ours(team="ZENITE"), new=True, dados=tactics_of(script))
    s.send()
    assert s.waiting == [0] and "nunca apareceu na Homepage" in s.maps[0].waiting and "Dados" not in s.maps[0].waiting


@needs_node
@pytest.mark.parametrize("answer", ["é esta linha", "linha nova"])
def test_the_begun_line_of_the_day_is_asked_with_two_ways_out(answer):
    """A linha "reservada" do dia (o dia e o time, sem o mapa) pode ser de outra scrim: vira pergunta, e nada é gravado antes
    da resposta. "É esta linha" completa a linha; "Não é" deixa-a como está e abre uma nova embaixo da última."""
    script = Logged(book(SSG, played(when="2027-03-05", team="Five Fears")))
    before = shape(script)
    s = sending(script, ours(), new=True)
    s.send()
    m = s.maps[0]
    assert (s.error, s.waiting, m.kind, m.plan.rows[0]) == ("", [0], "reservado", FIRST + 1) and no_old_script(s)
    assert m.waiting == f"a linha {FIRST + 1} só tem o dia e o time, sem o mapa: é a deste mapa?"
    assert (m.fresh, m.only_fresh) == (H.NEW_LINE, False) and shape(script) == before
    if answer == "é esta linha":
        s.confirm([0])
        assert (s.maps[0].plan.rows[0], script.value(FIRST + 1, "map"), len(teams(script))) == (FIRST + 1, "Border", 2)
    else:
        s.confirm([], fresh=[0])
        assert (s.maps[0].kind, s.maps[0].plan.rows[0]) == ("novo", FIRST + 2)
        assert shape(script)[FIRST] == before[FIRST]         # (a linha dele, como estava)
        assert [script.value(FIRST + 2, k) for k in ("team", "map", "result")] == ["Five Fears", "Border", "7x5"]
    assert (s.error, s.waiting, s.left) == ("", [], 0) and script.asked.count("gravar_homepage") == 1
    again = sending(script, ours(), new=True)
    again.send()
    assert (again.error, again.waiting, again.filled) == ("", [], 0) and script.asked.count("gravar_homepage") == 1


@needs_node
def test_bans_that_did_not_show_in_the_tactics_tab_are_a_warning_not_an_error(tmp_path):
    """Depois de gravar, a "Dados das Taticas" é lida de novo: nas linhas com lado, os bans dela (que puxam os da Homepage pelo
    time, pelo dia e pelo mapa) têm que ter aparecido. Não apareceram: o mapa ganha um aviso com os dois textos, e o envio
    não tem erro (a planilha pode demorar a refazer as contas)."""
    line = his(team="5 Fears", bans=(), result="", url=vod(300))
    script = Logged(tactics(book(SSG, line), ("Five Fears", "2027-03-05", "Border", False, VIDEO)))
    s = sending(script, ours(), folder=tmp_path, new=True, dados=tactics_of(script))
    s.send()
    assert (s.error, s.warnings, s.waiting, s.left) == ("", [], [], 0) and s.filled and no_old_script(s)
    assert s.maps[0].dados_bans == (
        "os bans da Dados ainda não apareceram para Border 03/05: confira se time, dia e mapa estão escritos igual nas duas "
        'abas (na Homepage: "5 Fears", 03/05, "Border"; na Dados das Taticas: "Five Fears", 03/05, "Border")')
    assert script.asked == ["ler", "ler_homepage", "gravar_homepage", "ler"]
    # a outra aba não responde: a Homepage vai do mesmo jeito, sem a conferência
    def down():
        raise OficialError("rede", "sem internet")

    script = Script(tactics(book(SSG, FEARS), ("Five Fears", "2027-03-05", "Border", False)))
    s = sending(script, ours(), new=True, dados=down)
    s.send()
    assert (s.error, s.warnings, s.waiting, s.maps[0].dados_bans) == ("", [], [], "")
    assert script.value(FIRST, "map") == "Border"
    # o mapa ainda não está na outra aba (o vídeo desmarcado, pelo botão da Homepage): nada a dizer
    script = Script(tactics(book(SSG, FEARS), ("Shopify", "2027-03-01", "Bank", True)))
    s = sending(script, ours(), dados=tactics_of(script))
    s.send()
    assert (s.error, s.waiting, s.maps[0].dados_bans) == ("", [], "") and script.value(FIRST, "team") == "Five Fears"
    # o mapa que espera a resposta dele não foi gravado: nada a conferir
    script = Script(tactics(book(SSG, played(when="2027-03-05", team="Five Fears")),
                            ("Five Fears", "2027-03-05", "Border", False)))
    s = sending(script, ours(), new=True, dados=tactics_of(script))
    s.send()
    assert s.waiting == [0] and s.maps[0].dados_bans == ""


# ------------------------------------------------------------------ a scrim nova de ponta a ponta (as três abas)

def workbook(*blocks, home=(SSG, FEARS), spare=6):
    """Um Google só com as abas do envio: a "Dados das Taticas" com os títulos de verdade e estes blocos, e a Homepage (a
    "Kill Timings" é o script que cria)."""
    from test_oficial_envio import FakeScript
    from test_oficial_relogio import in_google

    data = in_google(FakeScript(*blocks, spare=spare), clock=False).sheet
    data["abas"].append(book(*home)["abas"][2])
    return Logged(data)


def in_tactics(script, row, title):
    """O que há na "Dados das Taticas" (a de ``workbook``), pelo título da coluna."""
    lines = script.sheet["abas"][1]["linhas"]
    names = [str(c["v"] if isinstance(c, dict) else c) for c in lines[0]]
    cell = lines[row - 1][names.index(title)]
    return cell["v"] if isinstance(cell, dict) else cell


def clock_maps(script) -> set:
    """Os mapas que têm linha na "Kill Timings" (nenhum, se a aba ainda não existe)."""
    tabs = [t["linhas"] for t in script.sheet["abas"] if t["nome"] == "Kill Timings"]
    return {v for r in (tabs[0][1:] if tabs else ()) if (v := r[2]["v"] if isinstance(r[2], dict) else r[2])}


@needs_node
@pytest.mark.parametrize("new", [True, False])
def test_a_new_scrim_goes_to_the_three_tabs_and_twice_writes_nothing(tmp_path, new):
    """A junção das duas metades (revisor), com o script de verdade e as três abas no mesmo Google: o vídeo tem um mapa cujas
    strats ele já digitou (time, dia e mapa batem) e outro que não está na planilha. No meio da aba há um bloco em branco, e
    logo abaixo um reservado de OUTRO time no mesmo dia: nenhum dos dois é usado.

    Marcado: o primeiro completa só o vazio do bloco dele (a bomb diferente é mostrada, a strat fica), o segundo ganha o bloco
    novo depois de tudo, os horários vão, e a Homepage ganha as duas linhas com o time escrito como na Dados e o link do
    segundo 1 para cima. Desmarcado: o segundo espera a pergunta, nada dele é gravado e a Homepage não vai; o "é scrim nova"
    grava a marca na pasta e a Homepage vai. Enviar tudo de novo não grava nada em nenhuma das três abas."""
    from test_oficial import BOMB, block
    from test_oficial_relogio import live

    from r6rounds import scrim_nova
    from r6rounds.oficial import NEW_SCRIM

    typed = {n: {"Side": "Ataque" if n <= 6 else "Defesa", "Bomb": BOMB, "Strat": f"strat {n}"} for n in range(1, 13)}
    typed[3] = {"Side": "Ataque", "Bomb": "(Border) Workshop", "Strat": "Default"}
    script = workbook(block("Shopify", "2027-03-01", "Bank", 1, WLS), block(),
                      block("Five Fears", "2027-02-01", "Kafe", 1, "LLLLLLWWWWWW"),
                      block("Five Fears", "2027-03-05", "Border", 1, rounds=typed), block("Shopify", "2027-03-05", tier=1))
    def others():
        """Os valores das linhas que não são deste vídeo: os blocos de antes e o reservado do outro time."""
        lines = script.sheet["abas"][1]["linhas"]
        return [[c["v"] if isinstance(c, dict) else c for c in lines[i]] for i in (*range(1, 37), *range(49, 61))]

    untouched = others()
    border = live()
    border = replace(border, rounds=(replace(border.rounds[0], url=link(0)), *border.rounds[1:]))    # o round 1 em 0:00
    kafe = live("Kafe", results="LLLLLWWWWWWL")
    kafe = replace(kafe, rounds=tuple(replace(r, url=link(r.round + 20), moments=tuple(
        m._replace(t=m.t + 6000.0, link=m.link and m.link.replace(f"t={int(m.t) - 5}s", f"t={int(m.t) + 5995}s"))
        for m in r.moments)) for r in kafe.rounds))
    folder = tmp_path / "live"
    folder.mkdir()
    scrim_nova.gravar(folder, new)
    items = [E.Item(replace(m, bans=tuple(BANS)), folder, new) for m in (border, kafe)]

    def to_tactics(items):
        s = E.Sending(Oficial(URL, KEY, post=script), items, pause=0, now=lambda: dt.datetime(2027, 3, 6, 21, 30))
        s.send()
        return s

    def to_homepage(items):
        s = E.Sending(Oficial(URL, KEY, homepage=True, post=script), items, tab=E.HOMEPAGE, dados=tactics_of(script), pause=0,
                      now=lambda: dt.datetime(2027, 3, 6, 21, 30))
        s.send()
        return s

    s = to_tactics(items)
    first, second = s.maps
    assert (s.error, s.left, first.kind, first.plan.rows, first.exact) == ("", 0, "existente", (38, 49), True)
    assert [(x.round, x.what, x.sheet, x.program) for x in first.clashes] == [(3, "Bomb", "(Border) Workshop", BOMB)]
    assert "".join(in_tactics(script, r, "W OR L") for r in range(38, 50)) == WLS
    assert [in_tactics(script, r, t) for r, t in ((38, "Strat"), (40, "Strat"), (40, "Bomb"), (49, "Side"))] == [
        "strat 1", "Default", "(Border) Workshop", "Defesa"]
    if not new:                                  # o mapa que não está na planilha espera a resposta, e a Homepage espera com ele
        assert (s.waiting, second.waiting, second.only_fresh, second.filled) == ([1], NEW_SCRIM, True, 0)
        assert in_tactics(script, 62, "Team Name") == "" and s.chained() == [] and clock_maps(script) == {"Border"}
        assert not scrim_nova.ler(folder) and "gravar_homepage" not in script.asked
        s.confirm([1])
    assert (s.error, s.waiting, s.left, second.kind, second.plan.rows) == ("", [], 0, "novo", (62, 73))
    assert [in_tactics(script, 62, t) for t in ("Team Name", "Map")] == ["Five Fears", "Kafe"]
    assert "".join(in_tactics(script, r, "W OR L") for r in range(62, 74)) == "LLLLLWWWWWWL"
    # o bloco em branco do meio e o reservado do outro time ficaram como estavam; os horários dos dois mapas foram
    assert others() == untouched
    assert clock_maps(script) == {"Border", "Kafe"} and scrim_nova.ler(folder) and no_old_script(s)
    chained = s.chained()
    assert [(i.out.map, i.new_scrim) for i in chained] == [("Border", True), ("Kafe", True)]
    assert "gravar_homepage" not in script.asked
    h = to_homepage(chained)
    assert (h.error, h.waiting, h.left) == ("", [], 0) and no_old_script(h)
    assert [(m.kind, m.plan.rows) for m in h.maps] == [("novo", (FIRST + 1,) * 2), ("novo", (FIRST,) * 2)]     # (o último do vídeo em cima)
    assert teams(script)[:-2] == [("Five Fears", "Kafe", BANS[0]), ("Five Fears", "Border", BANS[0])]
    assert script.at(FIRST + 1, "link")["link"] == f"https://www.youtube.com/watch?v={VIDEO}&t=1s"
    assert script.at(FIRST, "link")["link"] == f"https://www.youtube.com/watch?v={VIDEO}&t=6300s"
    assert (script.value(FIRST + 1, "result"), script.value(FIRST, "result")) == ("7x5", "6x6")
    # tudo de novo, do começo (a pasta já tem a marca): nada é gravado em nenhuma das três abas
    done = len(script.asked)
    again = to_tactics([E.Item(i.out, folder, scrim_nova.ler(folder)) for i in items])
    assert (again.error, again.waiting, again.filled, again.left) == ("", [], 0, 0)
    assert [m.plan.rows for m in again.maps] == [(38, 49), (62, 73)]
    home = to_homepage(again.chained())
    assert (home.error, home.waiting, home.filled, len(home.maps)) == ("", [], 0, 2) and len(teams(script)) == 4
    assert not [a for a in script.asked[done:] if a.startswith("gravar")]
