"""O link do round 1 com a partida pausada nos bans ou na escolha de operador (``inicio_round``, desde a 0.17.60).

Os tempos são os das lives de treino, vistos nos quadros da caixa-preta."""

import pytest

from r6rounds.inicio_round import BAN_CLOCK_S, REVEAL_NEW_GAME_S, round_starts
from r6rounds.reveal import Reveal
from r6rounds.rounds import MatchMap, RoundEvent


def _match(banner, reveals=(), clocks=(), lobbies=(), rooms=()):
    shown = [Reveal(t + d, d, ours, "def", theirs, "atk") for t, ours, theirs in reveals for d in range(3)]
    match = MatchMap(1, [RoundEvent(banner, banner + 2.0, 1, "W", "texto", 0.9)], "Fortress", scores=[], lobbies=list(lobbies),
                     reveals=shown)
    match.clocks = [[tile, t0, t1, 5, end, float(top)] for end, top, t0, t1, tiles in clocks for tile in tiles]
    match.rooms = list(rooms)
    return match


GRID = (2, 3, 4, 5, 7)


@pytest.mark.parametrize("live, start", [
    # WC 22/5 Fortress: o relógio do 1º ban parou em 0:01 de 7235 a 7283 (saía 7257, no meio dos bans; a partida abre em 7210)
    (dict(banner=7502.0, reveals=[(7287.0, "CLA", "DEI"), (7311.0, "MIR", "GRIM")], lobbies=[7021.0], rooms=[(7208.0, 1), (7208.0, 3)],
          clocks=[(7235.25, 10, 7225.0, 7234.0, GRID), (7304.75, 14, 7290.5, 7303.0, GRID), (7328.75, 14, 7314.5, 7327.0, GRID),
                  (7378.75, 41, 7337.5, 7378.5, GRID), (7558.75, 179, 7379.5, 7500.5, GRID)]), 7210.0),
    # FaZe 3/5 Chalet: parado em 0:01 por 50 s (saía 3142)
    (dict(banner=3351.5, reveals=[(3172.0, "MIR", "ACE"), (3192.0, "KAI", "THE")], rooms=[(3089.5, 1), (3089.5, 3)],
          clocks=[(3117.75, 12, 3106.0, 3115.0, GRID), (3189.75, 14, 3175.0, 3188.0, GRID), (3214.75, 19, 3195.5, 3213.0, GRID),
                  (3264.25, 44, 3220.0, 3263.0, GRID), (3444.25, 179, 3265.0, 3350.0, GRID)]), 3093.0),
    # Tryout 5/5 Border: parado em 0:10, e o mesmo relógio continua 40 s depois (saía 18623,5)
    (dict(banner=18915.5, reveals=[(18653.5, "MIR", "ACE"), (18673.5, "KAI", "THE")], rooms=[(18583.5, 1), (18583.5, 3)],
          clocks=[(18612.25, 13, 18599.0, 18601.5, GRID), (18651.25, 10, 18641.0, 18650.0, GRID),
                  (18671.25, 14, 18657.5, 18670.0, GRID), (18813.25, 40, 18772.5, 18812.0, GRID)]), 18590.0),
])
def test_a_pause_in_the_ban_phase_does_not_push_the_link_into_the_bans(live, start):
    assert start - 8.0 <= round_starts(_match(**live), 0.0)[1] <= start


def test_without_a_pause_the_reveal_still_gives_the_start():
    """A revelação 2 a 3 s depois do relógio (as outras partidas do treino): o link de sempre."""
    bans = [(260.0, "MIR", "ACE"), (283.0, "KAI", "THE")]
    for gap in (2.0, 3.0, 4.0):
        match = _match(500.0, bans, [(260.0 - gap, 14, 243.0, 256.0, GRID), (281.0, 14, 264.0, 280.0, GRID)])
        assert round_starts(match, 100.0)[1] == 260.0 - REVEAL_NEW_GAME_S


def test_the_clock_of_the_bans_needs_two_tiles_of_the_grid_and_the_same_game():
    bans = [(260.0, "MIR", "ACE"), (283.0, "KAI", "THE")]
    after = [(281.0, 14, 264.0, 280.0, GRID)]
    for before in ([(215.0, 14, 200.0, 214.0, (9,))],                            # uma tela só (outra partida)
                   [(150.0, 14, 135.0, 149.0, GRID)],                            # longe demais: os bans de outra partida
                   [(215.0, 44, 171.0, 214.0, GRID)],                            # uma dronagem
                   [(281.0, 14, 264.0, 280.0, GRID)]):                           # o 2º ban, depois da revelação
        assert round_starts(_match(500.0, bans, before + after), 100.0)[1] == 260.0 - REVEAL_NEW_GAME_S
    # e nunca antes do lobby da partida refeita
    match = _match(500.0, bans, [(215.0, 14, 200.0, 214.0, GRID)] + after, lobbies=[195.0])
    assert round_starts(match, 100.0)[1] == 195.0
    # na live de uma tela só, a única que há já basta
    match = _match(500.0, bans, [(215.0, 14, 200.0, 214.0, (7,)), (281.0, 14, 264.0, 280.0, (7,))])
    assert round_starts(match, 100.0)[1] == 215.0 - BAN_CLOCK_S


def test_the_operator_pick_of_30_seconds_is_not_the_drone_phase():
    """Tryout 5/5 Fortress: a escolha de 30 s parou numa pausa de 2 min e meio e continuou de 0:11; a partida abre em 3596,5 e o link
    saía em 3673, na pausa, como se ela tivesse sido refeita."""
    match = _match(3962.0, [(3628.5, "MIR", "ACE"), (3656.0, "KAI", "THE")], [
        (3626.25, 16, 3609.5, 3623.5, GRID), (3651.25, 19, 3632.0, 3650.5, GRID), (3688.75, 29, 3659.5, 3673.0, GRID),
        (3837.75, 11, 3826.0, 3835.0, GRID), (3887.75, 44, 3843.0, 3886.0, GRID), (4067.75, 179, 3888.0, 3960.0, GRID)],
        lobbies=[3492.5], rooms=[(3588.0, 1), (3588.0, 3)])
    assert round_starts(match, 3334.5)[1] == 3628.5 - REVEAL_NEW_GAME_S


def test_a_pause_in_the_drone_phase_is_not_another_game():
    """A dronagem que parou em 0:12 e voltou dali: a ação vem depois dela, e não outra dronagem."""
    bans = [(260.0, "MIR", "ACE"), (283.0, "KAI", "THE")]
    paused = [(350.0, 44, 306.0, 338.0, GRID), (412.0, 12, 400.0, 411.0, GRID), (592.0, 179, 413.0, 499.0, GRID)]
    assert round_starts(_match(500.0, bans, paused), 100.0)[1] == 260.0 - REVEAL_NEW_GAME_S
