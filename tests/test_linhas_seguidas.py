"""Duas kills seguidas na mesma fileira do kill feed viram uma linha só no rastreio: a 2ª sai da segunda metade dela
(``feedalt.joined_reading`` e ``killfeed._joined_kills``). E a morte lida na linha da própria kill (``_own_kill``).

Os recortes de ``data/feed_emendas.npz`` são de verdade: 5F 2/8 Chalet round 5 (duas kills seguidas do GMZ, 3 telas), uma linha
parada na tela (5F 2/8) e C9 29/5 Fortress round 8 (a kill do Atom no lugar da morte do Kason, 2 telas) e round 9."""

from __future__ import annotations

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


def _decided(lines, halves=(), result="W", single=False, rounds=((BANNER, "W"),), labeled=None, messages=None, cap=True):
    """O round (o último de ``rounds``) decidido, com ``halves`` = [(linha longa, notas da 2ª metade, da 1ª, semelhança,
    segundos perdidos)]."""
    at = {id(ln): i for i, ln in enumerate(lines)}
    joined = {"rede": "x", "lista": [[at[id(ln)], *rest] for ln, *rest in halves]} if halves else None
    evs = [RoundEvent(t_start=t, t_end=t + 3, round_no=k, result=r, how="", confidence=1.0, cause="kills")
           for k, (t, r) in enumerate(rounds, 1)]
    if len(evs) == 1:
        evs[0].result = result
    maps = [MatchMap(1, evs, name="Bank")]
    KF.decide(maps, lines, single=single, joined=joined, labeled=labeled, messages=messages)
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


@pytest.mark.parametrize("gap, ok", [(2.5, False), (-2.5, False), (4.0, True), (-4.0, True)])
def test_the_kill_already_counted_is_the_same(gap, ok):
    long = [_line(k, 200.0, n=22) for k in range(2)]                            # (a 2ª linha: 205,5)
    lines = _kills(n=2) + long + [_line(k, 205.5 + gap, kill={"GMZ": 0.92}) for k in (2, 3, 4)]
    halves = [(ln, _notes("GMZ"), _notes("Kason"), 0.2, 0.0) for ln in long]
    assert _count(_decided(lines, halves)) == {"Kason": 2, "GMZ": 2 if ok else 1}
    other = _kills(n=2) + long + [_line(k, 205.5 + gap, kill={"Spiritz": 0.92}) for k in (2, 3, 4)]
    assert _count(_decided(other, halves)) == {"Kason": 2, "Spiritz": 1, "GMZ": 1}     # (de outro jogador, é outra)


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
