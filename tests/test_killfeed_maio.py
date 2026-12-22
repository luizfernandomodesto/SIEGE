"""Os kills e as mortes de maio que o feed mostrava e o programa não contava (0.17.49): o round acabado antes do tempo
(``killfeed.EARLY_END_S``), a linha achada de novo (``_first_piece``) e as duas kills numa trilha só (``_outlived``)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from r6rounds import killfeed as KF
from r6rounds.rounds import MatchMap, RoundEvent
from tests.test_killfeed_curta import _four_deaths, _net, _round
from tests.test_killfeed_ultima import BANNER, _background, _four_kills, _line


def _events(since, lines_, result="L", objective=(), before=11, reason="", cause=None):
    prev = RoundEvent(t_start=BANNER - since, t_end=BANNER - since + 3, round_no=before, result="W", how="", confidence=1.0)
    ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=12, result=result, how="", confidence=1.0, cause=cause)
    if reason:
        ev.readings = [SimpleNamespace(t=BANNER, reading=SimpleNamespace(reason_text=reason, team_text=""))]
    KF.decide([MatchMap(1, [prev, ev], name="Bank")], lines_, objective=None if objective is None else list(objective))
    return prev, ev


def _last_round(since, lines_, **kw):
    """Os kills do round 12, acabado ``since`` segundos depois do banner do ``before``."""
    return _events(since, lines_, **kw)[1].kills


def test_a_round_lost_before_the_clock_could_run_out_wiped_the_team():
    """SSG 5/21 Border round 12: 223,5 s depois do banner do round 11, sem plant e sem o placar depois. A 4ª morte vem 2 s
    antes do banner e a 5ª, com ele, ficou fora da leitura."""
    lines_ = _background() + _four_deaths(last=BANNER - 2.0)
    assert "Atom" in _last_round(223.5, lines_).died
    assert "Atom" not in _last_round(258.0, lines_).died                                    # o tempo pode ter acabado
    assert "Atom" not in _last_round(223.5, lines_, objective=[{"t": 280.0, "apoio": 20, "telas": {}}]).died    # teve plant
    assert "Atom" not in _last_round(223.5, lines_, objective=None).died                    # não se sabe se teve plant
    assert "Atom" not in _last_round(223.5, lines_, before=10).died                         # falta o banner do round 11
    assert "Atom" not in _last_round(223.5, lines_, result="W").died
    assert "Atom" not in _last_round(223.5, lines_, reason="FAILED TO PROTECT THE DEFUSER").died
    assert "Atom" not in _last_round(223.5, lines_, cause="objetivo").died
    three = _background() + [ln for ln in _four_deaths(last=BANNER - 2.0) if ln.birth != 200.0]
    assert _last_round(223.5, three).died == {"Hotancold", "Spiritz", "Kason"}               # falta mais de um: na dúvida, não


def _left_last_round(left, *, cause=None, reason=""):
    """O último round perdido, 223,5 s depois do banner anterior, com 4 mortes no feed (falta a do Atom) e quem saiu do jogo."""
    prev = RoundEvent(t_start=BANNER - 223.5, t_end=BANNER - 220.5, round_no=11, result="W", how="", confidence=1.0)
    ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=12, result="L", how="", confidence=1.0, cause=cause)
    if reason:
        ev.readings = [SimpleNamespace(t=BANNER, reading=SimpleNamespace(reason_text=reason, team_text=""))]
    maps = [MatchMap(1, [prev, ev], name="Bank")]
    KF.decide(maps, _background() + _four_deaths(last=BANNER - 2.0), objective=[])
    KF.apply_left(maps, left)
    return ev.kills


def test_the_last_one_alive_who_left_the_last_round_is_not_dead():
    """Regra do analista (22/12): quem estava vivo quando saiu no último round da partida continua vivo. O round acaba
    antes do tempo porque ele foi embora, e a conta das 4 mortes o dava como morto."""
    others = {"GMZ", "Hotancold", "Spiritz", "Kason"}
    for left in ([[BANNER - 20.0, "Atom", 0.7]], [[BANNER - 1.0, "Atom", 0.7]],
                 [[BANNER - 20.0, "Kason", 0.7], [BANNER - 10.0, "Atom", 0.7], [BANNER - 9.0, None, 0.1]]):
        rk = _left_last_round(left)
        assert rk.died == others and rk.wiped == []
    # quem saiu foi outro, do outro time, num round de antes ou depois do banner: a conta vale
    for left in ([], [[BANNER - 20.0, "Kason", 0.7]], [[BANNER - 20.0, None, 0.1]], [[BANNER - 230.0, "Atom", 0.7]],
                 [[BANNER + 3.0, "Atom", 0.7]]):
        assert _left_last_round(left).died == others | {"Atom"}
    # a mira no placar não desmente: o time foi eliminado porque ele não estava mais lá, e o feed não tem a morte dele
    assert _left_last_round([[BANNER - 20.0, "Atom", 0.7]], cause="kills").died == others


def test_a_round_won_before_the_clock_could_run_out_killed_the_five():
    """O último round do mapa ganho, sem o placar depois: acabado antes do tempo e sem plant, os 5 adversários morreram. A
    linha nova depois do banner é a kill que falta (R4) e, sem ela, o round fica com o aviso."""
    base = _background() + _four_kills()
    late = [_line(tile, BANNER + 2.0, kill={"Atom": 0.90}) for tile in range(2)]
    assert _last_round(200.0, base + late, result="W").kills == {"Kason": 4, "Atom": 1}
    assert _last_round(258.0, base + late, result="W").kills == {"Kason": 4}                  # o tempo pode ter acabado
    assert _last_round(200.0, base + late, result="W", objective=[{"t": 280.0, "apoio": 20, "telas": {}}]).kills == {"Kason": 4}

    def doubts(since):
        ev = _events(since, base, result="W")[1]
        return KF.round_doubts(ev)
    assert doubts(200.0) == ["round ganho por eliminação com 4 kills (falta 1)"] and doubts(258.0) == []


def _pieces(first=4, second=6, pos=1, tile=1, gap=0.5, p=0.90, shadow=0.0):
    """Uma linha do feed em dois pedaços na tela: o 1º, sem leitura, entra com o banner, e o 2º é lido como a morte do
    Kason (``shadow``: a sombra do mesmo nome no papel de quem matou)."""
    a = _line(tile, BANNER + 0.5, n=first, pos=pos)
    b = _line(tile, BANNER + 0.5 + (first - 1) * 0.5 + gap, n=second, pos=pos, victim={"Kason": 0.80, "Spiritz": 0.74})
    b.net_all = _net(victim="Kason", p=p)
    b.net_all[KF.NAMES.index("Kason")] += shadow
    return [a, b]


def test_a_line_lost_and_found_again_was_born_with_its_first_piece():
    """SSG 5/21 Kafe round 10, tela 9: a morte do Kason entra com o banner, some 1 quadro e é lida 2,5 s depois dele."""
    base = _background()
    assert _round(base + _pieces()).died == {"Kason"}
    assert _round(base + _pieces(shadow=0.19)).died == {"Kason"}          # o mesmo nome no outro papel é só a sombra dele
    assert _round(base + _pieces()[1:]).died == set()                     # nascida longe do banner: não é deste round
    assert _round(base + _pieces(gap=1.5)).died == set()                  # não é o quadro seguinte
    assert _round(base + _pieces(first=6, second=8)).died == set()        # as duas passam da vida de uma linha
    # uma linha nova entrou embaixo nessa hora: a da fileira de cima é outra, a que ela empurrou
    assert _round(base + _pieces() + [_line(1, BANNER + 2.5, n=11)]).died == set()


def _two_kills(last=250.0 + 7.0, whole=11, tile_b=2, seen=10):
    """Kason mata em 250,0 e em 252,5: a tela 1 segue as duas numa trilha só (até ``last``, vista ``seen`` vezes, com
    quadros tapados), e as telas 2 e 3 leem a 2ª."""
    a = _line(1, 250.0, n=seen, pos=1, kill={"Kason": 0.90})
    step = (last - 250.0) / (len(a.obs) - 1)
    a.obs = [KF.Obs(250.0 + step * i, o.pos, o.names, o.you) for i, o in enumerate(a.obs)]
    a.seen = len(a.obs)
    out = [a]
    for tile in (tile_b, 3):
        b = _line(tile, 252.5, n=whole, kill={"Kason": 0.90})
        out.append(b)
    for ln in out:
        ln.net_all = _net("Kason")
    return out


def test_a_track_that_outlives_a_line_shows_two_kills():
    """SSG 5/21 Kafe round 3: "Kason -> Gity" e, 2,5 s depois, "Kason -> fhited", as duas na mesma trilha da tela 7."""
    base = _background()
    assert _round(base + _two_kills(), result="L").kills == {"Kason": 2}
    assert _round(base + _two_kills(last=255.0), result="L").kills == {"Kason": 1}       # uma vida: a mesma linha
    assert _round(base + _two_kills(last=259.5), result="L").kills == {"Kason": 1}       # não acaba com a outra
    assert _round(base + _two_kills(whole=7), result="L").kills == {"Kason": 1}          # a outra não viveu inteira


@pytest.mark.parametrize("n", [1, 2])
def test_first_piece_returns_the_line_itself_without_an_older_piece(n):
    a = _line(1, 250.0, n=4, pos=n)
    assert KF._first_piece(a, [a, _line(1, 240.0, n=4, pos=n)]) is a


# ------------------------------------------------------------------ revisão da 0.17.49: o que as regras acima não podem fazer

def _last(left, last=BANNER - 2.0, **kw):
    """O último round perdido cedo com 4 mortes no feed e as saídas ``left`` ("X has left the game")."""
    prev, ev = _events(200.0, _background() + _four_deaths(last=last), **kw)
    KF.apply_left([MatchMap(1, [prev, ev], name="Bank")], left)
    return ev.kills


@pytest.mark.parametrize("last", [BANNER, BANNER - 2.0, BANNER - 12.0])
def test_who_left_alive_in_the_last_round_of_the_match_stays_alive(last):
    """Regra do analista (22/12): quem sai conta como morto, menos no último round da partida se estava vivo. O 5º, o Atom,
    sai do jogo e o round acaba na hora: o feed não mostra a morte dele, e o fim do round não o mata."""
    rk = _last([[BANNER - 1.0, "Atom", 0.9]], last=last)
    assert rk.died == {"GMZ", "Hotancold", "Spiritz", "Kason"} and rk.wiped == []
    assert "Atom" in _last([], last=last).died                                      # ninguém saiu: time eliminado
    assert "Atom" in _last([[BANNER + 5.0, "Atom", 0.9]], last=last).died            # saiu depois do fim: já tinha morrido
    assert "Atom" in _last([[BANNER - 1.0, "GMZ", 0.9]], last=last).died             # quem saiu foi um dos mortos
    assert "GMZ" in _last([[BANNER - 1.0, "GMZ", 0.9]], last=last).died              # morreu no feed e depois saiu


def test_the_icon_that_goes_out_when_he_leaves_is_not_a_death_in_the_last_round():
    for gap, dead in ((0.5, False), (8.0, True)):              # apaga com a saída, ou 8 s antes (morreu e saiu)
        prev, ev = _events(300.0, _background() + _four_deaths(last=200.0)[:3])
        rk = ev.kills
        rk.died.add("Atom")
        rk.icon_deaths.append(("Atom", 280.0 - gap))
        KF.apply_left([MatchMap(1, [prev, ev], name="Bank")], [[280.0, "Atom", 0.9]])
        assert ("Atom" in rk.died) is dead and bool(rk.icon_deaths) is dead


def test_a_weak_line_does_not_complete_a_round_that_only_ended_early():
    """5F 5/25 Fortress round 7: os 5 adversários saíram do jogo e o round acabou cedo, sem kill nossa. Sem o ícone do
    placar, acabar cedo não prova que os 5 morreram: a linha lida numa tela só não vira a 5ª kill (CONTA-F)."""
    weak = [_line(3, 250.0, kill={"Atom": 0.70})] + [_line(tile, 250.0) for tile in (0, 1)]
    base = _background() + _four_kills()
    assert _last_round(200.0, base + weak, result="W").kills == {"Kason": 4}
    assert _last_round(200.0, base + weak, result="W", cause="kills").kills == {"Kason": 4, "Atom": 1}
