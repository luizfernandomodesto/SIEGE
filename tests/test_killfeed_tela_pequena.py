"""A mesma linha do feed lida pela rede de todas as telas juntas (``killfeed._net_joint``).

Com a lista de canais do Discord aberta, as telas da grade ficam com 504 px: nenhuma lê o nome com certeza, os moldes dão o
nome errado e a rede das telas, junta, dá o certo (CAG 11/4 Villa rounds 9 e 10, conferidos nos recortes e, no primeiro duelo,
na planilha). As linhas de ``data/feed_tela_pequena.json.gz`` são as dessa live, com a segunda leitura (as notas da rede)."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from r6rounds import killfeed as KF
from tests.test_killfeed import _decided
from tests.test_killfeed_curta import _round
from tests.test_killfeed_troca_e_resto import _many, _row

DATA = Path(__file__).parent / "data" / "feed_tela_pequena.json.gz"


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


def _seen(rk) -> list[tuple]:
    return [(e.t, e.kind, e.who, e.count) for e in rk.events]


# ---------------------------------------------------------------- os rounds de verdade

def test_the_second_kill_no_tile_reads_alone_counts():
    """Villa round 9 (ganho por eliminação): "Kason.100T -> REC.SCARZ" e, 6 s depois, "Kason.100T -> ShuReap.CAG" em 3 telas.
    Na 2ª a rede dá 0,54, 0,94 e 0,23 para o Kason, e os moldes da 3ª tela, "Spiritz": só contava a 1ª (4 kills no round)."""
    rk = _decided(_case("villa_r9"), [(8, 4980.0, "L"), (9, 5183.5, "W")])
    assert rk.kills == {"Hotancold": 2, "Spiritz": 1, "Kason": 2}
    assert [e.t for e in rk.events if e.who == "Kason"] == [5152.0, 5157.5]
    assert rk.died == set() and rk.opening == ("Hotancold", "OPK")


def test_the_kill_goes_to_who_all_tiles_read_and_his_death_counts():
    """Villa round 10 (ganho por eliminação): "Kason.100T -> DDMan.CAG" e, 2 s depois, "Nina.SCARZ -> Kason.100T". A kill
    completava a conta como a 4ª do Spiritz (o nome dos moldes de uma tela), a morte não contava, e o OPK saía do Atom."""
    rk = _decided(_case("villa_r10"), [(9, 5183.5, "W"), (10, 5438.5, "W")])
    assert rk.kills == {"Kason": 1, "Atom": 1, "Spiritz": 3}
    assert rk.died == {"Kason", "Atom"} and rk.opening == ("Kason", "OPK")
    assert _seen(rk)[:3] == [(5384.5, "kill", "Kason", 1), (5386.5, "morte", "Kason", 1), (5391.0, "kill", "Atom", 1)]


# ---------------------------------------------------------------- o nome das telas juntas

def _faint(tile, t=250.0, who="Kason", kind="kill", p=0.6, n=11, rows=(0,), rest=0.0):
    """Uma linha borrada: a rede dá ``p`` para ``who`` e ``rest`` para "outro" no mesmo papel, e o resto dividido pelos outros
    nossos; no outro papel, o adversário. Os moldes não leem nada."""
    k = [(1 - p - rest) / 4] * 5
    k[KF.NAMES.index(who)] = p
    o = [0.02] * 5
    return _row(tile, t, n=n, rows=rows, net=tuple(k + o if kind == "kill" else o + k))


def _name(lines_):
    return [(k, w) for k, w, _ in KF._joint_reads(lines_)]


@pytest.mark.parametrize("kind", ["kill", "morte"])
def test_three_faint_tiles_name_the_line_together(kind):
    lines_ = [_faint(k, kind=kind) for k in range(3)]
    assert _name(lines_) == [(kind, "Kason")]
    assert _name(lines_[:2]) == []                                                       # duas telas não bastam
    assert _name(lines_[:2] + [_faint(2, who="Atom", kind=kind)]) == []                  # uma tela com outro nome
    assert _name([_faint(k, kind=kind, p=0.44) for k in range(3)]) == []                 # ninguém na frente de verdade
    assert _name([_faint(0, kind=kind, p=0.9), _faint(1, kind=kind, p=0.9),
                  _faint(2, kind=kind, p=0.08)]) == []                                   # uma tela quase não vê o nome
    assert _name([_faint(k, kind=kind, rest=0.10) for k in range(3)]) == []              # pode ser um nick deles parecido


def test_the_other_end_of_the_line_is_theirs():
    """Com um nome nosso também na outra ponta, é fogo amigo ou duas linhas lidas juntas."""
    lines_ = [_faint(k) for k in range(3)]
    for ln in lines_:
        ln.net_all = ln.net_all[:5] + (0.02, 0.30, 0.02, 0.02, 0.02)
    assert _name(lines_) == []


def test_two_of_our_names_close_together_have_no_name():
    """A rede dividida entre dois nossos (0,55 e 0,40, o resto quase nada) não diz qual é."""
    lines_ = [_faint(k) for k in range(3)]
    for ln in lines_:
        ln.net_all = (0.01, 0.01, 0.01, 0.40, 0.55) + ln.net_all[5:]
    assert _name(lines_) == []


def test_the_tiles_must_show_the_same_row_at_the_same_time():
    two = [_faint(0), _faint(1)]
    assert _name(two + [_faint(2, t=250.5)]) == [("kill", "Kason")]
    assert _name(two + [_faint(2, t=251.0)]) == []
    assert _name(two + [_faint(2, rows=(1,))]) == []                                     # nasceu em cima: pode ser a velha
    assert _name([_faint(k, rows=(1,)) for k in range(3)]) == []
    # nasceram na mesma hora, mas a 3ª tela logo sobe: é a linha de cima
    assert _name(two + [_faint(2, rows=(0, 1))]) == []
    # duas telas com a linha pela metade: pode ser a velha achada de novo
    assert _name([_faint(0), _faint(1, n=5), _faint(2, n=5)]) == []
    assert _name([_faint(0), _faint(1), _faint(2, n=5)]) == [("kill", "Kason")]


# ---------------------------------------------------------------- as guardas no round

def _joint(lines_, **kw):
    return _round(_many() + lines_, **{"result": "L", **kw})


def test_the_joint_line_counts_in_the_round():
    rk = _joint([_faint(k) for k in range(3)])
    assert rk.kills == {"Kason": 1} and rk.opening == ("Kason", "OPK")
    rk = _joint([_faint(k, kind="morte") for k in range(3)])
    assert rk.kills == {} and rk.died == {"Kason"} and rk.opening == ("Kason", "OPD")


def test_a_line_already_counted_is_not_another():
    """A mesma linha lida nítida em outra tela já é a kill (ou de outro jogador): a leitura junta não mexe nela."""
    faint = [_faint(k) for k in range(3)]
    assert _joint(faint + [_row(k, 250.0, kill="Kason") for k in (4, 5)]).kills == {"Kason": 1}
    assert _joint(faint + [_row(k, 250.0, kill="GMZ") for k in (4, 5)]).kills == {"GMZ": 1}
    # as telas que a leram a perderam logo (3 quadros): não entram na conta das telas, mas a linha já é do GMZ
    assert _joint(faint + [_row(k, 250.0, n=3, kill="GMZ") for k in (4, 5)]).kills == {"GMZ": 1}


def test_the_lines_of_a_counted_event_are_not_another():
    """As próprias telas já leram a linha pelos moldes, nítida, com outro nome: a leitura junta não põe mais uma kill."""
    lines_ = [_row(k, 250.0, kill="GMZ", net=_faint(k).net_all) for k in range(3)]
    assert _name(lines_) == [("kill", "Kason")]
    assert _joint(lines_).kills == {"GMZ": 1}


@pytest.mark.parametrize("gap, tile, kills", [
    (6.0, 0, 2),        # a tela 0 mostra as duas inteiras, uma depois da outra: são duas kills
    (6.0, 4, 1),        # nenhuma tela mostra as duas: pode ser a mesma, vista mais tarde
    (3.0, 0, 1),        # a tela 0 ainda mostrava a outra: a de baixo pode ser ela
    (8.0, 4, 2),        # longe demais para ser a mesma
    (-6.0, 0, 2),       # a contada é a de depois
    (-6.0, 4, 1),
])
def test_two_kills_close_to_each_other_need_a_tile_with_both(gap, tile, kills):
    first = [_row(k, 250.0 - gap, kill="Kason") for k in (tile, 5)]
    assert _joint([_faint(k) for k in range(3)] + first).kills == {"Kason": kills}


def test_the_dead_do_not_kill_and_nobody_dies_twice():
    dead = [_row(k, 240.0, victim="Kason") for k in (4, 5)]
    assert _joint([_faint(k) for k in range(3)] + dead).kills == {}
    late = [_row(k, 260.0, kill="Kason") for k in (4, 5)]
    rk = _joint([_faint(k, kind="morte") for k in range(3)] + late)
    assert rk.died == set() and rk.kills == {"Kason": 1}
    rk = _joint([_faint(k, kind="morte") for k in range(3)] + dead)
    assert [e.t for e in rk.events] == [240.0]


@pytest.mark.parametrize("side, kills", [((1.0, 0.95, 1.05), {"Kason": 1}), ((0.02, -0.03, 0.05), {})])
def test_the_same_colour_on_both_ends_is_not_a_kill(side, kills):
    """As duas caixinhas da linha da mesma cor: é fogo amigo, nosso ou deles."""
    lines_ = [_faint(k) for k in range(3)]
    for ln, x in zip(lines_, side):
        ln.side_apart = x
    assert _joint(lines_).kills == kills


def test_another_tile_reading_our_victim_is_not_a_kill():
    """Uma tela lê "Kason -> GMZ" na mesma linha: é fogo amigo, e o Kason não ganha a kill."""
    both = _row(4, 250.0, kill="Kason", victim="GMZ")
    assert "Kason" not in _joint([_faint(k) for k in range(3)] + [both]).kills


def test_the_round_keeps_five_kills_and_one_alive_when_won():
    five = [_row(k, 200.0 + 8 * i, kill=w) for i, w in enumerate(("Atom", "GMZ", "Atom", "GMZ", "Atom")) for k in (4, 5)]
    assert "Kason" not in _joint([_faint(k) for k in range(3)] + five, result="W").kills
    four = [_row(k, 200.0 + 8 * i, victim=w) for i, w in enumerate(("Atom", "GMZ", "Hotancold", "Spiritz")) for k in (4, 5)]
    kasons = [_faint(k, kind="morte") for k in range(3)]
    assert "Kason" not in _joint(kasons + four, result="W").died
    assert "Kason" in _joint(kasons + four, result="L").died
