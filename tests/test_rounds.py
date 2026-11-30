from r6rounds.banner import LOSS, WIN, Reading
from r6rounds.rounds import (
    Detection, ScoreObs, apply_color_fallback, build_rounds, gap_windows, group_detections,
    split_maps,
)

ROUND_S = 200.0


def _banner(t, round_no, result, hue=190.0, how="texto 'WON'", frames=3, tile=0):
    return [
        Detection(t + i * 0.5, Reading(round_no, result, 0.85, f"WON ROUND {round_no}", glow_hue=hue, how=how),
                  tile=tile)
        for i in range(frames)
    ]


def _video(*maps, map_gap=400.0, tiles=(0,)):
    dets, t = [], 30.0
    for pattern in maps:
        for i, res in enumerate(pattern, start=1):
            hue = 190.0 if res == WIN else 25.0
            for k, tile in enumerate(tiles):
                dets += _banner(t + 2 * k, i, res, hue, tile=tile)
            t += ROUND_S
        t += map_gap
    return dets


def _scores(pattern, t0=30.0, skip=(), map_name=None):
    """Placar lido depois de cada round (como aparece no jogo)."""
    obs, us, them = [], 0, 0
    for i, res in enumerate(pattern, start=1):
        us, them = us + (res == WIN), them + (res == LOSS)
        if i not in skip:
            obs.append(ScoreObs(t0 + (i - 1) * ROUND_S + 12, us, them, map_name))
    return obs


def letters(maps):
    return [m.letters for m in maps]


def test_two_maps():
    maps = build_rounds(_video("WLLLLLWWLLWW", "LWWLWLWWW"))
    assert letters(maps) == ["WLLLLLWWLLWW", "LWWLWLWWW"]
    assert [ev.round_no for ev in maps[0].rounds] == list(range(1, 13))


def test_frames_of_one_banner_become_one_round():
    events = group_detections(_banner(10, 3, WIN, frames=8))
    assert len(events) == 1 and events[0].round_no == 3


def test_unsynchronized_tiles_vote_once_each():
    dets = []
    for tile, res in enumerate("WWL"):
        dets += _banner(100 + 3 * tile, 4, res, tile=tile, frames=2 if res == "W" else 8)
    (ev,) = group_detections(dets)
    assert ev.result == WIN and (ev.tiles_agree, ev.tiles_total) == (2, 3)
    assert any("telas divergem" in n for n in ev.notes)


def test_missing_round_becomes_placeholder_and_gap_window():
    dets = [d for d in _video("WLWLW") if d.reading.round_no != 3]
    maps = build_rounds(dets)
    assert letters(maps) == ["WL?LW"]
    assert maps[0].rounds[2].placeholder
    (lo, hi), = gap_windows(maps, 0.0)
    assert lo < 30 + 2 * ROUND_S < hi


def test_misread_round_number_is_corrected():
    dets = []
    for i, res in enumerate("WLWLWLWLWLWW", start=1):
        n = 1 if i == 11 else i  # "11" lido como "1"
        dets += _banner(30 + i * ROUND_S, n, res)
    maps = build_rounds(dets)
    assert len(maps) == 1
    assert [ev.round_no for ev in maps[0].rounds] == list(range(1, 13))


def test_unreadable_number_is_inferred():
    dets = []
    for i, res in enumerate("WWLL", start=1):
        dets += _banner(30 + i * ROUND_S, None if i == 3 else i, res)
    maps = build_rounds(dets)
    assert [ev.round_no for ev in maps[0].rounds] == [1, 2, 3, 4]


def test_color_fallback_uses_the_same_tiles_colors():
    dets = _video("WLWL")  # brilho 190 nas vitórias, 25 nas derrotas
    # rounds sem WON/LOST nem motivo legíveis
    dets += _banner(30 + 4 * ROUND_S, 5, None, hue=195.0, how="")
    dets += _banner(30 + 5 * ROUND_S, 6, None, hue=30.0, how="")
    dets += _banner(30 + 6 * ROUND_S, 7, None, hue=None, how="")
    dets += _banner(30 + 7 * ROUND_S, 8, None, hue=110.0, how="")  # cor ambígua
    maps = build_rounds(dets)
    assert letters(maps) == ["WLWLWL??"]
    assert maps[0].rounds[4].how == "cor do brilho"


def test_color_fallback_needs_both_colors_from_that_tile():
    dets = _banner(0, 1, WIN, hue=320) + _banner(300, 2, None, hue=318, how="")
    # A outra tela conhece as duas cores, mas as cores dela não valem para a tela 0.
    dets += _banner(0, 1, WIN, hue=190, tile=1) + _banner(600, 3, LOSS, hue=30, how="texto 'LOST'", tile=1)
    apply_color_fallback(dets)
    assert {d.reading.result for d in dets if d.tile == 0 and d.reading.round_no == 2} == {None}


def test_video_starting_mid_map():
    dets = []
    for i, res in enumerate("WLW", start=4):
        dets += _banner(i * ROUND_S, i, res)
    maps = split_maps(group_detections(dets))
    assert ["".join(ev.result for ev in m) for m in maps] == ["???WLW"]


# ---------------------------------------------------------------- placar

def test_score_fills_unreadable_round():
    # 5-5, o round 11 termina e o banner não dá para ler: o placar 6-5 diz W.
    pattern = "WLWLWLWLWLW"
    dets = [d for d in _video(pattern) if d.reading.round_no != 11]
    dets += _banner(30 + 10 * ROUND_S, 11, None, hue=None, how="")
    maps = build_rounds(dets, _scores(pattern, map_name="Villa"))
    assert letters(maps) == [pattern]
    ev = maps[0].rounds[10]
    assert ev.how == "placar" and ev.score_after == (6, 5) and ev.score_checked
    assert maps[0].name == "Villa"


def test_score_fills_round_without_banner():
    pattern = "WWLLW"
    dets = [d for d in _video(pattern) if d.reading.round_no != 3]
    maps = build_rounds(dets, _scores(pattern))
    assert letters(maps) == [pattern]
    assert maps[0].rounds[2].placeholder and maps[0].rounds[2].how == "placar"
    assert gap_windows(maps, 0.0) == []  # nada mais para reanalisar


def test_score_between_far_anchors_fills_when_unambiguous():
    pattern = "WLLLW"
    dets = [d for d in _video(pattern) if d.reading.round_no not in (2, 3)]
    # só temos o placar depois do round 1 e do round 4
    maps = build_rounds(dets, _scores(pattern, skip=(2, 3, 5)))
    assert letters(maps) == [pattern]


def test_score_overrides_single_tile_banner_and_flags_it():
    pattern = "WWLW"
    dets = [d for d in _video(pattern) if d.reading.round_no != 3]
    dets += _banner(30 + 2 * ROUND_S, 3, WIN)  # banner lido errado em 1 tela
    maps = build_rounds(dets, _scores(pattern))
    ev = maps[0].rounds[2]
    assert ev.result == LOSS and ev.how == "placar"
    assert any("conferir" in n for n in ev.notes)


def test_strong_banner_beats_a_single_score_reading():
    pattern = "WWLW"
    dets = _video(pattern, tiles=(0, 1, 2))
    scores = _scores(pattern)
    scores[2] = ScoreObs(scores[2].t, 3, 0)  # placar lido errado uma vez (soma certa)
    maps = build_rounds(dets, scores)
    ev = maps[0].rounds[2]
    assert ev.result == LOSS and any("conferir" in n for n in ev.notes)


def test_scores_after_last_banner_extend_the_map():
    pattern = "WLWW"
    dets = [d for d in _video(pattern) if d.reading.round_no != 4]
    scores = _scores(pattern)
    scores.append(ScoreObs(scores[-1].t + 2, 3, 1, tile=1))  # outra tela leu o mesmo placar final
    maps = build_rounds(dets, scores)
    assert letters(maps) == [pattern]


def test_scores_are_assigned_to_the_right_map():
    m1, m2 = "WLW", "LLW"
    dets = _video(m1, m2, map_gap=400.0)
    t2 = 30.0 + len(m1) * ROUND_S + 400.0
    scores = _scores(m1, map_name="Villa") + _scores(m2, t0=t2, map_name="Bank")
    maps = build_rounds(dets, scores)
    assert [m.name for m in maps] == ["Villa", "Bank"]
    assert [ev.score_after for ev in maps[1].rounds] == [(0, 1), (0, 2), (1, 2)]


def test_single_wrong_score_does_not_invent_rounds():
    pattern = "WLW"
    dets = _video(pattern)
    scores = _scores(pattern) + [ScoreObs(30 + 3 * ROUND_S, 9, 5)]  # leitura absurda, uma vez só
    maps = build_rounds(dets, scores)
    assert letters(maps) == [pattern]
