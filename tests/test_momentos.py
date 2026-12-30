"""O que o relógio do round marcava em cada kill e em cada morte nossa (``momentos``): pedido do analista em 23/12."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from r6rounds import killfeed as KF
from r6rounds import momentos as M
from r6rounds.answers import read_tables
from r6rounds.report import (CLOCK_COLUMNS, CLOCK_TAB, combined_rows, clock_rows, objective_values, read_sheet, sheet_rows, sheet_text,
                             summary_text, write_clock_sheet, write_combined_sheet, write_outputs, write_sheet)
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
    rk = lambda: _rk([_event("kill", "GMZ", {0: [(1100.0, 0, 11)]})], objective=())
    assert _decided(rk(), spans, [_plant(1140.0, (0,))], cause="kills") == ["GMZ kill 1:20"]
    assert _decided(rk(), spans, [_plant(1140.0, (0,), support=5)], cause="objetivo", side="DEF") == [
        "GMZ kill 1:20", "Adversário plant 0:40"]
    assert _decided(rk(), spans, [_plant(1140.0, (0,), support=5)]) == ["GMZ kill 1:20"]     # solto, sem mais nada que diga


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


def _objective(rk, plants=(), **ev):
    """O Objetivo do round depois dos lances (``momentos._ours_unnamed``), e os campos."""
    match = MatchMap(1, [_round(rk, **ev)], name="Lair")
    M.decide([match], {"linhas": [], "relogio": [[0, 1001.0, 1139.5, 70, 1180.0, 179.0]], "objetivo": list(plants)})
    return rk.objective, [m.text() for m in M.round_fields(match.rounds[0])], match


@pytest.mark.parametrize("ev, was, shown", [
    ({"side": "ATK"}, (), (None, "plant")),                             # o plant é nosso e ninguém sabe de quem: nunca "ninguém"
    ({"side": "ATK", "result": "L"}, (), (None, "plant")),              # (também no round perdido)
    ({"side": "DEF"}, (), (None, "defuse")),                            # plant deles e o round é nosso: nós desativamos
    ({}, (), (None, "")),                                               # sem o lado: plant nosso ou desativação nossa
    ({"side": "DEF", "result": "L"}, (), ()),                           # eles plantaram e ganharam: nada nosso
    ({"side": "ATK"}, ("Atom", "plant"), ("Atom", "plant")),            # o que tem nome não muda
    ({"side": "DEF"}, ("Kason", "defuse"), ("Kason", "defuse")),
    ({"side": "DEF"}, None, None),                                      # Objetivo não lido
])
def test_the_objective_agrees_with_the_moments(ev, was, shown):
    objective, fields, match = _objective(_rk([], objective=was), [_plant(1140.0, (0,))], **ev)
    assert [f.split()[1] for f in fields] == ["plant"] and objective == shown
    values = objective_values(match.rounds[0])
    assert values == (() if shown is None else ("?",) * 5 if shown[:1] == (None,) else tuple(
        "TRUE" if shown and who == shown[0] else "FALSE" for who in KF.NAMES))


def test_the_text_of_the_objective_without_the_side():
    """Sem o lado do round não se sabe se foi plant ou desativação, e o resultado.txt diz isso."""
    for ev, said in ({}, "plantou ou desativou: ?"), ({"side": "ATK"}, "; plantou: ?"), ({"side": "DEF"}, "; desativou: ?"):
        rk = _rk([], objective=())
        _objective(rk, [_plant(1140.0, (0,))], **ev)
        assert said in rk.text()


def test_the_objective_stays_empty_without_a_plant():
    assert _objective(_rk([], objective=()), side="ATK")[0] == ()
    # o ícone firme do placar diz que ninguém plantou: o vermelho solto não vale
    assert _objective(_rk([], objective=()), [_plant(1140.0, (0,))], side="ATK", cause="kills")[0] == ()


def test_why_the_objective_is_in_doubt():
    rk = _rk([], died=set(KF.NAMES) - {"Kason"}, objective=())
    _objective(rk, [_plant(1140.0, (0,))], side="DEF")
    assert rk.objective_note == ("houve plant deles e nós ganhamos o round, o que só dá com a desativação; "
                                 "dos nossos, só o Kason estava vivo")


def test_the_death_seen_only_in_the_icons():
    rk = _rk([_event("kill", "GMZ", {0: [(1100.0, 0, 11)]})], died={"Atom", "Kason"}, icon_deaths=[("Atom", 1050.0)],
             icon_times={"Atom": {0: 1050.0, 1: 1052.0}})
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
    assert [line[:23].rstrip() for line in block[1:4]] == ["  round 1:", "    Spiritz kill 2:20", "    Spiritz morreu 1:30"]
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
    assert rows[1][1:] == ["DARKZERO", "Chalet", 1, None, "W", "Spiritz", "Kill", "?", "2:20",
                           "https://www.youtube.com/watch?v=abcdefghijk&t=1035s"]
    assert [r[6:10] for r in rows[1:]] == [["Spiritz", "Kill", "?", "2:20"], ["Spiritz", "Morreu", "?", "1:30"]] * 2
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


def test_an_error_in_the_clocks_does_not_lose_the_sheet(tmp_path, monkeypatch):
    """O relógio é só mais um campo: um erro na conta dele não pode impedir a gravação da planilha, do resultado.txt e do
    relatório. A primeira aba sai a mesma, as kills saem "?" na segunda, e o erro fica dito nos textos."""
    from r6rounds import report

    write_sheet([_match()], tmp_path / "a.xlsx", SOURCE)

    def boom(*_):
        raise RuntimeError("quebrou")
    monkeypatch.setattr(report, "round_fields", boom)
    write_outputs(SOURCE, [_match()], tmp_path / "live")
    path = tmp_path / "live" / "planilha.xlsx"
    assert read_tables(path)[0] == read_tables(tmp_path / "a.xlsx")[0]
    assert [r[6:10] for r in read_tables(path)[1][1:]] == [["Spiritz", "Kill", "?", "?"], ["Spiritz", "Morreu", "?", "?"]]
    text = (tmp_path / "live" / "resultado.txt").read_text(encoding="utf-8")
    assert "    erro do programa (RuntimeError: quebrou)" in text and "Kills e mortes" in text
    assert "erro do programa (RuntimeError: quebrou)" in (tmp_path / "live" / "relatorio.html").read_text(encoding="utf-8")
    # e um erro na própria aba só deixa a planilha sem ela
    monkeypatch.setattr(report, "moment_fields", boom)
    write_sheet([_match()], tmp_path / "b.xlsx", SOURCE)
    assert len(read_tables(tmp_path / "b.xlsx")) == 1
    assert read_tables(tmp_path / "b.xlsx")[0] == read_tables(tmp_path / "a.xlsx")[0]


@pytest.mark.parametrize("links, second", [(True, ("L", "Defesa")), (False, ("L", "Defesa")), (True, ("W", "Ataque"))])
def test_the_plant_that_opens_the_round_of_the_second_game(tmp_path, links, second):
    """O mesmo mapa duas vezes no vídeo: o plant que é o primeiro do round 3 do 2º jogo ia, ao reler a planilha, para o fim do round 3
    do 1º. Quem separa é o link (o 2º jogo começa depois) ou, no arquivo do PC, o lado e o resultado."""
    from r6rounds.report import SheetRow, _write_xlsx

    url = lambda t: f"https://www.youtube.com/watch?v=abcdefghijk&t={t}s" if links else ""
    kills = lambda n, died: (n, died) + (0, "FALSE") * 4
    row = SheetRow(date="2026-06-09", opponent="SSG", map="Bank", round=3, result="W", side="Ataque", obj=("FALSE",) * 5)
    first = row._replace(kills=kills(1, "FALSE"), link=url(50), moments=(
        M.Moment("Atom", "kill", "2:20", 100.0, url(95)), M.Moment("?", "plant", "1:30", 150.0, url(145))))
    other = row._replace(result=second[0], side=second[1], kills=kills(0, "TRUE"), link=url(4900), moments=(
        M.Moment(M.THEIRS, "plant", "1:10", 5000.0, url(4995)), M.Moment("Atom", "morreu", "plant +0:12", 5012.0, url(5007))))
    _write_xlsx([first, other], tmp_path / "a.xlsx")
    again = read_sheet(tmp_path / "a.xlsx")
    assert [[m.text() for m in r.moments] for r in again] == [[m.text() for m in r.moments] for r in (first, other)]


def test_the_clock_typed_in_excel(tmp_path):
    """O analista escreve 1:05 no lugar de um "?": o Excel guarda uma hora (uma fração do dia), e na planilha geral saía 0.0451388."""
    from r6rounds.report import _typed_clock

    path = tmp_path / "planilha.xlsx"
    write_sheet([_match()], path, SOURCE)
    openpyxl = pytest.importorskip("openpyxl")
    import datetime

    book = openpyxl.load_workbook(path)
    book[CLOCK_TAB]["J2"] = datetime.time(1, 5)
    book.save(path)
    assert [m.text() for m in read_sheet(path)[0].moments] == ["Spiritz kill 1:05", "Spiritz morreu 1:30"]
    assert [_typed_clock(x) for x in ("0.0451388888888889", "3.125E-2", "0.125", "6.9444444444444447E-4")] == ["1:05", "0:45", "3:00", "0:01"]
    assert [_typed_clock(x) for x in ("2:34", "plant +0:12", "?", "")] == ["2:34", "plant +0:12", "?", ""]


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
    rows = {0: [(1163.0, 1, 5)], 2: [(1163.0, 1, 6)]}
    seen = _event("morte", "Hotancold", rows)
    assert _decided(_rk([seen], died={"Hotancold"})) == ["Hotancold morreu 0:17"]
    again = _event("morte", "Hotancold", rows, late=True, old_lines=True)
    assert _decided(_rk([again], died={"Hotancold"})) == ["Hotancold morreu ?"]
    # (a dos nicks aprendidos, ``_add_extra``, também é "late", mas é de dentro do round)
    learned = _event("morte", "Hotancold", rows, late=True, old_lines=True, extra=True)
    assert _decided(_rk([learned], died={"Hotancold"})) == ["Hotancold morreu 0:17"]
    assert _decided(_rk([again], died={"Hotancold"}, icon_times={"Hotancold": {0: 1158.0}})) == [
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


# --- A linha que já estava no feed, seguida como se fosse a de antes ---------------------------------------------------------
def _single(events, tracks, died=(), t=1190.0, spans=((0, 1001.0, 1170.0, 90, 1180.0, 179.0),)):
    """Uma live de uma tela só: ``events``: [(o quê, quem, a linha dela em ``tracks``, segundos até o nome ser lido nela)];
    ``tracks``: as linhas do feed como o rastreio as viu, {nome: (nasceu, em quantos quadros, fileiras dos primeiros)}."""
    raw = {name: KF.Line(0, birth, n, [KF.Obs(birth + k / 2, rows[min(k, len(rows) - 1)], [], (0.0, False, 0.0, False))
                                       for k in range(min(n, 6))]) for name, (birth, n, rows) in tracks.items()}
    found = []
    for kind, who, name, read in events:
        ln = raw[name]
        line = KF.Line(0, ln.birth, ln.seen, [o for o in ln.obs if o.t >= min(ln.birth + read, ln.obs[-1].t)])
        found.append(KF.FeedEvent(ln.birth, kind, who, 1, 1, {0: (ln.birth, -ln.obs[0].pos)}, lines=(line,)))
    match = MatchMap(1, [_round(_rk(found, died=set(died)), t=t)], name="Lair")
    M.decide([match], {"linhas": [{"tela": 0, "t": ln.birth, "n": ln.seen, "obs": [[o.t, o.pos] for o in ln.obs]}
                                  for ln in raw.values()], "relogio": [list(s) for s in spans], "ocr": []})
    return [m.text() for m in M.round_fields(match.rounds[0])]


def test_the_new_line_followed_as_the_old_one():
    """DZ 12/10 Fortress round 3 (tela única, conferido no vídeo): a kill do Atom entra em 1:15, o rastreio a segue como se fosse a
    linha de antes, que sobe e ganha outra trilha, e só 4 s depois a acha com o texto dela: saía 1:11."""
    tracks = {"a de antes": (1103.5, 10, [0]), "a de antes, empurrada": (1104.5, 10, [1]), "a do Atom": (1108.5, 3, [0])}
    assert _single([("kill", "Atom", "a do Atom", 0.5)], tracks) == ["Atom kill 1:15"]
    # sem a empurrada, nada diz que ela já estava lá: a de antes acabou e outra entrou
    del tracks["a de antes, empurrada"]
    assert _single([("kill", "Atom", "a do Atom", 0.5)], tracks) == ["Atom kill 1:11"]
    # a que ganhou a trilha em cima junto com outra embaixo dela não foi empurrada: são duas linhas novas
    tracks |= {"outra": (1104.5, 10, [1]), "e mais uma": (1104.5, 8, [0])}
    assert _single([("kill", "Atom", "a do Atom", 0.5)], tracks) == ["Atom kill 1:11"]


def test_the_line_found_again_above_the_new_one():
    """SR 16/12 Fortress round 10: a morte do Kason, seguida como a linha de antes, só ganha trilha própria quando a kill do Atom
    entra e a empurra para a 2ª fileira. A de cima é a que já estava lá; a de baixo entrou nessa hora mesmo."""
    tracks = {"a de antes": (1100.0, 10, [0]), "empurrada": (1101.0, 9, [1, 1, 1, 2]), "empurrada de novo": (1102.5, 8, [1]),
              "a do Kason": (1105.0, 5, [1, 1, 1, 1, 2]), "a do Atom": (1105.5, 4, [0])}
    assert _single([("morte", "Kason", "a do Kason", 0.5), ("kill", "Atom", "a do Atom", 0.0)], tracks, died={"Kason"}) == [
        "Kason morreu 1:17", "Atom kill 1:14"]
    # DZ 12/10 Fortress round 1 (conferido no vídeo): a trilha achada de novo em cima ainda emenda com a linha seguinte
    tracks = {"a de antes": (1165.0, 8, [0]), "empurrada": (1168.0, 3, [1, 1, 2]), "a do GMZ": (1169.5, 19, [1, 2]),
              "a do Atom": (1169.5, 9, [0, 1])}
    assert _single([("kill", "GMZ", "a do GMZ", 0.5), ("morte", "Atom", "a do Atom", 0.5)], tracks, died={"Atom"}) == [
        "GMZ kill 0:12", "Atom morreu 0:10"]


def test_the_line_lost_when_another_pushed_it_up():
    """5F 21/8 Bank round 3 (conferido nos recortes): a kill do Atom entra, o rastreio a perde quando a do Spiritz a empurra para a
    2ª fileira e só ali o nome dele é lido: saía na hora da do Spiritz, 1,5 s depois."""
    tracks = {"a do Atom": (1100.0, 2, [0]), "a do Atom, em cima": (1101.5, 8, [1]), "a do Spiritz": (1101.5, 11, [0])}
    events = [("kill", "Atom", "a do Atom, em cima", 0.0), ("kill", "Spiritz", "a do Spiritz", 0.0)]
    assert _single(events, tracks) == ["Atom kill 1:20", "Spiritz kill 1:18"]
    # a de cima dura a vida inteira daí em diante: é outra, que entrou junto
    tracks["a do Atom, em cima"] = (1101.5, 11, [1])
    assert _single(events, tracks) == ["Atom kill 1:18", "Spiritz kill 1:18"]


def test_the_line_whose_track_went_on_with_the_one_that_pushed_it():
    """M80 23/6 Bank round 10 (conferido nos recortes): a morte do Kason entra, e quando a kill do Atom a empurra o rastreio segue a
    do Atom no lugar dela e a acha de novo na 2ª fileira. Quatro telas concordavam na hora errada: saía 1:18."""
    def kason(*seen):
        return _rk([_event("morte", "Kason", {k: [(1100.0, 0, n)] for k, n in enumerate(seen)}),
                    _event("morte", "Kason", {k: [(1102.0, 1, 7)] for k in range(3)})], died={"Kason"})
    spans = [[k, 1001.0, 1170.0, 90, 1180.0, 179.0] for k in range(3)]
    assert _decided(kason(15, 15), spans) == ["Kason morreu 1:20"]
    # a trilha de baixo não dá uma vida até a de cima sumir: é outra linha
    late = _rk([_event("morte", "Kason", {k: [(1102.0, 1, 3)] for k in range(3)}), _event("kill", "Atom", {0: [(1100.0, 0, 15)]})],
               died={"Kason"})
    assert _decided(late, spans) == ["Atom kill 1:20", "Kason morreu 1:18"]


def test_the_line_pushed_by_the_second_kill_is_not_the_second_kill():
    """Um Consulate, round 11 (2ª kill do Spiritz 3,5 s depois da 1ª, conferida nos recortes): duas telas acham a 1ª de novo em
    cima quando a 2ª a empurra, e outra vê a 2ª entrar embaixo. As duas saíam na hora da 1ª."""
    spans = [[k, 1001.0, 1170.0, 90, 1180.0, 179.0] for k in range(4)]
    first = _event("kill", "Spiritz", {0: [(1100.0, 0, 18)], 1: [(1100.0, 0, 18)], 2: [(1100.5, 0, 11)], 3: [(1100.5, 0, 16)]})
    second = _event("kill", "Spiritz", {1: [(1103.5, 1, 4)], 3: [(1103.5, 1, 5)], 2: [(1104.0, 0, 11)]})
    assert _decided(_rk([first, second]), spans) == ["Spiritz kill 1:20", "Spiritz kill 1:16"]


def test_the_line_that_was_born_at_the_bottom_is_new():
    """DZ 10/12 em tela única, Border round 8: a kill do Kason nasce embaixo, sobe meio segundo depois e o rastreio a perde ali. O
    nome só foi lido na fileira de cima, e ela saía na hora da kill do Atom, 5 s antes."""
    tracks = {"a do Atom": (1100.0, 10, [0]), "a do Kason": (1105.0, 2, [0, 1]), "a do Kason, de novo": (1106.0, 9, [1])}
    assert _single([("kill", "Atom", "a do Atom", 0.5), ("kill", "Kason", "a do Kason", 0.5)], tracks) == [
        "Atom kill 1:20", "Kason kill 1:15"]


def test_the_track_at_the_bottom_that_had_already_changed_hands():
    """SR 16/12 em tela única, Border round 5: a trilha de baixo começou na mensagem "has found the bombs", a kill do Atom a empurrou e
    outra empurrou a do Atom. A hora dela é a de quando a mensagem subiu (saía 3,5 s antes, na da mensagem)."""
    tracks = {"a mensagem": (1100.0, 17, [0]), "a mensagem, em cima": (1103.5, 4, [1, 1, 2]), "a do Atom, em cima": (1104.0, 4, [1])}
    assert _single([("kill", "Atom", "a do Atom, em cima", 0.0)], tracks) == ["Atom kill 1:16"]


def test_two_kills_in_a_row_with_the_first_one_lost_when_the_second_came():
    """CAG 4/11 Bank round 3: duas kills do Atom, a 1ª lida embaixo e achada de novo em cima quando a 2ª entrou. A de cima não é a
    2ª kill, e a 2ª não ganha a hora da 1ª."""
    two = _event("kill", "Atom", {0: [(1100.0, 0, 2), (1101.5, 1, 8), (1101.5, 0, 11)]}, count=2)
    assert _decided(_rk([two]), SPANS[:1]) == ["Atom kill 1:20", "Atom kill 1:18"]


def test_the_name_read_only_in_the_second_half_of_a_long_line():
    """CAG 4/12 Villa round 5: "Nina has found the bombs" e, no lugar dela, a kill do Kason, numa trilha só de 17 quadros: a hora
    é a de quando a mensagem subiu, e não a da mensagem."""
    tracks = {"mensagem e kill": (1100.0, 17, [0]), "a mensagem, empurrada": (1103.0, 4, [1])}
    assert _single([("kill", "Kason", "mensagem e kill", 2.5)], tracks) == ["Kason kill 1:17"]
    # lida desde o começo, a linha é a kill, e a outra veio depois
    assert _single([("kill", "Kason", "mensagem e kill", 0.5)], tracks) == ["Kason kill 1:20"]
    # sem a empurrada não dá para saber quando ela entrou
    assert _single([("kill", "Kason", "mensagem e kill", 2.5)], {"mensagem e kill": (1100.0, 17, [0])}) == ["Kason kill ?"]
    # duas linhas numa trilha só, e a de quem morreu achada no fim dela (JJ 9/12 Bank round 1): não se sabe quando entrou
    tracks = {"duas": (1100.0, 19, [0]), "a do Hotancold": (1109.5, 4, [0, 1])}
    assert _single([("morte", "Hotancold", "a do Hotancold", 1.5)], tracks, died={"Hotancold"}) == ["Hotancold morreu ?"]


def test_the_feed_seen_only_in_a_glimpse():
    """JJ 11/12 Border round 9 (tela única): o feed aparece por 1,5 s com duas linhas de 4 s antes, sem nada logo antes nem depois."""
    tracks = {"em cima": (1100.0, 2, [1]), "embaixo": (1100.0, 3, [0])}
    events = [("kill", "Hotancold", "em cima", 0.5), ("morte", "Atom", "embaixo", 0.5)]
    assert _single(events, tracks, died={"Atom"}) == ["Atom morreu ?", "Hotancold kill ?"]
    # o feed some porque o round acabou: a hora vale
    assert _single(events, tracks, died={"Atom"}, t=1102.0) == ["Hotancold kill 1:20", "Atom morreu 1:20"]
    # com outra linha seguida logo depois, a tela mostrava o feed
    assert _single(events, tracks | {"outra": (1101.5, 10, [0])}, died={"Atom"}) == ["Hotancold kill 1:20", "Atom morreu 1:20"]


def test_the_line_entered_before_the_frame_that_saw_it():
    """A passada do feed lê um quadro a cada meio segundo: vista em 1:19,9 numa tela só, a linha entrou em 1:20 (em média 0,25 s
    antes); com várias telas, a que a viu antes está mais perto. Conferido em 32 campos da tela única: 27 iguais à tela, eram 18."""
    assert _decided(_rk([_event("kill", "Atom", {0: [(1100.1, 0, 11)]})]), SPANS[:1]) == ["Atom kill 1:20"]
    assert _decided(_rk([_event("kill", "Atom", {0: [(1100.1, 0, 11)], 1: [(1102.1, 0, 11)], 2: [(1100.3, 0, 11)]})])) == [
        "Atom kill 1:20"]
    assert _decided(_rk([_event("kill", "Atom", {0: [(1100.2, 0, 11)], 1: [(1102.2, 0, 11)], 2: [(1100.4, 0, 11)]})])) == [
        "Atom kill 1:19"]


def test_the_tile_alone_one_second_before_all_the_others():
    """A linha nova seguida, numa tela só, no lugar da de antes ("X has found the bombs"): vale a hora das outras (DZ 12/10 Kafe
    round 6: a kill do Kason saía 0:20, antes da morte do Atom em 0:19, que está em cima dela no feed)."""
    spans = SPANS[:1] + [[k, 1001.0, 1170.0, 80, 1180.0, 179.0] for k in (2, 3, 4)]
    kason = _event("kill", "Kason", {2: [(1164.0, 0, 12)], 0: [(1165.0, 0, 11)], 3: [(1165.0, 0, 11)], 4: [(1165.0, 0, 11)]})
    atom = _event("morte", "Atom", {0: [(1164.5, 1, 11)], 4: [(1164.5, 1, 11)], 2: [(1165.0, 1, 10)], 3: [(1165.0, 1, 10)]})
    assert _decided(_rk([kason, atom], died={"Atom"}), spans) == ["Atom morreu 0:15", "Kason kill 0:15"]
    # meio segundo antes é só o ponto em que cada tela foi lida: vale a que a viu antes
    near = _event("kill", "Kason", {2: [(1164.5, 0, 11)], 0: [(1165.0, 0, 11)], 3: [(1165.0, 0, 11)]})
    assert _decided(_rk([near]), spans) == ["Kason kill 0:15"]
    assert M._agreed([(15.5, 1164.5, True), (15.0, 1165.0, True), (15.0, 1165.0, True)])[1] == 1164.5
    # com duas telas não há maioria, e as outras têm que concordar entre si
    assert M._agreed([(16.0, 1164.0, True), (15.0, 1165.0, True)])[1] == 1164.0
    assert M._agreed([(16.0, 1164.0, True), (15.0, 1165.0, True), (13.5, 1166.5, True)])[1] == 1164.0


def test_the_link_without_a_clock_is_of_the_time_most_tiles_agree_on():
    """Sem o relógio lido, o link abre na hora em que as telas concordam, e não na de uma tela só enganada."""
    def video_time(rows):
        rk = _rk([_event("kill", "GMZ", rows)])
        assert _decided(rk, spans=[]) == ["GMZ kill ?"]
        return rk.moments[0].t

    assert video_time({2: [(1286.5, 0, 11)], 1: [(1290.0, 0, 11)], 4: [(1290.5, 0, 10)], 5: [(1290.5, 0, 10)]}) == 1290.0
    # as telas que concordam: a que a viu antes; sem maioria também, para o link nunca abrir depois do duelo
    assert video_time({1: [(1290.0, 0, 11)], 4: [(1290.5, 0, 10)]}) == 1290.0
    assert video_time({1: [(1286.5, 0, 11)], 4: [(1290.5, 0, 10)]}) == 1286.5


def test_the_kill_in_the_same_frame_as_the_plant():
    """CAG 6/28 Lair round 5 (conferido no vídeo): a kill do Atom entrou 0,25 s antes do vermelho, com o relógio parado em 0:44;
    saía "0:43", uma hora que nunca apareceu, e depois do plant. Um quadro depois do plant já é "plant +0:00"."""
    spans = [[0, 1001.0, 1139.5, 70, 1183.75, 179.0]]
    atom = lambda t: _rk([_event("kill", "Atom", {0: [(t, 0, 11)]})], objective=())
    plant = [_plant(1140.0, (0,), support=35)]
    assert _decided(atom(1140.0), spans, plant, side="defesa", cause="objetivo") == ["Atom kill 0:44", "Adversário plant 0:44"]
    assert _decided(atom(1139.5), spans, plant, side="defesa", cause="objetivo") == ["Atom kill 0:44", "Adversário plant 0:44"]
    assert _decided(atom(1140.5), spans, plant, side="defesa", cause="objetivo") == [
        "Adversário plant 0:44", "Atom kill plant +0:00"]


def test_the_clock_that_is_not_of_this_round_does_not_give_the_plant():
    """O 1º round, em que o vídeo mostra relógios de antes dele. 5F 26/8 Kafe round 1: a dronagem de uma partida que não começou
    deixava o plant sem hora. M80 23/6 Border round 1: na fase de bans, um vermelho solto em cima de um relógio de que não se sabe
    a fase virava o plant (0:02), e as kills de depois do plant de verdade saíam com um relógio que já não havia."""
    rk = lambda: _rk([_event("kill", "Atom", {0: [(1100.0, 0, 11)]}), _event("morte", "Atom", {0: [(1152.0, 0, 11)]})],
                     died={"Atom"}, objective=())
    ends = [[0, 1001.0, 1138.0, 70, 1180.0, 179.0]]
    shown = ["Atom kill 1:20", "Adversário plant 0:40", "Atom morreu plant +0:12"]
    plant = _plant(1140.0, (0,), support=31)
    assert _decided(rk(), ends, [plant], cause="objetivo", side="DEF") == shown
    never = [[0, 851.0, 882.0, 9, 895.0, 44.0], [0, 896.0, 899.0, 3, 1075.0, 179.0]]      # começou e foi abandonada
    assert _decided(rk(), never + ends, [plant], cause="objetivo", side="DEF") == shown
    bans = [0, 880.0, 890.0, 4, 895.0, 15.0]
    assert _decided(rk(), [bans] + ends, [_plant(893.0, (0,), support=9), plant], cause="objetivo", side="DEF") == shown


def test_the_kill_while_someone_still_plants_after_zero():
    """C9 29/5 Chalet round 9 (conferido na imagem): o relógio ficou em "0.00" enquanto eles acabavam de plantar, e a kill do Kason
    6 s depois de zerar saía "?"."""
    spans = [[0, 1001.0, 1178.5, 90, 1180.0, 179.0]]
    kill = lambda t: _rk([_event("kill", "Kason", {0: [(t, 0, 11)]})], objective=())
    assert _decided(kill(1186.0), spans, [_plant(1187.0, (0,), support=34)], t=1200.0, cause="objetivo", side="DEF") == [
        "Kason kill 0:00", "Adversário plant 0:00"]


def test_the_countdown_of_the_next_round_is_not_the_clock_after_the_plant():
    """FearX 3/11 Clubhouse round 3 (conferido no vídeo): o plant foi em 0:33 e o round acabou 5,5 s depois. A contagem da escolha
    de operador do round 4 passou por 0:08 na mesma reta, 21 s depois do banner, e o plant e a kill de depois dele saíam "?"."""
    spans = [[29, 6871.5, 7039.0, 38, 7046.75, 175.0], [30, 6867.0, 7040.0, 37, 7046.75, 179.0],
             [28, 6867.5, 7012.5, 40, 7046.25, 179.0], [30, 7049.0, 7060.5, 6, 7063.25, 14.0]]
    rk = lambda: _rk([_event("kill", "Kason", {28: [(7012.0, 0, 11)]}), _event("kill", "Hotancold", {28: [(7019.0, 0, 11)]})],
                     objective=("Hotancold", "plant"))
    plant = [_plant(7013.0, (28, 29, 30), support=34)]
    assert _decided(rk(), spans, plant, t=7018.5, cause="objetivo", side="ATK") == [
        "Kason kill 0:34", "Hotancold plant 0:33", "Hotancold kill plant +0:06"]
    # o relógio lido depois do vermelho e ainda dentro do round: ele andava, e o vermelho era solto
    spans[0][2] = 7017.0
    assert _decided(rk(), spans, plant, t=7018.5, cause="objetivo", side="ATK")[1:] == ["Hotancold kill 0:27", "Hotancold plant ?"]


def test_the_countdown_after_the_banner_is_not_the_clock_of_the_last_kill():
    """5F 13/9 Villa round 9 (acertado à mão): a última kill, 24 s depois do plant e meio segundo antes do banner. A contagem da
    escolha de operador do round seguinte aparece 5 s depois dela, e a kill saía "plant +0:13", na frente da de +0:15."""
    action = [[0, 1001.0, 1139.5, 70, 1180.0, 179.0], [1, 1003.0, 1141.5, 68, 1182.0, 178.0]]
    following = [[0, 1169.0, 1178.0, 6, 1191.0, 22.0], [1, 1171.0, 1180.0, 6, 1193.0, 22.0]]
    rk = lambda: _rk([_event("kill", "GMZ", {0: [(1155.4, 0, 11)], 1: [(1157.4, 0, 11)]}),
                      _event("kill", "Kason", {0: [(1164.4, 0, 11)], 1: [(1166.4, 0, 11)]})], objective=("Kason", "plant"))
    for spans in (action, action + following):
        assert _decided(rk(), spans, [_plant(1140.0, (0, 1))], t=1165.0, cause="objetivo", side="ATK") == [
            "Kason plant 0:40", "GMZ kill plant +0:15", "Kason kill plant +0:24"]
    # a tela atrasada ainda lê o relógio uns segundos depois do vermelho da mais adiantada: esse trecho vale
    late = [[0, 1001.0, 1139.5, 70, 1180.0, 179.0], [1, 1141.0, 1142.5, 4, 1183.0, 42.0]]
    kill = _rk([_event("kill", "Atom", {1: [(1141.4, 0, 11)]})], objective=("Kason", "plant"))
    assert _decided(kill, late, [_plant(1140.0, (0,))], t=1165.0, cause="objetivo", side="ATK")[0] == "Atom kill 0:41"


def test_the_red_from_before_the_action_is_not_the_plant():
    """O vermelho visto antes de a ação do round começar (o plant do round anterior sem o banner, ou o da partida que não valeu) não
    é o plant dele. WC 14/9 Border round 7: saía 0:46, 1 min 15 s antes do 1º lance do round, com a kill de 2:08 depois."""
    before = [[0, 801.0, 899.0, 30, 946.0, 145.0]]
    ends = [[0, 1001.0, 1089.5, 45, 1180.0, 179.0]]        # (parou no plant, em 1:30: a última leitura não desmente o 0:46 do outro)
    rk = lambda: _rk([_event("kill", "GMZ", {0: [(1050.0, 0, 11)]}), _event("morte", "Atom", {0: [(1102.0, 0, 11)]})],
                     died={"Atom"}, objective=())
    old, new = _plant(900.0, (0,), support=30), _plant(1090.0, (0,), support=30)
    assert _decided(rk(), before + ends, [old, new], cause="objetivo", side="DEF") == [
        "GMZ kill 2:10", "Adversário plant 1:30", "Atom morreu plant +0:12"]
    # o de verdade não foi visto: a hora do plant fica "?", e a kill continua com a do relógio
    assert _decided(rk(), before + ends, [old], cause="objetivo", side="DEF")[0] == "GMZ kill 2:10"
    assert "Adversário plant ?" in _decided(rk(), before + ends, [old], cause="objetivo", side="DEF")


def test_a_clock_joined_to_the_next_countdown_says_nothing_about_the_plant():
    """A tela com a reta emendada na contagem do round seguinte não diz se o relógio parou no vermelho: o vermelho só é o plant se
    outra tela parou nele. Sem isso (todas emendadas, ou a única que não está já não mostrava o relógio bem antes), o vermelho solto
    virava plant com hora."""
    joined = [[k, 871.5, 1039.0, 38, 1046.75, 175.0] for k in range(3)]
    kill = lambda: _rk([_event("kill", "Kason", {0: [(1012.0, 0, 11)]})], objective=("Kason", "plant"))
    for alone, plant in (([], "?"), ([[3, 871.5, 960.0, 30, 1046.75, 175.0]], "?"), ([[3, 871.5, 989.5, 38, 1046.75, 175.0]], "0:57")):
        got = _decided(kill(), joined + alone, [_plant(990.0, (0, 1, 2), support=34)], t=1018.5, cause="objetivo", side="ATK")
        assert sorted(got) == sorted(["Kason kill 0:35" if plant == "?" else "Kason kill plant +0:22", f"Kason plant {plant}"])


def test_the_last_seconds_of_a_round_without_a_plant():
    """O relógio dos últimos 10 s é vermelho, com os centésimos, e muitas vezes não é lido. Com o ícone do placar dizendo que ninguém
    plantou, ele andou até o fim: C9 29/6 Lair round 6 e DZ Acad 13/7 Bank round 11 (as mortes do fim saíam "?")."""
    spans = [[0, 1001.0, 1166.0, 80, 1180.0, 179.0]]
    rk = lambda: _rk([_event("morte", "Atom", {0: [(1175.5, 0, 11)]})], died={"Atom"}, objective=())
    assert _decided(rk(), spans, t=1176.0, cause="kills") == ["Atom morreu 0:04"]
    assert _decided(rk(), spans, t=1176.0, cause="tempo") == ["Atom morreu 0:04"]
    assert _decided(rk(), spans, t=1176.0) == ["Atom morreu ?"]                              # sem o ícone não se sabe
    # o ícone e o retângulo vermelho dizem coisas diferentes: na dúvida, "?"
    assert _decided(rk(), spans, [_plant(1168.0, (0,), support=34)], t=1176.0, cause="kills") == ["Atom morreu ?"]
    # e a partida seguinte do vídeo não tem nada com isso: bem depois do 0:00 não há mais relógio
    late = _rk([_event("morte", "Atom", {0: [(1195.0, 0, 11)]})], died={"Atom"}, objective=())
    assert _decided(late, spans, t=1196.0, cause="kills") == ["Atom morreu ?"]


def test_the_line_that_entered_on_top_of_an_old_one_after_the_banner():
    """5F 7/7 Labs round 10 (e SSG 6/16 Lair round 7): a morte do Kason entrou depois do banner junto com outra, já na 2ª fileira
    (``late`` com ``old_lines``), e as telas a viram a vida inteira daí em diante: não é uma linha velha, e a hora é essa."""
    rows = {0: [(1163.0, 1, 11)], 2: [(1163.0, 1, 9)]}
    entered = _event("morte", "Kason", rows, late=True, old_lines=True)
    assert _decided(_rk([entered], died={"Kason"})) == ["Kason morreu 0:17"]


def test_the_second_of_two_kills_followed_as_the_first_one():
    """C9 6/12 Clubhouse round 6 (conferido no vídeo): duas kills do Kason, em 0:38 e 0:37, e a última acaba o round. O rastreio
    segue a 2ª como se fosse a 1ª (14 quadros), e só uma tela lê o nome na 1ª, achada de novo em cima: a hora da 2ª saía "?"."""
    two = lambda long: _rk([_event("kill", "Kason", {0: [(1142.0, 0, long)], 2: [(1142.0, 0, long)], 1: [
        (1142.0, 0, long), (1143.5, 1, 8)]}, count=2)])
    spans = [[k, 1001.0, 1170.0, 90, 1180.0, 179.0] for k in range(3)]
    assert _decided(two(14), spans, t=1143.5) == ["Kason kill 0:38", "Kason kill 0:36"]
    # a trilha de baixo com uma vida só: nada diz que outra kill entrou ali
    assert _decided(two(11), spans, t=1143.5) == ["Kason kill 0:38", "Kason kill ?"]


SPANS5 = [[k, 1001.0, 1170.0, 90, 1180.0, 179.0] for k in range(5)]


def test_the_line_of_another_player_is_not_a_second_kill():
    """A mesma figura (a trilha de baixo maior que uma vida, e a linha velha achada em cima) quase sempre é a linha de OUTRO jogador
    que empurrou a velha: 19 dos 23 casos das lives de treino são a morte de um dos nossos e, 1,5 a 2,5 s depois, outra linha. A
    hora em que a velha foi achada em cima não é a dela."""
    for kind, died, text in (("morte", {"Atom"}, "Atom morreu ?"), ("kill", set(), "Atom kill ?")):
        rk = _rk([_event(kind, "Atom", {0: [(1100.0, 0, 16), (1102.5, 1, 6)]}), _event("kill", "Kason", {1: [(1102.5, 0, 11)]})],
                 died=died)
        match = MatchMap(1, [_round(rk, t=1160.0)], name="Lair")
        lines = [{"tela": ln.tile, "t": ln.birth, "n": ln.seen, "obs": [[o.t, o.pos] for o in ln.obs]} for e in rk.events for ln in e.lines]
        # (a tela do Atom só passou a mostrar o feed na hora da linha: ela já podia estar lá, e a hora dela é "?")
        M.decide([match], {"linhas": lines, "relogio": SPANS5, "objetivo": [], "presenca": [[0, 1099.9, 1200.0], [1, 1000.0, 1200.0]]})
        got = [m.text() for m in M.round_fields(match.rounds[0])]
        assert text in got and "Kason kill 1:17" in got


def test_the_line_of_another_player_between_the_two_kills():
    """Duas kills do Kason (1:20 e 1:16) com a do Atom (1:18) no meio, que uma tela seguiu no lugar da 1ª: a 2ª entrou quando alguma
    tela a viu entrar e, se nenhuma viu, não se sabe ("?"). Também com a tela que viu a do Atom 2 s atrasada."""
    joined = {1: [(1100.0, 0, 15), (1102.0, 1, 7)]}
    late = SPANS5[:2] + [[2, 1003.0, 1172.0, 90, 1182.0, 179.0]] + SPANS5[3:]
    for rows, atom, spans, second in (({1: joined[1] + [(1104.0, 0, 11)]}, 1102.0, SPANS5, "1:16"),
                                      ({**joined, 0: [(1100.0, 0, 11), (1104.0, 0, 11)]}, 1102.0, SPANS5, "1:16"),
                                      (joined, 1102.0, SPANS5, "?"), (joined, 1104.0, late, "?")):
        rk = _rk([_event("kill", "Kason", rows, count=2), _event("kill", "Atom", {2: [(atom, 0, 11)]})])
        assert sorted(_decided(rk, spans, t=1160.0)) == sorted(["Kason kill 1:20", "Atom kill 1:18", f"Kason kill {second}"])


# --- O link do momento em cada lugar em que ele aparece -----------------------------------------------------------------------

def _without_time():
    """Uma partida em que a kill tem hora e a morte não (o round começou uns 20 s antes da ação)."""
    rk = _rk([_event("kill", "Spiritz", {0: [(1040.0, 0, 11)]})], died={"Spiritz"}, objective=())
    match = MatchMap(1, [_round(rk)], name="Chalet")
    M.decide([match], {"linhas": [], "relogio": SPANS})
    return match


def test_every_line_has_the_link_of_its_moment(tmp_path):
    """Pedido do analista (24/12): "trecho do YouTube com link direto para o duelo que aconteceu". No resultado.txt, no relatório e na
    aba "Relógio das kills"; a linha sem hora leva ao começo do round."""
    match = _without_time()
    row = sheet_rows([match], SOURCE)[0]
    write_outputs(SOURCE, [match], tmp_path)
    duel = "https://www.youtube.com/watch?v=abcdefghijk&t=1035s"
    assert row.link and row.link != duel
    text = (tmp_path / "resultado.txt").read_text(encoding="utf-8")
    assert f"    Spiritz kill 2:20           {duel}\n    Spiritz morreu ?            {row.link}\n" in text
    page = (tmp_path / "relatorio.html").read_text(encoding="utf-8")
    assert f"<a href='{duel.replace('&', '&amp;')}'>Spiritz kill 2:20</a><br>" in page
    assert f"<a href='{row.link.replace('&', '&amp;')}'>Spiritz morreu ?</a>" in page
    assert [r.link for r in clock_rows([row])] == [duel, row.link]
    # sem o vídeo do YouTube não há link nenhum
    assert "    Spiritz kill 2:20\n" in summary_text(VideoSource(Path("v.mp4"), "vs DZ 7/13"), [match]) + "\n"


def test_the_links_of_the_sheet_open_with_a_click(tmp_path):
    """No Excel, o texto de um link não abre com um clique: a célula tem o link de verdade."""
    openpyxl = pytest.importorskip("openpyxl")
    write_sheet([_match(), _match(number=2)], tmp_path / "a.xlsx", SOURCE)
    tab = openpyxl.load_workbook(tmp_path / "a.xlsx")[CLOCK_TAB]
    cells = [tab.cell(i, len(CLOCK_COLUMNS)) for i in range(2, tab.max_row + 1)]
    assert len(cells) == 4 and all(c.value.startswith("https://") and c.hyperlink.target == c.value for c in cells)
    # sem link não há o arquivo deles, e a planilha abre igual
    write_sheet([_match()], tmp_path / "b.xlsx", VideoSource(Path("v.mp4"), "vs DZ 7/13"))
    assert not [n for n in zipfile.ZipFile(tmp_path / "b.xlsx").namelist() if "worksheets/_rels" in n]
    assert openpyxl.load_workbook(tmp_path / "b.xlsx")[CLOCK_TAB].cell(2, 7).value == "Spiritz"


# --- A ordem do feed, a morte lida duas vezes, o plant fraco e a hora pela releitura (0.17.65) -------------------------------
def test_the_line_above_comes_first_even_a_second_apart():
    """Cada linha é vista num quadro de meio em meio segundo, e tira a hora das telas dela: a de cima no feed pode sair com 1 s a menos
    no relógio. Quem está em cima não entrou depois: as duas trocam de lugar e de hora."""
    def rounds(gap):
        above = _event("kill", "Kason", {0: [(1100.0, 1, 9)], 2: [(1100.0, 1, 9)], 1: [(1102.0 + gap, 0, 9)], 3: [(1100.0 + gap, 0, 9)],
                                         4: [(1100.0 + gap, 0, 9)]})
        below = _event("kill", "Atom", {0: [(1100.0, 0, 9)], 2: [(1100.0, 0, 9)]})
        return _decided(_rk([below, above]), SPANS + [[k, 1001.0, 1170.0, 90, 1180.0, 179.0] for k in (3, 4)])

    assert rounds(1.25) == ["Kason kill 1:20", "Atom kill 1:18"]
    assert rounds(2.5) == ["Atom kill 1:20", "Kason kill 1:17"]            # longe demais: a hora manda


def test_two_moments_out_of_the_feed_order_swap_clock_and_time():
    a, b = M.Moment("Atom", M.KILL, "1:20", 1100.0), M.Moment("Kason", M.KILL, "1:19", 1101.0)
    under, over = (_event("kill", who, {0: [(1100.0, row, 9)]}) for who, row in (("Atom", 0), ("Kason", 1)))
    got = M._by_place([(80.0, a, under), (79.0, b, over)])
    assert [(p, m.who, m.clock, m.t) for p, m, _ in got] == [(80.0, "Kason", "1:20", 1100.0), (79.0, "Atom", "1:19", 1101.0)]
    for rows in ([(80.0, a, over), (79.0, b, under)],                      # já na ordem do feed
                 [(80.0, a, under), (78.0, b, over)],                      # a mais de ``ORDER_S``
                 [(80.0, a, None), (79.0, b, over)]):                      # sem a linha no feed (o plant, o ícone)
        assert M._by_place(list(rows)) == rows


def test_a_death_read_twice_is_only_one():
    """O nome de quem morreu lido em duas linhas do round: a achada de novo em cima não é outra, e entre duas que entraram embaixo
    valem as telas que só viram uma."""
    spans = [[k, 1001.0, 1170.0, 90, 1180.0, 179.0] for k in range(4)]

    def death(rows):
        return _decided(_rk([_event("morte", "Atom", rows, count=2)], died={"Atom"}), spans)

    assert death({0: [(1100.0, 0, 11), (1106.0, 2, 4)], 1: [(1100.0, 0, 11)]}) == ["Atom morreu 1:20"]
    second = {0: [(1100.0, 0, 11), (1120.0, 0, 11)], 1: [(1100.0, 0, 11), (1120.0, 0, 11)]}
    assert death({**second, 2: [(1120.0, 0, 11)], 3: [(1120.0, 0, 11)]}) == ["Atom morreu 1:00"]
    assert death({**second, 2: [(1100.0, 0, 11)]}) == ["Atom morreu 1:20"]
    assert death(second) == ["Atom morreu 1:20"]                           # sem ninguém para desempatar, a 1ª


def test_the_weak_red_with_the_clock_gone_in_every_screen_is_the_plant():
    """O vermelho com o apoio um pouco abaixo do mínimo, sem o ícone do placar: vale o plant se o relógio some ali em todas as telas e não
    volta até o round acabar."""
    stop = [[0, 1001.0, 1099.5, 60, 1180.0, 179.0], [1, 1003.0, 1101.0, 60, 1182.0, 179.0]]
    kill = lambda: _rk([_event("kill", "GMZ", {0: [(1050.0, 0, 11)]})])

    def plant(spans=stop, support=17, t=1130.0):
        return [x for x in _decided(kill(), spans, [_plant(1100.0, (0, 1), support=support)], t=t) if "plant" in x]

    (said,) = plant()
    assert said.endswith("plant 1:20")
    assert plant(support=14) == []                                         # fraco demais
    assert plant(spans=stop[:1]) == []                                     # uma tela só não prova
    assert plant(spans=[stop[0], [1, 1003.0, 1125.0, 80, 1182.0, 179.0]]) == []      # o relógio andou depois dele
    assert plant(t=1103.0) == []                                           # o round acabou logo: o relógio sumiu por isso


def test_the_plant_that_ends_the_round_between_two_reads_of_the_clock():
    """Com a reta firme o relógio só é lido de tempos em tempos: o plant que acaba o round fica entre a última leitura e o banner."""
    gap = M.relogio.STEADY_S

    def plant(late):
        spans = [[k, 1001.0, 1100.0, 60, 1180.0, 179.0] for k in range(2)]
        rk = _rk([_event("kill", "GMZ", {0: [(1050.0, 0, 11)]})], objective=("GMZ", "plant"))
        return [x for x in _decided(rk, spans, t=1100.0 + late, cause="objetivo", side="ATK") if "plant" in x]

    left = 80.0 - gap / 2
    assert plant(gap) == [f"GMZ plant {M.relogio.text(left)}"]
    assert plant(gap + 1.0) == ["GMZ plant ?"]


def _reread(rows, moments, died=(), spans=SPANS, redone=None):
    """Um round já com os lances (``moments``), relido: ``rows``: [(quem matou, quem morreu, {tela: hora da linha}, folgas)]."""
    from r6rounds.releitura import Row

    lines, read = [], []
    for killer, victim, seen, *gaps in rows:
        mine = []
        for tile, t in seen.items():
            mine.append((tile, len(lines), 0))
            lines.append({"tela": tile, "t": t, "n": 9, "obs": [[t, 0]]})
        read.append(Row(min(seen.values()), killer, victim, len(seen), len(seen), *(gaps or [(300.0, 300.0)]), lines=mine))
    kills = {}
    for m in moments:
        if m.kind == M.KILL:
            kills[m.who] = kills.get(m.who, 0) + 1
    rk = KF.RoundKills(kills, set(died), [], moments=list(moments), reread=read, redone=redone)
    match = MatchMap(1, [_round(rk)], name="Lair")
    n = M.reread_clocks([match], {"linhas": lines, "relogio": [list(s) for s in spans]})
    return n, [m.text() for m in rk.moments]


def test_the_moment_without_a_clock_takes_the_one_of_its_reread_line():
    """A morte que só a conta do time eliminado deu tem a linha dela no feed relido: ganha a hora e o lugar na ordem."""
    first, last = M.Moment("GMZ", M.KILL, "2:20", 1040.0), M.Moment("Kason", M.DEATH, "0:40", 1140.0)
    dead = M.Moment("Atom", M.DEATH, "?", None)
    line = ("Fulano.XYZ", "Atom", {0: 1100.0, 1: 1102.0})
    assert _reread([line], [first, last, dead], died={"Atom", "Kason"}) == (1, ["GMZ kill 2:20", "Atom morreu 1:20", "Kason morreu 0:40"])
    same = (0, ["GMZ kill 2:20", "Kason morreu 0:40", "Atom morreu ?"])
    for rows in ([], [line, ("Outro.XYZ", "Atom", {0: 1120.0, 1: 1122.0})],                     # nenhuma, ou duas linhas da morte dele
                 [("?", "Atom", {0: 1100.0, 1: 1102.0}, (0.0, 0.0))],                           # o nome dele não é certo
                 [("Fulano.XYZ", "Atom", {0: 1178.5, 1: 1180.5})]):                             # o relógio já não era lido ali
        assert _reread(rows, [first, last, dead], died={"Atom", "Kason"}) == same
    assert _reread([line], [first, last, dead], died={"Atom", "Kason"}, redone=2000.0) == same  # as kills são de outro jogo
    assert _reread([line], [first, last, dead], died={"Atom", "Kason"}, spans=()) == same


def test_the_kill_without_a_clock_after_the_plant():
    """A kill sem hora ganha a da linha dela se as linhas relidas dele são tantas quantas as kills; depois do plant, conta do plant."""
    plant = M.Moment("Kason", M.PLANT, "1:00", 1120.0)
    told, lost = M.Moment("Atom", M.KILL, "2:20", 1040.0), M.Moment("Atom", M.KILL, "?", None)
    one, two = ("Atom", "Um.XYZ", {0: 1040.0, 2: 1040.0}), ("Atom", "Dois.XYZ", {0: 1130.5, 2: 1130.5})
    assert _reread([one, two], [told, plant, lost]) == (1, ["Atom kill 2:20", "Kason plant 1:00", "Atom kill plant +0:10"])
    doubt = (0, ["Atom kill 2:20", "Kason plant 1:00", "Atom kill ?"])
    assert _reread([two], [told, plant, lost]) == doubt
    assert _reread([one, two, ("Atom", "Tres.XYZ", {0: 1135.0})], [told, plant, lost]) == doubt
    unknown = plant._replace(clock="?", t=None)                            # sem a hora do plant não se sabe de quando contar
    assert _reread([one, two], [told, unknown, lost])[0] == 0
