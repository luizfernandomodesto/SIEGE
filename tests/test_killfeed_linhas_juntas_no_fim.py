"""Duas linhas que entram uma logo depois da outra no fim do round (``killfeed._pushed_reads``, 0.17.60).

A linha nova entra embaixo e empurra a de antes para a fileira de cima, onde o jogo a mostra apagada. Quando as duas entram a meio
segundo uma da outra, a primeira fica um quadro, ou nenhum, embaixo: cada tela a pega numa fileira, os moldes não a leem, e a kill se
perdia. Quem diz que é a mesma linha em todas as telas é a de baixo, que a empurrou.

``data/feed_linhas_juntas_no_fim.json.gz`` tem as linhas de dois rounds de verdade, com as notas da rede, sem nada a mais:
- WC 5/22 Labs round 4 (ganho 18 s depois do nosso plant): "Kason -> Bae94" e, no quadro seguinte, "Bae94 -> Hotancold";
- TL 11/3 Villa round 10 (ganho por eliminação): "Kason -> Nade" e, no quadro seguinte, "SpiriTz -> Jv92"."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from r6rounds import killfeed as KF
from tests.test_killfeed import _decided
from tests.test_killfeed_curta import BANNER, _round
from tests.test_killfeed_tela_pequena import _faint
from tests.test_killfeed_troca_e_resto import _many, _row

DATA = Path(__file__).parent / "data" / "feed_linhas_juntas_no_fim.json.gz"


def _case(name: str) -> list[KF.Line]:
    with gzip.open(DATA, "rt", encoding="utf-8") as fh:
        rows = json.load(fh)[name]
    out = []
    for d in rows:
        ln = KF.Line.from_dict(d)
        if "alt" in d:
            ln.alt, ln.alt_net = KF.Line.from_dict({**d, "obs": d["alt"]}).obs, d["alt_net"]
        ln.net_p, ln.net_all = d.get("net_p"), d.get("net_all")
        out.append(ln)
    return out


def _seen(rk, start: float = 0.0) -> list[tuple]:
    return [(e.t, e.kind, e.who, e.count) for e in rk.events if e.t >= start]


# ---------------------------------------------------------------- os dois rounds de verdade

def test_the_kill_before_our_last_death_counts_after_the_plant():
    """O ícone do round é o do objetivo (houve plant): nenhuma regra que completa a conta do round ganho por eliminação roda."""
    rk = _decided(_case("wc_labs_r4"), [(3, 4698.5, "L"), (4, 4998.5, "W")], cause="objetivo")
    assert rk.kills == {"Atom": 2, "Spiritz": 1, "Kason": 2}
    assert _seen(rk, 4990.0) == [(4998.5, "kill", "Kason", 1), (4999.0, "morte", "Hotancold", 1)]
    assert rk.died == {"Atom", "GMZ", "Hotancold", "Spiritz"}


def test_the_kill_before_our_last_kill_counts():
    """Uma tela vê a linha por 2 quadros e outra lê "GMZ" nos moldes: a kill é do Kason, uma só, e não é a mesma do Spiritz."""
    rk = _decided(_case("tl_villa_r10"), [(9, 5622.5, "W"), (10, 5913.5, "W")])
    assert rk.kills == {"Spiritz": 2, "GMZ": 1, "Kason": 1}
    assert _seen(rk, 5905.0) == [(5908.5, "kill", "GMZ", 1), (5913.5, "kill", "Kason", 1), (5914.0, "kill", "Spiritz", 1)]


# ---------------------------------------------------------------- a linha empurrada

T = 250.0


def _under(tiles, t=T + 0.5, **kw):
    """A linha de baixo, nítida, em cada tela: a morte do Atom."""
    return [_row(k, t, **{"victim": "Atom", **kw}) for k in tiles]


def _pushed(kind="kill", who="Kason", p=0.6, n=11):
    """A mesma linha em 3 telas: a tela 0 a pega um quadro embaixo, as outras duas só em cima, no quadro seguinte."""
    return [_faint(0, t=T, rows=(0, 1), who=who, kind=kind, p=p, n=n)] + [
        _faint(k, t=T + 0.5, rows=(1,), who=who, kind=kind, p=p, n=n) for k in (1, 2)]


def _name(lines_):
    return [(k, w, [ln.tile for ln in x]) for k, w, x in KF._pushed_reads(lines_)]


@pytest.mark.parametrize("kind", ["kill", "morte"])
def test_the_line_pushed_up_is_one_line_in_all_tiles(kind):
    lines_ = _pushed(kind) + _under(range(3))
    assert _name(lines_) == [(kind, "Kason", [0, 1, 2])]
    assert KF._joint_reads(_pushed(kind)) == []                   # sem a de baixo, cada tela a pega numa fileira
    rk = _round(_many() + lines_, result="L")
    assert _seen(rk) == [(T, kind, "Kason", 1), (T + 0.5, "morte", "Atom", 1)]


def test_no_line_below_no_reading():
    """Sem a linha que a empurrou, a de cima pode ser uma velha achada de novo."""
    assert _name(_pushed()) == []
    assert _name(_pushed() + _under(range(3), t=T + 1.5)) == []                          # entrou depois: não a empurrou
    assert _name(_pushed()[1:] + _under(range(3))) == []                                 # só duas telas
    assert _name(_pushed() + [_faint(3, t=T + 0.5, rows=(1,))] + _under(range(3))) == [("kill", "Kason", [0, 1, 2, 3])]


def test_at_least_one_tile_shows_it_entering():
    """Nenhuma tela a viu na fileira de baixo, onde a linha nova entra: pode ser a de antes, achada de novo em todas."""
    lines_ = [_faint(k, t=T + 0.5, rows=(1,)) for k in range(3)] + _under(range(3))
    assert _name(lines_) == []
    assert _round(_many() + lines_, result="L").kills == {}


def test_short_or_spliced_lines_do_not_name_it():
    assert _name(_pushed(n=5) + _under(range(3))) == []                                  # nenhuma inteira
    assert _name(_pushed(n=22) + _under(range(3))) == []                                 # a trilha de duas linhas emendadas
    assert _name(_pushed(p=0.30) + _under(range(3))) == []                               # ninguém na frente de verdade
    odd = _pushed()
    odd[2] = _faint(2, t=T + 0.5, rows=(1,), who="Spiritz")
    assert _name(odd + _under(range(3))) == []                                           # uma tela com outro nome


# ---------------------------------------------------------------- no round

def test_the_line_already_counted_is_not_another():
    """Outras telas leem a linha empurrada, nítida, com o mesmo nome ou com outro: ela já é essa kill."""
    lines_ = _pushed() + _under(range(6))
    for who in ("Kason", "GMZ"):
        other = [_row(k, T, rows=(0, 1), kill=who) for k in (4, 5)]
        assert _round(_many() + lines_ + other, result="L").kills == {who: 1}


def test_the_kill_of_the_line_below_is_not_the_same():
    """A de baixo também é kill nossa, e uma tela a mostra na mesma hora em que outra ainda mostra a de cima embaixo."""
    lines_ = _pushed() + [_row(0, T + 0.5, kill="Spiritz"), _row(1, T + 0.5, kill="Spiritz"), _row(2, T, kill="Spiritz")]
    rk = _round(_many() + lines_, result="L")
    assert rk.kills == {"Kason": 1, "Spiritz": 1}


def test_the_dead_do_not_kill_and_the_round_keeps_five():
    dead = [_row(k, 240.0, victim="Kason") for k in (0, 1)]
    assert _round(_many() + _pushed() + _under(range(3)) + dead, result="L").kills == {}
    five = [_row(k, 200.0 + 8 * i, kill=w) for i, w in enumerate(("Atom", "GMZ", "Atom", "GMZ", "Atom")) for k in (4, 5)]
    assert "Kason" not in _round(_many() + _pushed() + _under(range(3), victim="Spiritz") + five).kills


def test_after_the_round_it_does_not_count():
    """A 2 s do banner o round já acabou (EDGE_S)."""
    late = 2.0 + BANNER - T
    lines_ = [_faint(0, t=T + late, rows=(0, 1))] + [_faint(k, t=T + late + 0.5, rows=(1,)) for k in (1, 2)]
    lines_ += _under(range(3), t=T + late + 0.5)
    assert _name(lines_) == [("kill", "Kason", [0, 1, 2])]
    assert _round(_many() + lines_, result="L").kills == {}
