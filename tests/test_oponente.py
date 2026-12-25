"""O nick do adversário em cada kill e em cada morte nossa (``oponente``, a coluna "Opponent"): pedido do analista em 24/12."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest

from r6rounds import feedocr as FO
from r6rounds import killfeed as KF
from r6rounds import momentos as M
from r6rounds import oponente as OP
from r6rounds.report import CLOCK_COLUMNS, SheetRow, clock_rows, read_sheet, sheet_rows, write_clock_sheet, write_sheet
from r6rounds.rounds import MatchMap, RoundEvent
from r6rounds.video import VideoSource

OURS = ("Atom.100T", "GMz.100T", "Hotancold.100T", "Spiritz.100T", "Kason.100T")
THEIRS = ("Ashn.M80", "Gaveni.M80", "Savage.M80", "dfuzr.M80", "Kyno.M80")


def tab(*screens, ours_first=True) -> dict:
    """Leituras do TAB: cada uma (t, os 5 nicks deles)."""
    out = []
    for t, theirs in screens:
        blocks = [list(OURS), list(theirs)] if ours_first else [list(theirs), list(OURS)]
        out.append({"t": t, "linhas": [[nick, 0.9, 0] for block in blocks for nick in block]})
    return {"leituras": out}


def line(*texts, t=100.0, tile=0, pos=0) -> KF.Line:
    ln = KF.Line(tile, t, 8, [KF.Obs(t, pos, [], (0.0, False, 0.0, False))])
    ln.reads = tuple(p for p in map(FO.parse, texts) if p is not None)
    return ln


def event(who, *lines, kind="kill", count=1, t=100.0) -> KF.FeedEvent:
    return KF.FeedEvent(t, kind, who, count, 1, {}, lines=lines)


def video(*screens, **kw) -> OP.Video:
    return OP.Video({"ocr": [], "tab": tab(*(screens or [(150.0, THEIRS)]), **kw)})


def match(screens=((150.0, THEIRS),), ours_first=True) -> OP.Match:
    """Um mapa de um round que acaba em 200 s, com estas leituras do TAB."""
    return video(*screens, ours_first=ours_first).matches([MatchMap(1, [RoundEvent(200.0, 204.0, 1, "W", "", 0.9)])])[0]


@pytest.mark.parametrize("ours_first", [True, False])
def test_the_names_are_the_ones_of_their_team_without_the_tag(ours_first):
    found = match(ours_first=ours_first)
    assert sorted(found.roster.names.values()) == ["Ashn", "Gaveni", "Kyno", "Savage", "dfuzr"] and not found.roster.strict
    kill = event("GMZ", line("GMz.100TFAshn.M80", "GMz.100TAshn.M8", "GMz.100TAshn.M80"))
    death = event("Atom", line("Savage.M80FAtom.100T", "7Savage.M80Atom.100T"), kind="morte")
    assert found.kill(kill, 0) == "Ashn" and found.death("Atom", [death]) == "Savage"


def test_each_map_has_its_own_five():
    others = ("Njr.DZ", "Rexen.DZ", "Canadian.DZ", "Panbazou.DZ", "Nick.DZ")
    maps = [MatchMap(1, [RoundEvent(200.0, 204.0, 1, "W", "", 0.9)]), MatchMap(2, [RoundEvent(900.0, 904.0, 1, "W", "", 0.9)])]
    first, second = video((150.0, THEIRS), (160.0, THEIRS), (800.0, others)).matches(maps)
    assert "Ashn" in first.roster.names.values() and "Njr" in second.roster.names.values()
    assert second.kill(event("GMZ", line("GMz.100TAshn.M80")), 0) == "?"          # (não é do time deste mapa)


def test_the_name_is_the_one_the_tab_read_most_often():
    screens = [(150.0 + i, ("Ashn.M80", *THEIRS[1:])) for i in range(3)] + [(160.0, ("Asnn.M80", *THEIRS[1:]))]
    assert "Ashn" in match(screens).roster.names.values()


def test_without_five_names_only_the_whole_nick_counts():
    found = match(screens=[(150.0, ("Ashn.M80", "Gaveni.M80", "", "", ""))])
    assert found.roster.strict
    assert found.kill(event("GMZ", line("GMz.100TAshn.M80")), 0) == "Ashn"
    assert found.kill(event("GMZ", line("GMz.100TAsnn.M80")), 0) == "?"           # (com os 5, uma letra trocada serviria)


def test_a_sixth_name_seen_as_often_leaves_only_the_whole_nick():
    screens = [(150.0, THEIRS), (151.0, ("Mowbray.M80", *THEIRS[1:])), (152.0, ("Mowbray.M80", *THEIRS[1:]))]
    assert match(screens).roster.strict


def test_the_reads_of_a_line_vote_and_a_tie_is_a_doubt():
    found = match()
    ashn, kyno = "GMz.100TAshn.M80", "GMz.100TKyno.M80"
    assert found.kill(event("GMZ", line(ashn, kyno)), 0) == "?"
    assert found.kill(event("GMZ", line(ashn, ashn, kyno)), 0) == "?"             # (2 a 1 não é claro)
    assert found.kill(event("GMZ", line(ashn, ashn, ashn, kyno)), 0) == "Ashn"
    assert found.kill(event("GMZ", line("GMz.100Txxxxx.ZZ")), 0) == "?"
    assert found.kill(event("GMZ", line()), 0) == "?"
    # a leitura da linha de outro jogador não vota
    assert found.kill(event("Atom", line(ashn)), 0) == "?"


def test_two_nicks_of_theirs_in_the_same_text_are_a_doubt():
    # duas linhas num recorte, ou o aviso de outro por cima: o nick mais comprido não ganha por ser mais comprido
    found = match()
    assert found.kill(event("GMZ", line("GMz.100TKyno.M80 Gaveni.M80")), 0) == "?"
    assert found.death("Atom", [event("Atom", line("Gaveni.M80 Kyno.M80Atom.100T"), kind="morte")]) == "?"


def test_our_own_player_is_a_team_kill():
    found = match()
    assert found.kill(event("Atom", line("Atom.100T Kason.100T")), 0) == "TK"
    assert found.death("Kason", [event("Kason", line("Atom.100T Kason.100T"), kind="morte")]) == "TK"


def test_the_death_without_an_author_is_a_doubt():
    found = match()
    assert found.death("Kason", [event("Kason", line("Kason.100T"), kind="morte")]) == "?"


def test_each_enemy_dies_only_once_in_a_round():
    assert OP.once(["Ashn", "Kyno", "Ashn", "TK", "TK", "?"]) == ["?", "Kyno", "?", "TK", "TK", "?"]


def test_two_kills_in_one_event_have_each_its_own_line():
    found = match()
    first = line("GMz.100TAshn.M80", t=100.0, tile=0)
    second = line("GMz.100TKyno.M80", t=104.0, tile=0)
    again = line("GMz.100TAshn.M80", t=100.4, tile=1)             # a mesma linha noutra tela
    both = event("GMZ", second, again, first, count=2)
    assert [found.kill(both, k) for k in range(2)] == ["Ashn", "Kyno"]
    assert found.kill(event("GMZ", first, count=2), 0) == "?"     # (só uma linha para duas kills: não se sabe qual é qual)


def test_the_line_found_above_the_one_followed_is_the_older_kill():
    """C9 6/12 Clubhouse round 6: a 2ª kill entrou embaixo, o rastreio seguiu com ela, e a linha achada em cima 1,5 s depois é a da
    1ª. A última kill do round saía com o nome de quem morreu na penúltima."""
    found, followed, above = match(), line(t=100.0), line("GMz.100TAshn.M80", t=101.5, pos=1)
    followed.obs += [KF.Obs(100.0 + k / 2, 0, [], (0.0, False, 0.0, False)) for k in range(1, 6)]
    both = event("GMZ", followed, above, count=2)
    assert [found.kill(both, k) for k in range(2)] == ["Ashn", "?"]
    # outra tela mostrou a linha da 2ª: nada muda (os recortes votam, e aqui empatam)
    seen = event("GMZ", followed, above, line("GMz.100TKyno.M80", t=101.5, tile=1), line("GMz.100TAshn.M80", t=100.0, tile=1), count=2)
    assert [found.kill(seen, k) for k in range(2)] == ["Ashn", "?"]
    # a de antes subiu: a que nasceu em cima com outra embaixo é mesmo a nova
    followed.obs[3:] = [KF.Obs(o.t, 2, [], (0.0, False, 0.0, False)) for o in followed.obs[3:]]
    assert [found.kill(both, k) for k in range(2)] == ["?", "Ashn"]


def test_names_that_google_would_read_as_a_formula_never_leave():
    assert OP.shown("=Ashn.M80") == "Ashn" and OP.shown("-x.BD") == "x" and OP.shown("Spiff.BD.") == "Spiff"
    assert OP.shown("a.b") == "a.b"                              # (tirada a sigla, sobraria uma letra)


def test_the_grid_has_no_names():
    found, = OP.Video({"linhas": []}).matches([MatchMap(1, [])])
    assert found is None and OP.Video(None).matches([MatchMap(1, [])]) == [None]


# ------------------------------------------------------------------ nos momentos do round

SPANS = [[0, 1001.0, 1170.0, 90, 1180.0, 179.0]]


def _decided(events, died=(), **kills):
    rk_kills = {}
    for e in events:
        if e.kind == "kill":
            rk_kills[e.who] = rk_kills.get(e.who, 0) + e.count
    rk = KF.RoundKills(rk_kills, set(died), list(events))
    match_ = MatchMap(1, [RoundEvent(1190.0, 1194.0, 1, "W", "", 0.9, kills=rk)], name="Lair")
    lines = [{"tela": ln.tile, "t": ln.birth, "n": ln.seen, "obs": [[o.t, o.pos] for o in ln.obs]}
             for e in events for ln in e.lines]
    M.decide([match_], {"linhas": lines, "relogio": SPANS, "objetivo": [], **kills})
    return match_, M.round_fields(match_.rounds[0])


def _timed(t, *texts):
    ln = KF.Line(0, t, 11, [KF.Obs(t + k / 2, 0, [], (0.0, False, 0.0, False)) for k in range(6)])
    ln.reads = tuple(p for p in map(FO.parse, texts) if p is not None)
    return ln


def test_the_opponent_is_in_the_moment_and_in_the_clock_tab(tmp_path):
    events = [event("GMZ", _timed(1040.0, "GMz.100TAshn.M80"), t=1040.0),
              event("Atom", _timed(1060.0, "Atom.100TXXXXX"), t=1060.0),
              event("Kason", _timed(1090.0, "Savage.M80FKason.100T"), kind="morte", t=1090.0)]
    match_, got = _decided(events, died={"Kason"}, ocr=[], tab=tab((1100.0, THEIRS)))
    assert [(m.who, m.kind, m.clock, m.opponent) for m in got] == [
        ("GMZ", "kill", "2:20", "Ashn"), ("Atom", "kill", "2:00", "?"), ("Kason", "morreu", "1:30", "Savage")]
    assert "1 kills e mortes com o nick" not in M.summary([match_]) and "2 com o nick do adversário" in M.summary([match_])
    # sem o OCR (a grade), o campo fica vazio e a planilha do programa mostra "?"
    _, grid = _decided(events, died={"Kason"})
    assert [(m.who, m.kind, m.clock, m.opponent) for m in grid] == [
        ("GMZ", "kill", "2:20", ""), ("Atom", "kill", "2:00", ""), ("Kason", "morreu", "1:30", "")]
    assert [m.text() for m in got] == ["GMZ matou Ashn 2:20", "Atom kill 2:00", "Kason morreu para Savage 1:30"]
    assert [m.text() for m in grid] == ["GMZ kill 2:20", "Atom kill 2:00", "Kason morreu 1:30"]

    source = VideoSource(Path("v.mp4"), "vs M80 7/13 STATS", video_id="abcdefghijk", date="2026-07-13")
    rows = sheet_rows([match_], source)
    assert [c.opponent_nick for c in clock_rows(rows)] == ["Ashn", "?", "Savage"]
    assert [title for title, _ in CLOCK_COLUMNS][7:10] == ["Evento", "Opponent", "Relógio"]
    write_clock_sheet(rows, tmp_path / "aba.xlsx")
    openpyxl = pytest.importorskip("openpyxl")
    values = [list(r) for r in openpyxl.load_workbook(tmp_path / "aba.xlsx").active.iter_rows(values_only=True)]
    assert [r[7:10] for r in values[1:]] == [["Kill", "Ashn", "2:20"], ["Kill", "?", "2:00"], ["Morreu", "Savage", "1:30"]]


def test_an_error_in_the_names_leaves_the_clock(monkeypatch):
    events = [event("GMZ", _timed(1040.0, "GMz.100TAshn.M80"), t=1040.0)]
    monkeypatch.setattr(OP, "_vote", lambda *a: 1 / 0)
    _, got = _decided(events, ocr=[], tab=tab((1100.0, THEIRS)))
    assert [(m.clock, m.opponent) for m in got] == [("2:20", "?")]
    monkeypatch.setattr(OP, "Video", lambda *a: 1 / 0)
    _, got = _decided(events, ocr=[], tab=tab((1100.0, THEIRS)))
    assert [(m.clock, m.opponent) for m in got] == [("2:20", "")]


# ------------------------------------------------------------------ o que o feed guarda

def test_the_feed_lines_keep_what_was_read():
    lines = [KF.Line(0, 100.0, 8, [KF.Obs(100.0 + k, 0, [], (0.0, False, 0.0, False)) for k in range(3)])]
    texts = [[0, 0, "GMz.100TFAshn.M80", 0.9], [0, 1, "GMz.100TAshn.M80", 0.9], [0, 2, "Savage.M80Atom.100T", 0.4]]
    got = FO.feed_lines(lines, texts)
    assert got and [p.enemy for ln in got for p in ln.reads if p.killer == "GMZ"] == ["fashn.m8o", "ashn.m8o"]
    assert any(p.victim == "Atom" and p.other.startswith("savage") for ln in got for p in ln.reads)
    assert KF.Line(0, 1.0, 1, []) == KF.Line(0, 1.0, 1, [], reads=got[0].reads)      # (não entra na comparação)


# ------------------------------------------------------------------ um nome só por jogador na partida

FIVE = ("DDMan.CAG", "Nina.SCARZ", "REC.SCARZ", "ShuReap.CAG", "chibisiuuu")


@pytest.mark.parametrize("there, pairs, expected", [
    # a letra trocada: vale o que já está escrito, mesmo numa linha só (é ele corrigindo)
    ({"DOMan": 7}, {("DOMan", "DDMan.CAG"): 5}, {"DOMan": "DOMan.CAG", "DDMan.CAG": "DOMan.CAG"}),
    ({"DOMan": 1, "DDMan.CAG": 5}, {}, {"DOMan": "DOMan.CAG", "DDMan.CAG": "DOMan.CAG"}),
    ({"DOMan": 1, "DDMann": 2, "DDMan": 9}, {}, {n: "DDMann.CAG" for n in ("DOMan", "DDMan", "DDMann", "DDMan.CAG")}),
    # um lance em que ele trocou o jogador não separa os dois; vários, sim
    ({"DOMan": 3}, {("DOMan", "Nina.SCARZ"): 1}, {"DOMan": "DOMan.CAG", "DDMan.CAG": "DOMan.CAG"}),
    ({"DOMan": 4}, {("DOMan", "Nina.SCARZ"): 1, ("DOMan", "DDMan.CAG"): 3}, {"DOMan": "DOMan.CAG", "DDMan.CAG": "DOMan.CAG"}),
    ({"DDMan": 3}, {("DDMan", "DDMan.CAG"): 3}, {"DDMan": "DDMan.CAG", "DDMan.CAG": "DDMan.CAG"}),
    # muito diferente: só com vários lances em que os dois são o mesmo
    ({"chibislin": 4}, {("chibislin", "chibisiuuu"): 4}, {"chibislin": "chibislin", "chibisiuuu": "chibislin"}),
    # ... ou por ser o que sobra: o time só tem 5
    ({"chibislin": 4}, {}, {"chibislin": "chibislin", "chibisiuuu": "chibislin"}),
    ({"chibislin": 4}, {("chibislin", "Nina.SCARZ"): 1}, {"chibislin": "chibislin"}),
    ({"Canadian.SR": 4}, {("Canadian.SR", "Nina.SCARZ"): 4}, {"Canadian.SR": "Canadian.SR"}),
    # os dois jeitos de lá, de um jogador que o programa de agora não lê
    ({"Spoit.BD": 4, "Spolt": 1}, {}, {"Spoit.BD": "Spoit.BD", "Spolt": "Spoit.BD"}),
    # os lances dizem que é outro jogador
    ({"RINA": 4}, {("RINA", "REC.SCARZ"): 4}, {"RINA": "RINA"}),
    ({"RED": 1}, {("RED", "REC.SCARZ"): 1}, {"RED": "RED.SCARZ", "REC.SCARZ": "RED.SCARZ"}),
    ({"TK": 3, "?": 2, "": 1}, {}, {}),
])
def test_one_player_has_one_name(there, pairs, expected):
    assert OP.one_name(Counter(there), FIVE, Counter(pairs)) == expected


def test_two_players_with_names_alike_are_never_one():
    five = ("JJ.5F", "NJ.5F", "FO.5F", "Eddy.C9", "Ewzy.C9")
    there = Counter({"JJ.5F": 5, "NJ": 3, "Eddy": 9, "Ewzy.C9": 2})
    assert OP.one_name(there, five, Counter({("JJ.5F", "NJ.5F"): 5})) == {
        "JJ.5F": "JJ.5F", "NJ": "NJ.5F", "NJ.5F": "NJ.5F", "Eddy": "Eddy.C9", "Eddy.C9": "Eddy.C9", "Ewzy.C9": "Ewzy.C9"}
    assert OP.one_name(there, five[1:], Counter({("JJ.5F", "NJ.5F"): 1}))["JJ.5F"] == "JJ.5F"
    # ele escreveu "Ewzy" onde o programa diz "Eddy": são dois, porque o "Eddy" também está lá
    assert OP.one_name(there, five[:4], Counter({("Ewzy.C9", "Eddy.C9"): 3}))["Ewzy.C9"] == "Ewzy.C9"
    # ... mesmo que ele tenha escrito mais vezes que o outro
    assert OP.one_name(Counter({"JJ": 4, "NJ.5F": 2}), five[1:], Counter({("JJ", "NJ.5F"): 4, ("NJ.5F", "NJ.5F"): 2}))["JJ"] == "JJ"
    # duas metades da partida lidas em vídeos diferentes: somam mais de 5, e os pares mais parecidos viram um
    got = OP.one_name(Counter({"njr.DZ": 4, "J90.DZ": 5, "Fultz.DZ": 3, "Nuers.DZ": 2}),
                      ["nqr.DZ", "J80.DZ", "Fuiiz.DZ", "Naars.DZ", "Kyno.DZ"], Counter())
    assert {got.get(n, n) for n in ("nqr.DZ", "J80.DZ", "Fuiiz.DZ", "Naars.DZ")} == {"njr.DZ", "J90.DZ", "Fultz.DZ", "Nuers.DZ"}
    # ... só os que sobram: o "Ewzy" de um vídeo e o "Eddy" do outro continuam dois
    got = OP.one_name(Counter({"Ewzy.C9": 3, "Revps.C9": 2, "Spoit.C9": 2, "Rina.C9": 1}), ["Eddy.C9", "ueaps.C9", "Spoit.C9", "Rina.C9"], Counter())
    assert got["ueaps.C9"] == "Revps.C9" and got["Ewzy.C9"] == "Ewzy.C9" and got.get("Eddy.C9", "Eddy.C9") == "Eddy.C9"
    # ... e com dois pares iguais para um lugar só, nenhum
    got = OP.one_name(Counter({"Ewzy.C9": 3, "Kyno.C9": 2, "Spoit.C9": 2, "Rina.C9": 1}), ["Eddy.C9", "Kyta.C9", "Spoit.C9", "Rina.C9"], Counter())
    assert all(got.get(n, n) == n for n in ("Eddy.C9", "Ewzy.C9", "Kyno.C9", "Kyta.C9"))
    # "Edzy" é o "Eddy" com uma letra errada, e o programa de agora não leu o "Eddy": morreu num round em que o "Ewzy" também morreu
    there, now = Counter({"Edzy.C9": 8, "Ewzy.C9": 8}), ["Ewzy.C9", "Spoit.C9", "Rina.C9", "Reaps.C9"]
    apart = OP.died_together([{"Edzy.C9", "Ewzy.C9", "?"}, {"Ewzy.C9", "Ewzy", "TK"}, set()])
    assert apart == {frozenset(("Edzy.C9", "Ewzy.C9"))}
    assert OP.one_name(there, now, Counter(), apart)["Ewzy.C9"] == "Ewzy.C9" != OP.one_name(there, now, Counter(), apart)["Edzy.C9"]
    assert len(set(OP.one_name(there, now, Counter()).values())) == 1
    # nome curto parecido com outro não é ele, se os dois cabem no time
    assert OP.one_name(Counter({"RED": 1}), FIVE[1:], Counter({("RED", "REC.SCARZ"): 1})) == {"RED": "RED"}


# ------------------------------------------------------------------ a planilha do programa

def test_the_program_sheet_gives_the_names_back_and_reads_the_old_one(tmp_path):
    """A aba "Relógio das kills" de antes da coluna "Opponent" tem uma coluna a menos: os horários não podem sair do lugar."""
    events = [event("GMZ", _timed(1040.0, "GMz.100TAshn.M80"), t=1040.0)]
    match_, _ = _decided(events, ocr=[], tab=tab((1100.0, THEIRS)))
    source = VideoSource(Path("v.mp4"), "vs M80 7/13 STATS", video_id="abcdefghijk", date="2026-07-13")
    write_sheet([match_], tmp_path / "nova.xlsx", source)
    row, = read_sheet(tmp_path / "nova.xlsx")
    assert [(m.who, m.clock, m.opponent) for m in row.moments] == [("GMZ", "2:20", "Ashn")]
    openpyxl = pytest.importorskip("openpyxl")
    book = openpyxl.load_workbook(tmp_path / "nova.xlsx")
    book.worksheets[1].delete_cols([title for title, _ in CLOCK_COLUMNS].index("Opponent") + 1)
    book.save(tmp_path / "velha.xlsx")
    row, = read_sheet(tmp_path / "velha.xlsx")
    assert [(m.who, m.clock, m.opponent, m.link[-6:]) for m in row.moments] == [("GMZ", "2:20", "", row.moments[0].link[-6:])]
    assert row.moments[0].link.startswith("https://") and isinstance(row, SheetRow)
    assert [c.opponent_nick for c in clock_rows([row])] == ["?"]
