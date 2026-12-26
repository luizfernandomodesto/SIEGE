"""A linha empurrada (``killfeed._pushed_reads``) não pode tirar a última kill que as outras regras já achavam, nem contar duas
vezes (revisão da 0.17.60)."""

from __future__ import annotations

import pytest

from r6rounds import killfeed as KF
from tests.test_killfeed import _decided
from tests.test_killfeed_curta import BANNER, _round
from tests.test_killfeed_linhas_juntas_no_fim import T, _case, _pushed, _seen, _under
from tests.test_killfeed_tela_pequena import _faint
from tests.test_killfeed_troca_e_resto import _many, _row
from tests.test_killfeed_ultima import _background, _banner_line, _line


def _three():
    return [_row(k, 200.0 + 10 * i, kill=w) for i, w in enumerate(("Atom", "GMZ", "Atom")) for k in range(3)]


def _up():
    """A empurrada, meio segundo antes do banner."""
    return [_faint(0, t=BANNER - 0.5, rows=(0, 1))] + [_faint(k, t=BANNER, rows=(1,)) for k in (1, 2)]


def test_the_last_kill_by_the_banner_vote_still_counts():
    """A de baixo é a última kill, que só o voto do banner lê (ÚLTIMA-F): as duas contam."""
    low = _banner_line()
    for ln in low:
        ln.net_all = (0.03,) * 10
    assert _round(_background() + _three() + low, cause="kills").kills == {"Atom": 3, "GMZ": 1}
    assert _round(_background() + _three() + _up() + low, cause="kills").kills == {"Atom": 3, "GMZ": 1, "Kason": 1}


def test_the_new_line_after_the_banner_still_counts():
    """A última kill nasce 2 s depois do banner (R4), e a de baixo da empurrada não tem nome."""
    lines_ = _background() + _three() + _up() + [_line(k, BANNER) for k in range(3)]
    lines_ += [_line(k, BANNER + 2.0, kill={"Spiritz": 0.90}) for k in range(3)]
    assert _round(lines_, cause="kills").kills == {"Atom": 2, "GMZ": 1, "Spiritz": 1, "Kason": 1}


def test_the_real_round_with_a_weak_last_line():
    """TL 11/3 Villa round 10 com a linha de baixo ("SpiriTz -> Jv92") fraca: a do Spiritz contava, e tem de continuar."""
    lines_, w = _case("tl_villa_r10"), KF.NAMES.index("Spiritz")
    for ln in lines_:
        if ln.obs[0].pos == 0 and ln.birth == 5914.0:
            for a in ("obs", "alt"):
                if getattr(ln, a, None):
                    setattr(ln, a, [KF.Obs(o.t, o.pos, [(v, vo, min(k, 0.55 if i == w else 0.35), ko)
                                                        for i, (v, vo, k, ko) in enumerate(o.names)], (0, False, 0, False))
                                    for o in getattr(ln, a)])
            ln.net_all = ln.net_p = [0.6 if i == w else 0.03 for i in range(10)]
    rk = _decided(lines_, [(9, 5622.5, "W"), (10, 5913.5, "W")])
    assert rk.kills == {"Spiritz": 2, "GMZ": 1, "Kason": 1}


@pytest.mark.parametrize("score", [0.62, 0.66])
def test_a_tile_with_another_name_does_not_fill_the_count(score):
    """Uma das telas da empurrada lida "Hotancold" pelos moldes: a mesma linha não completa a conta (CONTA-F) com outro nome."""
    odd = _line(2, T + 0.5, kill={"Hotancold": score})
    ln = _pushed()[2]
    ln.obs = [KF.Obs(o.t, ln.obs[i].pos, o.names, o.you) for i, o in enumerate(odd.obs)]
    rk = _round(_many() + _three() + _pushed()[:2] + [ln] + _under(range(3)), cause="kills")
    assert rk.kills == {"Atom": 2, "GMZ": 1, "Kason": 1}
    assert _seen(rk, T)[0] == (T, "kill", "Kason", 1)
