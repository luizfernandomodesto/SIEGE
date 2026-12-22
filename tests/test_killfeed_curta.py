"""A última kill curta (ÚLTIMA-C, ``killfeed._short_last``): no fim do mapa o vídeo corta para o placar logo depois do
banner e a kill que fechou o round aparece só ~1 s, em 1 a 3 telas. Conta quando os moldes e a rede (``Line.net_all``)
leem o mesmo nome nosso como quem matou e o adversário como vítima, no round ganho a que falta kill."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from r6rounds import killfeed as KF
from r6rounds.rounds import MatchMap, RoundEvent
from tests.test_killfeed_ultima import BANNER, _background, _four_kills, _line


def _net(kill=None, victim=None, p=0.95):
    """As notas da rede na ordem de ``killfeed.NAMES``: quem matou e, depois, a vítima."""
    out = [0.01] * (2 * len(KF.NAMES))
    if kill:
        out[KF.NAMES.index(kill)] = p
    if victim:
        out[len(KF.NAMES) + KF.NAMES.index(victim)] = p
    return out


def _short(tile, t=BANNER, who="Atom", score=0.95, p=0.95, n=2, pos=0, net=True):
    """A linha curta que os moldes leem abaixo do limiar (0,50) e a leitura da rede (``Line.alt``) dá com ``score``:
    vista só MIN_OBS vezes e numa tela só, ``_net_alone`` a deixa com a leitura de sempre."""
    ln = _line(tile, t, n=n, pos=pos, kill={who: 0.50})
    ln.alt = _line(tile, t, n=n, pos=pos, kill={who: score}).obs
    ln.alt_net = True
    if net:
        ln.net_all = _net(who, p=p)
    return ln


def _round(lines_, result="W", cause=None, reason=""):
    ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=12, result=result, how="", confidence=1.0, cause=cause)
    if reason:
        ev.readings = [SimpleNamespace(t=BANNER, reading=SimpleNamespace(reason_text=reason, team_text=""))]
    KF.decide([MatchMap(1, [ev], name="Bank")], lines_)
    return ev.kills


def test_a_sharp_short_line_with_the_banner_closes_the_round_of_unknown_cause():
    """O último round do mapa (nada diz como acabou) com 4 kills e a linha curta nítida numa tela: é a 5ª kill. Ela
    conta, mas nunca é o primeiro duelo."""
    rk = _round(_background() + _four_kills() + [_short(3)])
    assert rk.kills == {"Kason": 4, "Atom": 1}
    assert [e.who for e in rk.events if e.last] == ["Atom"]
    assert rk.first_event().who == "Kason"


def test_two_tiles_are_enough_without_a_sharp_line():
    rk = _round(_background() + _four_kills() + [_short(1, score=0.70, p=0.85), _short(3, score=0.70, p=0.85)])
    assert rk.kills == {"Kason": 4, "Atom": 1}


@pytest.mark.parametrize("extra", [
    dict(p=0.60),               # a rede não tem certeza
    dict(net=False),            # sem a leitura da rede na tela
    dict(pos=1),                # não é a linha nova (fileira de cima)
    dict(t=BANNER - 3.0),       # longe do banner
])
def test_a_weak_short_line_does_not_count(extra):
    rk = _round(_background() + _four_kills() + [_short(3, **extra)])
    assert not [e for e in rk.events if e.last]


def test_unknown_cause_needs_the_exact_five():
    """Sem saber como o round acabou, a kill curta só entra se fecha as 5: com 3 lidas, não."""
    assert _round(_background() + _four_kills(n=3) + [_short(3)]).kills == {"Kason": 3}
    assert _round(_background() + _four_kills(n=3) + [_short(3)], cause="kills").kills == {"Kason": 3, "Atom": 1}


@pytest.mark.parametrize("kw", [
    dict(result="L"),
    dict(cause="objetivo"),
    dict(reason="ATTACKERS FAILED TO COMPLETE THEIR OBJECTIVE"),
])
def test_only_the_won_round_that_may_have_ended_by_elimination(kw):
    rk = _round(_background() + _four_kills() + [_short(3)], **kw)
    assert not [e for e in rk.events if e.last]


def test_the_dead_do_not_get_the_short_kill():
    dead = [_line(tile, 150.0, victim={"Atom": 0.90}) for tile in range(3)]
    rk = _round(_background() + dead + _four_kills() + [_short(3)])
    assert rk.kills == {"Kason": 4}


def test_a_kill_already_counted_at_the_banner_stops_it():
    normal = [_line(tile, BANNER - 1.0, kill={"GMZ": 0.90}) for tile in range(3)]
    rk = _round(_background() + _four_kills(n=3) + normal + [_short(4)])
    assert rk.kills == {"Kason": 3, "GMZ": 1}


def _upper(tile, t, who="GMZ", pos=1, n=4):
    """A linha que só a rede lê (os moldes ficam abaixo do limiar), já nascida na fileira ``pos``."""
    ln = _line(tile, t, n=n, pos=pos, kill={who: 0.50})
    ln.alt = _line(tile, t, n=n, pos=pos, kill={who: 0.90}).obs
    ln.alt_net = True
    ln.net_p = ln.net_all = _net(who)
    return ln


def _labels(lines_):
    labs = {n: KF.label(ln, None) for n, ln in enumerate(lines_)}
    KF._net_alone(lines_, labs, {})
    return [labs[n][1] for n in range(len(lines_))]


def test_an_upper_line_confirms_the_upper_line_of_another_tile():
    """(0.17.48) A linha que já nasce na 2ª fileira foi achada depois de entrar, em horas diferentes em cada tela: 1 s
    entre as duas não a tira (Shopify 6/4 Border round 1 e Tryout 5/5 Labs round 2, a kill que abre o round)."""
    assert _labels([_upper(2, 100.0), _upper(5, 101.0)])[0] == "GMZ"
    # a linha nova (fileira de baixo) entra em todas as telas quase juntas: a 1 s de distância não é a mesma
    assert _labels([_upper(2, 100.0, pos=0), _upper(5, 101.0, pos=0)]) == [None, None]
    # outro nome, ou a linha que já tinha saído do feed, não confirma
    assert _labels([_upper(2, 100.0), _upper(5, 101.0, who="Kason")]) == [None, None]
    assert _labels([_upper(2, 100.0, n=2), _upper(5, 101.4)]) == [None, None]


def _edge(t, tiles=range(4), who="Kason", pos=0):
    return [_line(tile, t, pos=pos, kill={who: 0.95}) for tile in tiles]


def test_a_new_line_in_many_tiles_just_after_the_window_belongs_to_the_round():
    """(0.17.48) LIQUID 11/3 Lair round 1: a kill do Kason entra no feed com o banner do round perdido, 1,0 s depois da
    1ª tela que mostrou o banner (um quadro fora da janela). Conta, e não é o primeiro duelo."""
    base = _background()
    rk = _round(base + _edge(BANNER + 1.0), result="L")
    assert rk.kills == {"Kason": 1} and rk.events[0].late and rk.first_event() is None
    assert _round(base + _edge(BANNER + 1.0, tiles=range(2)), result="L").kills == {}      # poucas telas
    assert _round(base + _edge(BANNER + 2.5), result="L").kills == {}                      # longe do banner
    assert _round(base + _edge(BANNER + 1.0, pos=1), result="W").kills == {"Kason": 1}      # a velha achada de novo (LATE)
    # a kill dele já contada pouco antes é a mesma linha
    assert _round(base + _edge(BANNER - 3.0) + _edge(BANNER + 1.0), result="L").kills == {"Kason": 1}


def _death(tile, t, who, score, second=None, net=None, p=0.9):
    """A morte de ``who`` lida pelos moldes com ``score`` (e outro nome logo atrás: ``second`` = (nome, nota)) e a rede
    lendo ``net`` com ``p``."""
    names = {who: score}
    if second:
        names[second[0]] = second[1]
    ln = _line(tile, t, victim=names)
    ln.net_all = _net(victim=net or who, p=p)
    return ln


def _victims(lines_):
    labs = {n: KF.label(ln, None) for n, ln in enumerate(lines_)}
    KF._net_other(lines_, labs)
    return [labs[n][0] for n in range(len(lines_))]


def test_the_net_and_another_tile_correct_a_doubtful_name():
    """(0.17.48) Tryout 5/5 Labs round 7: a morte do Kason, lida "Atom" 0,82 com folga 0,04 numa tela, matava os dois."""
    doubt = _death(1, 100.0, "Atom", 0.82, ("Kason", 0.78), net="Kason", p=0.66)
    assert KF.label(doubt, None)[0] == "Atom"
    assert _victims([doubt, _death(2, 100.0, "Kason", 0.95)]) == ["Kason", "Kason"]
    assert _victims([doubt]) == ["Atom"]                                             # sem outra tela, 0,66 não basta
    assert _victims([doubt, _death(2, 102.0, "Kason", 0.95)])[0] == "Atom"           # longe no tempo
    assert _victims([doubt, _death(2, 100.0, "Kason", 0.95), _death(3, 100.0, "Atom", 0.95)])[0] == "Atom"
    sure = _death(1, 100.0, "Atom", 0.82, ("Kason", 0.78), net="Kason", p=0.92)
    assert _victims([sure]) == ["Kason"]
    # com folga nos moldes, fica o nome deles
    assert _victims([_death(1, 100.0, "Atom", 0.95, net="Kason", p=0.92)]) == ["Atom"]
