"""Kills nossas que não existiram (0.17.63):

- a linha empurrada, achada de novo em cima enquanto o rastreio seguia com a que entrou no lugar dela (``killfeed._swapped``);
- a linha de um dos nossos que duas telas leem, por pouco, com o nome de outro (``killfeed._misnamed``);
- a linha de antes da ação do round: o replay de um round velho numa tela, o treino entre dois mapas (``killfeed._action_start``).

As linhas de ``data/feed_kills_falsas.json.gz`` são de lives de treino, só com as notas dos nomes (dos moldes e da rede) e, no WC
9/14, os trechos do relógio do round."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from r6rounds import killfeed as KF
from r6rounds.rounds import MatchMap
from tests.test_killfeed import _round as _banner
from tests.test_killfeed_curta import _net, _round
from tests.test_killfeed_troca_e_resto import _many, _row

DATA = Path(__file__).parent / "data" / "feed_kills_falsas.json.gz"


def _case(name: str) -> tuple[list[KF.Line], list | None]:
    with gzip.open(DATA, "rt", encoding="utf-8") as fh:
        case = json.load(fh)[name]
    out = []
    for d in case["linhas"]:
        ln = KF.Line.from_dict(d)
        if "alt" in d:
            ln.alt, ln.alt_net = KF.Line.from_dict({**d, "obs": d["alt"]}).obs, d["alt_net"]
        ln.net_p, ln.net_all = d.get("net_p"), d.get("net_all")
        out.append(ln)
    return out, case.get("relogio")


def _kills(name: str, no: int, banner: float, clock: bool = True) -> KF.RoundKills:
    lines_, spans = _case(name)
    round_ = _banner(no, banner, result="L")
    KF.decide([MatchMap(1, [round_], name="Bank")], lines_, clock=spans if clock else None)
    return round_.kills


# ---------------------------------------------------------------- os rounds de verdade

def test_the_pushed_kill_found_again_above_our_death_is_one():
    """SSG 9/20 Fortress round 8 (perdido): uma kill do Kason em 1811,0 e, 1 s depois, a morte dele. Na tela 4 a trilha da kill
    passa para a morte, e a kill volta na fileira 1; a tela 1 a perde por um quadro. Contava 2 vezes, e o Kason ficava com 3
    kills."""
    rk = _kills("ssg_9_20_fortress_r8", 8, 1820.0)
    assert [(e.t, e.count) for e in rk.events if (e.kind, e.who) == ("kill", "Kason")] == [(1806.5, 1), (1811.0, 1)]
    assert rk.kills["Kason"] == 2 and "Kason" in rk.died


def test_two_blurred_tiles_do_not_give_the_kill_to_another():
    """CAG 10/12 Clubhouse round 8 (perdido): duas kills do Atom, lidas "GMZ" na tela do próprio Atom
    ("YOU") e na tela 1, com a linha apagando. O GMZ não matou ninguém."""
    rk = _kills("cag_10_12_clubhouse_r8", 8, 1866.5)
    assert rk.kills == {"Atom": 2, "Hotancold": 1}


def test_the_kill_of_who_was_already_dead_is_of_the_other():
    """M80 9/6 Kafe round 12 (perdido): a kill do Kason de 9599,0 lida "Spiritz", morto desde 9575, em duas telas."""
    rk = _kills("m80_9_6_kafe_r12", 12, 9615.5)
    assert rk.kills == {"Atom": 1, "GMZ": 1, "Hotancold": 1, "Kason": 1}


def test_the_replay_of_an_old_round_before_the_action():
    """WC 9/14 Border round 7 (perdido): a tela 6 revê um round velho na preparação, com uma kill do Spiritz (5048,5) e o relógio
    dele; a ação começa em 5174. O OPK é do Hotancold."""
    assert _kills("wc_9_14_border_r7", 7, 5225.5, clock=False).opening == ("Spiritz", "OPK")
    rk = _kills("wc_9_14_border_r7", 7, 5225.5)
    assert rk.kills == {"GMZ": 1, "Hotancold": 1, "Kason": 1}
    assert rk.opening == ("Hotancold", "OPK")


# ---------------------------------------------------------------- a trilha que passou para a linha nova

def _seen(ln: KF.Line, reads) -> KF.Line:
    """``ln`` com a leitura da rede dos recortes dela: [(quadro, quem matou, nota)], ou com "morte" no fim, quem morreu."""
    ln.alt = [KF.Obs(ln.obs[k].t, ln.obs[k].pos, [(p if w == who and dead else 0.01, True, p if w == who and not dead else 0.01, True)
                                                  for w in KF.NAMES], ln.obs[k].you) for k, who, p, *dead in reads]
    ln.alt_net = True
    return ln


def _low(tail, n=9, tile=4, first=0.96):
    """A trilha da kill do Kason, na fileira de baixo até o fim; a rede, no recorte de antes da linha nova e no de depois."""
    return _seen(_row(tile, 250.0, n=n, kill="Kason"), [(1, "Kason", first), (4, *tail)])


DIED = ("Kason", 0.92, "morte")        # a linha que entrou embaixo é a morte dele


@pytest.mark.parametrize("low, up, same", [
    (_low(DIED), dict(rows=(1,)), True),
    (_low(("Atom", 0.77)), dict(rows=(1,)), True),              # ou a kill de outro
    (_low(("Kason", 0.95)), dict(rows=(1,)), False),            # a que entrou embaixo também é kill dele: são duas
    (_low(("Kason", 0.45)), dict(rows=(1,)), False),            # na dúvida, também
    (_low(("Kason", 0.02)), dict(rows=(1,)), False),            # borrado: ninguém nosso nela, e pode ser a 2ª dele
    (_low(("Atom", 0.50)), dict(rows=(1,)), False),             # outro nome, sem certeza
    (_low(DIED), dict(rows=(0,)), False),                       # a nova na fileira de baixo é outra linha
    (_seen(_row(4, 250.0, n=9, kill="Kason"), [(1, "Kason", 0.96)]), dict(rows=(1,)), False),       # sem o recorte de depois
    (_seen(_row(4, 250.0, n=9, kill="Kason"), [(4, *DIED)]), dict(rows=(1,)), False),               # nem o de antes
    (_low(DIED, first=0.60), dict(rows=(1,)), False),                                               # sem certeza
    (_row(4, 250.0, n=9, kill="Kason"), dict(rows=(1,)), False),                                    # nem a leitura da rede
])
def test_when_the_track_went_on_with_the_new_line(low, up, same):
    again = _row(4, 251.0, n=9, kill="Kason", **up)
    assert KF._swapped(low, again) is same
    assert not KF._swapped(again, low)
    assert KF._side_by_side(low, again) is not same
    assert KF._together([low, again]) == (1 if same else 2)


def test_a_track_that_ended_was_not_swapped():
    assert not KF._swapped(_low(DIED, n=6), _row(4, 254.0, n=5, rows=(1,), kill="Kason"))


def _double(tail):
    """Duas telas com duas trilhas da kill do Kason: a tela 4 com as duas vivas juntas (o recorte de depois lê ``tail``), a 1 com
    um quadro perdido no meio; a 2 e a 3 com uma só."""
    lines_ = [_low(tail), _row(4, 251.0, n=9, rows=(1,), kill="Kason")]
    lines_ += [_row(1, 250.0, n=2, kill="Kason"), _row(1, 251.5, n=8, rows=(1,), kill="Kason")]
    return lines_ + [_row(k, 250.0, rows=(0, 0, 1), kill="Kason") for k in (2, 3)]


def test_the_swapped_track_does_not_make_two_kills():
    assert _round(_many() + _double(DIED), result="L").kills == {"Kason": 1}
    # a 2ª kill dele, que empurrou a 1ª, continua contando, com o recorte de depois nítido ou borrado
    assert _round(_many() + _double(("Kason", 0.95)), result="L").kills == {"Kason": 2}
    assert _round(_many() + _double(("Kason", 0.05)), result="L").kills == {"Kason": 2}


@pytest.mark.parametrize("tail, kills", [(("Kason", 0.05), 2), (("Atom", 0.92), 1)])
def test_two_swapped_tiles(tail, kills):
    """Duas telas com a trilha trocada, no round ganho por eliminação: a kill não conta uma vez a mais nem a menos (``_double``)."""
    lines_ = [_row(k, 250.0, rows=(0, 0, 1), kill="Kason") for k in (2, 3)]
    for tile in (1, 4):
        lines_ += [_low(tail, tile=tile), _row(tile, 251.0, n=9, rows=(1,), kill="Kason")]
    assert _round(_many() + lines_, result="L").kills == {"Kason": kills}
    if kills == 2:
        assert _round(_many() + lines_).kills == {"Kason": 2}


# ---------------------------------------------------------------- a linha com o nome de outro

def _blurred(gmz=(0.12, 0.19), other="Atom", rows=(0, 0, 0, 1), tiles=(1, 4), other_p=0.45):
    """Duas telas em que os moldes leem "GMZ" e a rede quase não o vê (``gmz``)."""
    out = []
    for k, p in zip(tiles, gmz):
        net = _net(other, p=other_p)
        net[KF.NAMES.index("GMZ")] = p
        out.append(_row(k, 250.0, rows=rows, kill="GMZ", net=net))
    return out


def _known(who="GMZ"):
    """Outras kills do ``who`` na live, longe do round: a rede conhece o nick dele."""
    return [_row(k, t, kill=who) for t in (20.0, 30.0) for k in (1, 2, 3)]


def _whose(lines_):
    return {(e.who, e.t) for e in KF.events(lines_, owners={}, grid=True)
            if e.kind == "kill" and e.t > 100 and not (e.needed_only or e.order_only)}


def _sharp(tiles=(2, 3), who="Atom", p=(0.96, 0.45), rows=(0, 0, 0, 1)):
    """As outras telas: a mesma linha com o nome de quem matou, e a 2ª kill dele, que a empurra."""
    return [ln for k, q in zip(tiles, p) for ln in (_row(k, 250.0, rows=rows, kill=who, p=q), _row(k, 251.5, kill=who))]


def test_the_line_that_the_others_read_with_another_name():
    """A mesma linha, nas telas 2 e 3, é do Atom (uma com certeza): as telas 1 e 4, em que só os moldes dizem GMZ, não contam."""
    assert _whose(_known() + _sharp()) == _whose(_known() + _blurred() + _sharp()) == {("Atom", 250.0)}


@pytest.mark.parametrize("why, lines_", [
    ("a rede vê o nome numa das linhas", _known() + _blurred(gmz=(0.12, 0.55)) + _sharp()),
    ("uma tela só com o outro nome", _known() + _blurred(other_p=0.30) + _sharp(tiles=(2,), p=(0.96,))),
    ("nenhuma com certeza", _known() + _blurred() + _sharp(p=(0.70, 0.70))),
    ("outra fileira: outra linha", _known() + _blurred(rows=(1,)) + _sharp(rows=(0,))),
    ("cada tela com um nome", _known() + _blurred() + _sharp(tiles=(2,), p=(0.96,)) + _sharp(tiles=(3,), who="Kason", p=(0.96,))),
    ("a rede não conhece o nick dele", _blurred() + _sharp()),
    ("ninguém mais viu a linha", _known() + _blurred()),
])
def test_when_the_kill_stays(why, lines_):
    assert ("GMZ", 250.0) in _whose(lines_), why


# ---------------------------------------------------------------- a hora da ação

def _clock(*spans):
    """[(tela, começo da ação, maior valor lido)] -> os trechos do relógio, como em ``kills.relogio``."""
    return [[k, t + 5, t + 100, 9, t + 180.0, top] for k, t, top in spans]


@pytest.mark.parametrize("clock, start", [
    (None, 100.0),
    ([], 100.0),
    (_clock((1, 200.0, 175.0)), 100.0),                                     # uma tela só: pode ser o replay dela
    (_clock((1, 200.0, 175.0), (2, 203.0, 170.0)), 190.0),
    (_clock((1, 200.0, 175.0), (2, 215.0, 170.0)), 100.0),                  # longe demais: não é a mesma ação
    (_clock((1, 200.0, 175.0), (2, 200.0, 40.0)), 100.0),                   # abaixo de um minuto: pode ser a preparação
    (_clock((1, 150.0, 175.0), (2, 200.0, 170.0), (3, 201.0, 170.0)), 190.0),               # a tela 1 revê um round velho
    (_clock((1, 150.0, 175.0), (2, 151.0, 170.0), (1, 200.0, 170.0), (2, 201.0, 170.0)), 140.0),    # começou duas vezes
    (_clock((1, 60.0, 175.0), (2, 61.0, 170.0)), 100.0),                    # a ação do round anterior
    (_clock((1, 105.0, 175.0), (2, 106.0, 170.0)), 100.0),                  # nunca antes da janela do round
    (_clock((1, 400.0, 175.0), (2, 401.0, 170.0)), 100.0),                  # nem a do round seguinte
])
def test_the_action_starts_where_two_tiles_say(clock, start):
    assert KF._action_start(clock, 100.0, 300.0) == start


def test_nobody_kills_before_the_action():
    """Uma kill do Kason no treino antes do round, na tela 1, e o duelo de verdade, a morte do Atom."""
    lines_ = _many() + [_row(1, 150.0, kill="Kason")] + [_row(k, 250.0, victim="Atom") for k in (1, 2, 3)]
    for clock, kills, opening in ((None, {"Kason": 1}, ("Kason", "OPK")),
                                  (_clock((1, 200.0, 175.0), (2, 201.0, 175.0)), {}, ("Atom", "OPD"))):
        round_ = _banner(1, 300.0, result="L")
        KF.decide([MatchMap(1, [round_], name="Bank")], lines_, clock=clock)
        assert (round_.kills.kills, round_.kills.opening) == (kills, opening)
