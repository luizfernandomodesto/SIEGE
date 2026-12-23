"""O round jogado de novo no jogo recriado com o placar: vale o round de verdade (resultado, link, janela das kills), mesmo com o
banner dele lido numa tela só, ou em nenhuma. E o round com a ação inteira sem leitura do feed: kills "?", nunca 0.

``tests/data/round_refeito.json.gz``: o 1º mapa de duas lives reais de treino (banners, placares, lobbies e revelações dos bans; na
primeira, também as telas e os trechos que a leitura das kills viu).
"""
import copy
import gzip
import json
from pathlib import Path

import pytest

from r6rounds import inicio_round
from r6rounds import killfeed as KF
from r6rounds import oficial, readings
from r6rounds.answers import round_kills
from r6rounds.report import kill_doubt, sheet_rows
from r6rounds.rounds import LOSS, UNKNOWN, WIN, ScoreObs, _point_after, _recreated_opening, gap_windows
from r6rounds.video import VideoSource

DATA = json.loads(gzip.open(Path(__file__).parent / "data" / "round_refeito.json.gz", "rt", encoding="utf-8").read())
LINK = "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t={}s"


def _data(name: str, kills: bool = False, **changes) -> dict:
    data = copy.deepcopy(DATA[name])
    if not kills:
        data.pop("kills", None)
    data.update(changes)
    return data


def _one_map(data: dict):
    maps = readings.replay(data)
    assert len(maps) == 1
    return maps[0]


def _source(tmp_path) -> VideoSource:
    return VideoSource(path=tmp_path, title="vs SSG", date="2026-08-17", video_id="dQw4w9WgXcQ")


def _window(maps, ev) -> tuple[float, float]:
    return next((lo, hi) for e, lo, hi in KF.round_windows(maps) if e is ev)


# --------------------------------------------------------------------------
# SSG 17/8 Kafe round 5: o banner de verdade numa tela só
# --------------------------------------------------------------------------

def test_the_replayed_round_with_its_banner_on_one_screen_is_the_real_one(tmp_path):
    # "WON ROUND 5" falso em 2 telas aos 904,5 s (o adversário saiu), lobby, a abertura 0-4 em 5 telas aos 1072 s, o banner
    # de verdade em UMA tela aos 1281 s e a abertura 1-4 em 5 telas aos 1292 s.
    match = _one_map(_data("ssg_17_8_kafe"))
    assert match.letters == "LLLLWWWWWWLW" and match.name == "Kafe" and match.remake
    r5 = match.rounds[4]
    assert (r5.t_start, r5.tiles_total) == (1281.0, 1) and not r5.placeholder
    assert r5.notes[0].startswith("REMAKE: partida recriada com o placar; round 5 jogado de novo (lobby no vídeo em 15:34")
    (fake,) = match.discarded
    assert fake.t_start == 904.5 and fake.notes[-1].startswith("descartado: round falso da saída dos jogadores")
    # o link vai para a abertura do round jogado de novo, e as kills são lidas dela ao banner
    links = [row.link for row in sheet_rows([match], _source(tmp_path))]
    assert links[4] == LINK.format(1071) and links[3] == LINK.format(611) and links[5] == LINK.format(1291)
    assert _window([match], r5) == (1068.0, 1282.0)
    assert any(lo <= 1100 and hi >= 1281 for _, lo, hi in KF.reading_windows([match]))


def test_without_the_opening_or_the_score_after_it_the_banner_on_one_screen_is_a_highlight():
    base = _data("ssg_17_8_kafe")
    opening = lambda s: s["kind"] == "intro" and 1060 < s["t"] < 1100
    screens = {s["tile"] for s in base["placares"] if opening(s)}
    assert len(screens) >= 2

    def without(cut):
        match = _one_map(_data("ssg_17_8_kafe", placares=[s for s in base["placares"] if not cut(s)]))
        assert match.letters == "LLLLWWWWWWLW"
        assert any(ev.t_start == 1281.0 and ev.notes[0].startswith("ignorado: round 5 de novo") for ev in match.discarded)
        return match.rounds[4]

    # a abertura do jogo recriado não foi lida, ou só numa tela: não há prova, e vale o banner das 2 telas
    assert without(opening).t_start == 904.5
    assert without(lambda s: opening(s) and s["tile"] != min(screens)).t_start == 904.5
    # nenhum placar logo depois do banner: a abertura prova que o round foi jogado de novo, mas não que este banner é o dele.
    # O round fica sem banner, com o resultado do placar
    r5 = without(lambda s: 1281 <= s["t"] <= 1320)
    assert r5.placeholder and r5.result == WIN


def _intro(t, us, them, tile=1):
    return ScoreObs(t, us, them, kind="intro", tile=tile)


def test_the_proof_of_the_recreated_match():
    lobbies = [300.0, 500.0]
    screens = [_intro(620.0, 2, 1, 1), _intro(620.5, 2, 1, 2)]
    assert _recreated_opening(4, 200.0, 900.0, lobbies, screens) == screens
    assert _recreated_opening(4, 200.0, 900.0, [], screens) == []                       # sem lobby
    assert _recreated_opening(4, 200.0, 900.0, [700.0], screens) == []                  # antes do lobby
    assert _recreated_opening(5, 200.0, 900.0, lobbies, screens) == []                  # a abertura de outro round
    assert _recreated_opening(4, 200.0, 900.0, lobbies, screens[:1]) == []              # numa tela só
    # a mesma tela lida na passada normal e na reanálise (numerada a partir de 1000) é uma tela só
    assert _recreated_opening(4, 200.0, 900.0, lobbies, [screens[0], _intro(620.5, 2, 1, 1001)]) == []
    # o placar pode voltar trocado: o que conta é quantos rounds ele tem
    swapped = [_intro(620.0, 1, 2, 1), _intro(620.5, 1, 2, 2)]
    assert _recreated_opening(4, 200.0, 900.0, lobbies, swapped) == swapped
    after = [_intro(911.0, 3, 1)]
    assert _point_after((2, 1), WIN, 900.0, 930.0, after) and _point_after((2, 1), UNKNOWN, 900.0, 930.0, after)
    assert not _point_after((2, 1), LOSS, 900.0, 930.0, after)
    assert not _point_after((2, 1), WIN, 900.0, 910.0, after)                           # nenhum placar a tempo
    assert not _point_after((1, 2), WIN, 900.0, 930.0, after)                           # não é um ponto a mais


# --------------------------------------------------------------------------
# 5F 7/7 Labs round 3 (leitura da 0.14.12): o banner de verdade em tela nenhuma
# --------------------------------------------------------------------------

def test_the_replayed_round_with_no_banner_read_does_not_end_at_the_false_one(tmp_path):
    # "WON ROUND 3" falso aos 661,5 s, lobby aos 701,5 s, a abertura 1-1 em 3 telas aos 1065 s e a 2-1 aos 1276 s
    match = _one_map(_data("5f_7_7_labs"))
    assert match.letters == "WLWLLWLLWLLW"
    r3 = match.rounds[2]
    assert r3.placeholder and r3.result == WIN
    (fake,) = match.discarded
    assert fake.t_start == 661.5 and "o banner dele não foi lido" in fake.notes[-1]
    assert sheet_rows([match], _source(tmp_path))[2].link == LINK.format(1064)
    # as kills dele são lidas do jogo recriado, e a reanálise procura o banner que faltou
    (hole,) = KF._holes([match])
    assert hole[0] is r3 and hole[1] is match.rounds[3] and 1000 < hole[2] < 1064 and hole[3] == 1519.0
    assert any(lo <= 1276 <= hi for lo, hi in gap_windows([match], 0.0))
    # a revelação dos bans da escolha seguinte (round 4) conta: ela é de depois do round jogado de novo
    from r6rounds.bans import _remake_gaps

    assert all(hi <= match.intro_times[4] for _, hi in _remake_gaps(match))


def test_the_next_opening_before_the_lobby_says_that_the_round_did_end():
    base = _data("5f_7_7_labs")
    opening = {**next(s for s in base["placares"] if s["kind"] == "intro"), "t": 672.5, "us": 2, "them": 1}
    match = _one_map(_data("5f_7_7_labs", placares=sorted(base["placares"] + [opening], key=lambda s: s["t"])))
    assert match.rounds[2].t_start == 661.5 and not match.rounds[2].placeholder


# --------------------------------------------------------------------------
# A janela sem leitura: "?", nunca 0
# --------------------------------------------------------------------------

def test_a_round_whose_window_was_not_read_has_no_zeros(tmp_path):
    # a leitura gravada pulou de 910,5 a 1288 s (a janela de então acabava no banner falso)
    maps = readings.replay(_data("ssg_17_8_kafe", kills=True))
    (match,) = maps
    assert [ev.round_no for ev in match.rounds if ev.kills.not_read] == [5]
    r5 = match.rounds[4]
    assert r5.kills.unread == [(1098.0, 1281.0)]
    assert kill_doubt(r5) == "o round inteiro sem leitura do feed (18:18 a 21:21): kills não lidas"
    rows = sheet_rows(maps, _source(tmp_path))
    assert rows[4].kills == ("?", "") * 5 and (rows[4].op_name, rows[4].op_kind) == ("", "")
    assert sum(match.rounds[5].kills.kills.values()) == 5 and "?" not in rows[5].kills
    assert round_kills(match)[5] is None and round_kills(match)[6] is not None
    assert "Atom ?" in r5.kills.text()
    out = oficial._round_out(rows[4], rows[4].link, 5)
    assert "kills" in out.unsure and not oficial._kills_read(out)
    assert out.op is None and out.url == LINK.format(1071)


def test_the_window_read_by_the_new_analysis_counts_as_usual():
    data = _data("ssg_17_8_kafe", kills=True)
    data["kills"]["presenca"].append([data["kills"]["telas"][0]["tela"], 1068.0, 1282.0])
    (match,) = readings.replay(data)
    assert not any(ev.kills.not_read for ev in match.rounds)
    assert kill_doubt(match.rounds[4]).startswith("round ganho por eliminação com 0 kills (faltam 5")


@pytest.mark.parametrize("unread, seen, expected", [
    ([(100.0, 200.0)], {}, True),
    ([(110.0, 200.0)], {}, True),
    ([(115.0, 200.0)], {}, False),                                       # uma parte da ação foi lida
    ([], {}, False),
    ([(100.0, 200.0)], {"kills": {"Atom": 1}}, False),
    ([(100.0, 200.0)], {"events": [KF.FeedEvent(150.0, "morte", "Atom", 2, 0, {})]}, False),
    ([(100.0, 200.0)], {"icon_deaths": [("Atom", 150.0)]}, False),
])
def test_when_a_round_was_not_read(unread, seen, expected):
    assert KF._not_read(KF.RoundKills(**seen), unread, 100.0, 200.0) is expected


def test_the_deaths_of_the_wiped_team_stay_in_the_unread_round():
    from r6rounds.report import kill_values
    from r6rounds.rounds import RoundEvent

    ev = RoundEvent(200.0, 201.0, 3, LOSS, "texto", 0.9)
    ev.kills = KF.RoundKills(died={"Atom", "Kason"}, unread=[(100.0, 200.0)], not_read=True)
    values = kill_values(ev)
    assert values[::2] == ("?",) * 5 and sum(v == "TRUE" for v in values[1::2]) == 2 and "FALSE" not in values
