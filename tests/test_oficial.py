"""Enviar para a oficial: o plano (o que preencher, o que está sobrepondo e o que perguntar).

A planilha destes testes é inventada, no formato da resposta "ler" do script: nada dela existe."""

import dataclasses
import itertools

import pytest
from test_answers import _maps

from r6rounds import killfeed as KF
from r6rounds import oficial as O
from r6rounds.job import JobResult
from r6rounds.report import write_sheet
from r6rounds.video import VideoSource

HEADER = ["Team Name", "HIGHLIGHT", "Round URL", "Round \nNumber", "Ban 1 Nosso", "Ban 1 Inimigo", "Tier", "Map",
          "Bomb", "Side", "Strat", "W OR L", "Date", "OPK OR \nOPD", "Nome", ""]
for _who in O.PLAYERS:
    HEADER += [f"{_who}\nKills", f"{_who}\nDied", f"{_who}\n{'Objetive' if _who in ('Atom', 'GMZ') else 'Objetivo'}"]
HEADER += ["", "Atom\nOP", "Gomez\nOP", "Hot\nOP", "Spi\nOP", "Kas\nOP", "Atom\n1vX"]
COL = {title: i for i, title in enumerate(HEADER)}
OPS = ("Atom OP", "Gomez OP", "Hot OP", "Spi OP", "Kas OP")       # o personagem de cada jogador, na ordem de PLAYERS
FIVE = dict(zip(O.PLAYERS, ("mir", "aza", "smo", "sol", "sent")))
VIDEO = "abcdefghijk"
WLS = "WLWWLLWLWLWW"
BOMB = "(Border) Armory"


def link(n, video=VIDEO, slip=0):
    return f"https://www.youtube.com/watch?v={video}&t={300 * n + slip}s"


def line(n, **values):
    """Uma linha da aba: só o Round Number e as caixinhas desmarcadas, mais ``values`` ({título sem \\n: valor})."""
    row = ["" if not t.endswith(("Died", "Objetive", "Objetivo")) else False for t in HEADER]
    row[COL["Round \nNumber"]] = n
    for name, value in values.items():
        row[next(i for i, t in enumerate(HEADER) if " ".join(t.split()) == name)] = value
    return row


def block(team="", date="", name="", tier="", results="", rounds=None, sides=("Ataque", "Defesa")):
    """As 12 linhas de um mapa. ``results``: "WL..." (os lados vão junto); ``rounds``: {round: {título: valor}}."""
    out = []
    for n in range(1, 13):
        values = {"Team Name": team, "Date": date, "Map": name, "Tier": tier}
        if n <= len(results):
            values |= {"W OR L": results[n - 1], "Side": sides[n > 6]}
        out.append(line(n, **{**values, **(rounds or {}).get(n, {})}))
    return out


def reply(*blocks, spare=3, **extra):
    rows = [r for b in blocks for r in b] + [r for _ in range(spare) for r in block()]
    return {"ok": True, "versao": 5, "aba": O.TAB, "cabecalho": HEADER, "primeira": 2, "linhas": rows,
            "maximo": len(rows) + 1} | extra


def sheet_of(*blocks, **kw):
    return O.Sheet.from_reply(reply(*blocks, **kw))


def round_out(n, result="W", **kw):
    """Um round lido por inteiro: Gomez abriu, o Atom matou 2 e o GMZ 1, o Kason morreu, ninguém plantou."""
    base = dict(side="Ataque" if n <= 6 else "Defesa", url=link(n), op=("OPK", "Gomez"), bomb=BOMB,
                kills={"Atom": 2, "GMZ": 1, "Hotancold": 0, "Spiritz": 0, "Kason": 0},
                died={w: w == "Kason" for w in O.PLAYERS}, obj=dict.fromkeys(O.PLAYERS, False))
    return O.RoundOut(n, result, **{**base, **kw})


def map_out(name="Border", team="FIVE FEARS", date="2027-03-05", results=WLS, video="live", changes=None, **kw):
    rounds = tuple(round_out(n, r, **{**kw, **(changes or {}).get(n, {})}) for n, r in enumerate(results, start=1))
    return O.MapOut(team, date, name, rounds, video)


def who(name):
    return {w: w == name for w in O.PLAYERS}


def written(cells):
    """{(linha, título): valor}"""
    return {(c.row, c.column): c.after for c in cells}


def the_plan(sheet, *maps, **kw):
    """O plano, com o que vale para qualquer um: só enche célula vazia, só nas colunas permitidas, nada
    repetido; gravado, o envio repetido não tem nada a preencher; trocadas as sobreposições, nada sobra."""
    plans = O.plan(sheet, list(maps), **kw)
    allowed = {"Team Name", "Round URL", "Map", "Bomb", "Side", "W OR L", "Date", "OPK OR OPD", "Nome", *OPS} | {
        f"{w} {t}" for w in O.PLAYERS for t in ("Kills", "Died", "Objetive", "Objetivo")}
    after, seen = sheet, set()
    for p in plans:
        for c in p.fills:
            assert sheet.cell(c.row, c.col) in ("", False, 0, "?") and ((c.row, c.col) not in seen or c.before == "?")
            seen.add((c.row, c.col))
        assert all(c.column in allowed and p.rows[0] <= c.row <= p.rows[1]
                   for c in itertools.chain(p.fills, *(x.cells for x in p.clashes)))
        after = after.apply(p.fills)
    everything = dict(yes=range(len(maps)))
    assert not any(p.fills for p in O.plan(after, list(maps), **everything))
    if len(maps) == 1:
        for x in plans[0].clashes:
            after = after.apply(x.cells)
        again = O.plan(after, list(maps), **everything)[0]
        assert not again.fills and not again.clashes
    return plans if len(maps) > 1 else plans[0]


# --------------------------------------------------------------------------
# A aba
# --------------------------------------------------------------------------

def test_columns_are_found_by_the_title_in_any_order():
    data = reply(block("Shopify", "2027-03-01", "Bank", 1, WLS), block("Five Fears", "2027-03-05", "Border", 1, WLS))
    plain = O.plan(O.Sheet.from_reply(data), [map_out()])[0]
    order = list(reversed(range(len(HEADER))))
    moved = dict(data, cabecalho=[HEADER[i].replace("\n", " ").upper() for i in order],
                 linhas=[[r[i] for i in order] for r in data["linhas"]])
    other = O.plan(O.Sheet.from_reply(moved), [map_out()])[0]
    assert plain.fills and {(r, c.lower()): v for (r, c), v in written(plain.fills).items()} == {
        (r, c.lower()): v for (r, c), v in written(other.fills).items()}
    # o script confere o título da coluna de cada célula: vai o que está na planilha
    assert O.titles(plain.fills)[COL["OPK OR \nOPD"] + 1] == "OPK OR \nOPD"


def translated(data, tab="Dados das Taticas"):
    """A mesma aba com os nomes de 23/12: "Player", "Objective", "Ban 1 100T" e o Side "Attack" ou "Defense"."""
    names = {"Nome": "Player", "Ban 1 Nosso": "Ban 1 100T", "Ban 1 Inimigo": "Ban 1 Enemy"}
    header = [names.get(h, h).replace("Objetivo", "Objective").replace("Objetive", "Objective") for h in data["cabecalho"]]
    side = COL["Side"]
    return dict(data, aba=tab, cabecalho=header, linhas=[[*r[:side], O.SIDES.get(r[side], r[side]), *r[side + 1:]]
                                                         for r in data["linhas"]])


def test_the_translated_sheet_gets_the_same():
    """Preencher, perguntar, confirmar e trocar: tudo igual nas duas línguas, cada aba com as palavras dela."""
    wrong = {1: {"Side": "Defesa"}, 2: {"W OR L": "W", "Nome": "Kason", "OPK OR OPD": "OPD"}, 3: {"GMZ Objetive": True},
             4: {"Side": "Not Played", "W OR L": "Not Played"}, 5: {"Side": "", "Kason Objetivo": "?"}}
    data = reply(block("Shopify", "2027-03-01", "Bank", 1, WLS), block("Five Fears", "2027-03-05", "Border", 1, WLS, wrong))
    maps = [map_out(changes={3: {"obj": who("Atom")}}), map_out("Kafe"), map_out("Bank", "SHOPIFY", "2027-03-02")]
    old, new = (O.plan(O.Sheet.from_reply(d), maps) for d in (data, translated(data)))

    def cells(plan):
        return [[(c.row, c.col, O.SIDES.get(c.before, c.before), O.SIDES.get(c.after, c.after)) for c in some]
                for some in (plan.fills, *(x.cells for x in plan.clashes))]

    for a, b in zip(old, new, strict=True):
        assert (a.kind, a.rows, a.confirm, a.notes) == (b.kind, b.rows, b.confirm, b.notes) and cells(a) == cells(b)
    border, kafe = new[:2]
    assert {(x.round, x.what) for x in border.clashes} >= {(1, "Lado"), (2, "W/L"), (2, "Primeiro duelo"), (4, "Round inteiro")}
    assert next((x.sheet, x.program) for x in border.clashes if x.what == "Lado") == ("Defense", "Attack")
    assert written(border.fills)[18, "Side"] == "Attack" and {
        v for (_, title), v in written(kafe.fills).items() if title == "Side"} == {"Attack", "Defense"}
    assert {c.column for p in new for c in p.fills} >= {"Player", "Atom Kills"}


def test_the_side_goes_in_the_language_of_the_sheet():
    def sides(*blocks, **kw):
        p, = O.plan(sheet_of(*blocks), [map_out("Kafe")])
        return {v for (_, title), v in written(p.fills).items() if title == "Side"}

    english = ("Attack", "Defense")
    assert sides(block("Shopify", "2027-03-01", "Bank", 1, WLS)) == {"Ataque", "Defesa"}
    assert sides(block("Shopify", "2027-03-01", "Bank", 1, WLS, sides=english)) == set(english) == sides(block())
    # as duas misturadas: escreve na nova, e "Ataque" e "Attack" são o mesmo lado
    mixed = block("Shopify", "2027-03-01", "Bank", 1, WLS, sides=english), block("Five Fears", "2027-03-05", "Border", 1, WLS)
    assert sides(*mixed) == set(english)
    p = O.plan(sheet_of(*mixed), [map_out()])[0]
    assert not p.clashes and not p.confirm and not any(c.column == "Side" for c in p.fills)
    p = O.plan(sheet_of(*mixed), [map_out(side="Defesa")])[0]          # (do lado errado em 6 rounds: pergunta se é a partida)
    assert "6 lados" in p.confirm


def test_the_name_of_the_tab_is_the_one_the_script_found():
    data = reply(block("Shopify", "2027-03-01", "Bank", 1, WLS), spare=0)
    for tab in ("Round Data", "Dados das Taticas"):
        sheet = O.Sheet.from_reply(dict(data, aba=tab))
        with pytest.raises(O.SheetProblem, match=f'não há mais linhas livres na aba "{tab}"'):
            O.plan(sheet, [map_out()])
        with pytest.raises(O.SheetProblem, match=f'não achei na aba "{tab}" a coluna Player: o título mudou'):
            O.Sheet.from_reply(dict(data, aba=tab, cabecalho=[h if h != "Nome" else "Quem" for h in HEADER]))
    with pytest.raises(O.SheetProblem, match="duas colunas com o título Nome"):
        O.Sheet.from_reply(dict(data, cabecalho=[h if h != "HIGHLIGHT" else "Player" for h in HEADER]))


def test_the_tier_column_may_go_away():
    data = reply(block("Shopify", "2027-03-01", "Bank", 1, WLS))
    sheet = O.Sheet.from_reply(dict(data, cabecalho=[h if h != "Tier" else "Nível" for h in HEADER]))
    assert O.plan(sheet, [map_out("Lair", "SHOPIFY")])[0].kind == "novo"


def test_a_column_that_changed_its_title_stops_everything():
    data = reply(block("Shopify", "2027-03-01", "Bank", 1, WLS))
    for change, name in (("Kason\nKills", "Kason Kills"), ("Date", "Date"), ("GMZ\nObjetive", "GMZ Objective")):
        header = [h if h != change else "Outra coisa" for h in HEADER]
        with pytest.raises(O.SheetProblem, match=f"não achei .*{name}"):
            O.Sheet.from_reply(dict(data, cabecalho=header))
    with pytest.raises(O.SheetProblem, match="duas colunas com o título Date"):
        O.Sheet.from_reply(dict(data, cabecalho=[h if h != "HIGHLIGHT" else "Date" for h in HEADER]))
    # a resposta que não é a da aba: a mensagem do script, ou uma nossa
    with pytest.raises(O.SheetProblem, match="a aba sumiu"):
        O.Sheet.from_reply({"ok": False, "mensagem": "a aba sumiu"})
    with pytest.raises(O.SheetProblem, match="incompleta"):
        O.Sheet.from_reply({"ok": True, "cabecalho": HEADER})


def test_a_copy_that_updates_itself_is_refused():
    """A cópia que o programa usa de gabarito vem inteira de uma fórmula na A1: escrever nela a apagaria."""
    data = reply(block("Shopify", "2027-03-01", "Bank", 1, WLS))
    with pytest.raises(O.SheetProblem, match="cópia que se atualiza sozinha"):
        O.Sheet.from_reply(dict(data, formulas=[[1, 1]]))
    O.Sheet.from_reply(dict(data, formulas=[[2, COL["Atom\n1vX"] + 1]]))        # (a da linha 2 enche só a coluna dela)


def test_what_the_connection_test_shows():
    sheet = sheet_of(block("Shopify", "2027-03-01", "Bank", 1, WLS), block("Shopify", "2027-03-01", "Kafe", 1, "WL"))
    assert (sheet.filled_rounds, sheet.last_filled, sheet.next_free()) == (14, 25, 26)
    assert (sheet.get(2, "map"), sheet.get(14, "date"), sheet.cell(999, 1)) == ("Bank", "2027-03-01", "")


# --------------------------------------------------------------------------
# Bloco que já existe
# --------------------------------------------------------------------------

def test_half_filled_block_gets_only_what_is_blank():
    """O pedido do analista: rounds 7 a 12 só com time, mapa, lado, W/L e data (e um Objetivo marcado)."""
    done = {n: {"Bomb": BOMB, "Strat": "Padrão", "OPK OR OPD": "OPK", "Nome": "Gomez"} for n in range(1, 7)}
    done[8] = {"Hotancold Objetivo": True}
    sheet = sheet_of(block("Shopify", "2027-03-01", "Bank", 1, WLS),
                     block("Five Fears", "2027-03-05", "Border", 1, WLS.lower(), done))
    p = the_plan(sheet, map_out(changes={8: {"obj": who("Hotancold")}, 9: {"obj": who("Spiritz")}}))
    assert (p.kind, p.rows, p.confirm, p.clashes, p.notes) == ("existente", (14, 25), "", [], [])
    assert p.label == "Five Fears 03/05 Border"
    wanted = {(13 + n, "Round URL"): link(n) for n in range(1, 13)}
    for n in range(1, 13):
        wanted |= {(13 + n, f"{w} Kills"): 0 for w in O.PLAYERS}
        wanted |= {(13 + n, "Atom Kills"): 2, (13 + n, "GMZ Kills"): 1, (13 + n, "Kason Died"): True}
    for n in range(7, 13):
        wanted |= {(13 + n, "Bomb"): BOMB, (13 + n, "OPK OR OPD"): "OPK", (13 + n, "Nome"): "Gomez"}
    assert written(p.fills) == wanted | {(22, "Spiritz Objetivo"): True}


def test_team_date_and_map_only_complete_the_block_and_the_tier_is_his():
    sheet = sheet_of(block("Five Fears", "2027-03-05", "Border", 2, WLS, {
        3: {"Team Name": "", "Tier": ""}, 4: {"Date": "", "Map": ""}, 5: {"Tier": 9}}))
    p = the_plan(sheet, map_out(url="", op=None, kills=None, obj=None, bomb=""))
    assert written(p.fills) == {(4, "Team Name"): "Five Fears", (5, "Date"): "2027-03-05", (5, "Map"): "Border"}
    assert not p.clashes and not p.confirm


@pytest.mark.parametrize("team, title, name, out", [
    ("SSG", "SSG", "Border", "Border"), ("WildCard", "WILDCARD", "Border", "BORDER"),
    ("cloud 9", "CLOUD9", "Border", "Border"), ("Shopify", "SHOPIFY", "Labs", "Nighthaven Labs"),
    ("Shopify", "SHOPIFY", " club ", "Clubhouse")])
def test_spelling_does_not_split_a_match(team, title, name, out):
    tabs = {n: {"Team Name": team.upper() + "\t"} for n in (4, 9)}
    sheet = sheet_of(block(team, "2027-03-05", name, 1, WLS.lower(), tabs))
    p = the_plan(sheet, map_out(out, title))
    assert (p.kind, p.rows, p.confirm, p.clashes) == ("existente", (2, 13), "", [])
    assert not {"Team Name", "Map", "Date"} & {t for _, t in written(p.fills)}


def test_side_and_result_that_differ_are_shown_and_not_changed():
    sheet = sheet_of(block("Five Fears", "2027-03-05", "Border", 1, "l" + WLS[1:], {2: {"Side": "Defesa"}}))
    p = the_plan(sheet, map_out())
    assert [(x.round, x.what, x.sheet, x.program, written(x.cells)) for x in p.clashes] == [
        (1, "W/L", "l", "W", {(2, "W OR L"): "W"}), (2, "Lado", "Defesa", "Ataque", {(3, "Side"): "Ataque"})]
    assert p.clashes[0].url == link(1) and p.clashes[0].map_label == "Five Fears 03/05 Border"
    assert not p.confirm


def test_bomb_goes_where_it_is_blank():
    """A que o programa não achou, no ataque ou na defesa, ganha o "?" ("Bombs vazias tem que aparecer como "?" pra eu dar
    ctrl F", 23/12), só na célula vazia de um round do vídeo: a que ele escreveu fica, e nem vira pergunta."""
    held = {1: {"Bomb": BOMB.lower()}, 2: {"Bomb": "(Border) Vents"}, 3: {"Bomb": "(Border) Vents"}}
    sheet = sheet_of(block("Five Fears", "2027-03-05", "Border", 1, WLS, held))
    p = the_plan(sheet, map_out(changes={n: {"bomb": ""} for n in (3, 4, 8)} | {5: {"in_video": False}}))
    assert {k: v for k, v in written(p.fills).items() if k[1] == "Bomb"} == {
        (n + 1, "Bomb"): BOMB for n in (6, 7, 9, 10, 11, 12)} | {(5, "Bomb"): "?", (9, "Bomb"): "?"}
    assert [(x.round, x.what, x.sheet, x.program) for x in p.clashes] == [(2, "Bomb", "(Border) Vents", BOMB)]
    assert p.notes == ['pus "?" na Bomb dos rounds 4 e 8: confira no vídeo']
    # o "?" que já está lá fica, e a bomb que ele escreveu num round "Not Played" também
    again = the_plan(sheet.apply(p.fills), map_out(changes={n: {"bomb": ""} for n in (3, 4, 8)} | {5: {"in_video": False}}))
    assert not again.fills and len(again.clashes) == 1
    played = sheet_of(block("Five Fears", "2027-03-05", "Border", 1, WLS, {
        3: {"Map": "Not Played", "Bomb": "(Border) Vents"}, 4: {"Map": "Not Played", "Bomb": "Not Played"}}))
    whole = {x.round: written(x.cells) for x in the_plan(played, map_out(changes={n: {"bomb": ""} for n in (3, 4)})).clashes}
    assert (4, "Bomb") not in whole[3] and whole[4][5, "Bomb"] == "?"


def test_round_url_same_video_and_close_is_the_same_link():
    links = {1: link(1, slip=20), 2: link(2, slip=-21), 5: "ver depois",
             4: f"https://www.youtube.com/live/{VIDEO}?si=w_TLqh&t=1210", 6: f"https://youtu.be/{VIDEO}?t=30m5s"}
    sheet = sheet_of(block("Five Fears", "2027-03-05", "Border", 1, WLS,
                           {n: {"Round URL": u} for n, u in links.items()}))
    p = the_plan(sheet, map_out())
    assert [(x.round, x.what, x.sheet, x.program) for x in p.clashes] == [
        (2, "Round URL", "0:09:39", "0:10:00"), (5, "Round URL", "ver depois", f"{VIDEO}, 0:25:00")]
    assert {r for r, t in written(p.fills) if t == "Round URL"} == {4, *range(8, 14)}


@pytest.mark.parametrize("slip, shown", [(239, []), (241, [1]), (-20, []), (-21, [1])])
def test_the_link_of_round_1_is_anywhere_in_the_bans(slip, shown):
    """O nosso cai no começo da fase de bans, e o dele, em qualquer ponto dela."""
    sheet = sheet_of(block("Five Fears", "2027-03-05", "Border", 1, WLS, {
        1: {"Round URL": link(1, slip=slip)}, 2: {"Round URL": link(2)}}))
    assert [x.round for x in the_plan(sheet, map_out()).clashes] == shown


def test_links_of_another_video_are_one_clash():
    """A partida tem dois vídeos (a grade e a tela única), e a planilha, os links do outro."""
    other = {n: {"Round URL": link(n, "outrovideo1", slip=90)} for n in range(1, 13) if n != 4}
    p = the_plan(sheet_of(block("Five Fears", "2027-03-05", "Border", 1, WLS, other)), map_out())
    [x] = p.clashes
    assert (x.round, x.what, x.sheet, x.program, x.note, x.url) == (
        "1 a 3 e 5 a 12", "Round URL", "outro vídeo (outrovideo1)", f"vídeo {VIDEO}", "troca os 11 links", link(1))
    assert written(x.cells) == {(n + 1, "Round URL"): link(n) for n in other}
    assert written(p.fills)[5, "Round URL"] == link(4)


def test_a_link_that_would_not_open_is_not_sent(tmp_path):
    """O id do vídeo sem as 11 letras: o endereço montado com ele não abriria."""
    source = VideoSource(tmp_path / "v.mp4", "vs 5F 3/5", "curto", date="2027-03-05")
    border = O.maps_from_result(JobResult(source, _maps(("WL", "Border")), tmp_path))[0]
    assert [r.url for r in border.rounds] == ["", ""]
    p = the_plan(sheet_of(block("Five Fears", "2027-03-05", "Border", 1, "WL")), border)
    assert "sem o link do começo dos rounds 1 e 2" in p.notes


def test_opening_duel_is_a_pair():
    pairs = {1: ("OPK", "Gomez"), 2: ("OPK", ""), 3: ("", "GMZ"), 4: ("OPD", "Gomez"), 5: ("OPD", "Atom"),
             6: ("", "Atom")}
    sheet = sheet_of(block("Five Fears", "2027-03-05", "Border", 1, WLS,
                           {n: {"OPK OR OPD": k, "Nome": w} for n, (k, w) in pairs.items()}))
    p = the_plan(sheet, map_out(changes={8: {"op": None}}))
    filled = {k: v for k, v in written(p.fills).items() if k[1] in ("OPK OR OPD", "Nome") and k[0] <= 9}
    assert filled == {(3, "Nome"): "Gomez", (4, "OPK OR OPD"): "OPK", (8, "OPK OR OPD"): "OPK", (8, "Nome"): "Gomez"}
    assert [(x.round, x.what, x.sheet, x.program, written(x.cells)) for x in p.clashes] == [
        (4, "Primeiro duelo", "OPD Gomez", "OPK Gomez", {(5, "OPK OR OPD"): "OPK"}),
        (5, "Primeiro duelo", "OPD Atom", "OPK Gomez", {(6, "OPK OR OPD"): "OPK", (6, "Nome"): "Gomez"}),
        (6, "Primeiro duelo", "(sem OPK/OPD) Atom", "OPK Gomez", {(7, "OPK OR OPD"): "OPK", (7, "Nome"): "Gomez"})]
    assert "primeiro duelo do round 8 não lido" in p.notes


def kills_of(p, n, kind="Kills"):
    """{jogador: o que foi preenchido} nas kills (ou nas mortes) do round ``n`` do primeiro bloco."""
    return {t.split()[0]: v for (r, t), v in written(p.fills).items() if r == n + 1 and t.endswith(kind)}


def test_who_did_not_kill_gets_a_zero_and_the_round_is_one_question():
    """Round 1 sem nada: preenche, com o 0 de quem não matou (pedido do analista, 22/12). Round 2 com kills: os em branco
    ganham o 0, e as kills são uma pergunta só. Round 3 igual. Round 4 só com uma morte marcada: já está preenchido."""
    sheet = sheet_of(block("Five Fears", "2027-03-05", "Border", 1, WLS, {
        2: {"Atom Kills": 1, "Spiritz Kills": 1, "GMZ Died": True},
        3: {"Atom Kills": 2, "GMZ Kills": 1, "Kason Died": True}, 4: {"Kason Died": True}}))
    p = the_plan(sheet, map_out(results="WLWW", changes={2: {"doubt": "6 kills do time no round"}}))
    everyone = dict.fromkeys(O.PLAYERS, 0)
    assert kills_of(p, 1) == everyone | {"Atom": 2, "GMZ": 1} and kills_of(p, 1, "Died") == {"Kason": True}
    assert kills_of(p, 2) == {"Hotancold": 0, "Kason": 0}          # (o programa viu o GMZ matar)
    assert kills_of(p, 4) == {"Hotancold": 0, "Spiritz": 0, "Kason": 0}
    assert kills_of(p, 3) == {"Hotancold": 0, "Spiritz": 0, "Kason": 0}
    got = [(x.round, x.what, x.sheet, x.program, {c.column: (c.before, c.after) for c in x.cells}) for x in p.clashes]
    assert got == [
        (2, "Kills", "Atom 1, Spiritz 1", "Atom 2, GMZ 1", {"Atom Kills": (1, 2), "GMZ Kills": ("", 1),
                                                            "Spiritz Kills": (1, 0)}),
        (2, "GMZ Died", "morreu", "não morreu", {"GMZ Died": (True, False)}),
        (2, "Kason Died", "não morreu", "morreu", {"Kason Died": (False, True)}),
        (4, "Kills", "nenhuma", "Atom 2, GMZ 1", {"Atom Kills": ("", 2), "GMZ Kills": ("", 1)})]
    assert p.clashes[0].note == "6 kills do time no round" and "round 2: 6 kills do time no round" in p.notes
    assert "o programa não tem os rounds 5 a 12" in p.notes


def test_a_round_never_ends_with_the_kills_of_the_two():
    """O medo do analista (22/12): ele pôs Kason 2, GMZ 2 e Spiritz 1, e o programa leu Atom 1 no lugar de uma do Kason. O
    Atom estava em branco, e preencher só ele daria 6. O round troca inteiro ou não troca nada."""
    his = {"Kason Kills": 2, "GMZ Kills": 2, "Spiritz Kills": 1}
    read = {"Atom": 1, "Kason": 1, "GMZ": 2, "Spiritz": 1, "Hotancold": 0}
    sheet = sheet_of(block("Five Fears", "2027-03-05", "Border", 1, WLS, {1: his}))
    p = the_plan(sheet, map_out(changes={1: {"kills": read, "died": {}}}))
    assert kills_of(p, 1) == {"Atom": 0, "Hotancold": 0}
    [x] = p.clashes
    assert (x.what, x.sheet, x.program) == ("Kills", "GMZ 2, Spiritz 1, Kason 2", "Atom 1, GMZ 2, Spiritz 1, Kason 1")
    assert written(x.cells) == {(2, "Atom Kills"): 1, (2, "Kason Kills"): 1}
    assert written(x.same) == {(2, "GMZ Kills"): 2, (2, "Hotancold Kills"): 0, (2, "Spiritz Kills"): 1}
    # o programa sabe que faltou ver uma kill: não pede para tirar a do Kason, e pôr a do Atom daria 6. Não mexe
    doubt = "round ganho por eliminação com 4 kills (falta 1)"
    p = the_plan(sheet, map_out(changes={1: {"kills": {**read, "GMZ": 1}, "died": {}, "doubt": doubt}}))
    assert not p.clashes and kills_of(p, 1) == {"Atom": 0, "Hotancold": 0}
    assert any("passaria de 5 no round (Atom 1, GMZ 2, Spiritz 1, Kason 2): não mexi" in n for n in p.notes)


@pytest.mark.parametrize("doubt", [
    "round ganho por eliminação com 3 kills (falta 1)", "round ganho por eliminação com 0 kills (faltam 5)", KF.START_MISSING,
    # (ele pode ter morrido antes de sair, numa kill que o programa não viu)
    "round ganho por eliminação com 4 kills: um adversário saiu do jogo em 1:53:59", "6 kills do time no round (o máximo é 5)",
    # (o time foi eliminado, e as mortes vieram do placar)
    "kills não lidas: nenhuma linha nossa no feed do round, que ficou sem leitura de 18:18 a 21:21", ""])
def test_fewer_kills_mean_nothing_when_the_program_missed_some(doubt):
    """O programa sabe que não viu todos: ele não pede para trocar os kills da planilha por menos."""
    sheet = sheet_of(block("Five Fears", "2027-03-05", "Border", 1, WLS, {
        1: {"Atom Kills": 3, "Hotancold Kills": 1, "Kason Died": True, "Spiritz Died": True}}))
    p = the_plan(sheet, map_out(changes={1: {"doubt": doubt}}))
    missed = any(x in doubt for x in ("falta", "saiu", "sem leitura")) or doubt == KF.START_MISSING
    assert [(x.what, x.sheet, x.program) for x in p.clashes] == (
        [("Kills", "Atom 3, Hotancold 1", "Atom 3, GMZ 1, Hotancold 1")] if missed else
        [("Kills", "Atom 3, Hotancold 1", "Atom 2, GMZ 1"), ("Spiritz Died", "morreu", "não morreu")])
    assert (f"round 1: {doubt}; o que a planilha tem a mais ficou como está" in p.notes) == missed


def test_objective():
    kills = {"Atom Kills": 2, "GMZ Kills": 1, "Kason Died": True}
    sheet = sheet_of(block("Five Fears", "2027-03-05", "Border", 1, WLS, {
        2: {"Atom Objetive": True}, 3: {"Atom Objetive": True}, 4: {"Atom Objetive": True}, 5: kills, 6: kills,
        7: {**kills, "Kason Objetivo": True}, 8: {"Atom Objetive": True}}))
    kason = {"obj": who("Kason")}
    p = the_plan(sheet, map_out(changes={1: kason, 2: {"obj": who("Atom")}, 3: kason, 5: kason, 7: kason,
                                         8: {"obj": None}, 9: {"obj": None}}))
    marks = {k: v for k, v in written(p.fills).items() if "Objeti" in k[1]}
    # só o round 1, sem kills e sem ninguém marcado; e o "?" no 9, que não foi lido (no 8, o Atom que ele marcou fica)
    assert marks == {(2, "Kason Objetivo"): True} | {(10, t): "?" for t in (
        "Atom Objetive", "GMZ Objetive", "Hotancold Objetivo", "Spiritz Objetivo", "Kason Objetivo")}
    assert [(x.round, x.what, x.sheet, x.program, written(x.cells)) for x in p.clashes] == [
        (3, O.MARKED, "Atom", "Kason", {(4, "Atom Objetive"): False, (4, "Kason Objetivo"): True}),
        (5, "Objetivo", "ninguém", "Kason", {(6, "Kason Objetivo"): True})]
    assert "o programa não achou o Objetivo do round 4 que a planilha tem: ficou como está" in p.notes
    assert 'pus "?" no Objetivo do round 9 (não lido, ou visto sem saber de quem): confira no vídeo' in p.notes


@pytest.mark.parametrize("obj", [who("GMZ"), who(""), None, who("Atom")])
@pytest.mark.parametrize("zeros", [{}, {f"{w} Kills": 0 for w in O.PLAYERS}])
def test_a_round_without_kills_and_deaths_is_empty_but_the_objective_he_marked_stays(zeros, obj):
    """Analista, 22/12: o round em que ninguém matou e ninguém morreu está vazio, e é o programa que o preenche, sem
    perguntar (também se ele já pôs os 0). O Objetivo marcado nele é o que ele conferiu no vídeo: não sai do lugar."""
    sheet = sheet_of(block("Five Fears", "2027-03-05", "Border", 1, WLS, {3: {"GMZ Objetive": True, **zeros}}))
    p = the_plan(sheet, map_out(changes={3: {"obj": obj}}))
    want = {"Atom": 2, "GMZ": 1} if zeros else dict.fromkeys(O.PLAYERS, 0) | {"Atom": 2, "GMZ": 1}
    assert kills_of(p, 3) == want and kills_of(p, 3, "Died") == {"Kason": True}
    assert not any(r == 4 and "Objeti" in t for r, t in written(p.fills))
    # só vira pergunta se o programa viu outro, e o "Marcar todas" não a marca (``gui_oficial.BY_HAND``)
    assert [(x.what, x.sheet, x.program) for x in p.clashes] == (
        [(O.MARKED, "GMZ", "Atom")] if obj == who("Atom") else [])


def test_a_round_the_program_did_not_read_gets_a_question_mark():
    """0 kill e ninguém morto é o feed que não apareceu: não vai 0, vai "?" para ele conferir. No round que ele já
    preencheu, nada além do 0 de quem não matou."""
    nothing = {"kills": dict.fromkeys(O.PLAYERS, 0), "died": dict.fromkeys(O.PLAYERS, False)}
    sheet = sheet_of(block("Five Fears", "2027-03-05", "Border", 1, WLS, {5: {"Atom Kills": 2}}))
    p = the_plan(sheet, map_out(changes={2: nothing, 5: nothing}))
    assert kills_of(p, 2) == dict.fromkeys(O.PLAYERS, "?") and not kills_of(p, 2, "Died")
    assert 'pus "?" nas kills do round 2, que não foram lidas: confira no vídeo' in p.notes
    assert kills_of(p, 5) == dict.fromkeys(O.PLAYERS[1:], 0) and not p.clashes
    # (round em que só o nosso time morreu: foi lido)
    p = the_plan(sheet, map_out(changes={2: {"kills": nothing["kills"]}}))
    assert kills_of(p, 2) == nothing["kills"] and kills_of(p, 2, "Died") == {"Kason": True}


def test_zeros_dragged_to_the_end_do_not_fill_the_lines():
    zeros = {f"{w} Kills": 0 for w in O.PLAYERS}
    dragged = block(rounds={n: zeros for n in range(1, 13)})
    p = the_plan(sheet_of(block("Shopify", "2027-03-01", "Bank", 1, WLS), dragged), map_out("Lair", "SHOPIFY"))
    assert (p.kind, p.rows, p.clashes) == ("novo", (14, 25), [])


def test_what_was_not_read_is_only_a_note():
    results = [*"WWWWWW", "", "W", "", *"WWW"]
    out = map_out(results=results, changes={2: {"kills": None, "died": None, "obj": None, "url": ""}, 3: {"side": ""}})
    p = the_plan(sheet_of(block("Five Fears", "2027-03-05", "Border", 1)), out)
    assert not {(8, "W OR L"), (10, "W OR L"), (4, "Side"), (3, "Round URL"), (3, "Atom Died")} & set(written(p.fills))
    assert p.notes == ["as linhas 2 a 13 não tinham nenhum W/L para conferir se é mesmo esta partida",
                       'pus "?" nas kills do round 2, que não foram lidas: confira no vídeo',
                       'pus "?" no Objetivo do round 2 (não lido, ou visto sem saber de quem): confira no vídeo',
                       "W/L dos rounds 7 e 9 não lido", "lado do round 3 não lido", "sem o link do começo do round 2"]
    # (a pasta de uma versão que não lia nem kills, nem Objetivo, nem bomb: nada de "?" no mapa todo)
    old = the_plan(sheet_of(block("Five Fears", "2027-03-05", "Border", 1)), map_out(kills=None, died=None, obj=None, bomb=""))
    assert "?" not in written(old.fills).values() and "kills dos rounds 1 a 12 não lidos" in old.notes


DOUBT = "round ganho por eliminação com 3 kills (faltam 2)"
MISSING = {"doubt": DOUBT, "unsure": frozenset({"kills"})}


def test_what_is_in_doubt_gets_a_question_mark():
    """Pedido do analista (22/12): o que o programa não sabe vai "?", para ele achar e conferir no vídeo."""
    nobody = {"obj": None, "unsure": frozenset({"obj"})}
    out = map_out(results=[*WLS[:2], "", *WLS[3:]], changes={
        1: MISSING, 2: nobody, 3: {"unsure": frozenset({"result"})}, 4: {"bomb": "", "unsure": frozenset({"bomb"})},
        5: {**MISSING, "in_video": False}})
    sheet = sheet_of(block("Five Fears", "2027-03-05", "Border", 1))
    p = the_plan(sheet, out)
    marks = {k for k, v in written(p.fills).items() if v == "?"}
    assert marks == {(2, f"{w} Kills") for w in O.PLAYERS} | {(4, "W OR L"), (5, "Bomb")} | {
        (3, f"{w} {'Objetive' if w in ('Atom', 'GMZ') else 'Objetivo'}") for w in O.PLAYERS}
    assert kills_of(p, 1, "Died") == {"Kason": True} and not kills_of(p, 5)     # (a morte lida vai; fora do vídeo, nada)
    assert f'round 1: {DOUBT}; pus "?" nas kills (o programa leu Atom 2, GMZ 1): confira no vídeo' in p.notes
    # o envio repetido não muda nem pergunta nada
    again = O.plan(sheet.apply(p.fills), [out])[0]
    assert not again.fills and not again.clashes and not [n for n in again.notes if "?" in n]


def test_the_question_mark_never_enters_a_round_he_filled():
    """No round com kills dele, a dúvida do programa sobre as kills e o Objetivo não escreve nem pergunta (a Bomb que não
    foi achada, sim: a célula dela está vazia)."""
    his = {"Atom Kills": 2, "GMZ Kills": 1, "Spiritz Kills": 2, "Kason Died": True}
    sheet = sheet_of(block("Five Fears", "2027-03-05", "Border", 1, WLS, {1: his, 2: his, 3: {"Atom Kills": 0}}))
    p = the_plan(sheet, map_out(changes={1: {**MISSING, "obj": None, "bomb": ""}, 2: {"kills": None, "died": None},
                                         3: MISSING}))
    assert kills_of(p, 1) == kills_of(p, 2) == {"Hotancold": 0, "Kason": 0} and not p.clashes
    assert {k for k, v in written(p.fills).items() if v == "?" and k[0] in (2, 3)} == {(2, "Bomb")}
    assert kills_of(p, 3) == dict.fromkeys(O.PLAYERS, "?")                     # (só com 0 ainda é um round vazio)


def test_the_doubt_the_sheet_refused_does_not_become_a_zero():
    """A planilha não aceitou o "?" das kills: as mortes foram, e as kills ficaram em branco (C9 29/5 Fortress r11). O envio seguinte
    punha 0 nas cinco, junto com a pergunta."""
    out = map_out(changes={1: MISSING, 2: {**MISSING, "kills": dict.fromkeys(O.PLAYERS, 0)}})
    sheet = sheet_of(block("Five Fears", "2027-03-05", "Border", 1, WLS, {1: {"Kason Died": True}, 2: {"Kason Died": True}}))
    p = the_plan(sheet, out)
    assert not kills_of(p, 1) and not kills_of(p, 2)
    [x] = p.clashes
    assert (x.round, x.what, x.sheet, x.program) == (1, "Kills", "nenhuma", "Atom 2, GMZ 1")
    # a resposta dele grava as cinco; sem ela, o envio repetido continua sem o 0
    assert {t.split()[0]: v for (_, t), v in written([*x.cells, *x.same]).items()} == {
        "Atom": 2, "GMZ": 1, "Hotancold": 0, "Spiritz": 0, "Kason": 0}
    assert not kills_of(O.plan(sheet.apply(p.fills), [out])[0], 1)


def test_a_sure_reading_solves_the_question_mark():
    """O "?" não é um valor: a leitura certa entra sozinha onde nada mais foi preenchido, e vira pergunta (sem perder o
    que ele pôs) no round que já tem alguma coisa."""
    marks = {f"{w} Kills": "?" for w in O.PLAYERS}
    boxes = {f"{w} {'Objetive' if w in ('Atom', 'GMZ') else 'Objetivo'}": "?" for w in O.PLAYERS}
    sheet = sheet_of(block("Five Fears", "2027-03-05", "Border", 1, WLS, {
        1: {**marks, "Bomb": "?"}, 2: {**marks, "Kason Died": True}, 3: {**marks, "Atom Kills": 1, "Kason Died": True},
        4: boxes, 5: {**boxes, "GMZ Objetive": True}, 6: {"W OR L": "?"}, 7: {**marks, "Kason Died": True}}))
    p = the_plan(sheet, map_out(changes={4: {"obj": who("Atom")}, 5: {"obj": who("GMZ")}, 7: {"doubt": "faltam 2 kills"}}))
    fills = written(p.fills)
    assert kills_of(p, 1) == {"Atom": 2, "GMZ": 1, "Hotancold": 0, "Spiritz": 0, "Kason": 0}
    assert fills[2, "Bomb"] == BOMB and fills[7, "W OR L"] == WLS[5]
    assert {k[1]: v for k, v in fills.items() if k[0] == 5 and "Objeti" in k[1]} == {
        t: t == "Atom Objetive" for t in boxes}
    assert {k[1]: v for k, v in fills.items() if k[0] == 6 and "Objeti" in k[1]} == {
        t: False for t in boxes if t != "GMZ Objetive"}
    assert [(x.round, x.what, x.sheet, x.program) for x in p.clashes] == [
        (2, "Kills", "?", "Atom 2, GMZ 1"),
        (3, "Kills", "Atom 1, GMZ ?, Hotancold ?, Spiritz ?, Kason ?", "Atom 2, GMZ 1"),
        (7, "Kills", "?", "Atom 2, GMZ 1")]
    # trocado, o round não fica metade "?" e metade número, nem quando o programa sabe que faltam kills
    assert all([c.after for c in x.cells] == [2, 1, 0, 0, 0] for x in p.clashes if x.sheet == "?")


def test_round_before_the_recording_gets_only_the_result_and_the_side():
    p = the_plan(sheet_of(block("Five Fears", "2027-03-05", "Border", 1)), map_out(changes={1: {"in_video": False}}))
    assert {t for r, t in written(p.fills) if r == 2} == {"Side", "W OR L"}
    assert len(p.notes) == 1 and "nenhum W/L para conferir" in p.notes[0]


def test_formula_cells_are_never_written():
    data = reply(block("Five Fears", "2027-03-05", "Border", 1, WLS))
    nome, side = COL["Nome"] + 1, COL["Side"] + 1
    data["formulas"] = [[2, nome], [5, COL["Round URL"] + 1], [9, side]]
    p = O.plan(O.Sheet.from_reply(data), [map_out()])[0]
    fills = written(p.fills)
    assert not [k for k in fills if k[1] == "Nome"] and (5, "Round URL") not in fills and (6, "Round URL") in fills
    assert "não escrevi em Nome, Round URL: a célula tem uma fórmula" in p.notes


def test_a_formula_in_one_of_the_kills_leaves_the_kills_of_the_round_alone():
    """Nada pela metade: com a morte gravada e as kills não, o próximo envio poria 0 em quem matou."""
    rows = block("Five Fears", "2027-03-05", "Border", 1, WLS, {3: {"Atom Kills": 1}, 4: _held("Not Played")})
    data = reply(rows)
    data["formulas"] = [[n, COL["Hotancold\nKills"] + 1] for n in (3, 4, 5)]
    [p] = O.plan(O.Sheet.from_reply(data), [map_out(changes={4: {"obj": who("Atom")}})])
    [whole] = p.clashes
    assert whole.what == "Round inteiro" and (5, "Atom Objetive") in written(whole.cells)
    done = {**written(p.fills), **written(whole.cells)}
    assert not [k for k in done if k[0] in (3, 4, 5) and k[1].endswith(("Kills", "Died"))]
    assert "kills e mortes dos rounds 2 a 4 ficaram como estão: uma das kills é uma fórmula" in p.notes


# --------------------------------------------------------------------------
# Linhas "Not Played" e "Not in the VOD"
# --------------------------------------------------------------------------

NOT_COLUMNS = ("Tier", "Map", "Bomb", "Side", "Strat", "W OR L", "Date", "OPK OR OPD", "Nome")


def _held(text):
    return dict.fromkeys(NOT_COLUMNS, text)


def test_not_played_lines_do_not_hide_the_block_and_are_one_clash():
    sheet = sheet_of(block("Shopify", "2027-03-05", "Border", 1, WLS, {n: _held("Not Played") for n in (10, 11, 12)}))
    p = the_plan(sheet, map_out(team="SHOPIFY", results=WLS[:10], changes={10: {"obj": who("Atom")}}))
    assert (p.kind, p.rows, p.confirm) == ("existente", (2, 13), "")
    [x] = p.clashes                                      # os rounds 11 e 12 o programa também não tem
    assert (x.round, x.what, x.sheet) == (10, "Round inteiro", "Not Played")
    assert x.program == "L; Defesa; OPK Gomez; Atom 2, GMZ 1"
    assert written(x.cells) == {
        (11, "Map"): "Border", (11, "Date"): "2027-03-05", (11, "Bomb"): BOMB,
        (11, "Side"): "Defesa", (11, "W OR L"): "L",
        (11, "OPK OR OPD"): "OPK", (11, "Nome"): "Gomez", (11, "Round URL"): link(10),
        **{(11, f"{w} Kills"): 0 for w in O.PLAYERS}, (11, "Atom Kills"): 2,
        (11, "GMZ Kills"): 1, (11, "Kason Died"): True, (11, "Atom Objetive"): True}
    assert "o Strat e o Tier ficam como estão" in x.note
    assert not {r for r, _ in written(p.fills)} & {11, 12, 13}


def test_the_whole_round_keeps_the_marked_objective_and_the_kills_that_were_not_read():
    held = {**_held("Not Played"), "Kason Objetivo": True, "Atom Kills": 2, "GMZ Died": True}
    sheet = sheet_of(block("Shopify", "2027-03-05", "Border", 1, WLS, {12: held}))
    nobody = {"kills": dict.fromkeys(O.PLAYERS, 0), "died": dict.fromkeys(O.PLAYERS, False)}
    p = the_plan(sheet, map_out(team="SHOPIFY", changes={12: {**nobody, "obj": who("Atom")}}))
    marked, whole = p.clashes
    assert (marked.what, marked.sheet, marked.program) == (O.MARKED, "Kason", "Atom")
    assert whole.what == "Round inteiro" and "kills" not in whole.program
    assert {t: v for (_, t), v in written(whole.cells).items() if t.endswith(("Kills", "Died", "Objetive", "Objetivo"))} == {
        f"{w} Kills": 0 for w in O.PLAYERS[1:]}          # (só o 0 de quem ele deixou em branco)
    # lidas, as kills e as mortes entram na troca
    p = the_plan(sheet, map_out(team="SHOPIFY"))
    [whole] = p.clashes
    assert written(whole.cells)[13, "Kason Kills"] == 0 and written(whole.cells)[13, "GMZ Died"] is False
    assert "Atom 2, GMZ 1" in whole.program and (13, "Kason Objetivo") not in written(whole.cells)


def test_not_in_the_vod_on_both_sides_is_nothing_to_do():
    sheet = sheet_of(block("SSG", "2027-03-05", "Chalet", 1, WLS, {n: _held("Not in the VOD") for n in range(1, 7)}))
    before = {n: {"in_video": False} for n in range(1, 7)}
    p = the_plan(sheet, map_out("Chalet", "SSG", changes=before))
    assert not p.clashes and not p.confirm and min(r for r, _ in written(p.fills)) == 8
    # o vídeo tem o round, mas nem tudo foi lido: o que não foi lido fica em branco (a Bomb, "?"), não "Not in the VOD"
    p = the_plan(sheet, map_out("Chalet", "SSG", changes={**before, 6: {"op": None, "side": "", "bomb": ""}}))
    [x] = p.clashes
    wanted = {(7, "Nome"): "", (7, "Bomb"): "?", (7, "OPK OR OPD"): "", (7, "Side"): "", (7, "W OR L"): "L"}
    assert wanted.items() <= written(x.cells).items()


def test_not_played_only_in_the_map_column():
    held = {12: {"Map": "Not Played", "W OR L": "Not Played"}}
    sheet = sheet_of(block("Shopify", "2027-03-05", "Lair", 1, WLS, held))
    p = the_plan(sheet, map_out("Lair", "SHOPIFY"))
    assert p.rows == (2, 13) and [x.what for x in p.clashes] == ["Round inteiro"]


# --------------------------------------------------------------------------
# Espaço reservado e bloco novo
# --------------------------------------------------------------------------

def test_reserved_blocks_without_the_map_are_used_in_order():
    """(0.17.62) O espaço reservado do dia continua valendo, na ordem, mas pergunta antes: "as linhas livres podem ser de
    outras scrims" (analista, 28/12). O bloco do dia sem o mapa e com alguma coisa escrita também vira pergunta, em vez
    de o mapa abrir um bloco novo."""
    day = "2027-03-05"
    sheet = sheet_of(block("Cloud9", day, "Kafe", 1, WLS), *(block("Cloud9", day, tier=1) for _ in range(2)),
                     block("Shopify", day, tier=1), block("Cloud9", day, tier=1, rounds={4: {"Bomb": "Sala"}}))
    maps = [map_out(n, "CLOUD9") for n in ("Bank", "Kafe", "Clubhouse", "Villa")]
    bank, kafe, club, villa = shown = the_plan(sheet, *maps)
    ask = "o espaço reservado (linhas {}) tem o time e o dia, mas não o mapa: é o lugar deste mapa?"
    assert [(p.kind, p.rows, p.confirm, p.fresh) for p in shown] == [
        ("reservado", (14, 25), ask.format("14 a 25"), O.FRESH), ("existente", (2, 13), "", ""),
        ("reservado", (26, 37), ask.format("26 a 37"), O.FRESH),
        ("existente", (50, 61), 'as linhas 50 a 61 são de Cloud9 em 03/05 e estão sem o mapa (nelas está "Sala", em Bomb): é o lugar '
         "deste mapa?", O.FRESH)]
    fills = written(club.fills)
    assert all(fills[r, "Map"] == "Club" for r in range(26, 38))
    assert not {"Team Name", "Date"} & {t for _, t in fills}
    # (a bomb que ele já tinha digitado fica, e a do programa é mostrada como diferença)
    assert written(villa.fills)[50, "Map"] == "Villa" and (53, "Bomb") not in written(villa.fills)
    assert [(x.round, x.what, x.sheet) for x in villa.clashes] == [(4, "Bomb", "Sala")]
    # o sim é "é este bloco": o mesmo lugar e as mesmas células
    yes = O.plan(sheet, maps, yes={0, 2, 3})
    assert [(p.rows, p.confirm, p.agreed, p.fills) for p in yes] == [(q.rows, "", q.confirm, q.fills) for q in shown]
    # a outra saída ("é scrim nova, usar espaço novo"): o bloco novo depois de tudo, sem tocar em nenhum reservado
    new = O.plan(sheet, maps, fresh={3})[3]
    assert (new.kind, new.rows, new.confirm) == ("novo", (62, 73), "") and written(new.fills)[62, "Team Name"] == "Cloud9"


def test_reserved_block_with_the_links_of_another_map():
    day = "2027-03-05"
    sheet = sheet_of(block("Cloud9", day, tier=1, rounds={1: {"Round URL": link(40)}}),
                     block("Cloud9", day, tier=1, rounds={1: {"Round URL": link(1, slip=60)}}))
    p = O.plan(sheet, [map_out("Bank", "CLOUD9")])[0]
    assert (p.kind, p.rows, p.confirm, p.clashes) == ("reservado", (14, 25), "", [])


def test_new_block_goes_after_the_last_line_with_the_spelling_of_the_sheet():
    sheet = sheet_of(block("WildCard", "2027-01-05", "Bank", 2, WLS), block("Wildcard", "2027-02-05", "Bank", 3, WLS),
                     block("Shopify", "2027-03-01", "Kafe", 1, WLS))
    labs = map_out("Nighthaven Labs", "WILDCARD", results=WLS[:8])
    p = the_plan(sheet, labs, marked={0})                # (0.17.62: o vídeo marcado como scrim nova vai sem perguntar)
    assert (p.kind, p.rows, p.confirm, p.label) == ("novo", (38, 49), "", "Wildcard 03/05 Labs")
    fills = written(p.fills)
    for row in range(38, 50):                            # a chave vai nas 12 linhas, mesmo com 8 rounds lidos
        assert [fills[row, t] for t in ("Team Name", "Map", "Date")] == ["Wildcard", "Labs", "2027-03-05"]
    assert (45, "W OR L") in fills and (46, "W OR L") not in fills
    assert p.notes == ["o programa não tem os rounds 9 a 12"]        # (o Tier fica em branco, sem aviso: é dele)
    # sem a marca, o mesmo plano espera a resposta dele, e o sim quer dizer "é scrim nova"
    ask = the_plan(sheet, labs)
    assert (ask.kind, ask.rows, ask.label, ask.fills) == (p.kind, p.rows, p.label, p.fills)
    assert (ask.confirm, ask.fresh) == ("este mapa não está na planilha: é scrim nova?", O.ONLY_FRESH)
    for answer in (dict(yes={0}), dict(fresh={0}), dict(yes={0}, fresh={0})):
        said = O.plan(sheet, [labs], **answer)[0]
        assert (said.kind, said.rows, said.confirm, said.fills) == ("novo", (38, 49), "", p.fills)


def test_new_blocks_go_in_the_order_of_the_day():
    sheet = sheet_of(block("Shopify", "2027-03-01", "Kafe", 1, WLS))
    plans = the_plan(sheet, map_out("Bank", "SHOPIFY", "2027-03-09", video="b"),
                     map_out("Lair", "SHOPIFY", "2027-03-08", video="a"),
                     map_out("Labs", "SHOPIFY", "2027-03-08", video="a"))
    assert [p.rows[0] for p in plans] == [38, 14, 26]


def test_something_below_the_last_map_pushes_the_new_block_down():
    """(0.17.62) O bloco com alguma coisa escrita e sem time, dia nem mapa pode ser o deste mapa: vira pergunta (era só uma
    nota, e o bloco novo ia para depois dele sem perguntar). Com "é scrim nova", o bloco novo fica depois dele, como antes."""
    sheet = sheet_of(block("Shopify", "2027-03-01", "Kafe", 1, WLS), block(rounds={3: {"HIGHLIGHT": "ver"}}))
    for marked in ((), {0}):                             # (com a caixinha marcada ou não)
        p = the_plan(sheet, map_out("Bank", "SHOPIFY"), marked=marked)
        assert (p.kind, p.rows, p.fresh) == ("existente", (14, 25), O.FRESH)
        assert p.confirm == "as linhas 14 a 25 têm alguma coisa escrita, sem time, dia nem mapa (nelas está \"ver\", em HIGHLIGHT): é o lugar deste mapa?"
    p = the_plan(sheet, map_out("Bank", "SHOPIFY"), fresh={0})
    assert (p.kind, p.rows, p.confirm) == ("novo", (26, 37), "") and "a linha 16 tem alguma coisa preenchida" in p.notes[0]
    # as colunas de fórmula não contam
    sheet = sheet_of(block("Shopify", "2027-03-01", "Kafe", 1, WLS),
                     block(rounds={3: {"Atom 1vX": "x", "Ban 1 Nosso": "x"}}))
    p = the_plan(sheet, map_out("Bank", "SHOPIFY"))
    assert (p.kind, p.rows) == ("novo", (14, 25))


def test_no_free_lines():
    full = block("Shopify", "2027-03-01", "Kafe", 1, WLS)
    with pytest.raises(O.SheetProblem, match="não há mais linhas livres"):
        O.plan(sheet_of(full, spare=0), [map_out("Bank", "SHOPIFY")])
    with pytest.raises(O.SheetProblem, match="envie de novo depois"):       # (a aba tem mais linhas do que as lidas)
        O.plan(sheet_of(full, spare=0, maximo=900), [map_out("Bank", "SHOPIFY")])
    # o que cabe vai, o resto fica de fora com o motivo
    known, fits, out = the_plan(sheet_of(full, spare=1), map_out("Kafe", "SHOPIFY", "2027-03-01"),
                                map_out("Bank", "SHOPIFY"), map_out("Labs", "SHOPIFY"))
    assert (known.kind, fits.kind, out.kind, out.rows) == ("existente", "novo", "fora", None)
    assert "linhas livres" in out.notes[0] and not out.fills


def test_new_team_and_map_out_of_the_list_ask_first():
    sheet = sheet_of(block("Shopify", "2027-03-01", "Kafe", 1, WLS))
    team, place = the_plan(sheet, map_out("Bank", "=ACME +GAMING"), map_out("Oregon", "SHOPIFY", video="outra"))
    assert team.confirm == 'o time "ACME +GAMING" nunca apareceu na planilha, e é com esse nome que ele entra'
    assert written(team.fills)[team.rows[0], "Team Name"] == "ACME +GAMING"         # nunca começa como fórmula
    assert 'o mapa "Oregon" não está na lista' in place.confirm


def test_maps_in_doubt_do_not_leave_a_hole():
    """Os sem dúvida pegam as linhas antes; com ``yes``, o confirmado entra na próxima livre."""
    sheet = sheet_of(block("Shopify", "2027-03-01", "Kafe", 1, WLS))
    maps = [map_out("Bank", "ACME"), map_out("Lair", "ACME"),
            map_out("Bank", "SHOPIFY", results="LLLLLLWWWWWW", video="outra")]
    plans = the_plan(sheet, *maps, marked={2})           # (0.17.62: sem a marca, o bloco novo do 3º também pergunta)
    assert [(p.rows[0], bool(p.confirm)) for p in plans] == [(26, True), (38, True), (14, False)]
    written_now = sheet.apply(plans[2].fills)
    again = O.plan(written_now, maps, yes={1})
    assert [(p.rows[0], bool(p.confirm)) for p in again] == [(38, True), (26, False), (14, False)]
    assert "confirmado por você" in again[1].notes[0] and not again[2].fills


# --------------------------------------------------------------------------
# Qual bloco: o dia vizinho, os W/L, o time do título
# --------------------------------------------------------------------------

def test_neighbor_day():
    near = block("Five Fears", "2027-03-04", "Border", 1, WLS)
    p = the_plan(sheet_of(near), map_out())
    assert (p.kind, p.rows, p.confirm) == ("existente", (2, 13), "")          # os W/L batem: é a mesma partida
    assert p.notes[0] == "o dia da planilha é 03/04 e o do vídeo 03/05: os W/L batem"
    assert not {t for _, t in written(p.fills)} & {"Date", "Map", "Team Name"}
    # um W/L diferente ainda é a mesma; dois, ou sem W/L na planilha, pergunta
    assert not the_plan(sheet_of(block("Five Fears", "2027-03-06", "Border", 1, "L" + WLS[1:])), map_out()).confirm
    p = the_plan(sheet_of(block("Five Fears", "2027-03-06", "Border", 1, "LW" + WLS[2:])), map_out())
    assert p.rows == (2, 13) and p.confirm
    p = the_plan(sheet_of(block("Five Fears", "2027-03-04", "Border", 1)), map_out())
    assert p.rows == (2, 13) and "em 03/04 (linhas 2 a 13), e o vídeo é de 03/05" in p.confirm
    # W/L de outra partida: bloco novo, com a pergunta
    p = the_plan(sheet_of(block("Five Fears", "2027-03-04", "Border", 1, "LWLLWWLWLWLL")), map_out())
    assert (p.kind, p.rows) == ("novo", (14, 25)) and "linhas 2 a 13" in p.confirm
    # o bloco do dia certo vale mais que o do vizinho
    p = the_plan(sheet_of(near, block("Five Fears", "2027-03-05", "Border", 1)), map_out())
    assert (p.rows, p.confirm) == ((14, 25), "")
    # o espaço reservado do dia vale mais que o vizinho sem os W/L, mas pergunta; o reservado do dia vizinho também
    p = the_plan(sheet_of(block("Five Fears", "2027-03-04", "Border", 1), block("Five Fears", "2027-03-05", tier=1)),
                 map_out())
    assert (p.kind, p.rows) == ("reservado", (14, 25)) and p.confirm
    p = the_plan(sheet_of(block("Five Fears", "2027-03-06", tier=1)), map_out())
    assert p.kind == "reservado" and "é do dia 03/06" in p.confirm


def test_many_different_results_may_be_another_match():
    p = the_plan(sheet_of(block("Five Fears", "2027-03-05", "Border", 1, "LWL" + WLS[3:])), map_out())
    assert p.confirm == "a planilha é diferente do programa em 3 W/L (rounds 1 a 3): pode ser outra partida"
    assert the_plan(sheet_of(block("Five Fears", "2027-03-05", "Border", 1, "LW" + WLS[2:])), map_out()).confirm
    assert not the_plan(sheet_of(block("Five Fears", "2027-03-05", "Border", 1, "L" + WLS[1:])), map_out()).confirm


@pytest.mark.parametrize("results, rounds, program, why", [
    # poucos W/L na planilha: um diferente em três já conta
    ("LLW", {}, {}, "1 W/L (round 1)"),
    ("WLW", {}, {}, ""),
    ("LLWWL", {}, {}, ""),
    # os lados, os duelos e os links também dizem de qual partida é o bloco
    (WLS, {n: {"Side": "Defesa"} for n in (1, 2, 3)}, {}, "3 lados (rounds 1 a 3)"),
    (WLS, {n: {"Side": "Defesa"} for n in (1, 2)}, {}, ""),
    ("", {n: {"OPK OR OPD": "OPD", "Nome": "Atom"} for n in (1, 2, 5)}, {}, "3 primeiros duelos (rounds 1, 2 e 5)"),
    ("", {n: {"OPK OR OPD": "OPD", "Nome": "Atom"} if n < 4 else {"OPK OR OPD": "OPK", "Nome": "Gomez"}
          for n in range(1, 8)}, {}, ""),
    # os W/L já provam que é a partida: foi o programa que leu mal os duelos (imagem ruim)
    (WLS, {n: {"OPK OR OPD": "OPD", "Nome": "Atom"} for n in range(1, 13)}, {}, ""),
    ("", {n: {"Round URL": link(n, slip=4000)} for n in (1, 2, 3)}, {}, "3 links (rounds 1 a 3)"),
    ("", {1: {"Round URL": link(1, slip=4000)}}, {}, ""),
    ("", {n: {"Round URL": link(n, slip=4000 if n < 3 else 0)} for n in range(1, 6)}, {}, "")])
def test_what_says_that_the_block_is_of_another_match(results, rounds, program, why):
    """O dia do título trocado, ou o nome do mapa: nada vai para o bloco sem ele olhar."""
    p = the_plan(sheet_of(block("Five Fears", "2027-03-05", "Border", 1, results, rounds)), map_out(**program))
    wanted = f"a planilha é diferente do programa em {why}: pode ser outra partida" if why else ""
    assert (p.kind, p.rows, p.confirm) == ("existente", (2, 13), wanted)


def test_block_without_any_result_gets_a_note():
    day = ("Five Fears", "2027-03-05", "Border", 1)
    note = "as linhas 2 a 13 não tinham nenhum W/L para conferir se é mesmo esta partida"
    assert note in the_plan(sheet_of(block(*day)), map_out()).notes
    # com um link do mesmo vídeo no lugar certo, não é preciso
    p = the_plan(sheet_of(block(*day, rounds={2: {"Round URL": link(2)}})), map_out())
    assert not p.confirm and note not in p.notes


def test_same_results_on_the_day_in_another_map_ask_before_a_new_block():
    """O nome do mapa lido errado criava um bloco novo ao lado do que ele já tinha preenchido."""
    sheet = sheet_of(block("Five Fears", "2027-03-05", "Border", 1, WLS))
    p = the_plan(sheet, map_out("Bank"))
    assert p.kind == "novo" and p.confirm == (
        "a planilha tem Border contra Five Fears nesse dia (linhas 2 a 13) com os mesmos W/L: o nome do mapa está certo?")
    # o Border também está no envio: o Bank é outra partida que terminou igual
    bank, border = the_plan(sheet, map_out("Bank"), map_out(), marked={0})      # (0.17.62: sem a marca, pergunta)
    assert (bank.kind, bank.confirm, border.rows, border.confirm) == ("novo", "", (2, 13), "")
    # outros W/L, ou outro time: outra partida
    assert not the_plan(sheet, map_out("Bank", results="LW" + WLS[2:]), marked={0}).confirm


def test_a_full_map_does_not_ask_again():
    """Já está tudo lá: a dúvida vira nota, e não há o que confirmar."""
    day = "2027-03-05"
    sheet = sheet_of(block("Five Fears", day, "Border", 1, WLS), block("Five Fears", day, "Border", 1, WLS))
    first = O.plan(sheet, [map_out()])[0]
    assert "mais de um bloco" in first.confirm and first.fills
    again = O.plan(sheet.apply(first.fills), [map_out()])[0]
    assert (again.rows, again.confirm, again.fills, again.clashes) == (first.rows, "", [], [])
    assert first.confirm in again.notes


def test_two_blocks_of_the_same_map_on_the_day():
    other = "LLLLLLWWWWWW"
    day = ("Five Fears", "2027-03-05", "Border", 1)
    assert the_plan(sheet_of(block(*day, other), block(*day, WLS)), map_out()).rows == (14, 25)
    p = the_plan(sheet_of(block(*day, other), block(*day)), map_out())        # o outro é de outra partida
    assert (p.rows, p.confirm) == ((14, 25), "")
    p = the_plan(sheet_of(block(*day), block(*day)), map_out())
    assert p.rows == (2, 13) and "mais de um bloco" in p.confirm


def test_same_map_twice_in_a_video_are_two_matches():
    sheet = sheet_of(block("Five Fears", "2027-03-05", "Border", 1, WLS))
    second = map_out(results="LLLLLLWWWWWW", changes={n: {"url": link(n, slip=9000)} for n in range(1, 13)})
    first, other = the_plan(sheet, map_out(), second)
    assert (first.rows, first.confirm) == ((2, 13), "")
    assert (other.kind, other.rows) == ("novo", (14, 25)) and "mais de um Border" in other.confirm
    # o mesmo vídeo analisado em dois conjuntos é a mesma partida
    first, again = the_plan(sheet, map_out(), map_out(changes={1: {"op": ("OPD", "Atom")}}))
    assert again.rows == (2, 13) and not again.confirm and [x.what for x in again.clashes] == ["Primeiro duelo"]


def test_two_videos_of_the_same_match():
    """Grade e tela única: o segundo completa o que faltou e o que é diferente diz de que vídeo veio."""
    sheet = sheet_of(block("Shopify", "2027-03-01", "Kafe", 1, WLS))
    grid = map_out("Bank", "SHOPIFY", video="grade", changes={
        2: {"op": None}, 3: {"kills": None, "died": None, "obj": None}})
    solo = map_out("Bank", "SHOPIFY", video="tela única", changes={
        1: {"kills": {"Atom": 2, "GMZ": 1, "Hotancold": 1}}, 4: {"url": link(4, "outrovideo1")}})
    first, second = the_plan(sheet, grid, solo)
    assert (first.kind, second.kind, first.rows, second.rows) == ("novo", "existente", (14, 25), (14, 25))
    assert written(second.fills) == {
        (15, "OPK OR OPD"): "OPK", (15, "Nome"): "Gomez", **{(16, f"{w} Kills"): 0 for w in O.PLAYERS},
        (16, "Atom Kills"): 2, (16, "GMZ Kills"): 1, (16, "Kason Died"): True}
    # (o Objetivo do round 3, que a grade não leu, é o "ninguém" da tela única: não ganha "?")
    assert not [k for k in written(first.fills) if k[0] == 16 and k[1].endswith(("Objetive", "Objetivo"))]
    assert [(x.round, x.what, x.note) for x in second.clashes] == [
        (1, "Kills", 'preenchido agora pelo vídeo "grade"'),
        (4, "Round URL", 'preenchido agora pelo vídeo "grade"')]


def test_two_videos_of_a_match_of_a_new_team_wait_together():
    sheet = sheet_of(block("Shopify", "2027-03-01", "Kafe", 1, WLS))
    first, second = O.plan(sheet, [map_out("Bank", "ACME", video="grade"), map_out("Bank", "ACME", video="tela única")])
    assert first.rows == second.rows == (14, 25) and first.confirm
    assert 'no mesmo bloco do vídeo "grade"' in second.confirm


def test_opponent_of_the_title_that_is_not_the_one_in_the_sheet():
    day = "2027-03-05"
    sheet = sheet_of(block("Arial Arise", day, "Border", 2, WLS), block("Arial Arise", day, "Bank", 2))
    # nome parecido: com os W/L batendo não há dúvida; sem eles, pergunta
    sure, ask = the_plan(sheet, map_out(team="Arial"), map_out("Bank", "Arial"))
    assert (sure.rows, sure.confirm) == ((2, 13), "") and 'parece ser "Arial Arise"' in ask.confirm
    # nome que não parece com nada: casou pelo dia e pelo mapa, sempre pergunta
    plans = the_plan(sheet, map_out(team="xpto"), map_out("Bank", "xpto"))
    assert [p.rows for p in plans] == [(2, 13), (14, 25)]
    assert all("casou pelo dia e pelo mapa" in p.confirm for p in plans)
    # um time conhecido no título, mas o mapa do dia com os mesmos W/L é contra outro
    p = the_plan(sheet, map_out(team="SHOPIFY"))
    assert p.rows == (2, 13) and "casou pelo dia, pelo mapa e pelos W/L" in p.confirm
    # ... e, sem os W/L para saber, o bloco de outro time nunca é o lugar: é o espaço novo, com a confirmação
    p = the_plan(sheet, map_out("Bank", "SHOPIFY"))
    assert (p.kind, p.rows, p.fresh) == ("novo", (26, 37), O.ONLY_FRESH)
    assert p.confirm == ("a planilha tem Bank em 03/05 contra Arial Arise (linhas 14 a 25), e os W/L não dizem que é outra "
                         "partida: o adversário do título está certo?; o time \"SHOPIFY\" nunca apareceu na planilha, e é com esse nome "
                         "que ele entra")


def test_title_without_the_opponent():
    day = "2027-03-05"
    sheet = sheet_of(block("Falcons", day, "Border", 1, WLS), block("Falcons", day, "Bank", 1),
                     block("Shopify", day, "Lair", 1), block("Falcons", day, "Lair", 1))
    border, bank, lair, kafe = the_plan(sheet, *(map_out(n, "") for n in ("Border", "Bank", "Lair", "Kafe")))
    assert (border.rows, border.confirm) == ((2, 13), "")
    assert bank.rows == (14, 25) and "o título do vídeo não diz o adversário" in bank.confirm
    assert lair.kind == kafe.kind == "fora"
    assert "contra mais de um time (Shopify, Falcons)" in lair.notes[0] and "não tem Kafe em 03/05" in kafe.notes[0]


def test_same_results_on_another_day_ask_before_a_new_block():
    p = the_plan(sheet_of(block("Five Fears", "2027-02-05", "Border", 1, WLS)), map_out())
    assert p.kind == "novo" and "com os mesmos W/L: pode ser a mesma partida" in p.confirm


def test_block_without_the_date_or_with_loose_lines():
    p = the_plan(sheet_of(block("Five Fears", "", "Border", 1)), map_out())
    assert p.kind == "existente" and "estão sem a data" in p.confirm and written(p.fills)[2, "Date"] == "2027-03-05"
    # só o time (uma gravação que o Google cortou no meio): não faz outro bloco embaixo
    p = the_plan(sheet_of(block("Five Fears")), map_out())
    assert (p.kind, p.rows) == ("existente", (2, 13)) and "têm o time mas estão sem o mapa e a data" in p.confirm
    loose = block("Five Fears", "2027-03-05", "Border", 1, WLS)[:11]           # faltou a linha do round 12
    p = the_plan(sheet_of(loose), map_out())
    assert p.kind == "fora" and "linhas 2 a 12" in p.notes[0] and not p.fills


@pytest.mark.parametrize("change, why", [
    ({"map": "Mapa 3"}, "o nome do mapa não foi lido"), ({"date": None}, "o vídeo não tem data"),
    ({"rounds": ()}, "nenhum round"), ({"problem": "a planilha.xlsx não abriu"}, "não abriu"),
    ({"rounds": tuple(round_out(n) for n in range(1, 14))}, "tem o round 13"),
    ({"rounds": (round_out(1), round_out(1))}, "numeração repetida")])
def test_maps_that_stay_out(change, why):
    sheet = sheet_of(block("Five Fears", "2027-03-05", "Border", 1))
    p = O.plan(sheet, [dataclasses.replace(map_out(), **change)])[0]
    assert (p.kind, p.rows, p.fills, p.clashes) == ("fora", None, [], []) and why in p.notes[0]


def test_apply_refuses_what_changed_after_the_reading():
    sheet = sheet_of(block("Five Fears", "2027-03-05", "Border", 1))
    p = O.plan(sheet, [map_out()])[0]
    now = sheet.apply([O.Cell(2, COL["Side"] + 1, "Side", "", "Defesa")])
    with pytest.raises(O.SheetProblem, match="mudou depois da leitura"):
        now.apply(p.fills)
    assert sheet.get(2, "side") == ""                    # a planilha lida não muda


# --------------------------------------------------------------------------
# Os personagens ("Atom OP" a "Kas OP")
# --------------------------------------------------------------------------

def picks_of(p, row):
    """O que o plano põe nas cinco colunas na linha ("-" = nada)."""
    cells = written(p.fills)
    return [cells.get((row, title), "-") for title in OPS]


def full_block(rounds=None):
    """O Border do pedido, com tudo o que não é personagem já preenchido: só eles aparecem no plano."""
    base = {"Bomb": BOMB, "OPK OR OPD": "OPK", "Nome": "Gomez", "Atom Kills": 2, "GMZ Kills": 1, "Hotancold Kills": 0,
            "Spiritz Kills": 0, "Kason Kills": 0, "Kason Died": True}
    return block("Five Fears", "2027-03-05", "Border", 1, WLS, {
        n: {**base, "Round URL": link(n), **(rounds or {}).get(n, {})} for n in range(1, 13)})


def test_the_picks_go_to_the_blank_cells_with_the_sigla():
    sheet = sheet_of(full_block({2: dict(zip(OPS, ("?", "?", "", "", "")))}))
    p = the_plan(sheet, map_out(picks=FIVE))
    assert written(p.fills) == {(row, title): pick for row in range(2, 14) for title, pick in zip(OPS, FIVE.values())}
    assert not p.clashes and not p.notes


def test_what_he_wrote_is_a_question_only_when_it_is_another_character():
    """Uma pergunta por round, só com os que mudam; o igual (com qualquer maiúscula) não aparece, e o vazio ao lado é
    preenchido sozinho."""
    his = {3: dict(zip(OPS, ("MIR", "ela", "", " Smo", "sen")))}
    p = the_plan(sheet_of(full_block(his)), map_out(picks=FIVE))
    assert picks_of(p, 4) == ["-", "-", "smo", "-", "-"]
    [x] = p.clashes
    assert (x.round, x.what, x.sheet, x.program, x.url) == (
        3, "Personagens", "GMZ ela, Spiritz Smo, Kason sen", "GMZ aza, Spiritz sol, Kason sent", link(3))
    assert written(x.cells) == {(4, "Gomez OP"): "aza", (4, "Spi OP"): "sol", (4, "Kas OP"): "sent"}
    # (os outros do round têm que continuar como estavam: a pergunta é o round, com o que foi preenchido agora)
    assert {(c.column, c.before, c.after) for c in x.same} == {("Atom OP", "MIR", "MIR"), ("Hot OP", "smo", "smo")}


def test_a_pick_the_program_does_not_know_gets_the_question_mark():
    """Visto em dúvida, ou sem leitura num mapa em que o programa procurou: "?" para ele achar. Nunca em cima do que ele
    escreveu."""
    two = {who: FIVE[who] for who in ("Atom", "GMZ")}
    changes = {2: {"picks": two, "unsure": frozenset({"pick:Hotancold"})}, 3: {"picks": {}}, 4: {"picks": {}}}
    p = the_plan(sheet_of(full_block({4: dict(zip(OPS, ("jag", "", "?", "ELA", "")))})), map_out(picks=FIVE, changes=changes))
    assert picks_of(p, 3) == ["mir", "aza", "?", "?", "?"] and picks_of(p, 4) == ["?"] * 5
    assert picks_of(p, 5) == ["-", "?", "-", "-", "?"] and not p.clashes
    assert p.notes == ['pus "?" em algum personagem dos rounds 2 a 4: confira no vídeo']
    # basta um "?" num round para se saber que o programa procurou
    p = the_plan(sheet_of(full_block()), map_out(changes={7: {"unsure": frozenset({"pick:Kason"})}}))
    assert all(picks_of(p, row) == ["?"] * 5 for row in range(2, 14))


def test_the_folder_of_an_old_version_sends_no_pick_at_all():
    """Sem nenhum personagem no mapa, a versão não os lia: nem "?" vai, e nada muda no resto."""
    blocks = (block("Shopify", "2027-03-01", "Bank", 1, WLS), block("Five Fears", "2027-03-05", "Border", 1, WLS))
    for script in (2, 3):
        p = the_plan(sheet_of(*blocks, versao=script), map_out(bomb=""))
        assert p.fills and not any(c.pick for c in p.fills) and not p.clashes
        assert not any("personage" in note for note in p.notes)


def test_the_picks_only_go_with_the_new_script():
    """O código do Google de antes recusa o envio inteiro se vier uma coluna que ele não conhece: com ele, tudo igual, só
    sem os personagens."""
    his = {3: {"Atom OP": "ela"}, 5: {"W OR L": "Not Played"}, 6: {"Bomb": "(Border) Vents"}}
    blocks = block("Shopify", "2027-03-01", "Bank", 1, WLS), block("Five Fears", "2027-03-05", "Border", 1, WLS, his)
    ours = map_out(changes={4: {"picks": {}}}, picks=FIVE)
    new = O.plan(sheet_of(*blocks, versao=3), [ours])[0]
    assert any(c.pick for c in new.fills) and {x.what for x in new.clashes} == {"Personagens", "Round inteiro", "Bomb"}
    for script in (0, 1, 2):
        old = O.plan(sheet_of(*blocks, versao=script), [ours])[0]
        assert old.fills == [c for c in new.fills if not c.pick]
        assert [(x.what, x.round, x.cells) for x in old.clashes] == [
            (x.what, x.round, tuple(c for c in x.cells if not c.pick)) for x in new.clashes if x.what != "Personagens"]


def test_the_picks_follow_the_rules_of_the_round():
    """Round fora do vídeo: nada. "Not Played" que o programa tem: vão com o round inteiro, e o "?" não troca nem o que
    ele escreveu; "Not in the VOD" dos dois lados: nada."""
    held = {title: "Not in the VOD" for title in ("W OR L", "OPK OR OPD", "Nome")}
    his = {2: {"W OR L": "Not Played", "Atom OP": "MIR", "Gomez OP": "ela", "Hot OP": "doc", "Spi OP": "Not Played"},
           3: held, 4: {"W OR L": "Not Played", "Atom OP": "Not Played"}}
    out = {"in_video": False}
    ours = map_out(picks=FIVE, changes={1: {"in_video": False}, 3: out, 4: out,
                                        2: {"picks": {who: FIVE[who] for who in ("Atom", "GMZ", "Spiritz")}}})
    p = the_plan(sheet_of(full_block(his)), ours)
    assert [picks_of(p, row) for row in range(2, 6)] == [["-"] * 5] * 4 and picks_of(p, 6) == list(FIVE.values())
    whole = {x.round: written(x.cells) for x in p.clashes}
    assert {t: v for (_, t), v in whole[2].items() if t in OPS} == {"Gomez OP": "aza", "Spi OP": "sol", "Kas OP": "?"}
    assert {t: v for (_, t), v in whole[4].items() if t in OPS} == {"Atom OP": ""}      # (só o "Not Played" sai)
    assert {x.what for x in p.clashes} == {"Round inteiro"} and 3 not in whole


def test_the_picks_alone_do_not_make_a_round():
    """A linha só com os personagens não é uma linha preenchida (o próximo mapa entra ali), nem um round que ele já pôs."""
    lone = dict(zip(OPS, FIVE.values()))
    empty = block(rounds={n: lone for n in range(1, 13)})
    sheet = sheet_of(block("Shopify", "2027-03-01", "Bank", 1, WLS), empty)
    assert (sheet.last_filled, sheet.next_free(), sheet.filled_rounds) == (13, 14, 12)
    assert the_plan(sheet, map_out(team="SHOPIFY", picks=FIVE)).rows == (14, 25)
    # espaço reservado com os personagens: continua reservado
    bare = sheet_of(block("Five Fears", "2027-03-05", rounds={n: lone for n in range(1, 13)}))
    assert bare.blocks[0].bare and the_plan(bare, map_out(picks=FIVE)).kind == "reservado"
    # sem kill nem morte dele, as kills são do programa: nenhuma pergunta
    p = the_plan(sheet_of(block("Five Fears", "2027-03-05", "Border", 1, WLS, {3: lone})), map_out(picks=FIVE))
    assert written(p.fills)[4, "Atom Kills"] == 2 and not p.clashes


def test_a_pick_column_with_a_formula_is_left_alone():
    """O script do Google diz onde há fórmula: a coluna (fórmula na linha 2) ou a célula ficam de fora, com o aviso."""
    his = {3: {"Spi OP": "ela", "Kas OP": "ela"}}
    formulas = [[2, COL["Atom\nOP"] + 1], [4, COL["Spi\nOP"] + 1]]
    p = the_plan(sheet_of(full_block(his), formulas=formulas), map_out(picks=FIVE, changes={5: {"picks": {}}}))
    assert not any(title == "Atom OP" for _, title in written(p.fills)) and picks_of(p, 6) == ["-", "?", "?", "?", "?"]
    [x] = p.clashes
    assert (x.sheet, x.program) == ("Kason ela", "Kason sent") and [c.column for c in x.cells] == ["Kas OP"]
    assert "não escrevi em Atom OP, Spi OP: a célula tem uma fórmula" in p.notes


def test_a_pick_column_that_is_not_there_does_not_stop_the_rest():
    data = reply(full_block({1: {"Bomb": ""}}))
    for change in ("Gomez\nOP", "Atom\n1vX"):              # um título que mudou; dois iguais
        header = [("Outra coisa" if "1vX" not in change else "Gomez OP") if h == change else h for h in HEADER]
        sheet = O.Sheet.from_reply(dict(data, cabecalho=header))
        assert sheet.missing_picks == ["Gomez OP"]
        p = O.plan(sheet, [map_out(picks=FIVE)])[0]
        assert {t for _, t in written(p.fills)} == {"Bomb", *OPS} - {"Gomez OP"}


def test_two_videos_of_the_match_with_the_picks():
    """Um não sabe, o outro sabe: vale o que sabe, nos dois sentidos. Os dois sabem e discordam: pergunta."""
    some = {3: {"picks": {**FIVE, "Atom": "jag"}}, 4: {"picks": {who: FIVE[who] for who in ("GMZ", "Kason")}}}
    for one, two in (({}, some), (some, {})):
        maps = [map_out(video="grade", picks=FIVE, changes=one), map_out(video="tela", picks=FIVE, changes=two)]
        first, second = the_plan(sheet_of(full_block()), *maps)
        cells = {**written(first.fills), **written(second.fills)}
        assert [cells[5, title] for title in OPS] == list(FIVE.values())
        [x] = second.clashes
        assert (x.round, x.what, {x.sheet, x.program}) == (3, "Personagens", {"Atom mir", "Atom jag"})
        assert x.note == 'preenchido agora pelo vídeo "grade"' and not first.clashes


def test_the_answers_do_not_read_the_picks():
    """A planilha também é o gabarito: as colunas dos personagens não podem parecer as dos kills."""
    from r6rounds.answers import _kill_header

    found = _kill_header([*OPS, *HEADER])                 # (mesmo antes delas: vale o primeiro título que serve)
    assert found and min(found.values()) >= len(OPS)


# --------------------------------------------------------------------------
# Os mapas do programa
# --------------------------------------------------------------------------

def _played():
    maps = _maps(("WL?", "Nighthaven Labs"), ("LW", None))
    labs = maps[0]
    labs.rounds[0].kills = KF.RoundKills({"GMZ": 2}, {"Atom"}, [KF.FeedEvent(10.0, "kill", "GMZ", 1, 4)],
                                         ("GMZ", "plant"))
    labs.rounds[1].kills = KF.RoundKills({}, set(), [], (None, "defuse"))
    labs.rounds[2].before_recording = True
    labs.rounds[0].bomb, labs.rounds[1].bomb = "(Labs) CCTV", "(Lair) Lab"        # (a 2ª não é do mapa: não vai)
    return maps


def _check_labs(labs):
    first, second, third = labs.rounds
    assert (labs.opponent, labs.date, labs.map) == ("FIVE FEARS", "2027-03-05", "Labs")
    assert (first.round, first.result, first.op, first.in_video) == (1, "W", ("OPK", "Gomez"), True)
    assert first.kills == {"Atom": 0, "GMZ": 2, "Hotancold": 0, "Spiritz": 0, "Kason": 0}
    assert first.died == who("Atom") and first.obj == who("GMZ")
    assert [r.bomb for r in labs.rounds] == ["(Labs) CCTV", "", ""]
    assert second.op is None and second.obj is None and second.kills == dict.fromkeys(O.PLAYERS, 0)
    assert (third.result, third.in_video, third.kills, third.obj) == ("", False, None, None)


def test_maps_from_the_result_in_the_window(tmp_path):
    source = VideoSource(tmp_path / "v.mp4", "vs 5F 3/5", VIDEO, date="2027-03-05")
    labs, unnamed = O.maps_from_result(JobResult(source, _played(), tmp_path))
    _check_labs(labs)
    assert labs.video == "vs 5F 3/5" and unnamed.map == "Mapa 2"
    assert all(r.url.startswith(f"https://www.youtube.com/watch?v={VIDEO}&t=") for r in labs.rounds[:2])


def test_maps_from_a_folder(tmp_path):
    older = VideoSource(tmp_path / "v.mp4", "vs 5F 3/5", VIDEO, date="2027-03-05")
    newer = VideoSource(tmp_path / "w.mp4", "SR 3/9", "zzzzzzzzzzz", date="2027-03-09")
    a, b, c = (tmp_path / "res" / name for name in (f"z_{VIDEO}", "conjunto/a_zzzzzzzzzzz", "ruim_00000000000"))
    for folder in (a, b, c):
        folder.mkdir(parents=True)
    write_sheet(_played(), a / "planilha.xlsx", older)
    write_sheet(_maps(("WWL", "Bank"), ("LL", "Bank")), b / "planilha.xlsx", newer)
    (c / "planilha.xlsx").write_bytes(b"PK\x03\x04 cortado")
    broken, labs, unnamed, bank, again = O.maps_from_folder(tmp_path / "res")
    _check_labs(labs)
    assert labs.video == a.name and unnamed.map == "Mapa 2"
    # (os mapas do dia mais antigo primeiro; o mesmo mapa duas vezes seguidas são dois)
    assert [(m.opponent, m.date, m.map, len(m.rounds)) for m in (bank, again)] == [
        ("SHOPIFY", "2027-03-09", "Bank", 3), ("SHOPIFY", "2027-03-09", "Bank", 2)]
    sheet = sheet_of(block("Five Fears", "2027-03-05", "Labs", 1))
    plans = O.plan(sheet, [broken, labs])
    assert plans[0].kind == "fora" and plans[0].label == c.name and "não abriu" in plans[0].notes[0]
    assert plans[1].kind == "existente" and written(plans[1].fills)[2, "GMZ Objetive"] is True


def test_old_folder_gets_the_links_from_what_is_saved(tmp_path, monkeypatch):
    """Pasta de antes da coluna "Link do round": ``inicio_round.folder_links``, com o nome do mapa de qualquer jeito."""
    from r6rounds import inicio_round

    folder = tmp_path / f"v_{VIDEO}"
    folder.mkdir()
    write_sheet(_played(), folder / "planilha.xlsx", VideoSource(tmp_path / "v.mp4", "vs 5F 3/5", date="2027-03-05"))
    monkeypatch.setattr(inicio_round, "folder_links", lambda _: {("Nighthaven Labs", 1): link(1), ("Labs", 2): link(2)})
    assert [r.url for r in O.maps_from_folder(folder)[0].rounds] == [link(1), link(2), ""]

    def broken(_):
        raise KeyError("leituras de outra versão")

    monkeypatch.setattr(inicio_round, "folder_links", broken)
    assert [r.url for r in O.maps_from_folder(folder)[0].rounds] == ["", "", ""]


def test_an_old_folder_with_six_kills_in_a_round_does_not_reach_the_sheet():
    """Regra do analista (22/12): nenhum round tem mais de 5 kills do time. A pasta de uma versão antiga com 6 não manda
    nem os kills nem as mortes daquele round; o resto dele vai, com o aviso."""
    from r6rounds.report import SheetRow

    def out(atom):
        row = SheetRow(1, "Border", "W", "Five Fears", "2027-03-05", kills=(str(atom), "FALSE", "2", "TRUE", "1", "FALSE",
                       "0", "FALSE", "1", "FALSE"), op_name="Atom", op_kind="OPK")
        return O._round_out(row, "", 1)

    ok, bad = out(1), out(2)
    assert sum(ok.kills.values()) == 5 and ok.died["GMZ"] and not ok.doubt
    assert bad.kills is None and bad.died is None and bad.op == ("OPK", "Atom")
    assert bad.doubt == "6 kills do time no round (o máximo é 5): kills e mortes não enviados"


@pytest.mark.parametrize("doubt, unsure", [
    (DOUBT, True), ("round ganho por eliminação com 4 kills (falta 1; o feed ficou sem leitura de 12:03 a 12:09)", True),
    ("round perdido por eliminação com 5 kills do time", True), ("", False),
    ("kills pelo TAB: Atom 2 (o feed leu 1)", False),
    ("round ganho por eliminação com 4 kills: um adversário saiu do jogo em 1:53:59", False),
    ("o começo do round não está no vídeo (a gravação começou no meio dele): kills e primeiro duelo só do que aparece",
     False)])
def test_only_a_count_that_does_not_close_puts_the_kills_in_doubt(doubt, unsure):
    from r6rounds.report import SheetRow

    row = SheetRow(1, "Border", "?", "Five Fears", "2027-03-05", kills=("2", "FALSE", "1", "TRUE") + ("0", "FALSE") * 3,
                   kill_doubt=doubt, obj=("?",) * 5, bomb="?")
    r = O._round_out(row, "", 1)
    assert r.unsure == {"result", "bomb", "obj"} | ({"kills"} if unsure else set())
    assert (r.result, r.bomb, r.obj, r.kills["Atom"]) == ("", "", None, 2)


def test_the_bomb_in_doubt_is_not_a_bomb():
    """O "?" da bomb (``bombsite.DOUBT``) é como não lida: vira o "?" de quem vai conferir, nunca o nome de um lugar."""
    from r6rounds.bombsite import DOUBT

    assert O._bomb(DOUBT, "Border") == O._bomb("", "Border") == ""
    assert O._bomb("(Border) Armory", "Border") == "(Border) Armory" and O._bomb("(Villa) Maps", "Border") == ""


def test_the_picks_of_a_sheet_of_the_program():
    """A sigla ou o nome inteiro (uma versão de teste); o "?" e o que não é um personagem não são lidos, e o "?" fica
    como dúvida."""
    from r6rounds.report import SheetRow

    row = SheetRow(1, "Border", "W", "Five Fears", "2027-03-05", picks=("mir", "Jäger", "?", "", "isso não"))
    r = O._round_out(row, "", 1)
    assert r.picks == {"Atom": "mir", "GMZ": "jag"} and r.unsure == {"pick:Hotancold"}
    assert O._round_out(row._replace(picks=()), "", 1).picks == {}
    assert O._with_unread(r, (r,)).unsure == {"pick:Hotancold", "pick:Spiritz", "pick:Kason"}


def test_the_picks_come_from_the_window_and_from_the_folder(tmp_path):
    from r6rounds.personagens import SENS

    maps = _played()
    maps[0].rounds[0].picks = {"Atom": "MIR", "GMZ": "SEN", "Hotancold": SENS, "Kason": "?"}
    source = VideoSource(tmp_path / "v.mp4", "vs 5F 3/5", VIDEO, date="2027-03-05")
    folder = tmp_path / f"v_{VIDEO}"
    folder.mkdir()
    write_sheet(maps, folder / "planilha.xlsx", source)
    for labs in (O.maps_from_result(JobResult(source, maps, tmp_path))[0], O.maps_from_folder(folder)[0]):
        assert [r.picks for r in labs.rounds] == [{"Atom": "mir", "GMZ": "sent", "Hotancold": "sen"}, {}, {}]
        assert labs.rounds[0].unsure == {"pick:Kason"}


def test_what_one_video_knows_serves_the_other():
    """A grade não soube o Atom, e a tela única soube: a grade não põe "?" nem manda conferir. A pasta de uma versão que não
    lia personagem não aprende nada, nem põe "?" no round que só ela tem."""
    some = {3: {"picks": {who: FIVE[who] for who in ("GMZ", "Kason")}, "unsure": frozenset({"pick:Atom"})}}
    grid, solo = map_out(video="grade", picks=FIVE, changes=some), map_out(video="tela", picks=FIVE)
    first, second = the_plan(sheet_of(full_block()), grid, solo)
    assert picks_of(first, 4) == list(FIVE.values()) and picks_of(second, 4) == ["-"] * 5
    assert not any("personage" in note for p in (first, second) for note in p.notes)
    # também no round inteiro que ele tinha deixado de fora
    [x] = the_plan(sheet_of(full_block({3: {"W OR L": "Not Played"}})), grid, solo)[0].clashes
    assert [written(x.cells)[4, title] for title in OPS] == list(FIVE.values())
    old, new = the_plan(sheet_of(full_block()), map_out(video="grade"), map_out(video="tela", picks=FIVE,
                                                                               changes={2: {"in_video": False}}))
    assert not any(c.pick for c in old.fills) and picks_of(new, 3) == ["-"] * 5 and picks_of(new, 4) == list(FIVE.values())


def test_two_players_with_the_same_pick_are_said():
    """Não existe: um dos dois está errado. A célula vazia é preenchida, e a janela manda conferir o round no vídeo; na troca
    que daria nisso, quem diz é a pergunta."""
    blind = {2: {"picks": {who: pick for who, pick in FIVE.items() if who != "Atom"}}}
    said = "round 2: Atom e GMZ ficam com o mesmo personagem (aza): confira no vídeo"
    p = the_plan(sheet_of(full_block({2: {"Atom OP": "AZA"}})), map_out(picks=FIVE, changes=blind))
    assert picks_of(p, 3) == ["-", "aza", "smo", "sol", "sent"] and p.notes == [said] and p.check == {3} and not p.clashes
    # os dois vídeos, cada um com o seu
    one = {2: {"picks": {"Atom": "aza", "Kason": FIVE["Kason"]}}}
    first, _ = the_plan(sheet_of(full_block()), map_out(video="grade", picks=FIVE, changes=one),
                        map_out(video="tela", picks=FIVE, changes=blind))
    assert said in first.notes
    # a troca que ele ainda vai aceitar
    p = the_plan(sheet_of(full_block({2: {"Atom OP": "aza", "Gomez OP": "ela"}})), map_out(picks=FIVE, changes=blind))
    [x] = p.clashes
    assert (x.sheet, x.program) == ("GMZ ela", "GMZ aza") and not p.notes and not p.check
    assert x.note == "com a troca, Atom e GMZ ficam com o mesmo personagem (aza): confira no vídeo"
    # a que resolve, e os iguais que o programa não leu: nada a dizer
    p = the_plan(sheet_of(full_block({2: {"Atom OP": "aza"}})), map_out(picks=FIVE))
    assert [(x.program, x.note) for x in p.clashes] == [("Atom mir", "")] and not p.notes
    p = the_plan(sheet_of(full_block({2: {"Atom OP": "ela", "Gomez OP": "ela"}})), map_out(picks=FIVE, changes={2: {"picks": {}}}))
    assert not p.clashes and not any("mesmo personagem" in note for note in p.notes)


def test_the_whole_round_shows_what_he_wrote_and_would_lose():
    """O round "Not Played" em que ele já escreveu alguma coisa: a pergunta mostra o que sai e o que entra."""
    his = {2: {"W OR L": "Not Played", "Atom OP": "jag", "Gomez OP": "AZA", "Bomb": "(Border) Vents", "Kason Kills": 2,
               "GMZ Died": True, "Spi OP": "?"}}
    [x] = the_plan(sheet_of(full_block(his)), map_out(picks=FIVE)).clashes
    assert x.sheet == "Not Played; Bomb (Border) Vents; Atom OP jag; Kason Kills 2; GMZ Died"
    assert x.program == f"L; Ataque; OPK Gomez; Atom 2, GMZ 1; Bomb {BOMB}; Atom OP mir"
    [x] = the_plan(sheet_of(full_block({2: {"W OR L": "Not Played"}})), map_out(picks=FIVE)).clashes
    assert (x.sheet, x.program) == ("Not Played", "L; Ataque; OPK Gomez; Atom 2, GMZ 1")
    # e diz quando o que ele escreveu ficaria repetido
    blind = {2: {"picks": {who: pick for who, pick in FIVE.items() if who != "Atom"}}}
    [x] = the_plan(sheet_of(full_block({2: {"W OR L": "Not Played", "Atom OP": "aza"}})), map_out(picks=FIVE, changes=blind)).clashes
    assert x.sheet == "Not Played" and "Atom e GMZ ficam com o mesmo personagem (aza)" in x.note


# --------------------------------------------------------------------------
# As marcas da conferência (0.17.62): o que foi lido e ficou em dúvida vai como "?"
# --------------------------------------------------------------------------

def read_round(n=1, **values):
    """Um round como o programa o lê da planilha de resultado (``report.SheetRow``): Atom 2 kills e GMZ 1, o Kason morreu e
    plantou, com a bomb e os cinco personagens."""
    from r6rounds.report import SheetRow

    base = dict(result=WLS[n - 1], kills=("2", "FALSE", "1", "FALSE") + ("0", "FALSE") * 2 + ("0", "TRUE"), op_name="Gomez",
                op_kind="OPK", obj=("FALSE",) * 4 + ("TRUE",), side="Ataque" if n <= 6 else "Defesa", bomb=BOMB,
                picks=tuple(FIVE.values()))
    return O._round_out(SheetRow(round=n, map="Border", opponent="Five Fears", date="2027-03-05", **{**base, **values}),
                        link(n), n)


def test_without_marks_the_round_is_read_as_before():
    """A pasta de antes da coluna "Em dúvida", e a de agora sem nenhuma marca: o que vai como "?" é só o de sempre."""
    assert (read_round().unsure, read_round().held, read_round().bomb) == (frozenset(), (), BOMB)
    doubt = "round ganho por eliminação com 4 kills (falta 1)"
    r = read_round(result="?", bomb="?", obj=("?",) * 5, kill_doubt=doubt, picks=("mir", "?", "", "", ""))
    assert r.unsure == {"result", "bomb", "kills", "obj", "pick:GMZ"} and r.held == ()
    assert r == read_round(result="?", bomb="?", obj=("?",) * 5, kill_doubt=doubt, picks=("mir", "?", "", "", ""), doubts=())


def test_a_mark_of_the_check_takes_the_value_out_of_the_round():
    """O campo marcado que tem valor lido é entregue como não lido (é o plano que escreve o "?"), e o valor fica guardado só
    para a nota. Nas kills basta a marca. O W/L lido nunca vira "?", e a marca que esta versão não conhece é ignorada."""
    plain = read_round()
    r = read_round(doubts=("bomb", "obj", "pick:Atom", "kills", "result", "coisa de outra versão"))
    assert r.unsure == {"bomb", "obj", "pick:Atom", "kills"}
    assert (r.result, r.bomb, r.obj, r.kills, r.died, r.op) == ("W", "", None, plain.kills, plain.died, plain.op)
    assert r.picks == {w: pick for w, pick in plain.picks.items() if w != "Atom"}
    assert r.held == (("bomb", BOMB), ("obj", "Kason"), ("pick:Atom", plain.picks["Atom"]))
    # a marca no que já não tinha sido lido não muda nada
    assert read_round(bomb="?", obj=("?",) * 5, doubts=("bomb", "obj")) == read_round(bomb="?", obj=("?",) * 5)


def marked_map(*doubts):
    rounds = tuple(read_round(n, doubts=doubts if n == 4 else ()) for n in range(1, 13))
    return O.MapOut("FIVE FEARS", "2027-03-05", "Border", rounds, "live")


def test_a_marked_field_gets_a_question_mark_in_the_blank_cell():
    """Bomb, Objetivo, personagem e kills marcados: "?" na célula vazia, e a nota diz o que o programa tinha lido. As mortes
    vão como lidas, e os números das kills não são gravados."""
    sheet = sheet_of(block("Five Fears", "2027-03-05", "Border", 1, WLS))
    plain, p = the_plan(sheet, marked_map()), the_plan(sheet, marked_map("bomb", "obj", "pick:Atom", "kills"))
    fills = written(p.fills)
    assert (fills[5, "Bomb"], fills[5, "Atom OP"], fills[5, "Gomez OP"]) == ("?", "?", written(plain.fills)[5, "Gomez OP"])
    assert kills_of(p, 4) == dict.fromkeys(O.PLAYERS, "?") and kills_of(p, 4, "Died") == {"Kason": True}
    assert [v for (row, title), v in fills.items() if row == 5 and title.endswith(("Objetive", "Objetivo"))] == ["?"] * 5
    assert p.notes == [
        'round 4: pus "?" nas kills (o programa leu Atom 2, GMZ 1): confira no vídeo',
        'round 4: pus "?" no lugar do que o programa leu e ficou em dúvida (Bomb (Border) Armory, Atom OP mir, Objetivo '
        "Kason): confira no vídeo"]
    # os outros rounds vão como iam, e sem a marca não há nota nenhuma
    assert {k: v for k, v in fills.items() if k[0] != 5} == {k: v for k, v in written(plain.fills).items() if k[0] != 5}
    assert (written(plain.fills)[5, "Bomb"], kills_of(plain, 4)["Atom"], plain.notes) == (BOMB, 2, [])
    # com o "?" já na planilha, o envio repetido não tem o que fazer nem o que dizer
    again = O.plan(sheet.apply(p.fills), [marked_map("bomb", "obj", "pick:Atom", "kills")])[0]
    assert (again.fills, again.clashes, again.notes) == ([], [], [])


def test_a_marked_field_leaves_what_he_typed():
    """O que ele já tinha digitado no round marcado fica como está: nem "?", nem troca, nem pergunta."""
    his = {"Bomb": "Sala", "Atom OP": "jag", "Atom Kills": 2, "GMZ Kills": 1, "Kason Died": True, "Kason Objetivo": True}
    sheet = sheet_of(block("Five Fears", "2027-03-05", "Border", 1, WLS, {4: his}))
    p = the_plan(sheet, marked_map("bomb", "obj", "pick:Atom", "kills"))
    touched = {title for (row, title) in written(p.fills) if row == 5}
    assert not touched & {*his, "Atom Objetive"} and not [x for x in p.clashes if x.round == 4]
    assert not [note for note in p.notes if note.startswith("round 4")]


def test_marked_kills_that_differ_from_his_are_said_to_be_in_doubt():
    """Achado do revisor. No round em que ele já pôs as kills, as do programa marcadas em dúvida aparecem na tabela "já estava
    preenchido com outra coisa" como qualquer diferença, sem nada dizer que estão em dúvida (a dúvida antiga, a da coluna
    "Conferir kills", dizia na nota). A nota do mapa passa a dizer. Nada é gravado por cima do que ele pôs."""
    his = {"Atom Kills": 1, "Kason Kills": 1}
    sheet = sheet_of(block("Five Fears", "2027-03-05", "Border", 1, WLS, {4: his}))
    p = the_plan(sheet, marked_map("kills"))
    assert [(x.sheet, x.program) for x in p.clashes if x.round == 4 and x.what == "Kills"] == [("Atom 1, Kason 1", "Atom 2, GMZ 1")]
    assert p.notes == ["round 4: as kills que o programa leu (Atom 2, GMZ 1) ficaram em dúvida na conferência: confira no "
                       "vídeo antes de trocar"]
    assert not {title for (row, title) in written(p.fills) if row == 5} & set(his)
    # sem a marca, a mesma diferença, sem a nota; e com as kills dele iguais às do programa não há o que dizer
    assert the_plan(sheet, marked_map()).notes == []
    same = sheet_of(block("Five Fears", "2027-03-05", "Border", 1, WLS, {4: {"Atom Kills": 2, "GMZ Kills": 1}}))
    assert not [note for note in the_plan(same, marked_map("kills")).notes if "kills" in note]


def test_an_old_folder_with_the_bomb_of_another_map_gets_a_question_mark():
    """A pasta de antes da coluna "Em dúvida" com a bomb de outro mapa (o nome do mapa mudou depois da leitura): a bomb não
    vai, e a célula ganha o "?" (antes ficava vazia, sem aviso)."""
    r = read_round(4, bomb="(Villa) Maps")
    assert (r.bomb, r.unsure, r.held) == ("", {"bomb"}, (("bomb", "(Villa) Maps"),))
    rounds = tuple(read_round(n, bomb="(Villa) Maps" if n == 4 else BOMB) for n in range(1, 13))
    p = the_plan(sheet_of(block("Five Fears", "2027-03-05", "Border", 1, WLS, {6: {"Bomb": "Sala"}})),
                 O.MapOut("FIVE FEARS", "2027-03-05", "Border", rounds, "live"))
    assert written(p.fills)[5, "Bomb"] == "?" and written(p.fills)[4, "Bomb"] == BOMB
    assert p.notes == ['round 4: pus "?" no lugar do que o programa leu e ficou em dúvida (Bomb (Villa) Maps): confira no '
                       "vídeo"]


# --------------------------------------------------------------------------
# Scrim nova (0.17.62): o lugar é sempre o do time, dia e mapa
# --------------------------------------------------------------------------

FILLER = ("Five Fears", "2027-02-01", "Kafe", 1, "LLLLLLWWWWWW")      # (o time já está na planilha, com outra partida)


def test_the_strats_he_typed_are_the_place_of_the_map():
    """As strats da scrim já estão na aba (recado do analista, 28/12): o bloco do time, dia e mapa é o lugar, com a caixinha
    marcada ou não. Só o vazio é preenchido, o que ele digitou fica, e o diferente é mostrado. Nenhum bloco novo."""
    typed = {n: {"Side": "Ataque" if n <= 6 else "Defesa", "Bomb": BOMB, "Strat": "Rush B"} for n in range(1, 13)}
    typed[3] = {"Side": "Defesa", "Bomb": "(Border) Workshop", "Strat": "Default"}
    sheet = sheet_of(block(*FILLER), block("Five Fears", "2027-03-05", "Border", 1, rounds=typed))
    plain = the_plan(sheet, map_out())
    for p in (plain, the_plan(sheet, map_out(), marked={0})):
        assert (p.kind, p.rows, p.confirm, p.fresh, p.fills) == ("existente", (14, 25), "", "", plain.fills)
        assert [(x.round, x.what, x.sheet, x.program) for x in p.clashes] == [
            (3, "Lado", "Defesa", "Ataque"), (3, "Bomb", "(Border) Workshop", BOMB)]
    titles = {title for _, title in written(plain.fills)}
    assert {"W OR L", "Round URL", "Atom Kills"} <= titles and not titles & {"Team Name", "Map", "Date", "Bomb", "Side"}


def test_free_lines_of_another_scrim_are_not_used():
    """O reservado de outro time no dia, o outro mapa do mesmo time já jogado e o bloco em branco no meio não são o lugar do
    mapa: o espaço novo é o primeiro bloco em branco depois de tudo o que está preenchido."""
    day = "2027-03-05"
    sheet = sheet_of(block("Shopify", day, tier=1), block(), block("Five Fears", day, "Bank", 1, "LLLLLLWWWWWW"))
    p = the_plan(sheet, map_out(), marked={0})
    assert (p.kind, p.rows, p.confirm, p.fresh) == ("novo", (38, 49), "", "")
    assert [written(p.fills)[38, t] for t in ("Team Name", "Map", "Date")] == ["Five Fears", "Border", day]
    # sem a caixinha, o mesmo lugar, com a pergunta
    ask = the_plan(sheet, map_out())
    assert (ask.kind, ask.rows, ask.confirm, ask.fresh) == ("novo", (38, 49), O.NEW_SCRIM, O.ONLY_FRESH)


RUSH, SALA = ' (nelas está "Rush B", em Strat)', ' (nelas está "Sala", em Bomb)'
PARTLY = {
    "outro dia": (block("Five Fears", "2027-03-01", "Border", 1, rounds={1: {"Strat": "Rush B"}}), "existente", set(),
                  "as linhas 14 a 25 têm Border contra Five Fears em 03/01, sem nenhum W/L, e o vídeo é de 03/05" + RUSH),
    "sem o mapa": (block("Five Fears", "2027-03-05", tier=1, rounds={4: {"Bomb": "Sala"}}), "existente", {"Map"},
                   "as linhas 14 a 25 são de Five Fears em 03/05 e estão sem o mapa" + SALA),
    # (achado do revisor: o bloco limpo do dia vizinho já perguntava, e o mesmo bloco com as strats dele abria bloco novo)
    "dia vizinho sem o mapa": (block("Five Fears", "2027-03-04", tier=1, rounds={4: {"Strat": "Rush B"}}), "existente", {"Map"},
                               "as linhas 14 a 25 são de Five Fears em 03/04 e estão sem o mapa, e o vídeo é de 03/05" + RUSH),
    "outro mapa": (block("Five Fears", "2027-03-05", "Bank", 1), "existente", set(),
                   "as linhas 14 a 25 são de Five Fears em 03/05, com outro mapa (Bank) e sem nenhum W/L"),
    "sem nada": (block(rounds={3: {"Strat": "Rush B"}}), "existente", {"Team Name", "Map", "Date"},
                 "as linhas 14 a 25 têm alguma coisa escrita, sem time, dia nem mapa" + RUSH),
    # (do coordenador: nada do que está escrito contradiz o vídeo, e com a caixinha marcada abria bloco novo sem perguntar)
    "só o dia": (block("", "2027-03-05", rounds={3: {"Strat": "Rush B"}}), "existente", {"Team Name", "Map"},
                 "as linhas 14 a 25 têm o dia 03/05, sem o time e sem o mapa" + RUSH),
    "só o mapa": (block("", "", "Border", rounds={3: {"Strat": "Rush B"}}), "existente", {"Team Name", "Date"},
                  "as linhas 14 a 25 têm Border, sem o time e sem o dia" + RUSH),
    "dia vizinho sem o time": (block("", "2027-03-04", "Border", rounds={3: {"Strat": "Rush B"}}), "existente", {"Team Name"},
                               "as linhas 14 a 25 têm Border em 03/04, sem o time, e o vídeo é de 03/05" + RUSH),
    "reservado": (block("Five Fears", "2027-03-05", tier=1), "reservado", {"Map"},
                  "o espaço reservado (linhas 14 a 25) tem o time e o dia, mas não o mapa")}


@pytest.mark.parametrize("case", PARTLY)
@pytest.mark.parametrize("marked", [(), {0}])
def test_what_matches_in_part_is_asked(case, marked):
    """Os casos de "bate em parte" e o espaço reservado: o plano aponta o bloco e pergunta, com a caixinha marcada ou
    não; nenhum bloco novo sem a resposta. O sim é "é este bloco" (time, mapa e data só nas células vazias); a outra saída
    manda o mapa para o espaço novo."""
    candidate, kind, keys, why = PARTLY[case]
    sheet = sheet_of(block(*FILLER), candidate)
    p = the_plan(sheet, map_out(), marked=marked)
    assert (p.kind, p.rows, p.confirm, p.fresh) == (kind, (14, 25), f"{why}: é o lugar deste mapa?", O.FRESH)
    yes = O.plan(sheet, [map_out()], yes={0}, marked=marked)[0]
    assert (yes.kind, yes.rows, yes.confirm, yes.agreed, yes.fills) == (kind, (14, 25), "", p.confirm, p.fills)
    assert yes.notes[0] == f"confirmado por você: {p.confirm}"
    assert {title for _, title in written(yes.fills)} & {"Team Name", "Map", "Date"} == keys
    new = O.plan(sheet, [map_out()], fresh={0}, marked=marked)[0]
    assert (new.kind, new.rows, new.confirm, new.fresh) == ("novo", (26, 37), "", "")
    assert [written(new.fills)[26, t] for t in ("Team Name", "Map", "Date")] == ["Five Fears", "Border", "2027-03-05"]
    assert not [c for c in new.fills if c.row < 26]
    # gravado o "é este bloco", o envio seguinte acha o mesmo lugar sem perguntar de novo (pelos links, se a trinca não bate)
    again = O.plan(sheet.apply(p.fills), [map_out()], marked=marked)[0]
    assert (again.rows, again.confirm, again.fills, again.clashes) == ((14, 25), "", [], p.clashes)
    assert [(x.what, x.sheet) for x in p.clashes] == ([("Bomb", "Sala")] if case == "sem o mapa" else [])
    # ... e gravado o espaço novo, é ele que a procura acha, com ou sem a resposta de novo
    for answer in ({}, dict(fresh={0})):
        there = O.plan(sheet.apply(new.fills), [map_out()], marked=marked, **answer)[0]
        assert (there.kind, there.rows, there.confirm, there.fills) == ("existente", (26, 37), "", [])


@pytest.mark.parametrize("marked", [(), {0}])
def test_the_block_of_another_team_is_never_the_place(marked):
    """O mapa do dia contra um time que não é o do título, sem W/L para saber: o jogo nunca entra no bloco do outro time. Com a
    caixinha de scrim nova vai para o espaço novo sem perguntar, com um aviso; sem ela, a pergunta só tem o espaço novo."""
    sheet = sheet_of(block(*FILLER), block("Cinco Medos", "2027-03-05", "Border", 1))
    p = the_plan(sheet, map_out(), marked=marked)
    said = "a planilha tem Border em 03/05 contra Cinco Medos (linhas 14 a 25), e os W/L não dizem que é outra partida"
    assert (p.kind, p.rows) == ("novo", (26, 37)) and not [c for c in p.fills if c.row < 26]
    assert (p.confirm, p.fresh) == (("", "") if marked else (f"{said}: o adversário do título está certo?", O.ONLY_FRESH))
    assert [n for n in p.notes if n.startswith(said)] == ([f"{said}: se o jogo é esse, o adversário do título está errado"]
                                                          if marked else [])
    for answer in (dict(yes={0}), dict(fresh={0})):
        yes = O.plan(sheet, [map_out()], marked=marked, **answer)[0]
        assert (yes.kind, yes.rows, yes.confirm) == ("novo", (26, 37), "")


def test_he_says_which_of_the_blocks_it_is():
    """Dois blocos do time e do dia sem o mapa: uma saída para cada um, além do espaço novo. A resposta vale enquanto o bloco está
    como a pergunta dizia."""
    day = "2027-03-05"
    blocks = [block("Five Fears", day, tier=1, rounds={1: {"Strat": f"Plano {n}"}}) for n in (1, 2)]
    sheet = sheet_of(block(*FILLER), *blocks)
    ask = the_plan(sheet, map_out(), marked={0})
    assert ask.options == ("É o das linhas 14 a 25", "É o das linhas 26 a 37") and ask.fresh == O.ONLY_FRESH
    assert '(nelas está "Plano 1", em Strat)' in ask.confirm and '(nelas está "Plano 2", em Strat)' in ask.confirm
    for text, rows in zip(ask.options, ((14, 25), (26, 37))):
        p = O.plan(sheet, [map_out()], marked={0}, places={0: (text, ask.confirm)})[0]
        assert (p.kind, p.rows, p.confirm, p.options) == ("existente", rows, "", ())
        assert written(p.fills)[rows[0], "Map"] == "Border" and all(rows[0] <= c.row <= rows[1] for c in p.fills)
        assert not {"Team Name", "Date", "Strat"} & {title for _, title in written(p.fills)}
    # o bloco mudou depois da pergunta: ela volta
    blocks[1] = block("Five Fears", day, tier=1, rounds={1: {"Strat": "Outro plano"}})
    p = O.plan(sheet_of(block(*FILLER), *blocks), [map_out()], places={0: (ask.options[1], ask.confirm)})[0]
    assert p.kind == "novo" and "Outro plano" in p.confirm and len(p.options) == 2


def test_the_question_that_is_the_same_for_the_whole_live():
    """(``MapPlan.same``) O time novo, a scrim nova e os espaços reservados do dia: a mesma pergunta em todos os mapas."""
    sheet = sheet_of(block(*FILLER))
    maps = [map_out(n, "ACME") for n in ("Border", "Bank")]
    for marked in ((), {0, 1}):
        a, b = the_plan(sheet, *maps, marked=marked)
        assert a.same == b.same != "" and "nunca apareceu" in a.confirm
    a, b = the_plan(sheet, map_out(), second_map())
    assert a.same == b.same != "" and a.confirm == O.NEW_SCRIM
    a, b = the_plan(sheet_of(block(*FILLER), *(block("Five Fears", "2027-03-05", tier=1) for _ in range(2))), map_out(), second_map())
    assert a.same == b.same != "" and [x.rows for x in (a, b)] == [(14, 25), (26, 37)]
    # um bloco só que bate em parte é a pergunta daquele mapa
    assert the_plan(sheet_of(block(*FILLER), PARTLY["só o dia"][0]), map_out()).same == ""


def test_two_blocks_that_match_in_part_only_offer_the_new_space():
    """Mais de um candidato: a pergunta mostra todos, e o sim sem dizer qual não escolhe nenhum deles: é o espaço novo."""
    sheet = sheet_of(block(*FILLER), PARTLY["outro dia"][0], PARTLY["sem o mapa"][0])
    for marked in ((), {0}):
        p = the_plan(sheet, map_out(), marked=marked)
        assert (p.kind, p.rows, p.fresh) == ("novo", (38, 49), O.ONLY_FRESH)
        assert p.confirm == (
            "mais de um bloco da planilha pode ser o deste mapa (as linhas 14 a 25 têm Border contra Five Fears em 03/01, sem "
            f"nenhum W/L, e o vídeo é de 03/05{RUSH} / as linhas 26 a 37 são de Five Fears em 03/05 e estão sem o mapa{SALA}). "
            "Marque qual é o dele, ou que é scrim nova")
        assert "; " not in p.confirm                     # (a janela separa as dúvidas por aí)
        for answer in (dict(yes={0}), dict(yes={0}, fresh={0})):
            said = O.plan(sheet, [map_out()], marked=marked, **answer)[0]
            assert (said.kind, said.rows, said.confirm, said.fills) == ("novo", (38, 49), "", p.fills)
    # ele completou o mapa num deles: a trinca bate, e não há mais pergunta
    done = sheet_of(block(*FILLER), PARTLY["outro dia"][0], block("Five Fears", "2027-03-05", "Border", 1, rounds={
        4: {"Bomb": "Sala"}}))
    p = the_plan(done, map_out())
    assert (p.kind, p.rows, p.confirm) == ("existente", (26, 37), "")


def second_map(name="Bank", results="LLLLLLWWWWWW"):
    """Outro mapa do mesmo vídeo: os rounds dele começam mais adiante."""
    out = map_out(name, results=results)
    return dataclasses.replace(out, rounds=tuple(dataclasses.replace(r, url=link(r.round + 20)) for r in out.rounds))


TAKEN = ("as linhas 14 a 25 também podem ser deste mapa, e a pergunta delas está no Border. Se forem deste mapa, responda lá "
         "que não é e envie. Se não forem, é scrim nova")


@pytest.mark.parametrize("case", ["sem o mapa", "sem nada", "só o dia", "reservado"])
@pytest.mark.parametrize("marked", [(), {0, 1}])
def test_two_maps_do_not_take_the_same_block_in_part(case, marked):
    """Dois mapas do envio e um bloco só que pode ser de qualquer um: o primeiro pergunta por ele, o segundo pelo espaço novo.

    Achado do revisor: com o vídeo marcado, o segundo saía com o plano do bloco novo e a pergunta DO BLOCO ("as linhas 14 a
    25 ... é o lugar deste mapa?"), e o sim dele criava um bloco. A pergunta do segundo diz que as linhas também podem ser
    dele e onde responder, e a única saída é a do espaço novo: nenhuma pergunta fala de linhas que não são as do plano."""
    candidate, kind, _keys, why = PARTLY[case]
    sheet = sheet_of(block(*FILLER), candidate)
    border, bank = the_plan(sheet, map_out(), second_map(), marked=marked)
    assert (border.kind, border.rows, border.confirm, border.fresh) == (kind, (14, 25), f"{why}: é o lugar deste mapa?", O.FRESH)
    assert (bank.kind, bank.rows, bank.confirm, bank.fresh) == ("novo", (26, 37), TAKEN, O.ONLY_FRESH)
    assert "; " not in bank.confirm                      # (a janela separa as dúvidas por aí)
    assert not [c for c in bank.fills if c.row < 26]
    # o sim do segundo (a única saída dele) é o espaço novo, e o primeiro continua esperando com a pergunta do bloco
    for answer in (dict(yes={1}), dict(fresh={1})):
        first, new = O.plan(sheet, [map_out(), second_map()], marked=marked, **answer)
        assert (first.kind, first.rows, first.confirm) == (kind, (14, 25), border.confirm)
        assert (new.kind, new.rows, new.confirm, new.fills) == ("novo", (26, 37), "", bank.fills)
    # o primeiro disse "não é" e foi para o espaço novo: agora a pergunta do bloco, com as duas saídas, é a do segundo
    first, now = O.plan(sheet, [map_out(), second_map()], marked=marked, fresh={0})
    assert (first.kind, first.rows, first.confirm) == ("novo", (26, 37), "")
    assert (now.kind, now.rows, now.fresh) == (kind, (14, 25), O.FRESH) and now.confirm == border.confirm


def test_a_question_only_speaks_of_the_lines_of_its_plan():
    """A pergunta "é o lugar deste mapa?" de um mapa nunca vem com o plano de outras linhas (o sim dele responderia por um
    lugar que a janela não mostra): em todos os casos de "bate em parte", com um, dois e três mapas do vídeo."""
    maps = [map_out(), second_map(), second_map("Kafe", "WWWWWWLLLLLL")]
    for case, n, marked in itertools.product(PARTLY, (1, 2, 3), ((), {0, 1, 2})):
        sheet = sheet_of(block(*FILLER), PARTLY[case][0])
        for p in O.plan(sheet, maps[:n], marked=marked):
            if O.ITS_PLACE in p.confirm:
                assert p.kind != "novo" and f"linhas {p.rows[0]} a {p.rows[1]}" in p.confirm, (case, n, marked, p.label)
            if p.kind == "novo" and p.confirm:
                assert p.fresh == O.ONLY_FRESH, (case, n, marked, p.label, p.confirm)


def test_a_block_of_another_day_with_results_is_another_match():
    """O mesmo time e mapa em outro dia, já com W/L, não é candidato: é outra partida."""
    sheet = sheet_of(block("Five Fears", "2027-03-01", "Border", 1, "LLLLLLWWWWWW"))
    p = the_plan(sheet, map_out(), marked={0})
    assert (p.kind, p.rows, p.confirm) == ("novo", (14, 25), "")
    # o dia vizinho só vale sem perguntar com os W/L batendo: o bloco só com as strats pergunta
    p = the_plan(sheet_of(block("Five Fears", "2027-03-04", "Border", 1, rounds={1: {"Strat": "Rush B"}})), map_out(), marked={0})
    assert (p.kind, p.rows, p.fresh) == ("existente", (2, 13), O.FRESH) and "em 03/04 (linhas 2 a 13)" in p.confirm


def test_a_map_that_is_not_in_the_sheet_asks_if_the_scrim_is_new(monkeypatch):
    """Nada bate e a caixinha está desmarcada: a pergunta só tem a saída do espaço novo. Com outra dúvida no bloco novo (o
    time que nunca apareceu), a pergunta é a de sempre e a saída é a mesma; com a caixinha, só o sim de sempre."""
    sheet = sheet_of(block(*FILLER))
    p = the_plan(sheet, map_out("Bank"))
    assert (p.kind, p.rows, p.confirm, p.fresh) == ("novo", (14, 25), "este mapa não está na planilha: é scrim nova?",
                                                    O.ONLY_FRESH)
    team = 'o time "ACME" nunca apareceu na planilha, e é com esse nome que ele entra'
    for marked, fresh in (((), O.ONLY_FRESH), ({0}, "")):
        p = the_plan(sheet, map_out("Bank", "ACME"), marked=marked)
        assert (p.kind, p.confirm, p.fresh) == ("novo", team, fresh)
    # (ele já respondeu "é scrim nova": do bloco novo fica só a dúvida do nome)
    p = O.plan(sheet, [map_out("Bank", "ACME")], fresh={0})[0]
    assert (p.kind, p.confirm, p.fresh) == ("novo", team, "")
    # os padrões das perguntas feitas a ele trocam numa palavra: como era até a 0.17.61
    monkeypatch.setattr(O, "ASK_NEW", False)
    monkeypatch.setattr(O, "ASK_RESERVED", False)
    p = the_plan(sheet, map_out("Bank"))
    assert (p.kind, p.rows, p.confirm, p.fresh) == ("novo", (14, 25), "", "")
    p = the_plan(sheet_of(block(*FILLER), PARTLY["reservado"][0]), map_out())
    assert (p.kind, p.rows, p.confirm, p.fresh) == ("reservado", (14, 25), "", "")


def test_a_name_the_program_knows_as_the_same_team_finds_the_block():
    """"CAG" no título e "Cyclops" na planilha são o mesmo time: o bloco é achado, e o nome dele não é trocado."""
    sheet = sheet_of(block("Cyclops", "2027-03-05", "Border", 1, rounds={1: {"Strat": "Rush B"}}))
    p = the_plan(sheet, map_out(team="CAG"))
    assert (p.kind, p.rows, p.confirm, p.label) == ("existente", (2, 13), "", "Cyclops 03/05 Border")
    assert "Team Name" not in {title for _, title in written(p.fills)}
    # ... e o bloco novo de outra partida sai com o nome que a planilha já usa
    sheet = sheet_of(block("Cyclops", "2027-03-01", "Border", 1, "LLLLLLWWWWWW"))
    p = the_plan(sheet, map_out("Bank", "CAG"), marked={0})
    assert (p.kind, p.confirm, written(p.fills)[14, "Team Name"]) == ("novo", "", "Cyclops")


def test_the_new_space_he_chose_does_not_become_two_blocks():
    """Ele respondeu "é scrim nova", e o Google cortou a gravação do bloco novo no meio (só o time entrou): o envio seguinte
    continua nesse bloco, com a pergunta de sempre do bloco começado, em vez de abrir outro. O bloco começado por ele, não."""
    begun = block(rounds={1: {"Team Name": "Five Fears"}})
    sheet = sheet_of(block(*FILLER), begun)
    his = O.plan(sheet, [map_out()], fresh={0})[0]
    assert (his.kind, his.rows, his.confirm) == ("novo", (26, 37), "")
    sheet.ours = frozenset({(14, COL["Team Name"] + 1)})
    p = O.plan(sheet, [map_out()], fresh={0})[0]
    assert (p.kind, p.rows, p.fresh) == ("existente", (14, 25), "")
    assert p.confirm == "as linhas 14 a 25 têm o time mas estão sem o mapa e a data"
    # ... e o mesmo mapa 2 vezes no vídeo continua sendo pergunta para quem escolheu o espaço novo: é outra partida
    again = map_out(results="LLLLLLWWWWWW", changes={n: {"url": link(n, slip=9000)} for n in range(1, 13)})
    first, other = O.plan(sheet_of(block("Five Fears", "2027-03-05", "Border", 1, WLS)), [map_out(), again], fresh={1})
    assert (other.kind, other.rows) == ("novo", (14, 25)) and "mais de um Border" in other.confirm


def test_a_guessed_team_is_asked_with_the_two_exits():
    """O time do título que a planilha não tem, achado pelo nome parecido ou pelo dia e mapa: o bloco bate só em parte, e a
    pergunta tem as duas saídas. Com "é scrim nova", o bloco novo não volta para o bloco recusado, nem vira dois."""
    sheet = sheet_of(block("Arial Arise", "2027-03-05", "Border", 2))
    for team, why, name in (("Arial", 'parece ser "Arial Arise"', "Arial Arise"), ("xpto", "casou pelo dia e pelo mapa", "xpto")):
        out = map_out(team=team)
        p = the_plan(sheet, out)
        assert (p.kind, p.rows, p.fresh) == ("existente", (2, 13), O.FRESH) and why in p.confirm
        new = O.plan(sheet, [out], fresh={0}, yes={0})[0]
        assert (new.kind, new.rows, new.confirm) == ("novo", (14, 25), "")
        assert written(new.fills)[14, "Team Name"] == name and not [c for c in new.fills if c.row < 14]
        there = O.plan(sheet.apply(new.fills), [out], fresh={0})[0]
        assert (there.kind, there.rows, there.confirm, there.fills) == ("existente", (14, 25), "", [])


def test_the_links_alone_never_give_the_place_of_another_match():
    """Os links do bloco só provam o lugar quando, do time, dia e mapa, o bloco tem no máximo um diferente dos do vídeo. O
    bloco de outro time, outro dia e outro mapa não é usado por eles, e o lugar de outro mapa do mesmo envio também não."""
    links = {n: {"Round URL": link(n)} for n in range(1, 13)}
    sheet = sheet_of(block("Cloud9", "2027-02-01", "Kafe", 1, "LLLLLLWWWWWW"),
                     block("Five Fears", "2027-03-05", "Border", 1, WLS, rounds=links))
    other = map_out("Kafe", team="CLOUD9", date="2027-03-03")           # (os mesmos links e W/L do Border da planilha)
    for far in (other, map_out("Kafe", date="2027-03-04"), map_out(team="CLOUD9", date="2027-03-04")):
        alone = the_plan(sheet, far, marked={0})
        assert (alone.kind, alone.rows, alone.confirm) == ("novo", (26, 37), ""), far
    new, border = the_plan(sheet, other, map_out(), marked={0, 1})
    assert (new.kind, new.rows, new.confirm) == ("novo", (26, 37), "")
    assert (border.kind, border.rows, border.confirm, border.notes) == ("existente", (14, 25), "", [])
    # o mesmo time e o mesmo dia, com outro mapa: o lugar é do Border deste envio. Sozinho, é o lugar pelos links (o bloco que
    # ele já confirmou num envio anterior), e é dito; o mapa que ele digitou fica
    kafe = map_out("Kafe")
    new, border = the_plan(sheet, kafe, map_out(), marked={0, 1})
    assert (new.kind, new.rows, border.kind, border.rows) == ("novo", (26, 37), "existente", (14, 25))
    alone = the_plan(sheet, kafe, marked={0})
    assert (alone.kind, alone.rows, alone.confirm) == ("existente", (14, 25), "")
    assert alone.notes[0] == ("as linhas 14 a 25 têm o mapa Border, e os links delas são os deste mapa neste vídeo: é o lugar "
                              "dele")
    assert all(title != "Map" for _, title in written(alone.fills))
