"""A primeira linha do round perdida (0.17.58): três rounds de verdade com uma kill nossa legível na tela que não contava.

- JJ 12/11 Labs round 3 (rastreio, ``_TileFeed._track``): três linhas entram juntas, deslizando da direita, e a de cima, a kill do
  Hotancold que abre o round, não era seguida em 4 das 5 telas;
- FearX 11/3 Chalet round 5 (decisão, ``_joint_name``): a kill do Kason que abre o round está inteira em 5 telas de 504 px, e
  nenhuma a lê com certeza: a prova das 5 junta não valia mais que a de 3;
- SECRET 5/28 Border round 1 (decisão, ``_net_joint``): a grade só tem duas telas, as duas leem a kill do Spiritz com certeza.

``data/feed_primeira_linha.json.gz`` tem as linhas desses rounds com a segunda leitura (as notas da rede), e
``data/feed_tres_linhas_entrando.npz``, a região do feed das 5 telas do JJ nos 3 quadros guardados.

O que é gravado e o que é preenchido no JJ: do vídeo só há os 3 quadros guardados (3770,0, 3771,0 e 3774,5 s); os instantes
entre eles são preenchidos aqui (``_entering``). A linha de cima lida pela tela 5 é a da live; as das outras 4 telas (as que
estão na fileira 2 do começo ao fim em ``jj_labs_r3``) saíram desses quadros preenchidos, pelo rastreio novo. Os rounds do FearX
e da SECRET são as leituras gravadas, sem nada a mais."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import numpy as np
import pytest

from r6rounds import feedalt
from r6rounds import killfeed as KF
from tests.test_killfeed import _decided
from tests.test_killfeed_curta import THREE, _round, _tracked
from tests.test_killfeed_tela_pequena import _faint, _joint, _name
from tests.test_killfeed_troca_e_resto import _row

DATA = Path(__file__).parent / "data"
JJ_T = (3770.0, 3771.0, 3774.5)          # os três quadros guardados
ENTERED = 3771.0                         # o 1º quadro com as três linhas no lugar


def _case(name: str) -> list[KF.Line]:
    with gzip.open(DATA / "feed_primeira_linha.json.gz", "rt", encoding="utf-8") as fh:
        rows = json.load(fh)[name]
    out = []
    for d in rows:
        ln = KF.Line.from_dict(d)
        if "alt" in d:
            ln.alt, ln.alt_net = KF.Line.from_dict({**d, "obs": d["alt"]}).obs, d["alt_net"]
        ln.net_p, ln.net_all = d.get("net_p"), d.get("net_all")
        out.append(ln)
    return out


# ---------------------------------------------------------------- o rastreio: as três linhas do JJ, quadro a quadro

def _feed(tile: int, geo) -> tuple[KF._TileFeed, int, int]:
    right, bottom, pitch, prof, x0, y0 = geo
    feed = KF._TileFeed(tile, (0, 0, 626, 352), [])
    feed.geo, feed.top = (int(right), bottom, pitch), int(round(bottom - 3 * pitch - 7))
    feed.prof = KF.profiles()[int(prof)]
    return feed, int(x0), int(y0)


def _entering(tile: int, moving: bool) -> list[KF.Line]:
    """As linhas rastreadas numa das telas do JJ: os três quadros guardados e, nos instantes entre eles, que não foram guardados,
    a passagem de um para o outro (``moving``: o fundo mexendo atrás do texto) ou o quadro repetido."""
    z = np.load(DATA / "feed_tres_linhas_entrando.npz")
    first, second, third = z[f"tela{tile}"].astype(np.float32)
    frames = [(JJ_T[0], first), (JJ_T[1], second)]
    for k in range(1, 7):
        w = k / 7 if moving else float(k >= 4)
        frames.append((JJ_T[1] + k / 2, second + (third - second) * w))
    frames += [(JJ_T[2] + k / 2, third) for k in range(3)]
    feed, x0, y0 = _feed(tile, z[f"geo{tile}"])
    for t, img in frames:
        img = np.clip(img, 0, 255).astype(np.uint8)
        feed._track(t, img, x0, y0, (img, 1.0, None))
    feed._flush()
    return feed.out


def _top_lines(moving: bool) -> dict[int, list[KF.Line]]:
    """Em cada tela, a linha de cima das três (na fileira 2 no fim), seguida até valer."""
    return {k: [ln for ln in _entering(k, moving) if ln.obs[-1].pos == 2 and ln.seen >= KF.BURST_MIN_OBS] for k in range(2, 7)}


@pytest.mark.parametrize("moving", [True, False])
def test_the_oldest_of_three_lines_sliding_in_is_tracked(moving):
    """A de baixo ainda desliza no 1º quadro e vira uma trilha de um quadro só, que contava como outra linha do feed: a de cima
    não nascia. E, com o fundo mexendo atrás do texto, ela era largada antes de valer."""
    top = _top_lines(moving)
    got = [k for k, lines_ in top.items() if len(lines_) == 1]
    assert len(got) >= (5 if moving else 4)
    assert all(ln.birth <= ENTERED and ln.seen >= 10 for k in got for ln in top[k])


def test_a_track_of_one_frame_does_not_hide_the_burst():
    """Uma trilha de um quadro só, nos segundos de antes, não é linha do feed; a linha de verdade (MIN_OBS), sim: a da fileira 2
    pode ser ela achada de novo."""
    ghost, empty = [(THREE[2],)], [()] * 4
    assert _tracked(ghost + empty + [THREE] * 10) == [(102.5, 0), (102.5, 1), (102.5, 2)]
    assert _tracked(ghost * 2 + empty + [THREE] * 8) == [(100.0, 0), (103.0, 0), (103.0, 1)]


def test_the_top_line_is_followed_by_its_place_while_the_others_are(monkeypatch):
    """A linha do estouro que perde a semelhança (o fundo mexe) segue se está no lugar em que as outras duas a deixam; sem
    semelhança nenhuma (PILE_SIM), ou sem as outras, não segue."""
    sim = KF._TileFeed._sim
    low = {"v": 0.45}

    def worse(a, b):
        got = sim(a, b)
        return min(got, low["v"]) if low["on"] and got >= KF.SAME_LINE and _is_top(a) else got

    tops = []

    def _is_top(core):
        return any(core.shape == c.shape and np.array_equal(core, c) for c in tops)

    band = KF._TileFeed._band

    def seen(self, th, j, *a):
        got = band(self, th, j, *a) if a else band(self, th, j)
        if j == 2:
            tops.append(got)
        return got

    monkeypatch.setattr(KF._TileFeed, "_band", seen)
    monkeypatch.setattr(KF._TileFeed, "_sim", staticmethod(worse))
    frames = [()] * 4 + [THREE] * 10
    three, two = [(102.0, 0), (102.0, 1), (102.0, 2)], [(102.0, 0), (102.0, 1)]
    for low["on"], low["v"], want in ((False, 0.0, three), (True, 0.45, three), (True, 0.10, two)):
        tops.clear()
        assert _tracked(frames) == want


# ---------------------------------------------------------------- os três rounds, da leitura à conta

@pytest.mark.parametrize("moving", [True, False])
def test_the_kill_of_the_top_line_opens_the_round(moving):
    """JJ 12/11 Labs round 3 (ganho por eliminação): com a linha de cima só nas telas em que o rastreio a segue agora, a kill do
    Hotancold abre o round e a conta fecha em 5. Na 0.17.57 ele só a seguia na tela 5 (as outras 4 vêm dos quadros preenchidos:
    ver o alto do arquivo), e o round abria com o Kason, 4 kills."""
    tracked = {k for k, lines_ in _top_lines(moving).items() if lines_}
    lines_ = [ln for ln in _case("jj_labs_r3") if not _filled(ln) or ln.tile in tracked]
    rk = _decided(lines_, [(2, 3660.5, "W"), (3, 3865.0, "W")])
    assert rk.kills == {"Hotancold": 1, "Kason": 1, "Atom": 2, "Spiritz": 1}
    assert rk.opening == ("Hotancold", "OPK") and rk.died == {"Hotancold", "Spiritz"}


def _filled(ln: KF.Line) -> bool:
    """A linha de cima do JJ que veio dos quadros preenchidos, e não da live."""
    return ln.birth == 3770.5 and {o.pos for o in ln.obs} == {2}


def test_one_tile_of_the_top_line_is_not_enough():
    """Só com o que a live gravou (a linha de cima numa tela, 0,57 na rede) a kill não conta: na dúvida, nada se inventa. É por
    isso que o round só sai certo rodando a live de novo."""
    lines_ = [ln for ln in _case("jj_labs_r3") if not _filled(ln)]
    assert len(_case("jj_labs_r3")) - len(lines_) == 4
    rk = _decided(lines_, [(2, 3660.5, "W"), (3, 3865.0, "W")])
    assert rk.kills == {"Kason": 1, "Atom": 2, "Spiritz": 1} and rk.opening == ("Kason", "OPK")


def test_five_faint_tiles_are_worth_more_than_three():
    """FearX 11/3 Chalet round 5 (ganho por eliminação): "Kason.100T -> EunSang.BFX" abre o round, e saía o 1º duelo de 40 s
    depois."""
    rk = _decided(_case("fearx_chalet_r5"), [(4, 3968.0, "W"), (5, 4226.5, "W")])
    assert rk.kills == {"Atom": 1, "Spiritz": 2, "Kason": 1} and rk.died == {"Atom", "GMZ"}
    assert rk.opening == ("Kason", "OPK")


def test_two_sure_tiles_of_a_two_tile_grid_count():
    """SECRET 5/28 Border round 1: "Spiritz.100T -> nos.SECRET" lida com certeza pelas duas telas. Os moldes de uma delas liam a
    vítima "Atom" (0,78, com o 2º a 0,76): não é fogo amigo."""
    rk = _decided(_case("secret_border_r1"), [(1, 3164.0, "L")])
    assert rk.kills == {"GMZ": 1, "Hotancold": 1, "Atom": 1, "Spiritz": 1}


# ---------------------------------------------------------------- até onde a rede das telas juntas vai

def _tiles(n, p, second, rest):
    """``n`` telas com a rede a ``p`` para o Kason, ``second`` para o 2º nosso e ``rest`` para "outro"."""
    small = max(0.0, (1 - p - second - rest) / 3)
    lines_ = [_faint(k) for k in range(n)]
    for ln in lines_:
        ln.net_all = (small, small, small, second, p) + tuple(ln.net_all[5:])
    return lines_


def test_more_tiles_need_less_from_each():
    # 2,5 vezes o 2º nome: em 5 telas basta, em 3 não
    assert _name(_tiles(5, 0.50, 0.20, 0.02)) == [("kill", "Kason")]
    assert _name(_tiles(3, 0.50, 0.20, 0.02)) == []
    assert _name(_tiles(5, 0.40, 0.20, 0.02)) == []                       # duas vezes não basta nem em 5
    assert _name(_tiles(5, 0.28, 0.07, 0.02)) == []                       # e abaixo de JOINT_LOW ninguém está na frente
    assert _name(_tiles(3, 0.44, 0.08, 0.02)) == [] == _name(_tiles(4, 0.33, 0.06, 0.02))      # em 3 e 4 telas, mais


@pytest.mark.parametrize("n", [3, 5])
def test_the_doubt_that_it_is_not_ours_does_not_add_up(n):
    """A linha sem matador e o nick deles parecido ("[caveira] Beeno.4FUN", lido "Hotancold" de 0,36 a 0,59, com "outro" a 4
    vezes; "Panbazou.C9", 0,42 a 0,84 com "outro" de 0,10 a 0,22): nem com 5 telas."""
    assert _name(_tiles(n, 0.55, 0.05, 0.13)) == []
    assert _name(_tiles(n, 0.80, 0.02, 0.12)) == []
    assert _name(_tiles(n, 0.80, 0.02, 0.04)) == [("kill", "Kason")]


def test_two_tiles_need_to_be_sure():
    assert _name([_faint(k, p=0.95) for k in range(2)]) == [("kill", "Kason")]
    assert _name([_faint(k, p=0.85) for k in range(2)]) == []
    assert _name([_faint(0, p=0.99), _faint(1, p=0.82)]) == []            # as duas, não a média delas (0,90)
    assert _name([_faint(0, p=0.95)]) == []                               # uma tela só é outra regra (``_net_solo``)
    assert _name([_faint(0, p=0.95), _faint(1, p=0.95, n=5)]) == []       # uma das duas pela metade: pode ser a velha


def test_two_tiles_are_enough_only_when_the_grid_has_two():
    """Na grade maior, a linha que só duas telas mostram pode não ser do feed do jogo: segue sem contar."""
    two = [_faint(k, p=0.95) for k in range(2)]
    assert _round(two, result="L").kills == {"Kason": 1}
    assert _round(two + [_row(2, 230.0)], result="L").kills == {}


@pytest.mark.parametrize("delays", [(0.0, 0.5, 1.0, 1.0), (0.0, 0.5, 1.0, 1.0, 1.0)])
@pytest.mark.parametrize("kind", ["kill", "morte"])
def test_the_first_two_tiles_do_not_take_one_from_the_group(delays, kind):
    """As telas mostram a mesma linha com até 1 s de diferença (os atrasos das 4 telas do Shopify 6/4 Bank, rounds 4, 9 e 12). As
    duas primeiras não ficam presas num par: a segunda ainda fecha três telas ou mais com as que vêm depois."""
    late = [_faint(k, t=250.0 + d, kind=kind) for k, d in enumerate(delays)]
    assert [(*x[:2], [ln.tile for ln in x[2]]) for x in KF._joint_reads(late)] == [(kind, "Kason", list(range(1, len(delays))))]
    rk = _joint(late)
    assert (rk.kills, rk.died) == (({"Kason": 1}, set()) if kind == "kill" else ({}, {"Kason"}))


def test_a_team_kill_read_by_another_tile_still_holds():
    """O nome nosso na vítima lido por uma tela de fora do grupo segue valendo: é a mesma linha, e pode ser fogo amigo."""
    faint = [_faint(k) for k in range(3)]
    assert _joint(faint).kills == {"Kason": 1}
    assert _joint(faint + [_row(5, 250.0, victim="Atom")]).kills == {}
