"""O relógio das kills (``momentos``) com as regras de kills e mortes da 0.17.53: as duas kills numa linha só ou empilhadas, o round de
kills "?", o round jogado de novo no remake, a tela de régua herdada e as mortes pelos ícones."""

from __future__ import annotations

from pathlib import Path

import pytest

from r6rounds import killfeed as KF
from r6rounds import momentos as M
from r6rounds import relogio_lives, report, video
from r6rounds.answers import read_tables
from r6rounds.report import SheetRow, clock_rows, combined_rows, read_sheet, sheet_rows, summary_text, write_outputs
from r6rounds.rounds import MatchMap
from r6rounds.video import VideoSource
from test_icones import _icon_events, _icon_rows
from test_momentos import SOURCE, SPANS, _decided, _event, _lines, _rk, _round
from test_round_refeito import LINK, _again, _chalet, _copy_kill, _data, _one_map, _source

NOTICE = "kills do round: ? (quase nada do feed foi lido)"


# --- duas kills numa linha só, ou uma em cima da outra --------------------------------------------------------------------

def test_the_second_kill_of_a_joined_line_is_a_field_without_a_sure_clock():
    """A linha de duas vidas (``_joined_kills``): a 1ª kill tem a hora em que a linha entrou; a da 2ª é estimada, e numa tela só não
    vale. Duas telas concordando, vale."""
    first = _event("kill", "GMZ", {0: [(1040.0, 0, 21)], 1: [(1042.0, 0, 21)]})
    joined = lambda *tiles: KF.FeedEvent(1045.5, "kill", "GMZ", 1, len(tiles), {}, filled=True, spliced=_lines(
        {t: [(1040.0 + 2 * t, 0, 21)] for t in tiles}))
    assert _decided(_rk([first, joined(0)])) == ["GMZ kill 2:20", "GMZ kill ?"]
    assert _decided(_rk([first, joined(0, 1)])) == ["GMZ kill 2:20", "GMZ kill 2:14"]


def test_the_stacked_kills_are_two_fields():
    """``_stacked_kills``: a 2ª kill da pilha é um evento à parte, com as linhas dela."""
    up, low = _event("kill", "Kason", {0: [(1040.0, 0, 11)], 1: [(1042.0, 0, 11)]}), _event(
        "kill", "Kason", {0: [(1041.0, 0, 11)]}, solo=True)
    assert _decided(_rk([up, low])) == ["Kason kill 2:20", "Kason kill 2:19"]


# --- as mortes pelos ícones ----------------------------------------------------------------------------------------------

def test_the_icon_of_the_death_of_another_does_not_give_the_clock():
    """A tela do GMZ perde a barra na morte do Spiritz (302 s), que o feed dá, e ele só morre aos 420 s, com a linha dele achada
    tarde: a hora dele não é a da morte do Spiritz, que saía."""
    slots = {0: 1, 1: 3, 2: 2, 3: 0, 4: 2}
    icons = {"quadros": _icon_rows([(302.0, slots)], lost=(3, 302.5))}
    spiritz = _event("morte", "Spiritz", {0: [(302.5, 0, 11)], 1: [(302.5, 0, 11)]})
    late = _event("morte", "GMZ", {0: [(420.0, 2, 3)]})
    rk = _icon_events([spiritz, late], icons, {3: "GMZ"})
    assert ("GMZ", 302.0) in rk.icon_seen and rk.icon_times == {}
    spans = [[tile, 280.0, 440.0, 90, 460.0, 179.0] for tile in range(5)]
    assert _decided(rk, spans, t=500.0) == ["Spiritz morreu 2:37", "GMZ morreu ?"]
    # a morte dele mesmo nos ícones vale: a linha achada 3 s depois não tem a hora
    icons = {"quadros": _icon_rows([(302.0, slots), (417.0, {0: 2, 1: 1, 2: 1, 3: 4, 4: 1})])}
    rk = _icon_events([spiritz, _event("morte", "GMZ", {0: [(420.0, 2, 3)]})], icons, {3: "GMZ"})
    assert _decided(rk, spans, t=500.0) == ["Spiritz morreu 2:37", "GMZ morreu 0:43"]


# --- a tela de régua herdada ---------------------------------------------------------------------------------------------

def _lent(rk, spans, start):
    """O round com a tela 9, da grade de passagem, lida a partir de ``start`` (``Line.lent``, "regua_trechos")."""
    match = MatchMap(1, [_round(rk)], name="Bank")
    lines = [{"tela": ln.tile, "t": ln.birth, "n": ln.seen, "obs": [[o.t, o.pos] for o in ln.obs]} for e in rk.events for ln in e.lines]
    M.decide([match], {"linhas": lines, "relogio": spans, "presenca": [[9, 1000.0, 1100.0]],
                       "telas": [{"tela": 9, "regua_herdada": [0], "regua_trechos": [[start, 1100.0]]}]})
    return [m.text() for m in M.round_fields(match.rounds[0])]


def test_the_line_already_there_when_the_borrowed_ruler_starts():
    """A tela de passagem só é lida nos trechos em que se sabe de quem ela é: a linha que já estava no feed quando o trecho começa
    parecia ter entrado ali."""
    spans = [[9, 1001.0, 1099.0, 60, 1180.0, 179.0]]
    kill = _rk([_event("kill", "Atom", {9: [(1040.0, 0, 6)]})])
    assert _lent(kill, spans, 1039.5) == ["Atom kill ?"]
    assert _lent(kill, spans, 1020.0) == ["Atom kill 2:20"]
    # sem relógio lido nela, só com o atraso dela medido vale o das outras
    assert _lent(kill, SPANS, 1020.0) == ["Atom kill ?"]


# --- o round jogado de novo no remake --------------------------------------------------------------------------------------

def _two_clocks(kills):
    """O relógio da tentativa abandonada (acabou aos 1727 s) e o do round que valeu (acabou com 18 s nele) em cada tela."""
    tiles = sorted({ln["tela"] for ln in kills["linhas"]})
    kills["relogio"] = [[tile, a, b, 40, end, 179.0] for a, b, end in ((1600.0, 1726.0, 1781.0), (2163.0, 2323.0, 2342.0))
                        for tile in tiles]


def test_the_clock_and_the_link_are_of_the_round_that_counted(tmp_path):
    """DZ ACAD 7/13 Chalet round 9, abandonado aos 1727 s e jogado de novo até os 2324 s."""
    data = _data("dz_acad_7_13_chalet", kills=True)
    _two_clocks(data["kills"])
    match = _one_map(data)
    rk = match.rounds[8].kills
    assert rk.redone == _again(match).t_start == 2324.0
    found = [m for m in M.round_fields(match.rounds[8]) if m.kind != M.PLANT]
    assert [m.text() for m in found] == [
        "Spiritz kill 1:48", "GMZ morreu 0:34", "Atom kill 0:27", "Spiritz morreu 0:26", "Hotancold kill 0:20", "Hotancold kill 0:18",
        "Spiritz kill 0:17"] and all(2230 < m.t < 2325 for m in found)
    links = [c.link for c in clock_rows(sheet_rows([match], _source(tmp_path))) if c.round == 9]
    assert links and all(int(link.split("&t=")[1][:-1]) >= 2080 for link in links)


def test_the_kills_of_the_abandoned_try_have_no_clock(tmp_path):
    """Sem o feed do refeito lido, as kills ainda são as da tentativa abandonada (com o aviso): a hora delas não é a do round, e o
    link é o do começo do que valeu."""
    data = _data("dz_acad_7_13_chalet", kills=True)
    kills = data["kills"]
    _copy_kill(kills, 2321.5, (0, 11, 12), 1700.0)
    for i, line in enumerate(kills["linhas"]):
        if 1735 < line["t"] < 2318:                 # (para depois do mapa: fora de qualquer round)
            line["t"] += 5000
            for obs in line["obs"] + kills["segunda_leitura"]["linhas"].get(str(i), []):
                obs[0] += 5000
    kills["presenca"] = [[t, a, min(b, 1735.0)] for t, a, b in kills["presenca"] if a < 1735] + [
        p for p in kills["presenca"] if p[1] >= 2324]
    _two_clocks(kills)
    match = _one_map(data)
    assert match.rounds[8].kills.abandoned == 2324.0 and match.rounds[8].kills.kills == {"Hotancold": 1}
    assert [m.text() for m in M.round_fields(match.rounds[8])] == ["Hotancold kill ?"]
    rows = clock_rows(sheet_rows([match], _source(tmp_path)))
    assert [(c.who, c.event, c.clock, c.link) for c in rows if c.round == 9] == [("Hotancold", "Kill", "?", LINK.format(2080))]
    # quem plantou nela também fica sem a hora
    ev = match.rounds[8]
    ev.kills.objective = (None, "plant")
    M.decide([match], kills)
    assert [m.text() for m in M.round_fields(ev)] == ["? plant ?", "Hotancold kill ?"]


# --- o round de kills "?" --------------------------------------------------------------------------------------------------

def _unread(name="Clubhouse", number=1):
    """Falcons 11/5 Clubhouse round 8, resumido: quase nada lido, e uma kill e uma morte no fim. No round 2, nada nosso lido."""
    seen = _rk([_event("kill", "Atom", {0: [(1160.0, 0, 11)]}), _event("morte", "GMZ", {0: [(1165.0, 0, 11)]})], died={"GMZ"})
    nothing = _rk([], died=())
    seen.not_read = nothing.not_read = True
    match = MatchMap(number, [_round(seen), _round(nothing, 2, 1400.0, "L"), _round(_rk([]), 3, 1600.0)], name=name)
    M.decide([match], {"linhas": [], "relogio": SPANS})
    return match


def test_the_round_whose_kills_are_unknown_says_so_in_the_text(tmp_path):
    match = _unread()
    text = summary_text(SOURCE, [match])
    block = text[text.index("Relógio das kills"):].splitlines()
    # cada linha com o link do vídeo; a do aviso, com o do começo do round
    assert [line.split("https://")[0].rstrip() for line in block[1:7]] == [
        "  round 1:", f"    {NOTICE}", "    Atom kill 0:20", "    GMZ morreu 0:15", "  round 2:", f"    {NOTICE}"]
    assert [line.split("&t=")[1] for line in block[1:7] if "&t=" in line] == ["830s", "1155s", "1160s", "1202s"]
    assert "  round 3:" not in block                    # (lido inteiro, sem kill nem morte nossa)
    write_outputs(SOURCE, [match], tmp_path)
    page = (tmp_path / "relatorio.html").read_text(encoding="utf-8")
    assert f"&amp;t=830s'>{NOTICE}</a><br><a href=" in page and f"&amp;t=1202s'>{NOTICE}</a></td>" in page
    assert M.summary([match]) == '2 de 2 kills e mortes com a hora do round, 0 plant(s), 2 round(s) com as kills "?"'


def test_the_round_whose_kills_are_unknown_has_its_line_in_the_tab(tmp_path):
    """Kills "?" na 1ª aba e, na do relógio, uma linha que diz isso, com o "?" que o Ctrl+F acha. Volta igual da planilha, na geral
    também."""
    folder = tmp_path / "vs_DZ_7_13_STATS_abcdefghijk"
    write_outputs(SOURCE, [_unread()], folder)
    first, clock, alerts = read_tables(folder / "planilha.xlsx")          # (a última é a "Alertas", do veredito da live)
    assert first[1].count("?") >= 5 and alerts[0][0].startswith("Olhe ")
    want = [["1", "?", "Kills do round", "?"], ["1", "Atom", "Kill", "0:20"], ["1", "GMZ", "Morreu", "0:15"],
            ["2", "?", "Kills do round", "?"]]
    assert [[r[3], r[6], r[7], r[9]] for r in clock[1:]] == want
    again = clock_rows(read_sheet(folder / "planilha.xlsx"))
    assert [[str(c.round), c.who, c.event, c.clock] for c in again] == want
    assert [[str(c.round), c.who, c.event, c.clock] for c in clock_rows(combined_rows(tmp_path))] == want


def test_the_old_sheet_with_unknown_kills_says_it_too():
    """A planilha da 0.17.52, sem a aba do relógio: o aviso sai da própria coluna Kills. Quando o analista troca os "?" pelos números,
    vale a conta dele."""
    row = SheetRow(date="2026-11-05", opponent="FALCONS", map="Clubhouse", round=8, result="W", kills=("?", "") * 4 + ("?", "TRUE"))
    assert [(c.who, c.event, c.clock) for c in clock_rows([row])] == [("?", "Kills do round", "?"), ("Kason", "Morreu", "?")]
    moments = (M.Moment("Atom", M.KILL, "0:20", 1160.0), M.Moment("Kason", M.DEATH, "0:15", 1165.0))
    assert [(c.who, c.clock) for c in clock_rows([row._replace(moments=moments)])] == [("?", "?"), ("Atom", "0:20"), ("Kason", "0:15")]
    given = row._replace(moments=moments, kills=(1, "FALSE", 2, "FALSE", 0, "FALSE", 0, "FALSE", 0, "TRUE"))
    assert [(c.who, c.event, c.clock) for c in clock_rows([given])] == [
        ("Atom", "Kill", "0:20"), ("Kason", "Morreu", "0:15"), ("GMZ", "Kill", "?"), ("GMZ", "Kill", "?")]


@pytest.mark.parametrize("links", [True, False])
@pytest.mark.parametrize("blind", [0, 1])
def test_the_same_map_twice_with_unknown_kills(tmp_path, links, blind):
    """O mesmo mapa duas vezes no vídeo, com as kills "?" no round de um dos jogos: cada linha volta para o jogo dela."""
    url = lambda t: f"https://www.youtube.com/watch?v=abcdefghijk&t={t}s" if links else ""
    rows = []
    for game, (start, side, result) in enumerate(((50, "Ataque", "W"), (4900, "Defesa", "L"))):
        unread = game == blind
        kills = ("?", "") * 5 if unread else (1, "FALSE") + (0, "FALSE") * 4
        moments = [M.Moment("?", M.UNREAD, "?", start + 5.0, url(start))] if unread else []
        moments.append(M.Moment("Atom", M.KILL, "1:20", start + 100.0, url(start + 95)))
        rows.append(SheetRow(date="2026-06-09", opponent="SSG", map="Bank", round=3, result=result, side=side, obj=("FALSE",) * 5,
                             kills=kills, link=url(start), moments=tuple(moments)))
    report._write_xlsx(rows, tmp_path / "a.xlsx")
    again = read_sheet(tmp_path / "a.xlsx")
    assert [[m.text() for m in r.moments] for r in again] == [[m.text() for m in r.moments] for r in rows]


def test_the_button_says_how_many_rounds_have_unknown_kills(tmp_path):
    """O botão "Relógio das kills" com uma live em que as kills de 2 rounds são "?": o aviso está na planilha, não conta como kill, e o
    resumo diz quantos rounds são."""
    write_outputs(SOURCE, [_unread()], tmp_path / "novembro" / "vs_DZ_7_13_STATS_abcdefghijk")
    result = relogio_lives.make(tmp_path / "novembro", lambda *_: None)
    [live] = result.lives
    assert (live.events, live.timed, live.unread) == (2, 2, 2)
    said = result.text().splitlines()
    assert said[0] == "1 live: 2 de 2 kills e mortes com a hora do round."
    assert said[1] == 'Nome do adversário: em 0 de 2; as outras saem com "?".' and said[2].startswith('2 rounds com as kills "?" (quase')
    assert [r[7] for r in read_tables(result.path)[0][1:]] == ["Kills do round", "Kill", "Morreu", "Kills do round"]


def test_the_planter_given_by_the_analyst_is_in_the_clock(monkeypatch):
    """``video.OBJECTIVE_FIXES`` entra depois do relógio: a linha do plant sai com o nome dado, no texto e na aba."""
    match = MatchMap(1, [_round(_rk([_event("kill", "Atom", {0: [(1040.0, 0, 11)]})], objective=(None, "plant")))], name="Bank")
    M.decide([match], {"linhas": [], "relogio": SPANS})
    monkeypatch.setitem(video.OBJECTIVE_FIXES, "abcdefghijk", {("Bank", 1): "Hotancold"})
    assert report.apply_objective_fixes([match], "abcdefghijk")
    assert [m.text() for m in M.round_fields(match.rounds[0])] == ["Atom kill 2:20", "Hotancold plant ?"]
    assert [(c.who, c.event) for c in clock_rows(sheet_rows([match], SOURCE))] == [("Atom", "Kill"), ("Hotancold", "Plant")]
