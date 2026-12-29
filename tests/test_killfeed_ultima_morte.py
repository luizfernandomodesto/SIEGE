"""A última morte do round, nascida com o banner (0.17.63): o último round do mapa não tem placar depois dele, e a única prova de
que os 5 morreram é o motivo do banner, que saía borrado e era ignorado (``killfeed._team_eliminated``). A linha dela, vista em 2
ou 3 quadros numa tela ou noutra, segundos depois, não bastava para contar: com o time eliminado, ela diz a hora
(``_wiped_when``). Tudo com dados inventados."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from r6rounds import killfeed as KF
from r6rounds.rounds import MatchMap, RoundEvent
from tests.test_killfeed_curta import _net
from tests.test_killfeed_troca_e_resto import _many, _row
from tests.test_killfeed_ultima import BANNER

BLURRED = "DUHTEAMHASEEELUNIANE"               # YOUR TEAM HAS BEEN ELIMINATED sobre um fundo branco
DEAD = ("GMZ", "Hotancold", "Spiritz", "Kason")


def _four_dead(last=BANNER - 8.5):
    """4 mortes nítidas em 5 telas, a última 8,5 s antes do banner: nada nelas diz que o 5º morreu."""
    return [_row(k, last - 10.0 * i, victim=w) for i, w in enumerate(DEAD) for k in range(5)]


def _seen(tile, t, who="Atom", n=3, p=0.97, **kw):
    """A linha da morte que só a rede lê, em ``n`` quadros."""
    ln = _row(tile, t, n=n, named=False, **{"net": _net(victim=who, p=p), **kw})
    ln.net_p = ln.net_all
    return ln


def _last_round(lines_, reasons=(BLURRED,), result="L", cause=None, single=False):
    """O último round do mapa: sem ícone no placar (``cause`` None). ``reasons``: o motivo lido em cada tela."""
    ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=12, result=result, how="", confidence=1.0, cause=cause)
    ev.readings = [SimpleNamespace(t=BANNER, reading=SimpleNamespace(reason_text=r, team_text="")) for r in reasons]
    KF.decide([MatchMap(1, [ev], name="Bank")], lines_, single=single)
    return ev.kills


def _of(rk, who="Atom"):
    return [(e.t, e.tiles) for e in rk.events if e.who == who and e.kind == "morte"]


# ---------------------------------------------------------------- o motivo borrado do banner

def test_the_blurred_reason_of_the_last_round_kills_the_fifth():
    """A morte que faltava: o motivo borrado diz que os 5 morreram, e a linha de 3 quadros numa tela, a hora."""
    rk = _last_round(_many() + _four_dead() + [_seen(8, BANNER - 0.5), _seen(1, BANNER + 1.0, n=2)])
    assert rk.died == set(KF.NAMES) and rk.wiped == []
    assert _of(rk) == [(BANNER - 0.5, 1)]
    assert rk.opening == ("Kason", KF.OPD)                    # o 1º duelo é o de antes
    # sem linha nenhuma, a morte conta sem hora, e o texto diz de onde ela veio
    rk = _last_round(_many() + _four_dead())
    assert rk.died == set(KF.NAMES) and rk.wiped == ["Atom"] and _of(rk) == []
    assert "mortes só pelo banner (time eliminado): Atom" in rk.text()


@pytest.mark.parametrize("reasons, cause", [
    ((), None),                                               # nenhum motivo lido
    (("YUAMNSPHHN",), None),                                  # borrado demais
    (("FNLEDTOCSAGMABOME",), None),                           # "FAILED TO DISARM A BOMB": acabou o tempo
    (("FALEOTOPIOECTTHLUEFUSER",), None),                     # eles desativaram
    ((BLURRED, "FAILED TO DISARM A BOMB"), None),             # as telas discordam
    (("ENEMIES ELIMINATED",), None),                          # o motivo da vitória
])
def test_without_the_reason_the_fifth_stays_alive(reasons, cause):
    rk = _last_round(_many() + _four_dead(), reasons, cause=cause)
    assert rk.died == set(DEAD) and rk.wiped == []


def test_the_reason_of_any_screen_counts():
    """O texto mais lido pode ser um pedaço (``RoundEvent.reason_text``: no empate, o primeiro)."""
    assert _last_round(_many() + _four_dead(), ("YOURTE", BLURRED)).died == set(KF.NAMES)


def test_a_won_round_with_the_same_text_kills_nobody():
    assert _last_round(_many() + _four_dead(), result="W").died == set(DEAD)


def test_the_blurred_reason_beats_the_icon_of_the_scoreboard():
    """O motivo do banner do próprio round vale mais que o ícone do placar, como já valia o texto inteiro."""
    from r6rounds.cause import TIME

    rk = _last_round(_many() + _four_dead(), cause=TIME)
    assert rk.died == set(KF.NAMES) and rk.wiped_by == "banner"


# ---------------------------------------------------------------- a linha que diz a hora

@pytest.mark.parametrize("lines_", [
    [_seen(8, BANNER - 0.5, p=0.80)],                         # a rede sem certeza
    [_seen(8, BANNER - 0.5, n=1)],                            # um quadro só
    [_seen(8, BANNER - 0.5, net=_net("GMZ", "Atom"))],        # a rede vê um dos nossos como quem matou
    [_seen(8, BANNER - 33.0), _seen(1, BANNER - 0.5)],        # duas linhas dele longe uma da outra: qual é a morte?
])
def test_the_line_that_does_not_tell_the_time(lines_):
    rk = _last_round(_many() + _four_dead() + lines_)
    assert rk.died == set(KF.NAMES) and rk.wiped == ["Atom"] and _of(rk) == []


def test_who_kills_after_the_line_did_not_die_in_it():
    kill = [_row(k, BANNER - 3.0, kill="Atom") for k in range(5)]
    rk = _last_round(_many() + _four_dead() + kill + [_seen(8, BANNER - 12.5)])
    assert rk.died == set(KF.NAMES) and rk.wiped == ["Atom"] and _of(rk) == []


def test_the_line_of_another_death_misread_in_one_screen_does_not_tell_the_time():
    """Uma tela dá ao Atom, com certeza, a linha que as outras leem como a morte do GMZ: é a mesma linha, e a hora da morte do
    Atom continua sem saber. Com a do GMZ nessa tela também, são duas mortes seguidas, e a hora vale."""
    rk = _last_round(_many() + _four_dead() + [_seen(8, BANNER - 8.0, n=11)])
    assert rk.died == set(KF.NAMES) and rk.wiped == ["Atom"] and _of(rk) == []
    rk = _last_round(_many() + _four_dead() + [_row(8, BANNER - 8.5, rows=(0, 1), victim="GMZ"), _seen(8, BANNER - 8.0, n=11)])
    assert rk.wiped == [] and _of(rk) == [(BANNER - 8.0, 1)]


def test_two_missing_deaths_do_not_take_the_same_line():
    """As mortes do Atom e do Kason faltam: a linha do Atom, em 2 telas, e a mesma lida "Kason" na outra não dão hora ao Kason."""
    rest = [ln for ln in _four_dead() if ln.birth != BANNER - 38.5]                  # (sem a do Kason)
    rk = _last_round(_many() + rest + [_seen(6, BANNER - 0.5), _seen(7, BANNER - 0.5), _seen(8, BANNER - 0.5, who="Kason")])
    assert rk.died == set(KF.NAMES) and _of(rk, "Kason") == []


def test_who_left_alive_in_the_last_round_is_still_alive():
    """Regra do analista (22/12): no último round da partida, quem saiu do jogo vivo continua vivo, também com o motivo borrado."""
    ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=12, result="L", how="", confidence=1.0)
    ev.readings = [SimpleNamespace(t=BANNER, reading=SimpleNamespace(reason_text=BLURRED, team_text=""))]
    maps = [MatchMap(1, [ev], name="Bank")]
    KF.decide(maps, _many() + _four_dead())
    assert ev.kills.wiped == ["Atom"]
    KF.apply_left(maps, [[BANNER - 3.0, "Atom", 0.6]])
    assert ev.kills.died == set(DEAD) and ev.kills.wiped == []


def test_five_kills_in_a_round_lost_by_elimination_are_doubted():
    """O motivo borrado que dá as 5 mortes também diz que 5 kills nossas não cabem no round perdido."""
    kills = [_row(k, BANNER - 100.0 + 8.0 * i, kill=w) for i, w in enumerate(KF.NAMES) for k in range(5)]
    for reasons, doubts in (((BLURRED,), 1), (("FNLEDTOCSAGMABOME",), 0)):
        ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=12, result="L", how="", confidence=1.0)
        ev.readings = [SimpleNamespace(t=BANNER, reading=SimpleNamespace(reason_text=r, team_text="")) for r in reasons]
        KF.decide([MatchMap(1, [ev], name="Bank")], _many() + kills)
        assert sum(ev.kills.kills.values()) == 5 and len(KF.round_doubts(ev)) == doubts


def test_the_same_line_alone_kills_nobody():
    """Sem a prova do fim do round, a linha de 3 quadros de uma tela só continua sem contar."""
    rk = _last_round(_many() + _four_dead() + [_seen(8, BANNER - 0.5)], ())
    assert rk.died == set(DEAD)


def test_the_death_the_end_of_the_round_proves_has_no_alert():
    """"Lida numa tela só: pode não ser kill" não vale para a linha que só diz a hora de uma morte que o time eliminado provou."""
    from tests.test_conferencia_contas import _acha, _feed, _kill, _morte, _rk, _um

    def alerts(**mark):
        rk = _rk(_morte("Atom", 420.0, "0:02", "?"), _kill("GMZ", 400.0),
                 events=[_feed("morte", "Atom", 420.0, tiles=1, **mark), _feed("kill", "GMZ", 400.0, tiles=4)])
        return len(_acha("morte_so_pelos_icones", _um(rk)))

    assert alerts() == 1 and alerts(wiped_only=True) == 0
