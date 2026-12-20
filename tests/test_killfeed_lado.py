"""0.17.44: o lado de cada linha pela cor das caixinhas (``feedcor``, ``Line.side``) deixa a kill da CONTA-F e a morte
extra serem o primeiro duelo; a troca de nome pela leitura com os nicks aprendidos (``killfeed._rename``); o OPD pelo
ícone do dono."""
from __future__ import annotations

from r6rounds import feedcor as FC
from r6rounds import killfeed as KF

NONE = [(0.0, False, 0.0, False)] * len(KF.NAMES)


def _obs(t: float, pos: int = 0, names=None) -> KF.Obs:
    return KF.Obs(t, pos, list(names or NONE), (0.0, "", 0.0, ""))


def _line(tile: int, birth: float, side=None, alt_names=None) -> KF.Line:
    ln = KF.Line(tile, birth, 8, [_obs(birth)])
    ln.side = side
    if alt_names is not None:
        ln.alt = [_obs(birth, names=alt_names) for _ in range(3)]
    return ln


def _ev(t, kind, who, lines=(), **kw) -> KF.FeedEvent:
    return KF.FeedEvent(t, kind, who, 1, len(lines) or 1, order={}, lines=tuple(lines), **kw)


def test_filled_kill_opens_only_with_the_color_of_our_kill():
    """SSG 6/16 pt 2 Border round 11: a linha "Raid.SSG -> Dream.SSG" (as duas caixinhas da mesma cor) lida "GMZ" numa
    tela virava a kill da conta do round 14 s antes da kill do Hotancold; com o lado ~0 ela não é o 1º duelo. Na
    kill da conta com a cor de kill nossa (Shopify 6/4 Border round 10, Kason.100T borrado), ela é."""
    late = _ev(5494.5, "kill", "Hotancold")
    rk = KF.RoundKills(events=[_ev(5480.5, "kill", "GMZ", filled=True, side=0.06), late])
    assert rk.first_event() is late
    filled = _ev(5480.5, "kill", "Kason", filled=True, side=1.1)
    rk = KF.RoundKills(events=[filled, late])
    assert rk.first_event() is filled
    rk = KF.RoundKills(events=[_ev(5480.5, "kill", "Kason", filled=True, side=None), late])
    assert rk.first_event() is late          # sem a cor, como antes


def test_earlier_refused_line_keeps_the_old_opening():
    """SSG 5/21 Kafe round 2: a kill da conta do GMZ sem a cor (mais cedo) ficou de fora; a do Hotancold, depois dela,
    não passa na frente da kill do GMZ que já era o 1º duelo."""
    gmz = _ev(7803.5, "kill", "GMZ")
    rk = KF.RoundKills(events=[_ev(7787.0, "kill", "GMZ", filled=True, side=None),
                                _ev(7798.5, "kill", "Hotancold", filled=True, side=0.9), gmz])
    assert rk.first_event() is gmz


def test_extra_death_opens_with_our_death_color_and_no_other_icon():
    """A morte que só a leitura com os nicks aprendidos deu (``extra``) é o 1º duelo com a cor de morte nossa (FaZe 5/3
    Bank round 3, Spiritz); não com o ícone de outro nosso apagando 1 s antes (SSG 5/4 Bank round 6, prova cega:
    o ícone dava o Kason, a leitura dava "Hotancold")."""
    kill = _ev(874.0, "kill", "Hotancold")
    extra = _ev(870.5, "morte", "Spiritz", late=True, extra=True, side=-1.1)
    rk = KF.RoundKills(events=[extra, kill], icon_seen=[("Spiritz", 870.5)])
    assert rk.first_event() is extra
    rk = KF.RoundKills(events=[extra, kill], icon_seen=[("Kason", 869.5)])
    assert rk.first_event() is kill
    rk = KF.RoundKills(events=[_ev(870.5, "morte", "Spiritz", late=True, extra=True, side=0.9), kill])
    assert rk.first_event() is kill
    rk = KF.RoundKills(events=[_ev(870.5, "morte", "Spiritz", late=True, side=-1.1), kill])
    assert rk.first_event() is kill          # o LATE de sempre continua fora


def test_kill_by_the_physical_line_can_open():
    """A kill que valeu pela linha física noutra tela (``by_line``) entra no 1º duelo desde a 0.17.44."""
    first = _ev(100.0, "kill", "Atom", by_line=True)
    rk = KF.RoundKills(events=[first, _ev(104.0, "morte", "GMZ")])
    assert rk.first_event() is first


def test_event_side_is_the_median_of_the_physical_line_across_tiles():
    """O lado do evento: em cada tela, a linha da mesma posição nascida mais perto (a até LINE_GAP_S); a mediana."""
    feed = [_line(0, 10.0, 1.0), _line(1, 10.5, 0.8), _line(2, 10.0, -0.1), _line(3, 12.0, -1.0), _line(4, 10.0)]
    fe = _ev(10.0, "kill", "Kason", [feed[0]])
    assert KF._event_side(fe, KF._side_index(feed)) == 0.8
    assert KF._event_side(_ev(30.0, "kill", "Kason", [_line(0, 30.0)]), KF._side_index(feed)) is None


def test_color_attach_puts_the_side_on_each_line():
    lines = [_line(0, 1.0), _line(1, 2.0)]
    FC.attach(lines, {"telas": {}, "linhas": {}, "lados": {"1": -0.95}})
    assert lines[0].side is None and lines[1].side == -0.95


def _both(a: str, sa: float, b: str, sb: float) -> list:
    out = list(NONE)
    out[KF.NAMES.index(a)] = (0.0, False, sa, True)
    out[KF.NAMES.index(b)] = (0.0, False, sb, True)
    return out


def test_rename_by_the_learned_nick():
    """A kill lida "Spiritz" pela leitura de sempre e "Kason" pela leitura com o nick aprendido (Kason.SSG), na mesma
    linha: troca para o Kason com a nota dele 0,70 ou mais e 0,08 sobre o Spiritz nas linhas rotuladas."""
    base = _line(4, 6375.0)
    e = _ev(6375.0, "kill", "Spiritz", [base])
    fe = _ev(6375.0, "kill", "Kason", [_line(4, 6375.0, alt_names=_both("Kason", 0.78, "Spiritz", 0.55))])
    rk = KF.RoundKills(kills={"Spiritz": 1}, events=[e])
    assert KF._rename(rk, [(fe, 1, [("kill", "Kason", 6375.0)])])
    assert rk.kills == {"Kason": 1} and rk.events[0].who == "Kason"
    # a passada rotulada também tem o Spiritz nessa hora: são 2 kills
    rk = KF.RoundKills(kills={"Spiritz": 1}, events=[e])
    assert not KF._rename(rk, [(fe, 1, [("kill", "Kason", 6375.0), ("kill", "Spiritz", 6375.0)])])
    # a linha rotulada é outra linha da mesma tela (SSG 5/4 Fortress round 12, prova cega: 2 kills juntas)
    other = _ev(6375.5, "kill", "Kason", [_line(4, 6375.5, alt_names=_both("Kason", 0.78, "Spiritz", 0.55))])
    rk = KF.RoundKills(kills={"Spiritz": 1}, events=[e])
    assert not KF._rename(rk, [(other, 1, [("kill", "Kason", 6375.5)])])
    # folga pequena sobre o nome de antes
    weak = _ev(6375.0, "kill", "Kason", [_line(4, 6375.0, alt_names=_both("Kason", 0.74, "Spiritz", 0.70))])
    rk = KF.RoundKills(kills={"Spiritz": 1}, events=[e])
    assert not KF._rename(rk, [(weak, 1, [("kill", "Kason", 6375.0)])])
    # quem matou já tinha morrido
    rk = KF.RoundKills(kills={"Spiritz": 1}, died={"Kason"}, events=[_ev(6300.0, "morte", "Kason"), e])
    assert not KF._rename(rk, [(fe, 1, [("kill", "Kason", 6375.0)])])


def test_rename_of_a_death_needs_the_learned_nick():
    e = _ev(50.0, "morte", "Atom", [_line(1, 50.0)])
    fe = _ev(50.0, "morte", "Kason", [_line(1, 50.0, alt_names=[(0.8, True, 0.0, False) if w == "Kason" else
                                                                 (0.0, False, 0.0, False) for w in KF.NAMES])])
    rk = KF.RoundKills(died={"Atom"}, events=[e])
    assert not KF._rename(rk, [(fe, 0, [("morte", "Kason", 50.0)])])
    rk = KF.RoundKills(died={"Atom"}, events=[e])
    assert KF._rename(rk, [(fe, 1, [("morte", "Kason", 50.0)])])
    assert rk.died == {"Kason"}
