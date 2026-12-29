import pytest

from r6rounds.banner import LOSS, WIN, Reading
from r6rounds.rounds import (
    Detection, ScoreObs, apply_color_fallback, build_rounds, gap_windows, group_detections,
    last_banner_windows, split_maps,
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


def test_text_without_number_right_after_a_round_is_not_the_next_round():
    """Packer 6/1, Consulate round 6: um texto sem número, 42 s depois do banner do round 5 (um round não cabe aí),
    ficava com o lugar do banner de verdade do round 6, lido em 3 telas 3 minutos depois."""
    dets = _video("WLWLLWW")
    fake = _banner(30 + 4 * ROUND_S + 42, None, WIN, frames=1, tile=6)
    ev = build_rounds(dets + fake)[0].rounds[5]
    assert ev.round_no == 6 and ev.t_start == 30 + 5 * ROUND_S
    # sem outro banner para o round 6, o texto continua valendo por ele
    rest = [d for d in dets if d.reading.round_no != 6]
    ev = build_rounds(rest + fake)[0].rounds[5]
    assert ev.round_no == 6 and ev.t_start == 30 + 4 * ROUND_S + 42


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


# ---------------------------------------------------------------- live real "11 - 4 - CAG"

def test_real_live_two_maps_of_twelve_rounds():
    """Linha do tempo da primeira execução no vídeo real (2 partidas de 12 rounds).

    Banners de resultado lidos (segundo do vídeo, round, resultado) e as telas
    entre rounds ("ROUND N" + placar antes dele). O banner do round 7 da
    primeira partida não foi encontrado em nenhuma tela: o placar resolve.
    Gabarito conferido pelo analista.
    """
    banners_1 = [(245, 1, "L"), (455, 2, "W"), (657, 3, "W"), (896, 4, "W"), (1101, 5, "W"), (1339, 6, "L"),
                 (1916, 8, "W"), (2121, 9, "W"), (2407, 10, "L"), (2671, 11, "W"), (2842, 12, "W")]
    intros_1 = [(466, 3, 1, 1), (1112, 6, 4, 1), (1351, 7, 4, 2), (1927, 9, 6, 2), (2133, 10, 7, 2), (2683, 12, 8, 3)]
    banners_2 = [(3396, 1, "W"), (3607, 2, "L"), (3861, 3, "W"), (4045, 4, "L"), (4254, 5, "W"), (4491, 6, "L"),
                 (4706, 7, "W"), (4980, 8, "L"), (5183, 9, "W"), (5438, 10, "W"), (5657, 11, "L"), (5911, 12, "L")]
    intros_2 = [(3409, 2, 1, 0), (3873, 4, 2, 1), (4267, 6, 3, 2), (4503, 7, 3, 3), (4718, 8, 4, 3),
                (4992, 9, 4, 4), (5670, 12, 6, 5)]
    dets, scores = [], []
    for t, n, res in banners_1 + banners_2:
        for tile in range(3):
            how = "texto 'WON'" if res == WIN else "texto 'LOST'"
            dets += _banner(t + tile, n, res, how=how, tile=tile, frames=2)
    # uma tela atrasada mostrou o "LOST ROUND 6" 12 s depois
    dets += _banner(1351, 6, LOSS, how="texto 'LOST'", tile=4, frames=1)
    for t, n, us, them in intros_1 + intros_2:
        for tile in range(2):
            scores.append(ScoreObs(t + 2 * tile, us, them, tile=tile))
    maps = build_rounds(dets, scores, max_rounds=12)
    assert letters(maps) == ["LWWWWLWWWLWW", "WLWLWLWLWWLL"]
    assert maps[0].rounds[6].placeholder and maps[0].rounds[6].how == "placar"


def test_never_more_than_max_rounds_per_map():
    # 14 banners seguidos sem o número legível: vira 12 + 2 (partida nova)
    dets = []
    for i in range(14):
        dets += _banner(30 + i * ROUND_S, None, WIN)
    maps = build_rounds(dets, max_rounds=12)
    assert [len(m.rounds) for m in maps] == [12, 2]


# ---------------------------------------------------------------- mapa repetido / remake

def _named_scores(pattern, t0, name):
    return _scores(pattern, t0=t0, map_name=name)


def test_same_map_split_by_mistake_is_joined():
    # 1ª execução real: "Villa" saiu como dois mapas (1 round + o resto)
    pattern = "WLWLWLWLWWLL"
    dets = _video(pattern)
    # um round 1 errado no meio faz a sequência "resetar"
    dets += _banner(30 + 1 * ROUND_S + 20, 1, WIN, frames=1)
    scores = _named_scores(pattern, 30.0, "Villa")
    maps = build_rounds(dets, scores)
    assert [m.name for m in maps] == ["Villa"]
    assert letters(maps) == [pattern]


def test_remake_continues_the_map_and_drops_the_quit_round():
    # 2 rounds jogados, no round 3 o outro time sai para o remake ("WON ROUND 3" falso);
    # a partida recriada recomeça do round 1 e vai até o 10 (2 + 10 = 12).
    before, after = "WL", "LWWLWLWWLW"
    dets = _video(before + "W")          # rounds 1, 2 e o round 3 falso
    t2 = 30.0 + 3 * ROUND_S + 400.0
    for i, res in enumerate(after, start=1):
        dets += _banner(t2 + (i - 1) * ROUND_S, i, res)
    scores = _named_scores(before + "W", 30.0, "Bank") + _named_scores(after, t2, "Bank")
    maps = build_rounds(dets, scores, max_rounds=12)
    assert len(maps) == 1 and maps[0].name == "Bank" and maps[0].remake
    assert letters(maps) == [before + after]
    assert len(maps[0].discarded) == 1 and maps[0].discarded[0].result == WIN
    assert "REMAKE" in maps[0].rounds[2].notes[0]


def _intro(t, n, us, them, name=None):
    return ScoreObs(t, us, them, name, kind="intro")


def test_round_followed_by_next_round_screen_is_never_discarded():
    # O mapa passaria de 12 (um round a mais lido em outro lugar), mas o último
    # round antes do remake foi seguido da tela "ROUND 4": é verdadeiro, fica.
    before, after = "WLW", "LWWLWLWWLW"   # 3 + 10 = 13
    dets = _video(before)
    t2 = 30.0 + 3 * ROUND_S + 400.0
    for i, res in enumerate(after, start=1):
        dets += _banner(t2 + (i - 1) * ROUND_S, i, res)
    scores = _named_scores(before, 30.0, "Bank") + _named_scores(after, t2, "Bank")
    scores.append(_intro(30.0 + 2 * ROUND_S + 40, 4, 2, 1))
    maps = build_rounds(dets, scores, max_rounds=12)
    assert letters(maps) == [before + after] and not maps[0].discarded
    assert any("conferir o remake" in n for n in maps[0].rounds[2].notes)


def test_fake_round_kept_when_map_would_not_exceed_the_cap():
    # Round falso existe, mas a partida terminou antes dos 12: não dá para ter
    # certeza, então mantém e marca para conferir.
    before, after = "WLW", "LWWL"
    dets = _video(before)
    t2 = 30.0 + 3 * ROUND_S + 400.0
    for i, res in enumerate(after, start=1):
        dets += _banner(t2 + (i - 1) * ROUND_S, i, res)
    scores = _named_scores(before, 30.0, "Bank") + _named_scores(after, t2, "Bank")
    maps = build_rounds(dets, scores, max_rounds=12)
    assert letters(maps) == [before + after] and not maps[0].discarded
    assert any("pode ter sido gerado pela saída" in n for n in maps[0].rounds[2].notes)


def test_remake_between_rounds_keeps_every_round_but_flags_the_last():
    before, after = "WLW", "LWWLWLWWL"   # 3 + 9 = 12: nenhum round falso
    dets = _video(before)
    t2 = 30.0 + 3 * ROUND_S + 400.0
    for i, res in enumerate(after, start=1):
        dets += _banner(t2 + (i - 1) * ROUND_S, i, res)
    scores = _named_scores(before, 30.0, "Bank") + _named_scores(after, t2, "Bank")
    maps = build_rounds(dets, scores, max_rounds=12)
    assert letters(maps) == [before + after] and not maps[0].discarded
    assert any("conferir" in n for n in maps[0].rounds[2].notes)


def test_different_maps_stay_separate():
    m1, m2 = "WLW", "LLW"
    dets = _video(m1, m2, map_gap=400.0)
    t2 = 30.0 + len(m1) * ROUND_S + 400.0
    maps = build_rounds(dets, _named_scores(m1, 30.0, "Bank") + _named_scores(m2, t2, "Villa"))
    assert [m.name for m in maps] == ["Bank", "Villa"] and not any(m.remake for m in maps)


# ---------------------------------------------------------------- gravação começou no meio

def _mid_recording(pattern, first_seen, scores_from):
    """Vídeo que só começa no round ``first_seen``; placar lido a partir do round ``scores_from``."""
    dets = []
    for i, res in enumerate(pattern, start=1):
        if i >= first_seen:
            dets += _banner(30 + i * ROUND_S, i, res)
    scores = [o for o in _scores(pattern, t0=30 + ROUND_S) if o.us + o.them >= scores_from]
    return build_rounds(dets, scores)


def test_recording_starts_at_3_0():
    maps = _mid_recording("WWWLWLLWWLWL", first_seen=4, scores_from=3)
    assert letters(maps) == ["WWWLWLLWWLWL"]
    assert all(ev.how == "placar" and ev.before_recording for ev in maps[0].rounds[:3])


def test_recording_starts_at_0_3():
    maps = _mid_recording("LLLWWLWLWWLW", first_seen=4, scores_from=3)
    assert letters(maps) == ["LLLWWLWLWWLW"]


def test_recording_starts_at_2_1_leaves_question_marks():
    maps = _mid_recording("WLWWWLLWWLWL", first_seen=4, scores_from=3)
    assert letters(maps) == ["???WWLLWWLWL"]
    first = maps[0].rounds[0]
    assert first.before_recording
    assert any("não diz a ordem" in n for n in first.notes)


def test_recording_starts_late_and_first_score_seen_later():
    # Só aparece placar depois do round 5 (4-1), mas os rounds 4 e 5 foram lidos: W e L.
    # Antes: 3 W, 0 L -> os rounds 1-3 são W.
    maps = _mid_recording("WWWWLWLLWWLW", first_seen=4, scores_from=5)
    assert letters(maps) == ["WWWWLWLLWWLW"]


# ---------------------------------------------------------------- linha do tempo do placar

def _timeline_obs(pattern, upto, t, tile=0):
    played = pattern[:upto]
    return ScoreObs(t, played.count(WIN), played.count(LOSS), tile=tile, timeline=tuple(played))


def test_timeline_resolves_recording_that_starts_at_2_1():
    pattern = "WLWWWLLWWLWL"
    dets = [d for d in _video(pattern) if d.reading.round_no >= 4]
    # primeiro placar visto (TAB/pós-round) já mostra a ordem dos rounds 1-3
    scores = [_timeline_obs(pattern, 4, 30 + 3 * ROUND_S + 12)]
    maps = build_rounds(dets, scores)
    assert letters(maps) == [pattern]
    assert maps[0].rounds[0].how == "linha do tempo"


def test_timeline_corrects_a_banner_read_by_one_tile():
    pattern = "WWLW"
    dets = [d for d in _video(pattern) if d.reading.round_no != 3]
    dets += _banner(30 + 2 * ROUND_S, 3, WIN)          # banner lido errado em 1 tela
    scores = [_timeline_obs(pattern, 3, 30 + 2 * ROUND_S + 12), _timeline_obs(pattern, 3, 30 + 2 * ROUND_S + 14, 1)]
    maps = build_rounds(dets, scores)
    assert letters(maps) == [pattern]
    assert any("linha do tempo" in n and "conferir" in n for n in maps[0].rounds[2].notes)


def test_remake_with_recreated_score_drops_fake_round_and_ignores_reordered_timeline():
    # Rounds 1-3 = W L W. No round 4 o outro time sai (WON ROUND 4 falso, placar 3-1
    # momentâneo); a partida é recriada com 2-1, mas o lobby novo mostra a ordem
    # W W L. O round 4 é jogado de novo (L) e o jogo segue.
    real = "WLW" + "LWWLWLWWL"
    dets = []
    for i in range(1, 4):
        dets += _banner(30 + (i - 1) * ROUND_S, i, real[i - 1])
    t_fake = 30 + 3 * ROUND_S
    dets += _banner(t_fake, 4, WIN)                                   # round falso
    t_real = t_fake + 600                                             # recriar a partida leva minutos
    for i in range(4, 13):
        dets += _banner(t_real + (i - 4) * ROUND_S, i, real[i - 1])
    scores = [
        _timeline_obs(real, 3, 30 + 2 * ROUND_S + 12),                # depois do round 3: ordem certa
        ScoreObs(t_fake + 12, 3, 1, timeline=("W", "L", "W", "W")),   # placar falso momentâneo
    ]
    reordered = ("W", "W", "L")                                       # lobby recriado: ordem trocada
    for i in range(4, 13):
        played = reordered + tuple(real[3:i])
        scores.append(ScoreObs(t_real + (i - 4) * ROUND_S + 12, played.count(WIN), played.count(LOSS),
                               timeline=played))
    maps = build_rounds(dets, scores, max_rounds=12)
    assert letters(maps) == [real]
    assert maps[0].remake and len(maps[0].discarded) == 1
    assert "REMAKE" in maps[0].rounds[3].notes[0]


# ---------------------------------------------------------------- lobby: prova de remake / partida nova

def test_same_round_number_again_without_lobby_is_a_misread_not_a_remake():
    # Round 6 lido como "5" em todas as telas, um round depois do 5 verdadeiro.
    pattern = "WLWWLWLLWWLW"
    dets = [d for d in _video(pattern) if d.reading.round_no != 6]
    dets += _banner(30 + 5 * ROUND_S, 5, pattern[5])
    # sem procurar o lobby (como antes): parecia remake com placar recriado
    assert build_rounds(list(dets), max_rounds=12)[0].remake
    maps = build_rounds(dets, max_rounds=12, lobbies=[])
    assert letters(maps) == [pattern]
    assert not maps[0].remake and not maps[0].discarded


def test_round_read_as_1_without_lobby_is_not_a_new_map_nor_a_remake():
    # Último round lido como "ROUND 1": antes virava partida nova e, com o mesmo
    # nome de mapa no placar, um REMAKE.
    pattern = "WLWWLWLLWWLW"
    dets = [d for d in _video(pattern) if d.reading.round_no != 12]
    dets += _banner(30 + 11 * ROUND_S, 1, pattern[11])
    scores = _named_scores(pattern, 30.0, "Bank")
    assert build_rounds(list(dets), list(scores))[0].remake
    maps = build_rounds(dets, scores, lobbies=[])
    assert letters(maps) == [pattern] and not maps[0].remake
    assert any("sem lobby antes" in n for n in maps[0].rounds[11].notes)


def test_new_map_after_the_lobby():
    m1, m2 = "WLW", "LLW"
    dets = _video(m1, m2, map_gap=150.0)       # troca de mapa rápida (menos que NEW_MAP_GAP_S)
    t_lobby = 30 + len(m1) * ROUND_S + 60
    assert letters(build_rounds(list(dets), lobbies=[t_lobby])) == [m1, m2]
    # sem lobby e tão rápido: seria uma partida só (numeração corrigida)
    assert len(build_rounds(dets, lobbies=[])) == 1


def test_new_map_without_lobby_seen_after_a_long_break():
    m1, m2 = "WLW", "LLW"
    maps = build_rounds(_video(m1, m2, map_gap=500.0), lobbies=[])
    assert letters(maps) == [m1, m2]


def test_remake_with_lobby_drops_the_quit_round():
    before, after = "WL", "LWWLWLWWLW"
    dets = _video(before + "W")
    t2 = 30.0 + 3 * ROUND_S + 400.0
    for i, res in enumerate(after, start=1):
        dets += _banner(t2 + (i - 1) * ROUND_S, i, res)
    scores = _named_scores(before + "W", 30.0, "Bank") + _named_scores(after, t2, "Bank")
    maps = build_rounds(dets, scores, max_rounds=12, lobbies=[t2 - 300])
    assert letters(maps) == [before + after] and maps[0].remake and len(maps[0].discarded) == 1
    assert "lobby no vídeo em" in maps[0].rounds[2].notes[0]


def test_remake_without_lobby_seen_keeps_every_round_and_asks_to_check():
    before, after = "WL", "LWWLWLWWLW"
    dets = _video(before + "W")
    t2 = 30.0 + 3 * ROUND_S + 400.0
    for i, res in enumerate(after, start=1):
        dets += _banner(t2 + (i - 1) * ROUND_S, i, res)
    scores = _named_scores(before + "W", 30.0, "Bank") + _named_scores(after, t2, "Bank")
    maps = build_rounds(dets, scores, max_rounds=12, lobbies=[])
    assert not maps[0].discarded              # nada é descartado sem a prova do lobby
    assert "lobby não foi encontrado" in maps[0].rounds[3].notes[0]


def test_replayed_round_needs_the_lobby():
    real = "WLW" + "LWWLWLWWL"
    dets = []
    for i in range(1, 4):
        dets += _banner(30 + (i - 1) * ROUND_S, i, real[i - 1])
    t_fake = 30 + 3 * ROUND_S
    dets += _banner(t_fake, 4, WIN)
    t_real = t_fake + 600
    for i in range(4, 13):
        dets += _banner(t_real + (i - 4) * ROUND_S, i, real[i - 1])
    maps = build_rounds(dets, max_rounds=12, lobbies=[t_fake + 200])
    assert letters(maps) == [real] and maps[0].remake and len(maps[0].discarded) == 1


def test_lobby_is_searched_only_where_the_numbering_goes_back():
    from r6rounds.rounds import lobby_suspects
    pattern = "WLWWLW"
    assert lobby_suspects(_video(pattern)) == []
    dets = _video(pattern, "LW")
    (lo, hi), = lobby_suspects(dets)
    assert 30 + 5 * ROUND_S < lo < hi < 30 + 6 * ROUND_S + 400


# ---------------------------------------------------------------- live real "11-4 faze" (0.7.1)

def test_real_live_faze_three_maps_without_remake():
    """Execução real da 0.7.1: as telas entre rounds sem "NO BAN PHASE" foram
    lidas como banner "ROUND N" e cada round apareceu duas vezes (REMAKE falso
    em quase todo round). Agora essas telas dão só o placar. Covil começou no
    0-3; nenhum dos três mapas teve remake (conferido pelo analista). O round
    12 do Banco (L) só foi achado pela 0.8.2, na reanálise depois da tela
    "ROUND 12"; gabarito completo conferido pelo analista."""
    truth = ["LLLWWWWLLWWW", "LWLWLWWLLLWL", "LLWWLLLLLLLL"]
    names = ["Lair", "Fortress", "Bank"]
    banners = [
        [(190, 4), (646, 6), (960, 7), (1407, 9), (1957, 11), (2202, 12)],
        [(2749, 1), (3049, 2), (3297, 3), (3563, 4), (3795, 5), (4424, 7), (4672, 8), (4911, 9), (5150, 10),
         (5353, 11), (5560, 12)],
        [(6059, 1), (6339, 2), (6562, 3), (6814, 4), (7040, 5), (7214, 6), (7678, 8), (7859, 9), (8118, 10),
         (8348, 11), (8592, 12)],
    ]
    intros = [   # (segundo, round N da tela): placar depois do round N-1
        [(201, 5), (423, 6), (970, 8), (1199, 9), (1418, 10), (1968, 12), (2213, 13)],
        [(2760, 2), (3308, 4), (3806, 6), (4150, 7), (4434, 8), (4922, 10), (5160, 11), (5363, 12)],
        [(6070, 2), (6350, 3), (7224, 7), (7523, 8), (7870, 10), (8129, 11), (8359, 12)],
    ]
    dets, scores = [], []
    for pattern, name, bans, ints in zip(truth, names, banners, intros):
        for t, n in bans:
            res = pattern[n - 1]
            for tile in range(3):
                dets += _banner(t + tile, n, res, how="texto 'WON'" if res == WIN else "texto 'LOST'",
                                tile=tile, frames=2)
        for t, n in ints:
            played = pattern[:n - 1]
            scores.append(ScoreObs(t, played.count(WIN), played.count(LOSS), tile=0, kind="intro"))
        last_t, last_n = bans[-1]
        played = pattern[:last_n]
        scores.append(ScoreObs(last_t + 8, played.count(WIN), played.count(LOSS), name, tile=1))
    for lobbies in (None, [2450.0, 5800.0]):
        maps = build_rounds(list(dets), list(scores), max_rounds=12, lobbies=lobbies)
        assert letters(maps) == truth
        assert [m.name for m in maps] == names
        assert not any(m.remake or m.discarded for m in maps)
        assert all(ev.before_recording for ev in maps[0].rounds[:3])

    # O remake de verdade (conferido pelo analista): no Fortress o round 1 acabou,
    # o round 2 começou, os jogadores saíram, lobby, e o round 2 recomeçou com o
    # placar 0-1. Nenhum banner falso foi lido: a prova é a tela "ROUND 2 / 0 | 1"
    # aparecendo de novo depois do lobby.
    restarted = scores + [ScoreObs(3000, 0, 1, tile=0, kind="intro"), ScoreObs(3001, 0, 1, tile=1, kind="intro")]
    maps = build_rounds(list(dets), restarted, max_rounds=12, lobbies=[2450.0, 2900.0, 5800.0])
    assert letters(maps) == truth
    assert [m.remake for m in maps] == [False, True, False] and not maps[1].discarded
    assert "REMAKE" in maps[1].rounds[1].notes[0] and "lobby no vídeo em" in maps[1].rounds[1].notes[0]
    # sem o lobby entre as duas telas: não é remake
    maps = build_rounds(list(dets), restarted, max_rounds=12, lobbies=[2450.0, 5800.0])
    assert not any(m.remake for m in maps)
    # o lobby é procurado entre as duas telas iguais
    from r6rounds.rounds import lobby_suspects
    assert any(2760 < lo < hi < 3000 for lo, hi in lobby_suspects(dets, restarted))


def test_rounds_before_the_recording_go_to_the_sheet_marked(tmp_path):
    from r6rounds.report import sheet_text, write_outputs
    from r6rounds.video import VideoSource

    maps = _mid_recording("LLLWWWWLLWWW", first_seen=4, scores_from=4)
    assert sheet_text(maps[0]).splitlines()[:5] == [
        "L NOT IN THE VOD", "L NOT IN THE VOD", "L NOT IN THE VOD", "W", "W"]
    out = write_outputs(VideoSource(path=tmp_path / "v.mp4", title="v"), maps, tmp_path / "out")
    assert (out / "mapa1.txt").read_text().splitlines()[2:4] == ["L NOT IN THE VOD", "W"]
    assert "L NOT IN THE VOD" in (out / "resultado.txt").read_text()
    assert maps[0].letters == "LLLWWWWLLWWW"


def test_last_round_is_searched_again_when_its_screen_appeared():
    # Banco: o banner do round 11 foi lido, a tela "ROUND 12 / 2 | 9" apareceu,
    # mas o banner do round 12 escapou: a reanálise procura depois da tela.
    pattern = "LLWWLLLLLLL"
    dets = _video(pattern)
    t_intro = 30 + 10 * ROUND_S + 15
    scores = [ScoreObs(t_intro, 2, 9, kind="intro")]
    maps = build_rounds(dets, scores)
    assert len(maps[0].rounds) == 11
    windows = gap_windows(maps, 0.0)
    assert any(lo <= t_intro + 1 and hi >= t_intro + 200 for lo, hi in windows)
    # com o banner achado na reanálise, o mapa fica com 12
    maps = build_rounds(dets + _banner(30 + 11 * ROUND_S, 12, LOSS), scores)
    assert letters(maps) == [pattern + "L"] and gap_windows(maps, 0.0) == []


def test_lobby_image_says_created_or_recreated():
    from r6rounds.report import lobby_label

    maps = build_rounds(_video("WLWLWL"))
    first = maps[0].rounds[0].t_start
    assert "partida criada" in lobby_label(maps[0], first - 200)       # antes do round 1: criação
    assert "REMAKE" in lobby_label(maps[0], maps[0].rounds[2].t_start + 60)  # no meio do mapa


def test_real_live_falcons_three_maps_right_first_time():
    """"falcons 11-5" na 0.8.3: tudo certo de primeira (conferido pelo analista).
    Três mapas de 12 rounds, sem remake; banners de Bank 5 e Fortress 5 e 6 não
    apareceram e o placar resolveu. Lobbies antes de Bank e de Fortress."""
    truth = ["WLLLLLWWLLWW", "WLWLLLWLWWLL", "LWLLLLWLWWLW"]
    names = ["Clubhouse", "Bank", "Fortress"]
    banners = [
        [510, 716, 958, 1339, 1588, 1825, 2122, 2361, 2615, 2895, 3158, 3415],
        [4205, 4431, 4628, 4902, None, 5453, 5738, 5920, 6166, 6438, 6657, 6870],
        [7679, 7939, 8185, 8426, None, None, 9155, 9366, 9587, 9852, 10101, 10342],
    ]
    dets, scores = [], []
    for pattern, name, times in zip(truth, names, banners):
        t_round = 0.0
        for n, t in enumerate(times, start=1):
            res, played = pattern[n - 1], pattern[:n]
            if t is not None:
                t_round = t
                for tile in range(3):
                    dets += _banner(t + tile, n, res, how="texto 'WON'" if res == WIN else "texto 'LOST'",
                                    tile=tile, frames=2)
                if n < 12:   # tela "ROUND n+1" com o placar, ~11 s depois do banner
                    scores.append(ScoreObs(t + 11, played.count(WIN), played.count(LOSS), kind="intro"))
            else:
                # banner perdido: só o placar (com a linha do tempo) depois do round
                t_round += 220
                scores.append(ScoreObs(t_round + 12, played.count(WIN), played.count(LOSS), name, tile=1,
                                       timeline=tuple(played)))
        scores.append(ScoreObs(times[-1] + 8, pattern.count(WIN), pattern.count(LOSS), name, tile=1))
    maps = build_rounds(dets, scores, max_rounds=12, lobbies=[3547.0, 6932.0])
    assert letters(maps) == truth
    assert [m.name for m in maps] == names
    assert not any(m.remake or m.discarded for m in maps)


def _vs_wc_video():
    """"vs WC - 7/30", gabarito completo do analista (conferido na 0.8.5).

    Kafe: 8 rounds no jogo original (round 2 sem banner), nosso time saiu no
    começo do round 9, lobby (38:52) e o jogo recriado só com a 2ª metade
    voltou 1-1 ("ROUND 3 / 1 | 1" em 39:55): os rounds 3-6 do jogo novo são os
    rounds 9-12. Border: 12 rounds, sem remake; já no lobby (2:04:09), um
    jogador abriu um highlight do mesmo jogo: "WON ROUND 12" (2:06:17) e "WON
    ROUND 6" (2:06:36) numa tela só. Nighthaven Labs: 12 rounds (round 10 sem banner).
    Horários e número de telas tirados do rounds.csv das execuções.
    """
    truth = ["LLWWLWLWLWLW", "WWWWWLWWWLWW", "LLWLLWLLWWLL"]
    names = ["Kafe", "Border", "Nighthaven Labs"]
    banners = [   # (segundo, round no jogo, telas)
        [(496, 1, 3), (1047, 3, 3), (1319, 4, 3), (1556, 5, 1), (1732, 6, 3), (1982, 7, 3), (2200, 8, 3)],
        [(4165, 1, 1), (4338, 2, 3), (4557, 3, 3), (4787, 4, 3), (5154, 5, 3), (5319, 6, 3), (5615, 7, 3),
         (6001, 8, 3), (6185, 9, 3), (6378, 10, 3), (6616, 11, 3), (6814, 12, 3)],
        [(7978, 1, 3), (8279, 2, 3), (8466, 3, 4), (8702, 4, 3), (8912, 5, 3), (9175, 6, 3), (9448, 7, 3),
         (9650, 8, 4), (9836, 9, 4), (10290, 11, 3), (10443, 12, 4)],
    ]
    dets, scores = [], []

    def banner(t, n, res, tiles):
        return sum((_banner(t + k, n, res, how="texto 'WON'" if res == WIN else "texto 'LOST'", tile=k)
                    for k in range(tiles)), [])

    for pattern, name, bans in zip(truth, names, banners):
        last = 8 if name == "Kafe" else len(pattern)
        for t, n, tiles in bans:
            dets += banner(t, n, pattern[n - 1], tiles)
            if n < last:   # tela "ROUND n+1" com o placar, ~11 s depois do banner
                played = pattern[:n]
                scores.append(ScoreObs(t + 11, played.count(WIN), played.count(LOSS), kind="intro"))
        if name != "Kafe":
            scores.append(ScoreObs(bans[-1][0] + 8, pattern.count(WIN), pattern.count(LOSS), name, tile=1))
    scores.append(ScoreObs(1060, 1, 2, "Kafe", tile=1, timeline=("L", "L", "W")))   # TAB depois do round 3
    # Kafe recriado: "ROUND 3 / 1 | 1" e um TAB do jogo novo antes do primeiro banner dele
    scores += [ScoreObs(2395, 1, 1, kind="intro"), ScoreObs(2410, 1, 1, "Kafe", tile=2, timeline=("L", "W"))]
    new_game = "LW"
    for k, t in zip(range(3, 7), (2609, 2865, 3156, 3334)):
        res = truth[0][5 + k]
        new_game += res
        dets += banner(t, k, res, 3)
        scores.append(ScoreObs(t + 8, new_game.count(WIN), new_game.count(LOSS), "Kafe", tile=1,
                               timeline=tuple(new_game)))
    highlight = _banner(7577, 12, WIN, tile=2, frames=2) + _banner(7596, 6, WIN, tile=2, frames=2)
    return truth, names, dets, highlight, scores, [2332.0, 7449.0, 7602.0]


def test_real_live_vs_wc_full_answer_key():
    truth, names, dets, highlight, scores, lobbies = _vs_wc_video()
    maps = build_rounds(dets + highlight, scores, max_rounds=12, lobbies=lobbies)
    assert letters(maps) == truth
    assert [m.name for m in maps] == names
    assert [m.remake for m in maps] == [True, False, False]
    assert "só com a 2ª metade" in maps[0].rounds[8].notes[0]
    ignored = maps[1].discarded
    assert len(ignored) == 2 and all(ev.notes[0].startswith("ignorado") for ev in ignored)


def test_real_live_vs_wc_single_highlight_banner_is_not_a_remake():
    # Só o "ROUND 12" do highlight (sem o 6 colado): o round 12 de verdade foi
    # visto em 3 telas e esse numa tela só, então não é remake.
    truth, _, dets, highlight, scores, lobbies = _vs_wc_video()
    maps = build_rounds(dets + highlight[:2], scores, max_rounds=12, lobbies=lobbies)
    assert letters(maps) == truth and [m.remake for m in maps] == [True, False, False]


def test_two_live_rounds_are_never_that_close():
    from r6rounds.rounds import drop_unlive

    def live(t, n):   # round ao vivo, visto em 3 telas da grade
        return sum((_banner(t + k, n, WIN, tile=k) for k in range(3)), [])

    events = group_detections(live(500, 3) + live(800, 4) + _banner(1000, 5, WIN, tile=0)
                              + _banner(1020, 9, LOSS, tile=1) + live(1200, 6))
    kept, ignored = drop_unlive(events)
    assert [e.round_no for e in kept] == [3, 4, 6] and sorted(e.round_no for e in ignored) == [5, 9]
    # visto em várias telas: fica (o banner do lado é que é o replay)
    strong = group_detections(live(500, 4) + live(1000, 5) + _banner(1025, 9, LOSS, tile=2))
    kept, ignored = drop_unlive(strong)
    assert [e.round_no for e in kept] == [4, 5] and [e.round_no for e in ignored] == [9]
    # vídeo de uma POV só (todo banner numa tela só): a regra não se aplica
    single = group_detections(_banner(1000, 5, WIN) + _banner(1020, 6, LOSS) + _banner(1200, 7, WIN))
    assert len(drop_unlive(single)[0]) == 3


def _five_fears_6_8():
    """"5F 6/8" (conferido pelo analista): Kafe com 12 rounds e Lair com 12 rounds.
    No lobby do Lair (51:08), um jogador assistia a um highlight na tela dele, com
    "WON ROUND 5" em 3 telas do highlight (52:05), enquanto outras POVs ainda
    mostravam o lobby. O Lair começou de verdade em 1:00:00. Antes, o highlight
    virava os rounds 1-5 de uma partida abandonada e o Lair ficava com 17 rounds.
    Horários e telas tirados do rounds.csv da execução.
    """
    truth = ["LWLWWWWWWLLW", "WWWLWWWWLWLL"]
    names = ["Kafe", "Lair"]
    banners = [   # (segundo, round, telas); sem banner: Kafe 2 e 11, Lair 7 e 8 (decididos pela linha do tempo)
        [(211, 1, 3), (694, 3, 3), (933, 4, 3), (1167, 5, 3), (1403, 6, 1), (1765, 7, 3), (1932, 8, 3),
         (2189, 9, 3), (2434, 10, 3), (2850, 12, 3)],
        [(3600, 1, 3), (3855, 2, 3), (4120, 3, 3), (4400, 4, 3), (4558, 5, 3), (4798, 6, 3), (6127, 9, 3),
         (6394, 10, 1), (6692, 11, 3), (6865, 12, 3)],
    ]
    dets, scores = [], []
    for pattern, name, bans in zip(truth, names, banners):
        for t, n, tiles in bans:
            res = pattern[n - 1]
            dets += sum((_banner(t + k, n, res, how="texto 'WON'" if res == WIN else "texto 'LOST'", tile=k)
                         for k in range(tiles)), [])
            played = pattern[:n]
            scores.append(ScoreObs(t + 8, played.count(WIN), played.count(LOSS), name, tile=1,
                                   timeline=tuple(played)))
    highlight = sum((_banner(3125 + k, 5, WIN, tile=k) for k in range(3)), [])
    return truth, names, dets, highlight, scores


def test_real_live_5f_6_8_highlight_watched_in_the_lobby():
    truth, names, dets, highlight, scores = _five_fears_6_8()
    # O lobby (51:08) e o lobby de novo na tela junto com o "WON ROUND 5" (52:02).
    maps = build_rounds(dets + highlight, scores, max_rounds=12, lobbies=[3068.0], in_lobby=[3122.0])
    assert letters(maps) == truth and [m.name for m in maps] == names
    assert not maps[1].remake and not maps[1].discarded
    (ignored,) = maps[0].discarded     # como os outros replays: no relatório do mapa em que caiu (antes do Lair)
    assert ignored.round_no == 5 and ignored.notes[0].startswith("ignorado: o lobby estava na tela")
    # Na 0.14.11 (junho), a conferência não viu o lobby junto com o banner: só o lobby em
    # 50:59 e 53:08. "WON ROUND 5" 65 s depois do lobby não é de um jogo começado ali.
    maps = build_rounds(dets + highlight, scores, max_rounds=12, lobbies=[3059.5, 3188.5])
    assert letters(maps) == truth and [m.name for m in maps] == names
    (ignored,) = maps[0].discarded
    assert ignored.notes[0].startswith("ignorado: o lobby estava na tela 66 s antes (em 50:59)")
    assert "estaria no round 1, não no 5, e a partida de antes acabou no round 12" in ignored.notes[0]
    # Sem lobby nenhum visto, o highlight vira rounds 1-5 de uma partida a mais.
    old = build_rounds(dets + highlight, scores, max_rounds=12, lobbies=[])
    assert letters(old) != truth and len(old) == 3


def test_lobby_is_checked_only_when_the_first_banner_after_it_is_not_round_1():
    from r6rounds.rounds import lobby_banner_checks
    _, _, dets, highlight, _ = _five_fears_6_8()
    (lo, hi), = lobby_banner_checks(dets + highlight, [3068.0])
    assert lo < 3125 < hi < 3140
    # Troca de mapa normal (o primeiro banner depois do lobby é do round 1): nada a conferir.
    assert lobby_banner_checks(dets, [3068.0]) == []
    assert lobby_banner_checks(dets + highlight, []) == []


def test_lobby_search_sees_the_lobby_together_with_the_highlight(monkeypatch):
    from types import SimpleNamespace

    import numpy as np

    from r6rounds import analyze

    truth, _, dets, highlight, scores = _five_fears_6_8()

    shown = {}

    class Tile:
        def __init__(self, i):
            self.id, self.w, self.h = i, 400, 220

        def crop(self, frame):   # aqui o "quadro" é só o segundo do vídeo
            shown["t"], shown["tile"] = frame, self.id
            return np.zeros((self.h, self.w, 3), np.uint8)

    class Tracker:
        def update(self, frame):
            return [Tile(i) for i in range(4)]

    def frames(path, fps, *, start=None, end=None, **_):
        t = start
        while t <= end:
            yield t, t
            t += 1.0 / fps

    # Duas das quatro POVs no lobby de 51:00 até logo depois do highlight (52:10).
    def read_lobby(reader, img):
        return shown["tile"] in (1, 2) and 3060 <= shown["t"] <= 3130

    monkeypatch.setattr(analyze, "iter_frames", frames)
    monkeypatch.setattr(analyze, "_make_tracker", lambda *a: Tracker())
    monkeypatch.setattr(analyze, "read_lobby", read_lobby)
    search = analyze.LobbySearch(SimpleNamespace(path="video.mp4"), None, analyze.Options(), False,
                                 log=lambda *_: None)
    search.search(dets + highlight, scores, 0.0, 8000.0)
    assert len(search.times) == 1 and 3060 <= search.times[0] <= 3120
    assert len(search.with_banner) == 1 and 3117 <= search.with_banner[0] <= 3130
    maps = build_rounds(dets + highlight, scores, max_rounds=12, lobbies=search.times,
                        in_lobby=search.with_banner)
    assert letters(maps) == truth


def _grid_map(pattern, t0, tiles=(0, 1, 2), number_offset=0):
    """Um mapa visto na grade: cada banner em várias telas."""
    dets = []
    for i, res in enumerate(pattern, start=1):
        for k, tile in enumerate(tiles):
            dets += _banner(t0 + (i - 1) * ROUND_S + k, i + number_offset, res, tile=tile)
    return dets


def _end(t0, pattern):
    return t0 + (len(pattern) - 1) * ROUND_S


def test_round_13_after_the_end_of_the_match_is_not_a_new_map():
    """SSG 7/31: depois do round 12 do Labs, um jogador ficou na partida (os outros
    já tinham saído) e ganhou um "round 13" sozinho. Não é mapa novo."""
    labs, bank = "WWLWWWWLLLLW", "WLWLWWLLLLLL"
    dets = _grid_map(labs, 100.0)
    t13 = _end(100.0, labs) + 144
    dets += _banner(t13, 13, WIN, tile=3)
    t_bank = t13 + 517
    dets += _grid_map(bank, t_bank, tiles=(4, 5, 6))
    maps = build_rounds(dets, max_rounds=12, lobbies=[t13 + 5])
    assert letters(maps) == [labs, bank]
    (ignored,) = maps[0].discarded
    assert ignored.notes[0].startswith("ignorado: round 13 depois do fim da partida")


def test_ghost_map_from_a_stream_opened_on_one_screen_is_ignored():
    """Zakkilla 7/15: entre o Lair e o Border, alguém abriu uma live da Twitch com
    R6 ("WON ROUND 6", numa tela só, com o lobby antes e depois)."""
    lair, border = "WWWWWWWWWWL", "WWWWWLLWLLLW"
    dets = _grid_map(lair, 100.0)
    t_stream = _end(100.0, lair) + 360
    dets += _banner(t_stream, 6, WIN, tile=7)
    t_border = t_stream + 377
    dets += _grid_map(border, t_border, tiles=(4, 5, 6))
    lobbies = [t_stream - 180, t_stream + 50]
    maps = build_rounds(dets, max_rounds=12, lobbies=lobbies)
    assert letters(maps) == [lair, border]
    (ignored,) = maps[0].discarded
    assert ignored.notes[0].startswith("ignorado: mapa com só esse banner")
    # Com uma POV só (sem grade) não dá para dizer: fica como antes.
    single = [d for d in dets if d.tile in (0, 4, 7)]
    assert len(build_rounds(single, max_rounds=12, lobbies=lobbies)) == 3


@pytest.mark.parametrize("lobby_after_highlight", [False, True])
def test_highlight_before_the_map_starts_does_not_shift_the_rounds(lobby_after_highlight):
    """CAG 7/5: depois do Fortress, alguém assistia a um highlight de Labs
    ("ATTACKERS WON ROUND 2", numa tela); o Labs começou com "LOST ROUND 1" em 3
    telas. Antes o highlight virou o round 2 e o Labs real saiu numerado do 3 em diante."""
    fortress, labs = "WWWWWWWLLLLW", "LWWLLLWWWLWW"
    dets = _grid_map(fortress, 100.0)
    t_highlight = _end(100.0, fortress) + 289
    dets += [Detection(t_highlight, Reading(2, WIN, 0.9, "ATTACKERS WON ROUND 2", team_text="ATTACKERS",
                                            how="texto 'WON'"), tile=9)]
    t_labs = t_highlight + 298
    dets += _grid_map(labs, t_labs, tiles=(4, 5, 6))
    lobbies = [t_highlight + 60] if lobby_after_highlight else []
    maps = build_rounds(dets, max_rounds=12, lobbies=lobbies)
    assert letters(maps) == [fortress, labs]
    assert all(not any("corrigido" in n for n in ev.notes) for ev in maps[1].rounds)
    (ignored,) = [ev for m in maps for ev in m.discarded]
    assert ignored.round_no == 2 and ignored.notes[0].startswith("ignorado:")


def test_single_screen_round_that_continues_the_sequence_still_counts():
    """Arial 7/10: no round 12 só um jogador ficou na partida; o banner dele (numa
    tela só) continua a sequência e vale."""
    kafe, chalet = "WWLWWLWLWWWW", "WWWLLWWWWWWW"
    dets = _grid_map(kafe[:11], 100.0)
    dets += _banner(100.0 + 11 * ROUND_S, 12, WIN, tile=0)
    t_chalet = 100.0 + 11 * ROUND_S + 700
    dets += _grid_map(chalet, t_chalet, tiles=(4, 5, 6))
    maps = build_rounds(dets, max_rounds=12, lobbies=[t_chalet - 600])
    assert letters(maps) == [kafe, chalet]


def test_map_that_ended_early_gets_a_second_look_after_its_last_round():
    """Mapa com menos rounds que o total e sem a tela do round seguinte: o último
    banner pode ter escapado (numa tela só). Procura de novo depois do último round."""
    kafe, chalet = "WWLWWLWLWWW", "WWWLLWWWWWWW"
    dets = _grid_map(kafe, 100.0)
    last = _end(100.0, kafe)
    t_chalet = last + 1000
    dets += _grid_map(chalet, t_chalet, tiles=(4, 5, 6))
    maps = build_rounds(dets, max_rounds=12, lobbies=[last + 400])
    windows = gap_windows(maps, 0.0)
    assert any(lo <= last + 280 <= hi and hi <= t_chalet for lo, hi in windows)
    # Mapa completo: nada a procurar depois do fim.
    assert not any(lo > _end(t_chalet, chalet) for lo, hi in windows)
    # Esse trecho é reanalisado com muitos quadros por segundo (o banner pode durar 0,13 s).
    (dense,) = last_banner_windows(maps)
    assert dense[0] <= last + 280 <= dense[1]


def _sr_6_30_bank_start(with_tab_at_0_0=True):
    """SR 6/30, Bank (0.13.2): o vídeo começa no round 1; o banner "LOST ROUND 1"
    (3:32) não foi lido. O TAB 0-0 apareceu em 3:24 e a tela "ROUND 2 / 0-1" em 3:45."""
    pattern = "LLWWWWWWLLLW"
    dets = []
    for n in range(2, 13):
        res = pattern[n - 1]
        dets += sum((_banner(436 + (n - 2) * ROUND_S + k, n, res, tile=k) for k in range(3)), [])
    scores = [ScoreObs(225.0, 0, 1, kind="intro"), ScoreObs(226.0, 0, 1, kind="intro", tile=1),
              ScoreObs(444.0, 0, 2, "Bank", timeline=("L", "L"))]
    if with_tab_at_0_0:
        scores.append(ScoreObs(204.5, 0, 0, "Bank"))
    return pattern, dets, scores


def test_round_1_with_its_score_seen_in_the_video_is_in_the_vod():
    pattern, dets, scores = _sr_6_30_bank_start()
    (bank,) = build_rounds(dets, scores, max_rounds=12, lobbies=[])
    first = bank.rounds[0]
    assert bank.letters == pattern and first.placeholder and not first.before_recording
    assert first.notes[0] == "banner não encontrado no vídeo"
    # Sem o TAB 0-0, a tela "ROUND 2 / 0-1" (3:45) ainda mostra que o round 1
    # terminou no vídeo (o banner passa ~11 s antes dela). Se a gravação começou
    # em 3:35 (depois do banner), não dá para saber: fica NOT IN THE VOD.
    pattern, dets, scores = _sr_6_30_bank_start(with_tab_at_0_0=False)
    (bank,) = build_rounds(dets, scores, max_rounds=12, lobbies=[])
    assert bank.letters == pattern and not bank.rounds[0].before_recording
    (bank,) = build_rounds(dets, scores, max_rounds=12, lobbies=[], start=215.0)
    assert bank.letters == pattern and bank.rounds[0].before_recording


def test_the_0_0_of_the_next_map_does_not_put_the_start_of_this_one_in_the_vod():
    """CAG 12/4, 2º vídeo (conferido pelo analista): a gravação começa no round 5 do Kafe, e os
    rounds 1 a 4 são NOT IN THE VOD. O TAB 0-0 do Clubhouse, 35 minutos depois do Kafe, entrava
    no Kafe e tirava o NOT IN THE VOD deles; sem eles antes da gravação, o round 5 ficava sem
    janela no kill feed (não se sabia onde ele começava). Só vale o placar visto antes do banner
    do primeiro round que está no vídeo."""
    from r6rounds import killfeed as KF

    first, second = "WLWLWWLLWWLW", "LWWLWLWWW"
    dets = [d for d in _video(first, second) if not (d.t < 30 + 12 * ROUND_S and d.reading.round_no < 5)]
    t2 = 30 + 12 * ROUND_S + 400
    scores = [o for o in _scores(first) if o.us + o.them >= 5] + [ScoreObs(t2 - 40, 0, 0)]
    kafe = build_rounds(dets, scores)[0]
    assert [ev.before_recording for ev in kafe.rounds[:5]] == [True] * 4 + [False]
    assert kafe.rounds[0].notes[0].startswith("início da partida não está no vídeo")
    (ev, lo, hi, _), *_ = KF._windows([kafe])
    assert ev is kafe.rounds[4] and lo < hi == ev.t_start + KF.END_PAD_S
    # sem a tela "ROUND 5" nem o placar 4-0... antes do banner: o vídeo começou no meio do round 5
    # (no CAG, o feed mostrou só as 2 últimas kills), e o resultado diz isso; com o placar dos 4
    # rounds de antes lido antes do banner (SSG 6/3 Chalet), o round inteiro está no vídeo
    KF.decide([kafe], [])
    assert kafe.rounds[4].kills.start_missing and KF.START_MISSING in kafe.rounds[4].kills.text()
    assert not any(ev.kills.start_missing for ev in kafe.rounds[5:])
    from r6rounds import feedocr as FO
    from r6rounds.report import kill_doubt

    # nada nosso lido, e o começo dele fora do vídeo: as kills não são 0 (``killfeed._not_read``)
    assert kafe.rounds[4].kills.not_read and not kafe.rounds[5].kills.not_read
    assert kill_doubt(kafe.rounds[4]) == (
        "kills não lidas: nenhuma linha nossa no feed do round, e o começo do round não está no vídeo")
    assert kill_doubt(kafe.rounds[5]) == ""
    # com as 2 últimas kills no feed, elas valem, e o aviso diz que são só as que aparecem
    end = kafe.rounds[4].t_start
    lines = [KF.Line(0, t, 8, [KF.Obs(t + 0.5 * i, 0, [(0.3, False, 0.3, False)] * len(KF.NAMES), (0, False, 0, False))
                               for i in range(8)]) for t in (end - 20, end - 10)]
    texts = [[i, k, f"{who}.100T {victim}.CAG", 0.7]
             for i, (who, victim) in enumerate([("Atom", "sylo"), ("Kason", "Kdott")]) for k in (1, 3)]
    KF.decide([kafe], FO.feed_lines(lines, texts), single=True)
    assert kafe.rounds[4].kills.kills == {"Atom": 1, "Kason": 1} and not kafe.rounds[4].kills.not_read
    assert kill_doubt(kafe.rounds[4]) == KF.START_MISSING and kill_doubt(kafe.rounds[5]) == ""
    seen = scores + [ScoreObs(kafe.rounds[4].t_start - 150, 3, 1)]
    kafe = build_rounds(dets, seen)[0]
    KF.decide([kafe], [])
    assert not kafe.rounds[4].kills.start_missing


def test_banner_missing_but_decided_by_the_score_is_searched_before_the_next_round_screen():
    pattern, dets, scores = _sr_6_30_bank_start()
    maps = build_rounds(dets, scores, max_rounds=12, lobbies=[])
    assert any(lo <= 212 <= hi and hi < 226 for lo, hi in gap_windows(maps, 0.0))
    # Antes da gravação (ela começou em 3:35): não procura (o banner não está no vídeo).
    pattern, dets, scores = _sr_6_30_bank_start(with_tab_at_0_0=False)
    maps = build_rounds(dets, scores, max_rounds=12, lobbies=[], start=215.0)
    assert not any(lo <= 212 <= hi for lo, hi in gap_windows(maps, 215.0))


# ---------------------------------------------------------------- remake só da 2ª metade

def _kafe_half_remake(new_results="WLWL", reenacted=False, intro_score=(1, 1), lobbies=(2332.0,), loose=()):
    """"vs WC - 7/30", Kafe (conferido pelo analista): 8 rounds jogados (L W L W L W L W),
    nosso time saiu no começo do round 9 (sem round falso), lobby em 38:49 e o jogo
    recriado volta com 1-1 em 39:55: refez só os rounds 7 e 8 (a 2ª metade) e o
    round N do jogo novo é o round 6+N, indo só até o 6."""
    played = "LWLWLWLW"
    times = [496, 760, 1047, 1319, 1556, 1732, 1982, 2200]
    dets, scores = [], []
    for n, (t, res) in enumerate(zip(times, played), start=1):
        for tile in range(3):
            dets += _banner(t + tile, n, res, how="texto 'WON'" if res == WIN else "texto 'LOST'", tile=tile)
        if n < len(played):
            scores.append(ScoreObs(t + 11, played[:n].count(WIN), played[:n].count(LOSS), "Kafe", kind="intro"))
    if reenacted:   # os dois rounds refeitos às pressas também apareceram
        for k, t in ((1, 2350), (2, 2380)):
            res = played[5 + k]
            dets += sum((_banner(t + tile, k, res, tile=tile) for tile in range(3)), [])
    scores.append(ScoreObs(2395, *intro_score, "Kafe", kind="intro"))          # "ROUND 3 / 1 | 1"
    t = 2650
    us, them = intro_score
    for k, res in enumerate(new_results, start=3):
        dets += sum((_banner(t + tile, k, res, tile=tile) for tile in range(3)), [])
        us, them = us + (res == WIN), them + (res == LOSS)
        scores.append(ScoreObs(t + 8, us, them, "Kafe", tile=1))
        t += 230
    return build_rounds(dets + list(loose), scores, max_rounds=12, lobbies=list(lobbies))


def test_half_remake_after_the_side_swap():
    maps = _kafe_half_remake()
    assert letters(maps) == ["LWLWLWLW" + "WLWL"]
    kafe = maps[0]
    assert kafe.name == "Kafe" and kafe.remake and len(kafe.rounds) == 12
    assert "só com a 2ª metade" in kafe.rounds[8].notes[0] and "lobby no vídeo em" in kafe.rounds[8].notes[0]
    assert [ev.round_no for ev in kafe.rounds] == list(range(1, 13))
    assert not any(ev.before_recording for ev in kafe.rounds)
    assert kafe.rounds[-1].score_after == (6, 6)


def test_half_remake_with_the_redone_rounds_visible():
    # Os rounds 1 e 2 do jogo novo (refazendo o 7 e o 8) também foram lidos: não contam de novo.
    maps = _kafe_half_remake(reenacted=True)
    assert letters(maps) == ["LWLWLWLW" + "WLWL"]
    redone = [ev for ev in maps[0].discarded if "refeito no remake" in ev.notes[0]]
    assert len(redone) == 2
    # só o que refaz o último round de antes do remake pode dar as kills dele (``killfeed._from_redone``)
    assert [ev.redone for ev in redone] == [None, 8] and all(ev.redone is None for ev in maps[0].rounds)


def test_recreated_score_that_does_not_match_still_is_a_half_remake():
    # O jogo novo voltou direto no "ROUND 3" (8 rounds jogados): é a 2ª metade,
    # mesmo com o placar recriado 0-2 em vez de 1-1. Valem os rounds originais.
    maps = _kafe_half_remake(new_results="WL", intro_score=(0, 2))
    assert letters(maps) == ["LWLWLWLW" + "WL"]
    first_new = maps[0].rounds[8]
    assert "só com a 2ª metade" in first_new.notes[0]
    assert "placar 0-2" in first_new.notes[1] and "rounds 7-8 tinham ficado 1-1" in first_new.notes[1]


def test_fresh_restart_from_round_1_is_not_a_half_remake():
    # 8 rounds, lobby e um jogo novo do zero: rounds 1-4 jogados de verdade
    # (banners), com placar que não é o da 2ª metade. Seguem depois do 8.
    played, new = "LWLWLWLW", "WWLW"
    dets, scores = [], []
    for n, res in enumerate(played, start=1):
        t = 300 + 230 * n
        dets += sum((_banner(t + tile, n, res, tile=tile) for tile in range(3)), [])
        if n < len(played):
            scores.append(ScoreObs(t + 11, played[:n].count(WIN), played[:n].count(LOSS), "Kafe", kind="intro"))
    for n, res in enumerate(new, start=1):
        t = 2600 + 230 * n
        dets += sum((_banner(t + tile, n, res, tile=tile) for tile in range(3)), [])
        scores.append(ScoreObs(t + 8, new[:n].count(WIN), new[:n].count(LOSS), "Kafe", tile=1))
    maps = build_rounds(dets, scores, max_rounds=12, lobbies=[2400.0])
    assert letters(maps) == [played + new] and maps[0].remake
    assert not any("só com a 2ª metade" in n for ev in maps[0].rounds for n in ev.notes)


def _sr_6_30_fortress(timeline_new="WLL"):
    """"vs SR 6/30", Fortress (conferido pelo analista): 9 rounds (W L W L W L W W L; o 8 sem
    banner), nosso time saiu no começo do round 10 (sem round falso), lobby em 1:51:47 e o jogo
    recriado voltou direto no ROUND 4 (= round 10), com o placar recriado 1-2 (os rounds 7-9
    tinham ficado 2-1). Jogo novo: L W W nos rounds 4-6 (= 10-12). Horários do rounds.csv."""
    played = "WLWLWLWWL"
    bans = [(4102, 1, 3), (4339, 2, 3), (4602, 3, 3), (4989, 4, 3), (5238, 5, 3), (5458, 6, 3), (5775, 7, 1),
            (6371, 9, 3)]
    dets, scores = [], []
    for t, n, tiles in bans:
        res = played[n - 1]
        dets += sum((_banner(t + tile, n, res, how="texto 'WON'" if res == WIN else "texto 'LOST'", tile=tile)
                     for tile in range(tiles)), [])
        scores.append(ScoreObs(t + 11, played[:n].count(WIN), played[:n].count(LOSS), "Fortress", kind="intro"))
    scores.append(ScoreObs(6100, 5, 3, "Fortress", kind="intro"))          # "ROUND 9 / 5 | 3"
    us, them = timeline_new.count(WIN), timeline_new.count(LOSS)
    scores.append(ScoreObs(7314, us, them, "Fortress", kind="intro"))      # "ROUND 4 / 1 | 2" (2:01:54)
    new = timeline_new
    for k, t, res in ((4, 7491, LOSS), (5, 7694, WIN), (6, 8001, WIN)):
        dets += sum((_banner(t + tile, k, res, how="texto 'WON'" if res == WIN else "texto 'LOST'", tile=tile)
                     for tile in range(3)), [])
        new += res
        scores.append(ScoreObs(t + 8, new.count(WIN), new.count(LOSS), "Fortress", tile=1, timeline=tuple(new)))
    return build_rounds(dets, scores, max_rounds=12, lobbies=[6707.0])


@pytest.mark.parametrize("timeline_new", ["WLL", "WWL"])
def test_real_live_sr_6_30_fortress_half_remake(timeline_new):
    # Na 0.12.2 saíam 15 rounds: os 3 rounds recriados viravam 10-12 e o jogo novo 13-15.
    maps = _sr_6_30_fortress(timeline_new)
    assert letters(maps) == ["WLWLWLWWL" + "LWW"]
    fortress = maps[0]
    assert len(fortress.rounds) == 12 and fortress.remake
    assert [ev.round_no for ev in fortress.rounds] == list(range(1, 13))
    assert "só com a 2ª metade" in fortress.rounds[9].notes[0] and "lobby no vídeo em 1:51:47" in fortress.rounds[9].notes[0]
    assert fortress.rounds[-1].score_after == (7, 5)
    mismatch = any("voltou com o placar" in n for n in fortress.rounds[9].notes)
    assert mismatch == (timeline_new == "WLL")


def test_real_live_wc_7_29_restart_remake_right_first_time():
    """"wc 7/29" na 0.8.5: tudo certo de primeira, inclusive o remake (conferido
    pelo analista). Bank: o round 1 acabou (W), o round 2 começou, lobby em
    1:15:02 e o round 2 recomeçou com 1-0, sem banner falso: a prova é a tela
    "ROUND 2 / 1 | 0" de novo depois do lobby. Consulate 5 e 6 sem banner (o
    placar resolveu). Horários e telas do rounds.csv da execução."""
    truth = ["LLLLLWWLLWWL", "WWLWLLWWLLWW", "LWWWLWLWWWLW"]
    names = ["Consulate", "Bank", "Lair"]
    banners = [   # (segundo, round, telas)
        [(371, 1, 1), (822, 2, 3), (1078, 3, 2), (1387, 4, 3), (2203, 7, 4), (2449, 8, 3), (2691, 9, 3),
         (2940, 10, 3), (3198, 11, 1), (3385, 12, 3)],
        [(4314, 1, 3), (4892, 2, 3), (5093, 3, 3), (5332, 4, 4), (5593, 5, 4), (5779, 6, 3), (6123, 7, 4),
         (6461, 8, 3), (6686, 9, 3), (6889, 10, 3), (7155, 11, 3), (7416, 12, 3)],
        [(8437, 1, 3), (8673, 2, 3), (8863, 3, 3), (9263, 4, 3), (9527, 5, 3), (9744, 6, 4), (9945, 7, 2),
         (10143, 8, 4), (10365, 9, 3), (10584, 10, 3), (10852, 11, 3), (11059, 12, 3)],
    ]
    dets, scores = [], []
    for pattern, name, bans in zip(truth, names, banners):
        for t, n, tiles in bans:
            res = pattern[n - 1]
            dets += sum((_banner(t + k, n, res, how="texto 'WON'" if res == WIN else "texto 'LOST'", tile=k)
                         for k in range(tiles)), [])
            if n < 12:
                played = pattern[:n]
                scores.append(ScoreObs(t + 11, played.count(WIN), played.count(LOSS), kind="intro"))
        scores.append(ScoreObs(bans[-1][0] + 8, pattern.count(WIN), pattern.count(LOSS), name, tile=1))
    for n, t in ((5, 1662), (6, 1942)):     # Consulate 5 e 6: só o placar com a linha do tempo
        played = truth[0][:n]
        scores.append(ScoreObs(t, played.count(WIN), played.count(LOSS), "Consulate", tile=1,
                               timeline=tuple(played)))
    scores.append(ScoreObs(4700, 1, 0, kind="intro"))   # Bank: "ROUND 2 / 1 | 0" de novo, depois do lobby
    maps = build_rounds(dets, scores, max_rounds=12, lobbies=[3516.0, 4502.0, 7616.0])
    assert letters(maps) == truth
    assert [m.name for m in maps] == names
    assert [m.remake for m in maps] == [False, True, False]
    assert maps[1].rounds[1].notes[0].startswith("REMAKE: o round 2 começou")
    assert not any(m.discarded for m in maps)


def test_rounds_missing_at_the_start_of_a_later_map_are_in_the_vod():
    """"SR 6/22" (0.9.1): o banner do round 1 do Fortress (55:27-59:00) não foi
    achado; o round 1 saiu certo (L, pela linha do tempo), mas marcado "NOT IN
    THE VOD". O Fortress veio depois do Covil, com o lobby de criação em 50:41:
    o começo dele está no vídeo."""
    first, second = "WWWLLWWLLLLW", "LWLLLLLWWWLW"
    dets = _video(first, second, map_gap=600.0)
    t2 = 30 + len(first) * ROUND_S + 600
    dets = [d for d in dets if not (d.t >= t2 - 5 and d.reading.round_no == 1)]   # round 1 do 2º mapa
    scores = [_timeline_obs(second, 2, t2 + ROUND_S + 12)]
    for lobbies in (None, [t2 - 400]):
        maps = build_rounds(list(dets), list(scores), lobbies=lobbies)
        assert letters(maps) == [first, second]
        assert not maps[1].rounds[0].before_recording
        assert "início da partida" not in " ".join(maps[1].rounds[0].notes)


def test_first_map_after_a_lobby_started_in_the_vod():
    pattern = "WWWLWLLWWLWL"
    dets = [d for d in _video(pattern) if d.reading.round_no >= 4]
    scores = [ScoreObs(30 + 3 * ROUND_S + 12, 3, 0)]
    assert _mid_recording(pattern, first_seen=4, scores_from=3)[0].rounds[0].before_recording
    maps = build_rounds(dets, scores, lobbies=[10.0])      # lobby antes do primeiro round lido
    assert letters(maps) == [pattern] and not maps[0].rounds[0].before_recording


def test_real_live_sr_6_22_right_with_fortress_round_1_in_the_vod():
    """"SR 6/22" na 0.9.1: W/L todos certos (conferido pelo analista). Sem banner:
    Covil 4 e Fortress 1, 3 e 5 (a linha do tempo do placar resolveu). Um banner
    de outro round numa tela só, 36 s depois do round 6 do Covil, foi ignorado.
    O round 1 do Fortress (55:27-59:00) está no vídeo: o Fortress veio depois do
    Covil, com o lobby em 50:41. Horários e telas do rounds.csv da execução."""
    truth = ["WWWLLWWLLLLW", "LWLLLLLWWWLW", "LLLLLLLLWWLW"]
    banners = [   # (segundo, round, telas); None = banner não encontrado
        [(159, 1, 3), (375, 2, 3), (555, 3, 3), (830, 4, None), (1104, 5, 3), (1350, 6, 3), (1632, 7, 3),
         (1832, 8, 3), (2087, 9, 1), (2384, 10, 4), (2666, 11, 3), (2907, 12, 3)],
        [(3540, 1, None), (3738, 2, 1), (3970, 3, None), (4201, 4, 3), (4380, 5, None), (4562, 6, 3),
         (4808, 7, 3), (4990, 8, 3), (5128, 9, 3), (5366, 10, 3), (5574, 11, 3), (5790, 12, 3)],
        [(6495, 1, 3), (6693, 2, 3), (6945, 3, 3), (7116, 4, 3), (7313, 5, 3), (7484, 6, 3), (7687, 7, 3),
         (7934, 8, 3), (8138, 9, 3), (8333, 10, 3), (8522, 11, 3), (8713, 12, 3)],
    ]
    names = ["Lair", "Fortress", "Border"]
    dets, scores = [], []
    for pattern, name, bans in zip(truth, names, banners):
        for t, n, tiles in bans:
            res, played = pattern[n - 1], pattern[:n]
            if tiles is None:   # só o placar com a linha do tempo, depois do round
                scores.append(ScoreObs(t + 12, played.count(WIN), played.count(LOSS), name, tile=1,
                                       timeline=tuple(played)))
                continue
            dets += sum((_banner(t + k, n, res, how="texto 'WON'" if res == WIN else "texto 'LOST'", tile=k)
                         for k in range(tiles)), [])
            if n < 12:
                scores.append(ScoreObs(t + 11, played.count(WIN), played.count(LOSS), kind="intro"))
        scores.append(ScoreObs(bans[-1][0] + 8, pattern.count(WIN), pattern.count(LOSS), name, tile=1))
    highlight = _banner(1386, 2, LOSS, tile=2, frames=2)
    maps = build_rounds(dets + highlight, scores, max_rounds=12, lobbies=[3041.0, 5852.0])
    assert letters(maps) == truth
    assert [m.name for m in maps] == names
    assert not any(m.remake for m in maps)
    assert not any(ev.before_recording for m in maps for ev in m.rounds)
    assert len(maps[0].discarded) == 1 and maps[0].discarded[0].notes[0].startswith("ignorado")


def test_real_live_m80_6_21_right_first_time():
    """"M80 6/21" na 0.9.2: tudo certo (conferido pelo analista). Seis rounds sem
    banner (Kafe 4, Consulate 4, 10 e 11, Labs 9 e 10), resolvidos pelo placar.
    Horários e telas do rounds.csv da execução."""
    truth = ["WWWLLWWWLWLL", "WWWLWWLWWLWW", "LWWLWWWLWWWL"]
    names = ["Kafe", "Consulate", "Nighthaven Labs"]
    banners = [   # (segundo, round, telas); None = banner não encontrado
        [(51, 1, 3), (299, 2, 3), (515, 3, 3), (840, 4, None), (1174, 5, 3), (1391, 6, 3), (1686, 7, 3),
         (1873, 8, 3), (2022, 9, 3), (2306, 10, 3), (2503, 11, 3), (2735, 12, 3)],
        [(3342, 1, 3), (3532, 2, 3), (3739, 3, 3), (3920, 4, None), (4105, 5, 3), (4279, 6, 3), (4566, 7, 3),
         (4818, 8, 3), (5069, 9, 3), (5320, 10, None), (5560, 11, None), (5810, 12, 3)],
        [(6942, 1, 2), (7197, 2, 3), (7493, 3, 3), (7821, 4, 3), (8100, 5, 3), (8317, 6, 3), (8546, 7, 3),
         (8737, 8, 3), (8980, 9, None), (9230, 10, None), (9474, 11, 3), (9717, 12, 1)],
    ]
    dets, scores = [], []
    for pattern, name, bans in zip(truth, names, banners):
        for t, n, tiles in bans:
            res, played = pattern[n - 1], pattern[:n]
            if tiles is None:   # só o placar com a linha do tempo, depois do round
                scores.append(ScoreObs(t + 12, played.count(WIN), played.count(LOSS), name, tile=1,
                                       timeline=tuple(played)))
                continue
            dets += sum((_banner(t + k, n, res, how="texto 'WON'" if res == WIN else "texto 'LOST'", tile=k)
                         for k in range(tiles)), [])
            if n < 12:
                scores.append(ScoreObs(t + 11, played.count(WIN), played.count(LOSS), kind="intro"))
        scores.append(ScoreObs(bans[-1][0] + 8, pattern.count(WIN), pattern.count(LOSS), name, tile=1))
    maps = build_rounds(dets, scores, max_rounds=12, lobbies=[2827.0, 6118.0])
    assert letters(maps) == truth
    assert [m.name for m in maps] == names
    assert not any(m.remake or m.discarded for m in maps)
    assert not any(ev.before_recording for m in maps for ev in m.rounds)


def test_spreadsheet_with_round_map_result_opponent_and_date(tmp_path):
    """planilha.xlsx: Adversário | Round | Side | Mapa | Resultado | Data | Placar final | Observação |
    Gabarito | Gabarito placar, uma linha por round (a Side entre o Round e o Mapa, como o analista
    pediu; vazia aqui, sem placar com o lado)."""
    import zipfile
    from xml.etree import ElementTree

    from r6rounds.report import BAN_TITLES, KILL_HEADER, SHEET_FILE, sheet_tsv, write_outputs
    from r6rounds.video import VideoSource

    maps = _mid_recording("WWWLWLLWWLWL", first_seen=4, scores_from=3)      # começa no 3-0
    maps += build_rounds(_video("LWW"))
    maps[1].number = 2
    maps[0].name = "Villa"
    source = VideoSource(path=tmp_path / "v.mp4", title="SR 6/22", video_id="KB_LJlsK3YU", date="2025-06-22")
    out = write_outputs(source, maps, tmp_path / "out")
    with zipfile.ZipFile(out / SHEET_FILE) as zf:
        assert "[Content_Types].xml" in zf.namelist()
        root = ElementTree.fromstring(zf.read("xl/worksheets/sheet1.xml"))
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    # só as células com valor (a última linha de cada mapa tem as células todas, as vazias
    # só com a linha grossa embaixo)
    rows = [[v for v in ((c.findtext(f"{ns}v") or "".join(t.text or "" for t in c.iter(f"{ns}t")))
                         for c in row.iter(f"{ns}c")) if v]
            for row in root.iter(f"{ns}row")]
    # depois dos bans, as colunas dos kills e do primeiro duelo (vazias: kills não lidos)
    assert rows[0] == ["Adversário", "Round", "Side", "Mapa", "Resultado", "Data", "Placar final", "Observação",
                       "Gabarito", "Gabarito placar", *BAN_TITLES, "Gabarito bans", *KILL_HEADER, "Gabarito kills",
                       "OPK OR OPD", "Nome", "Gabarito OP", "Gabarito objetivo", "Conferir kills", "Bomb",
                       "Link do round", "Atom Personagem", "GMZ Personagem", "Hotancold Personagem",
                       "Spiritz Personagem", "Kason Personagem", "Em dúvida"]
    assert len(rows) == 1 + 12 + 3
    # o link do começo do round na última coluna, menos nos 3 rounds de antes da gravação
    links = [row.pop() for row in rows[4:]]
    assert all(link.startswith("https://www.youtube.com/watch?v=KB_LJlsK3YU&t=") for link in links)
    # data como data de verdade do Excel: 22/06/2025 = 45830 dias desde 30/12/1899;
    # "NOT IN THE VOD" na coluna Observação, a letra sozinha no Resultado
    assert rows[1] == ["SHOPIFY", "1", "Villa", "W", "45830", "NOT IN THE VOD"] and rows[4] == ["SHOPIFY", "4", "Villa", "L", "45830"]
    # placar final (visão do nosso time) só na última linha de cada partida
    assert rows[12] == ["SHOPIFY", "12", "Villa", "L", "45830", "7x5"] and rows[15] == ["SHOPIFY", "3", "Mapa 2", "W", "45830", "2x1"]
    assert rows[13][1:4] == ["1", "Mapa 2", "L"]
    tsv = sheet_tsv(maps, source).splitlines()
    # (a Side vazia depois do Round; Gabarito e Gabarito placar vazios, sem conferência)
    no_bans = "\t" * 13                      # as 12 colunas de bans e o Gabarito bans (sem bans lidos)
    assert tsv[0] == "SHOPIFY\t1\t\tVilla\tW\t2025-06-22\t\tNOT IN THE VOD\t\t" + no_bans
    assert tsv[11] == "SHOPIFY\t12\t\tVilla\tL\t2025-06-22\t7x5\t\t\t" + no_bans
    assert tsv[12] == "SHOPIFY\t1\t\tMapa 2\tL\t2025-06-22\t\t\t\t" + no_bans


@pytest.mark.parametrize("title, opponent", [
    ("11 - 4 - CAG", "CAG"), ("11-4 faze", "faze"), ("falcons 11-5 mdsjmnfj", "falcons"), ("vs WC - 7/30", "WC"),
    ("wc 7/29 dahbhabhbahb", "wc"), ("SR 6/22", "SR"), ("M80 6/21", "M80"),       # títulos reais
    ("Scrim vs Team Liquid 12/03", "Team Liquid"), ("vs Liquid (11/4)", "Liquid"),
    ("6/22 - Black Dragons | scrim", "Black Dragons"), ("FaZe", "FaZe"),
    # setembro: "80 - 9" não é a data; data só com espaço
    ("vs M80 - 9/2", "M80"), ("vs HKM 9 30", "HKM"), ("vs SSG 9 30", "SSG"), ("vs OL 27/09", "OL"),
    ("vs C9 09/23", "C9"), ("vs 5F - 9/4 - pt 2", "5F"), ("vs SSG 09/22 - PT.1", "SSG"),
    # maio: "vs" no meio do título (título real da G2 5/6); o nosso time de um lado ou do outro
    ("Tryout Kason/Hotancold and Vivas vs G2 05/06", "G2"), ("G2 vs 100T 5/6", "G2"),
    ("5/6 - 100 Thieves vs G2", "G2"), ("100T vs G2 vs Falcons 5/5", "G2 vs Falcons"),
    # "Tryout ..." sem "vs": o título não diz o adversário (G2 e Falcons na mesma live de 5/5)
    ("Tryout Kason/Hotancold and Vivas 05/05", ""), ("Tryout Kason/Hotancold and Vivas vs 5 Fears 05/07", "5 Fears"),
])
def test_opponent_from_the_video_title(title, opponent):
    from r6rounds.report import opponent_from_title

    assert opponent_from_title(title) == opponent


def test_real_live_c9_6_16_right_first_time():
    """"C9 6/16" na 0.9.2: tudo certo (conferido pelo analista). Sem banner:
    Fortress 11 e Bank 1 (o placar resolveu; o round 1 do Bank está no vídeo,
    não é "NOT IN THE VOD"). Horários e telas do rounds.csv da execução."""
    truth = ["WLWWWWWLLLWW", "WWWLWWWWWLLW", "WLWLWLLWWWWW"]
    names = ["Border", "Fortress", "Bank"]
    banners = [   # (segundo, round, telas); None = banner não encontrado
        [(196, 1, 3), (372, 2, 3), (521, 3, 3), (820, 4, 3), (1077, 5, 3), (1244, 6, 4), (1545, 7, 4),
         (1776, 8, 2), (1970, 9, 3), (2222, 10, 3), (2491, 11, 3), (2687, 12, 3)],
        [(3280, 1, 3), (3500, 2, 3), (3694, 3, 3), (3970, 4, 2), (4224, 5, 3), (4460, 6, 3), (4711, 7, 3),
         (4903, 8, 3), (5111, 9, 3), (5344, 10, 3), (5560, 11, None), (5776, 12, 3)],
        [(6480, 1, None), (6700, 2, 3), (6862, 3, 3), (7130, 4, 3), (7343, 5, 3), (7589, 6, 3), (7839, 7, 1),
         (8021, 8, 3), (8252, 9, 3), (8510, 10, 3), (8720, 11, 3), (8979, 12, 3)],
    ]
    dets, scores = [], []
    for pattern, name, bans in zip(truth, names, banners):
        for t, n, tiles in bans:
            res, played = pattern[n - 1], pattern[:n]
            if tiles is None:   # só o placar com a linha do tempo, depois do round
                scores.append(ScoreObs(t + 12, played.count(WIN), played.count(LOSS), name, tile=1,
                                       timeline=tuple(played)))
                continue
            dets += sum((_banner(t + k, n, res, how="texto 'WON'" if res == WIN else "texto 'LOST'", tile=k)
                         for k in range(tiles)), [])
            if n < 12:
                scores.append(ScoreObs(t + 11, played.count(WIN), played.count(LOSS), kind="intro"))
        scores.append(ScoreObs(bans[-1][0] + 8, pattern.count(WIN), pattern.count(LOSS), name, tile=1))
    maps = build_rounds(dets, scores, max_rounds=12, lobbies=[2818.0, 5925.0])
    assert letters(maps) == truth
    assert [m.name for m in maps] == names
    assert not any(m.remake or m.discarded for m in maps)
    assert not any(ev.before_recording for m in maps for ev in m.rounds)


def test_combined_spreadsheet_sorted_from_oldest_to_newest(tmp_path):
    """planilha_geral.xlsx: todos os vídeos da pasta de resultados, da data mais antiga para a mais nova."""
    from r6rounds.report import COMBINED_SHEET_FILE, combined_rows, combined_tsv, write_combined_sheet, write_outputs
    from r6rounds.video import VideoSource

    results = tmp_path / "resultados"
    videos = [("SR 6/22", "2026-06-22", "Lair", "WWL"), ("C9 6/16", "2026-06-16", "Border", "LW"),
              ("local", None, "Bank", "W"), ("M80 6/21", "2026-06-21", "Kafe", "WLW")]
    for i, (title, date, name, pattern) in enumerate(videos):
        maps = build_rounds(_video(pattern))
        maps[0].name = name
        write_outputs(VideoSource(path=tmp_path / "v.mp4", title=title, date=date), maps, results / f"v{i}")
    path = write_combined_sheet(results)
    assert path == results / COMBINED_SHEET_FILE and path.exists()
    rows = combined_rows(results)
    assert [(r[4], r[1], r[0]) for r in rows] == [
        ("2026-06-16", "Border", 1), ("2026-06-16", "Border", 2),
        ("2026-06-21", "Kafe", 1), ("2026-06-21", "Kafe", 2), ("2026-06-21", "Kafe", 3),
        ("2026-06-22", "Lair", 1), ("2026-06-22", "Lair", 2), ("2026-06-22", "Lair", 3),
        (None, "Bank", 1)]                                   # sem data (arquivo do computador): no fim
    assert rows[0][2:4] == ("L", "CLOUD9")
    assert [r.score for r in rows] == ["", "1x1", "", "", "2x1", "", "", "2x1", "1x0"]   # fim de cada partida
    assert combined_tsv(results).splitlines()[0] == "CLOUD9\t1\t\tBorder\tL\t2026-06-16\t\t\t\t" + "\t" * 13


def test_remake_goes_to_the_observation_column(tmp_path):
    """A partida recriada: "REMAKE" na coluna Observação do round em que o jogo novo começou."""
    from r6rounds.report import read_sheet, write_outputs
    from r6rounds.video import VideoSource

    maps = build_rounds(_video("WLWLWL"))
    maps[0].name = "Lair"
    maps[0].remake = True
    maps[0].rounds[3].notes.insert(0, "REMAKE: a partida foi recriada aqui (lobby em 45:19)")
    maps[0].rounds[4].notes.append("depois do remake (no jogo: round 2)")
    out = write_outputs(VideoSource(path=tmp_path / "v.mp4", title="SF 6/8", date="2026-06-08"), maps, tmp_path / "o")
    rows = read_sheet(out / "planilha.xlsx")
    assert [(r[0], r[2], r[5]) for r in rows] == [(1, "W", ""), (2, "L", ""), (3, "W", ""), (4, "L", "REMAKE"),
                                                 (5, "W", ""), (6, "L", "")]


def test_old_spreadsheets_are_read_with_the_note_in_its_own_column(tmp_path):
    """planilha.xlsx das versões antigas (5 colunas, "L NOT IN THE VOD" no Resultado) entra na planilha geral certa."""
    from test_links import _xlsx

    from r6rounds.report import combined_rows

    head = [("A1", "Round", "s", None), ("B1", "Mapa", "s", None), ("C1", "Resultado", "s", None),
            ("D1", "Adversário", "s", None), ("E1", "Data", "s", None)]
    body = []
    for r, (n, res) in enumerate([(1, "L NOT IN THE VOD"), (2, "W"), (3, "?")], start=2):
        body += [(f"A{r}", str(n), "n", None), (f"B{r}", "Bank", "s", None), (f"C{r}", res, "s", None),
                 (f"D{r}", "SR", "s", None), (f"E{r}", "46203", "n", None)]
    (tmp_path / "res" / "v").mkdir(parents=True)
    _xlsx(tmp_path / "res" / "v" / "planilha.xlsx", [("Rounds", head + body)])
    assert [tuple(r)[:10] for r in combined_rows(tmp_path / "res")] == [(1, "Bank", "L", "SHOPIFY", "2026-06-30", "NOT IN THE VOD", "", "", (), ""),
                                               (2, "Bank", "W", "SHOPIFY", "2026-06-30", "", "", "", (), ""),
                                               (3, "Bank", "?", "SHOPIFY", "2026-06-30", "", "", "1x1 (1 ?)", (), "")]
    # planilha da 0.11.0: Round | Mapa | Resultado | Adversário | Data | Observação | Gabarito
    titles = ["Round", "Mapa", "Resultado", "Adversário", "Data", "Observação", "Gabarito"]
    head = [(f"{c}1", t, "s", None) for c, t in zip("ABCDEFG", titles)]
    body = []
    for r, (n, res, note, mark) in enumerate([(1, "W", "", "ACERTOU"), (2, "W", "REMAKE", "ERROU")], start=2):
        body += [(f"A{r}", str(n), "n", None), (f"B{r}", "Lair", "s", None), (f"C{r}", res, "s", None),
                 (f"D{r}", "SF", "s", None), (f"E{r}", "46181", "n", None), (f"F{r}", note, "s", None),
                 (f"G{r}", mark, "s", None)]
    (tmp_path / "res" / "w").mkdir(parents=True)
    _xlsx(tmp_path / "res" / "w" / "planilha.xlsx", [("Rounds", head + body)])
    assert [tuple(r)[:10] for r in combined_rows(tmp_path / "res")[:2]] == [(1, "Lair", "W", "SF", "2026-06-08", "", "ACERTOU", "", (), ""),
                                                   (2, "Lair", "W", "SF", "2026-06-08", "REMAKE", "ERROU", "2x0", (), "")]


def test_final_score_is_from_our_team_view():
    """Placar final: vitórias x derrotas do nosso time (perder de 7 a 5 = "5x7")."""
    from r6rounds.report import final_score

    assert final_score(list("LWLLWLWLLWLL")) == "4x8"
    assert final_score(list("WWWWWWWLLLLL")) == "7x5"
    assert final_score(list("LLLLLLLWWWWW")) == "5x7"
    assert final_score(list("WW?L")) == "2x1 (1 ?)"


def test_analysis_set_names(tmp_path):
    """Conjunto: resultados em resultados/<nome>; nome repetido não é aceito."""
    from r6rounds.job import set_name_problem

    root = tmp_path / "resultados"
    assert set_name_problem("julho", root) is None                      # pasta ainda nem existe
    (root / "Julho").mkdir(parents=True)
    assert "Já existe" in set_name_problem("julho", root)               # sem diferença de maiúsculas
    assert "Já existe" in set_name_problem("  JULHO ", root)
    assert set_name_problem("julho", root, claimed="Julho") is None     # o desta sessão pode continuar
    assert set_name_problem("agosto", root) is None
    assert "caracteres" in set_name_problem("jul/ago", root)
    assert set_name_problem("CON", root) and set_name_problem("", root)


def test_set_name_from_the_spreadsheet_file():
    """0.17.37: o nome do conjunto que vem da planilha importada é o nome do arquivo sem a extensão."""
    from r6rounds.job import set_name_from_file

    assert set_name_from_file(r"C:\Users\x\Downloads\kills_0.17.36.xlsx") == "kills_0.17.36"
    assert set_name_from_file("/tmp/maijun parte 2.csv") == "maijun parte 2"
    assert set_name_from_file("CON.xlsx") is None and set_name_from_file("lista..xlsx") is None


def test_combined_sheet_of_a_set_and_of_everything(tmp_path):
    from r6rounds.report import combined_rows, write_outputs
    from r6rounds.video import VideoSource

    root = tmp_path / "resultados"
    for folder, title, date, name in ((root / "julho" / "a", "SR 6/22", "2026-06-22", "Lair"),
                                      (root / "julho" / "b", "C9 6/16", "2026-06-16", "Border"),
                                      (root / "agosto" / "c", "M80 6/10", "2026-06-10", "Kafe")):
        maps = build_rounds(_video("WL"))
        maps[0].name = name
        write_outputs(VideoSource(path=tmp_path / "v.mp4", title=title, date=date), maps, folder)
    assert [r[1] for r in combined_rows(root / "julho")] == ["Border", "Border", "Lair", "Lair"]
    assert [r[1] for r in combined_rows(root)][:2] == ["Kafe", "Kafe"]     # todos os conjuntos, por data


def test_round_restarted_with_a_wrong_recreated_score_keeps_the_analyzed_rounds():
    # Round 1 W, o round 2 começou ("ROUND 2 / 1 | 0"), lobby, e o adversário recriou
    # a partida trocada: "ROUND 2 / 0 | 1". Valem os rounds analisados (1-0); o placar
    # do jogo recriado conta só a diferença. O round 3 (sem banner) é W: 1-2 -> 2-2 recriado.
    def banner(t, n, res):
        return sum((_banner(t + tile, n, res, tile=tile) for tile in range(3)), [])

    dets = banner(1000, 1, WIN) + banner(1600, 2, LOSS) + banner(2000, 4, LOSS)
    scores = [ScoreObs(1008, 1, 0, "Bank"), ScoreObs(1011, 1, 0, "Bank", kind="intro"),
              ScoreObs(1012, 1, 0, "Bank", tile=1, kind="intro"),
              ScoreObs(1400, 0, 1, "Bank", kind="intro"), ScoreObs(1401, 0, 1, "Bank", tile=1, kind="intro"),
              ScoreObs(1608, 0, 2, "Bank"), ScoreObs(1611, 0, 2, "Bank", kind="intro"),
              ScoreObs(1808, 1, 2, "Bank"), ScoreObs(1811, 1, 2, "Bank", kind="intro"),
              ScoreObs(1812, 1, 2, "Bank", tile=1, kind="intro"),
              ScoreObs(2008, 1, 3, "Bank"), ScoreObs(2009, 1, 3, "Bank", tile=1)]
    maps = build_rounds(dets, scores, max_rounds=12, lobbies=[1200.0])
    assert letters(maps) == ["WLWL"] and maps[0].remake
    bank = maps[0]
    assert bank.rounds[-1].score_after == (2, 2)
    assert any("voltou com o placar 0-1" in n and "davam 1-0" in n for n in bank.rounds[1].notes)
    assert not any("não bate" in n for ev in bank.rounds for n in ev.notes)


def _live_map(pattern, t0, name, tiles=(0, 1, 2), first=1, start_score=(0, 0)):
    """Mapa ao vivo na grade: banner em várias telas, o placar logo depois (com o
    nome do mapa) e a tela "ROUND N+1" com o placar 10 s depois de cada banner.
    ``first``/``start_score``: jogo recriado que volta num round adiantado."""
    dets, scores = [], []
    us, them = start_score
    scores.append(_intro(t0 - 60, first, us, them))
    for i, res in enumerate(pattern):
        n, t = first + i, t0 + i * ROUND_S
        for k, tile in enumerate(tiles):
            dets += _banner(t + k * 0.5, n, res, tile=tile)
        us, them = us + (res == WIN), them + (res == LOSS)
        scores.append(ScoreObs(t + 1, us, them, name, tile=tiles[0]))
        scores += [ScoreObs(t + 10, us, them, kind="intro", tile=tile) for tile in tiles]
    return dets, scores


def test_own_match_video_watched_after_quitting_the_remake_is_not_a_round():
    """SR 8/31, Fortress: 11 rounds, remake, desistiram no lobby e assistiram ao
    vídeo da partida: "WON ROUND 1" em 3 telas, sem a tela "ROUND N" do jogo antes
    nem depois. Não é o round 12."""
    fortress = "WWLLLWLWLLL"
    dets, scores = _live_map(fortress, 100.0, "Fortress")
    end = _end(100.0, fortress)
    lobby, t_video = end + 130, end + 230
    dets += sum((_banner(t_video + k * 0.5, 1, WIN, tile=k) for k in (3, 4, 5)), [])
    scores.append(ScoreObs(t_video + 1, 1, 0, "Fortress", tile=3, timeline=("W",)))
    (match,) = build_rounds(dets, scores, max_rounds=12, lobbies=[lobby])
    assert match.letters == fortress and not match.remake
    (ignored,) = match.discarded
    assert ignored.notes[0].startswith("ignorado: depois do lobby")
    # Remake de verdade (a tela "ROUND 1" do jogo novo apareceu): o round conta.
    scores.append(_intro(t_video - 60, 1, 0, 0))
    (match,) = build_rounds(dets, scores, max_rounds=12, lobbies=[lobby])
    assert match.letters == fortress + "W" and match.remake


def test_match_recreated_with_any_score_resumes_at_the_next_round():
    """SSG 8/30, Border: 11 rounds (9-2), remake, e o adversário recriou com 3-0.
    O "WON ROUND 4" do jogo novo foi o round 12 (não o round 10 refeito)."""
    border = "WWWLWWWWWWL"
    dets, scores = _live_map(border, 100.0, "Border")
    t_new = _end(100.0, border) + 500
    new_dets, new_scores = _live_map("W", t_new, "Border", tiles=(3, 4, 5), first=4, start_score=(3, 0))
    (match,) = build_rounds(dets + new_dets, scores + new_scores, max_rounds=12, lobbies=[t_new - 300])
    assert match.letters == border + "W" and match.remake
    assert "outro placar" in match.rounds[11].notes[0]
    # Recriado com o placar da 2ª metade (4-1, rounds 7-11): "ROUND 6" também é o round 12.
    new_dets, new_scores = _live_map("W", t_new, "Border", tiles=(3, 4, 5), first=6, start_score=(4, 1))
    (match,) = build_rounds(dets + new_dets, scores + new_scores, max_rounds=12, lobbies=[t_new - 300])
    assert match.letters == border + "W"


def test_round_without_banner_but_the_next_round_screen_shows_it_ended_in_the_vod():
    """SSG 9/20 (Fortress): o "LOST ROUND 1" de 2:37 não foi lido, mas a tela
    "ROUND 2 / 0 | 1" foi, em 2:48. Ela aparece ~11 s depois do banner: o round 1
    terminou no vídeo, não é NOT IN THE VOD. Live que começa com a partida em
    andamento (pt 2: o vídeo abre no round 7) continua com os rounds 1-6 fora."""
    fortress = "LLWWWLLLWWLL"

    def first_map(drop_banners, start=0.0):
        dets, scores = _live_map(fortress, 157.0, "Fortress")
        dets = [d for d in dets if d.reading.round_no not in drop_banners]
        last = max(drop_banners)
        # sem a tela "ROUND 1" nem placar dos rounds sem banner; nada antes da gravação
        scores = [o for o in scores if o.t >= start and o.us + o.them >= last
                  and not (o.kind != "intro" and o.us + o.them == last)]
        return build_rounds(dets, scores, max_rounds=12, start=start)

    (m,) = first_map({1})                                       # banner do round 1 (157 s) não lido
    assert m.letters == fortress and not any(ev.before_recording for ev in m.rounds)
    assert "ROUND 2" in m.rounds[0].notes[0]
    # tela "ROUND 2" logo no começo (gravação começou entre o banner e ela): fica fora
    (m,) = first_map({1}, start=150.0)
    assert m.letters == fortress and [n for n, ev in enumerate(m.rounds, 1) if ev.before_recording] == [1]
    # pt 2: o vídeo abre no meio do round 7 (nada dos rounds 1-6 nele)
    t7 = 157.0 + 6 * ROUND_S
    (m,) = first_map({1, 2, 3, 4, 5, 6}, start=t7 - 60)
    assert [n for n, ev in enumerate(m.rounds, 1) if ev.before_recording] == [1, 2, 3, 4, 5, 6]


# ---------------------------------------------------------------- setembro

def _spectator(t, n, side="ATTACKERS", tile=7, frames=2):
    """Banner de quem assiste: "ATTACKERS WON ROUND N" (vídeo de campeonato, replay)."""
    return [Detection(t + i * 0.5, Reading(n, WIN, 0.9, f"{side}WONROUND{n}", side, how="texto 'WON'"), tile=tile)
            for i in range(frames)]


def test_spectator_banner_says_the_side_not_our_result():
    """Banner com o lado na frente ("ATTACKERS WON ROUND 10") é o de quem assiste:
    nunca era o jogo ao vivo nas lives conferidas, e não diz se o NOSSO time ganhou."""
    from r6rounds.rounds import spectator_banner

    assert spectator_banner(Reading(10, WIN, 0.9, "ATTACKERSWONROUND10", "ATTACKERS"))
    assert spectator_banner(Reading(7, WIN, 0.9, "DEFENDERS WON ROUNDZ", ""))
    assert spectator_banner(Reading(10, WIN, 0.9, "ATTACKERSWONROUND-10", "ATTACKERS"))
    assert not spectator_banner(Reading(2, WIN, 0.9, "WONROUND2", "YOURTEAM"))
    assert not spectator_banner(Reading(5, LOSS, 0.9, "LOSTROUND5", "VOURTEAN"))
    assert not spectator_banner(Reading(1, LOSS, 0.9, "LOST ROUND 1", ""))


def test_old_tournament_video_between_maps_is_not_a_round():
    """5F 9/28: depois do Clubhouse e do lobby, um jogador via um vídeo de
    campeonato antigo ("ATTACKERS WON ROUND 10" e "ATTACKERS WON ROUND 5", numa
    tela). O "10" virava o round 10 do Kafe, e o Kafe real saía como remake com
    22 rounds. Ele sai com os 12 rounds jogados, sem remake."""
    club, kafe = "WWWLWWWWWWLW", "WWWLWLWWLWWW"
    dets, scores = _live_map(club, 3900.0, "Clubhouse")              # round 12 em 6100
    lobbies = [6411.0, 6541.0]
    dets += _spectator(6641.5, 10) + _spectator(6658.0, 10) + _spectator(6782.0, 5, tile=8, frames=1)
    d, s = _live_map(kafe, 7196.0, "Kafe")
    maps = build_rounds(dets + d, scores + s, max_rounds=12, lobbies=lobbies)
    assert [(m.name, m.letters, m.remake) for m in maps] == [("Clubhouse", club, False), ("Kafe", kafe, False)]
    ignored = [ev for m in maps for ev in m.discarded if "banner de quem assiste" in ev.notes[0]]
    assert sorted(ev.round_no for ev in ignored) == [5, 10]


def test_recreated_game_without_lobby_keeps_the_skipped_round_and_its_score():
    """DZ 9/15, Villa: 7 rounds, a partida foi recriada (o lobby não foi achado no
    vídeo) e o jogo novo voltou no round 7: "WON ROUND 2", "3", (o "LOST ROUND 4"
    não foi lido), "5", "6". Antes: 2, 3, 5, 6 viravam 8, 9, 10, 11 (11 rounds).
    Agora 8, 9, 11, 12; o 10 sai do placar do jogo novo (tela "ROUND 5 / 2 | 2"
    + o 4-2 de antes = 6-4) e o mapa sai marcado com REMAKE."""
    villa = "WWWLLWLWWLLW"
    dets, scores = _live_map(villa[:7], 4000.0, "Villa")
    t = _end(4000.0, villa[:7]) + 100                      # o "WON ROUND 2" vem ~5 min depois do 7
    new_game = "LWWLLW"                                     # rounds 7-12 = rounds 1-6 do jogo novo
    us = them = 0
    for k, res in enumerate(new_game, start=1):
        us, them = us + (res == WIN), them + (res == LOSS)
        if k >= 2 and k != 4:
            dets += sum((_banner(t + j * 0.5, k, res, tile=j) for j in range(3)), [])
        if k < 6:
            scores += [ScoreObs(t + 10, us, them, kind="intro", tile=j) for j in range(3)]
        else:
            scores.append(ScoreObs(t + 2, us, them, "Villa"))     # placar do jogo novo no fim: 3-3
        t += ROUND_S
    (m,) = build_rounds(dets, scores, max_rounds=12, lobbies=[])
    assert m.letters == villa and m.remake
    assert m.rounds[9].how == "placar" and all(ev.score_checked for ev in m.rounds)
    assert m.rounds[6].notes[0].startswith("REMAKE")
    # Uma leitura errada solta (só o "WON ROUND 2" no lugar do 8): nada muda no placar.
    dets, scores = _live_map(villa, 4000.0, "Villa")
    dets = [d for d in dets if d.reading.round_no != 8]
    dets += sum((_banner(4000.0 + 7 * ROUND_S + j * 0.5, 2, WIN, tile=j) for j in range(3)), [])
    (m,) = build_rounds(dets, scores, max_rounds=12, lobbies=[])
    assert m.letters == villa and not m.remake


def test_last_round_watched_again_after_the_match_is_not_a_new_map():
    """OL 9/7: o Labs acabou ("WON ROUND 12" em 2:45:42) e, 63 s depois, sem lobby,
    os jogadores viam o vídeo da partida: "WON ROUND 12" em 3 telas. Virava um
    "Mapa 4" com 11 "?" e um W. Com um lobby no meio (remake do round 12), não muda."""
    labs = "WWLWLLWWWLWW"
    dets, scores = _live_map(labs, 100.0, "Nighthaven Labs")
    end = _end(100.0, labs)
    dets += sum((_banner(end + 63 + j * 0.5, 12, WIN, tile=10 + j) for j in range(3)), [])
    maps = build_rounds(dets, scores, max_rounds=12, lobbies=[])
    assert [(m.name, m.letters) for m in maps] == [("Nighthaven Labs", labs)]
    assert any("de novo" in ev.notes[0] for ev in maps[0].discarded)


def _dz_12_14_stats_clubhouse(misread_count=1):
    """DZ 12/14 "STATS" (tela única), Clubhouse: horários do replay das leituras da 0.17.32.
    Todo banner foi lido pelo texto numa tela só, e cada tela "ROUND N" uma vez. A tela
    "ROUND 4" (7793,5 s) foi lida 1-2; o certo é 2-1 ("WON ROUND 3" em 7783 s)."""
    truth = "WLWLWWWLLWLW"
    banner_t = [7337.5, 7549.0, 7783.0, 7970.0, 8162.0, 8396.0, 8660.0, 8871.0, 9157.5, 9420.0,
                9796.0, 10108.5]
    dets, scores, us, them = [], [], 0, 0
    for n, (t, res) in enumerate(zip(banner_t, truth), start=1):
        dets += _banner(t, n, res, hue=190.0 if res == WIN else 25.0,
                        how="texto 'WON'" if res == WIN else "texto 'LOST'")
        us, them = us + (res == WIN), them + (res == LOSS)
        if n < 12:
            read = (1, 2) if n == 3 else (us, them)
            scores += [ScoreObs(t + 11.5, *read, kind="intro") for _ in range(misread_count)]
    scores += [ScoreObs(8164.5, 3, 2, "Clubhouse"), ScoreObs(8688.5, 5, 2, "Clubhouse")]
    return truth, dets, scores


def test_single_score_reading_that_swaps_two_neighbour_banners_is_ignored():
    """0.17.33: na tela única o placar de uma leitura ganhava dos banners de uma tela (1 < 3) e
    a tela "ROUND 4" lida 1-2 trocava os dois ("WON ROUND 3" virava L e "LOST ROUND 4" virava W).
    Dois banners lidos errados, em sentidos opostos, é bem menos provável que uma leitura torta do
    placar: essa leitura sai, e os placares 1-1 e 2-2 continuam conferindo os dois banners."""
    truth, dets, scores = _dz_12_14_stats_clubhouse()
    (m,) = build_rounds(dets, scores, max_rounds=12, lobbies=[])
    assert m.letters == truth
    assert [ev.how for ev in m.rounds[2:4]] == ["texto 'WON'", "texto 'LOST'"]
    assert any("troca a ordem dos banners 3 e 4" in n and "conferir" in n for n in m.rounds[2].notes)
    assert all(ev.score_checked for ev in m.rounds[:11])
    assert [ev.score_after for ev in m.rounds[1:4]] == [(1, 1), (2, 1), (2, 2)]
    # Com duas leituras iguais do placar trocado, o placar continua valendo (e pede conferir).
    _, dets, scores = _dz_12_14_stats_clubhouse(misread_count=2)
    (m,) = build_rounds(dets, scores, max_rounds=12, lobbies=[])
    assert m.letters[2:4] == "LW" and all(ev.how == "placar" for ev in m.rounds[2:4])


def test_single_score_reading_against_banners_decided_by_colour_is_not_ignored():
    """A regra do placar que troca dois banners vizinhos só vale com os dois banners lidos pelo
    texto ("WON/LOST ROUND n", cada um com o próprio número). Banner decidido pela cor do brilho
    não traz o número lido: aí a leitura única do placar continua valendo, como antes da 0.17.33."""
    truth, dets, scores = _dz_12_14_stats_clubhouse()
    for d in dets:
        if d.reading.round_no in (3, 4):
            d.reading.how = "cor do brilho"
    (m,) = build_rounds(dets, scores, max_rounds=12, lobbies=[])
    assert not any("troca a ordem" in n for ev in m.rounds for n in ev.notes)
    assert m.letters[2:4] == "LW" and m.letters[:2] + m.letters[4:] == truth[:2] + truth[4:]


def test_single_score_reading_against_two_banners_with_the_same_result_is_not_ignored():
    """Dois banners vizinhos com o mesmo resultado (W W) não são "a ordem trocada": a regra não
    tira o placar de uma leitura, mesmo com ele desmentindo os dois."""
    banners, by_score = "WLWWLWLWLWLW", "WLLLLWLWLWLW"
    dets, scores, us, them = [], [], 0, 0
    for n, (res, step) in enumerate(zip(banners, by_score), start=1):
        t = 30.0 + n * ROUND_S
        dets += _banner(t, n, res, hue=190.0 if res == WIN else 25.0,
                        how="texto 'WON'" if res == WIN else "texto 'LOST'")
        us, them = us + (step == WIN), them + (step == LOSS)
        if n < 12:
            scores.append(ScoreObs(t + 11.5, us, them, kind="intro"))
    scores.append(ScoreObs(30.0 + 6 * ROUND_S + 30.0, 2, 4, "Clubhouse"))
    (m,) = build_rounds(dets, scores, max_rounds=12, lobbies=[])
    assert not any("troca a ordem" in n for ev in m.rounds for n in ev.notes)


def _sr_8_31_fortress(gap=90.3, after=()):
    """SR 8/31 Fortress: os banners dos 11 rounds jogados (4-7) e o "WON ROUND 12", ``gap`` s depois do 11."""
    times = [7779.0, 8032.0, 8230.5, 8484.0, 8718.0, 8877.5, 9220.0, 9511.0, 9761.5, 10005.5, 10239.0]
    pattern = "WWLLLWLWLLL" + "W"
    times = [*times, times[-1] + gap]
    dets, scores = [], []
    for n, (t, res) in enumerate([*zip(times, pattern), *after], start=1):
        for tile in range(3):
            dets += _banner(t, n, res, how="texto 'WON'" if res == WIN else "texto 'LOST'", tile=tile)
        scores.append(ScoreObs(t + 11, pattern[:n].count(WIN), pattern[:n].count(LOSS), "Fortress"))
    return build_rounds(dets, scores, max_rounds=12, lobbies=[times[-1] + 38.0])


def test_the_last_round_that_nobody_played_does_not_count():
    """SR 8/31 Fortress round 12 (o analista: "o round 12 não foi jogado. Jogaram até o 11"): o adversário saiu do jogo na
    preparação, e o jogo deu o round na hora em que a ação começaria, 90,3 s depois do banner do round 11."""
    (m,) = _sr_8_31_fortress()
    assert m.letters == "WWLLLWLWLLL" and m.rounds[-1].score_after == (4, 7)
    (gone,) = m.discarded
    assert gone.round_no == 12 and "round 12 não jogado" in gone.notes[0]


@pytest.mark.parametrize("gap", [98.0, 105.5, 116.0, 250.0])
def test_the_short_last_round_that_was_played_counts(gap):
    """O round jogado mais curto das lives de treino levou 116 s (HKM 10/13 Border round 3); o que o adversário largou já
    na ação, 105,5 s (5F 5/7 Fortress round 8, com o Spiritz morto)."""
    (m,) = _sr_8_31_fortress(gap)
    assert m.letters == "WWLLLWLWLLLW" and not m.discarded


def test_the_round_given_in_the_preparation_counts_when_the_match_went_on():
    """SSG 8/30 Villa round 7: 90,0 s depois do round 6, mas a partida seguiu (no jogo recriado, com o round refeito)."""
    times = [300.0 + 230 * n for n in range(1, 7)] + [300.0 + 230 * 6 + 90.0]
    times += [times[-1] + 400.0 + 230 * n for n in range(2)]
    pattern = "WLWLWLWLW"
    dets = sum((_banner(t + tile, n, res, tile=tile) for n, (t, res) in enumerate(zip(times, pattern), start=1)
                for tile in range(3)), [])
    (m,) = build_rounds(dets, [], max_rounds=12)
    assert m.letters == pattern and not m.discarded


@pytest.mark.parametrize("result", ["W", "L"])
def test_a_false_last_banner_in_the_preparation_does_not_erase_the_round_played_after(result):
    """Um "ROUND 12" lido na hora em que a ação começaria (vídeo assistido, tela errada) e o de verdade quase dois minutos
    depois: o segundo sai como repetido, e tirar o primeiro deixava a partida com 11 rounds. Fica como sempre."""
    times = [300.0 + 230 * n for n in range(11)]
    pattern = "WLWLWLWLWLW"
    banners = [(t, n, res) for n, (t, res) in enumerate(zip(times, pattern), start=1)]
    banners += [(times[-1] + 90.0, 12, "W"), (times[-1] + 200.0, 12, result)]
    dets = sum((_banner(t, n, res, tile=tile) for t, n, res in banners for tile in range(3)), [])
    (m,) = build_rounds(dets, [], max_rounds=12, lobbies=[times[-1] + 260.0])
    assert m.letters == pattern + "W"


# ------------------------------------------------ leitura sem resultado não é o fim do round (CAG 9/28 Villa, round 3)

def _loose(t, round_no, text, conf=0.4, tiles=(12,)):
    """Texto lido no lugar do banner, sem WON/LOST nem motivo (a tela de abertura "ROUND N", uma mensagem do jogo)."""
    return [Detection(t, Reading(round_no, None, conf, text), tile=tile) for tile in tiles]


def _villa(loose=(), pattern="WWLLWLWLWWLL", scores=(), lobbies=(100.0,), tiles=3):
    """Rounds de 256 s com o banner nas mesmas telas (``tiles``) e a tela do round seguinte 11 s depois."""
    dets, seen = list(loose), list(scores)
    for n, res in enumerate(pattern, start=1):
        t = 300.0 + 256 * (n - 1)
        dets += sum((_banner(t, n, res, how="texto 'WON'" if res == WIN else "texto 'LOST'", tile=tile)
                     for tile in range(tiles)), [])
        seen.append(ScoreObs(t + 11, pattern[:n].count(WIN), pattern[:n].count(LOSS), "Villa", kind="intro"))
    return build_rounds(dets, seen, max_rounds=12, lobbies=list(lobbies))


def _ends(match):
    return [ev.t_start for ev in match.rounds]


VILLA_ENDS = [300.0 + 256 * n for n in range(12)]


@pytest.mark.parametrize("n, after, round_no, text", [
    (3, 120.0, None, "1FfinngRoomo"),      # como foi lido no CAG 9/28 Villa: sem número, 136 s antes do banner
    (3, 120.0, 3, "ROUND3"),
    (1, -120.0, 1, "ROUND1"),              # a tela de abertura do round 1
    (12, 70.0, 12, "ROUND12"),             # no último round, o banner de verdade saía como vídeo assistido depois do fim
])
def test_a_reading_without_result_is_not_the_end_of_the_round(n, after, round_no, text):
    from r6rounds.killfeed import reading_windows

    start = VILLA_ENDS[n - 2] if n > 1 else VILLA_ENDS[0]
    clean, = _villa()
    match, = _villa(_loose(start + after, round_no, text, tiles=(12,) if n < 12 else (0, 1)))
    assert match.letters == "WWLLWLWLWWLL" and not match.discarded and not match.remake
    assert _ends(match) == VILLA_ENDS and match.rounds[n - 1].tiles_agree == 3
    # as kills são lidas até o banner, e o round seguinte começa nele
    assert ([(ev.round_no, lo, hi) for ev, lo, hi in reading_windows([match])]
            == [(ev.round_no, lo, hi) for ev, lo, hi in reading_windows([clean])])


@pytest.mark.parametrize("before", [1.0, 4.0])
def test_the_score_read_with_the_banner_does_not_hold_the_loose_reading(before):
    """OL 9/1 Chalet round 7: o placar já com o round contado foi lido 1 s antes do banner dele (o banner foi lido
    atrasado). Não prova que o round acabou na leitura solta de 2 minutos antes."""
    score = ScoreObs(VILLA_ENDS[6] - before, 4, 3, "Villa")
    match, = _villa(_loose(VILLA_ENDS[5] + 120, 7, "ROUND7"), scores=[score])
    assert match.letters == "WWLLWLWLWWLL" and _ends(match) == VILLA_ENDS


def test_two_loose_readings_of_the_same_round():
    """A abertura "ROUND 3" e, depois dela, um texto sem número: nenhuma das duas é um round."""
    loose = _loose(VILLA_ENDS[1] + 110, 3, "ROUND3") + _loose(VILLA_ENDS[1] + 160, None, "1FfinngRoomo", conf=0.3)
    match, = _villa(loose)
    assert match.letters == "WWLLWLWLWWLL" and _ends(match) == VILLA_ENDS


def test_a_loose_reading_without_number_before_the_first_round_of_the_next_map():
    """O mapa anterior parou no round 8, veio o lobby, e a abertura do mapa novo foi lida sem o número: ela não é o
    round 9 do mapa anterior (os dois mapas viravam um só)."""
    first, second = "WLWLWLWW", "LWWLLWWLWWWW"
    t = _end(100.0, first) + 700.0
    dets = _grid_map(first, 100.0) + _grid_map(second, t, tiles=(4, 5, 6)) + _loose(t - 120.0, None, "RUUND", tiles=(5,))
    maps = build_rounds(dets, max_rounds=12, lobbies=[t - 400.0])
    assert letters(maps) == [first, second] and maps[1].rounds[0].t_start == t


def test_the_opening_of_a_second_map_is_not_the_end_of_its_first_round():
    first, second = "WLWLWLWLWLWW", "LWWL"
    dets = _grid_map(first, 100.0)
    t = _end(100.0, first) + 700.0
    dets += _grid_map(second, t, tiles=(4, 5, 6)) + _loose(t - 180.0, 1, "ROUND1", tiles=(5,))
    maps = build_rounds(dets, max_rounds=12, lobbies=[t - 500.0])
    assert letters(maps) == [first, second] and maps[1].rounds[0].t_start == t


def test_the_opening_of_the_recreated_game_is_not_the_end_of_its_round():
    """O jogo recriado conta os rounds de novo: a abertura "ROUND 3" dele (o round 9 do mapa) também não é o fim."""
    clean, = _kafe_half_remake()
    kafe, = _kafe_half_remake(loose=_loose(2440.0, 3, "ROUND3", tiles=(1,)))
    assert kafe.letters == "LWLWLWLW" + "WLWL" and kafe.remake
    assert _ends(kafe) == _ends(clean) and kafe.rounds[8].t_start == 2650


def test_an_unread_banner_with_no_other_after_it_still_ends_the_round():
    """O banner de verdade com o WON/LOST ilegível: não há outro com o resultado, ele fica e o placar dá a letra."""
    pattern = "WWLLWLWLWWLL"
    dets, scores = [], []
    for n, res in enumerate(pattern, start=1):
        t = VILLA_ENDS[n - 1]
        dets += (_loose(t, n, f"ROUND{n}", tiles=(0, 1, 2)) if n in (3, 12)
                 else sum((_banner(t, n, res, tile=tile) for tile in range(3)), []))
        scores += [ScoreObs(t + 11 + k, pattern[:n].count(WIN), pattern[:n].count(LOSS), "Villa") for k in (0, 1)]
    match, = build_rounds(dets, scores, max_rounds=12, lobbies=[100.0])
    assert match.letters == pattern and _ends(match) == VILLA_ENDS


@pytest.mark.parametrize("case", ["placar", "telas", "cor", "nota"])
def test_the_reading_without_result_stays_when_the_other_banner_is_not_better(case):
    """O round acabou no primeiro (o placar de depois dele já apareceu), ou o segundo não vale mais que ele: numa tela
    só, com o resultado pela cor, ou com a nota pior. Fica como sempre."""
    first, later = 812.0, 950.0
    tiles, how, conf = (0, 1, 2), "texto 'LOST'", 0.85
    loose = _loose(first, 3, "ROUND3", tiles=(0,) if case == "cor" else (0, 1, 2))
    if case == "telas":
        tiles = (1,)
    if case == "cor":
        how = "cor do brilho"
    if case == "nota":
        conf = 0.3
    dets = loose + [Detection(later + 0.5 * k, Reading(3, LOSS, conf, "LOST ROUND 3", how=how), tile=tile)
                    for tile in tiles for k in range(3)]
    for n, res, t in ((1, WIN, 300.0), (2, WIN, 556.0), (4, LOSS, 1200.0), (5, WIN, 1456.0)):
        dets += sum((_banner(t, n, res, tile=tile) for tile in range(3)), [])
    scores = [ScoreObs(first + 11, 2, 1, "Villa", kind="intro")] if case == "placar" else []
    scores.append(ScoreObs(1211.0, 2, 2, "Villa", kind="intro"))
    match, = build_rounds(dets, scores, max_rounds=12, lobbies=[100.0])
    assert match.letters == "WWLLW" and match.rounds[2].t_start == first


def test_the_abandoned_round_before_a_remake_is_still_a_remake():
    """Round abandonado sem o WON/LOST lido, lobby, e o mesmo round de novo: partida recriada, como sempre."""
    real = "WLWLWWLWLWWL"
    dets = sum((_banner(30 + (n - 1) * ROUND_S, n, real[n - 1], tile=tile) for n in range(1, 4) for tile in range(3)), [])
    t_fake = 30 + 3 * ROUND_S
    dets += _loose(t_fake, 4, "ROUND4", tiles=(0, 1))
    for n in range(4, 13):
        dets += sum((_banner(t_fake + 600 + (n - 4) * ROUND_S, n, real[n - 1], tile=tile) for tile in range(3)), [])
    match, = build_rounds(dets, max_rounds=12, lobbies=[t_fake + 200])
    assert match.letters == real and match.remake
    (gone,) = match.discarded
    assert gone.t_start == t_fake and "REMAKE" in match.rounds[3].notes[0]


def _event(t, n, result=None, conf=None, tiles=(0,)):
    """Um evento só: leitura sem resultado (``result`` None) ou banner lido pelo texto."""
    if result is None:
        return group_detections(_loose(t, n, "ROUND", tiles=tiles))[0]
    dets = [Detection(t, Reading(n, result, conf or 0.85, f"ROUND {n}", how="texto"), tile=tile) for tile in tiles]
    return group_detections(dets)[0]


def _left(*events, **kw):
    from r6rounds.rounds import drop_unread_ends

    out = drop_unread_ends(list(events), lobbies=kw.pop("lobbies", []), **kw)
    return [(e.t_start, e.round_no) for e in out]


def test_only_the_reading_of_the_same_round_goes_away():
    ev, left = _event, _left
    assert left(ev(100, 2, WIN), ev(200, None), ev(400, 3, LOSS)) == [(100, 2), (400, 3)]
    # o round 3 sem número, e o 4 depois: os dois são rounds
    assert left(ev(100, 2, WIN), ev(200, None), ev(400, 4, LOSS)) == [(100, 2), (200, None), (400, 4)]
    assert left(ev(100, 2, WIN), ev(200, 3), ev(400, 4, LOSS)) == [(100, 2), (200, 3), (400, 4)]
    # outro banner no meio, ou o lobby: fica
    assert left(ev(200, 3), ev(300, 7, WIN), ev(400, 3, LOSS)) == [(200, 3), (300, 7), (400, 3)]
    assert left(ev(200, 3), ev(400, 3, LOSS), lobbies=[300.0]) == [(200, 3), (400, 3)]
    assert left(ev(200, 3), ev(400, 3, LOSS), lobbies=None) == [(200, 3), (400, 3)]
    # depois do round 12 vem o round 1 de outro mapa; duas leituras soltas do mesmo round saem as duas, com número ou não
    assert left(ev(100, 12, WIN), ev(200, None), ev(400, 1, LOSS)) == [(100, 12), (400, 1)]
    assert left(ev(200, 1), ev(300, 1), ev(400, 1, LOSS)) == [(400, 1)]
    assert left(ev(100, 2, WIN), ev(200, 3), ev(300, None), ev(400, 3, LOSS)) == [(100, 2), (400, 3)]
    assert left(ev(100, 2, WIN), ev(200, None), ev(300, 3), ev(400, 3, LOSS)) == [(100, 2), (400, 3)]
    # o fim ilegível do round 3 ("ROUND 3" sem WON/LOST) fica, e o texto sem número do round 4 sai
    assert left(ev(100, 2, WIN), ev(200, 3), ev(300, None), ev(400, 4, LOSS)) == [(100, 2), (200, 3), (400, 4)]
    # o texto sem número antes do round 1: só com o lobby depois do último round (sem ele, o "1" é leitura errada)
    assert left(ev(100, 8, WIN), ev(300, None), ev(400, 1, LOSS), lobbies=[200.0]) == [(100, 8), (400, 1)]
    assert left(ev(100, 8, WIN), ev(300, None), ev(400, 1, LOSS)) == [(100, 8), (300, None), (400, 1)]
    assert left(ev(100, 8, WIN), ev(300, None), ev(400, 1, LOSS), lobbies=None) == [(100, 8), (300, None), (400, 1)]
    assert left(ev(100, 8, WIN), ev(300, None), ev(400, 2, LOSS), lobbies=[200.0]) == [(100, 8), (300, None), (400, 2)]


def test_a_banner_with_the_result_never_goes_away():
    """A regra é só das leituras sem resultado: dois banners WON/LOST do mesmo número ficam (o ``split_maps`` decide),
    mesmo que o segundo tenha a nota maior e venha em mais telas."""
    assert _left(_event(200, 3, WIN, 0.80), _event(400, 3, LOSS, 0.90, (0, 1, 2))) == [(200, 3), (400, 3)]


def test_the_banner_is_worth_more_only_by_the_screens_that_agree():
    """Leitura solta em 2 telas; no banner, 2 telas leram LOST e 1 leu WON (vale mais) ou 1 a 1 (não vale)."""
    from r6rounds.rounds import RoundEvent

    def banner(*results):
        dets = [Detection(400.0, Reading(3, r, 0.85, "ROUND 3", how="texto"), tile=i) for i, r in enumerate(results)]
        ev = group_detections(dets)[0]
        assert isinstance(ev, RoundEvent) and ev.tiles_total == len(results)
        return ev

    loose = _event(200, 3, tiles=(0, 1))
    assert _left(loose, banner(LOSS, LOSS, WIN)) == [(400, 3)]
    assert _left(loose, banner(LOSS, WIN)) == [(200, 3), (400, 3)]


def test_which_score_proves_that_the_round_ended_in_the_reading():
    """Só o placar com o round contado, e lido bem antes do banner."""
    def with_score(t, us, them):
        return _left(_event(100, 2, WIN), _event(200, 3), _event(400, 3, LOSS), scores=[ScoreObs(t, us, them, "Villa")])

    stays, goes = [(100, 2), (200, 3), (400, 3)], [(100, 2), (400, 3)]
    assert with_score(211.0, 2, 1) == stays and with_score(394.0, 2, 1) == stays
    assert with_score(396.0, 2, 1) == goes and with_score(399.0, 2, 1) == goes      # é o do próprio banner
    assert with_score(150.0, 2, 1) == goes and with_score(410.0, 2, 1) == goes      # fora do intervalo
    assert with_score(300.0, 1, 1) == goes and with_score(300.0, 3, 1) == goes      # o de antes, e um lido errado


# --------------------------------------------------------------------------
# Sala recriada na virada de lado, sem o lobby lido no vídeo
# --------------------------------------------------------------------------

def _shopify_12_18_villa(first_half="WLLLWL", opening=(1, 0), new_results="WWWWW", tiles=(0, 1, 2), lobbies=(3338.0, 7127.5),
                         given_banner=False):
    """Shopify 18/12, Villa: ``first_half`` (rounds 1 a 6), o round 7 ganho aos 5388 s e a sala recriada, sem o lobby lido no
    vídeo (o 1º é o do começo do mapa, e o último o do mapa seguinte). O TAB do jogo velho ainda aparece aos 5492 s; a sala
    nova abre já na defesa com ``opening`` (o round dado no lugar do 7; ``given_banner``: com o banner dele lido) aos 5640 s,
    e segue do "ROUND 2" em diante."""
    dets, scores = [], []
    us = them = 0
    for n, (t, res) in enumerate(zip((3898.0, 4169.0, 4405.0, 4666.5, 4905.5, 5169.5, 5388.5), first_half + "W"), start=1):
        us, them = us + (res == WIN), them + (res == LOSS)
        dets += sum((_banner(t, n, res, tile=k) for k in tiles), [])
        scores.append(ScoreObs(t + 1, us, them, "Villa", tile=tiles[0], side="ATK"))
        scores += [ScoreObs(t + 11, us, them, kind="intro", tile=k) for k in tiles]
    scores.append(ScoreObs(5492.0, us, them, "Villa", tile=tiles[0], side="ATK"))
    us, them = opening
    if given_banner:
        dets += sum((_banner(5638.0, 1, WIN if us else LOSS, tile=k) for k in tiles), [])
    scores += [ScoreObs(t, us, them, "Villa", tile=tiles[0], side="DEF") for t in (5640.0, 5671.0, 5759.0)]
    scores += [ScoreObs(5646.0 + i, us, them, kind="intro", tile=k) for i in range(3) for k in tiles]
    for n, (t, res) in enumerate(zip((5970.0, 6213.0, 6495.5, 6772.5, 7032.5), new_results), start=2):
        us, them = us + (res == WIN), them + (res == LOSS)
        dets += sum((_banner(t, n, res, tile=k) for k in tiles), [])
        scores.append(ScoreObs(t + 1.5, us, them, "Villa", tile=tiles[0], side="DEF"))
        scores += [ScoreObs(t + 11, us, them, kind="intro", tile=k) for k in tiles]
    return build_rounds(dets, scores, max_rounds=12, lobbies=None if lobbies is None else list(lobbies))


@pytest.mark.parametrize("tiles", [(0, 1, 2), (0,)])
@pytest.mark.parametrize("first_half", ["WLLLWL", "LWLLWL"])
def test_room_recreated_at_the_side_swap_without_the_lobby_in_the_video(first_half, tiles):
    """Os rounds 2 a 6 da sala nova são os rounds 8 a 12 da partida (até a 0.17.57 eles sumiam calados, e o mapa ficava com 7
    rounds): 3-4 com o round 7 ganho, e a sala abriu em 1-0. O 1-0 dela não diz nada do round 1 da partida, ganho ou não."""
    from r6rounds.inicio_round import round_starts

    (villa,) = _shopify_12_18_villa(first_half, tiles=tiles)
    assert villa.letters == first_half + "W" + "WWWWW" and villa.remake and not villa.discarded
    assert [ev.round_no for ev in villa.rounds] == list(range(1, 13)) and villa.rounds[-1].score_after == (8, 4)
    assert [ev.t_start for ev in villa.rounds[7:]] == [5970.0, 6213.0, 6495.5, 6772.5, 7032.5]
    assert [ev.side for ev in villa.rounds] == ["ATK"] * 6 + ["DEF"] * 6
    note = villa.rounds[7].notes[0]
    assert note.startswith("REMAKE") and "lobby não foi encontrado" in note
    # o começo de cada round: a tela de abertura dele, no jogo velho e na sala nova
    starts = round_starts(villa, 3338.0)
    assert [round(starts[n]) for n in range(2, 13)] == [3908, 4179, 4415, 4676, 4916, 5180, 5645, 5980, 6223, 6506, 6782]


def test_room_recreated_with_the_banner_of_the_given_round():
    """O "WON ROUND 1" da sala nova também foi lido (o round dado no lugar do 7): não é o round 8, e o mapa não vai a 13."""
    (villa,) = _shopify_12_18_villa(given_banner=True)
    assert villa.letters == "WLLLWLW" + "WWWWW" and villa.remake
    assert [ev.t_start for ev in villa.rounds[6:8]] == [5388.5, 5970.0]
    (given,) = villa.discarded
    assert given.t_start == 5638.0 and "round 7 refeito no remake" in given.notes[0]
    # recomeçou do zero e jogou só os 5 que faltavam: rounds 8 a 12, o 1º no lugar do 8
    (villa,) = _shopify_12_18_villa(given_banner=True, new_results="WWWW")
    assert villa.letters == "WLLLWLW" + "W" + "WWWW" and villa.rounds[7].t_start == 5638.0


def test_room_recreated_without_the_lobby_nor_the_right_score_warns_that_the_map_is_incomplete():
    """A sala abriu em 0-1 e o round 7 foi ganho: sem o lobby e sem o placar que fecha com a primeira parte, não dá para dizer
    que os rounds dela são os seguintes. O mapa fica com 7 rounds, como antes, e diz isso."""
    from r6rounds.report import needs_review

    (villa,) = _shopify_12_18_villa(opening=(0, 1))
    assert villa.letters == "WLLLWLW" and not villa.remake
    last = villa.rounds[-1]
    assert needs_review(last) and "o mapa pode estar incompleto" in last.notes[-1]
    assert "2 (W) em 1:39:30" in last.notes[-1] and "6 (W) em 1:57:12" in last.notes[-1]


def test_a_loose_banner_of_an_old_round_after_a_long_break_only_warns():
    """Um "WON ROUND 2" só, muito depois do round 7, não é uma partida recriada: nada entra na conta, e o mapa avisa."""
    (villa,) = _shopify_12_18_villa(new_results="W")
    assert villa.letters == "WLLLWLW" and not villa.remake
    assert "o mapa pode estar incompleto" in villa.rounds[-1].notes[-1]


def test_the_lobby_seen_makes_the_same_half_remake():
    """O mesmo jogo com o lobby lido entre os dois (o caminho de sempre) dá a mesma partida."""
    (seen,) = _shopify_12_18_villa(lobbies=(3338.0, 5560.0, 7127.5))
    (unseen,) = _shopify_12_18_villa()
    assert [(ev.round_no, ev.result, ev.t_start) for ev in seen.rounds] == [
        (ev.round_no, ev.result, ev.t_start) for ev in unseen.rounds]
    assert seen.intro_times == unseen.intro_times and "lobby no vídeo em" in seen.rounds[7].notes[0]
