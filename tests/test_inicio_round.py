"""O começo de cada round (``inicio_round``) e a coluna "Link do round" da planilha.

Os vídeos são inventados: só importa quando cada coisa aparece (banner, tela "ROUND N", revelação dos
bans, lobby). O link tem que cair no começo do round ou um pouco antes, nunca depois."""

import csv
from pathlib import Path

import pytest

from r6rounds import inicio_round, readings
from r6rounds.inicio_round import (
    AFTER_BANNER_S, AFTER_BANNER_START_S, BEFORE_SCREEN_S, LOBBY_S, LONGEST_FIRST_S, LONGEST_ROUND_S, REVEAL_NEW_GAME_S,
    REVEAL_S, SECOND_REVEAL_S, folder_links, map_links, round_starts,
)
from r6rounds.report import (
    SHEET_COLUMNS, SHEET_FILE, SHEET_HEADER, SheetRow, combined_rows, read_sheet, sheet_rows, write_outputs,
)
from r6rounds.reveal import Reveal
from r6rounds.rounds import MatchMap, RoundEvent, ScoreObs
from r6rounds.video import VideoSource

VIDEO = "abcDEF_123-"
LIVES = Path(__file__).parent / "lives_reais"


def _round(n, t, **more):
    """O round ``n`` com o banner em ``t`` (None = banner não achado)."""
    if t is None:
        return RoundEvent(0.0, 0.0, n, "W", "placar", 0.5, placeholder=True, **more)
    return RoundEvent(t, t + 2.0, n, "W", "texto", 0.9, **more)


def _match(banners, *, number=1, name="Villa", screens=(), lobbies=(), reveals=(), zeros=(), **more):
    """Um mapa: os banners na ordem dos rounds, as telas "ROUND N" (N, segundo), os lobbies, as revelações
    (segundo, nosso, deles) e as leituras do placar em 0 a 0."""
    scores = [ScoreObs(t + d, 0, 0, tile=tile, kind="intro") for _, t in screens for d, tile in ((0.0, 0), (0.5, 1))]
    scores += [ScoreObs(t, 0, 0) for t in zeros]
    shown = [Reveal(t + d, d, ours, "def", theirs, "atk") for t, ours, theirs in reveals for d in range(3)]
    return MatchMap(number, [_round(n, t) for n, t in enumerate(banners, start=1)], name,
                    intro_rounds={n for n, _ in screens}, intro_times={n: t + 0.5 for n, t in screens},
                    scores=scores, lobbies=list(lobbies), reveals=shown, **more)


def _source(video_id=VIDEO, title="SR 6/22"):
    return VideoSource(path=Path("v.mp4"), title=title, video_id=video_id, date="2025-06-22")


# --------------------------------------------------------------------------
# Rounds 2 em diante
# --------------------------------------------------------------------------

def test_the_round_starts_one_second_before_its_screen():
    match = _match([300.0, 520.0, 760.0], screens=[(2, 313.0), (3, 533.0)])
    starts = round_starts(match, 0.0)
    # (a primeira leitura da tela, e não a última)
    assert starts[2] == 313.0 - BEFORE_SCREEN_S and starts[3] == 533.0 - BEFORE_SCREEN_S


def test_without_the_screen_the_round_starts_after_the_previous_banner():
    starts = round_starts(_match([300.0, 520.0]), 0.0)
    assert starts[2] == 302.0 + AFTER_BANNER_S


def test_a_late_reading_of_the_same_screen_does_not_move_the_start():
    """A tela do round lida de novo dentro do round (replay, tela atrasada na grade): vale a primeira vez."""
    match = _match([300.0, 560.0], screens=[(2, 313.0)])
    match.scores.append(ScoreObs(333.0, 1, 0, kind="intro"))
    match.intro_times[2] = 333.0
    assert round_starts(match, 0.0)[2] == 313.0 - BEFORE_SCREEN_S


def test_round_without_banner_starts_after_the_previous_one_and_before_the_next():
    match = _match([300.0, None, 900.0])
    starts = round_starts(match, 0.0)
    assert starts[2] == 302.0 + AFTER_BANNER_S
    assert starts[3] == 900.0 - LONGEST_ROUND_S
    # a tela do round seguinte logo depois do banner anterior: o round sem banner não cabe depois dela
    match = _match([300.0, None, 900.0], screens=[(3, 306.0)])
    assert round_starts(match, 0.0) == {1: 0.0, 2: 306.0 - BEFORE_SCREEN_S, 3: 306.0 - BEFORE_SCREEN_S}


def test_the_ban_phase_of_another_round_is_not_the_start():
    """Sem o banner do round 10, a fase de ban vista antes do banner do 11 é a do 10."""
    match = _match([300.0 * n for n in range(1, 10)] + [None, 3250.0], reveals=[(2745.0, "MIR", "ACE")])
    assert round_starts(match, 0.0)[11] == 3250.0 - LONGEST_ROUND_S


def test_the_ban_phase_gives_the_start_of_the_round_after_a_pause():
    """Round 4 com uma pausa longa antes dele e a tela não lida: a revelação diz quando ele começou."""
    match = _match([300.0, 520.0, 740.0, 1600.0], reveals=[(1400.0, "MIR", "ACE")])
    assert round_starts(match, 0.0)[4] == 1400.0 - REVEAL_S


# --------------------------------------------------------------------------
# Round 1
# --------------------------------------------------------------------------

def test_round_1_starts_before_the_first_ban_reveal():
    match = _match([500.0], reveals=[(260.0, "MIR", "ACE"), (283.0, "KAI", "THE")])
    assert round_starts(match, 100.0)[1] == 260.0 - REVEAL_NEW_GAME_S


def test_round_1_with_one_reveal_only_goes_further_back():
    """São duas revelações no round 1: a única vista pode ser a segunda."""
    match = _match([500.0], reveals=[(283.0, "KAI", "THE")])
    assert round_starts(match, 100.0)[1] == 283.0 - REVEAL_NEW_GAME_S - SECOND_REVEAL_S


def test_round_1_ignores_a_reveal_that_never_leaves_the_screen():
    match = _match([500.0], reveals=[(260.0, "MIR", "ACE"), (283.0, "KAI", "THE")])
    match.reveals += [Reveal(110.0 + 5 * i, 7, "SOL", "def", "HIB", "atk") for i in range(70)]
    assert round_starts(match, 100.0)[1] == 260.0 - REVEAL_NEW_GAME_S


def test_round_1_uses_the_bans_of_the_game_that_was_played():
    """Partida aberta, desfeita na fase de ban e criada de novo: o começo é o da segunda, com ou sem o
    lobby visto no meio."""
    both = [(260.0, "MIR", "ACE"), (283.0, "KAI", "THE"), (560.0, "MIR", "IQ"), (583.0, "KAI", "ZOF")]
    for lobbies in ([], [420.0]):
        match = _match([800.0], reveals=both, lobbies=lobbies)
        assert round_starts(match, 100.0)[1] == 560.0 - REVEAL_NEW_GAME_S


def test_round_1_never_starts_before_the_previous_map_nor_the_lobby():
    match = _match([3500.0], reveals=[(3260.0, "MIR", "ACE"), (3283.0, "KAI", "THE")])
    assert round_starts(match, 3250.0)[1] == 3250.0
    # sem os bans: o que um primeiro round dura no máximo, depois do mapa anterior e do último lobby
    match = _match([3500.0])
    assert round_starts(match, 2000.0)[1] == 3500.0 - LONGEST_FIRST_S
    assert round_starts(match, 3300.0)[1] == 3300.0
    assert round_starts(_match([3500.0], lobbies=[2100.0, 3200.0]), 2000.0)[1] == 3200.0


def test_round_1_starts_before_the_first_empty_scoreboard():
    match = _match([3500.0], zeros=[3000.0, 3200.0])
    assert round_starts(match, 2000.0)[1] == 3000.0 - REVEAL_NEW_GAME_S


def test_recording_that_started_with_round_1_running():
    """O primeiro banner logo no começo do vídeo, sem ban nem lobby: o link é o do começo do vídeo."""
    assert round_starts(_match([470.0, 700.0]), 0.0) == {1: 0.0, 2: 472.0 + AFTER_BANNER_S}
    assert round_starts(_match([40.0]), 0.0)[1] == 0.0


def test_rounds_before_the_recording_have_no_start():
    match = _match([None, None, 150.0, 380.0], screens=[(4, 163.0)])
    for ev in match.rounds[:2]:
        ev.before_recording = True
    assert round_starts(match, 0.0) == {3: 0.0, 4: 163.0 - BEFORE_SCREEN_S}


# --------------------------------------------------------------------------
# Remake e mapa repetido
# --------------------------------------------------------------------------

def test_remake_uses_the_screen_of_the_round_that_counted():
    """O round 3 começou, a partida caiu e foi recriada: vale a segunda tela, depois do lobby (mesmo com a
    numeração do jogo novo, que não entra no ``intro_times`` do round)."""
    match = _match([300.0, 520.0, 1100.0], screens=[(2, 313.0), (3, 533.0)], lobbies=[650.0], remake=True)
    match.scores += [ScoreObs(900.0 + d, 0, 0, kind="intro") for d in (0.0, 0.5)]
    assert round_starts(match, 0.0)[3] == 900.0 - BEFORE_SCREEN_S


def test_remake_seen_without_the_lobby_uses_the_last_screen():
    match = _match([300.0, 720.0], screens=[(2, 500.0)], remake=True)
    match.scores += [ScoreObs(313.0, 1, 0, kind="intro")]        # a do round abandonado
    assert round_starts(match, 0.0)[2] == 500.0 - BEFORE_SCREEN_S


def test_remake_that_restarted_from_round_1_is_like_a_new_game():
    """Recriada do zero (o round 3 da planilha é o round 1 do jogo novo, sem a tela "ROUND N")."""
    more = dict(screens=[(2, 313.0), (3, 533.0)], lobbies=[650.0], remake=True)
    match = _match([300.0, 520.0, 1200.0], reveals=[(900.0, "MIR", "ACE"), (922.0, "KAI", "THE")], **more)
    assert round_starts(match, 0.0)[3] == 900.0 - REVEAL_NEW_GAME_S
    assert round_starts(_match([300.0, 520.0, 1200.0], **more), 0.0)[3] == 1200.0 - LONGEST_FIRST_S
    # nunca antes do lobby
    assert round_starts(_match([300.0, 520.0, 900.0], **more), 0.0)[3] == 650.0


@pytest.mark.parametrize("more, start", [
    ({"screens": [(4, 1333.0)]}, 1100.0 - BEFORE_SCREEN_S),                                 # a tela de abertura do refeito
    ({"reveals": [(1105.0, "MIR", "ACE"), (1127.0, "KAI", "THE")]}, 1105.0 - REVEAL_NEW_GAME_S),    # ... ou a fase de ban
    ({}, 1050.0),                                                                           # ... ou, sem elas, o lobby
])
def test_the_round_with_the_kills_of_the_one_played_again_has_its_link_too(more, start):
    """O round 3 acabou na saída dos adversários e foi jogado de novo no jogo recriado, com o mesmo resultado
    (``killfeed._from_redone``): "se o round foi refeito, nada dele conta", e o link é o do refeito, depois do lobby. Os
    outros rounds ficam como estavam. Sem as kills do refeito (o original teve duelo), o link é o do original."""
    from r6rounds.killfeed import RoundKills

    match = _match([300.0, 520.0, 562.0, 1600.0], lobbies=[600.0, 1050.0], remake=True, **more)
    match.scores += [ScoreObs(t, 2, 0, kind="intro") for t in (533.0, *((1100.0, 1101.0) if "screens" in more else ()))]
    match.intro_times[3] = 533.0
    again = _round(1, 1320.0)
    again.redone, match.discarded = 3, [again]
    before = round_starts(match, 0.0)
    assert before[3] == 533.0 - BEFORE_SCREEN_S
    match.rounds[2].kills = RoundKills()
    assert round_starts(match, 0.0) == before
    match.rounds[2].kills = RoundKills(redone=1320.0)
    after = round_starts(match, 0.0)
    assert after[3] == start and [after[n] for n in (1, 2)] == [before[n] for n in (1, 2)]
    assert after[4] == (1333.0 - BEFORE_SCREEN_S if "screens" in more else 1322.0 + AFTER_BANNER_S)
    assert match.rounds[2].t_start == 562.0 and match.discarded == [again]                 # o mapa não muda


def test_links_of_each_map_even_when_the_map_repeats():
    maps = [_match([300.0, 520.0], number=1, name="Villa"),
            _match([1400.0, 1700.0], number=2, name="Bank"),
            _match([2900.0, 3100.0], number=3, name="Villa", screens=[(2, 2913.0)])]
    links = map_links(maps, _source())
    assert list(links) == [(1, 1), (1, 2), (2, 1), (2, 2), (3, 1), (3, 2)]
    link = "https://www.youtube.com/watch?v=" + VIDEO + "&t={}s"
    assert links[1, 1] == link.format(0) and links[1, 2] == link.format(310)
    assert links[2, 1] == link.format(1040) and links[3, 1] == link.format(2540)
    assert links[3, 2] == link.format(2912)
    # o fim do mapa anterior segura o começo do seguinte
    maps[2].rounds[0].t_start = 1900.0
    assert map_links(maps, _source())[3, 1] == link.format(1702)


def test_the_round_played_again_also_ends_the_map():
    """O último round do mapa foi jogado de novo no remake: o mapa seguinte começa depois do banner do refeito, com as kills
    dele valendo ou não. O descartado que não é um refeito (uma live assistida no fim) não conta."""
    maps = [_match([300.0, 520.0], number=1, name="Villa"), _match([1240.0, 1500.0], number=2, name="Bank")]
    again = _round(1, 1000.0)
    maps[0].discarded = [again]
    link = "https://www.youtube.com/watch?v=" + VIDEO + "&t={}s"
    before = map_links(maps, _source())
    assert before[2, 1] == link.format(1240 - int(LONGEST_FIRST_S))
    again.redone = 2
    after = map_links(maps, _source())
    assert after[2, 1] == link.format(1002)
    assert {k: v for k, v in after.items() if k != (2, 1)} == {k: v for k, v in before.items() if k != (2, 1)}


def test_no_link_without_youtube_or_before_the_recording():
    match = _match([None, 150.0])
    match.rounds[0].before_recording = True
    assert map_links([match], _source())[1, 1] == ""
    assert map_links([match], _source())[1, 2].endswith("&t=0s")
    assert set(map_links([match], _source(video_id=None)).values()) == {""}
    assert set(map_links([match], None).values()) == {""}


# --------------------------------------------------------------------------
# O lobby de antes do round 1 e a partida abandonada
# --------------------------------------------------------------------------

def _clock(end, top, read, tiles=(0, 1, 2)):
    """Os trechos (``relogio``) do relógio que chega a 0:00 em ``end``, lido de ``read[0]`` a ``read[1]`` em ``tiles``."""
    return [[tile, read[0], read[1], 9, end, float(top)] for tile in tiles]


def _action(start, until):
    """O relógio da ação que começou em ``start``, lido até ``until``."""
    return _clock(start + 180.0, 179, (start + 1.0, until))


def _labs(clocks=True, rooms=True):
    """C9 2/12 Labs: a partida foi abandonada na ação e refeita, e o lobby do meio só a leitura dos nomes viu."""
    match = _match([381.5, 558.0], screens=[(2, 393.0)], zeros=[23.0, 42.0, 208.0, 210.5, 250.5])
    if clocks:
        match.clocks = (_clock(36.75, 34, (2.0, 36.5)) + _action(36.75, 92.5) + _clock(202.25, 8, (193.5, 202.0))
                        + _clock(251.25, 43, (207.5, 251.0)) + _action(251.25, 381.5) + _clock(410.25, 10, (400.0, 407.5)))
    if rooms:
        match.rooms = [(159.5, 4), (169.5, 1), (169.5, 2), (169.5, 3), (173.5, 0), (173.5, 1), (173.5, 2), (173.5, 3)]
    return match


def test_round_1_played_again_starts_after_the_abandoned_one():
    """O analista: "o round não começa no trecho que voce me mandou, teve remake, ele começa em t=179"."""
    assert round_starts(_labs(clocks=False, rooms=False), 0.0)[1] == 0.0
    starts = round_starts(_labs(), 0.0)
    assert starts == {1: 173.5 - LOBBY_S, 2: 393.0 - BEFORE_SCREEN_S} and 179 - 10 < starts[1] <= 179
    # só o lobby já basta; só com o relógio, ao menos não cai na partida abandonada (a última leitura dela é em 1:32)
    assert round_starts(_labs(clocks=False), 0.0) == starts
    assert round_starts(_labs(rooms=False), 0.0)[1] == 92.5


def test_round_1_starts_when_the_lobby_was_last_seen():
    """DZ 14/12 Villa: a partida refeita, sem fase de ban. O analista: o certo é 4049 (saía 3913). A busca do lobby da varredura só
    diz a primeira vez que ele apareceu."""
    match = _match([4273.0], lobbies=[3254.0, 3758.5])
    assert round_starts(match, 3174.0)[1] == 4273.0 - LONGEST_FIRST_S
    match.clocks = _action(3049.0, 3173.0) + _clock(4063.75, 9, (4054.5, 4062.0), tiles=(2, 3, 4)) + _action(4112.75, 4271.0)
    match.rooms = [(2990.0, 0), (2990.0, 1), (4019.0, 2), (4033.0, 2), (4037.0, 0), (4037.0, 1), (4037.0, 4)]
    assert round_starts(match, 3174.0)[1] == 4037.0 - LOBBY_S and 4049 - 20 < 4037.0 - LOBBY_S <= 4049


def test_screens_out_of_the_video_when_round_1_started():
    """DZ 1/12 Kafe: a grade sai do vídeo com o lobby ainda aberto e só volta no fim da escolha de operador, depois de uma pausa: o
    round 1 (com ban) começou em algum ponto do meio. O link é o do lobby, e nunca uma conta para trás a partir da ação."""
    match = _match([7356.5], lobbies=[6558.5], zeros=[7233.0])
    match.clocks = (_action(6300.0, 6495.0) + _clock(7225.75, 3, (7222.5, 7225.5), tiles=(1, 3))
                    + _clock(7274.75, 44, (7230.5, 7269.5)) + _action(7274.75, 7311.0))
    assert round_starts(match, 6496.5)[1] == 7356.5 - LONGEST_FIRST_S       # (sem o lobby, como sempre foi)
    match.rooms = [(7030.5, 3), (7040.5, 0), (7040.5, 3), (7048.5, 0), (7048.5, 3)]
    assert round_starts(match, 6496.5)[1] == 7048.5 - LOBBY_S
    # o lobby visto muito antes (FearX 11/3 Chalet: as telas saíram logo depois do mapa anterior): vale a estimativa de sempre
    match.rooms = [(6900.0, 0), (6900.0, 1)]
    assert round_starts(match, 6496.5)[1] == 7356.5 - LONGEST_FIRST_S


@pytest.mark.parametrize("back", range(5, 160, 5))
def test_screens_that_come_back_late_never_push_the_link_after_the_start(back):
    """Um round 1 com ban que começou em 3000 (relógios dos bans até 3027 e 3049, da escolha de 3054 a 3069, ação em 3118), com as
    telas de volta ao vídeo ``back`` s depois. Com 9 s de escolha na tela, parecia um round sem ban, que começa 26 s antes do
    fim dela."""
    match = _match([3290.0])
    spans = _clock(3027.5, 19, (3009.0, 3027.0)) + _clock(3049.5, 19, (3031.0, 3049.0)) + _clock(3069.0, 14, (3055.0, 3068.5))
    spans += _clock(3118.0, 44, (3074.0, 3117.5)) + _action(3118.0, 3289.0)
    match.clocks = _action(2500.0, 2650.0)                                  # (as telas estavam no vídeo no mapa de antes)
    for tile, t0, t1, n, end, top in spans:
        if t1 - 3000 >= back + 3:
            t0 = max(t0, 3000.0 + back)
            match.clocks.append([tile, t0, t1, n, end, min(top, float(int(end - t0)))])
    assert round_starts(match, 2700.0)[1] <= 3000.0
    match.rooms = [(2990.0, 1), (2996.0, 0), (2996.0, 1)]
    assert 2996.0 - LOBBY_S <= round_starts(match, 2700.0)[1] <= 3000.0


def test_one_screen_alone_in_the_lobby_does_not_count_in_the_grid():
    """Quem caiu e voltou vê o lobby com o round andando nas outras telas. Na live de uma tela só, a única que há já basta."""
    match = _match([500.0], reveals=[(130.0, "MIR", "ACE"), (152.0, "KAI", "THE")])
    match.rooms = [(90.0, 0), (95.0, 1), (96.0, 2), (240.0, 1)]
    assert round_starts(match, 0.0)[1] == 100.0
    match.reveals = []
    assert round_starts(match, 0.0)[1] == 500.0 - LONGEST_FIRST_S
    match.rounds[0].t_start = 420.0
    assert round_starts(match, 0.0)[1] == 96.0 - LOBBY_S
    match.rooms = [(240.0, 1)]
    assert round_starts(match, 0.0)[1] == 240.0 - LOBBY_S
    match.clocks = _clock(470.0, 179, (291.0, 419.0), tiles=(7,))           # (a mesma tela com outro número)
    assert round_starts(match, 0.0)[1] == 240.0 - LOBBY_S
    match.clocks = _action(290.0, 419.0)                                    # (a grade, com o lobby lido numa tela só)
    assert round_starts(match, 0.0)[1] == 0.0


def test_the_bans_of_the_abandoned_game_do_not_count():
    """As revelações lidas são as da partida que acabou abandonada na ação: vale o que veio depois dela."""
    old = [(40.0, "MIR", "ACE"), (60.0, "KAI", "THE")]
    match = _match([600.0], reveals=old)
    assert round_starts(match, 0.0)[1] == 10.0
    clocks = _action(127.0, 170.0) + _clock(421.0, 9, (412.0, 420.0)) + _clock(470.0, 44, (426.0, 469.0)) + _action(470.0, 599.0)
    match.clocks = clocks
    assert round_starts(match, 0.0)[1] == 600.0 - LONGEST_FIRST_S > 170.0
    match.rooms = [(390.0, 0), (390.0, 1)]
    assert round_starts(match, 0.0)[1] == 390.0 - LOBBY_S
    # só o lobby visto de novo, sem o relógio
    match.clocks = []
    assert round_starts(match, 0.0)[1] == 390.0 - LOBBY_S
    # ... e, com os bans da refeita também lidos, valem eles
    match.reveals += _match([600.0], reveals=[(425.0, "MIR", "IQ"), (447.0, "KAI", "ZOF")]).reveals
    for match.clocks, match.rooms in ((clocks, []), ([], [(390.0, 0), (390.0, 1)])):
        assert round_starts(match, 0.0)[1] == 425.0 - REVEAL_NEW_GAME_S


def test_a_game_abandoned_before_the_action_does_not_count_either():
    """Depois da dronagem, a escolha de operador outra vez: a partida foi refeita, sem nenhuma ação na primeira."""
    match = _match([470.0], reveals=[(40.0, "MIR", "ACE"), (60.0, "KAI", "THE")])
    match.clocks = (_clock(78.0, 14, (64.0, 77.0)) + _clock(127.0, 44, (83.0, 115.0))
                    + _clock(291.0, 9, (282.0, 290.0)) + _clock(340.0, 44, (296.0, 339.0)) + _action(340.0, 469.0))
    assert round_starts(match, 0.0)[1] == 115.0
    # sem a escolha depois dela, a dronagem que parou pode ser só uma pausa
    match.clocks = [s for s in match.clocks if s[4] != 291.0]
    assert round_starts(match, 0.0)[1] == 40.0 - REVEAL_NEW_GAME_S


def test_the_round_of_the_middle_played_again_without_the_lobby():
    """A tela "ROUND 3" e a ação dela são da partida abandonada: a tela que vale é a do jogo refeito."""
    match = _match([300.0, 520.0, 1100.0], screens=[(2, 313.0), (3, 533.0)])
    match.clocks = _action(605.0, 650.0) + _action(980.0, 1099.0)
    assert round_starts(match, 0.0)[3] == 1100.0 - LONGEST_FIRST_S > 650.0
    match.scores += [ScoreObs(900.0 + d, 0, 0, kind="intro") for d in (0.0, 0.5)]
    assert round_starts(match, 0.0) == {1: 0.0, 2: 312.0, 3: 900.0 - BEFORE_SCREEN_S}


@pytest.mark.parametrize("extra", [
    _action(280.0, 340.0) + [[tile, 400.0, 499.0, 9, 520.0, 118.0] for tile in (0, 1, 2)],     # uma pausa de 60 s na ação
    _action(367.0, 499.0) + _clock(330.0, 175, (155.0, 260.0), tiles=(5,)),                    # uma tela com outra partida
    _action(367.0, 499.0) + _clock(380.0, 175, (205.0, 372.0), tiles=(5, 6)),                  # ... e duas, ao mesmo tempo
    _action(150.0, 200.0),                                                                    # a ação que valeu não foi lida
    [],
])
def test_the_clock_and_the_lobby_never_change_a_start_that_was_seen(extra):
    """A tela "ROUND N" e a fase de ban continuam valendo: só a partida abandonada de verdade tira uma delas."""
    bans = [(260.0, "MIR", "ACE"), (283.0, "KAI", "THE")]
    match = _match([500.0, 720.0], reveals=bans, screens=[(2, 513.0)])
    before = round_starts(match, 100.0)
    match.clocks = _action(30.0, 98.0) + extra + _clock(530.0, 10, (520.0, 529.0)) + _action(580.0, 719.0)
    match.rooms = [(215.0, 0), (233.0, 1), (233.0, 2)]                      # (o lobby some até 3 s depois do começo)
    assert round_starts(match, 100.0) == before == {1: 260.0 - REVEAL_NEW_GAME_S, 2: 513.0 - BEFORE_SCREEN_S}


def test_recording_that_started_with_round_1_running_with_the_clock():
    """Sem partida abandonada nem lobby, o link continua no começo do vídeo."""
    match = _match([399.0])
    match.clocks = _clock(169.0, 9, (160.0, 168.0)) + _action(218.0, 398.0)
    assert round_starts(match, 0.0)[1] == 0.0


def test_the_round_after_one_without_the_banner_starts_after_its_action():
    """O banner do round 7 não foi achado, e o começo do 8 era estimado dentro dele: vale depois da ação do 7, que continua com o
    começo dele."""
    match = _match([300.0, None, 877.0], screens=[(2, 313.0)])
    assert round_starts(match, 0.0) == {1: 0.0, 2: 312.0, 3: 877.0 - LONGEST_ROUND_S}
    match.clocks = _action(421.0, 599.0) + _action(746.0, 875.0)
    assert round_starts(match, 0.0) == {1: 0.0, 2: 312.0, 3: 599.0}


# --------------------------------------------------------------------------
# A coluna da planilha
# --------------------------------------------------------------------------

def test_the_link_comes_after_the_bomb_in_the_sheet(tmp_path):
    # (depois dele, só os personagens da 0.17.53 e o "Em dúvida" da 0.17.62)
    assert SHEET_HEADER[-9:-6] == ("Conferir kills", "Bomb", "Link do round")
    assert SheetRow._fields[-3] == "link" and SheetRow._field_defaults["link"] == ""
    maps = [_match([300.0, 520.0], screens=[(2, 313.0)]), _match([1400.0], number=2, name="Bank")]
    expected = [f"https://www.youtube.com/watch?v={VIDEO}&t={t}s" for t in (0, 312, 1040)]
    assert [r.link for r in sheet_rows(maps, _source())] == expected
    out = write_outputs(_source(), maps, tmp_path / "res" / f"SR_6_22_{VIDEO}")
    assert [r.link for r in read_sheet(out / SHEET_FILE)] == expected
    assert [r.link for r in combined_rows(tmp_path / "res")] == expected


def test_a_sheet_without_the_column_still_reads(tmp_path, monkeypatch):
    """Planilha feita por uma versão de antes: as mesmas linhas, com o link vazio."""
    from r6rounds import report

    maps = [_match([300.0, 520.0])]
    old = tuple(c for c in SHEET_COLUMNS if c[1] != "link")
    monkeypatch.setattr(report, "SHEET_COLUMNS", old)
    monkeypatch.setattr(report, "SHEET_HEADER", tuple(title for title, _, _ in old))
    report.write_sheet(maps, tmp_path / SHEET_FILE, _source())
    monkeypatch.undo()
    rows = read_sheet(tmp_path / SHEET_FILE)
    assert [(r.round, r.map, r.result, r.link) for r in rows] == [(1, "Villa", "W", ""), (2, "Villa", "W", "")]


# --------------------------------------------------------------------------
# Pastas de versões antigas
# --------------------------------------------------------------------------

def _folder(tmp_path, maps, name=f"SR_6_22_{VIDEO}"):
    return write_outputs(_source(), maps, tmp_path / name)


def _seconds(links):
    return {key: int(link.split("&t=")[1][:-1]) for key, link in links.items()}


def test_folder_links_from_the_rounds_csv(tmp_path):
    maps = [_match([300.0, 520.0, None, 1000.0]),
            _match([1800.0, 2000.0], number=2, name="Nighthaven Labs"),
            _match([2100.0], number=3, name=None)]
    folder = _folder(tmp_path, maps)
    (folder / SHEET_FILE).unlink()
    assert _seconds(folder_links(folder)) == {
        ("Villa", 1): 0, ("Villa", 2): 300 + AFTER_BANNER_START_S, ("Villa", 3): 520 + AFTER_BANNER_START_S,
        ("Villa", 4): 1000 - LONGEST_ROUND_S,
        ("Labs", 1): 1800 - LONGEST_FIRST_S, ("Labs", 2): 1800 + AFTER_BANNER_START_S,
        ("Mapa 3", 1): 2000}                    # nunca antes do fim do mapa anterior
    assert all(f"watch?v={VIDEO}&t=" in link for link in folder_links(folder).values())


def test_folder_links_leave_out_what_is_not_in_the_video(tmp_path):
    maps = [_match([None, 150.0, 400.0])]
    maps[0].rounds[0].before_recording = True
    maps[0].rounds[0].notes.append("a gravação começou depois do início da partida")
    maps[0].discarded = [_round(3, 390.0)]
    assert _seconds(folder_links(_folder(tmp_path, maps))) == {
        ("Villa", 2): 0, ("Villa", 3): 150 + AFTER_BANNER_START_S}


def test_folder_links_of_an_old_version_that_did_not_know_the_recording_started_late(tmp_path, monkeypatch):
    """CAG 12/4 "STATS 2" (0.17.32): o vídeo começa no fim do round 5, e os rounds 1 a 4 saíam com o link em 0:00."""
    import r6rounds.inicio_round as module

    folder = _folder(tmp_path, [_match([None, None, 168.0, 441.0])])
    seen = _match([None, None, 168.0, 441.0])
    seen.rounds[0].before_recording = seen.rounds[1].before_recording = True
    monkeypatch.setattr(readings, "replay", lambda _: [seen])
    monkeypatch.setattr(readings, "load", lambda _: {})
    (folder / readings.FILE).write_bytes(b"x")
    got = _seconds(module.folder_links(folder))
    assert set(got) == {("Villa", 3), ("Villa", 4)} and got["Villa", 3] == 0


def test_folder_links_after_a_remake_wait_for_the_lobby(tmp_path):
    maps = [_match([300.0, 520.0, 1200.0], remake=True)]
    maps[0].rounds[2].notes.append("REMAKE: a partida foi recriada aqui (lobby no vídeo em 0:16:40)")
    assert _seconds(folder_links(_folder(tmp_path, maps)))["Villa", 3] == 1000


def test_folder_links_skip_the_map_that_repeats(tmp_path):
    """Pelo nome não dá para saber de qual das duas partidas é o round."""
    maps = [_match([300.0]), _match([1400.0], number=2, name="Bank"), _match([2900.0], number=3)]
    assert set(folder_links(_folder(tmp_path, maps))) == {("Bank", 1)}


def test_folder_links_without_youtube_or_without_files(tmp_path):
    folder = write_outputs(_source(video_id=None), [_match([300.0])], tmp_path / "uma_gravacao_do_computador")
    assert folder_links(folder) == {}
    (tmp_path / f"vazia_{VIDEO}").mkdir()
    assert folder_links(tmp_path / f"vazia_{VIDEO}") == {}


def test_folder_links_survive_broken_readings(tmp_path):
    folder = _folder(tmp_path, [_match([300.0, 520.0])])
    before = folder_links(folder)
    (folder / readings.FILE).write_bytes(b"isto nao e um gzip")
    assert folder_links(folder) == before and len(before) == 2


# --------------------------------------------------------------------------
# Leituras de lives de verdade
# --------------------------------------------------------------------------

@pytest.mark.parametrize("case", ["faze_11_4", "jj_12_11", "cag_12_4_stats"])
def test_real_readings_give_every_round_a_start_in_order(case, tmp_path):
    """Todo round do vídeo tem começo, na ordem, antes do banner dele e na tela "ROUND N" quando ela foi lida;
    e a pasta antiga (com as leituras gravadas) dá os mesmos links."""
    import gzip
    import json

    path = LIVES / f"{case}.json.gz"
    data = json.loads(gzip.decompress(path.read_bytes()))
    data["kills"] = None
    maps = readings.replay(data)
    last, banner, seen = 0.0, 0.0, 0
    for match, starts in inicio_round._all_starts(maps):
        assert set(starts) == {n for n, ev in enumerate(match.rounds, start=1) if not ev.before_recording}
        for n, start in starts.items():
            ev = match.rounds[n - 1]
            assert start >= last, (match.name, n)
            assert ev.placeholder or start < ev.t_start - 60, (match.name, n)
            screens = [o.t for o in match.scores
                       if o.kind == "intro" and banner < o.t <= match.intro_times.get(n, -1.0)]
            if screens and not match.remake:
                assert start == min(screens) - BEFORE_SCREEN_S, (match.name, n)
                seen += 1
            last, banner = start, banner if ev.placeholder else ev.t_end
    assert seen >= 9        # (a conta de cima foi mesmo feita)
    folder = tmp_path / f"live_{VIDEO}"
    write_outputs(_source(), maps, folder)
    (folder / readings.FILE).write_bytes(path.read_bytes())
    from r6rounds.report import sheet_map_name

    names = {m.number: sheet_map_name(m.name) for m in maps}
    assert folder_links(folder) == {(names[number], n): link
                                    for (number, n), link in map_links(maps, _source()).items() if link}


def test_the_old_folder_uses_the_clock_and_the_lobby_without_the_kills(tmp_path, monkeypatch):
    """``folder_links`` refaz as leituras sem os kills, que são demorados, mas com o relógio e o lobby: o mesmo link da análise."""
    import gzip
    import json

    data = json.loads(gzip.decompress((LIVES / "faze_11_4.json.gz").read_bytes()))
    data["kills"] = None
    plain = {(m.number, n): s for m, starts in inicio_round._all_starts(readings.replay(data)) for n, s in starts.items()}
    second, third = readings.replay(data)[1:3]
    banner, other = second.rounds[0].t_start, third.rounds[0].t_start
    spans = _action(banner - 330.0, banner - 260.0) + _action(banner - 100.0, banner - 1.0)
    data["kills"] = {"relogio": spans, "linhas": [], "bomba": None}
    data["lobby_nomes"] = {"formato": 1, "mapas": [{"mapa": 2, "telas": []}, {"mapa": 3, "telas": [
        {"t": other - 170.0, "tela": tile, "w": 626, "deles": "left", "linhas": []} for tile in (0, 1)]}]}
    maps = readings.replay(data)
    assert all(m.clocks == spans and m.rooms == [(other - 170.0, 0), (other - 170.0, 1)] for m in maps)
    starts = {(m.number, n): s for m, found in inicio_round._all_starts(maps) for n, s in found.items()}
    assert starts == {**plain, (second.number, 1): banner - 260.0, (third.number, 1): other - 170.0 - LOBBY_S} != plain
    folder = tmp_path / f"live_{VIDEO}"
    write_outputs(_source(), maps, folder)
    (folder / readings.FILE).write_bytes(gzip.compress(json.dumps(data).encode()))
    links = {k: v for k, v in map_links(maps, _source()).items() if v}
    whole, seen = readings.replay, []
    monkeypatch.setattr(readings, "replay", lambda d: seen.append(d["kills"]) or whole(d))
    assert sorted(folder_links(folder).values()) == sorted(links.values()) and seen == [None]


def test_the_links_change_no_result():
    """Os campos novos do mapa são só informação: guardados na montagem, sem mudar a decisão."""
    import gzip
    import json

    data = json.loads(gzip.decompress((LIVES / "faze_11_4.json.gz").read_bytes()))
    data["kills"] = None
    maps = readings.replay(data)
    before = [(m.name, m.letters, [ev.t_start for ev in m.rounds]) for m in maps]
    map_links(maps, _source())
    assert [(m.name, m.letters, [ev.t_start for ev in m.rounds]) for m in maps] == before
    assert all(m.lobbies == [float(t) for t in data.get("lobbies") or []] for m in maps)


def test_the_csv_of_the_folder_has_the_columns_used_here(tmp_path):
    folder = _folder(tmp_path, [_match([300.0])])
    with open(folder / "rounds.csv", newline="", encoding="utf-8-sig") as fh:
        row = next(csv.DictReader(fh, delimiter=";"))
    assert {"mapa", "nome_mapa", "round", "segundos", "link", "observacoes"} <= set(row)


# --------------------------------------------------------------------------
# 0.17.67: a grade que ainda não estava no vídeo, e o round depois de um sem banner
# --------------------------------------------------------------------------

def _seen(maps, presence, clocks=()):
    inicio_round.set_seen(maps, {"kills": {"presenca": presence, "relogio": list(clocks)}})
    return maps[0]


def test_the_link_of_round_1_waits_for_the_grid():
    """4 lives de treino: a gravação começa na área de trabalho, e as telas dos jogadores só entram segundos depois."""
    grid = [[0, 0.0, 28.0], *([tile, 29.5, 900.0] for tile in range(1, 6))]
    assert round_starts(_seen([_match([230.0, 480.0])], grid), 0.0)[1] == 29.5
    # a tela aberta grande, com o jogo nela (o relógio ou o placar lidos): o link é o do começo do vídeo
    clock = [[0, 5.0, 20.0, 5, 30.0, 25.0]]
    assert round_starts(_seen([_match([230.0, 480.0])], grid, clock), 0.0)[1] == 0.0
    assert round_starts(_seen([_match([230.0, 480.0], zeros=[12.0])], grid), 0.0)[1] == 0.0
    # sem saber quando cada tela foi lida, na live de uma tela só, ou com a grade só depois do banner: nada muda
    for presence in (None, [], [[0, 3.0, 900.0]], [[0, 0.0, 240.0], [1, 240.5, 900.0], [2, 240.5, 900.0]]):
        assert round_starts(_seen([_match([230.0, 480.0])], presence), 0.0)[1] == 0.0
    # a tela que trocou de número não é outra tela, e o começo achado depois da grade não muda
    assert _seen([_match([230.0])], [[0, 0.0, 9.0], [1, 9.5, 40.0], [2, 40.5, 90.0], [3, 60.0, 90.0]]).grid_from == 60.0
    late = _seen([_match([500.0], reveals=[(200.0, "MIR", "ACE"), (222.0, "KAI", "THE")])], grid)
    assert round_starts(late, 0.0)[1] == 200.0 - REVEAL_NEW_GAME_S


def test_the_round_after_one_without_banner_starts_after_its_last_play():
    """O banner do round 2 não foi visto (quem gravava abriu outra janela). O relógio dele parou no plant, e as últimas kills vieram
    depois: o link do round 3 abria antes delas, no round errado."""
    from types import SimpleNamespace

    def starts(*plays):
        match = _match([300.0, None, 866.0], screens=[(2, 311.0)])
        match.rounds[1].kills = SimpleNamespace(moments=[SimpleNamespace(t=t) for t in plays])
        clocks = [[tile, 410.0, 588.0, 40, 590.0, 179.0] for tile in (1, 2)]
        clocks += [[tile, 735.0, 864.0, 40, 914.0, 179.0] for tile in (1, 2)]
        return round_starts(_seen([match], [[1, 0.0, 900.0], [2, 0.0, 900.0]], clocks), 0.0)

    assert starts()[3] == 588.0 and starts(500.0, 586.0, None)[3] == 588.0
    assert starts(586.0, 595.0, 598.5)[3] == 598.5 + AFTER_BANNER_S
