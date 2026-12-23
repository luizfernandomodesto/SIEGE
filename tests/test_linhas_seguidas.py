"""Duas kills seguidas na mesma fileira do kill feed viram uma linha só no rastreio: a 2ª sai da segunda metade dela
(``feedalt.joined_reading`` e ``killfeed._joined_kills``). E a morte lida na linha da própria kill (``_own_kill``).

Os recortes de ``data/feed_emendas.npz`` são de verdade: 5F 2/8 Chalet round 5 (duas kills seguidas do GMZ, 3 telas), uma linha
parada na tela (5F 2/8) e C9 29/5 Fortress round 8 (a kill do Atom no lugar da morte do Kason, 2 telas) e round 9."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from r6rounds import feedalt
from r6rounds import killfeed as KF
from r6rounds.rounds import MatchMap, RoundEvent
from tests.test_killfeed_conta import BANNER, T, _kills, _line, _single
from tests.test_killfeed_ultima import _background, _banner_line, _four_kills

N = len(KF.NAMES)
DATA = Path(__file__).parent / "data" / "feed_emendas.npz"


def _notes(kill=None, dead=None, p=0.97):
    """As 10 notas da rede (quem matou, vítima) na ordem dos nomes do programa."""
    out = [0.01] * (2 * N)
    if kill:
        out[KF.NAMES.index(kill)] = p
    if dead:
        out[N + KF.NAMES.index(dead)] = p
    return out


def _dead(tiles, t, n=11, who="Hotancold", **kw):
    return [_line(k, t, n=n, victim={who: 0.92}, **kw) for k in tiles]


def _decided(lines, halves=(), result="W", single=False, rounds=((BANNER, "W"),), labeled=None, messages=None, cap=True,
             presence=None):
    """O round (o último de ``rounds``) decidido, com ``halves`` = [(linha longa, notas da 2ª metade, da 1ª, semelhança,
    segundos perdidos)]."""
    at = {id(ln): i for i, ln in enumerate(lines)}
    joined = {"rede": "x", "lista": [[at[id(ln)], *rest] for ln, *rest in halves]} if halves else None
    evs = [RoundEvent(t_start=t, t_end=t + 3, round_no=k, result=r, how="", confidence=1.0, cause="kills")
           for k, (t, r) in enumerate(rounds, 1)]
    if len(evs) == 1:
        evs[0].result = result
    maps = [MatchMap(1, evs, name="Bank")]
    KF.decide(maps, lines, single=single, joined=joined, labeled=labeled, messages=messages, presence=presence)
    if cap:
        KF.cap_kills(maps)
    return evs[-1]


def _count(ev):
    return {w: n for w, n in ev.kills.kills.items() if n}


def _twice(tiles=(0, 1, 2), t=200.0, n=22, who="GMZ"):
    """Duas kills de ``who`` na mesma fileira, 5,5 s uma da outra, em ``tiles``."""
    return [_line(k, t, n=n, kill={who: 0.92}) for k in tiles]


# ---------------------------------------------------------------- a leitura (recortes de verdade)

def _real():
    with np.load(DATA) as z:
        crops = {k: z[k] for k in z.files}
    # (cada linha numa tela só dela: o passo das letras é o da tela em que foi vista)
    kills = {"linhas": [{"tela": k, "t": float(t)} for k, t in enumerate(crops["t"])],
             "telas": [{"tela": k, "geometria": [0, 0, float(p)]} for k, p in enumerate(crops["passo"])]}
    return kills, crops


def test_the_second_half_of_real_long_lines():
    kills, crops = _real()
    got = feedalt.joined_reading(kills, crops)
    assert got["rede"] == feedalt.NET_TAG
    rows = {r[0]: r[1:] for r in got["lista"]}
    gmz, atom, spiritz, kason = (KF.NAMES.index(w) for w in ("GMZ", "Atom", "Spiritz", "Kason"))
    for i in (0, 1, 2):                                   # Chalet round 5: o GMZ mata nas duas metades, vítimas diferentes
        second, first, same, lost = rows[i]
        assert second[gmz] >= 0.9 and first[gmz] >= 0.9 and same < KF.JOIN_SAME
    assert [rows[i][3] for i in (0, 1, 2)] == [0.5, 1.0, 0.5]      # (quadros em que a linha não foi vista)
    assert rows[3][2] >= KF.JOIN_SAME                     # a tela parada: a mesma linha
    second, first, same, lost = rows[4]                   # Fortress round 8: a morte do Kason e, no lugar dela, a kill do Atom
    assert second[atom] >= KF.JOIN_SURE and first[N + kason] >= 0.9 and max(first[:N]) < 0.1 and max(second[N:]) < 0.1
    assert lost == 0.0
    # sem os recortes (leituras de antes da 0.17.48), não há o que ler
    assert feedalt.joined_reading(kills, None) is None
    assert feedalt.joined_reading(kills, {k: v for k, v in crops.items() if not k.startswith("emenda")}) is None


def test_old_readings_gain_the_reading_of_the_second_half(monkeypatch):
    """``add_to_readings`` (a refação e a conferência) monta a leitura das metades nas leituras que têm os recortes."""
    kills, crops = _real()
    kills["linhas"] = [{**r, "n": 22, "obs": []} for r in kills["linhas"]]
    kills[feedalt.KEY] = {"telas": {}, "linhas": {}, "rede": feedalt.NET_TAG}
    kills[feedalt.LBL_KEY] = {"telas": {}, "linhas": {}}
    monkeypatch.setattr(feedalt, "who_left", lambda *a: None)
    data = feedalt.add_to_readings({"kills": kills}, crops)
    assert [r[0] for r in data["kills"][feedalt.JOIN_KEY]["lista"]] == [r[0] for r in feedalt.joined_reading(kills, crops)["lista"]]
    assert data["kills"][feedalt.JOIN_KEY]["lista"]


# ---------------------------------------------------------------- a decisão

def test_the_second_kill_of_a_long_line_counts():
    lines = _kills(n=2) + _twice()
    halves = [(ln, _notes("GMZ"), _notes("GMZ"), 0.8, 0.0) for ln in lines[-3:]]
    assert _count(_decided(lines)) == {"Kason": 2, "GMZ": 1}
    ev = _decided(lines, halves)
    assert _count(ev) == {"Kason": 2, "GMZ": 2}
    new, = [e for e in ev.kills.events if e.spliced]
    assert new.t == pytest.approx(205.5) and new.filled          # (sumiu em 211: a linha fica 11 quadros)
    # os quadros perdidos no meio atrasam a hora
    late = _decided(lines, [(*h[:4], 1.0) for h in halves])
    assert [e.t for e in late.kills.events if e.spliced] == [pytest.approx(206.5)]
    # na live de uma tela só, não (o OCR lê a segunda metade)
    assert not any(e.spliced for e in _decided(lines, halves, single=True).kills.events)


def test_the_kill_goes_to_its_own_round():
    lines = _twice(t=150.0) + [_line(k, 400.0, kill={"Kason": 0.92}) for k in range(3)]
    halves = [(ln, _notes("GMZ"), _notes("GMZ"), 0.8, 0.0) for ln in lines[:3]]
    ev = _decided(lines, halves, rounds=((BANNER, "L"), (BANNER + 200, "L")))
    assert _count(ev) == {"Kason": 1}


@pytest.mark.parametrize("p, other, ok", [(0.44, 0.97, False), (0.46, 0.97, True), (0.69, 0.69, False), (0.46, 0.71, True)])
def test_one_sure_tile_and_a_vote_of_another(p, other, ok):
    lines = _kills(n=2) + _dead((0, 1), 200.0, n=22) + _dead((2,), 200.0)
    halves = [(lines[-3], _notes("GMZ", p=p), _notes(None, "Hotancold"), 0.2, 0.0),
              (lines[-2], _notes("GMZ", p=other), _notes(None, "Hotancold"), 0.2, 0.0)]
    assert _count(_decided(lines, halves)) == ({"Kason": 2, "GMZ": 1} if ok else {"Kason": 2})
    assert _count(_decided(lines, halves[1:])) == {"Kason": 2}                     # uma tela só não basta


def test_a_loose_line_of_another_tile_is_the_second_tile():
    # C9 29/5 Fortress round 8
    lines = _kills(n=2) + _dead((0,), 200.0, n=15) + _dead((1, 2), 200.0) + [_line(4, 202.5)]
    halves = [(lines[-4], _notes("Atom", p=0.71), _notes(None, "Hotancold"), 0.3, 0.0)]
    assert _count(_decided(lines, halves)) == {"Kason": 2}
    lines[-1].net_all = _notes("Atom", p=0.5)
    assert _count(_decided(lines, halves)) == {"Kason": 2, "Atom": 1}
    lines[-1].net_all = _notes("Spiritz", p=0.9)
    assert _count(_decided(lines, halves)) == {"Kason": 2}
    lines[-1] = _line(4, 203.5)                                                     # (outra hora: outra linha)
    lines[-1].net_all = _notes("Atom", p=0.9)
    assert _count(_decided(lines, halves)) == {"Kason": 2}
    taken = [_line(k, 202.5, kill={"Spiritz": 0.92}) for k in (3, 4, 5)]           # (a linha já é a kill de outro)
    for ln in taken:
        ln.net_all = _notes("Atom", p=0.5)
    assert _count(_decided(lines[:-1] + taken, halves)) == {"Kason": 2, "Spiritz": 1}


@pytest.mark.parametrize("second, first, same, n, ok", [
    (_notes("GMZ", "Atom", 0.31), _notes("Kason"), 0.2, 22, False),            # um dos nossos na vítima
    ([*_notes("GMZ")[:N], 0.29, *[0.01] * (N - 1)], _notes("Kason"), 0.2, 22, True),
    ([*_notes("GMZ")[:N], 0.31, *[0.01] * (N - 1)], _notes("Kason"), 0.2, 22, False),
    (_notes("GMZ"), _notes("GMZ"), 0.94, 22, False),                           # a tela parada: a mesma linha
    (_notes("GMZ"), _notes("GMZ", p=0.25), 0.94, 22, False),                   # ... mal lida na primeira metade
    (_notes("GMZ"), _notes("GMZ"), 0.92, 22, True),
    (_notes("GMZ"), _notes("GMZ"), 0.87, 19, False),                           # ... travada 4 s, com o fundo mexendo
    (_notes("GMZ"), _notes("GMZ"), 0.87, 21, True),
    (_notes("GMZ"), _notes("Kason"), 0.87, 19, True),
    (_notes("GMZ"), _notes("Kason"), 0.2, 24, True),
    (_notes("GMZ"), _notes("Kason"), 0.2, 25, False),                          # três vidas: o recorte não é o da última
])
def test_what_the_two_halves_must_show(second, first, same, n, ok):
    lines = _kills(n=2) + [_line(k, 200.0, n=n) for k in range(3)]
    halves = [(ln, second, first, same, 0.0) for ln in lines[-3:]]
    assert _count(_decided(lines, halves)) == ({"Kason": 2, "GMZ": 1} if ok else {"Kason": 2})


def test_who_is_dead_does_not_kill_and_never_six():
    late = [(ln, _notes("GMZ"), _notes("Kason"), 0.2, 0.0) for ln in [_line(k, 200.0, n=22) for k in range(3)]]
    long = [h[0] for h in late]
    assert _count(_decided(_kills(n=2) + _dead(range(3), 190.0, who="GMZ") + long, late)) == {"Kason": 2}
    assert _count(_decided(_kills(n=5) + long, late, cap=False)) == {"Kason": 5}
    # (morre logo depois da kill: a troca de tiros)
    assert _count(_decided(_kills(n=2) + _dead(range(3, 6), 207.0, who="GMZ") + long, late)) == {"Kason": 2, "GMZ": 1}


def test_a_message_of_the_game_is_not_a_kill():
    lines = _kills(n=2) + [_line(k, 200.0, n=22) for k in range(3)]
    halves = [(ln, _notes("GMZ"), _notes("Kason"), 0.2, 0.0) for ln in lines[-3:]]
    last = range(len(lines) - 3, len(lines))
    assert _count(_decided(lines, halves, messages=list(last))) == {"Kason": 2}


def test_the_count_that_closes_drops_the_guess_of_the_last_kill():
    """Com as 5 kills contadas não sobra "provável última kill" (``RoundKills.last_hint``) para o aviso."""
    dead = _dead((0, 1, 2), 200.0, n=22)
    lines = _background() + _four_kills(n=4) + dead + _banner_line(kill={"Atom": 0.39})
    assert _decided(lines).kills.last_hint is not None
    ev = _decided(lines, [(ln, _notes("Spiritz"), _notes(None, "Hotancold"), 0.3, 0.0) for ln in dead])
    assert sum(_count(ev).values()) == 5 and ev.kills.last_hint is None


@pytest.mark.parametrize("gap, ok", [(2.5, False), (-2.5, False), (4.5, False), (-4.5, False), (5.0, True), (-5.0, True)])
def test_the_kill_already_counted_is_the_same(gap, ok):
    long = [_line(k, 200.0, n=22) for k in range(2)]                            # (a 2ª linha: 205,5)
    lines = _kills(n=2) + long + [_line(k, 205.5 + gap, kill={"GMZ": 0.92}) for k in (2, 3, 4)]
    halves = [(ln, _notes("GMZ"), _notes("Kason"), 0.2, 0.0) for ln in long]
    assert _count(_decided(lines, halves)) == {"Kason": 2, "GMZ": 2 if ok else 1}
    other = _kills(n=2) + long + [_line(k, 205.5 + gap, kill={"Spiritz": 0.92}) for k in (2, 3, 4)]
    assert _count(_decided(other, halves)) == {"Kason": 2, "Spiritz": 1, "GMZ": 1}     # (de outro jogador, é outra)


def test_a_late_tile_does_not_count_the_kill_again():
    """A tela atrasa até 4 s (LAG_MAX_S): a kill do GMZ nas telas 0 a 2 e, atrasada e emendada, nas 3 e 4; e a emendada
    em dois grupos de telas, um atrasado."""
    first = _dead(range(3), 200.0) + [_line(k, 205.5, kill={"GMZ": 0.92}) for k in range(3)]
    for lag in (3.5, 4.0):
        long = _dead((3, 4), 200.0 + lag, n=22)
        halves = [(ln, _notes("GMZ"), _notes(None, "Hotancold"), 0.3, 0.0) for ln in long]
        assert _count(_decided(_kills(n=2) + first + long, halves, result="L")) == {"Kason": 2, "GMZ": 1}
    long = _dead((0, 1), 200.0, n=22) + _dead((2, 3), 203.5, n=22)
    halves = [(ln, _notes("GMZ"), _notes(None, "Hotancold"), 0.3, 0.0) for ln in long]
    assert _count(_decided(_kills(n=2) + long, halves, result="L")) == {"Kason": 2, "GMZ": 1}


# ---------------------------------------------------------------- a mesma kill achada por outra regra conta uma vez só

def test_not_twice_with_the_single_tile_kill_that_closes_the_count():
    """CONTA-F: a linha solta que confirma a segunda metade nasce meio segundo antes da hora estimada."""
    dead = _dead(range(4), T - 2.0) + _dead((4,), T - 2.0, n=16)
    loose = _single("Atom", 0.70, tile=3, t=T)
    loose[0].net_all = _notes("Atom", p=0.72)
    lines = _kills(n=3) + dead + loose
    ev = _decided(lines, [(dead[-1], _notes("Atom", p=0.8), _notes(None, "Hotancold"), 0.3, 0.0)])
    assert _count(ev) == {"Kason": 3, "Atom": 1}
    assert any("falta 1" in d for d in KF.round_doubts(ev))


def test_not_twice_with_the_copy_that_was_reborn():
    long = _twice(t=T - 5.5)
    lines = _kills(n=1) + long + [_line(3, T - 5.5, n=10, kill={"GMZ": 0.92}), _line(3, T - 0.5, n=3, kill={"GMZ": 0.92})]
    ev = _decided(lines, [(ln, _notes("GMZ"), _notes("GMZ"), 0.8, 0.0) for ln in long])
    assert _count(ev) == {"Kason": 1, "GMZ": 2}


@pytest.mark.parametrize("n", [16, 19])
def test_not_twice_with_the_last_kill_of_the_banner(n):
    dead = _dead(range(3), BANNER - 5.0) + _dead((3, 4), BANNER - 5.0, n=n)
    lines = _background() + _four_kills(n=3) + dead + _banner_line(t=BANNER - 1.0)
    ev = _decided(lines, [(ln, _notes("Atom"), _notes(None, "Hotancold"), 0.3, 0.0) for ln in dead[-2:]])
    assert _count(ev).get("Atom") == 1


@pytest.mark.parametrize("result, kills", [("L", 2), ("W", 4)])
def test_not_twice_with_the_weak_line_that_opens_the_round(result, kills):
    long = [_line(k, 134.5, n=n) for k, n in ((3, 22), (4, 23))]
    weak = [_line(0, 140.0, pos=1, kill={"Atom": 0.72})]
    lines = long + weak + _dead(range(3), 140.5) + _kills(n=kills)
    ev = _decided(lines, [(ln, _notes("Atom"), _notes(), 0.1, 0.0) for ln in long], result=result)
    assert _count(ev) == _count(_decided(lines, result=result)) and _count(ev)["Atom"] == 1


def test_not_twice_with_the_kill_of_the_learned_nicks():
    long = _dead((0, 1), 245.0, n=18)
    lines = _kills(n=2) + long + _dead((2, 3, 4), 245.0) + [_line(k, 250.5) for k in (2, 3, 4)]
    labeled = [KF.FeedEvent(250.5, "kill", "Atom", 1, 3, lines=tuple(_line(k, 250.5, kill={"Atom": 0.9}) for k in (2, 3, 4)))]
    ev = _decided(lines, [(ln, _notes("Atom"), _notes(None, "Hotancold"), 0.3, 0.0) for ln in long], result="L", labeled=labeled)
    assert _count(ev) == {"Kason": 2, "Atom": 1}


@pytest.mark.parametrize("after", [2.0, 3.5])
def test_not_twice_with_the_kill_found_again_after_the_banner(after):
    """As telas 2 a 4 só acham a kill depois do banner, uma fileira acima (LATE): até 4,5 s depois da hora estimada."""
    long = _dead((0, 1), BANNER - 6.5, n=22)                                    # (a 2ª linha: 1 s antes do banner)
    again = [_line(k, BANNER + after, pos=1, kill={"GMZ": 0.92}) for k in (2, 3, 4)]
    lines = _kills(n=2) + _dead((2,), BANNER - 6.5) + long + again
    ev = _decided(lines, [(ln, _notes("GMZ"), _notes(None, "Hotancold"), 0.3, 0.0) for ln in long], result="L")
    assert _count(ev) == {"Kason": 2, "GMZ": 1}


def test_not_twice_with_the_new_line_after_the_banner():
    long = _dead((0, 1), BANNER - 6.0, n=22)
    lines = (_background() + _kills(n=2) + _dead((2, 3, 4), BANNER - 6.0) + long
             + [_line(k, BANNER + 3.0, kill={"GMZ": 0.92}) for k in (2, 3, 4)])
    ev = _decided(lines, [(ln, _notes("GMZ"), _notes(None, "Hotancold"), 0.3, 0.0) for ln in long])
    assert _count(ev) == {"Kason": 2, "GMZ": 1}


@pytest.mark.parametrize("again, cut, kills", [
    (209.0, True, 1),                                             # (a mesma linha, na grade que volta 1 s depois)
    (None, True, 1), (216.0, True, 2),                            # (a que nasce bem depois é outra)
    (209.0, False, 2),                                            # (sem a troca, a 1ª sumiu aos 208: a hora dela é certa)
])
def test_the_long_line_cut_by_the_change_of_grid_does_not_count_again(again, cut, kills):
    """A morte do Hotancold aos 200 s, e no lugar dela, aos 205,5, a kill do GMZ. A grade troca aos 208 com a linha no ar: a
    hora da kill sai 203, cedo demais, e a mesma linha, que nasce de novo na grade seguinte, contaria outra vez."""
    long = _dead((0, 1, 2), 200.0, n=17)                          # (vista até 208,0)
    halves = [(ln, _notes("GMZ"), _notes(None, "Hotancold"), 0.2, 0.0) for ln in long]
    back = [_line(k, again, n=5, kill={"GMZ": 0.92}) for k in (0, 1, 2)] if again else []
    presence = [[k, a, b] for k in (0, 1, 2) for a, b in (((0.0, 208.0), (209.0, BANNER)) if cut else ((0.0, BANNER),))]
    assert _count(_decided(_kills(n=1) + long + back, halves, presence=presence)) == {"Kason": 1, "GMZ": kills}


def _alone(events=(), feed=(), tiles=(3, 4), score=0.97, **kw):
    """Quantas kills o GMZ ganha de ``_joined_kills`` com a 2ª metade dele em 205,5 nas telas ``tiles``."""
    rk = KF.RoundKills({}, set(), list(events))
    KF._joined_kills(rk, [(205.5, _line(k, 200.0, n=22), "GMZ", score) for k in tiles], list(feed), **kw)
    return rk.kills.get("GMZ", 0)


def _kill(t, who="GMZ", tiles=(0, 1, 2), kind="kill", **kw):
    lines = tuple(_line(k, t, **({"kill": {who: 0.9}} if kind == "kill" else {"victim": {who: 0.9}})) for k in tiles)
    return KF.FeedEvent(t, kind, who, 1, len(tiles), lines=lines, **kw)


@pytest.mark.parametrize("flag", ["late", "solo", "last"])
def test_the_kill_found_again_holds_for_a_whole_line(flag):
    assert _alone([_kill(212.5, **{flag: True})]) == 0
    assert _alone([_kill(213.0, **{flag: True})]) == 1
    assert _alone([_kill(200.5, **{flag: True})]) == 1                          # (antes dela: é outra)
    assert _alone([_kill(212.5)]) == 1


@pytest.mark.parametrize("n, ok", [(18, False), (20, False), (21, True)])
def test_a_frozen_line_already_counted_is_the_same_kill(n, ok):
    """A linha travada na tela já é a kill do GMZ pelos moldes, e a rede só o lê bem na segunda metade."""
    long = [_line(k, 200.0, n=n, kill={"GMZ": 0.92}) for k in range(3)]
    for lost in (0.0, 1.5):                                                     # (com quadros perdidos, a hora vai adiante)
        halves = [(ln, _notes("GMZ", p=0.75), _notes("GMZ", p=0.40), 0.87, lost) for ln in long]
        assert _count(_decided(_kills(n=2) + long, halves)) == {"Kason": 2, "GMZ": 2 if ok else 1}
    # (a linha que já é a kill de outro jogador: a segunda metade é outra)
    other = [_line(k, 200.0, n=n, kill={"Spiritz": 0.92}) for k in range(3)]
    halves = [(ln, _notes("GMZ", p=0.75), _notes("Spiritz"), 0.3, 0.0) for ln in other]
    assert _count(_decided(_kills(n=2) + other, halves)) == {"Kason": 2, "Spiritz": 1, "GMZ": 1}


def test_the_same_line_read_with_another_name_is_one_kill():
    long = _dead((3, 4), 200.0, n=22)
    lines = _kills(n=2) + _dead(range(3), 200.0) + [_line(k, 205.5, kill={"Kason": 0.92}) for k in range(3)] + long
    halves = [(ln, _notes("GMZ", p=0.72), _notes(None, "Hotancold"), 0.3, 0.0) for ln in long]
    assert _count(_decided(lines, halves, result="L")) == {"Kason": 3}
    assert [_alone([_kill(205.5 + d, "Kason")]) for d in (-1.0, 1.0, -1.5, 1.5)] == [0, 0, 1, 1]
    assert _alone([_kill(205.5, "Kason", tiles=(0, 1, 2, 3))]) == 1             # (a tela 3 mostra as duas)
    assert _alone([KF.FeedEvent(205.5, "kill", "Kason", 1, 0)]) == 1            # (sem linha, não se sabe)
    assert _alone([_kill(205.5, "Kason", kind="morte")]) == 1                   # (a troca de tiros)
    # e a segunda metade lida com um nome em duas telas e com outro nas outras duas
    long = _dead(range(4), 200.0, n=22)
    halves = [(ln, _notes(w), _notes(None, "Hotancold"), 0.3, 0.0) for ln, w in zip(long, ("GMZ", "GMZ", "Atom", "Atom"))]
    assert sum(_count(_decided(_kills(n=2) + long, halves)).values()) == 3
    both = [_line(1, 200.0, n=22, pos=1), long[2]]                              # (a tela 1 mostra as duas)
    halves[2:] = [(ln, _notes("Atom"), _notes(None, "Hotancold"), 0.3, 0.0) for ln in both]
    assert _count(_decided(_kills(n=2) + long[:3] + both[:1], halves)) == {"Kason": 2, "GMZ": 1, "Atom": 1}


def test_who_died_on_the_weak_line_that_opens_the_round_does_not_kill():
    weak = [_line(0, 140.0, pos=1, victim={"GMZ": 0.70})]
    long = [_line(k, 200.0, n=22) for k in (3, 4)]
    lines = weak + _dead(range(3), 140.5) + _kills(n=2) + long
    ev = _decided(lines, [(ln, _notes("GMZ"), _notes(), 0.1, 0.0) for ln in long])
    assert ev.kills.opening == ("Gomez", KF.OPD) and "GMZ" in ev.kills.died
    assert _count(ev) == {"Kason": 2}
    assert _alone(opener=_kill(140.0, kind="morte")) == 0
    assert _alone(opener=_kill(140.0, "Atom", kind="morte")) == 1
    assert _alone(opener=_kill(205.0, kind="morte")) == 1                       # (a troca de tiros)
    assert _alone(opener=_kill(140.0)) == 1 and _alone(opener=_kill(205.0)) == 0


def _loose(who="GMZ", dead=None, p=0.9, q=0.9, **kw):
    ln = _line(0, 205.5, **kw)
    ln.net_all = _notes(who, p=p)
    if dead:
        ln.net_all[N + KF.NAMES.index(dead)] = q
    return ln


def test_what_the_loose_line_that_confirms_must_be():
    assert _alone(tiles=(3,)) == 0 and _alone(tiles=(3,), feed=[_loose()]) == 1
    assert _alone(tiles=(3,), feed=[_loose(n=1)]) == 0 and _alone(tiles=(3,), feed=[_loose(n=2)]) == 1
    assert _alone(tiles=(3,), feed=[_loose(dead="Spiritz", q=0.31)]) == 0       # (vítima nossa: não é kill)
    assert _alone(tiles=(3,), feed=[_loose(dead="Spiritz", q=0.29)]) == 1
    # (já contada para outro jogador; na mesma tela e fileira, noutra hora, é outra linha)
    assert _alone([_kill(205.5, "Kason", tiles=(0, 3))], [_loose()], tiles=(3,)) == 0
    assert _alone([_kill(150.0, "Kason", tiles=(0, 3))], [_loose()], tiles=(3,)) == 1


def test_the_loose_line_already_counted_by_the_learned_nicks_does_not_confirm():
    """As linhas dos eventos dos nicks aprendidos são outros objetos: a mesma linha é a mesma tela, hora e fileira."""
    long, loose = _dead((0,), 200.0, n=15), [_line(k, 202.5) for k in (2, 3, 4)]
    for ln in loose:
        ln.net_all = _notes("Atom", p=0.5)
    lines = _kills(n=2) + long + _dead((1,), 200.0) + loose
    halves = [(long[0], _notes("Atom", p=0.72), _notes(None, "Hotancold"), 0.3, 0.0)]
    assert _count(_decided(lines, halves, result="L")) == {"Kason": 2, "Atom": 1}
    labeled = [_kill(202.5, "Spiritz", tiles=(2, 3, 4))]
    assert _count(_decided(lines, halves, result="L", labeled=labeled)) == {"Kason": 2, "Spiritz": 1}


def test_the_kill_taken_out_by_the_color_does_not_come_back():
    """A linha com as duas caixinhas da mesma cor (fogo amigo), lida em 3 telas; nas outras 2 ela está emendada."""
    team = [_line(k, 205.5, kill={"Atom": 0.92}) for k in (2, 3, 4)]
    for ln in team:
        ln.side_apart = 0.0
    long = _dead((0, 1), 200.0, n=22)
    lines = _kills(n=2) + _dead((2, 3, 4), 200.0) + team + long
    halves = [(ln, _notes("Atom", p=0.8), _notes(None, "Hotancold"), 0.3, 0.0) for ln in long]
    assert _count(_decided(lines, halves, result="L")) == {"Kason": 2}
    assert _alone(friendly=[_kill(205.5)]) == 0 and _alone(friendly=[_kill(205.5, "Atom")]) == 1


def test_a_death_of_them_at_the_same_time_takes_it_out():
    """De propósito (``close_counts``): a hora é estimada, e com uma morte deles sem kill nossa ali fica o de antes."""
    long = _dead(range(3), 200.0, n=22)
    ev = _decided(_kills(n=3) + long, [(ln, _notes("GMZ"), _notes(None, "Hotancold"), 0.3, 0.0) for ln in long])
    assert _count(ev) == {"Kason": 3, "GMZ": 1}
    said = {"saiu": {"lista": [], "deles": [[205.0, 0.9]]}, "telas": [], "presenca": []}
    KF.close_counts([MatchMap(1, [ev], name="Bank")], said)
    assert _count(ev) == {"Kason": 3}


# ---------------------------------------------------------------- nunca o primeiro duelo

def test_it_never_opens_the_round():
    long = [_line(k, 120.0, n=22) for k in range(3)]                           # (a 2ª linha: 125,5, antes de todas)
    lines = long + _kills(n=2)
    ev = _decided(lines, [(ln, _notes("Atom"), _notes(), 0.1, 0.0) for ln in long])
    assert _count(ev) == {"Atom": 1, "Kason": 2}
    assert ev.kills.opening == ("Kason", KF.OPK)
    # nem tira do primeiro duelo a kill da conta que a cor confirma (``RoundKills.first_event``)
    first = KF.FeedEvent(120.0, "kill", "GMZ", 1, 1, filled=True, side=1.0)
    spliced = KF.FeedEvent(110.0, "kill", "Atom", 1, 2, filled=True, spliced=(long[0],))
    rk = KF.RoundKills({"GMZ": 1, "Atom": 1, "Kason": 1}, set(), [spliced, first, KF.FeedEvent(150.0, "kill", "Kason", 1, 3)])
    assert rk.first_event() is first


def test_it_does_not_name_the_first_duel_of_the_icons():
    """Os ícones dão uma morte deles em 300,0 e a 1ª linha é a morte do Kason, com a kill do Atom emendada nela: a kill veio
    depois da morte, e o primeiro duelo continua a morte do Kason."""
    from tests.test_icones import _feed, _icon_rows

    feed = [_feed(k, 301.5, victim="Kason") for k in range(3)]
    for ln in feed:
        ln.seen = 14
    icons = {"quadros": _icon_rows([(300.0, {k: 6 for k in range(5)}), (301.5, {0: 1, 1: 3, 2: 2, 3: 0, 4: 4})])}
    joined = {"rede": "x", "lista": [[i, _notes("Atom"), _notes(None, "Kason"), 0.4, 0.0] for i in range(3)]}
    out = []
    for j in (None, joined):
        ev = RoundEvent(t_start=500.0, t_end=503.0, round_no=1, result="W", how="", confidence=1.0, cause="kills")
        KF.decide([MatchMap(1, [ev], name="Clubhouse")], feed, [], icons=icons, joined=j)
        out.append((ev.kills.opening, _count(ev)))
    assert out == [(("Kason", KF.OPD), {}), (("Kason", KF.OPD), {"Atom": 1})]


def test_it_does_not_hide_the_death_the_icons_gave(monkeypatch):
    """A tela do Kason perde a barra em 302,0 (a morte dele, que o feed não deu) e a 1ª linha é a morte do Hotancold em
    305,0. A kill emendada dele, de antes, não diz que os ícones erraram quem morreu."""
    from tests.test_icones import _feed, _icon_rows

    monkeypatch.setattr(KF, "you_owners", lambda *_a: {2: "Kason"})
    long = [_feed(k, 290.0) for k in (0, 1)]
    for ln in long:
        ln.seen = 22
    feed = long + [_feed(k, 305.0, victim="Hotancold") for k in (0, 1, 3)]
    rows = _icon_rows([(302.0, {0: 1, 1: 3, 2: 2, 3: 0, 4: 2}), (305.0, {0: 3, 1: 0, 2: 1, 3: 4, 4: 1})], lost=(2, 302.5))
    out = []
    for joined in (None, {"rede": "x", "lista": [[i, _notes("Kason"), _notes(), 0.4, 0.0] for i in (0, 1)]}):
        ev = RoundEvent(t_start=500.0, t_end=503.0, round_no=1, result="W", how="", confidence=1.0, cause="kills")
        KF.decide([MatchMap(1, [ev], name="Clubhouse")], feed, [], icons={"quadros": rows}, joined=joined)
        out.append((ev.kills.opening, _count(ev)))
    assert out == [(("Kason", KF.OPD), {}), (("Kason", KF.OPD), {"Kason": 1})]


def test_it_does_not_hide_the_first_death_of_the_wiped_team():
    """Round perdido por eliminação: a morte do Kason em 140, que só a rede leu, é a 1ª do round (``_wiped_lines``), e a
    kill emendada do Atom em 125,5 não a tira do primeiro duelo."""
    early = [_line(k, 140.0, n=9) for k in range(3)]
    for ln in early:
        ln.net_all = _notes(None, "Kason", p=0.6)
        ln.net_p = np.array(ln.net_all)
    long = [_line(k, 120.0, n=22) for k in (3, 4)]
    lines = long + early + _kills("Spiritz", n=2)
    ev = _decided(lines, [(ln, _notes("Atom"), _notes(), 0.3, 0.0) for ln in long], result="L")
    assert _count(ev) == {"Spiritz": 2, "Atom": 1}
    assert ev.kills.opening == _decided(lines, result="L").kills.opening == ("Kason", KF.OPD)


def test_the_doubt_does_not_point_to_the_line_the_learned_nicks_counted():
    long = [_line(k, 200.0, n=22) for k in range(3)]
    first = replace(_kill(200.0, "Spiritz"), lines=tuple(_line(k, 200.0, n=22, kill={"Spiritz": 0.9}) for k in range(3)))
    says = []
    for kills, halves in ((3, ()), (2, [(ln, _notes("GMZ"), _notes(), 0.3, 0.0) for ln in long])):
        says.append(" ".join(KF.round_doubts(_decided(_kills(n=kills) + long, halves, labeled=[first]))))
    assert all("falta 1" in s for s in says)
    assert "o tempo de duas" in says[0] and "o tempo de duas" not in says[1]


def test_the_doubt_does_not_point_to_the_line_already_counted():
    says = []
    for kills, joined in ((3, False), (2, True)):                              # 4 kills contadas nos dois: falta 1
        lines = _kills(n=kills) + _twice()
        halves = [(ln, _notes("GMZ"), _notes("GMZ"), 0.8, 0.0) for ln in lines[-3:]] if joined else ()
        says.append(" ".join(KF.round_doubts(_decided(lines, halves))))
    assert all("falta 1" in s for s in says)
    assert "o tempo de duas" in says[0] and "o tempo de duas" not in says[1]


# ---------------------------------------------------------------- a morte na linha da própria kill

def _event(kind, tiles, pos=0, t=50.0, who="Hotancold"):
    lines = [_line(k, b, pos=pos, victim={who: 0.9}) if kind == "morte" else _line(k, b, pos=pos, kill={who: 0.9})
             for k, b in ((x if isinstance(x, tuple) else (x, t)) for x in tiles)]
    return KF.FeedEvent(t, kind, who, 1, len(lines), lines=tuple(lines))


def _extra(kill, dead):
    rk = KF.RoundKills({kill.who: 1}, set(), [kill])
    KF._add_extra(rk, [dead])
    return rk.died


def test_a_death_on_the_line_of_the_players_own_kill_is_not_a_death():
    kill = _event("kill", range(4))
    # Packer 1/6 Labs round 3: "Hotancold.100T -> Vulspur" em 5 telas, lida como a morte dele em 3, na mesma fileira
    assert _extra(kill, _event("morte", (0, 1, 7))) == set()
    # menos da metade das linhas em comum
    assert _extra(kill, _event("morte", (0, 7, 8))) == {"Hotancold"}
    # a troca de tiros: as duas linhas entram no mesmo quadro, uma em cima da outra (C9 29/5 Fortress round 6, o Atom)
    assert _extra(kill, _event("morte", (0, 1, 2), pos=1)) == {"Hotancold"}
    # a linha da kill de outro jogador nosso é outra coisa: fica como antes
    assert _extra(_event("kill", range(4), who="Kason"), _event("morte", (0, 1, 7))) == {"Hotancold"}


def test_a_death_on_the_weak_line_that_opens_the_round_is_not_a_death():
    """A kill do Atom em 140 é a linha fraca que abre o round (``order_only``): os nicks aprendidos leem a morte dele nela."""
    lines = [_line(0, 140.0, pos=1, kill={"Atom": 0.70})] + _dead(range(3), 140.5) + _kills(n=2)
    for pos, died in ((1, set()), (2, {"Atom"})):                               # (noutra fileira, é outra linha)
        labeled = [KF.FeedEvent(140.0, "morte", "Atom", 1, 1, lines=(_line(0, 140.0, pos=pos, victim={"Atom": 0.9}),))]
        ev = _decided(lines, labeled=labeled)
        assert ev.kills.opening == ("Atom", KF.OPK) and set(ev.kills.died) == {"Hotancold"} | died
    rk = KF.RoundKills({}, set(), [])
    KF._add_extra(rk, [_kill(140.0, kind="morte")], opener=_kill(140.0, kind="morte"))
    assert rk.died == {"GMZ"}                                                   # (só a kill dele)
