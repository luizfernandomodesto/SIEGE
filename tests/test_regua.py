"""A régua herdada (``r6rounds.regua``): a tela da grade que nunca juntou linhas para se medir usa a régua do mesmo jogador,
medida noutra tela da live, só quando há prova de quem ele é."""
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


def test_the_whole_grid_of_five_in_another_size_keeps_the_order():
    """Os cinco em telas de outro tamanho: a ordem da grade é a mesma, e cada uma tem a régua do seu lugar."""
    new = [R.Tile(5 + i, (x, y, 504, 284)) for i, (x, y) in enumerate(((8, 200), (520, 200), (1032, 200), (264, 500), (776, 500)))]
    got = R.choose(_tiles(*new), _seen(5, 6, 7, 8, 9))
    assert {i: (r.source, r.xr, r.profile) for i, r in got.items()} == {
        5: (0, 540, 0), 6: (1, 601, 1), 7: (2, 600, 2), 8: (3, 572, 3), 9: (4, 545, 4)}
    assert all(abs(r.yb - MAIN[r.source].geo[1]) <= 0.5 for r in got.values())


def test_a_grid_of_four_needs_a_proof_of_who_left():
    """Quatro telas grandes: pela ordem só, qualquer um dos cinco pode ter caído. O card de uma diz o resto."""
    four = [(5, 118, 66), (6, 966, 66), (7, 118, 546), (8, 966, 546)]
    plain = R.choose(_tiles(*[_big(*x) for x in four]), _seen(5, 6, 7, 8))
    # (a 2ª é a do meio ou a da direita, de régua igual a 1 px: vale com qualquer um dos dois perfis)
    assert set(plain) == {6} and plain[6].profiles == (1, 2)
    main = _tiles()
    main[1].reads, main[2].reads = [(5.0, "Hotancold")] * 5, [(5.0, "Kason")] * 5
    new = [_big(*four[0]), _big(*four[1], reads=["Kason"]), _big(*four[2]), _big(*four[3])]
    got = R.choose([*main, *new], _seen(5, 6, 7, 8))
    # o Kason é a 2ª: as de baixo são as duas últimas, e a 1ª pode ser qualquer um dos dois primeiros: fica sem
    assert {i: r.source for i, r in got.items()} == {6: 2, 7: 3, 8: 4}
    assert got[7].why == "ordem e provas"


def test_the_lines_on_the_tile_itself_are_a_proof():
    """As poucas linhas achadas na tela sem régua: na borda e na altura da régua de um jogador só."""
    at = [(int(105.75 - 1.25 - k * 9.5), 440, 574) for k in (0, 1, 0, 0)]
    new = [_big(5, 118, 66), _big(6, 966, 66), _big(7, 541, 546, lines=at)]
    got = R.choose(_tiles(*new), _seen(5, 6, 7))
    assert got[7].source == 3 and (got[7].hits, got[7].seen) == (4, 4)
    # sem elas, a de baixo pode ser qualquer uma
    assert 7 not in R.choose(_tiles(_big(5, 118, 66), _big(6, 966, 66), _big(7, 541, 546)), _seen(5, 6, 7))
    # as linhas dizem que a régua da ordem não é a dela: fica sem
    other = [(60 + 7 * k, 480, 612) for k in range(8)]
    assert 7 not in R.choose(_tiles(_big(5, 118, 66), _big(6, 966, 66), _big(7, 541, 546, reads=["Atom"], lines=other)),
                             _seen(5, 6, 7))


def test_the_real_tiles_of_sr_8_31():
    """O trecho do vídeo da SR 8/31 (Bank round 4, 640 a 1100 s da live): as três telas grandes têm 5, 2 e 3 linhas cada."""
    main = [R.Tile(0, (10, 180, 626, 352), (540, 112.75, 8.7), 0), R.Tile(1, (648, 180, 626, 352), (601, 97.75, 11.0), 1),
            R.Tile(2, (1284, 180, 626, 352), (600, 97.75, 11.0), 2), R.Tile(3, (330, 542, 624, 352), (574, 103.75, 9.5), 3),
            R.Tile(4, (966, 542, 626, 352), (544, 110.75, 8.7), 4)]
    big = [R.Tile(5, (118, 66, 836, 468), lines=[(111, 440, 539)] * 2 + [(111, 440, 543)] * 3),
           R.Tile(6, (966, 66, 836, 468), lines=[(95, 440, 600), (96, 440, 590)]), R.Tile(7, (118, 546, 836, 470)),
           R.Tile(8, (966, 546, 836, 470)), R.Tile(9, (541, 546, 839, 468), lines=[(101, 440, 576)] * 3)]
    shown = [[i, 0.0, 130.5] for i in range(5)] + [[i, 349.5, 459.5] for i in range(5)] + [
        [5, 131.0, 188.0], [5, 199.5, 207.0], [6, 131.0, 131.5], [6, 134.5, 188.0], [6, 204.5, 205.5], [7, 131.0, 131.5],
        [7, 173.5, 188.0], [8, 131.0, 131.5], [8, 206.0, 207.0], [9, 132.0, 173.0], [9, 199.5, 205.5]]
    got = R.choose(_tiles(*big, main=main), shown)
    assert {i: r.source for i, r in got.items()} == {5: 0, 6: 2, 9: 3}
    assert got[6].profiles == (1, 2) and all(abs(got[i].yb - y) <= 2 for i, y in ((5, 112.75), (6, 97.75), (9, 103.75)))
    # as duas da grade de 4 que passou por 1 s (7 e 8) não têm linha nem tempo: ficam sem


def test_without_a_measured_grid_or_time_on_screen_nothing_is_inherited():
    new = [R.Tile(5 + i, (x, y, 504, 284)) for i, (x, y) in enumerate(((8, 200), (520, 200), (1032, 200), (264, 500), (776, 500)))]
    blank = [R.Tile(t.index, t.rect) for t in MAIN]
    assert R.choose(_tiles(*new, main=blank), _seen(5, 6, 7, 8, 9)) == {}
    assert R.choose(_tiles(*new), _seen(5, 6, 7, 8, 9, b=705.0 + R.MIN_GRID_S - 1)) == {}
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


def _picture(rects, shown):
    """Um quadro da grade: cada tela com o feed do jogador do lugar dela, com uma linha (letras, a arma, letras) embaixo."""
    frame = np.zeros((1080, 1920, 3), np.uint8)
    for who, (x, y, w, h) in enumerate(rects):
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
    assert [(f.inherited[0], f.inherited[6], f.geo[0]) for f in new] == [(i, 1, search.feeds[i].geo[0]) for i in range(5)]
    assert all(f.info()["regua_herdada"] == f.inherited and f.info().get("regua_de") is None for f in new)
    born = {ln.tile: ln.birth for ln in search.lines if ln.tile >= 5}
    assert born == {f.index: 85.0 for f in new}
    # as medidas continuam com a régua delas, sem nada escrito
    assert all("regua_herdada" not in f.info() for f in search.feeds[:5])
    assert KF.to_readings(search).get("linhas_sem_regua") is None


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
    # a que sumiu com a tela herdada volta na medida: vale a da medida
    assert out((5, 136.0, 140.0, 0), (0, 140.5, 142.0, 0)) == {0}
    # a tela que continua ao lado: a que nasceu nela até JOIN_S antes é mais uma prova da mesma kill; a mais velha, repetida
    beside = [[0, 0.0, 90.0], [4, 91.0, 140.0], [5, 100.0, 140.0]]
    assert out((4, 99.0, 104.0, 0), (5, 100.0, 104.0, 0), presence=beside) == set()
    assert out((4, 97.0, 102.0, 0), (5, 100.0, 102.0, 0), presence=beside) == {1}
    # sem tela herdada, nada sai
    assert out((0, 97.0, 99.5, 0), (5, 100.0, 102.0, 0), lent=()) == set()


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
    seen = {}
    monkeypatch.setattr(KF, "_unread", lambda presence, tiles, a, b: seen.update(tiles=tiles) or [])
    evs = [RoundEvent(t_start=10.0, t_end=13.0, round_no=1, result="W", how="", confidence=1.0),
           RoundEvent(t_start=200.0, t_end=203.0, round_no=2, result="W", how="", confidence=1.0, cause="kills")]
    evs[1].kills = KF.RoundKills()
    tiles = [{"tela": 0, "retangulo": [10, 180, 626, 352], "perfil": 0},
             {"tela": 1, "retangulo": [118, 66, 836, 468], "perfil": 0, "regua_herdada": [0, 540, 112.75, "ordem", 0, 0, 1]}]
    KF.close_counts([MatchMap(1, evs, name="Mapa")], _kills([[0, 0.0, 300.0]], BARS, tiles))
    assert seen["tiles"] == {0}
