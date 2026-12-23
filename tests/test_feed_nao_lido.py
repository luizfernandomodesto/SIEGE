"""O round em que o kill feed não foi lido (``killfeed._not_read`` e ``mark_unread``): as kills saem "?", e não 0 (analista,
23/12: "essas coisas incertas ai ele poe "?" que depois eu dou um ctrl f na interrogacao e verifico manualmente").

Os casos (``data/feed_nao_lido.json.gz``) são as leituras de verdade: no DZ Acad 7/13 Chalet round 1 o vídeo começa com as
telas noutra grade, e no 5F 17/8 Bank round 1 elas não estão na tela; nos dois, nenhuma linha do feed foi lida."""

from __future__ import annotations

import datetime as dt
import gzip
import json
from pathlib import Path

import pytest

from r6rounds import analyze, answers, killfeed as KF, oficial, readings, report
from r6rounds.rounds import MatchMap, RoundEvent
from test_bombsite import _analysis
from test_oficial import block, kills_of, sheet_of, the_plan

DATA = Path(__file__).parent / "data"
MARKS = ("?", "TRUE") * 5


def _case(name, last=None):
    """O mapa do caso, decidido pela leitura dos moldes, e as leituras dele. ``last``: só até este round."""
    with gzip.open(DATA / "feed_nao_lido.json.gz", "rt", encoding="utf-8") as fh:
        case = json.load(fh)[name]
    evs = [RoundEvent(t_start=a, t_end=b, round_no=n, result=res, how="", confidence=1.0, cause=cause)
           for a, b, n, res, cause in case["rounds"][:last]]
    match, kills = MatchMap(1, evs, name=name.rsplit("_", 1)[1].capitalize()), case["kills"]
    KF.decide([match], KF.from_readings(kills), presence=kills["presenca"], profiles=KF.tile_profiles(kills["telas"]))
    KF.close_counts([match], kills)
    KF.cap_kills([match])
    return match, kills


@pytest.mark.parametrize("name, stretch, died", [
    ("dz_acad_7_13_chalet", "0:04 a 1:39", "TRUE"),
    ("s5f_8_17_bank", "1:53:37 a 2:00:37", ""),              # (o caso não tem o motivo do banner: das mortes, nada se sabe)
])
def test_a_round_without_the_feed_gets_question_marks_and_keeps_the_deaths_of_the_banner(name, stretch, died):
    match, kills = _case(name)
    ev = match.rounds[0]
    assert ev.kills.not_read
    assert report.kill_values(ev) == ("?", died) * 5 and ev.kills.died == (set(KF.NAMES) if died else set())
    assert report.kill_doubt(ev) == (
        f"kills não lidas: nenhuma linha nossa no feed do round, que ficou sem leitura de {stretch}")
    x = " X" if died else ""
    assert ev.kills.text().startswith(f"Atom ?{x}, GMZ ?{x}, Hotancold ?{x}, Spiritz ?{x}, Kason ?{x}")
    assert report.killfeed_tsv(match).split("\n")[0].split("\t")[:2] == ["?", died]


def test_a_round_that_was_read_keeps_its_numbers_also_when_nobody_of_ours_killed():
    match, kills = _case("s5f_8_17_kafe")
    assert KF.mark_unread([match], kills) == 0
    assert report.kill_values(match.rounds[1]) == (0, "TRUE") * 5 and not match.rounds[1].kills.kills
    assert not KF.round_notes(match.rounds[1])
    # o round seguinte ao que não foi lido, na mesma live
    match, kills = _case("dz_acad_7_13_chalet")
    KF.mark_unread([match], kills)
    assert not match.rounds[1].kills.not_read and sum(match.rounds[1].kills.kills.values()) >= 1


def _round(**fields):
    rk = KF.RoundKills(**fields)
    ev = RoundEvent(t_start=300.0, t_end=306.0, round_no=2, result="W", how="", confidence=1.0, kills=rk)
    before = RoundEvent(t_start=80.0, t_end=86.0, round_no=1, result="L", how="", confidence=1.0, kills=KF.RoundKills(died=set(KF.NAMES)))
    return ev, [MatchMap(1, [before, ev], name="Bank")]


LINE = {"t": 200.0}
TILES = {"telas": [{"tela": 1, "perfil": 0}, {"tela": 2, "perfil": None}]}


@pytest.mark.parametrize("found, presence, read", [
    ([LINE], [[1, 0.0, 310.0]], True),
    ([], [[1, 0.0, 310.0]], True),                           # (a grade diz que leu: valem os avisos de sempre)
    ([{"t": 120.0}], [[2, 0.0, 310.0], [1, 0.0, 130.0]], False),     # (a tela que ficou não tem o feed medido)
    ([LINE], [[2, 0.0, 310.0], [1, 0.0, 200.0]], True),      # (metade do round: os avisos de sempre)
    ([LINE], [[1, 0.0, 130.0]], True),                       # (a linha no meio do trecho: ele foi lido)
    ([{"t": 130.0}], [[1, 0.0, 130.0]], False),
    ([LINE], None, True),                                    # (leitura antiga: só vale a falta de linhas)
    ([], None, False),                                       # (nem as deles)
])
def test_what_else_makes_a_round_unread(found, presence, read):
    ev, maps = _round()
    KF.mark_unread(maps, {**TILES, "linhas": [{"t": 60.0}, *found], "presenca": presence})
    assert ev.kills.not_read is not read and not maps[0].rounds[0].kills.not_read


def test_the_five_kills_and_the_numbers_of_the_tab_stay():
    ev, maps = _round(kills={"Atom": 3, "Kason": 2})
    KF.mark_unread(maps, {"linhas": []})
    assert not ev.kills.not_read
    for tab in ({"tab": {"kills": {}}}, {"tab": {"kills": {"Atom": 2}}, "feed_kills": {}, "kills": {"Atom": 2}}):
        ev, maps = _round(**tab)
        KF.mark_unread(maps, {"linhas": []})
        assert not ev.kills.not_read


def test_the_kills_only_the_tab_shows_do_not_leave_the_zero():
    """O TAB mostra kills que o feed não leu, e a conta não deu para consertar: o 0 é de ninguém."""
    ev, maps = _round(tab={"kills": {"Atom": 2}, "died": [], "motivo": "não usado"})
    assert KF.mark_unread(maps, {"ocr": [], "linhas": [{"t": 60.0}]}) == 1
    assert report.kill_values(ev)[::2] == ("?",) * 5
    assert report.kill_doubt(ev) == ("kills não lidas: nenhuma linha nossa no feed do round, que ficou sem leitura de 2:41 a 5:00; "
                                     "TAB do round: Atom 2, GMZ 0, Hotancold 0, Spiritz 0, Kason 0 (não usado)")


def test_a_kill_seen_at_the_end_does_not_say_that_the_rest_was_read():
    ev, maps = _round(kills={"Atom": 1}, died={"Kason"}, events=[KF.FeedEvent(300.0, "kill", "Atom", 5, 2)])
    assert ev.kills.opening == ("Atom", "OPK")
    KF.mark_unread(maps, {**TILES, "linhas": [{"t": 299.0}], "presenca": [[1, 0.0, 121.0], [1, 290.0, 310.0]]})
    assert ev.kills.opening is None                       # (o começo da ação não foi lido)
    # (sem o time eliminado no banner, só se sabe das mortes vistas: o resto fica em branco, e não "não morreu")
    assert report.kill_values(ev) == ("?", "", "?", "", "?", "", "?", "", "?", "TRUE")
    # (e o aviso diz as kills que apareceram: na planilha elas são "?")
    assert KF.round_doubts(ev) == ["kills não lidas: quase toda a ação do round ficou sem leitura do feed (2:41 a 4:50); "
                                   "as kills que apareceram no resto: Atom 1"]


def test_the_first_round_of_a_map_looks_at_the_action_only():
    """A janela do 1º round começa 7 min antes do banner: as telas lidas nos bans não dizem nada da ação."""
    last = KF.FeedEvent(999.0, "kill", "Atom", 1, 2)
    ev = RoundEvent(t_start=1000.0, t_end=1006.0, round_no=1, result="L", how="", confidence=1.0,
                    kills=KF.RoundKills(kills={"Atom": 1}, events=[last]))
    kills = {**TILES, "linhas": [{"t": 600.0}, {"t": 825.0}], "presenca": [[1, 0.0, 830.0]]}
    KF.close_counts([MatchMap(1, [ev], name="Bank")], kills)
    assert not ev.kills.not_read                              # (há uma kill nossa: o ``_not_read`` não olha)
    KF.mark_unread([MatchMap(1, [ev], name="Bank")], kills)
    assert ev.kills.not_read and ev.kills.unread == [(830.0, 1000.0)]


def test_nobody_knows_the_objective_when_the_end_was_not_read():
    """Sem tela lida nos últimos 45 s, "ninguém plantou" também não foi visto por ninguém."""
    def objective(*read):
        ev, maps = _round(kills={"Atom": 1}, objective=(), events=[KF.FeedEvent(120.0, "kill", "Atom", 1, 2)])
        ev.result = "L"
        KF.mark_unread(maps, {**TILES, "linhas": [{"t": 120.0}], "presenca": [[1, 0.0, 121.0], *read]})
        assert ev.kills.not_read
        return ev.kills.objective
    assert objective() is None and objective([1, 290.0, 310.0]) == ()


def test_the_sheet_and_the_answers(tmp_path):
    """A planilha geral guarda e relê o "?", e ele nunca conta como acerto: o 0 dele não foi lido por ninguém."""
    match, kills = _case("dz_acad_7_13_chalet")
    KF.mark_unread([match], kills)
    rows = [r._replace(opponent="DZ", date="2026-07-13") for r in report.sheet_rows([match])]
    truth = answers.KillKey("DZ", dt.date(2026, 7, 13), "Chalet", {1: answers.KillRound({w: 0 for w in KF.NAMES}, set(KF.NAMES))})
    marks, _, diffs = answers.kill_marks(truth, answers.round_kills(match))
    assert marks == {1: "ERROU: kill feed não lido"} and len(diffs) == 1
    rows = report.with_kill_marks(rows, [truth])
    assert rows[0].kill_check == marks[1]
    report._write_xlsx(rows, tmp_path / "planilha.xlsx")
    again = report.read_sheet(tmp_path / "planilha.xlsx")
    assert again[0].kills == rows[0].kills == MARKS and again[1].kills == rows[1].kills
    assert report.with_kill_marks(again, [truth])[0].kill_check == marks[1]
    assert again[0].kill_doubt.startswith("kills não lidas: ")


def _plan(*his):
    """O plano do botão da oficial para os 2 rounds do DZ Acad, com o que ele já tinha em cada um."""
    match, kills = _case("dz_acad_7_13_chalet")
    KF.mark_unread([match], kills)
    rows = [r._replace(opponent="DZ", date="2026-07-13") for r in report.sheet_rows([match])]
    out = oficial._map_out(rows, {}, "vídeo")
    sheet = sheet_of(block("DZ", "2026-07-13", "Chalet", 1, [r.result for r in rows], dict(enumerate(his, start=1))))
    return out, the_plan(sheet, out)


def test_the_button_of_the_official_sheet_puts_the_question_mark():
    out, p = _plan()
    assert "kills" in out.rounds[0].unsure and "kills" not in out.rounds[1].unsure
    assert kills_of(p, 1) == dict.fromkeys(oficial.PLAYERS, "?")
    assert kills_of(p, 1, "Died") == dict.fromkeys(oficial.PLAYERS, True)
    assert "?" not in kills_of(p, 2).values()
    assert any(n.startswith("round 1: kills não lidas: ") and n.endswith('; pus "?" nas kills: confira no vídeo')
               for n in p.notes)


def test_the_question_mark_never_goes_over_what_he_filled():
    _, p = _plan({"Atom Kills": 2, "GMZ Kills": 1, "Kason Died": True})
    assert kills_of(p, 1) == {"Hotancold": 0, "Spiritz": 0, "Kason": 0}
    assert not [c for c in p.clashes if c.round == 1 and c.what == "Kills"]


@pytest.mark.parametrize("texts", [None, [[0, 0, "Atom.100T", 0.9]]])
def test_the_analysis_and_the_replay_mark_it_after_everything_else(monkeypatch, texts):
    """Na grade e na live de uma tela só (``texts``), na análise e na refação, por último."""
    calls = []
    monkeypatch.setattr(KF, "cap_kills", lambda maps: calls.append("teto"))
    monkeypatch.setattr(KF, "mark_unread", lambda maps, kills: calls.append(sorted(kills)[0] and "marca"))
    _analysis(monkeypatch, [], [(1, 250.0)], [], {}, texts)
    assert calls == ["teto", "marca"] * (len(calls) // 2) and len(calls) >= 4


def test_the_log_of_the_single_screen_does_not_count_the_round_that_was_not_read(monkeypatch):
    said, real = [], analyze.read_kills
    monkeypatch.setattr(analyze, "read_kills", lambda *a, **k: real(*a, **{**k, "log": said.append}))
    _analysis(monkeypatch, [], [(1, 250.0)], [], {}, [[0, 0, "Atom.100T", 0.9]])
    assert "  Mapa 1: kills lidos em 0 de 3 rounds" in said           # (o OCR não leu nenhuma linha dos 3)


def test_a_whole_live_read_again_without_one_round():
    """O C9 6/29 Chalet (o 2º mapa da live, o único com as linhas no caso) sem as linhas do round 3: só ele muda, para "?".
    (A leitura é de antes da ``presenca``: só a falta de linhas diz que ele não foi lido.)"""
    data = readings.load(Path(__file__).parent / "kills_reais" / "c9_6_29_chalet.json.gz")
    match = readings.replay(data)[1]
    before = [report.kill_values(ev) for ev in match.rounds]
    lo, hi = match.rounds[1].t_end + 1, match.rounds[2].t_end + 5
    data["kills"]["linhas"] = [ln for ln in data["kills"]["linhas"] if not lo <= ln["t"] <= hi]
    after = [report.kill_values(ev) for ev in readings.replay(data)[1].rounds]
    assert set(after[2][::2]) == {"?"} and not any("?" in values for values in before)
    assert [n for n, (a, b) in enumerate(zip(before, after)) if a != b] == [2]
