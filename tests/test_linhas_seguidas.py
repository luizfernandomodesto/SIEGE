"""Duas kills seguidas na mesma fileira do kill feed viram uma linha só no rastreio: a 2ª sai da segunda metade dela
(``feedalt.joined_reading`` e ``killfeed._joined_kills``). E a morte lida na linha da própria kill (``_own_kill``)."""

from __future__ import annotations

import numpy as np
import pytest

from r6rounds import feedalt
from r6rounds import killfeed as KF

N = len(KF.NAMES)


def _line(tile, birth, seen=22, net=None):
    ln = KF.Line(tile, birth, seen, [])
    ln.net_all = net
    return ln


def _notes(kill=None, dead=None, p=0.97):
    out = [0.01] * (2 * N)
    if kill:
        out[KF.NAMES.index(kill)] = p
    if dead:
        out[N + KF.NAMES.index(dead)] = p
    return out


def _count(lines, second, first=None, same=0.8, events=(), messages=()):
    """As kills do round depois da regra, com as segundas metades ``second`` das linhas."""
    first = first or [_notes("GMZ")] * len(second)
    joined = {"rede": "x", "lista": [[i, s, f, same] for i, (s, f) in enumerate(zip(second, first))]}
    rk = KF.RoundKills({}, set(), list(events))
    for e in events:
        if e.kind == "kill":
            rk.kills[e.who] = rk.kills.get(e.who, 0) + e.count
        else:
            rk.died.add(e.who)
    put = KF._joined_kills(rk, KF._joined_halves(lines, joined, set(messages)), lines)
    return put, rk


def test_the_second_kill_of_a_long_line_counts_and_never_opens_the_round():
    # 5F 2/8 Chalet round 5: duas kills do GMZ, 5 s uma da outra, na mesma fileira de 5 telas
    lines = [_line(k, 100.0) for k in range(3)]
    one = KF.FeedEvent(100.0, "kill", "GMZ", 1, 3, lines=tuple(lines))
    put, rk = _count(lines, [_notes("GMZ")] * 3, events=[one])
    assert put and rk.kills == {"GMZ": 2}
    new = rk.events[-1]
    assert new.filled and new.t == pytest.approx(105.5)          # (sumiu em 111; a linha fica 11 quadros)


def test_the_second_half_needs_two_tiles_or_a_loose_line_of_another_one():
    lines = [_line(0, 100.0), _line(1, 100.0)]
    assert not _count(lines, [_notes("Atom")])[0]
    weak = [_notes("Atom", p=0.6), _notes("Atom", p=0.6)]
    assert not _count(lines, weak)[0]                              # nenhuma com certeza
    # C9 29/5 Fortress round 8: uma linha solta noutra tela, na mesma hora, lê o mesmo jogador matando
    loose = lines + [_line(4, 105.0, 11, _notes("Atom", p=0.72))]
    put, rk = _count(loose, [_notes("Atom")])
    assert put and rk.kills == {"Atom": 1}


@pytest.mark.parametrize("change", ["parada", "contada", "morto", "cinco", "vitima", "mensagem", "curta"])
def test_the_second_half_that_is_not_a_new_kill(change):
    lines = [_line(k, 100.0, 11 if change == "curta" else 22) for k in range(3)]
    second, same, events, messages = [_notes("GMZ")] * 3, 0.8, [], ()
    if change == "parada":                                         # a tela parada: a mesma linha
        same = 0.97
    elif change == "contada":                                      # as outras telas já deram a kill
        events = [KF.FeedEvent(104.5, "kill", "GMZ", 1, 2)]
    elif change == "morto":
        events = [KF.FeedEvent(101.0, "morte", "GMZ", 1, 5)]
    elif change == "cinco":
        events = [KF.FeedEvent(90.0 + k, "kill", "Kason", 1, 5) for k in range(5)]
    elif change == "vitima":                                       # um dos nossos na vítima
        second = [_notes("GMZ", "Atom")] * 3
    elif change == "mensagem":
        messages = (0, 1, 2)
    before = [(e.t, e.who) for e in events]
    put, rk = _count(lines, second, same=same, events=events, messages=messages)
    assert not put and [(e.t, e.who) for e in rk.events] == before


def test_no_crops_of_the_second_half_no_reading():
    assert feedalt.joined_reading({"linhas": [], "telas": []}, None) is None
    assert feedalt.joined_reading({"linhas": [], "telas": []}, {"recortes": np.zeros((0, 8, 8))}) is None


def test_a_death_on_the_line_of_the_players_own_kill_is_not_a_death():
    # Packer 1/6 Labs round 3: "Hotancold.100T -> Vulspur" em 5 telas, lida como a morte dele em 3
    kill = KF.FeedEvent(50.0, "kill", "Hotancold", 1, 4, lines=tuple(_line(k, 50.0, 11) for k in range(4)))
    dead = KF.FeedEvent(50.0, "morte", "Hotancold", 1, 3, lines=tuple(_line(k, 50.0, 11) for k in (0, 1, 7)))
    rk = KF.RoundKills({"Hotancold": 1}, set(), [kill])
    assert not KF._add_extra(rk, [dead])
    assert rk.died == set() and rk.events == [kill]
    # a troca de tiros de verdade: a morte está em linhas próprias, com uma só repetida
    other = KF.FeedEvent(50.5, "morte", "Hotancold", 1, 3, lines=tuple(_line(k, b, 11) for k, b in ((0, 50.0), (1, 50.5), (2, 50.5))))
    assert KF._add_extra(rk, [other]) and rk.died == {"Hotancold"}
