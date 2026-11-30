from r6rounds.banner import LOSS, WIN, Reading
from r6rounds.rounds import (
    UNKNOWN, Detection, apply_color_fallback, build_rounds, gap_windows, group_detections, split_maps,
)

ROUND_S = 200.0


def _banner(t, round_no, result, hue=190.0, how="texto 'WON'", frames=3):
    return [
        Detection(t + i * 0.5, Reading(round_no, result, 0.85, f"WON ROUND {round_no}", glow_hue=hue, how=how))
        for i in range(frames)
    ]


def _video(*maps, map_gap=400.0):
    dets, t = [], 30.0
    for pattern in maps:
        for i, res in enumerate(pattern, start=1):
            hue = 190.0 if res == WIN else 25.0
            dets += _banner(t, i, res, hue)
            t += ROUND_S
        t += map_gap
    return dets


def letters(maps):
    return ["".join(ev.result for ev in rounds) for rounds in maps]


def test_two_maps():
    maps = build_rounds(_video("WLLLLLWWLLWW", "LWWLWLWWW"))
    assert letters(maps) == ["WLLLLLWWLLWW", "LWWLWLWWW"]
    assert [ev.round_no for ev in maps[0]] == list(range(1, 13))


def test_frames_of_one_banner_become_one_round():
    events = group_detections(_banner(10, 3, WIN, frames=8))
    assert len(events) == 1 and events[0].round_no == 3


def test_missing_round_becomes_placeholder_and_gap_window():
    dets = [d for d in _video("WLWLW") if d.reading.round_no != 3]
    maps = build_rounds(dets)
    assert letters(maps) == ["WL?LW"]
    assert maps[0][2].placeholder
    (lo, hi), = gap_windows(maps, 0.0)
    assert lo < 30 + 2 * ROUND_S < hi


def test_misread_round_number_is_corrected():
    dets = []
    for i, res in enumerate("WLWLWLWLWLWW", start=1):
        n = 1 if i == 11 else i  # "11" lido como "1"
        dets += _banner(30 + i * ROUND_S, n, res)
    maps = build_rounds(dets)
    assert len(maps) == 1
    assert [ev.round_no for ev in maps[0]] == list(range(1, 13))


def test_unreadable_number_is_inferred():
    dets = []
    for i, res in enumerate("WWLL", start=1):
        dets += _banner(30 + i * ROUND_S, None if i == 3 else i, res)
    maps = build_rounds(dets)
    assert [ev.round_no for ev in maps[0]] == [1, 2, 3, 4]


def test_color_fallback_uses_this_videos_colors():
    dets = _video("WLWL")  # brilho 190 nas vitórias, 25 nas derrotas
    # rounds sem WON/LOST nem motivo legíveis
    dets += _banner(30 + 4 * ROUND_S, 5, None, hue=195.0, how="")
    dets += _banner(30 + 5 * ROUND_S, 6, None, hue=30.0, how="")
    dets += _banner(30 + 6 * ROUND_S, 7, None, hue=None, how="")
    dets += _banner(30 + 7 * ROUND_S, 8, None, hue=110.0, how="")  # cor ambígua
    maps = build_rounds(dets)
    assert letters(maps) == ["WLWLWL??"]
    assert maps[0][4].how == "cor do brilho"


def test_color_fallback_needs_both_colors():
    events = group_detections(
        _banner(0, 1, WIN, hue=320) + _banner(300, 2, None, hue=318, how="")
        + _banner(600, 3, None, hue=30, how="")
    )
    apply_color_fallback(events)
    assert [e.result for e in events] == [WIN, UNKNOWN, UNKNOWN]


def test_video_starting_mid_map():
    dets = []
    for i, res in enumerate("WLW", start=4):
        dets += _banner(i * ROUND_S, i, res)
    maps = split_maps(group_detections(dets))
    assert letters(maps) == ["???WLW"]
    assert all(ev.result == UNKNOWN for ev in maps[0][:3])
