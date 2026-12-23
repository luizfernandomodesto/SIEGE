"""O que o relógio do round marcava em cada kill e em cada morte nossa (``momentos``): pedido do analista em 23/12."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from r6rounds import killfeed as KF
from r6rounds import momentos as M
from r6rounds.answers import read_tables
from r6rounds.report import (CLOCK_COLUMNS, CLOCK_TAB, combined_rows, clock_rows, read_sheet, sheet_rows, sheet_text, summary_text,
                             write_clock_sheet, write_combined_sheet, write_outputs, write_sheet)
from r6rounds.rounds import MatchMap, RoundEvent
from r6rounds.video import VideoSource

# A ação começa no segundo 1000 do vídeo e o relógio chegaria a 0:00 no 1180; a tela 1 chega 2 s atrasada; a 3 não tem relógio
SPANS = [[0, 1001.0, 1170.0, 90, 1180.0, 179.0], [1, 1003.0, 1172.0, 88, 1182.0, 178.0], [2, 1001.0, 1170.0, 80, 1180.2, 179.0]]


def _round(rk=None, no=1, t=1190.0, result="W", **more):
    return RoundEvent(t, t + 4, no, result, "", 0.9, kills=rk, **more)


def _lines(rows: dict) -> tuple:
    """{tela: [(hora em que a linha entrou, fileira, quantas vezes foi vista)]}."""
    return tuple(KF.Line(tile, t, n, [KF.Obs(t + k / 2, pos, [], (0.0, False, 0.0, False)) for k in range(min(n, 6))])
                 for tile, found in rows.items() for t, pos, n in found)


def _event(kind, who, rows, **more):
    lines = _lines(rows)
    count = more.pop("count", 1)
    order = {tile: (found[0][0], -found[0][1]) for tile, found in rows.items()}
    return KF.FeedEvent(min(ln.birth for ln in lines), kind, who, count, len(rows), order, lines=lines, **more)


def _rk(events, died=(), **more):
    kills = {}
    for e in events:
        if e.kind == "kill":
            kills[e.who] = kills.get(e.who, 0) + e.count
    return KF.RoundKills(kills, set(died), list(events), **more)


def _decided(rk, spans=SPANS, plants=(), **more):
    """Os campos do round, como saem no resultado.txt."""
    match = MatchMap(1, [_round(rk, **more)], name="Lair")
    lines = [{"tela": ln.tile, "t": ln.birth, "n": ln.seen, "obs": [[o.t, o.pos] for o in ln.obs]}
             for e in rk.events + rk.order_only for ln in e.lines]
    M.decide([match], {"linhas": lines, "relogio": spans, "objetivo": list(plants)})
    return [m.text() for m in M.round_fields(match.rounds[0])]


def _plant(t, tiles, support=200):
    return {"t": t, "apoio": support, "telas": {str(k): {"caixa": [0, 0, 9, 9], "quadros": []} for k in tiles}}


def test_the_example_of_the_analyst():
    """"Spiritz pegou 2 kills no round e morreu": Spiritz kill 2:20, Spiritz kill 2:00, Spiritz morreu 1:30."""
    rk = _rk([_event("kill", "Spiritz", {0: [(1039.6, 0, 11)], 1: [(1041.6, 0, 11)]}),
              _event("kill", "Spiritz", {0: [(1059.6, 0, 11)], 2: [(1060.0, 0, 11)]}),
              _event("morte", "Spiritz", {0: [(1089.6, 0, 11)]})], died={"Spiritz"})
    assert _decided(rk) == ["Spiritz kill 2:20", "Spiritz kill 2:00", "Spiritz morreu 1:30"]


def test_two_kills_in_one_event_are_two_fields():
    rk = _rk([_event("kill", "Atom", {0: [(1040.0, 0, 11), (1043.0, 0, 11)], 1: [(1042.0, 0, 11), (1045.0, 0, 11)],
                                      2: [(1040.0, 0, 4)]}, count=2)])
    assert _decided(rk) == ["Atom kill 2:20", "Atom kill 2:17"]


def test_the_tile_that_saw_the_line_late_does_not_count():
    """A tela 1 voltou ao feed 4 s depois (a linha já estava na 2ª fileira): vale a hora das que a viram entrar."""
    rk = _rk([_event("kill", "Atom", {1: [(1046.0, 1, 3)], 0: [(1040.0, 0, 11)]})])
    assert _decided(rk) == ["Atom kill 2:20"]
    # só a tela que a achou tarde: não dá para saber
    assert _decided(_rk([_event("kill", "Atom", {1: [(1046.0, 1, 3)]})])) == ["Atom kill ?"]
    # a linha que nasceu na 2ª fileira junto com a de baixo entrou nessa hora mesmo
    rk = _rk([_event("kill", "Atom", {0: [(1040.0, 1, 5)]}), _event("kill", "GMZ", {0: [(1040.0, 0, 5)]})])
    assert _decided(rk) == ["Atom kill 2:20", "GMZ kill 2:20"]


def test_tiles_that_disagree_give_no_clock():
    rk = _rk([_event("kill", "Atom", {0: [(1040.0, 0, 4)], 1: [(1062.0, 0, 4)]})])
    assert _decided(rk) == ["Atom kill ?"]


def test_the_tile_without_a_clock_uses_the_others():
    """A tela 3 não mostrou o relógio neste round, mas no anterior, sim: 1 s atrás da 0."""
    before = [[0, 801.0, 900.0, 50, 980.0, 179.0], [3, 802.0, 901.0, 50, 981.0, 179.0]]
    rk = _rk([_event("kill", "Atom", {3: [(1041.0, 0, 11)]})])
    assert _decided(rk, spans=before + SPANS[:1]) == ["Atom kill 2:20"]
    assert _decided(rk, spans=SPANS[:1]) == ["Atom kill ?"]              # o atraso dela não foi medido
    assert _decided(rk, spans=[]) == ["Atom kill ?"]                     # leitura antiga, sem o relógio


def test_after_the_plant_the_time_since_it():
    rk = _rk([_event("kill", "Kason", {0: [(1100.0, 0, 11)]}), _event("kill", "Kason", {0: [(1152.5, 0, 11)]}),
              _event("morte", "Kason", {0: [(1155.4, 0, 11)], 1: [(1157.4, 0, 11)]})],
             died={"Kason"}, objective=("Kason", "plant"))
    spans = [[0, 1001.0, 1139.5, 70, 1180.0, 179.0], [1, 1003.0, 1141.5, 68, 1182.0, 178.0]]
    assert _decided(rk, spans, [_plant(1140.0, (0, 1))]) == [
        "Kason kill 1:20", "Kason plant 0:40", "Kason kill plant +0:12", "Kason morreu plant +0:15"]
    # o retângulo que aparece solto, com o relógio ainda andando depois dele, não é o plant
    assert _decided(rk, SPANS, [_plant(1140.0, (0, 1))])[1:] == [
        "Kason kill 0:27", "Kason morreu 0:24", "Kason plant ?"]


def test_the_plant_of_another_round_is_not_this_one():
    """O vídeo que começa no meio do round anterior: a janela do 1º round pega o plant dele."""
    before = [[0, 801.0, 860.0, 30, 875.0, 74.0]]
    rk = _rk([_event("kill", "GMZ", {0: [(1100.0, 0, 11)]})], objective=())
    assert _decided(rk, before + SPANS, [_plant(900.0, (0,))]) == ["GMZ kill 1:20"]
    assert _decided(rk, SPANS, [_plant(900.0, (0,))]) == ["GMZ kill 1:20"]


def test_no_clock_when_the_screen_may_not_show_it():
    """O último relógio lido foi 0:40. O plant é certo e a hora dele não: a kill de 12 s depois não sai com o relógio que a tela
    não mostrava. Sem plant nenhum, até 6 s depois da última leitura vale a conta."""
    spans = [[0, 1001.0, 1139.5, 70, 1180.0, 179.0]]
    kills = [_event("kill", "GMZ", {0: [(1100.0, 0, 11)]}), _event("kill", "GMZ", {0: [(1145.0, 0, 11)]}),
             _event("kill", "GMZ", {0: [(1152.0, 0, 11)]})]
    assert _decided(_rk(kills, objective=(None, "plant")), spans) == ["GMZ kill 1:20", "GMZ kill ?", "GMZ kill ?", "? plant ?"]
    assert _decided(_rk(kills, objective=()), spans) == ["GMZ kill 1:20", "GMZ kill 0:35", "GMZ kill ?"]


def test_the_scoreboard_says_nobody_planted():
    spans = [[0, 1001.0, 1139.5, 70, 1180.0, 179.0]]
    rk = _rk([_event("kill", "GMZ", {0: [(1100.0, 0, 11)]})], objective=())
    assert _decided(rk, spans, [_plant(1140.0, (0,))], cause="kills") == ["GMZ kill 1:20"]
    assert _decided(rk, spans, [_plant(1140.0, (0,), support=5)], cause="objetivo", side="DEF") == [
        "GMZ kill 1:20", "Adversário plant 0:40"]
    assert _decided(rk, spans, [_plant(1140.0, (0,), support=5)]) == ["GMZ kill 1:20"]     # solto, sem mais nada que diga


def test_the_plant_after_the_clock_reached_zero():
    spans = [[0, 1001.0, 1179.0, 90, 1180.0, 179.0]]
    rk = _rk([_event("kill", "GMZ", {0: [(1195.0, 0, 11)]})], objective=("GMZ", "plant"))
    assert _decided(rk, spans, [_plant(1185.0, (0,))], t=1200.0) == ["GMZ plant 0:00", "GMZ kill plant +0:10"]


@pytest.mark.parametrize("objective, side, shown", [
    (("Atom", "plant"), "ataque", "Atom plant 0:40"), ((None, "plant"), "ataque", "? plant 0:40"),
    ((), "defesa", "Adversário plant 0:40"), (("GMZ", "defuse"), "defesa", "Adversário plant 0:40"), ((), "ataque", "? plant 0:40")])
def test_who_planted(objective, side, shown):
    from r6rounds.cause import ATK, DEF

    spans = [[0, 1001.0, 1139.5, 70, 1180.0, 179.0]]
    rk = _rk([_event("kill", "GMZ", {0: [(1100.0, 0, 11)]})], objective=objective)
    assert _decided(rk, spans, [_plant(1140.0, (0,))], side={"ataque": ATK, "defesa": DEF}[side]) == ["GMZ kill 1:20", shown]


def test_the_death_seen_only_in_the_icons():
    rk = _rk([_event("kill", "GMZ", {0: [(1100.0, 0, 11)]})], died={"Atom", "Kason"}, icon_deaths=[("Atom", 1050.0)],
             icon_times={1050.0: {0: 1050.0, 1: 1052.0}})
    assert _decided(rk) == ["Atom morreu 2:10", "GMZ kill 1:20", "Kason morreu ?"]


def test_the_kill_that_only_the_count_gave_has_no_clock():
    rk = _rk([KF.FeedEvent(1040.0, "kill", "Atom", 1, 0, {}, filled=True)])
    assert _decided(rk) == ["Atom kill ?"]
    assert rk.moments[0].t is None


# --- a garantia: um campo por kill e por morte, sempre --------------------------------------------------------------------

def _counts(found):
    out = {}
    for m in found:
        out[m.who, m.kind] = out.get((m.who, m.kind), 0) + 1
    return out


SEEN = [M.Moment("Atom", "kill", "2:20", 1040.0), M.Moment("GMZ", "morreu", "2:10", 1050.0),
        M.Moment("Atom", "kill", "2:00", 1060.0), M.Moment("Atom", "plant", "0:40", 1140.0)]


@pytest.mark.parametrize("kills, died", [
    ({}, set()), ({"Atom": 2}, {"GMZ"}), ({"Atom": 1}, set()), ({"Atom": 5}, {"Atom", "GMZ"}),
    ({"Kason": 3, "Spiritz": 2}, {"Hotancold"}), ({"Atom": 0, "GMZ": 1}, {"GMZ", "Kason", "Atom", "Spiritz", "Hotancold"})])
@pytest.mark.parametrize("seen", [[], None, SEEN, SEEN * 2])
def test_one_field_for_each_kill_and_each_death(kills, died, seen):
    found = [m for m in M.fields(kills, died, seen) if m.kind != "plant"]
    want = {(w, "kill"): n for w, n in kills.items() if n} | {(w, "morreu"): 1 for w in died}
    assert _counts(found) == want


def test_the_fields_that_the_count_does_not_explain():
    assert [m.text() for m in M.fields({"Atom": 3}, {"GMZ"}, SEEN)] == [
        "Atom kill 2:20", "GMZ morreu 2:10", "Atom kill 2:00", "Atom plant 0:40", "Atom kill ?"]
    # uma kill a menos que os momentos, sem saber qual sobra: nenhuma hora é inventada
    assert [m.text() for m in M.fields({"Atom": 1}, {"GMZ"}, SEEN)] == ["GMZ morreu 2:10", "Atom plant 0:40", "Atom kill ?"]
    # a mesma linha lida de novo, logo depois: vale a 1ª
    again = [SEEN[0], SEEN[0]._replace(clock="2:16", t=1044.0)]
    assert [m.text() for m in M.fields({"Atom": 1}, set(), again)] == ["Atom kill 2:20"]


def test_the_count_changed_after_the_reading():
    """O TAB (``tabkd``) e as exceções do analista (``video.KILL_FIXES``) mudam a conta depois: os campos vão junto."""
    rk = _rk([_event("kill", "Atom", {0: [(1040.0, 0, 11)]})])
    match = MatchMap(1, [_round(rk)], name="Kafe")
    M.decide([match], {"linhas": [], "relogio": SPANS})
    rk.kills, rk.died = {"Atom": 1, "GMZ": 2}, {"Kason"}
    assert [m.text() for m in M.round_fields(match.rounds[0])] == [
        "Atom kill 2:20", "GMZ kill ?", "GMZ kill ?", "Kason morreu ?"]
    assert M.round_fields(_round(None)) == []


# --- onde aparece ---------------------------------------------------------------------------------------------------------

SOURCE = VideoSource(Path("v.mp4"), "vs DZ 7/13 STATS", video_id="abcdefghijk", page_url="https://youtu.be/abcdefghijk",
                     date="2026-07-13")


def _match(name="Chalet", number=1):
    rk = _rk([_event("kill", "Spiritz", {0: [(1040.0, 0, 11)]}), _event("morte", "Spiritz", {0: [(1090.0, 0, 11)]})],
             died={"Spiritz"}, objective=())
    first = MatchMap(number, [_round(rk), _round(_rk([], objective=()), 2, 1400.0, "L"), _round(None, 3, 1600.0)], name=name)
    M.decide([first], {"linhas": [], "relogio": SPANS})
    return first


def test_the_text_and_the_report(tmp_path):
    write_outputs(SOURCE, [_match()], tmp_path)
    text = (tmp_path / "resultado.txt").read_text(encoding="utf-8")
    block = text[text.index("Relógio das kills"):].splitlines()
    assert block[1:4] == ["  round 1:", "    Spiritz kill 2:20", "    Spiritz morreu 1:30"]
    page = (tmp_path / "relatorio.html").read_text(encoding="utf-8")
    assert "<a href='https://www.youtube.com/watch?v=abcdefghijk&amp;t=1035s'>Spiritz kill 2:20</a><br>" in page
    # (as colunas para copiar não mudam)
    assert sheet_text(_match()) == (tmp_path / "mapa1.txt").read_text(encoding="utf-8").rstrip("\n")
    # sem kills lidos, nada disso aparece
    empty = MatchMap(1, [_round(None)], name="Lair")
    assert "Relógio" not in summary_text(SOURCE, [empty])


def test_the_second_tab_of_the_sheet(tmp_path):
    path = tmp_path / "planilha.xlsx"
    write_sheet([_match(), _match(number=2)], path, SOURCE)
    openpyxl = pytest.importorskip("openpyxl")
    book = openpyxl.load_workbook(path)
    assert book.sheetnames == ["Rounds", CLOCK_TAB]
    rows = [list(r) for r in book[CLOCK_TAB].iter_rows(values_only=True)]
    assert rows[0] == [title for title, _ in CLOCK_COLUMNS]
    assert rows[1][1:] == ["DARKZERO", "Chalet", 1, None, "W", "Spiritz", "Kill", "2:20",
                           "https://www.youtube.com/watch?v=abcdefghijk&t=1035s"]
    assert [r[6:9] for r in rows[1:]] == [["Spiritz", "Kill", "2:20"], ["Spiritz", "Morreu", "1:30"]] * 2
    # de volta: as linhas do vídeo com os momentos, também no mapa jogado duas vezes
    again = read_sheet(path)
    assert [[m.text() for m in r.moments] for r in again] == [["Spiritz kill 2:20", "Spiritz morreu 1:30"], [], []] * 2
    assert clock_rows(again) == clock_rows(sheet_rows([_match(), _match(number=2)], SOURCE))
    write_clock_sheet(again, tmp_path / "so_a_aba.xlsx")
    assert openpyxl.load_workbook(tmp_path / "so_a_aba.xlsx").sheetnames == [CLOCK_TAB]


def test_the_first_tab_does_not_change(tmp_path):
    """A aba dos rounds sai a mesma, byte por byte, com ou sem a segunda."""
    match = _match()
    write_sheet([match], tmp_path / "a.xlsx", SOURCE)
    for ev in match.rounds:
        if ev.kills is not None:
            ev.kills.moments = None
    write_sheet([match], tmp_path / "b.xlsx", SOURCE)
    first = [zipfile.ZipFile(tmp_path / f"{x}.xlsx").read("xl/worksheets/sheet1.xml") for x in "ab"]
    assert first[0] == first[1]
    assert read_tables(tmp_path / "a.xlsx")[0] == read_tables(tmp_path / "b.xlsx")[0]


def test_the_combined_sheet_keeps_the_clocks(tmp_path):
    """A geral é refeita das pastas dos vídeos: os momentos vêm da 2ª aba de cada um; vídeo sem ela (versão antiga) sai "?"."""
    new, old = tmp_path / "vs_DZ_7_13_STATS_abcdefghijk", tmp_path / "vs_OXG_7_14_STATS_bbcdefghijk"
    write_outputs(SOURCE, [_match()], new)
    write_sheet([_match()], new / "planilha.xlsx", SOURCE)
    old.mkdir()
    write_sheet([_match()], old / "planilha.xlsx",
                VideoSource(Path("w.mp4"), "vs OXG 7/14 STATS", video_id="bbcdefghijk", date="2026-07-14"))
    _drop_tab(old / "planilha.xlsx")
    rows = combined_rows(tmp_path)
    assert [(c.opponent, c.who, c.event, c.clock) for c in clock_rows(rows)] == [
        ("DARKZERO", "Spiritz", "Kill", "2:20"), ("DARKZERO", "Spiritz", "Morreu", "1:30"),
        ("OXG", "Spiritz", "Kill", "?"), ("OXG", "Spiritz", "Morreu", "?")]
    path = write_combined_sheet(tmp_path)
    assert len(read_tables(path)) == 2 and len(read_tables(path)[1]) == 5


def test_the_sheet_of_a_video_chosen_as_the_answers(tmp_path):
    """A planilha de um vídeo escolhida como gabarito é lida como antes: a aba nova não vira uma partida por linha."""
    from r6rounds.answers import read_answer_file

    for name in ("a", "b"):
        write_sheet([_match(), _match(number=2)], tmp_path / f"{name}.xlsx", SOURCE)
    _drop_tab(tmp_path / "b.xlsx")
    new, old = (read_answer_file(tmp_path / f"{name}.xlsx") for name in ("a", "b"))
    assert (new.keys, new.ban_keys, new.kill_keys, new.listed) == (old.keys, old.ban_keys, old.kill_keys, old.listed)
    assert len(new.keys) == 2


def _drop_tab(path: Path) -> None:
    with zipfile.ZipFile(path) as zf:
        files = {n: zf.read(n) for n in zf.namelist()}
    del files["xl/worksheets/sheet2.xml"]
    book = files["xl/workbook.xml"].decode()
    start, end = book.index('<sheet name="Relógio'), book.index("</sheets>")
    files["xl/workbook.xml"] = (book[:start] + book[end:]).encode()
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)


def test_the_given_kills_get_their_fields_in_the_combined_sheet():
    """``video.KILL_FIXES`` também vale para a planilha de um vídeo já rodado: os campos seguem a conta nova."""
    from r6rounds.report import SheetRow, with_kill_fixes

    row = SheetRow(date="2026-06-21", opponent="M80", map="Kafe", round=1, result="W", kills=(1, "FALSE", 0, "FALSE", 0, "FALSE", 0, "FALSE", 0, "FALSE"),
                   moments=(M.Moment("GMZ", "kill", "1:10", 60.0),))
    fixed, = with_kill_fixes([row], "M80_6_21_CtfI9QzdeJs")
    assert [(c.who, c.event, c.clock) for c in clock_rows([fixed])] == [
        ("GMZ", "Kill", "1:10"), ("GMZ", "Kill", "?"), ("Hotancold", "Kill", "?"), ("Kason", "Kill", "?"), ("Kason", "Kill", "?")]


def test_the_given_planter_gets_the_name_in_the_plant():
    """``video.OBJECTIVE_FIXES`` põe o nome depois da leitura: o plant nosso que estava "?" sai com ele, na live e na planilha de
    um vídeo já rodado; o plant deles nunca ganha o nome de quem desativou."""
    from r6rounds.report import SheetRow

    rk = _rk([], objective=("Kason", "plant"), moments=[M.Moment("?", "plant", "0:41", 60.0)])
    assert [m.text() for m in M.round_fields(_round(rk))] == ["Kason plant 0:41"]
    rk = _rk([], objective=("Kason", "defuse"), moments=[M.Moment(M.THEIRS, "plant", "0:41", 60.0)])
    assert [m.text() for m in M.round_fields(_round(rk))] == ["Adversário plant 0:41"]
    row = SheetRow(date=None, opponent="", map="Bank", round=7, result="W", kills=(0, "FALSE") * 5,
                   obj=("FALSE", "FALSE", "TRUE", "FALSE", "FALSE"), moments=(M.Moment("?", "plant", "0:41", 60.0),))
    assert [(c.who, c.event, c.clock) for c in clock_rows([row])] == [("Hotancold", "Plant", "0:41")]
    assert [(c.who, c.event) for c in clock_rows([row._replace(obj=("?",) * 5)])] == [("?", "Plant")]


def test_the_old_line_found_again_after_the_banner_has_no_clock():
    """A linha velha que as telas mostram de novo depois do banner (``FeedEvent.late`` com ``old_lines``): as duas concordam na
    hora em que ela voltou, que não é a da morte."""
    rows = {0: [(1163.0, 1, 11)], 2: [(1163.0, 1, 9)]}
    seen = _event("morte", "Hotancold", rows)
    assert _decided(_rk([seen], died={"Hotancold"})) == ["Hotancold morreu 0:17"]
    again = _event("morte", "Hotancold", rows, late=True, old_lines=True)
    assert _decided(_rk([again], died={"Hotancold"})) == ["Hotancold morreu ?"]
    # (a dos nicks aprendidos, ``_add_extra``, também é "late", mas é de dentro do round)
    learned = _event("morte", "Hotancold", rows, late=True, old_lines=True, extra=True)
    assert _decided(_rk([learned], died={"Hotancold"})) == ["Hotancold morreu 0:17"]
    assert _decided(_rk([again], died={"Hotancold"}, icon_seen=[("Hotancold", 1158.0)], icon_times={1158.0: {0: 1158.0}})) == [
        "Hotancold morreu 0:22"]


def test_the_line_hidden_until_after_the_banner_in_a_single_screen():
    """Na live de uma tela só, a linha que só aparece bem depois do começo do banner é de antes dele (a tela escondia o feed)."""
    spans = [[0, 1001.0, 1099.5, 70, 1180.0, 179.0]]
    event = lambda t: _rk([_event("kill", "Atom", {0: [(t, 0, 7)]})])
    assert _decided(event(1100.5), spans, t=1100.0) == ["Atom kill 1:19"]
    assert _decided(event(1102.0), spans, t=1100.0) == ["Atom kill ?"]
    # (na grade a tela pode chegar atrasada: o banner é o da mais adiantada, e o relógio é o da própria tela)
    late = [[0, 1001.0, 1099.5, 70, 1180.0, 179.0], [1, 1003.0, 1101.5, 70, 1182.0, 179.0]]
    assert _decided(_rk([_event("kill", "Atom", {1: [(1102.0, 0, 7)]})]), late, t=1100.0) == ["Atom kill 1:20"]


def test_with_the_same_clock_the_line_above_comes_first():
    """Duas kills no mesmo segundo saem na ordem do feed (a linha de cima é a mais velha), e não na dos jogadores."""
    atom = _event("kill", "Atom", {0: [(1100.0, 0, 9)], 2: [(1100.0, 0, 9)]})
    kason = _event("kill", "Kason", {0: [(1100.0, 1, 9)], 2: [(1100.0, 1, 9)]})
    spiritz = _event("morte", "Spiritz", {0: [(1100.0, 2, 9)], 2: [(1100.0, 2, 9)]})
    got = _decided(_rk([atom, kason, spiritz], died={"Spiritz"}))
    assert got == ["Spiritz morreu 1:20", "Kason kill 1:20", "Atom kill 1:20"]
    # sem uma tela que mostre as duas, fica a dos jogadores
    kason = _event("kill", "Kason", {1: [(1102.0, 0, 9)]})
    assert _decided(_rk([atom, kason])) == ["Atom kill 1:20", "Kason kill 1:20"]
