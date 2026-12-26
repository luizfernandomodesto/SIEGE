"""A própria live aberta no navegador no meio do mapa: o banner de um round do vídeo assistido (``rounds.drop_ahead_of_the_count``)
e o round 1 cujo banner ficou atrás do navegador (``killfeed._first_hole``)."""
import copy
import gzip
import json
from pathlib import Path

import pytest

from r6rounds import killfeed as KF
from r6rounds import readings
from r6rounds.banner import LOSS, WIN
from r6rounds.rounds import MatchMap, RoundEvent, ScoreObs, build_rounds, drop_ahead_of_the_count, group_detections
from test_killfeed_curta import _background, _line
from test_rounds import ROUND_S, _banner, _scores, _video, letters

CASES = Path(__file__).parent / "lives_reais"
CLUB, CHALET = "WWLLWLWLWLWL", "LWLLWLWWLWLL"
START = 30.0 + 12 * ROUND_S + 400.0                 # o round 1 do 2º mapa (``_video``)
LOBBY = [START - ROUND_S - 60.0]


def _watched(t, n=12, result=LOSS, us=6, them=6, tiles=5):
    """O fim do mapa anterior no vídeo assistido: o banner nas telas da grade dele, e o placar logo depois."""
    dets = sum((_banner(t + 0.5 * k, n, result, how="texto 'LOST'", tile=60 + k) for k in range(tiles)), [])
    return dets, [ScoreObs(t + 6.0, us, them, "Clubhouse", tile=60)]


def _live(t, *more, **kw):
    dets, scores = _watched(t, **kw)
    for a, b in more:
        dets, scores = dets + a, scores + b
    second = _scores(CHALET, t0=START, map_name="Chalet")
    return build_rounds(_video(CLUB, CHALET, tiles=(0, 1, 2)) + dets, _scores(CLUB, map_name="Clubhouse") + second + scores,
                        max_rounds=12, lobbies=LOBBY)


@pytest.mark.parametrize("after", [1, 2, 4, 7, 9])
@pytest.mark.parametrize("delay", [27.0, 100.0, ROUND_S - 20.0])
def test_the_round_12_of_the_watched_map_is_not_the_round_12_of_this_one(after, delay):
    """TL 11/1 Chalet: 27 s depois do round 4, a live aberta no YouTube mostrou o "LOST ROUND 12" do Clubhouse em 5 telas. Ele
    ficava com o lugar do round 12 de verdade, e o kill feed desse round não era lido."""
    maps = _live(START + (after - 1) * ROUND_S + delay)
    assert letters(maps) == [CLUB, CHALET] and [m.name for m in maps] == ["Clubhouse", "Chalet"]
    assert maps[1].rounds[-1].t_start == pytest.approx(START + 11 * ROUND_S)
    assert [ev.t_start for ev in maps[1].rounds] == sorted(ev.t_start for ev in maps[1].rounds)
    *_, (_, lo, hi) = KF.round_windows(maps)            # a janela do feed do round 12 acabava antes de começar
    assert lo < START + 11 * ROUND_S - 60.0 < hi

@pytest.mark.parametrize("delay", [27.0, 60.0, 130.0])
@pytest.mark.parametrize("what", ["a live no navegador", "replay numa tela só", "campeonato"])
def test_what_was_only_watched_does_not_cut_the_next_round(what, delay):
    """O banner ignorado ficava com os descartados, e o descartado era o fim do round de antes: a janela do kill feed do round
    seguinte começava depois dele, com a ação já andando (o mesmo banner do TL 130 s depois do round 4: o 5 perdia 3 das 5
    kills, 3 das 4 mortes e o primeiro duelo, sem aviso)."""
    t = START + 3 * ROUND_S + delay
    kw = {"a live no navegador": {}, "replay numa tela só": {"tiles": 1}, "campeonato": {"tiles": 1}}[what]
    dets, scores = _watched(t, **kw)
    if what == "campeonato":
        for d in dets:
            d.reading.main_text = "ATTACKERS WON ROUND 12"
    second = _scores(CHALET, t0=START, map_name="Chalet")
    maps = build_rounds(_video(CLUB, CHALET, tiles=(0, 1, 2)) + dets, _scores(CLUB, map_name="Clubhouse") + second + scores,
                        max_rounds=12, lobbies=LOBBY)
    chalet = maps[1]
    assert chalet.letters == CHALET and [ev.t_start for ev in chalet.discarded] == [t]
    lo = next(lo for ev, lo, _ in KF.round_windows(maps) if ev is chalet.rounds[4])
    assert lo == chalet.rounds[3].t_end


def _tl_11_1():
    return json.loads(gzip.open(CASES / "tl_11_1_navegador.json.gz", "rt", encoding="utf-8").read())


def test_real_live_tl_11_1_chalet_round_12():
    chalet = readings.replay(_tl_11_1())[1]
    assert chalet.name == "Chalet" and [ev.round_no for ev in chalet.rounds] == list(range(1, 13))
    assert 6300 < chalet.rounds[-1].t_start < 6320 and chalet.discarded[0].t_start == 4562.0


def test_the_scoreboards_of_the_watched_map_do_not_vote():
    """No mesmo jogo, os rounds 11 e 12 do Chalet assistidos no meio do Kafe, com os placares deles (6-5 e 6-6): o round 11 do
    Kafe virava derrota."""
    data = _tl_11_1()
    truth = [(m.name, m.letters) for m in readings.replay(copy.deepcopy(data))]
    chalet = readings.replay(copy.deepcopy(data))[1].rounds[-2:]
    for ev, t in zip(chalet, (7856.5, 7901.5)):
        for key, end in (("banners", 0.1), ("placares", 20.0)):
            data[key] += [{**x, "t": x["t"] - ev.t_start + t, "tile": x["tile"] + 1000} for x in data[key]
                          if x["tile"] < 1000 and ev.t_start - 0.1 <= x["t"] <= ev.t_end + end]
            data[key].sort(key=lambda x: x["t"])
    assert [(m.name, m.letters) for m in readings.replay(data)] == truth


def test_two_rounds_of_the_watched_map():
    t = START + 3 * ROUND_S + 60.0
    maps = _live(t, _watched(t + 45.0, n=12), n=11, result=WIN, us=6, them=5)
    assert letters(maps) == [CLUB, CHALET]
    assert [ev.round_no for ev in maps[1].discarded] == [11, 12]
    assert "a live aberta no navegador" in maps[1].discarded[0].notes[0]


def _events(*numbered):
    return group_detections(sum((_banner(t, n, WIN, tile=k) for t, n in numbered for k in range(3)), []))


@pytest.mark.parametrize("name, banners, lobbies, gone", [
    ("a contagem segue do 5", [(200, 4), (300, 12), (420, 5), (640, 6)], [], [12]),
    ("a contagem segue do adiantado", [(200, 4), (420, 7), (640, 5), (860, 8), (1080, 9)], [], []),
    ("lobby no meio", [(200, 4), (300, 12), (900, 5), (1100, 6)], [600.0], []),
    ("sem saber dos lobbies", [(200, 4), (300, 12), (420, 5), (640, 6)], None, []),
    ("três seguidos já não são um vídeo olhado de passagem", [(200, 4), (270, 10), (340, 11), (410, 12), (520, 5), (740, 6)], [], []),
    ("o round de verdade lido com outro número", [(200, 4), (420, 6), (640, 7), (860, 8)], [], []),
    ("o banner depois do 5 não foi lido", [(200, 4), (300, 12), (420, 5), (860, 7)], [], [12]),
    # (o round de verdade é o adiantado: o assistido é o vizinho)
    ("o começo da partida em outra aba", [(420, 3), (520, 1), (640, 4), (740, 2), (860, 5), (1080, 6)], [], []),
    ("o replay do round que não foi lido", [(200, 4), (640, 6), (680, 5), (860, 7)], [], []),
    ("o fim da partida, e o replay do 11 que não foi lido", [(200, 9), (420, 10), (860, 12), (890, 11)], [], []),
    ("a partida recriada, sem o lobby", [(4186, 1), (5555, 6), (5816, 7), (6112, 2), (6330, 3), (6752, 5)], [], []),
    ("o 7 lido como 17, e o replay dele", [(200, 5), (420, 6), (640, 17), (680, 7)], [], []),
])
def test_only_the_banner_the_count_denies_goes(name, banners, lobbies, gone):
    ignored = []
    left = drop_ahead_of_the_count(_events(*banners), lobbies, ignored)
    assert [ev.round_no for ev in ignored] == gone
    assert [ev.round_no for ev in left] == [n for _, n in banners if n not in gone]


def test_the_opening_of_a_round_is_not_a_banner_of_the_count():
    """A tela "ROUND 7" lida sem W/L antes do round 7, que saiu como 17: o de verdade não sai."""
    events = _events((200, 5), (420, 6), (640, 17), (860, 8))
    opening = group_detections(_banner(480, 7, "?", tile=0))
    ignored = []
    left = drop_ahead_of_the_count(events + opening, [], ignored)
    assert not ignored and [ev.round_no for ev in left] == [5, 6, 7, 17, 8]


# --- o banner do round 1 atrás do navegador ---


def _match(intro=None, lobby=20.0):
    first = RoundEvent(t_start=700.0, t_end=700.0, round_no=1, result="L", how="", confidence=0.5)
    first.placeholder = True
    second = RoundEvent(t_start=700.0, t_end=703.0, round_no=2, result="L", how="", confidence=1.0)
    third = RoundEvent(t_start=950.0, t_end=953.0, round_no=3, result="W", how="", confidence=1.0)
    match = MatchMap(1, [first, second, third], name="Border", intro_times={2: intro} if intro else {})
    match.lobbies = [lobby]
    return match


def _two_rounds():
    out = [_line(tile, 400.0, kill={"Kason": 0.90}) for tile in range(3)]
    out += [_line(tile, 430.0, victim={"GMZ": 0.90}) for tile in range(3)]
    out += [_line(tile, 575.0, kill={"GMZ": 0.90}) for tile in range(3)]
    return out + [_line(tile, 610.0, victim={"Kason": 0.90}) for tile in range(3)]


SEEN = [[tile, 0.0, 1000.0] for tile in range(3)]
COVERED = [[tile, a, b] for tile in range(3) for a, b in ((0.0, 440.0), (470.0, 1000.0))]
PROFILES = {tile: 0 for tile in range(3)}


@pytest.mark.parametrize("intro, presence, sure", [
    (480.0, SEEN, True),                 # a tela do round 2 abrindo, e as telas à vista o tempo todo
    (480.0, COVERED, False),             # a última kill pode ter ficado atrás do navegador
    (None, SEEN, False),                 # nem a abertura: as linhas do replay do fim entrariam na conta
    (None, COVERED, False),
])
def test_the_second_round_is_read_even_when_the_end_of_the_first_was_covered(intro, presence, sure):
    """Weibo 10/31 Border: o navegador na frente tapou o banner do round 1, e os rounds 1 e 2 inteiros ficavam sem leitura."""
    match = _match(intro)
    KF.decide([match], _background() + _two_rounds(), presence=presence, profiles=PROFILES)
    one, two, _ = (ev.kills for ev in match.rounds)
    assert two.kills == {"GMZ": 1} and two.died == {"Kason"} and two.first_event().who == "GMZ" and not two.not_read
    assert one.kills == {"Kason": 1} and one.died == {"GMZ"} and one.first_event().who == "Kason"
    assert one.not_read is one.end_unseen is (not sure)
    said = " ".join(KF.round_doubts(match.rounds[0]))
    assert ("o fim deste round não apareceu no vídeo" in said and "Kason 1" in said) is (not sure)
    assert match.rounds[0].placeholder and match.rounds[0].t_start == 700.0


@pytest.mark.parametrize("back, opening", [(300.0, ("Kason", "OPK")), (396.0, None)])
def test_the_first_line_when_the_screens_come_back_may_not_be_the_first_duel(back, opening):
    """O navegador na frente também antes da primeira linha do round 1: ela já podia estar lá, e o duelo de abertura ter sido
    outro. Se as telas voltaram bem antes, o duelo é o dela."""
    presence = [[tile, a, b] for tile in range(3) for a, b in ((0.0, 280.0), (back, 440.0), (470.0, 1000.0))]
    match = _match(480.0)
    KF.decide([match], _background() + _two_rounds(), presence=presence, profiles=PROFILES)
    one = match.rounds[0].kills
    assert one.end_unseen and one.not_read and one.opening == opening


@pytest.mark.parametrize("gap, sure", [((481.0, 530.0), True), ((481.0, 560.0), False), ((590.0, 597.0), False), (None, False)])
def test_the_second_round_is_only_read_with_its_whole_action_on_the_screens(gap, sure):
    """O navegador continuou na frente depois do round 1: só na escolha de operador (até 60 s da abertura) não esconde kill do 2;
    na ação esconde, e as kills dele são "?", com as que apareceram no aviso. A tela única não diz quando estava à vista."""
    spans = ((0.0, 440.0), (470.0, gap[0]), (gap[1], 1000.0)) if gap else ()
    match = _match(480.0)
    KF.decide([match], _background() + _two_rounds(), presence=[[tile, a, b] for tile in range(3) for a, b in spans] or None,
              profiles=PROFILES)
    one, two, three = (ev.kills for ev in match.rounds)
    assert one.not_read and two.not_read is two.part_unseen is (not sure) and not three.not_read
    assert two.kills == {"GMZ": 1} and two.opening == (("Gomez", "OPK") if sure else None)
    assert ("pode faltar também uma parte da ação deste" in " ".join(KF.round_doubts(match.rounds[1]))) is (not sure)


def test_the_first_round_is_read_from_the_video():
    match = _match()
    assert [(a.round_no, b.round_no, lo, hi) for a, b, lo, hi in KF._holes([match])] == [(1, 2, 20.0, 701.0)]
    assert (match.rounds[1], 20.0, 701.0) in KF.reading_windows([match])


@pytest.mark.parametrize("case", ["antes da gravação", "a gravação começou no meio dele", "round 2 sem banner", "descartado no meio",
                                  "sem espaço para dois rounds"])
def test_the_first_round_that_can_not_be_split_stays_unread(case):
    match = _match(lobby=600.0 if case == "sem espaço para dois rounds" else 20.0)
    if case == "antes da gravação":
        match.rounds[0].before_recording = True
    elif case == "a gravação começou no meio dele":
        match.lobbies = []
    elif case == "round 2 sem banner":
        match.rounds[1].placeholder = True
    elif case == "descartado no meio":
        match.discarded = [RoundEvent(t_start=300.0, t_end=303.0, round_no=1, result="W", how="", confidence=1.0)]
    assert KF._holes([match]) == []


def test_the_stretch_starts_after_the_map_before():
    before = MatchMap(1, [RoundEvent(t_start=100.0, t_end=103.0, round_no=12, result="W", how="", confidence=1.0)], name="Lair")
    (hole,) = KF._holes([before, _match(lobby=20.0)])
    assert hole[2:] == (104.0, 701.0)
