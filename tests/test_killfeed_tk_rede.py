"""O fogo amigo que a rede vê e os moldes não (0.17.57, ``killfeed._net_teamkill``): a linha "nosso -> nosso" é só a morte da
vítima, e a "deles -> deles" não é de ninguém. Na dúvida, a kill fica."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from r6rounds import killfeed as KF
from r6rounds.rounds import MatchMap, RoundEvent
from tests.test_killfeed_conta import BANNER, _decided, _kills
from tests.test_killfeed_troca_e_resto import _row


def _played(name: str, banner: float, result: str, cause: str, color: bool = True):
    """O round de uma live de treino: as linhas do feed da grade com a nota da rede e o lado pela cor."""
    with gzip.open(Path(__file__).parent / "data" / "feed_tk_rede.json.gz", "rt", encoding="utf-8") as fh:
        rows = json.load(fh)[name]
    lines_ = []
    for d in rows:
        ln = KF.Line.from_dict(d)
        if "alt" in d:
            ln.alt, ln.alt_net = KF.Line.from_dict({**d, "obs": d["alt"]}).obs, d["alt_net"]
        ln.net_p, ln.net_all, ln.side_apart = d.get("net_p"), d.get("net_all"), d.get("lado") if color else None
        lines_.append(ln)
    ev = RoundEvent(t_start=banner, t_end=banner + 3, round_no=1, result=result, how="", confidence=1.0, cause=cause)
    KF.decide([MatchMap(1, [ev], name="Mapa")], lines_)
    return ev.kills


def _seen(rk) -> list[tuple]:
    return [(e.t, e.kind, e.who) for e in rk.events]


# --- os rounds de verdade

def test_our_teamkill_pushed_up_at_once_is_only_the_death():
    """Shopify 6/4 Fortress round 10 (perdido): "Kason.100T -> Hotancold.100T" (6060,5) e, meio segundo depois,
    "Spoit.SR -> Kason.100T". Contava 1 kill do Kason, e a morte do Hotancold só em 6062,0, numa tela."""
    rk = _played("shopify_6_4_fortress_r10", 6074.0, "L", "objetivo")
    assert rk.kills == {"Spiritz": 1} and rk.died == set(KF.NAMES) and rk.opening == ("Gomez", "OPD")
    assert _seen(rk) == [(6057.0, "morte", "GMZ"), (6057.5, "morte", "Atom"), (6058.0, "kill", "Spiritz"),
                         (6060.0, "morte", "Hotancold"), (6060.5, "morte", "Kason"), (6074.5, "morte", "Spiritz")]


def test_their_teamkill_with_a_nick_like_two_of_ours_is_nobodys():
    """SSG 8/30 Villa round 11 (ganho por eliminação): "Dream.SSG -> Gity.SSG" (3366,0) contava como kill do Kason. São 4
    kills nossas, e nenhuma regra procura a 5ª no lugar dela."""
    rk = _played("ssg_8_30_villa_r11", 3379.5, "W", "kills")
    assert rk.kills == {"GMZ": 1, "Hotancold": 1, "Kason": 2}
    assert [e.t for e in rk.events if e.who == "Kason"] == [3375.0, 3379.5]


@pytest.mark.parametrize("color", [True, False])
def test_the_kill_of_an_opponent_with_our_tag_stays(color):
    """C9 5/29 Chalet round 1: "GMZ.100T -> Panbazou.100T" (174,5), o adversário com a nossa tag. A rede dá o Hotancold como
    vítima com 0,53, 0,50 e 0,31 em 3 das 5 telas, e é kill, com a cor ou sem ela."""
    rk = _played("c9_5_29_chalet_r1", 237.5, "W", "kills", color)
    assert rk.kills == {"GMZ": 1, "Hotancold": 2, "Spiritz": 1, "Kason": 1} and "Hotancold" not in rk.died
    assert (174.5, "kill", "GMZ") in _seen(rk)


# --- o nosso

def _notes(killers: dict, victims: dict) -> tuple:
    return tuple(killers.get(n, 0.02) for n in KF.NAMES) + tuple(victims.get(n, 0.02) for n in KF.NAMES)


def _ours(tiles=(0, 1, 2), victims=(0.55, 0.60, 0.75), killers=(0.60, 0.55, 0.30), t=240.0, **kw):
    """"Kason -> Hotancold": os moldes leem quem matou nas 2 primeiras telas, e a rede a vítima em cada uma."""
    return [_row(k, t, kill="Kason", named=n < 2, net=_notes({"Kason": q}, {"Hotancold": v}), **kw)
            for n, (k, v, q) in enumerate(zip(tiles, victims, killers))]


def _lost(lines_):
    return _decided(lines_, result="L", cause="objetivo")


def test_the_victim_dies_and_nobody_kills():
    rk = _lost(_ours())
    assert rk.kills == {} and rk.died == {"Hotancold"} and rk.opening == ("Hotancold", "OPD")
    # no round ganho que precisa da 5ª kill, a linha não volta por outra regra
    rk = _decided(_kills("Atom", n=4) + _ours())
    assert rk.kills == {"Atom": 4} and rk.died == {"Hotancold"}


def test_the_teamkill_line_found_again_does_not_complete_the_round():
    """A linha some 2,5 s depois e é achada de novo na fileira de cima: em 2 telas é a cópia (``_count_copies``), numa só é a
    kill lida numa tela (``_fill_kills``). No round ganho com 4 kills, nenhuma das duas volta."""
    for n in (2, 1):
        first = _ours(n=5)
        again = [_row(k, 242.5, n=6, rows=(1,), kill="Kason", net=_notes({"Kason": 0.55}, {"Hotancold": 0.40})) for k in range(n)]
        new = [_row(k, 242.5, victim="Atom") for k in (0, 1, 2)]
        rk = _decided(_kills("Atom", n=4) + first + again + new)
        assert rk.kills == {"Atom": 4} and rk.died == {"Hotancold", "Atom"}, n


def _colored(lines_, *sides):
    for ln, side in zip(lines_, sides):
        ln.side_apart = side
    return lines_


def test_the_color_of_two_teams_keeps_the_kill():
    assert _lost(_colored(_ours(), 1.0)).kills == {"Kason": 1}
    assert _lost(_colored(_ours(), KF.SAME_TEAM_CUT)).kills == {"Kason": 1}
    assert _lost(_colored(_ours(), 0.1)).kills == {}


@pytest.mark.parametrize("victims, killers, teamkill", [
    ((0.55, 0.60, 0.75), (0.60, 0.55, 0.30), True),
    ((0.55, 0.60, 0.69), (0.60, 0.55, 0.30), False),        # nenhuma tela vê a vítima com TK_CLEAR
    ((0.49, 0.40, 0.75), (0.60, 0.55, 0.30), False),        # só uma tela com TK_HALF
    ((0.50, 0.04, 0.75), (0.60, 0.55, 0.30), False),        # a média abaixo de TK_VICTIM
    ((0.02, 0.75, 0.75), (0.85, 0.55, 0.30), False),        # uma tela lê a kill com certeza
    ((0.75, 0.75, 0.02), (0.30, 0.55, 0.85), False),        # também a que os moldes não leem
])
def test_the_net_has_to_see_the_victim(victims, killers, teamkill):
    assert _lost(_ours(victims=victims, killers=killers)).kills == ({} if teamkill else {"Kason": 1})


def test_two_tiles_are_not_enough():
    assert _lost(_ours(tiles=(0, 1), victims=(0.60, 0.75), killers=(0.60, 0.55))).kills == {"Kason": 1}


def test_two_kills_together_are_left_alone():
    """O evento de duas linhas juntas do Kason não sai inteiro por causa de uma delas."""
    twice = [_row(k, 240.0, n=10, kill="Kason", rows=(1,), net=_notes({"Kason": 0.60}, {})) for k in (0, 1)]
    assert _lost(_ours() + twice).kills == {"Kason": 2}


def test_the_victim_that_dies_in_another_line_or_kills_later_is_a_misread():
    """Quem morre em outra linha, ou mata depois, não morreu nesta: a kill fica."""
    for t in (230.0, 247.0):
        rk = _lost(_ours() + [_row(k, t, victim="Hotancold") for k in (0, 1, 2)])
        assert rk.kills == {"Kason": 1}, t
    assert _lost(_ours() + [_row(k, 250.0, kill="Hotancold") for k in (0, 1, 2)]).kills == {"Kason": 1, "Hotancold": 1}
    # a kill dele de antes não atrapalha
    assert _lost(_ours() + [_row(k, 230.0, kill="Hotancold") for k in (0, 1, 2)]).kills == {"Hotancold": 1}


def test_the_trade_with_the_two_lines_on_the_screen_stays():
    """"Kason -> fora" e, na fileira de baixo, "fora -> Hotancold": são duas linhas, e a kill conta."""
    kill = [_row(k, 240.0, kill="Kason", rows=(0, 1), p=0.70) for k in (0, 1, 2)]
    death = [_row(k, 240.5, victim="Hotancold", p=0.97) for k in (0, 1, 2)]
    rk = _lost(kill + death)
    assert rk.kills == {"Kason": 1} and rk.died == {"Hotancold"}


def test_the_trade_seen_one_line_per_tile_stays():
    """2 telas só mostram a linha da kill, e outras 2 só a da morte, na mesma hora e na mesma fileira: a tela da kill não lê a
    vítima, e não dá para dizer que é uma linha só."""
    trade = {"tiles": (0, 1, 2, 3), "victims": (0.02, 0.02, 0.95, 0.95)}
    assert _lost(_ours(**trade, killers=(0.75, 0.75, 0.02, 0.02))).kills == {"Kason": 1}


def test_two_lines_joined_on_a_tile_are_not_a_teamkill():
    """O rastreio emenda a linha da kill e a da morte que entra no lugar dela: metade dos quadros tem quem matou, e a outra
    metade a vítima. As notas de quem matou e da vítima não passam de 1 juntas."""
    joined = {"victims": (0.50, 0.50, 0.75), "killers": (0.50, 0.50, 0.02)}
    assert _lost(_ours(**joined)).kills == {"Kason": 1}
    assert _lost(_ours(victims=(0.56, 0.50, 0.75), killers=(0.56, 0.50, 0.02))).kills == {}


# --- o deles

def _theirs(killers, sides=()):
    """A linha que os moldes leem "Kason" em 2 telas; ``killers``: as notas da rede de cada tela para quem matou."""
    return _colored([_row(k, 240.0, kill="Kason", named=k < 2, net=_notes(q, {})) for k, q in enumerate(killers)], *sides)


@pytest.mark.parametrize("killers, counts", [
    ([{"Kason": 0.27, "Hotancold": 0.34}, {"Kason": 0.29, "Atom": 0.28}, {"Kason": 0.25, "Atom": 0.47}], False),
    ([{"Kason": 0.50, "Hotancold": 0.34}, {"Kason": 0.29, "Hotancold": 0.28}, {"Kason": 0.25}], True),     # uma tela lê o nome
    ([{"Kason": 0.23, "Hotancold": 0.07}, {"Kason": 0.21}, {"Kason": 0.26}], True),         # fraca, mas só um nome
    ([{"Kason": 0.12, "Hotancold": 0.09}, {"Kason": 0.12, "Hotancold": 0.09}, {"Hotancold": 0.09}], True),  # quase muda
])
def test_the_net_split_between_two_of_ours_reads_nobody(killers, counts):
    rk = _lost(_theirs(killers))
    assert rk.kills == ({"Kason": 1} if counts else {}) and rk.died == set()


def test_the_color_keeps_the_weak_kill():
    split = [{"Kason": 0.27, "Hotancold": 0.30}] * 3
    assert _lost(_theirs(split)).kills == {}
    assert _lost(_theirs(split, (1.0,))).kills == {"Kason": 1}


def test_without_the_net_nothing_changes():
    lines_ = _ours()
    for ln in lines_:
        ln.net_all = None
    assert _lost(lines_).kills == {"Kason": 1}
