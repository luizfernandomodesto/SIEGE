"""Quem morreu pela ordem dos ícones da barra de cima (``killfeed._icon_order``, ``_order_name``, desde a 0.17.45).

O dono da tela é sempre o ícone da direita; os outros 4 mudam de tela para tela (analista, 20/12, no print do FaZe 5/3
Chalet round 7). As telas abaixo usam a ordem desse print. O ícone de quem morre apaga em todas as telas no mesmo
meio segundo: os (tela, lugar) que apagam juntos são do mesmo jogador, e o nome de cada grupo sai das mortes do feed."""

from __future__ import annotations

from types import SimpleNamespace

from r6rounds import killfeed as KF

ORDER = {  # tela -> da esquerda para a direita (o dono por último)
    0: ["Kason", "Hotancold", "Spiritz", "GMZ", "Atom"],
    1: ["Kason", "Hotancold", "Atom", "Spiritz", "GMZ"],
    2: ["Kason", "Spiritz", "GMZ", "Atom", "Hotancold"],
}


def _death(who, tiles=(0, 1, 2)):
    return SimpleNamespace(slots={t: ORDER[t].index(who) for t in tiles})


def _items():
    items = []
    for w in ("Atom", "GMZ", "Hotancold", "Spiritz"):
        items += [(_death(w), {w}) for _ in range(3)]
    # o feed lê o "Kason.SSG" de maio como Atom (ou não lê)
    items += [(_death("Kason"), {"Atom"}), (_death("Kason"), {"Atom"}), (_death("Kason"), set())]
    return items


def test_each_player_is_a_group_and_the_misread_nick_gets_the_name_left_over():
    order = KF._icon_order(_items())
    assert sorted(order.values()) == sorted(KF.NAMES)
    assert KF._order_name(_death("Kason"), order) == "Kason"
    assert KF._order_name(_death("Atom"), order) == "Atom"
    assert KF._order_name(_death("Hotancold", tiles=(0, 2)), order) == "Hotancold"


def test_a_death_needs_two_tiles_and_two_thirds_of_them():
    order = KF._icon_order(_items())
    assert KF._order_name(_death("Spiritz", tiles=(1,)), order) is None
    mixed = SimpleNamespace(slots={0: ORDER[0].index("Kason"), 1: ORDER[1].index("Atom"), 2: ORDER[2].index("GMZ")})
    assert KF._order_name(mixed, order) is None
    assert KF._order_name(_death("GMZ"), {}) is None


def test_slots_that_dimmed_together_only_once_are_not_joined():
    items = [(_death("Atom"), {"Atom"}), (_death("GMZ"), {"GMZ"})]
    assert KF._icon_order(items) == {}
