"""Os jogadores voltam em outra ordem na grade (0.17.58): a régua do feed de cada tela era a de outro jogador, e a mesma linha
contou duas vezes numa tela e nenhuma noutra (Packer 12/17 Lair round 11).

- ``killfeed._cut_lines``: a linha cortada em duas fileiras, numa tela ou em mais, é uma só;
- ``killfeed._own_trade``: a linha com "YOU" na tela do próprio jogador é a dele;
- ``killfeed._Recheck``: a tela que volta mede a régua de novo, e só muda se ela é a de outra tela; a que trocou pode voltar."""

from __future__ import annotations

import copy
import gzip
import json
from pathlib import Path

import numpy as np
import pytest

from r6rounds import killfeed as KF
from r6rounds import momentos as M
from r6rounds import oponente as OP
from r6rounds.rounds import MatchMap, RoundEvent
from tests.test_killfeed import _feed_lines
from tests.test_killfeed_curta import _net


# ---------------------------------------------------------------- o round de verdade

def _case(name: str) -> list:
    """As linhas do feed da grade de um round de live de treino, com a nota da rede e o lado pela cor."""
    with gzip.open(Path(__file__).parent / "data" / "feed_troca_de_lugar.json.gz", "rt", encoding="utf-8") as fh:
        rows = json.load(fh)[name]
    out = []
    for d in rows:
        ln = KF.Line.from_dict(d)
        if "alt" in d:
            ln.alt, ln.alt_net = KF.Line.from_dict({**d, "obs": d["alt"]}).obs, d["alt_net"]
        ln.net_p, ln.net_all, ln.side_apart = d.get("net_p"), d.get("net_all"), d.get("lado")
        out.append(ln)
    return out


def _lair(lines_):
    ev = RoundEvent(t_start=8893.0, t_end=8896.0, round_no=11, result="L", how="", confidence=1.0, cause="kills")
    KF.decide([MatchMap(1, [ev], name="Lair")], lines_)
    return ev.kills


def _kills(rk) -> list[tuple]:
    return [(e.t, e.who, e.count) for e in rk.events if e.kind == "kill"]


def test_the_line_cut_in_two_and_the_line_that_says_you():
    """Packer 12/17 Lair round 11 (o analista: GMZ 1 e Hotancold 2). "GMZ -> Kixa" (8876) enchia duas fileiras da tela 0, com a
    régua do jogador que estava nela antes, e contava duas vezes; "Hotancold -> Packer" (8893,5) só a tela 3 lia, e na do próprio
    Hotancold a linha diz "YOU"."""
    rk = _lair(_case("packer_12_17_lair_r11"))
    assert rk.kills == {"GMZ": 1, "Hotancold": 2} and rk.died == set(KF.NAMES) and rk.opening == ("Spiritz", "OPD")
    assert _kills(rk) == [(8867.5, "Hotancold", 1), (8876.0, "GMZ", 1), (8893.5, "Hotancold", 1)]


def _half(lines_, pos: int, tile: int = 0) -> KF.Line:
    return next(x for x in lines_ if x.tile == tile and x.birth == 8876.0 and x.obs[0].pos == pos)


def _shorter(ln, late: int = 0, early: int = 0) -> None:
    """A trilha vista ``late`` quadros depois e perdida ``early`` quadros antes."""
    ln.birth, ln.seen = ln.birth + 0.5 * late, ln.seen - late - early
    ln.obs = ln.obs[late:][:ln.seen]


@pytest.mark.parametrize("pos, late, early", [(0, 1, 0), (1, 1, 0), (0, 0, 1), (1, 0, 1), (0, 0, 5), (1, 1, 3)])
def test_the_two_halves_are_not_seen_in_the_same_frames(pos, late, early):
    """Na Packer 12/17, das linhas que a tela 0 cortou, menos da metade nasce e some no mesmo quadro nas duas fileiras."""
    lines_ = _case("packer_12_17_lair_r11")
    _shorter(_half(lines_, pos), late, early)
    assert _lair(lines_).kills == {"GMZ": 1, "Hotancold": 2}


def test_the_other_tiles_lose_the_line_before():
    lines_ = _case("packer_12_17_lair_r11")
    for ln in [x for x in lines_ if x.birth == 8876.0 and x.tile in (3, 6)]:
        _shorter(ln, early=2)
    assert _lair(lines_).kills == {"GMZ": 1, "Hotancold": 2}


@pytest.mark.parametrize("tiles", [(2,), (1, 2)])
def test_the_same_line_cut_on_more_than_one_tile(tiles):
    """Três telas da Packer 12/17 estavam com a régua de outro jogador: se duas cortam a mesma linha, a conta normal já dá 2."""
    lines_ = _case("packer_12_17_lair_r11")
    halves = [_half(lines_, 0), _half(lines_, 1)]
    lines_ = [x for x in lines_ if not (x.birth == 8876.0 and x.tile in tiles)]
    for tile in tiles:
        for ln in map(copy.deepcopy, halves):
            ln.tile = tile
            lines_.append(ln)
    assert _lair(lines_).kills == {"GMZ": 1, "Hotancold": 2}


@pytest.mark.parametrize("read", [True, False])
def test_two_lines_in_the_other_tiles_are_a_double_kill(read):
    """A mesma tela 0 com as duas fileiras, mas as outras com duas linhas também, mesmo sem ler quem matou na 2ª: é kill dupla de
    verdade."""
    lines_ = _case("packer_12_17_lair_r11")
    for ln in [x for x in lines_ if x.birth == 8876.0 and x.tile in (3, 6)]:
        up = copy.deepcopy(ln)
        up.obs = [KF.Obs(o.t, o.pos + 1, o.names, o.you) for o in up.obs]
        if not read:
            up.net_all = [0.1] * len(up.net_all)
        lines_.append(up)
    assert _lair(lines_).kills["GMZ"] == 2


def test_the_kill_needs_the_death_of_the_same_player_on_his_own_screen():
    """Sem a linha "Packer -> YOU" embaixo, ou sem o "YOU" na de cima, a tela 6 não diz quem matou: na dúvida não conta."""
    lines_ = _case("packer_12_17_lair_r11")
    dead = [x for x in lines_ if x.tile == 6 and x.birth == 8894.0 and x.obs[0].pos == 0]
    assert len(dead) == 1
    assert _lair([x for x in lines_ if x is not dead[0]]).kills["Hotancold"] == 1
    lines_ = _case("packer_12_17_lair_r11")
    for ln in [x for x in lines_ if x.tile == 6 and x.birth == 8894.0 and x.obs[0].pos == 1]:
        ln.obs = [KF.Obs(o.t, o.pos, o.names, (*o.you[:2], 0.30, o.you[3])) for o in ln.obs]
    assert _lair(lines_).kills["Hotancold"] == 1


@pytest.mark.parametrize("names, shown", [(("?", "Kixa.4FUN"), "Kixa.4FUN"), (("Vulspur.4FUN", "Kixa.4FUN"), "?"),
                                          (("?", "?"), "?")])
def test_the_name_read_for_one_of_the_two_halves(names, shown):
    """Na leitura gravada, a kill contada em dobro tinha dois lances, um deles sem nome: a kill única fica com o nome lido."""
    lines_ = [KF.Line(k, 8876.0, 11, [KF.Obs(8876.0, 0, [], (0.0, False, 0.0, False))]) for k in range(4)]
    rk = KF.RoundKills({}, set(), [], moments=[M.Moment("GMZ", M.KILL, "1:00", 8876.0, "", OP.Ask(lines_))])
    match = MatchMap(1, [RoundEvent(8893.0, 8896.0, 11, "L", "", 0.9, kills=rk)], name="Lair")
    OP.fill([match], {"linhas": [{"tela": k, "t": 8876.0, "n": 11, "obs": [[8876.0, 0]]} for k in range(4)],
                      OP.KEY: {"lances": [[0, 11, "kill", "GMZ", at, name] for at, name in zip(([0, 1], [2, 3]), names)]}})
    assert rk.moments[0].opponent == shown


# ---------------------------------------------------------------- _cut_lines, _own_line

def _line(tile, t, rows=(0,), n=11, kill=None, victim=None, p=0.97, you=(0.3, 0.0, 0.3, 0.0), names=0.2):
    obs = [KF.Obs(t + 0.5 * i, rows[min(i, len(rows) - 1)], [(names, True, names, True)] * len(KF.NAMES), you)
           for i in range(min(n, KF.KEEP_OBS))]
    ln = KF.Line(tile, t, n, obs)
    ln.net_all = _net(kill, victim, p=p)
    return ln


def _cut(others, up=None, low=None) -> set[int]:
    """A tela 0 com as duas metades (0: a de cima; 1: a de baixo, que a rede lê pior) e as linhas ``others`` das outras."""
    a = _line(0, **{"t": 250.0, "rows": (1,), "kill": "GMZ", **(up or {})})
    b = _line(0, **{"t": 250.0, "rows": (0,), "kill": "GMZ", "p": 0.85, **(low or {})})
    return KF._cut_lines([a, b, *others])


def test_one_line_alone_on_two_other_tiles_is_one_line():
    alone = [_line(k, 250.0, kill="GMZ") for k in (2, 3)]
    assert _cut(alone) == {1}
    assert _cut(alone, up={"p": 0.5}) == {0}                        # fica a metade que a rede lê melhor
    assert _cut([_line(k, 250.0 + 0.5 * k, kill="GMZ") for k in (1, -1)]) == {1}       # meio segundo antes ou depois
    assert _cut(alone, low={"t": 250.5, "n": 8}) == _cut(alone, up={"t": 250.5, "n": 5}) == {1}
    assert _cut([_line(k, 250.0, kill="GMZ", n=6) for k in (2, 3)]) == {1}             # as outras perdem a linha antes
    # (a linha de antes, duas fileiras acima, não encosta)
    assert _cut([_line(k, t, rows=r, n=n, kill="GMZ") for k in (2, 3) for t, r, n in ((250.0, (0,), 11), (249.0, (2,), 13))]) == {1}


@pytest.mark.parametrize("others, up, low", [
    ([(2, {})], {}, {}),                                                            # uma tela só
    ([(2, {}), (3, {"kill": "Atom"})], {}, {}),                                     # a outra lê outro nome
    ([(2, {}), (3, {"n": KF.SOLO_SEEN - 1})], {}, {}),                              # ... ou mal viu a linha
    ([(2, {}), (3, {})], {"rows": (1, 1, 2)}, {}),                                  # uma sobe e a outra fica
    ([(2, {}), (3, {})], {"rows": (2,)}, {}),                                       # outra linha no meio
    ([(2, {}), (3, {})], {}, {"t": 251.0}),                                         # a 2ª nasce 1 s depois
    ([(2, {}), (3, {})], {}, {"kill": "Atom"}),                                     # duas kills de dois nossos
    ([(2, {}), (3, {}), (2, {"rows": (1,)}), (3, {"rows": (1,)})], {}, {}),         # as outras também mostram duas
    ([(2, {}), (3, {}), (2, {"rows": (1,), "kill": None})], {}, {}),                # ... mesmo sem ler o nome na 2ª
])
def test_what_is_not_one_line_cut_in_two(others, up, low):
    assert _cut([_line(k, 250.0, **{"kill": "GMZ", **kw}) for k, kw in others], up, low) == set()


def test_you_is_the_player_who_owns_the_screen():
    """As notas do Lair round 11: a morte, nítida e embaixo; a kill, apagando em cima dela."""
    w = KF.NAMES.index("Hotancold")
    dead = _line(6, 250.0, victim="Hotancold", you=(0.97, 1.0, 0.2, 0.0))
    kill = _line(6, 250.0, rows=(1,), kill="Hotancold", p=0.14, you=(0.2, 0.0, 0.47, 1.0), names=0.33)
    kill.net_all[KF.NAMES.index("GMZ")] = 0.55
    assert KF._own_line(dead, w, True) and KF._own_line(kill, w, False)
    # a rede vê outro nosso com certeza, ou nem um resto dele; um nome nosso quase tão bem lido; o "YOU" fraco na morte
    sure = copy.deepcopy(kill)
    sure.net_all[KF.NAMES.index("GMZ")] = KF.OTHER_NET
    assert not KF._own_line(sure, w, False) and not KF._own_line(kill, KF.NAMES.index("Atom"), False)
    assert not KF._own_line(_line(6, 250.0, rows=(1,), kill="Hotancold", you=(0.2, 0, 0.47, 1.0), names=0.40), w, False)
    assert not KF._own_line(_line(6, 250.0, victim="Hotancold", you=(0.7, 1.0, 0.2, 0.0)), w, True)


# ---------------------------------------------------------------- a régua medida de novo

RECTS = ((10, 180, 626, 352), (648, 180, 626, 352))
OLD, NEW = (572, 103.75, 9.5), (601, 95.75, 11.0)           # as réguas de dois jogadores


class _Nothing:
    rows: list = []
    reads: list = []

    def __getattr__(self, name):
        return lambda *a, **k: None


class _Tile:
    def __init__(self, rect):
        self.rect = rect


class _Tracker:
    fixed = None

    def __init__(self, shown):
        self.shown = shown

    def update(self, frame):
        return [_Tile(RECTS[k]) for k in self.shown[0]]


def _run(monkeypatch, parts, recheck=True):
    """A passada do feed com duas telas: a 1 sempre na grade, com a régua NEW; a 0 nos trechos ``parts`` (início, fim, régua,
    linhas do feed em cada quadro, da de baixo para cima, e True no fim se é o texto parado de um menu)."""
    shown = [()]
    search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=lambda fr: _Tracker(shown), cards=_Nothing(),
                               log=lambda *a: None)
    search.objective, search.icons, search.clock = _Nothing(), _Nothing(), _Nothing()
    monkeypatch.setattr(search, "_relook", lambda *a: None)
    monkeypatch.setattr(search, "_lost", lambda *a: [])
    if not recheck:
        monkeypatch.setattr(search, "_recheck", lambda *a: None, raising=False)
    back = np.random.default_rng(7).integers(60, 90, (352, 626, 3), dtype=np.uint8)

    def tile(ruler, rows):
        img = back.copy()
        xr, yb, pitch = ruler
        _feed_lines(img, xr + 4, [int(round(yb - 1.25 - r * pitch)) for r in range(rows)])
        return img

    def frames(segments, n):
        for i in range(int(2 * segments[n][1])):
            t = i / 2
            part = next((p for p in parts if p[0] <= t < p[1]), None)
            frame = np.zeros((1080, 1920, 3), np.uint8)
            shown[0] = (0, 1) if part else (1,)
            for k, (ruler, rows) in ((1, (NEW, 1 if t % 20 < 6 else 0)), *([(0, part[2:4])] if part else [])):
                x, y, w, h = RECTS[k]
                still = k == 0 and len(part) > 4
                frame[y:y + h, x:x + w] = tile(ruler, rows if t % 20 < 6 or still else 0)
            yield t, frame

    monkeypatch.setattr(search, "_frames", frames)
    search.run([(0.0, parts[-1][1])])
    return search


def _near(geo, ruler) -> bool:
    return abs(geo[0] - ruler[0]) <= 2 and abs(geo[1] - ruler[1]) <= 1.5


def test_the_tile_that_comes_back_with_another_player_is_measured_again(monkeypatch):
    """A tela 0 some por 60 s e volta com outro jogador: ela vira uma tela nova desde a volta, com a régua dele, e nenhuma linha
    de depois da volta fica na régua de antes. A outra tela não muda."""
    search = _run(monkeypatch, [(0.0, 120.0, OLD, 3), (180.0, 330.0, NEW, 3)])
    data = KF.to_readings(search)
    zero = next(f for f in search.feeds if f.first == RECTS[0] and f.swap is None)
    one = next(f for f in search.feeds if f.first == RECTS[1])
    new = [f for f in search.feeds if f.swap is not None]
    assert len(search.feeds) == 3 and [f.swap for f in new] == [[zero.index, 180.0]]
    assert _near(zero.geo, OLD) and _near(new[0].geo, NEW) and _near(one.geo, NEW)
    # (depois da volta, a tela 0 e a 1 mostram as mesmas linhas de baixo, nas mesmas horas)
    born = {i: [ln.birth for ln in search.lines if ln.tile == i and ln.obs[0].pos == 0] for i in range(3)}
    assert max(born[zero.index]) < 120 and min(born[new[0].index]) == 180.0
    assert set(born[new[0].index]) == {t for t in born[one.index] if t >= 180.0}
    # as leituras guardam a troca, e a decisão a vê
    assert [t.get("regua_de_novo") for t in data["telas"]].count([zero.index, 180.0]) == 1
    assert {ln.tile: ln.swap for ln in KF.from_readings(data)}[new[0].index] == (zero.index, 180.0)


def test_the_player_who_only_watched_another_game_gets_his_ruler_back(monkeypatch):
    """A tela volta mostrando o feed de outro (o jogador assistindo ao jogo de alguém) por 2 minutos e, sem sumir, volta ao dele:
    ela segue medida depois da troca, e as linhas dele saem na régua dele, como se nada tivesse mudado."""
    parts = [(0.0, 120.0, OLD, 3), (180.0, 300.0, NEW, 3), (300.0, 600.0, OLD, 3)]
    with monkeypatch.context() as m:
        search = _run(m, parts)
    with monkeypatch.context() as m:
        plain = _run(m, parts, recheck=False)
    mine = [f for f in search.feeds if f.first == RECTS[0]]
    assert [_near(f.geo, r) for f, r in zip(mine, (OLD, NEW, OLD))] == [True] * 3 and mine[-1].swap[0] == mine[1].index

    def born(s):
        return [(ln.birth, ln.obs[0].pos, ln.seen) for ln in s.lines if s.feeds[ln.tile].first == RECTS[0] and ln.birth >= 300]

    assert sorted(born(search)) == sorted(born(plain)) and len(born(plain)) == 45


def test_the_same_player_back_changes_nothing(monkeypatch):
    parts = [(0.0, 120.0, OLD, 3), (180.0, 330.0, OLD, 3)]
    with monkeypatch.context() as m:
        search = _run(m, parts)
    with monkeypatch.context() as m:
        plain = _run(m, parts, recheck=False)
    one, other = KF.to_readings(search), KF.to_readings(plain)
    assert {k: one[k] for k in ("telas", "linhas", "presenca")} == {k: other[k] for k in ("telas", "linhas", "presenca")}
    assert len(search.feeds) == 2 and all(f.again is None and not f.gone for f in search.feeds)


@pytest.mark.parametrize("wrong, menu", [(NEW, (True,)), ((545, 87.75, 9.5), ())])
def test_what_is_on_the_tile_is_not_the_feed_of_another_player(monkeypatch, wrong, menu):
    """Entre dois mapas a tela volta no menu do jogo, com o texto parado no mesmo lugar (Liquid 11/3, começo do Kafe: em 40 s já
    dava uma régua que não existe), ou com linhas numa régua que não é a de tela nenhuma: a dela não muda."""
    parts = [(0.0, 120.0, OLD, 3), (180.0, 300.0, wrong, 3, *menu), (300.0, 600.0, OLD, 3)]
    with monkeypatch.context() as m:
        search = _run(m, parts)
    with monkeypatch.context() as m:
        plain = _run(m, parts, recheck=False)
    one, other = KF.to_readings(search), KF.to_readings(plain)
    assert len(search.feeds) == 2 and {k: one[k] for k in ("telas", "linhas")} == {k: other[k] for k in ("telas", "linhas")}


def test_a_short_return_waits_for_the_next_one(monkeypatch):
    """A tela volta por 10 s, com poucas linhas para dizer de quem é a régua, some de novo e fica: a troca vale desde a primeira
    volta. Com o jogador de antes nesses 10 s, só desde a segunda."""
    with monkeypatch.context() as m:
        search = _run(m, [(0.0, 120.0, OLD, 3), (180.0, 183.0, NEW, 3), (240.0, 390.0, NEW, 3)])
    assert [f.swap for f in search.feeds if f.swap] == [[0, 180.0]]
    with monkeypatch.context() as m:
        search = _run(m, [(0.0, 120.0, OLD, 3), (180.0, 183.0, OLD, 3), (240.0, 390.0, NEW, 3)])
    assert [f.swap[1] for f in search.feeds if f.swap] == [240.0]


def _again(old, rows) -> KF._Recheck:
    feed = KF._TileFeed(0, RECTS[0], [])
    feed.geo = old
    new = KF._Recheck(feed, 0.0)
    new.found = [(int(round(yb - 1.25 - (i % 2) * pitch * (ruler != old))), xr - 140, xr + 2)      # (a de fora, em duas fileiras)
                 for ruler, n in rows for xr, yb, pitch in [ruler] for i in range(n)]
    new.right_lines = len(new.found)
    new.compare()
    return new


def test_few_lines_do_not_change_the_ruler():
    """Com poucas linhas a medida pode sair fora, mas a maior parte delas cai na régua da tela: é a mesma. Meio a meio não diz
    nada, e sem saber com CAL_LINES fica a de sempre."""
    old, off = (600, 95.75, 11.0), (580, 99.75, 11.0)
    new = _again(old, [(old, 18), (off, 13)])
    assert KF.measure(new.found, 626)[0] == off[0] and new.same
    new = _again(old, [(old, 14), (off, 17)])
    assert not new.same and not new.other and not new.calibrate(final=True)
    assert _again(old, [(old, 70), (off, 85)]).same
    assert _again(old, [(old, 2), (OLD, 30)]).other
    # Packer 5/24 (555 em vez de 568, com 30 linhas): a borda de antes do ícone de operador é a mesma régua; a de outro jogador,
    # no mesmo lugar e 4 px abaixo, não
    assert _again(OLD, [(OLD, 10), ((560, 103.75, 9.5), 20)]).same
    assert _again(OLD, [(OLD, 2), ((560, 107.75, 8.7), 28)]).other


# ---------------------------------------------------------------- de quem é o "YOU" quando a tela troca

def _named(tile, t, who, swap=None):
    names = [(0.2, True, 0.95 if w == who else 0.2, True) for w in KF.NAMES]
    ln = KF.Line(tile, t, 11, [KF.Obs(t, 0, names, (0.3, 0.0, 0.3, 0.0))] * 3)
    ln.swap = swap
    return ln


def _grid(own: dict, swap=None, times=(0.0,), n=12):
    """``n`` linhas de cada nosso em cada tela por trecho (``times``); em ``own`` (trecho, tela) o dono, que nunca aparece nela.
    ``swap``: tela -> a que ela era, do 2º trecho em diante."""
    out = []
    for k, t0 in enumerate(times):
        for tile in range(4):
            for who in KF.NAMES:
                if own.get((k, tile)) != who:
                    i = swap.get(tile, tile) if swap and k else tile
                    out += [_named(i, t0 + j, who, (tile, t0) if i != tile else None) for j in range(n)]
    return out


def test_you_has_one_owner_in_each_stretch_of_the_tile():
    """O Hotancold sai da tela 1 para a 2 entre dois mapas. Com a régua medida de novo, a tela 1 é dele só até ali, e a nova é
    outra tela; a que lê mal um nome só (4 de 24 vezes) não passa por dona dele."""
    own = {(0, 1): "Hotancold", (1, 2): "Hotancold"}
    lines_ = _grid(own, {1: 7, 2: 8}, (0.0, 1000.0))
    assert KF.you_owners(lines_) == {1: "Hotancold", 8: "Hotancold"}
    bad = [ln for ln in lines_ if not (ln.tile == 3 and ln.obs[0].names[KF.NAMES.index("Kason")][2] > 0.9)]
    bad += [_named(3, 5.0, "Kason")] * 4
    assert 3 not in KF.you_owners(bad)
    # sem troca na live, a conta é a de sempre
    assert KF.you_owners(_grid({(0, 1): "Hotancold"})) == {1: "Hotancold"}
