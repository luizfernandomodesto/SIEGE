"""As linhas do kill feed que entram enquanto a grade troca de tamanho ou uma tela enche a janela (0.17.60).

As linhas de ``data/feed_troca_de_grade.json.gz`` são as de dois rounds de verdade, com as notas da rede e os trechos em que cada
tela esteve na grade:
- FaZe 5/3 Chalet round 2: a lista de canais do Discord fica aberta por 5 s, e nela entram "Kason.100T -> cyber" (relógio 1:02) e
  "soulz1 -> Kason.100T" (1:01).
- Tryout 5/5 Nighthaven Labs round 1: a tela do GMZ enche a janela dos 11327 aos 11334 s, e "Yuzus.Falcon -> GMZ.100T" entra
  1 s antes do banner (11330); as 5 telas voltam com ela no feed."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import numpy as np
import pytest

from r6rounds import feedalt as FA
from r6rounds import killfeed as KF
from r6rounds import momentos as M
from r6rounds import regua as R
from r6rounds.layout import LayoutTracker
from r6rounds.rounds import MatchMap, RoundEvent
from tests.test_killfeed_curta import _solo
from tests.test_killfeed_tela_pequena import _faint
from tests.test_killfeed_troca_e_resto import _many, _row
from tests.test_layout_scoreboard import FIVE, WHOLE, _grid

DATA = Path(__file__).parent / "data" / "feed_troca_de_grade.json.gz"


def _case(name: str) -> tuple[list[KF.Line], list]:
    with gzip.open(DATA, "rt", encoding="utf-8") as fh:
        case = json.load(fh)[name]
    out = []
    for d in case["linhas"]:
        ln = KF.Line.from_dict(d)
        if "alt" in d:
            ln.alt, ln.alt_net = KF.Line.from_dict({**d, "obs": d["alt"]}).obs, d["alt_net"]
        ln.net_p, ln.net_all = d.get("net_p"), d.get("net_all")
        out.append(ln)
    return out, case["presenca"]


def _decided(lines_, rounds, presence=None):
    """O último round de ``rounds`` (número, banner, resultado, causa)."""
    evs = [RoundEvent(t_start=t, t_end=t + 3, round_no=n, result=result, how="", confidence=1.0, cause=cause)
           for n, t, result, cause in rounds]
    KF.decide([MatchMap(1, evs, name="Chalet")], lines_, presence=presence)
    return evs[-1].kills


def _seen(rk, kind, who):
    return [e.t for e in rk.events if e.kind == kind and e.who == who]


# ---------------------------------------------------------------- os rounds de verdade

def test_the_lines_of_a_grid_that_lasted_three_seconds_count():
    """Kason saía com 0 kills, e a morte dele só completada pela eliminação, sem hora. As 4 telas de 504 px mostram as duas linhas
    por 3 s, até a lista de canais fechar: nenhuma chegava aos 10 quadros que a leitura das telas juntas pedia."""
    lines_, presence = _case("faze_chalet_r2")
    rk = _decided(lines_, [(1, 3351.5, "W", "kills"), (2, 3564.5, "L", "kills")], presence)
    assert rk.kills == {"Atom": 1, "Kason": 1} and rk.died == set(KF.NAMES)
    assert _seen(rk, "kill", "Kason") == [3552.5] and _seen(rk, "morte", "Kason") == [3553.0]


def test_the_line_on_the_air_when_the_tiles_come_back_counts():
    """O GMZ saía vivo: nas 5 telas a linha "nasce" 4,5 s depois do banner, e a hora dela é a do sumiço menos uma vida."""
    lines_, presence = _case("tryout_labs_r1")
    rk = _decided(lines_, [(1, 11330.0, "L", "objetivo")], presence)
    assert rk.kills == {"GMZ": 2} and "GMZ" in rk.died
    assert [11329.0 <= t <= 11331.5 for t in _seen(rk, "morte", "GMZ")] == [True]


# ---------------------------------------------------------------- a linha cortada pela troca de grade

def _cut(n=6, kind="kill"):
    return [_faint(k, kind=kind, n=n) for k in range(3)]


def _spans(born, end, tiles=range(3)):
    return [[k, born, end] for k in tiles]


@pytest.mark.parametrize("kind", ["kill", "morte"])
def test_a_line_the_grid_cut_is_a_whole_line(kind):
    lines_ = _cut(kind=kind)                                    # nasce em 250,0 e é vista até 252,5
    names = [(k, w) for k, w, _ in KF._joint_reads(lines_, _spans(240.0, 252.5))]
    assert names == [(kind, "Kason")]
    # a tela seguiu na grade e a linha sumiu sozinha: 6 quadros não são uma vida inteira
    assert KF._joint_reads(lines_, _spans(240.0, 260.0)) == []
    # a tela chegou com a linha já no ar: pode ser o resto da de antes
    assert KF._joint_reads(lines_, _spans(250.0, 252.5)) == []
    # sem os trechos das telas (leituras antigas), como antes
    assert KF._joint_reads(lines_) == []


# ---------------------------------------------------------------- duas telas nítidas

def _sharp(tile, p, other=0.02, rest=0.0, second=0.02):
    """Linha com o Kason matando a ``p`` na tela, ``second`` para o Atom no mesmo papel e ``other`` para cada nosso na outra ponta."""
    k = [0.01] * 5
    k[KF.NAMES.index("Kason")], k[KF.NAMES.index("Atom")] = p, second
    return _row(tile, 250.0, net=tuple(k + [other] * 5))


def test_two_sharp_tiles_name_the_line_the_blurred_one_does_not_undo():
    def name(*lines_):
        return [(k, w) for k, w, _ in KF._joint_reads(list(lines_))]

    blurred = _sharp(2, 0.21)
    assert name(_sharp(0, 0.88), _sharp(1, 0.65), blurred) == [("kill", "Kason")]
    assert name(_sharp(0, 0.80), _sharp(1, 0.65), blurred) == []                   # nenhuma tela nítida
    assert name(_sharp(0, 0.88), _sharp(1, 0.55), blurred) == []                   # só uma
    assert name(_sharp(0, 0.88), _sharp(1, 0.65), _sharp(2, 0.10)) == []           # a 3ª não vê nada dele
    assert name(_sharp(0, 0.88), _sharp(1, 0.65), _sharp(2, 0.21, second=0.45)) == []     # a 3ª lê outro dos nossos
    assert name(_sharp(0, 0.88), _sharp(1, 0.65, other=0.08), blurred) == []       # a outra ponta pode ser nossa
    assert name(_sharp(0, 0.88), _sharp(1, 0.65)) == []                            # duas telas só: a regra de sempre


# ---------------------------------------------------------------- a linha no ar quando as telas voltam

BACK = 304.5                                                     # o banner é o de 300 s; as telas ficam fora de 296 a 304,5


def _returned(kind="morte", who="GMZ", tiles=5, n=3, t=None, gone=296.0, back=BACK, more=(), extra=(), side=None):
    key = "victim" if kind == "morte" else "kill"
    seen = [_row(k, back if t is None else t, n=n, **{key: who}) for k in range(tiles)]
    for ln in seen:
        ln.side_apart = side
    presence = [[k, 60.0, gone] for k in range(21)] + [[k, back, 420.0] for k in range(21)] + list(more)
    return _decided(_many() + list(extra) + seen, [(1, 60.0, "W", "kills"), (2, 300.0, "L", "objetivo")], presence)


def test_the_returned_line_goes_to_the_round_of_its_own_time():
    rk = _returned()                                             # some aos 305,5: entrou no feed aos 300,5
    assert "GMZ" in rk.died and _seen(rk, "morte", "GMZ") == [300.5]
    rk = _returned(kind="kill")
    assert rk.kills == {"GMZ": 1} and _seen(rk, "kill", "GMZ") == [300.5]
    assert all(e.late for e in rk.events if e.who == "GMZ")      # nunca é o primeiro duelo


def test_the_returned_line_needs_the_tiles_and_the_gap():
    assert "GMZ" not in _returned(tiles=2).died                  # duas telas
    assert "GMZ" not in _returned(t=BACK + 0.5).died             # nasceu com as telas já de volta: é do round seguinte
    assert "GMZ" not in _returned(n=10).died                     # ainda está lá 4,5 s depois: entrou depois do banner
    # outra tela seguiu na grade e não a mostrou
    assert "GMZ" not in _returned(more=[[20, 296.0, 304.0]]).died


@pytest.mark.parametrize("kind", ["morte", "kill"])
def test_the_returned_line_has_no_clock(kind):
    """O replay do fim do round mostra a linha de novo segundos depois de ela entrar: a hora em que as telas voltam não é a da kill
    (Tryout 5/5 Labs: a do round 1 saía 0:24 em vez de 0:29, e a do 7, 0:05 em vez de 0:08). O relógio dela sai "?"."""
    found = [e for e in _returned(kind=kind).events if (e.kind, e.who) == (kind, "GMZ")]
    assert [M._hits(e, None) for e in found] == [[[]]]


def test_the_returned_line_never_counts_twice():
    """A linha lida antes de as telas saírem e ainda no ar na volta é uma só."""
    for kind, key in (("morte", "victim"), ("kill", "kill")):
        before = [_row(k, 298.5, n=3, **{key: "GMZ"}) for k in range(5)]
        rk = _returned(kind=kind, gone=299.5, n=1, extra=before)
        assert _seen(rk, kind, "GMZ") == [298.5] and rk.kills == ({"GMZ": 1} if kind == "kill" else {})


def test_the_replay_of_the_last_kill_is_not_another():
    """O replay do fim do round mostra a última kill dele de novo, com a linha dela no feed: a do GMZ aos 285 já contou. Com a
    morte do Atom depois dela, a última do round é outra: a linha do GMZ na volta é uma kill nova."""
    last = [_row(k, 285.0, kill="GMZ") for k in range(5)]
    assert _returned(kind="kill", extra=last).kills == {"GMZ": 1}
    then = [_row(k, 292.0, n=8, victim="Atom") for k in range(5)]
    assert _returned(kind="kill", extra=last + then).kills == {"GMZ": 2}


def test_a_teamkill_in_the_returned_line_does_not_count():
    """As duas caixinhas da mesma cor: é fogo amigo, como na linha que nasce com as telas na grade."""
    for back, n in ((BACK, 3), (BACK + 1, 2)):
        assert _returned(kind="kill", back=back, n=n, side=1.0).kills == {"GMZ": 1}
        assert _returned(kind="kill", back=back, n=n, side=0.02).kills == {}


def test_a_dead_player_does_not_kill_in_the_returned_line():
    dead = [_row(k, 290.0, victim="GMZ") for k in range(5)]
    assert _returned(kind="kill", extra=dead).kills == {}


# ---------------------------------------------------------------- a tela em foco

def _open(search, rect, t):
    feed = search._feed(rect, t)
    feed.last_t = t
    return feed


def test_the_focused_tile_opened_again_is_another_tile():
    """Na mesma caixa em foco passam jogadores diferentes, cada um com a régua do HUD dele: depois de a grade voltar, a tela
    que abre é outra, e a régua de uma não lê a outra."""
    search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None, log=lambda *a: None)
    search.frame_w = 1920
    grid = [_open(search, r, 10.0) for r in FIVE]
    first = _open(search, FOCUS, 20.0)
    assert _open(search, FOCUS, 21.0) is first and _open(search, FOCUS, 40.0) is first      # a grade não voltou no meio
    assert [_open(search, r, 41.0) for r in FIVE] == grid                                   # a tela da grade é sempre a mesma
    again = _open(search, FOCUS, 50.0)
    assert again is not first and first.gone and _open(search, FOCUS, 50.5) is again
    # a tela cheia (a live de uma tela só, ou de passagem) não muda
    whole = _open(search, WHOLE[0], 60.0)
    _open(search, FIVE[0], 61.0)
    assert _open(search, WHOLE[0], 62.0) is whole


def test_the_small_tiles_beside_the_focused_one_do_not_open_it_again():
    """O Discord com a tela em foco e as miniaturas ao lado, no mesmo quadro: a tela em foco é uma só. Virava outra a cada quadro,
    sem nunca medir a régua, e numa live de 3 h eram uns 3 GB de memória."""
    search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None, log=lambda *a: None)
    search.frame_w = 1920
    small, big = [(1440, 60, 330, 186), (1440, 260, 330, 186)], (20, 150, 1400, 788)
    for n in range(40):                         # as miniaturas são lidas antes da tela em foco, e depois a ordem troca
        for rect in (*small, big) if n < 20 else (big, *small):
            _open(search, rect, 100.0 + n / 2)
    assert len(search.feeds) == 3 and not any(f.gone for f in search.feeds)
    # as miniaturas sozinhas, sem a tela em foco, é que dizem que ela fechou
    for rect in small:
        _open(search, rect, 121.0)
    assert _open(search, big, 122.0) is search.feeds[-1] and len(search.feeds) == 4


def _alone(presence=None):
    """A kill do GMZ aos 250 s só na tela 30, a rede com certeza, e mais cinco telas que olham o feed no round todo."""
    watch = [_row(k, t, victim=who) for k in range(5) for t, who in ((120.0, "Atom"), (135.0, "Kason"), (270.0, "Spiritz"))]
    return _decided(watch + [_solo(30, 250.0, who="GMZ")], [(1, 60.0, "W", "kills"), (2, 300.0, "L", "objetivo")], presence)


def test_the_whole_line_of_the_focused_tile_stays():
    """A tela em foco por 7 s vê a linha inteira, e a grade só um pedaço dela, de 1 ou 2 quadros, antes ou depois: sai o pedaço.
    Saía a inteira, e o pedaço não chega a contar como kill."""
    def out(*lines):
        return R.repeated([R.Shown(*ln) for ln in lines], [[0, 0.0, 99.5], [5, 100.0, 107.0], [0, 107.5, 300.0]], {5})

    assert out((5, 102.5, 107.0, 0), (0, 107.5, 108.0, 0)) == {1}
    assert out((0, 99.0, 99.5, 0), (5, 100.0, 104.5, 0)) == {0}
    # o pedaço que a tela em foco viu da linha que a grade viu quase inteira: sai o dela, como antes
    assert out((5, 105.0, 107.0, 0), (0, 107.5, 110.0, 0)) == {0}
    # duas kills seguidas, com a segunda só na grade: as duas ficam
    assert out((5, 101.0, 106.0, 0), (0, 107.5, 112.5, 0)) == set()


@pytest.mark.parametrize("heir", [True, False])
def test_the_inherited_tile_reads_with_the_net_of_the_tile_it_inherits_from(monkeypatch, heir):
    """A rede já se provou na tela 0; a tela 5, em foco por 7 s, tem a régua dela e uma linha só. Sem a régua herdada, uma
    leitura segura não basta, como antes."""
    owner = [0] * 6 + [5]
    kills = {"telas": [{"tela": 0, "perfil": 2, "geometria": [558, 101.75, 9.5]},
                       {"tela": 5, "perfil": 2, "geometria": [558, 101.75, 9.5], **({"regua_herdada": [0, 558, 101.75, "linhas", 9, 9, 1]} if heir else {})}],
             "linhas": [{"tela": tile, "t": 10.0 * i, "n": 10, "obs": [[10.0 * i + j / 2, 0] + [0.1, 0] * 12 for j in range(4)]}
                        for i, tile in enumerate(owner)]}
    crops = {"tela": np.repeat(owner, 2), "linha": np.repeat(range(7), 2), "obs": np.tile([1, 3], 7),
             "recortes": np.zeros((14, 17, 340), np.uint8)}
    sure = np.array([0.95, 0.01, 0.01, 0.01, 0.01, 0.01]), np.array([0.01, 0.01, 0.01, 0.01, 0.01, 0.95])
    monkeypatch.setattr(FA, "_net", lambda: object())
    monkeypatch.setattr(FA, "net_probs", lambda rec, pitch: tuple(np.tile(p, (len(rec), 1)) for p in sure))
    alt = FA.second_reading(kills, crops, net=True)
    assert alt["telas"]["0"]["usa_rede"] and bool(alt["telas"]["5"].get("usa_rede")) is heir
    assert ("6" in alt["linhas"]) is heir


def test_the_kill_only_the_focused_tile_shows_counts():
    """Tryout 5/5 Labs round 1: a 3ª kill do GMZ passa com a tela dele em foco, e nenhuma outra está na grade para mostrá-la.
    A linha que só uma tela mostra, com as outras olhando o feed, é o cenário lido como nome, e segue sem contar."""
    away = [[k, 60.0, 246.0] for k in range(5)] + [[30, 246.5, 256.0]] + [[k, 256.5, 420.0] for k in range(5)]
    assert _alone(away).kills == {"GMZ": 1}
    assert _alone([[k, 60.0, 420.0] for k in (0, 1, 2, 3, 4, 30)]).kills == {}
    assert _alone().kills == {}                                                             # (sem os trechos das telas)


# ---------------------------------------------------------------- a caixa da troca de grade

SMALL = [(370, 206, 504, 282), (888, 206, 504, 282), (1404, 206, 504, 282), (630, 500, 504, 282), (1146, 500, 504, 282)]
FOCUS = (250, 80, 1420, 798)


def _tracked(*shown, warm=12):
    """As caixas do kill feed em cada quadro (``shown``: a imagem e quantos quadros), depois de ``warm`` com a grade de 5."""
    tracker = LayoutTracker()
    tracker.quick = True
    for _ in range(warm):
        tracker.update(_grid(FIVE))
    return [[t.rect for t in tracker.update(img)] for img, n in shown for _ in range(n)]


def _letters(img, *boxes, thick=12):
    """As letras da live por cima da imagem (riscos claros nas caixas boxes)."""
    for x, y, w, h in boxes:
        part = img[y:y + h, x:x + w]
        part[np.indices((h, w)).sum(0) % 40 < thick] = 255
    return img


def _focus():
    """O modo foco do Discord: uma tela grande, as outras na tira de baixo e as letras da live por cima da borda."""
    return _letters(_grid([FOCUS] + [(456 + i * 204, 888, 198, 112) for i in range(5)]),
                    *[(x, 60, 200, 100) for x in (300, 790, 1400)])


def _near(got, want, px=8):
    return len(got) == len(want) and all(max(abs(a - b) for a, b in zip(g, w)) <= px for g, w in zip(got, want))


@pytest.mark.parametrize("warm", range(12, 22))
def test_the_sum_of_two_grids_is_never_a_tile(warm):
    """FaZe 5/3 aos 3556 s: a lista de canais fecha, e o brilho máximo das duas grades dava uma caixa só, que não é o quadro
    inteiro, por 5 s. Em 2 quadros a grade nova já vale."""
    name = (400, 880, 300, 140)
    seen = _tracked((_letters(_grid(SMALL), name, thick=24), 15), (_letters(_grid(FIVE), name, thick=24), 15), warm=warm)
    seen = [[box[:3] for box in r[:5]] for r in seen]            # (a altura da tela de baixo pega as letras)
    small, five = [r[:3] for r in SMALL], [r[:3] for r in FIVE]
    assert all(_near(r, small) for r in seen[3:15]) and all(_near(r, five) for r in seen[18:])


@pytest.mark.parametrize("warm", range(12, 22))
def test_the_focused_tile_is_found_in_two_frames_and_so_is_the_grid_after_it(warm):
    """Tryout 5/5 aos 11327 s: a conta ficava 2 s com a grade velha e 5 s com o quadro inteiro."""
    seen = _tracked((_focus(), 14), (_grid(FIVE), 14), warm=warm)
    assert all(_near(r, [FOCUS]) for r in seen[2:14]) and all(_near(r, FIVE) for r in seen[17:])


def test_the_focused_tile_in_a_dark_scene_stays_and_the_whole_screen_after_it_does_not():
    dark = _focus()
    x, y, w, h = FOCUS
    dark[y + 200:y + h, x:x + w] = 8                # (só o alto da tela segue claro)
    seen = _tracked((_focus(), 4), (dark, 12), (_grid(WHOLE), 22))
    assert all(_near(r, [FOCUS]) for r in seen[2:16]) and _near(seen[-1], WHOLE)


def test_the_whole_screen_and_the_single_screen_stay_as_they_were():
    seen = _tracked((_grid(WHOLE), 25))
    assert _near(seen[-1], WHOLE)
    tracker = LayoutTracker()
    tracker.quick = tracker.single = True
    for _ in range(12):
        tracker.update(_grid(WHOLE))
    assert all(_near([t.rect for t in tracker.update(_focus())], WHOLE) for _ in range(5))
