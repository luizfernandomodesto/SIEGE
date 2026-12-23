"""A régua herdada (``r6rounds.regua``): a tela da grade que nunca juntou linhas para se medir usa a régua do mesmo jogador,
medida noutra tela da live, só quando há prova de quem ele é."""
import types
from pathlib import Path

import cv2
import numpy as np
import pytest

from r6rounds import donocard
from r6rounds import killfeed as KF
from r6rounds import regua as R
from r6rounds.rounds import MatchMap, RoundEvent

# As telas da SR 8/31 (o analista: Bank round 4 sem o primeiro duelo): a grade de 5, medida, e a de 3 telas grandes.
MAIN = [R.Tile(0, (10, 180, 626, 352), (540, 112.75, 8.7), 0), R.Tile(1, (648, 180, 626, 352), (601, 97.75, 11.0), 1),
        R.Tile(2, (1284, 180, 626, 352), (600, 97.75, 11.0), 2), R.Tile(3, (328, 542, 626, 352), (572, 105.75, 9.5), 3),
        R.Tile(4, (966, 542, 626, 352), (545, 112.75, 8.7), 4)]
FIVE = [[i, 0.0, 700.0] for i in range(5)]


def _tiles(*new, main=MAIN):
    return [R.Tile(t.index, t.rect, t.geo, t.profile, list(t.lines), list(t.reads)) for t in (*main, *new)]


def _big(index, x, y, *, cut=0, reads=(), lines=(), geo=None, profile=None):
    return R.Tile(index, (x, y + cut, 836, 470 - cut), geo, profile, list(lines), [(710.0, w) for w in reads])


def _seen(*index, a=705.0, b=760.0):
    return FIVE + [[i, a, b] for i in index]


def _rows(who, n=1, t=None):
    """``n`` linhas achadas numa tela inteira de ``who`` (o lugar na principal), nas duas fileiras de baixo."""
    xr, yb, pitch = MAIN[who].geo
    return [(int(round(yb - 1.25 - (k % 2) * pitch)), 440, xr + 2) + (() if t is None else (t,)) for k in range(n)]


SPOTS5 = ((8, 200), (520, 200), (1032, 200), (264, 500), (776, 500))
SPOTS4 = ((118, 66), (966, 66), (118, 546), (966, 546))


def _small(order, n=1):
    """As cinco telas pequenas, com ``n`` linhas do jogador de cada uma (None: a tela sem linha)."""
    return [R.Tile(5 + k, (x, y, 504, 284), lines=[] if who is None else _rows(who, n)) for k, (who, (x, y)) in
            enumerate(zip(order, SPOTS5))]


def test_the_whole_grid_of_five_in_another_size_keeps_the_order():
    """Os cinco em telas de outro tamanho: a ordem da grade é a mesma, e cada uma tem a régua do seu lugar. Uma linha achada
    na própria tela confirma; sem nenhuma, a ordem sozinha não basta."""
    got = R.choose(_tiles(*_small(range(5))), _seen(5, 6, 7, 8, 9))
    assert {i: (r.source, r.xr, r.profile) for i, r in got.items()} == {
        5: (0, 540, 0), 6: (1, 601, 1), 7: (2, 600, 2), 8: (3, 572, 3), 9: (4, 545, 4)}
    assert all(abs(r.yb - MAIN[r.source].geo[1]) <= 0.5 and r.why == "linhas" for r in got.values())
    assert set(R.choose(_tiles(*_small((0, None, 2, None, None))), _seen(5, 6, 7, 8, 9))) == {5, 7}


def test_a_grid_of_four_needs_a_proof_of_who_left():
    """Quatro telas grandes: pela ordem só, qualquer um dos cinco pode ter caído. O card de uma diz o resto."""
    def four(reads=(), n=1):
        return [_big(5 + k, x, y, lines=_rows(who, n), reads=reads if k == 1 else ())
                for k, (who, (x, y)) in enumerate(zip((0, 2, 3, 4), SPOTS4))]

    plain = R.choose(_tiles(*four()), _seen(5, 6, 7, 8))
    # (a 2ª é a do meio ou a da direita, de régua igual a 1 px: vale com qualquer um dos dois perfis)
    assert set(plain) == {6} and plain[6].profiles == (1, 2) and not plain[6].owner
    main = _tiles()
    main[1].reads, main[2].reads = [(5.0, "Hotancold")] * 5, [(5.0, "Kason")] * 5
    got = R.choose([*main, *four(["Kason"])], _seen(5, 6, 7, 8))
    # o Kason é a 2ª: as de baixo são as duas últimas, e a 1ª pode ser qualquer um dos dois primeiros: fica sem
    assert {i: (r.source, r.why) for i, r in got.items()} == {6: (2, "card e linhas"), 7: (3, "linhas"), 8: (4, "linhas")}
    assert got[6].owner and got[6].profiles == (2,)


def test_who_owns_the_tile_needs_more_than_the_order():
    """O Hotancold e o Kason têm a mesma régua: se um caiu e voltou depois do outro, as linhas não desmentem a ordem. A tela é
    lida, mas o "YOU" dela não tem dono. Três linhas numa régua que só um jogador tem dizem de quem ela é."""
    got = R.choose(_tiles(*_small((0, 2, 1, 3, 4), n=4)), _seen(5, 6, 7, 8, 9))
    assert {i: r.owner for i, r in got.items()} == {5: True, 6: False, 7: False, 8: True, 9: True}
    assert got[6].profiles == got[7].profiles == (1, 2)
    # com uma linha só, e a principal com uma tela sem medir (podia ser dela), também não
    assert not any(r.owner for r in R.choose(_tiles(*_small(range(5))), _seen(5, 6, 7, 8, 9)).values())
    main = [R.Tile(t.index, t.rect, t.geo, t.profile) if t.index != 2 else R.Tile(2, t.rect) for t in MAIN]
    got = R.choose(_tiles(*_small((0, 1, None, 3, 4), n=4), main=main), _seen(5, 6, 7, 8, 9))
    assert set(got) == {5, 6, 8, 9} and not any(r.owner for r in got.values())


def test_the_lines_of_the_grid_that_deny_the_order_give_no_ruler():
    """Quem cai e volta no fim da grade, ou uma tela de fora no lugar de quem saiu, muda a ordem: com uma ou duas linhas fora da
    régua em cada tela, a grade toda fica sem, também a tela em que a régua trocada é igual à certa (Hotancold e Kason)."""
    def given(order, n):
        return {i: r.source for i, r in R.choose(_tiles(*_small(order, n)), _seen(5, 6, 7, 8, 9)).items()}

    for n in (1, 2, 3):
        assert given((1, 2, 3, 4, 0), n) == {}           # o GMZ foi para o fim
        assert given((None, 0, 1, 2, 3), n) == {}        # uma tela de fora na 1ª posição, e saiu o Atom
    # uma tela com a linha fora da régua fica sem; as outras, que confirmam a ordem, têm a delas
    assert given((0, 1, 2, 0, 4), 1) == {5: 0, 6: 1, 7: 2, 9: 4}


def _stretches(*new, first=(701.0, 760.0), second=(2001.0, 2060.0), index=(5, 6, 7, 8)):
    """A grade de 5, a de 4 em dois trechos separados (com a de 5 no meio), e a de 5."""
    main = _tiles()
    for t, who in zip(main, ("GMZ", "Hotancold", "Kason", "Spiritz", "Atom")):
        t.reads = [(5.0, who)] * 5
    shown = [[i, a, b] for i in range(5) for a, b in ((0.0, 700.0), (first[1] + 1, second[0] - 1), (second[1] + 1, 9000.0))]
    return R.choose([*main, *new], shown + [[i, *part] for i in index for part in (first, second)])


def test_proofs_of_two_stretches_do_not_make_a_grid_that_never_was():
    """1º trecho sem o Atom (o card do Kason na 3ª tela), 2º sem o GMZ (o card do Atom na 4ª): somados diriam que saiu o Spiritz,
    o que nunca houve. Cada prova vale no trecho dela, e só ele é lido."""
    new = [_big(5 + k, x, y) for k, (x, y) in enumerate(SPOTS4)]
    new[2].reads, new[3].reads = [(710.0, "Kason")] * 3, [(2010.0, "Atom")] * 3
    got = _stretches(*new)
    assert {i: (r.source, r.spans) for i, r in got.items()} == {7: (2, [(701.0, 760.0)]), 8: (4, [(2001.0, 2060.0)])}
    # as linhas também: a 1ª tela é do GMZ no 1º trecho e do Hotancold no 2º; fica a régua do trecho com mais linhas
    new = [_big(5 + k, x, y) for k, (x, y) in enumerate(SPOTS4)]
    new[0].lines = _rows(0, 4, t=720.0) + _rows(1, 9, t=2020.0)
    got = _stretches(*new)
    assert {i: (r.source, r.spans, r.hits, r.seen) for i, r in got.items()} == {5: (1, [(2001.0, 2060.0)], 9, 9)}


def test_the_same_grid_with_nothing_in_between_is_one_stretch():
    """A grade que some por uns segundos (carregando) e volta é a mesma; com a de 5 no meio, quem saiu depois pode ser outro."""
    by = {t.index: t for t in _tiles(*[_big(5 + k, x, y) for k, (x, y) in enumerate(SPOTS4)])}
    spans = [(701.0, 720.0), (730.0, 760.0)]
    assert R._episodes((5, 6, 7, 8), spans, [], by) == [spans]
    assert R._episodes((5, 6, 7, 8), spans, [[0, 721.0, 729.0]], by) == [spans[:1], spans[1:]]
    # a de 5 vista num quadro ou dois é erro de leitura; a que volta depois de STRETCH_S é outra
    assert R._episodes((5, 6, 7, 8), spans, [[0, 721.0, 721.5]], by) == [spans]
    assert R._episodes((5, 6, 7, 8), [(701.0, 720.0), (800.0, 820.0)], [], by) == [[(701.0, 720.0)], [(800.0, 820.0)]]


def test_a_tile_measured_in_another_stretch_says_nothing_about_this_one():
    """A 4ª tela se mediu no 2º trecho (era do Atom); no 1º, em que o Atom estava fora, ela não diz de quem são as outras."""
    new = [_big(5 + k, x, y, lines=_rows(k, 1, t=720.0)) for k, (x, y) in enumerate(SPOTS4[:3])]
    last = _big(8, *SPOTS4[3], geo=(545, 112.75, 8.7), profile=4)
    # sem a hora em que se mediu, ela é a do Atom na live toda, e as outras três não podem ser dele
    main = _tiles()
    assert R._places(7, (5, 6, 7, 8), (0, 1, 2, 3, 4), [(701.0, 760.0)], {t.index: t for t in (*main, *new, last)}) == {2, 3}
    last.when = [2010.0 + k for k in range(30)]
    by = {t.index: t for t in (*main, *new, last)}
    assert R._allowed(last, (0, 1, 2, 3, 4), [(701.0, 760.0)], by) == {0, 1, 2, 3, 4}
    assert R._allowed(last, (0, 1, 2, 3, 4), [(2001.0, 2060.0)], by) == {0, 4}      # (a do GMZ fica a 5 px)


def test_the_lines_on_the_tile_itself_are_a_proof():
    """As poucas linhas achadas na tela sem régua: na borda e na altura da régua de um jogador só."""
    at = [(int(105.75 - 1.25 - k * 9.5), 440, 574) for k in (0, 1, 0, 0)]
    new = [_big(5, 118, 66), _big(6, 966, 66), _big(7, 541, 546, lines=at)]
    got = R.choose(_tiles(*new), _seen(5, 6, 7))
    assert got[7].source == 3 and (got[7].hits, got[7].seen, got[7].owner) == (4, 4, True)
    # sem elas, a de baixo pode ser qualquer uma
    assert 7 not in R.choose(_tiles(_big(5, 118, 66), _big(6, 966, 66), _big(7, 541, 546)), _seen(5, 6, 7))
    # as linhas dizem que a régua da ordem não é a dela: fica sem
    other = [(60 + 7 * k, 480, 612) for k in range(8)]
    assert 7 not in R.choose(_tiles(_big(5, 118, 66), _big(6, 966, 66), _big(7, 541, 546, reads=["Atom"], lines=other)),
                             _seen(5, 6, 7))


# o trecho do vídeo da SR 8/31, de 640 a 1100 s da live: as cinco medidas, as da grade que passou e quando cada uma apareceu
MAIN_SR = [R.Tile(0, (10, 180, 626, 352), (540, 112.75, 8.7), 0), R.Tile(1, (648, 180, 626, 352), (601, 97.75, 11.0), 1),
           R.Tile(2, (1284, 180, 626, 352), (600, 97.75, 11.0), 2), R.Tile(3, (330, 542, 624, 352), (574, 103.75, 9.5), 3),
           R.Tile(4, (966, 542, 626, 352), (544, 110.75, 8.7), 4)]
BIG_SR = ((5, (118, 66, 836, 468)), (6, (966, 66, 836, 468)), (7, (118, 546, 836, 470)), (8, (966, 546, 836, 470)),
          (9, (541, 546, 839, 468)))
SHOWN_SR = [[i, 0.0, 130.5] for i in range(5)] + [[i, 349.5, 459.5] for i in range(5)] + [
    [5, 131.0, 188.0], [5, 199.5, 207.0], [6, 131.0, 131.5], [6, 134.5, 188.0], [6, 204.5, 205.5], [7, 131.0, 131.5],
    [7, 173.5, 188.0], [8, 131.0, 131.5], [8, 206.0, 207.0], [9, 132.0, 173.0], [9, 199.5, 205.5]]


def test_the_real_tiles_of_sr_8_31():
    """O trecho do vídeo da SR 8/31 (Bank round 4, 640 a 1100 s da live): as três telas grandes têm 5, 2 e 3 linhas cada."""
    lines = {5: [(111, 440, 539)] * 2 + [(111, 440, 543)] * 3, 6: [(95, 440, 600), (96, 440, 590)], 9: [(101, 440, 576)] * 3}
    big = [R.Tile(i, r, lines=lines.get(i, [])) for i, r in BIG_SR]
    got = R.choose(_tiles(*big, main=MAIN_SR), SHOWN_SR)
    assert {i: r.source for i, r in got.items()} == {5: 0, 6: 2, 9: 3}
    assert got[6].profiles == (1, 2) and got[9].owner and not got[6].owner and all(abs(got[i].yb - y) <= 2 for i, y in ((5, 112.75), (6, 97.75), (9, 103.75)))
    # as duas da grade de 4 que passou por 1 s (7 e 8) não têm linha nem tempo: ficam sem


def test_a_line_with_a_small_gun_is_a_proof_of_the_ruler():
    """SR 8/31 Bank round 4: "Spoit.SR [pistola] GMZ.100T" nas três telas grandes (aos 774,5 s da live). A medida da régua pede
    a arma larga, e em duas das três a linha não era achada: o 1º trecho das telas, o da morte do GMZ, ficava sem prova."""
    with np.load(Path(__file__).parent / "data" / "regua_pistola.npz") as z:
        found = {i: (z[f"tela{i}"], *(int(v) for v in z[f"lugar{i}"])) for i in (5, 6, 9)}
    assert {i: len(KF.lines(roi, 1.0, x0, y0)) for i, (roi, x0, y0) in found.items()} == {5: 0, 6: 1, 9: 0}
    feeds = {i: KF._TileFeed(i, rect, []) for i, rect in BIG_SR if i in found}
    for i, feed in feeds.items():
        feed.frame(134.5, *found[i], 626)
    assert {i: feed.loose_lines for i, feed in feeds.items()} == {5: [[134.5, 111, 534]], 6: [[134.5, 95, 600]],
                                                                  9: [[134.5, 101, 565]]}
    assert [feeds[i].right_lines for i in (5, 6, 9)] == [0, 1, 0]           # (a medida própria continua pedindo a arma)
    # a borda de cada uma é a da régua do dono dela, ou a de antes do ícone de operador (o Spiritz: 574 - 1,17 passos)
    assert [R.hits(R.right_lines([(y, 0, x)]), MAIN_SR[who].geo) for y, x, who in ((95, 600, 2), (101, 565, 3))] == [1, 1]
    # o que foi achado nos 5 s em que a linha ficou na tela (a borda da 1ª lida em 530, 534 e 531)
    lines = {5: [(111, 443, x, t) for t, x in ((132.0, 530), (134.5, 534), (135.0, 531), (135.5, 531))],
             6: [(95, 499, 600, 134.5), (96, 499, 590, 135.0), (96, 499, 590, 136.5)],
             9: [(102, 482, 565, 132.0)] + [(101, 482, 565, 132.5 + 0.5 * k) for k in range(5)]}
    big = [R.Tile(i, r, lines=lines.get(i, [])) for i, r in BIG_SR]
    got = R.choose(_tiles(*big, main=MAIN_SR), SHOWN_SR)
    assert {i: (r.source, r.spans) for i, r in got.items()} == {5: (0, [(132.0, 173.0)]), 6: (2, [(134.5, 173.0)]),
                                                               9: (3, [(132.0, 173.0)])}


def test_without_a_measured_grid_or_time_on_screen_nothing_is_inherited():
    new = _small(range(5))
    blank = [R.Tile(t.index, t.rect) for t in MAIN]
    assert R.choose(_tiles(*new, main=blank), _seen(5, 6, 7, 8, 9)) == {}
    assert R.choose(_tiles(*new), _seen(5, 6, 7, 8, 9, b=705.0 + R.MIN_GRID_S - 1)) == {}
    assert set(R.choose(_tiles(*new), _seen(5, 6, 7, 8, 9))) == {5, 6, 7, 8, 9}
    # quem se mediu sozinho não entra na resposta, nem com outra régua
    own = _big(5, 118, 66, geo=(530, 112.75, 8.7), profile=0)
    assert 5 not in R.choose(_tiles(own, *[_big(i, x, y) for i, x, y in ((6, 966, 66), (7, 118, 546), (8, 966, 546))]),
                             _seen(5, 6, 7, 8))


def test_only_the_bottom_line_moves_with_the_dark_top_that_the_box_lost():
    """A caixa que perdeu o topo escuro da tela (24 px de 470, 18 na escala de leitura): o feed fica 18 px mais alto nela."""
    whole, cut = _big(6, 966, 66), _big(5, 118, 66, cut=24)
    R._measure_box([whole, cut])
    assert whole.cut < 0.5 and cut.cut == pytest.approx(24 * 626 / 836, abs=0.5) and cut.fits
    assert R.moved(MAIN[0], cut)[:2] == (540, pytest.approx(112.75 - cut.cut))
    # a caixa que perdeu mais que CUT_MAX, ou mais alta que 16:9 (outra escala), não herda
    lost, tall = _big(5, 118, 66, cut=40), R.Tile(7, (118, 66, 836, 500))
    R._measure_box([whole, lost, tall])
    assert not lost.fits and not tall.fits


# ---------------------------------------------------------------- na passada do kill feed

FEEDS = {(10, 180, 626, 352): 0, (648, 180, 626, 352): 1, (1284, 180, 626, 352): 2, (328, 542, 626, 352): 3,
         (966, 542, 626, 352): 4}
RULERS = [(540, 112.75, 8.7), (601, 97.75, 11.0), (600, 97.75, 11.0), (572, 105.75, 9.5), (545, 112.75, 8.7)]
SMALL = [(8, 200, 504, 284), (520, 200, 504, 284), (1032, 200, 504, 284), (264, 500, 504, 284), (776, 500, 504, 284)]


def _picture(rects, shown, who=range(5)):
    """Um quadro da grade: cada tela com o feed do jogador dela (``who``), com uma linha (letras, a arma, letras) embaixo."""
    frame = np.zeros((1080, 1920, 3), np.uint8)
    for who, (x, y, w, h) in zip(who, rects):
        tile = np.full((1080, 1920, 3), 40, np.uint8)
        if shown:
            xr, yb, _ = RULERS[who]
            f, cy = 1920 / 626, yb - 1.25
            for a, b in [(x1 - 6, x1 - 2) for x1 in range(xr + 4, xr - 50, -7)] + [(xr - 72, xr - 54)] + [
                    (x1 - 6, x1 - 2) for x1 in range(xr - 74, xr - 122, -7)]:
                cv2.rectangle(tile, (int(a * f), int((cy - 2) * f)), (int(b * f), int((cy + 2) * f)), (240, 240, 240), -1)
        frame[y:y + h, x:x + w] = cv2.resize(tile, (w, h), interpolation=cv2.INTER_AREA)
    return frame


class _Grid:
    """O LayoutTracker que já sabe a grade de cada quadro."""

    def __init__(self, plan):
        self.plan, self.quick, self.quick_changes, self.n = plan, False, 0, 0

    def update(self, frame):
        from r6rounds.layout import Tile
        rects = self.plan(self.n)
        self.n += 1
        return [Tile(i, *r) for i, r in enumerate(rects)]


def _passed(monkeypatch, main_s=80, small_s=20, carried=0):
    """A passada: ``main_s`` segundos na grade medida, ``small_s`` na de outro tamanho (uma linha nela), e a volta.
    ``carried``: por quantos quadros a linha que estava no ar na troca continua na grade de outro tamanho."""
    from r6rounds import video

    big = list(FEEDS)

    def grid(n):
        return SMALL if 2 * main_s <= n < 2 * (main_s + small_s) else big

    def line(n):
        if grid(n) is SMALL:
            return 10 <= n - 2 * main_s < 20 or n - 2 * main_s < carried
        return n % 24 < 14

    drawn = {}

    def picture(n):
        key = (grid(n) is SMALL, line(n))
        if key not in drawn:
            drawn[key] = _picture(grid(n), line(n))
        return drawn[key]

    def frames(path, fps, *, start=None, end=None, **_):
        for n in range(int(round((end - start) * fps))):
            yield start + n / fps, picture(n)

    monkeypatch.setattr(video, "iter_frames", frames)
    search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=lambda f: _Grid(grid))
    search.presence = donocard.Presence()
    search.run([(0.0, float(main_s + small_s + 20))])
    return search


def test_the_tile_that_was_never_measured_is_read_with_the_ruler_of_the_same_player(monkeypatch):
    """SR 8/31 Bank round 4: a kill que só passou na grade de outro tamanho é lida nela, nos quadros já guardados."""
    search = _passed(monkeypatch)
    new = [f for f in search.feeds if f.rect[2] == 504]
    assert len(search.feeds) == 10 and len(new) == 5
    # (a régua é a do lugar; de quem é a tela, as linhas só não dizem do Hotancold e do Kason, de régua igual)
    assert [(f.inherited[0], f.inherited[6], f.geo[0]) for f in new] == [
        (i, 2 if i in (1, 2) else 1, search.feeds[i].geo[0]) for i in range(5)]
    assert all(f.info()["regua_trechos"] == [[80.0, 99.5]] for f in new)
    assert all(f.info()["regua_herdada"] == f.inherited and f.info().get("regua_de") is None for f in new)
    born = {ln.tile: ln.birth for ln in search.lines if ln.tile >= 5}
    assert born == {f.index: 85.0 for f in new}
    # as medidas continuam com a régua delas, sem nada escrito
    assert all("regua_herdada" not in f.info() for f in search.feeds[:5])
    assert KF.to_readings(search).get("linhas_sem_regua") is None


def test_the_frames_that_left_the_memory_are_not_said_to_be_read(monkeypatch):
    """A tela sem régua guarda só os últimos CAL_MAX_FRAMES quadros (WC 5/22: três telas com mais de 10 min). O começo que saiu
    da memória não é lido quando ela herda a régua, e não pode contar como lido."""
    monkeypatch.setattr(KF, "CAL_MAX_FRAMES", 34)               # (17 s; a tela fica 20 s na grade)
    search = _passed(monkeypatch)
    new = [f for f in search.feeds if f.rect[2] == 504]
    assert all(f.inherited is not None and f.frames == 40 for f in new)
    assert all(f.info()["regua_trechos"] == [[83.0, 99.5]] for f in new)
    assert {ln.birth for ln in search.lines if ln.tile >= 5} == {85.0}


def _two_stretches(monkeypatch, card=True, early=False):
    """80 s da grade de 5; 20 s da de 4 sem o GMZ (com o card do Kason na 2ª tela); 70 s da de 5; 20 s da de 4 sem o KASON, com
    uma linha (de 175 a 180 s). ``early``: com uma linha também no 1º trecho da de 4 (de 82,5 a 85 s)."""
    from r6rounds import video

    big = [(x, y, 836, 470) for x, y in SPOTS4]

    def out(n):
        return 0 if 160 <= n < 200 else 2 if 340 <= n < 380 else None

    drawn = {}

    def picture(n):
        gone = out(n)
        line = n % 24 < 14 if gone is None else 350 <= n < 360 or early and 165 <= n < 170
        if (gone, line) not in drawn:
            drawn[gone, line] = (_picture(list(FEEDS), line) if gone is None else
                                 _picture(big, line, who=[i for i in range(5) if i != gone]))
        return drawn[gone, line]

    def frames(path, fps, *, start=None, end=None, **_):
        for n in range(int(round((end - start) * fps))):
            yield start + n / fps, picture(n)

    monkeypatch.setattr(video, "iter_frames", frames)
    search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=lambda f: _Grid(lambda n: list(FEEDS) if out(n) is None else big))
    search.presence = donocard.Presence()
    reads = [[5.0 + k, i, w, 0.9, w, 626, 1] for i, w in enumerate(("GMZ", "Hotancold", "Kason", "Spiritz", "Atom")) for k in range(3)]
    if card:
        reads += [[82.0 + k, 6, "Kason", 0.9, "Kason", 836, 1] for k in range(3)]
    search.cards = types.SimpleNamespace(reads=reads, look=lambda *a: None)
    search.run([(0.0, 210.0)])
    return search


def test_the_second_stretch_is_not_read_as_the_player_of_the_first(monkeypatch):
    """A 2ª tela da grade de 4 é do Kason no 1º trecho (o card) e do Hotancold no 2º, em que o Kason caiu. As duas réguas são
    iguais, e o "YOU" da kill do Hotancold virava kill do Kason."""
    search = _two_stretches(monkeypatch)
    feed = search.feeds[6]
    assert feed.rect == (966, 66, 836, 470) and [ln.birth for ln in search.lines if ln.tile == 6] == [175.0]
    assert feed.inherited[6] == 2
    (line,) = [ln for ln in KF.from_readings(KF.to_readings(search)) if ln.tile == 6]
    assert line.lent == -1
    # a 4ª (o Atom, pela linha) só tem prova no 2º trecho: o 1º não é lido
    last = search.feeds[8]
    assert (last.inherited[0], last.inherited[6], last.read_spans) == (4, 1, [(170.0, 189.5)])
    assert feed.read_spans == [(80.0, 99.5), (170.0, 189.5)]


def test_only_the_stretches_of_the_same_player_are_read(monkeypatch):
    """A 1ª tela da grade de 4 é do Hotancold no 1º trecho e do GMZ no 2º, e as linhas de cada um provam: fica a régua do trecho
    com mais linhas, só ele é lido, e as linhas achadas no outro vão para as leituras."""
    calls = {}
    real = KF._TileFeed.start

    def start(self, xr, yb, profile):
        calls[self.index] = [b if b is None else b[0] for b in self.buffer]
        real(self, xr, yb, profile)

    monkeypatch.setattr(KF._TileFeed, "start", start)
    search = _two_stretches(monkeypatch, card=False, early=True)
    feed = search.feeds[5]
    assert (feed.inherited[0], feed.inherited[6]) == (0, 1) and feed.info()["regua_trechos"] == [[170.0, 189.5]]
    assert [ln.birth for ln in search.lines if ln.tile == 5] == [175.0]
    assert [t for t in calls[5] if t is not None] == [170.0 + k / 2 for k in range(40)]
    assert {t for t, _, _ in KF.to_readings(search)["linhas_sem_regua"]["5"]} == {82.5, 83.0, 83.5, 84.0, 84.5}
    # a 4ª é do Atom nos dois: os dois trechos são lidos
    assert search.feeds[8].read_spans == [(80.0, 99.5), (170.0, 189.5)]
    assert [ln.birth for ln in search.lines if ln.tile == 8] == [82.5, 175.0]


def test_the_line_on_the_air_when_the_grid_changes_is_not_a_second_kill(monkeypatch):
    """A linha nasce aos 72 s na grade medida, a grade troca aos 77 s, e ela ainda passa 2 s na nova: a kill é uma só."""
    search = _passed(monkeypatch, main_s=77, small_s=26, carried=4)
    main = [ln for ln in search.lines if ln.tile < 5 and ln.birth == 72.0]
    assert len(main) == 5 and all(KF._last_seen(ln) == 76.5 for ln in main)
    assert {ln.birth for ln in search.lines if ln.tile >= 5} == {82.0}          # (só a que nasceu nela)
    assert all(f.info()["linhas_repetidas"] == [[77.0, 4]] for f in search.feeds[5:])


def test_the_lines_of_the_change_of_grid_pair_up_by_age_and_life():
    """``repeated``: a velha que já estava no ar sai da tela herdada, e a kill que entrou no meio da troca fica."""
    grid = [[0, 0.0, 99.5], [5, 100.0, 140.0], [0, 140.5, 300.0]]

    def out(*lines, presence=grid, lent=(5,)):
        return R.repeated([R.Shown(*ln) for ln in lines], presence, set(lent))

    # nascida 3 s antes da troca, e vista mais 2 s na tela nova
    assert out((0, 97.0, 99.5, 0), (5, 100.0, 102.0, 0)) == {1}
    # a que dura uma vida inteira depois da troca é outra kill: a velha não chega lá
    assert out((0, 97.0, 99.5, 0), (5, 100.0, 105.5, 0)) == set()
    # as duas no ar: sai a de cima, que é a velha
    assert out((0, 97.0, 99.5, 0), (5, 100.0, 102.0, 1), (5, 100.0, 105.5, 0)) == {1}
    # a velha que já tinha sumido antes da troca não leva nenhuma
    assert out((0, 92.0, 97.0, 0), (5, 100.0, 102.0, 0)) == set()
    # o cenário lido como linha em cima dela, que não cabe na vida de nenhuma, não a segura (PACKER 5/24 Labs round 7)
    assert out((0, 97.0, 99.5, 0), (5, 100.0, 102.0, 0), (5, 100.5, 108.5, 1)) == {1}
    # a que sumiu com a tela herdada volta na medida: vale a da medida
    assert out((5, 136.0, 140.0, 0), (0, 140.5, 142.0, 0)) == {0}
    # duas que acabam perto da troca, e uma só volta: é a mais nova, e a mais velha já tinha acabado (PACKER 5/24 Labs round 11:
    # a kill do GMZ saía, e a do Kason, que voltou, contava duas vezes)
    assert out((5, 134.5, 139.0, 0), (5, 137.0, 140.0, 0), (0, 140.5, 142.5, 0)) == {1}
    # a tela que continua ao lado: a que nasceu nela até JOIN_S antes é mais uma prova da mesma kill; a mais velha, repetida
    beside = [[0, 0.0, 90.0], [4, 91.0, 140.0], [5, 100.0, 140.0]]
    assert out((4, 99.0, 104.0, 0), (5, 100.0, 104.0, 0), presence=beside) == set()
    assert out((4, 97.0, 102.0, 0), (5, 100.0, 102.0, 0), presence=beside) == {1}
    # sem tela herdada, nada sai
    assert out((0, 97.0, 99.5, 0), (5, 100.0, 102.0, 0), lent=()) == set()


def test_the_line_cut_by_the_change_of_grid_is_known_when_the_old_box_stays_in_use():
    """A caixa da grade velha fica em uso 1,5 a 5 s depois da troca (11-4 faze aos 6170,5: a linha some das cinco telas, e a grade
    nova só vem aos 6174,0). A linha que ainda estaria no ar é a mesma, e contava duas vezes."""
    def out(*lines, presence):
        return R.repeated([R.Shown(*ln) for ln in lines], presence, {5})

    into, back = [[0, 0.0, 99.0], [5, 99.5, 140.0]], [[0, 0.0, 60.0], [5, 60.5, 99.0], [0, 99.5, 300.0]]
    # vista por último 1,5 s antes do fim da tela velha; com ela, a que entrou no meio da troca, que fica
    assert out((0, 97.0, 97.5, 0), (5, 99.5, 101.5, 1), (5, 99.5, 103.0, 0), presence=into) == {1}
    # 3 s antes, já no fim da vida
    assert out((0, 95.5, 96.0, 0), (5, 99.5, 100.5, 0), presence=into) == {1}
    # a que entrou no meio da troca, sozinha: as duas juntas passam de uma vida
    assert out((0, 95.5, 96.0, 0), (5, 99.5, 101.5, 0), presence=into) == set()
    # na volta sai a da tela herdada, e fica a da medida
    assert out((5, 95.5, 96.0, 0), (0, 99.5, 100.5, 0), presence=back) == {0}
    assert out((5, 95.5, 96.0, 0), (0, 99.5, 101.5, 0), presence=back) == set()


def test_the_new_kill_seen_first_on_one_tile_of_the_new_grid_stays():
    """SR 8/31 Bank round 4: a morte do GMZ nasce aos 771,5 s numa tela da grade nova e aos 772,0, quando ela aparece, na
    outra. As duas são da mesma kill, e a leitura dela só sai com as duas."""
    shown = [R.Shown(5, 771.5, 776.5, 0), R.Shown(9, 772.0, 776.5, 0)]
    assert R.repeated(shown, [[0, 400.0, 770.5], [5, 771.0, 828.0], [9, 772.0, 813.0]], {5, 9}) == set()


def test_a_grid_that_changes_twice_in_a_row_still_knows_the_old_line():
    """A linha nascida na grade medida passa por duas grades de outro tamanho: a hora dela é a da primeira."""
    shown = [R.Shown(0, 97.0, 99.5, 0), R.Shown(5, 100.0, 101.0, 0), R.Shown(6, 101.5, 103.0, 0)]
    assert R.repeated(shown, [[0, 0.0, 99.5], [5, 100.0, 101.0], [6, 101.5, 140.0]], {5, 6}) == {1, 2}


def _line(tile, t, who):
    """Uma linha da tela em que ``who`` matou alguém (a nota de cada nome: a dele cheia, as outras fracas)."""
    names = [(0.2, False, 0.9 if w == who else 0.2, w == who) for w in KF.NAMES]
    return KF.Line(tile, t, 8, [KF.Obs(t + k / 2, 0, list(names), (0.2, False, 0.2, False)) for k in range(4)])


def test_the_tiles_with_an_inherited_ruler_do_not_hide_who_owns_the_others():
    """TL 11/3: as telas de uma grade de 16 s, com 2 ou 3 linhas cada, entravam na conta de quem é o dono de cada tela, e a
    do Kason ficava sem dono: as kills dele, escritas "YOU" nela, sumiam da live toda. O dono delas é o da tela que deu a
    régua."""
    # cada um dos 5 matou 12 vezes, e na tela dele aparece "YOU"
    lines = [_line(tile, 10.0 * k + i, who) for k in range(12) for i, who in enumerate(KF.NAMES) for tile in range(5) if tile != i]
    owners = {i: who for i, who in enumerate(KF.NAMES)}
    assert KF.you_owners(lines) == owners
    # as 5 telas herdadas de uma grade curta, com 2 linhas
    short = [_line(5 + tile, 700.0 + k, KF.NAMES[0]) for tile in range(5) for k in range(2)]
    assert KF.you_owners(lines + short) != {**owners, **{5 + i: who for i, who in owners.items()}}
    tiles = [{"tela": i, "retangulo": [0, 0, 626, 352], "perfil": i} for i in range(5)] + [
        {"tela": 5 + i, "retangulo": [0, 0, 504, 284], "perfil": i, "regua_herdada": [i, 540, 112.75, "ordem", 0, 0, 1]}
        for i in range(5)]
    data = {"telas": tiles, "linhas": [ln.to_dict() for ln in lines + short]}
    assert KF.you_owners(KF.from_readings(data)) == {**owners, **{5 + i: who for i, who in owners.items()}}
    # a régua que pode ser de dois jogadores não diz de quem é a tela
    tiles[7]["regua_herdada"][6] = 2
    assert KF.you_owners(KF.from_readings(data)) == {**owners, **{5 + i: who for i, who in owners.items() if i != 2}}


def test_the_lines_of_a_tile_left_without_a_ruler_are_written(monkeypatch):
    """Sem quem dê a régua (a grade principal vista por pouco tempo), as linhas achadas ficam nas leituras."""
    monkeypatch.setattr(R, "MIN_REF_S", 1e9)
    search = _passed(monkeypatch)
    assert all(f.geo is None and f.inherited is None for f in search.feeds[5:])
    loose = KF.to_readings(search)["linhas_sem_regua"]
    assert set(loose) == {"5", "6", "7", "8", "9"}
    for i in range(5):
        t, y, x = loose[str(5 + i)][0]
        assert t == 85.0 and abs(x - 2 - RULERS[i][0]) <= 3 and abs(y - RULERS[i][1] + 1.5) <= 3
    # numa live de uma tela só (a região lida é a do OCR) não há o que gravar
    monkeypatch.setattr(KF, "single_screen", lambda *a: True)
    assert "linhas_sem_regua" not in KF.to_readings(search)


def test_a_borrowed_ruler_off_the_box_is_refused():
    """M80 8/27: a âncora achada noutro lugar punha a linha de baixo 9 px acima; a caixa da tela nova, inteira, diz onde ela
    está. O topo que falta numa das caixas anda com a régua."""
    small, big = (1286, 186, 624, 346), (120, 546, 834, 470)
    assert not KF._borrow_fits(91.75, 88.74, small, big)
    assert KF._borrow_fits(91.75, 97.75, small, big) and KF._borrow_fits(91.75, 91.75, small, big)
    assert KF._borrow_fits(111.75, 111.75, (966, 546, 806, 454), (1200, 532, 708, 396))
    assert not KF._borrow_fits(97.75, 105.0, (648, 180, 626, 352), big)
    # a âncora certa erra uns 3 px, e a tela era lida assim
    assert KF._borrow_fits(103.75, 100.75, (328, 542, 626, 352), (120, 548, 832, 468))
    assert KF._borrow_fits(96.75, 95.75, (328, 532, 626, 350), (118, 546, 836, 470))
    # a caixa nova sem o topo (24 px de 470)
    assert KF._borrow_fits(97.75, 80.0, (648, 180, 626, 352), (120, 570, 834, 446))


# ---------------------------------------------------------------- o que o aviso do round diz

def _kills(presence, icons, tiles=None):
    tiles = tiles or [{"tela": 0, "retangulo": [10, 180, 626, 352], "perfil": 0},
                      {"tela": 1, "retangulo": [2, 2, 1916, 1076], "perfil": None}]
    return {"telas": tiles, "presenca": presence, "icones": {"quadros": icons}}


BARS = [[t, 0, 1, "xxxxxvvvvv"] for t in range(0, 100, 5)]
GAME = [[t / 2, 1, 1, "xxxxxvvvvv"] for t in range(202, 270)]          # a barra na tela cheia, de 101 a 135 s


def test_the_stream_showing_something_else_is_not_an_unread_feed():
    """O quadro inteiro por 15 s ou mais sem a barra de cima do jogo: a live mostrava outra coisa."""
    gap = [(100.0, 140.0)]
    shown = [[0, 0.0, 100.0], [1, 100.5, 140.0], [0, 140.0, 300.0]]
    assert KF._elsewhere(_kills(shown, BARS), gap) == gap
    # a barra achada à toa num quadro ou dois (CAG 11/4: 2 em 440), ou procurada e não achada, não é o jogo
    assert KF._elsewhere(_kills(shown, BARS + [[120.0, 1, 1, "xxxxxvvvvv"]] + [[t, 1, 0, "x"] for t in range(101, 140)]), gap) == gap
    # a tela de um jogador ampliada tem a barra; o quadro inteiro por 5 ou 10 s é a conta da troca de grade
    assert KF._elsewhere(_kills(shown, BARS + GAME), gap) == []
    assert KF._elsewhere(_kills([[1, 100.0, 110.0]], BARS), [(100.0, 110.0)]) == []
    # nada na tela, ou leitura de antes dos ícones: não dá para dizer
    assert KF._elsewhere(_kills([[0, 0.0, 100.0]], BARS), gap) == []
    assert KF._elsewhere(_kills(shown, []), gap) == []


def test_the_doubt_says_the_stream_was_showing_something_else():
    def doubts(icons):
        evs = [RoundEvent(t_start=10.0, t_end=13.0, round_no=1, result="W", how="", confidence=1.0),
               RoundEvent(t_start=200.0, t_end=203.0, round_no=2, result="W", how="", confidence=1.0, cause="kills")]
        rk = evs[1].kills = KF.RoundKills()
        for t, who in ((60.0, "Atom"), (61.0, "GMZ"), (62.0, "Kason")):
            rk.events.append(KF.FeedEvent(t, "kill", who, 1, 3, {}))
            rk.kills[who] = 1
        KF.close_counts([MatchMap(1, evs, name="Mapa")],
                        _kills([[0, 0.0, 100.0], [1, 100.0, 140.0], [0, 140.0, 210.0]], icons))
        return KF.round_doubts(evs[1])

    (text,) = doubts(BARS)
    assert "a live mostrava outra coisa de 1:40 a 2:20" in text and "sem leitura" not in text
    (text,) = doubts(BARS + GAME)
    assert "o feed ficou sem leitura de 1:40 a 2:20" in text and "outra coisa" not in text


def test_a_tile_with_an_inherited_ruler_does_not_close_the_unread_stretch(monkeypatch):
    """A regra "só um nosso vivo no trecho sem leitura" continua valendo quando a tela de passagem herdou a régua: a kill que
    falta depois de lê-la é a que ela não leu."""
    seen = []
    monkeypatch.setattr(KF, "_unread", lambda presence, tiles, a, b: seen.append(tiles) or [])
    evs = [RoundEvent(t_start=10.0, t_end=13.0, round_no=1, result="W", how="", confidence=1.0),
           RoundEvent(t_start=200.0, t_end=203.0, round_no=2, result="W", how="", confidence=1.0, cause="kills")]
    evs[1].kills = KF.RoundKills()
    tiles = [{"tela": 0, "retangulo": [10, 180, 626, 352], "perfil": 0},
             {"tela": 1, "retangulo": [118, 66, 836, 468], "perfil": 0, "regua_herdada": [0, 540, 112.75, "linhas", 3, 5, 1],
              "regua_trechos": [[100.5, 139.5]]}]
    KF.close_counts([MatchMap(1, evs, name="Mapa")], _kills([[0, 0.0, 300.0]], BARS, tiles))
    assert seen == [{0}, {0, 1}]            # (o 2º é o do aviso)


def test_the_doubt_does_not_send_him_to_a_stretch_that_was_read_on_a_passing_tile():
    """A principal some de 100 a 140 s, e a tela herdada leu o trecho (a kill do Spiritz aos 120 s): "o feed ficou sem leitura de
    1:40 a 2:20" mandava procurar no lugar errado. O pedaço que ela não leu continua no aviso."""
    def doubt(*read):
        evs = [RoundEvent(t_start=10.0, t_end=13.0, round_no=1, result="W", how="", confidence=1.0),
               RoundEvent(t_start=200.0, t_end=203.0, round_no=2, result="W", how="", confidence=1.0, cause="kills")]
        rk = evs[1].kills = KF.RoundKills()
        for t, who in ((60.0, "Atom"), (61.0, "GMZ"), (62.0, "Kason"), (120.0, "Spiritz")):
            rk.events.append(KF.FeedEvent(t, "kill", who, 1, 3, {}))
            rk.kills[who] = 1
        tiles = [{"tela": 0, "retangulo": [10, 180, 626, 352], "perfil": 0},
                 {"tela": 5, "retangulo": [118, 66, 836, 468], "perfil": 0, "regua_herdada": [0, 540, 112.75, "linhas", 3, 5, 1],
                  "regua_trechos": [list(x) for x in read]}]
        KF.close_counts([MatchMap(1, evs, name="Mapa")],
                        _kills([[0, 0.0, 100.0], [5, 100.5, 139.5], [0, 140.0, 210.0]], BARS, tiles))
        assert rk.unread == [(100.0, 140.0)]            # (para a regra do "só um nosso vivo", nada muda)
        (text,) = KF.round_doubts(evs[1])
        return text

    assert "falta 1" in doubt((100.5, 139.5)) and "sem leitura" not in doubt((100.5, 139.5))
    assert "o feed ficou sem leitura de 1:40 a 1:58)" in doubt((118.0, 139.5))


# ---------------------------------------------------------------- a tela herdada e o "?" do round que não foi lido

LENT = {"tela": 5, "retangulo": [118, 66, 836, 468], "perfil": 0, "regua_herdada": [0, 540, 112.75, "linhas", 3, 5, 1]}


def _passing(*read):
    """As telas: a principal medida e a de passagem, com a régua herdada e os trechos lidos ``read``."""
    return [{"tela": 0, "retangulo": [10, 180, 626, 352], "perfil": 0}, {**LENT, "regua_trechos": [list(x) for x in read]}]


def _second_round(banner=200.0, **fields):
    """O round 2 (o 1º acaba aos 13 s), decidido pelo motivo do banner (``cause="kills"``)."""
    evs = [RoundEvent(t_start=10.0, t_end=13.0, round_no=1, result="W", how="", confidence=1.0),
           RoundEvent(t_start=banner, t_end=banner + 3, round_no=2, result="W", how="", confidence=1.0, cause="kills")]
    evs[1].kills = KF.RoundKills(**fields)
    return evs[1], [MatchMap(1, evs, name="Mapa")]


@pytest.mark.parametrize("read, not_read", [
    ([(100.5, 159.5)], None),                                    # lida o tempo todo: sem nada nosso, o round é 0
    ([], [(100.0, 160.0)]),                                      # na grade, e nada lido nela
    ([(100.5, 119.5)], [(119.5, 160.0)]),                        # lida só no começo
    ([(100.5, 119.5), (130.0, 159.5)], [(119.5, 130.0)]),
])
def test_the_round_read_on_a_passing_tile_is_zero_and_not_a_question_mark(read, not_read):
    """A principal some de 100 a 160 s, e nada nosso aparece no round. Para o "?", vale o que foi lido: a tela de régua herdada
    só nos trechos dela, e não o tempo todo em que esteve na grade. O trecho da regra "só um nosso vivo" não muda."""
    ev, maps = _second_round()
    KF.close_counts(maps, _kills([[0, 0.0, 100.0], [5, 100.5, 159.5], [0, 160.0, 210.0]], BARS, _passing(*read)))
    assert ev.kills.not_read is (not_read is not None)
    assert ev.kills.unread == (not_read or [(100.0, 160.0)])


@pytest.mark.parametrize("read, not_read", [([(100.5, 259.5)], False), ([], True), ([(100.5, 110.0)], True)])
def test_almost_no_action_read_counts_the_passing_tile_only_where_it_was_read(read, not_read):
    """``mark_unread``: com uma kill nossa no fim e a principal fora da grade, a tela de passagem que não foi lida não diz que a
    ação foi."""
    line = KF.FeedEvent(290.0, "kill", "Atom", 1, 3, {})
    ev, maps = _second_round(300.0, kills={"Atom": 1}, events=[line])
    kills = _kills([[0, 0.0, 100.0], [5, 100.5, 259.5], [0, 285.0, 310.0]], BARS, _passing(*read))
    KF.mark_unread(maps, {**kills, "linhas": [{"t": 60.0}, {"t": 290.0}]})
    assert ev.kills.not_read is not_read


def test_the_owner_of_a_passing_tile_holds_only_if_it_was_read_all_the_time():
    """A barra de cima é olhada em toda tela, a live toda; a tela de passagem só tem dono nos trechos em que foi provado."""
    owners = {0: "Atom", 5: "Kason"}
    presence = [[0, 0.0, 100.0], [5, 100.5, 139.5], [0, 140.0, 300.0], [5, 300.5, 350.0]]
    assert KF._owners_live(owners, presence, {}) == owners                     # (medida: nada muda)
    assert KF._owners_live(owners, presence, {5: [[100.5, 139.5], [300.5, 350.0]]}) == owners
    assert KF._owners_live(owners, presence, {5: [[100.5, 139.5]]}) == {0: "Atom"}
    assert KF._owners_live(owners, presence, {5: [[100.5, 139.5], [320.0, 350.0]]}) == {0: "Atom"}
    assert KF._owners_live(owners, presence, {5: []}) == {0: "Atom"}


def test_a_plant_outside_the_proved_stretch_is_not_given_to_the_owner(monkeypatch):
    """A tela 5 é do Kason de 100 a 140 s (a régua provou); aos 550 s ela está na grade de novo, sem prova, e o quadradinho some
    nela: o plant fica sem nome."""
    from tests.test_objective import _plant

    monkeypatch.setattr(KF, "you_owners", lambda lines_: {5: "Kason"})
    record = _plant(550.0, planter_tile=0)
    record["telas"]["5"] = record["telas"].pop("0")
    presence = [[0, 0.0, 700.0], [5, 100.0, 140.0], [5, 500.0, 600.0]]

    def planted(lent):
        evs = [RoundEvent(t_start=t, t_end=t + 3, round_no=n, result="W", how="", confidence=1.0)
               for n, t in ((1, 300.0), (2, 600.0))]
        evs[1].cause, evs[1].side = "objetivo", "ATK"
        KF.decide([MatchMap(1, evs, name="Bank")], [_line(0, 400.0, "Atom")], [record], presence=presence, lent=lent)
        return evs[1].kills.objective

    assert planted({}) == planted({5: [[100.0, 140.0], [500.0, 600.0]]}) == ("Kason", "plant")
    assert planted({5: [[100.0, 140.0]]}) == (None, "plant")
