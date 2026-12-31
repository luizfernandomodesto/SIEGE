"""A Homepage em ordem (0.17.67): a linha nova sai do fim da tabela e vai para o lugar dela pela data. O script do Google é o de
verdade, rodado em Node contra a planilha de mentira (``oficial_falso.js``), que ordena, tem linha escondida à mão e deixa outra
pessoa pôr uma linha ou digitar no meio. Tudo aqui é inventado."""

from __future__ import annotations

import copy
import functools
import json

import pytest
from test_homepage import (
    BAN_COLS, BANS, CHECKS, FEARS, FIRST, NAMES, OTHER, SSG, TITLE_ROW, WIDTH, Logged, Script, book, his, later, moved, of, ours,
    played, sending, shape, vod)
from test_oficial_rede import KEY, URL, day, needs_node

from r6rounds import homepage as H
from r6rounds import oficial_envio as E
from r6rounds import oficial_rede
from r6rounds.oficial_rede import Oficial, OficialError

pytestmark = needs_node

ORDER = "ordenar_homepage"


def table(script) -> list:
    """(dia, time, mapa) de cada linha da tabela; o dia como a célula o guarda (inteiro: sem nenhuma marca)."""
    rows = [tuple(script.value(r, k) for k in ("day", "team", "map")) for r in range(FIRST, len(script.home["linhas"]) + 1)]
    while rows and not any(rows[-1]):
        rows.pop()
    return rows


def maps(script) -> list:
    return [x[2] for x in table(script)]


def d(when) -> int:
    return day(when, "mm/dd/yy")["v"]


def old(when, team, name, video=None, second=10, **kw):
    """Uma linha dele."""
    return played(when=when, team=team, name=name, atk="3x3", dfs="4x2", result="7x5", bans=OTHER,
                  url=vod(second, video) if video else "", **kw)


def request(script, order=None) -> dict:
    """O pedido de ordenar: do dia mais novo para o mais antigo, ou ``order`` (os números das linhas, a partir de 0)."""
    home = H.Home.from_reply(script.ask(acao="ler_homepage"))
    lines = [[home.get(x.start, k) for k in ("day", "team", "map")] for x in home.blocks]
    if order is None:
        order = sorted(range(len(lines)), key=lambda n: lines[n][0], reverse=True)
    return {"acao": ORDER, "ordem": [FIRST + n for n in order], "linhas": lines}


def clean(script) -> bool:
    """Nenhum DAY tem segundos (a marca do script)."""
    return all(float(x[0]).is_integer() for x in table(script) if x[0] != "")


# --------------------------------------------------------------------------
# O lugar de cada linha
# --------------------------------------------------------------------------

@functools.cache
def header() -> list:
    return Script(book()).ask(acao="ler_homepage")["cabecalho"]


def home_of(*rows, timed=(), locked=(), first=FIRST) -> H.Home:
    """A tabela direto do que o script responderia: (dia, time, mapa, link)."""
    head = header()
    lines = []
    for when, team, name, url in rows:
        cells = [""] * WIDTH
        for key, value in (("day", when), ("team", team), ("map", name), ("link", url), ("result", "7x5")):
            cells[NAMES[key] - 1] = value
        lines.append(cells)
    return H.Home.from_reply({"ok": True, "versao": 6, "cabecalho": head, "primeira": first, "linhas": lines, "com_hora": list(timed),
                              "formulas": [[r, NAMES["day"]] for r in locked], "maximo": 200})


V, W = "videovideo1", "videovideo2"


@pytest.mark.parametrize("new, where", [
    (("2027-03-20", "X", "Labs", ""), 0),                                  # o dia mais novo: em cima de tudo
    (("2027-03-10", "Five Fears", "Labs", vod(9000, V)), 0),               # o último mapa do vídeo: em cima dos outros dele
    (("2027-03-10", "Five Fears", "Labs", vod(4000, V)), 1),               # o do meio
    (("2027-03-10", "Five Fears", "Labs", vod(5, V)), 2),                  # o primeiro
    (("2027-03-10", "SHOPIFY", "Labs", vod(5, W)), 2),                     # outro vídeo: em cima do mesmo time no dia
    (("2027-03-10", "Aurora", "Labs", ""), 0),                             # outro time: em cima do dia
    (("2027-03-08", "Shopify", "Labs", ""), 3),                            # dia que não há: antes do primeiro mais antigo
    (("2027-01-01", "Shopify", "Labs", ""), 5),                            # mais antigo que todos: já está no lugar
    (("2027-03-05", "Five Fears", "Labs", vod(9000, V)), 3),               # (o mesmo vídeo em outro dia não conta)
])
def test_the_place_of_a_new_line(new, where):
    rows = [("2027-03-10", "Five Fears", "Border", vod(7000, V)), ("2027-03-10", "Five Fears", "Bank", vod(300, V)),
            ("2027-03-10", "Shopify", "Kafe", ""), ("2027-03-05", "Shopify", "Lair", ""), ("2027-02-01", "Shopify", "Villa", "")]
    home = home_of(*rows, new)
    order, why = H.order(home, (), {FIRST + 5})
    assert why == "" and order.index(FIRST + 5) == where
    assert [n for n in order if n != FIRST + 5] == [FIRST + n for n in range(5)]        # as dele, na ordem em que estavam


def test_only_the_lines_of_the_program_move():
    rows = [("2027-03-10", "A", "Border", ""), ("2027-03-01", "A", "Bank", ""), ("2027-03-12", "B", "Kafe", ""),
            ("2027-03-11", "B", "Lair", "")]
    home, stay = home_of(*rows), [FIRST + n for n in range(4)]
    assert H.order(home) == (stay, "")                                                 # nada novo: nem olha a ordem dele
    assert H.order(home, (), {FIRST + 2, FIRST + 3}) == ([FIRST + 2, FIRST + 3, FIRST, FIRST + 1], "")
    # a última linha é dele: a nova, em cima dela, não sai do lugar
    order, why = H.order(home, (), {FIRST + 2})
    assert order == stay and why == f"há linhas suas embaixo da linha {FIRST + 2}"
    # a linha dele fora de ordem no meio da tabela
    order, why = H.order(home, (), {FIRST + 3})
    assert order == stay and f"(veja a linha {FIRST + 2})" in why and "Ordene pelo DAY" in why
    # as de um envio de antes: a que ficou no fim vai, a que já está em ordem fica onde ele a deixou
    assert H.order(home, {FIRST + 2, FIRST + 3})[0] == [FIRST + 2, FIRST + 3, FIRST, FIRST + 1]
    same_day = home_of(("2027-03-10", "A", "Border", ""), ("2027-03-10", "B", "Bank", ""), ("2027-03-10", "A", "Kafe", ""))
    assert H.order(same_day, {FIRST + 2}) == (stay[:3], "")
    assert H.order(same_day, {FIRST + 2}, {FIRST + 2})[0] == [FIRST + 2, FIRST, FIRST + 1]


def test_what_keeps_the_lines_at_the_end():
    rows = [("2027-03-10", "A", "Border", ""), ("2027-03-01", "A", "Bank", ""), ("2027-03-05", "B", "Kafe", "")]
    new = {FIRST + 2}
    assert H.order(home_of(*rows, timed=[FIRST + 1]), (), new)[1] == f"o DAY da linha {FIRST + 1} tem uma hora junto com a data"
    assert H.order(home_of(*rows, timed=[FIRST]), (), new)[1] == ""                    # (essa linha não sai do lugar)
    assert H.order(home_of(*rows, locked=[FIRST + 1]), (), new)[1] == f"o DAY da linha {FIRST + 1} vem de uma fórmula"
    rows[0] = ("", "A", "Border", "")
    assert H.order(home_of(*rows), (), new) == ([FIRST, FIRST + 1, FIRST + 2], f"a linha {FIRST} está sem o dia")


def test_the_lines_of_a_send_before():
    home = home_of(("2027-03-10", "Five Fears", "Border", vod(300, V)), ("2027-03-10", "Five Fears", "Bank", vod(9000, V)))

    def sent(name, second, when="2027-03-10", before=""):
        cells = {"DAY": when, "TEAM": "five fears", "MAP": name, "VOD LINK": vod(second, V)}
        return [{"quando": "a", "linha": "9", "coluna": c, "antes": before, "depois": v} for c, v in cells.items()]

    assert H.sent_before(home, sent("Border", 300)) == {FIRST}
    assert H.sent_before(home, sent("Border", 301)) == set()                          # ele trocou o link: a linha é dele
    assert H.sent_before(home, sent("Border", 300, when="2027-03-09")) == set()
    assert H.sent_before(home, sent("Border", 300)[1:]) == set()                      # (não pôs o dia: a linha já existia)
    assert H.sent_before(home, sent("Border", 300, before="x")) == set() == H.sent_before(home, [])


# --------------------------------------------------------------------------
# O envio inteiro, com o script de verdade
# --------------------------------------------------------------------------

def test_the_new_lines_go_to_their_places_with_everything_and_nothing_else_moves(tmp_path):
    icons = [["", "", ""], ["grim", {"v": "", "f": "=IMAGEM(1)"}, "x"], ["iq", {"v": "", "f": "=IMAGEM(2)"}, ""]]
    lines = [old("2027-03-20", "Shopify", "Lair", V), old("2027-03-05", "Shopify", "Villa", W), SSG, FEARS]
    data = book(*lines)
    for n in range(3):                                       # as listas dos ícones, ao lado, e uma coisa na coluna A de cima
        data["abas"][2]["linhas"][FIRST - 1 + n][51:54] = icons[n]
    data["abas"][2]["linhas"][0][0] = "painel"
    data["abas"][2]["linhas"][FIRST][BAN_COLS[0] - 1]["fundo"] = "amarelo"             # um formato só desta linha
    script = Logged(data)
    before, rule = shape(script), copy.deepcopy(script.home["filtro"])
    s = sending(script, ours(), later(ours("Labs", bans=OTHER)), folder=tmp_path)
    s.send()
    assert (s.error, s.warnings, s.waiting, s.left) == ("", [], [], 0)
    assert table(script) == [(d("2027-03-20"), "Shopify", "Lair"), (d("2027-03-05"), "Five Fears", "Labs"),
                             (d("2027-03-05"), "Five Fears", "Border"), (d("2027-03-05"), "Shopify", "Villa"),
                             (d("2027-03-01"), "Shopify", "Bank"), (d("2027-02-01"), "Five Fears", "Kafe")]
    assert [m.plan.rows[0] for m in s.maps] == [FIRST + 2, FIRST + 1] and all(m.in_order for m in s.maps)
    assert script.asked == ["ler_homepage", "gravar_homepage", ORDER, "ler_homepage"]
    now = shape(script)
    # a de cima, o que está fora da tabela e o resto da aba: iguais; as dele, inteiras, com a fórmula da linha nova
    assert now[:FIRST] == before[:FIRST] and now[FIRST + 5:] == before[FIRST + 5:]
    assert [x[50:] for x in now] == [x[50:] for x in before] and [x[0] for x in now] == [x[0] for x in before]
    for was, at in ((FIRST + 1, FIRST + 3), (FIRST + 2, FIRST + 4), (FIRST + 3, FIRST + 5)):
        assert moved(now[at - 1][:50], at, was) == before[was - 1][:50]
    assert script.at(FIRST + 3, "ban:0")["fundo"] == "amarelo" and not script.at(FIRST + 1, "ban:0").get("fundo")
    assert all(script.at(r, c)["regra"] == {"tipo": "CHECKBOX"} for r in range(FIRST, FIRST + 6) for c in CHECKS)
    assert script.at(FIRST + 1, "day")["n"] == "mm/dd/yy" and script.at(FIRST + 1, "link")["link"] == ours().rounds[0].url.replace(
        "t=300s", "t=3900s")
    assert script.home["filtro"] == {**rule, "nl": rule["nl"] + 2}                     # o filtro, igual, e com as linhas novas
    # de novo: nada a gravar, nada a ordenar
    again = sending(script, ours(), later(ours("Labs", bans=OTHER)), folder=tmp_path)
    again.send()
    assert (again.error, again.warnings, again.filled) == ("", [], 0) and script.asked[4:] == ["ler_homepage"]
    assert shape(script) == now


def test_a_line_already_in_its_place_sorts_nothing():
    script = Logged(book(old("2027-03-20", "Shopify", "Lair")))
    s = sending(script, ours(team="SHOPIFY"))
    s.send()
    assert (s.error, s.warnings) == ("", []) and s.maps[0].in_order and ORDER not in script.asked


def test_the_code_before_says_what_to_do_and_the_next_send_puts_in_order(tmp_path):
    """Com o código de antes, as linhas ficam no fim e a janela diz como trocar. Trocou: enviar de novo as leva para o lugar."""
    script = Logged(book(SSG, FEARS))
    code = script.code
    script.code = code.replace("const VERSAO = 6;", "const VERSAO = 5;").replace(f"pedido.acao === '{ORDER}'", "false")
    s = sending(script, ours(), later(ours("Labs")), folder=tmp_path)
    s.send()
    assert not s.error and s.warnings == [oficial_rede.UPDATE_ORDER] and maps(script) == ["Bank", "Kafe", "Border", "Labs"]
    assert not any(m.in_order for m in s.maps) and ORDER not in script.asked
    assert "Ligação com a planilha" in s.warnings[0] and "http" not in s.warnings[0]
    script.code = code
    # (outra live da mesma pasta de cima: as linhas de antes são achadas pelo enviado_homepage.csv dela)
    s = sending(script, of(ours("Lair", date="2027-03-20"), "videodia020"), folder=tmp_path)
    s.send()
    assert (s.error, s.warnings) == ("", []) and maps(script) == ["Lair", "Labs", "Border", "Bank", "Kafe"]
    assert s.filled == 19 and s.maps[0].in_order


def test_the_same_send_again_with_the_new_code_only_sorts(tmp_path):
    script = Logged(book(SSG, FEARS))
    code = script.code
    script.code = code.replace("const VERSAO = 6;", "const VERSAO = 5;")
    sending(script, ours(), folder=tmp_path).send()
    script.code = code
    s = sending(script, ours(), folder=tmp_path)
    s.send()
    assert (s.error, s.warnings, s.filled) == ("", [], 0) and maps(script) == ["Border", "Bank", "Kafe"]


def test_choosing_the_maps_reads_first_and_sorts_only_after_the_yes(tmp_path):
    script = Logged(book(SSG, FEARS))
    s = sending(script, ours(), later(ours("Labs")), folder=tmp_path, choose=True)
    s.send()
    assert script.asked == ["ler_homepage"] and s.waiting == [0, 1]
    s.confirm([1])
    assert maps(script) == ["Labs", "Bank", "Kafe"] and s.waiting == [0]
    s.confirm([0])
    assert maps(script) == ["Labs", "Border", "Bank", "Kafe"] and [m.plan.rows[0] for m in s.maps] == [FIRST + 1, FIRST]


# --------------------------------------------------------------------------
# Na dúvida, fica no fim, com um aviso
# --------------------------------------------------------------------------

def beside(col, value="obs", row=FIRST):
    def change(home):
        home["linhas"][row - 1][col - 1] = value
    return change


def cell(name, **kw):
    def change(home):
        home["linhas"][FIRST - 1][NAMES[name] - 1] = {**home["linhas"][FIRST - 1][NAMES[name] - 1], **kw}
    return change


@pytest.mark.parametrize("change, said", [
    (cell("day", v=""), "está sem o dia"), (cell("day", v="amanhã"), "está sem o dia"),
    (cell("day", v=46447 + 0.5), "tem uma hora junto com a data"),
    (cell("day", f="=B8"), "vem de uma fórmula"),
    (beside(1), f"ao lado da tabela, na célula A{FIRST}"), (beside(51), f"ao lado da tabela, na célula AY{FIRST}"),
    (beside(57), f"ao lado da tabela, na célula BE{FIRST}"),
    (lambda home: home.update(escondidas_a_mao=[FIRST + 1]), f"a linha {FIRST + 1} está escondida"),
    (lambda home: home.update(mescladas=[[FIRST, 3, 1, 2]]), "células mescladas"),
    (beside(NAMES["check"] + 1, {"v": 1, "f": "=H8"}), "usa outra linha da planilha"),
    (beside(NAMES["check"] + 1, {"v": 1, "f": "=ARRAYFORMULA(H7:H)"}), "enche a coluna"),
])
def test_in_doubt_the_new_line_stays_at_the_end(change, said):
    data = book(SSG, FEARS)
    change(data["abas"][2])
    script = Logged(data)
    s = sending(script, ours())
    s.send()
    assert not s.error and s.filled == 19 and [x[2] for x in table(script)] == ["Bank", "Kafe", "Border"]
    assert len(s.warnings) == 1 and "ficaram no fim da tabela: " in s.warnings[0] and said in s.warnings[0]
    assert not s.maps[0].in_order and script.home["filtro"]["criterios"] == {"4": "só os 2"} and script.home["filtro"]["nl"] == 4
    assert "copyTo" not in script.order and "sort" not in script.order


def test_what_does_not_get_in_the_way():
    """Fora do trecho que muda, e o que não é de linha nenhuma, não impede a ordenação."""
    data = book(old("2027-03-20", "Shopify", "Lair"), SSG, FEARS)
    home = data["abas"][2]
    home["linhas"][FIRST - 1][0] = "obs"                      # ao lado de uma linha que não sai do lugar
    home["linhas"][FIRST][NAMES["check"] + 1] = {"v": 1, "f": f'=IF(H{FIRST + 1}="","",X$2&$X$2&" Z9")'}    # (a própria linha, e presas)
    home["linhas"][FIRST][53] = "lista"                       # embaixo do título de uma lista
    script = Script(data)
    s = sending(script, ours())
    s.send()
    assert (s.error, s.warnings) == ("", []) and maps(script) == ["Lair", "Border", "Bank", "Kafe"]
    assert script.at(FIRST + 2, NAMES["check"] + 2)["f"] == f'=IF(H{FIRST + 2}="","",X$2&$X$2&" Z9")'
    assert script.value(FIRST + 1, 54) == "lista"


def test_a_filter_that_hides_lines_does_not_stop_the_sort():
    script = Script(book(SSG, FEARS))
    script.home["escondidas"] = [FIRST]
    s = sending(script, ours())
    s.send()
    assert not s.error and maps(script) == ["Border", "Bank", "Kafe"] and script.home["filtro"]["criterios"] == {"4": "só os 2"}


# --------------------------------------------------------------------------
# O script: tudo ou nada
# --------------------------------------------------------------------------

LINES = (old("2027-03-20", "Shopify", "Lair", V), old("2027-03-10", "Shopify", "Villa", W), SSG, FEARS,
         his(url=vod(300, "videonovo01")))


def run(faults=None, blank=3, order=None, lines=LINES):
    """Ordena com uma falha no meio. Devolve (o script, a resposta, as chamadas dele)."""
    script = Script(book(*lines, blank=blank))
    body = request(script, order)
    script.faults = faults or {}
    reply = script.ask(**body)
    script.faults = {}
    return script, reply


WANTED = ["Lair", "Villa", "Border", "Bank", "Kafe"]
BEFORE = ["Lair", "Villa", "Bank", "Kafe", "Border"]
DAYS = {"Lair": d("2027-03-20"), "Villa": d("2027-03-10"), "Bank": d("2027-03-01"), "Kafe": d("2027-02-01"),
        "Border": d("2027-03-05")}


def test_sort_only_touches_the_part_that_changes():
    script, reply = run()
    assert reply == {"ok": True, "ordenadas": 3, "aviso": ""} and maps(script) == WANTED and clean(script)
    assert {x[1] for x in script.touched} <= set(range(2, 51)) and script.order.count("sort") == 1
    # o mesmo pedido em ordem: nada
    body = request(script)
    assert script.ask(**body) == {"ok": True, "ordenadas": 0, "aviso": ""} and not script.touched and "sort" not in script.order


@pytest.mark.parametrize("change", [
    lambda b: b.update(ordem=b["ordem"][:-1]), lambda b: b.update(ordem=[FIRST] * 5), lambda b: b.update(ordem=[1, 2, 3, 4, 5]),
    lambda b: b.update(linhas="x"), lambda b: b.pop("ordem"), lambda b: b.update(ordem=[FIRST + 3, *b["ordem"][:3], FIRST + 4]),
    lambda b: b["linhas"][1].__setitem__(1, "Outro"), lambda b: b["linhas"][1].__setitem__(0, "2027-03-11"),
    lambda b: (b["linhas"].pop(), b.update(ordem=[FIRST + 1, FIRST, FIRST + 2, FIRST + 3]))])
def test_a_wrong_request_changes_nothing(change):
    script = Script(book(*LINES))
    body, before = request(script), shape(script)
    change(body)
    reply = script.ask(**body)
    assert not reply["ok"] and reply["erro"] in ("valor", "mudou") and not script.touched and shape(script) == before
    assert script.home["filtro"]["nl"] == 6


def test_a_sort_that_goes_wrong_comes_back_as_it_was():
    script, reply = run({"sort": "errada"})
    assert not reply["ok"] and reply["desfeito"] and "voltou a ficar como estava" in reply["mensagem"]
    fresh = Script(book(*LINES))
    fresh.ask(acao="ler_homepage")
    assert maps(script) == BEFORE and shape(script) == shape(fresh) and script.home["filtro"] == fresh.home["filtro"]
    # a resposta da ordenação se perdeu, mas ela foi feita: está certo
    script, reply = run({"sort": "sem resposta"})
    assert reply["ok"] and maps(script) == WANTED and clean(script)


def test_many_lines():
    """Mais de 60 linhas (a marca nunca é um minuto cheio) e a volta para uma ordem que não é a dos dias."""
    lines = [old(f"2027-01-{31 - n // 5:02d}", "Shopify", "Bank", second=n, video=V) for n in range(130)]
    lines += [old("2027-02-0" + str(n), "Shopify", "Kafe", second=n, video=W) for n in range(1, 4)]
    script, reply = run(lines=lines)
    assert reply["ok"] and maps(script)[:4] == ["Kafe"] * 3 + ["Bank"] and clean(script)
    seconds = [int(script.at(FIRST + n, "link")["link"].split("t=")[1]) for n in range(133)]
    assert seconds == [3, 2, 1, *range(130)]
    script, reply = run({"sort": "errada"}, lines=lines)
    fresh = Script(book(*lines))
    fresh.ask(acao="ler_homepage")
    assert reply["desfeito"] and shape(script) == shape(fresh)


# --------------------------------------------------------------------------
# O Google cai no meio, ou outra pessoa mexe
# --------------------------------------------------------------------------

def whole(script) -> bool:
    """Cada scrim antiga continua com o dia dela, com as marcas ou não."""
    return sorted(int(x[0]) for x in table(script)) == sorted(DAYS.values()) and all(int(x[0]) == DAYS[x[2]] for x in table(script))


def calls() -> list[str]:
    return run()[0].order


@pytest.mark.parametrize("long", [1, 4, 9999])
def test_google_going_down_at_any_moment(long):
    """Em qualquer chamada, por um instante ou até o fim: nenhuma linha se perde nem troca de dia. O que ficou pela metade é
    dito, e o próximo envio arruma."""
    ups = 0
    for n in range(1, len(calls()) + 1, 1 if long == 4 else 2):
        script, reply = run({"queda": {"chamada": n, "seguidas": long}})
        assert whole(script) and sorted(maps(script)) == sorted(BEFORE), n
        if reply["ok"]:
            assert maps(script) == WANTED and clean(script), n
            continue
        if not clean(script):
            assert reply["desfeito"] is False and "segundos a mais" in reply["mensagem"], n
        halfway = script.ask(acao="ler_homepage")["metade"]
        assert bool(halfway) == (not clean(script)), n
        ups += 1
        if ups % 4 and clean(script):                        # (o conserto inteiro, em parte das vezes)
            continue
        s = sending(script, later(ours("Oregon", team="SHOPIFY", date="2027-03-20"), by=9000), choose=True)
        s.send()                                             # só ler já arruma os dias
        assert not s.error and clean(script) and whole(script), (n, s.error)
        if halfway and not script.home["filtro"]:
            assert any("Criar um filtro" in w for w in s.warnings), n
        assert script.ask(**request(script))["ok"] and maps(script) == WANTED and whole(script), n
    assert ups > 5


def test_google_going_down_while_it_goes_back():
    """A ordenação saiu errada e, na volta, o Google cai de vez: os dias continuam certos e o próximo envio arruma."""
    order = run({"sort": "errada"})[0].order
    halves = 0
    for n in range(order.index("sort") + 2, len(order), 3):
        script, reply = run({"sort": "errada", "queda": {"chamada": n, "seguidas": 9999}})
        assert sorted(maps(script)) == sorted(BEFORE) and not reply["ok"], n
        halfway = script.ask(acao="ler_homepage")["metade"]
        halves += bool(halfway)
        script.ask(acao=ORDER, limpar=True)
        assert clean(script) and whole(script) and bool(halfway) <= (reply["desfeito"] is False), (n, table(script), reply)
        assert script.ask(**request(script))["ok"] and maps(script) == WANTED, n
    assert halves > 3


def test_someone_adds_a_line_at_any_moment():
    """Entra uma linha dele no meio da tabela antes de cada chamada: nenhuma scrim troca de dia, a dele fica como ele a
    escreveu e nenhuma marca sobra."""
    new = {NAMES["day"]: day("2027-03-07", "mm/dd/yy"), NAMES["team"]: "Nova", NAMES["map"]: "Oregon"}
    seen = set()
    total = len(calls())
    for at in (FIRST, FIRST + 3):
        for n in range(3, total, 2 if at == FIRST else 1):
            script, reply = run({"mexe": {"antes_da": n, "aba": 2, "insere": at, "celulas": {str(c): v for c, v in new.items()}}})
            rows = table(script)
            assert len(rows) == 6 and clean(script), (at, n, rows)
            assert all(x[0] == DAYS[x[2]] for x in rows if x[2] != "Oregon"), (at, n, rows, reply)
            mine = next(x for x in rows if x[2] == "Oregon")
            assert mine[0] == d("2027-03-07") or mine[0] == "" and "confira o dia da linha" in str(reply), (at, n, mine, reply)
            assert script.home["filtro"], (at, n)
            assert reply["ok"] or reply["erro"] in ("mudou", "interno", "valor"), reply
            seen.add(reply.get("erro", "ok"))
    assert "mudou" in seen


def test_someone_deletes_a_line_at_any_moment():
    """Ele apaga uma linha no meio: as que ficaram continuam com o dia delas."""
    for n in range(3, len(calls()), 2):
        script, reply = run({"mexe": {"antes_da": n, "aba": 2, "apaga": FIRST + 1}})
        rows = table(script)
        assert clean(script) and sorted(x[2] for x in rows) in (["Bank", "Border", "Kafe", "Lair"], sorted(BEFORE)), (n, rows, reply)
        assert all(x[0] == DAYS[x[2]] for x in rows), (n, rows, reply)


def test_someone_changes_a_day_or_a_cell_at_any_moment():
    """O dia que ele troca no meio fica como ele deixou, ou o script diz que alguém mexeu; as outras linhas não mudam."""
    total = len(calls())
    other = d("2027-01-15")
    for n in range(3, total):
        script, reply = run({"edicao": {"antes_da": n, "aba": 2, "l": FIRST + 3, "c": NAMES["day"], "v": other}})
        rows = table(script)
        assert clean(script) and len(rows) == 5 and sorted(x[2] for x in rows) == sorted(BEFORE), n
        changed = [x for x in rows if x[0] != DAYS[x[2]]]
        assert len(changed) <= 1 and all(x[0] == other for x in changed), (n, rows, reply)
    for n in range(3, total, 2):                              # outra célula: o que ele digitou fica, uma vez só
        script, reply = run({"edicao": {"antes_da": n, "aba": 2, "l": FIRST + 3, "c": NAMES["tier"], "v": "A"}})
        assert whole(script) and clean(script) and [x[2] for x in table(script)] in (WANTED, BEFORE), (n, reply)
        assert [script.value(FIRST + i, "tier") for i in range(5)].count("A") == 1, n


def test_a_send_tries_again_when_someone_was_typing():
    """O envio relê e pede de novo: a linha que outra pessoa pôs no meio entra na conta."""
    script = Logged(book(SSG, FEARS))
    ask = Script.__call__
    done = []

    def typing(url, body, timeout):
        if json.loads(body)["acao"] == ORDER and not done:
            done.append(1)
            row = FIRST + 2                                  # (ele trocou o time da linha entre a leitura e o pedido)
            script.home["linhas"][row - 2][NAMES["team"] - 1]["v"] = "Aurora"
        return ask(script, url, body, timeout)

    s = sending(script, ours())
    s.client._post = typing
    s.send()
    assert (s.error, s.warnings) == ("", []) and [x[1] for x in table(script)] == ["Five Fears", "Shopify", "Aurora"]


@pytest.mark.parametrize("fail", ["antes", "depois"])
def test_the_reply_of_the_sort_is_lost(fail):
    script = Logged(book(SSG, FEARS))
    ask, times = Script.__call__, []

    def lost(url, body, timeout):
        if json.loads(body)["acao"] != ORDER:
            return ask(script, url, body, timeout)
        times.append(timeout)
        if len(times) == 1:
            if fail == "depois":
                ask(script, url, body, timeout)
            raise TimeoutError("demorou")
        return ask(script, url, body, timeout)

    s = sending(script, ours())
    s.client._post = lost
    s.send()
    assert (s.error, s.warnings) == ("", []) and maps(script) == ["Border", "Bank", "Kafe"] and s.maps[0].in_order
    assert len(times) == (1 if fail == "depois" else 2) and times[0] == oficial_rede.SORT_TIMEOUT_S


def test_a_sort_that_never_works_is_only_a_warning():
    script = Logged(book(SSG, FEARS))
    script.home["linhas"][FIRST - 1][NAMES["tier"] - 1] = {"v": "", "protegida": True}
    s = sending(script, ours())
    s.send()
    assert not s.error and s.filled == 19 and maps(script) == ["Bank", "Kafe", "Border"] and clean(script)
    assert len(s.warnings) == 1 and "ficaram no fim da tabela" in s.warnings[0] and script.home["filtro"]


def test_the_client_sorts_and_cleans():
    script = Logged(book(*LINES))
    client = Oficial(URL, KEY, homepage=True, post=script)
    body = request(script)
    assert client.sort(body["ordem"], body["linhas"]) == 3 and maps(script) == WANTED
    client.clean_days()                                      # sem nada pela metade, não toca em nada
    assert not script.touched and client.notice == ""
    script.code = script.code.replace(f"pedido.acao === '{ORDER}'", "false")
    with pytest.raises(OficialError) as err:
        client.sort(body["ordem"], body["linhas"])
    assert str(err.value) == oficial_rede.UPDATE_ORDER


def test_a_time_he_typed_is_never_cleaned():
    """Só os segundos do script saem: a hora que ele pôs no DAY fica, e é dita na leitura."""
    data = book(*LINES)
    data["abas"][2]["linhas"][FIRST - 1][NAMES["day"] - 1]["v"] = DAYS["Lair"] + 21 / 24
    data["abas"][2]["linhas"][FIRST][NAMES["day"] - 1]["v"] = DAYS["Villa"] + 5 * 60 / 86400
    data["abas"][2]["linhas"][FIRST + 1][NAMES["day"] - 1]["v"] = DAYS["Bank"] + 61 / 86400
    script = Script(data)
    reply = script.ask(acao="ler_homepage")
    assert (reply["com_hora"], reply["metade"]) == ([FIRST, FIRST + 1], [FIRST + 2])
    assert reply["linhas"][0][NAMES["day"] - 1] == "2027-03-20"
    assert script.ask(acao=ORDER, limpar=True)["ok"]
    assert [x[0] for x in table(script)[:3]] == [DAYS["Lair"] + 21 / 24, DAYS["Villa"] + 5 * 60 / 86400, DAYS["Bank"]]


def test_homepage_has_no_other_tab_touched():
    script = Script(book(SSG, FEARS))
    other = copy.deepcopy(script.sheet["abas"][:2])
    s = sending(script, ours())
    s.send()
    assert not s.error and s.tab is E.HOMEPAGE and script.at(TITLE_ROW, "day")["v"] == "DAY "
    assert [[[(c["v"] if isinstance(c, dict) else c) for c in r] for r in t["linhas"]] for t in script.sheet["abas"][:2]] == [
        [[(c["v"] if isinstance(c, dict) else c) for c in r] for r in t["linhas"]] for t in other]
    assert [script.value(FIRST, f"ban:{i}") for i in range(12)] == list(BANS)


# --------------------------------------------------------------------------
# A gravação: gente mexendo e script cortado no meio (0.17.67)
# --------------------------------------------------------------------------

class OnlyIn(Script):
    """As ``faults`` só valem na primeira vez do pedido ``action``; ``orders``: as chamadas dele em cada vez."""

    def __init__(self, *args, action="gravar_homepage", faults=None, **kw):
        super().__init__(*args, **kw)
        self.action, self.planned, self.orders = action, faults or {}, []

    def __call__(self, url, body, timeout):
        mine = json.loads(body)["acao"] == self.action
        self.faults = self.planned if mine and not self.orders else {}
        reply = super().__call__(url, body, timeout)
        self.orders += [self.order] if mine else []
        return reply


def rows_of(tab) -> list:
    """O que se vê em cada linha, sem a ordem nem as fórmulas."""
    return sorted(str([(c["v"], c.get("link")) if isinstance(c, dict) else (c, None) for c in row
                       if not (isinstance(c, dict) and c.get("f"))]) for row in tab["linhas"])


def test_a_line_he_adds_while_the_script_writes_is_never_written_over():
    """Ele põe uma linha na Homepage antes de cada chamada da gravação: nenhuma célula dele muda de valor (nem o texto "3" vira
    número), a linha nova entra inteira, uma vez só, e o filtro vai até a última."""
    def ssg(row):
        cells = SSG(row)
        cells[NAMES["tier"] - 1] = "3"
        return cells

    first = OnlyIn(book(ssg, FEARS))
    sending(first, ours()).send()
    total, wanted = len(first.orders[0]), None
    lobos = {NAMES["day"]: day("2027-03-06", "mm/dd/yy"), NAMES["team"]: "Lobos", NAMES["map"]: "Labs"}
    moved_on = 0
    for n in range(3, total, 5):
        script = OnlyIn(book(ssg, FEARS), faults={"mexe": {"antes_da": n, "aba": 2, "insere": FIRST,
                                                           "celulas": {str(c): v for c, v in lobos.items()}}})
        s = sending(script, ours())
        s.send()
        assert not s.error and maps(script) == ["Labs", "Border", "Bank", "Kafe"], (n, s.error, maps(script))
        moved_on += len(script.orders) > 1
        wanted = wanted or rows_of(script.home)
        assert rows_of(script.home) == wanted, n
        f = script.home["filtro"]
        assert f["l"] + f["nl"] - 1 >= FIRST + 3, (n, f)
    assert moved_on > 3


def killed(at, **kw):
    """O Google corta o script antes da chamada ``at`` da gravação de uma linha nova, a mais antiga de todas."""
    script = OnlyIn(book(SSG, FEARS), faults={"morre": at}, **kw)
    s = sending(script, ours(date="2027-01-15"))
    s.send()
    return script, s


def filter_end(script) -> int:
    f = script.home["filtro"]
    return f["l"] + f["nl"] - 1


def test_the_filter_that_stopped_short_is_stretched():
    """O Google parou depois de pôr a linha e antes de esticar o filtro: o mesmo envio estica; se ele também parou aí, o seguinte."""
    done = OnlyIn(book(SSG, FEARS))
    sending(done, ours(date="2027-01-15")).send()
    assert maps(done) == ["Bank", "Kafe", "Border"] and filter_end(done) == FIRST + 2
    at = done.orders[0].index("removeFilter") + 1
    script, s = killed(at)
    assert (s.error, s.warnings, filter_end(script)) == ("", [], FIRST + 2) and maps(script) == ["Bank", "Kafe", "Border"]
    script.home["filtro"]["nl"] -= 1                          # (como ficaria se o programa tivesse fechado ali)
    s = sending(script, ours(date="2027-01-15"))
    s.propose()
    assert s.preview and s.unordered and filter_end(script) == FIRST + 1      # (a prévia só olha)
    s.record()
    assert (s.error, s.warnings) == ("", []) and filter_end(script) == FIRST + 2
    s = sending(script, ours(date="2027-01-15"))
    s.propose()
    assert not s.preview


def test_lines_that_are_not_ours_are_not_put_in_the_filter():
    """O filtro dele acaba antes de uma linha dele: não é coisa do programa, que não mexe nem fala."""
    script = Script(book(SSG, FEARS))
    script.home["filtro"]["nl"] -= 1
    s = sending(script, ours())
    s.send()
    assert not s.error and filter_end(script) < FIRST + 2


def test_the_filter_that_vanished_comes_back():
    """O Google parou com o filtro fora: o programa cria de novo e diz qual escolha ele tem que refazer."""
    data = book(SSG, FEARS)
    data["abas"][2]["filtro"]["criterios"] = {str(NAMES["map"]): {"ocultos": ["Outro"]}}
    done = OnlyIn(copy.deepcopy(data))
    sending(done, ours(date="2027-01-15")).send()
    at = done.orders[0].index("removeFilter") + 2
    script = OnlyIn(data, faults={"morre": at})
    s = sending(script, ours(date="2027-01-15"))
    s.send()
    assert not s.error and script.home["filtro"] and filter_end(script) == FIRST + 2
    [said] = s.warnings
    assert "o programa criou de novo; falta a escolha da coluna MAP: escolha de novo" in said
