"""Varredura em trechos reais (2 quadros por segundo, como a varredura lê).

SSG 8/30, 4:40,5 a 4:56:

O aviso "ACTIVATED DEFUSER FOUND" aparece em 4 telas (4:41 a 4:45,5) e, 6 s
depois, o banner "LOST ROUND 1" (4:51,5 a 4:54). O aviso tem 20 letras
alinhadas e não é banner, mas gastava as 4 tentativas de OCR de cada tela no
round: o banner vinha logo depois e ficava sem leitura (o mesmo na SR 9/3, com
"YOUR TEAM DROPPED THE DEFUSER", e na SSG 9/20, com "ACTIVATED DEFUSER FOUND").

DZ 12/10, Fortress: os avisos "DEFUSER PICKED UP" e "YOUR TEAM DROPPED THE DEFUSER", um
depois do outro, gastavam as tentativas da tela, e o "WON ROUND 1" ficava sem leitura.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from r6rounds import analyze
from r6rounds.analyze import Options, scan
from r6rounds.video import VideoSource

CLIP = Path(__file__).parent / "data" / "ssg_8_30_4m40_aviso_e_banner.mp4"
BANNER_AT = 11.0   # 4:51,5 no vídeo


@pytest.fixture(scope="module")
def reader():
    from r6rounds.banner import BannerReader

    return BannerReader()


def _rounds(reader):
    maps = scan(VideoSource(path=CLIP, title="vs SSG - 8/30"), reader, Options(rescan=False, lobby=False),
                log=lambda *_: None)
    return [(r.round_no, r.result, r.placeholder, round(r.t_start, 1), r.tiles_agree) for m in maps for r in m.rounds]


def test_long_warning_does_not_use_up_the_attempts_of_the_banner(reader):
    [(round_no, result, placeholder, t, tiles)] = _rounds(reader)
    assert (round_no, result, placeholder, t) == (1, "L", False, BANNER_AT)
    assert tiles >= 3


def test_counting_the_warning_with_the_banner_attempts_misses_the_banner(reader, monkeypatch):
    # A regra antiga: o aviso e o banner na mesma conta de tentativas. (O texto que volta
    # depois de um vão também ganha tentativas novas, conserto do DZ 12/10 abaixo; ele
    # sozinho já salvaria este banner, por isso fica desligado aqui.)
    monkeypatch.setattr(analyze, "LONG_TEXT_GLYPHS", 999)
    monkeypatch.setattr(analyze, "NEW_TEXT_GAP_S", 1e9)
    assert _rounds(reader) == []


# ---------------------------------------------------------------- 5F 10/28, mapa 3 (Fortress)
# Trecho real de 1:52:33 a 1:52:41 (2 quadros por segundo). Grade 2x2; a live
# escreve o nome de cada jogador em letras grandes por cima, e o "HNC" atravessa
# o vão entre as duas telas de cima. A fileira de cima virava um retângulo largo
# demais e era descartada: só as telas de baixo eram lidas, e o placar pós-round
# (com "FORTRESS") só apareceu nas de cima. O mapa ficou sem nome.

CLIP_5F = Path(__file__).parent / "data" / "5f_10_28_1h52m33_nome_no_vao.mp4"
TOP_ROW_Y = 300   # em 1080p: telas de cima começam em y≈66, as de baixo em y≈546


def _grids():
    from r6rounds.layout import LayoutTracker
    from r6rounds.video import iter_frames

    tracker = LayoutTracker()
    for t, frame in iter_frames(CLIP_5F, 2.0, max_height=1080):
        yield t, frame, tracker.update(frame)


def test_player_name_over_the_gap_does_not_hide_the_top_tiles():
    for _, _, tiles in _grids():
        assert len(tiles) == 4
        top = [t for t in tiles if t.y < TOP_ROW_Y]
        assert len(top) == 2
        assert all(abs(t.w / t.h - 16 / 9) < 0.03 for t in top)   # só a tela, sem as letras acima


def test_old_grid_lost_the_top_row(monkeypatch):
    from r6rounds import layout

    monkeypatch.setattr(layout, "_split_overlay", lambda *_: [])
    for _, _, tiles in _grids():
        assert len(tiles) == 2 and all(t.y > TOP_ROW_Y for t in tiles)


@pytest.mark.parametrize("at", [2.0, 6.5])   # 1:52:35,0 e 1:52:39,5
def test_map_name_comes_from_the_scoreboard_of_a_top_tile(reader, at):
    from r6rounds.scoreboard import read_scoreboard

    for t, frame, tiles in _grids():
        if t == at:
            top_left = min(tiles, key=lambda tile: (tile.y, tile.x))
            score = read_scoreboard(reader, top_left.crop(frame))
            assert (score.us, score.them, score.map_name) == (0, 1, "Fortress")
            return
    pytest.fail("quadro não encontrado")


def test_scan_reads_the_banner_on_the_top_tiles_too(reader):
    maps = scan(VideoSource(path=CLIP_5F, title="vs 5F - 10/28"), reader, Options(rescan=False, lobby=False),
                log=lambda *_: None)
    [(round_no, result, tiles)] = [(r.round_no, r.result, r.tiles_agree) for m in maps for r in m.rounds]
    assert (round_no, result) == (1, "L")
    assert tiles >= 3      # só com as telas de baixo eram 2


# ---------------------------------------------------------------- DZ 12/10, mapa 2 (Fortress)
# Trecho real de 59:18 a 59:34 (2 quadros por segundo), live de uma tela só. Atacando, a
# tela mostra "DEFUSER PICKED UP" (4,5 s; 11 a 15 letras alinhadas, conforme o quadro),
# depois "YOUR TEAM DROPPED THE DEFUSER" (8,5 s) e, a 12 s, o banner "WON ROUND 1". Os
# dois avisos gastavam as tentativas das duas contagens (texto curto e texto longo) e o
# banner ficava sem OCR: na live inteira, os rounds 1 a 3 saíram sem banner, sem placar
# e sem kills.

CLIP_DZ = Path(__file__).parent / "data" / "dz_12_10_fortress_round1_avisos_e_banner.mp4"


def _rounds_dz(reader):
    maps = scan(VideoSource(path=CLIP_DZ, title="vs DZ - 12/10"), reader, Options(rescan=False, lobby=False),
                log=lambda *_: None)
    return [(r.round_no, r.result, r.placeholder, round(r.t_start, 1)) for m in maps for r in m.rounds]


def test_text_that_comes_back_after_a_gap_gets_new_attempts(reader):
    assert _rounds_dz(reader) == [(1, "W", False, 12.0)]


def test_warnings_used_up_the_attempts_of_the_banner(reader, monkeypatch):
    # A regra antiga: o texto que volta à tela no mesmo round não ganha tentativas novas.
    monkeypatch.setattr(analyze, "NEW_TEXT_GAP_S", 1e9)
    assert _rounds_dz(reader) == []


def test_reading_ahead_does_not_change_the_decisions(reader, monkeypatch):
    """Com leitor de OCR auxiliar (leitura adiantada das telas do quadro), as mesmas leituras e
    decisões de sem ele: a leitura adiantada só prevê o texto novo, quem recomeça as tentativas
    é a varredura (o PC de 4 núcleos usa 1 auxiliar, o de 12, 2)."""
    def run(helpers):
        monkeypatch.setattr(analyze, "ocr_helpers", lambda cpus=None: helpers)
        stats = analyze.ScanStats()
        maps = scan(VideoSource(path=CLIP_DZ, title="vs DZ - 12/10"), reader, Options(rescan=False, lobby=False),
                    log=lambda *_: None, stats=stats)
        return ([(r.round_no, r.result, r.placeholder, round(r.t_start, 1)) for m in maps for r in m.rounds],
                stats.banner_ocr, stats.readings["banners"])

    alone = run(0)
    assert alone[0] == [(1, "W", False, 12.0)]
    assert run(1) == alone


def test_new_text_gets_new_attempts_only_for_the_banner_sized_text():
    from r6rounds.analyze import MAX_ATTEMPTS_PER_TILE, MAX_NEW_TEXT_RESTARTS, RoundWindow, _new_text_gap

    # o vão: 1 s e pelo menos um quadro lido sem texto no meio
    assert _new_text_gap(2.0) == 1.0
    assert _new_text_gap(0.5) == 3.0        # só os quadros-chave, a cada 2 s: dois seguidos não são vão
    w = RoundWindow(0.0)
    short, long_ = w.slot(1, 11), w.slot(1, 20)      # texto do tamanho do banner / aviso comprido
    w.attempts[short] = w.attempts[long_] = MAX_ATTEMPTS_PER_TILE
    w.tile_seen[1] = 10.0
    assert not w.text_is_new(1, 10.5, 1.0)           # quadro seguido: o mesmo texto
    assert w.text_is_new(1, 11.0, 1.0)
    assert w.attempts[short] == MAX_ATTEMPTS_PER_TILE            # só consulta
    assert w.wants_banner(1, 1, 11, fresh=True) and not w.wants_banner(1, 1, 11)
    assert not w.wants_banner(1, 1, 20, fresh=True)              # o aviso comprido não recomeça
    w.new_text(1, 11.0, 1.0)
    assert (w.attempts[short], w.attempts[long_]) == (0, MAX_ATTEMPTS_PER_TILE)
    # texto que pisca: no máximo MAX_NEW_TEXT_RESTARTS recomeços por tela no round
    for k in range(1, 10):
        w.attempts[short] = MAX_ATTEMPTS_PER_TILE
        w.tile_seen[1] = 11.0 + 2 * k
        w.new_text(1, 12.0 + 2 * k, 1.0)
    assert w.restarts[1] == MAX_NEW_TEXT_RESTARTS and w.attempts[short] == MAX_ATTEMPTS_PER_TILE
    # tela sem tentativa gasta, ou round com banner já lido: nada recomeça
    fresh = RoundWindow(0.0)
    fresh.tile_seen[2] = 1.0
    assert not fresh.text_is_new(2, 5.0, 1.0)
    fresh.attempts[fresh.slot(2, 0)] = 1
    fresh.count = 1
    assert not fresh.text_is_new(2, 5.0, 1.0)


# ---------------------------------------------------------------- imagem já lida não gasta tentativa
# Roteiros de uma tela só na varredura de verdade (``_scan_frame``), com o pré-filtro e o OCR de
# mentira: "s1", "s2"... são avisos do tamanho do banner (cada número, uma imagem), "B1" o banner
# legível ("WON ROUND 1"), "b0" o banner ainda ilegível (o quadro em que ele aparece) e "." a tela
# sem texto. 2 quadros por segundo.

def _scripted(monkeypatch, script, fps=2.0, only_last=False):
    import numpy as np

    from r6rounds.banner import Reading

    def image(name):
        a = np.zeros((50, 80, 3), np.uint8)
        a[0, 0] = (ord(name[0]), int(name[1:] or 0), 0)
        return a

    def name_of(a):
        return chr(int(a[0, 0, 0])) + str(int(a[0, 0, 1]))

    class Ocr:
        pool = None
        read: list[str] = []

        def ahead(self, jobs):
            pass

        def drop(self):
            pass

        def scan(self, tile_id, norm):
            self.read.append(name_of(norm))
            if name_of(norm) == "B1":
                return Reading(1, "W", 0.9, "WON ROUND 1", glow_hue=190.0, how="t"), None
            return None, None

    class Tile:
        id = 0

        @staticmethod
        def crop(frame):
            return frame

    class Opts:
        read_scores = False

    monkeypatch.setattr(analyze, "aligned_white_glyphs", lambda a, min_chain=None: 0 if name_of(a)[0] == "." else 11)
    monkeypatch.setattr(analyze, "normalize_frame", lambda a: a)
    monkeypatch.setattr(analyze, "_thumb", lambda a: None)
    monkeypatch.setattr(analyze._SameImage, "signature", staticmethod(
        lambda a: np.full((16, 48), 100 * int(a[0, 0, 1]) + 1000 * int(a[0, 0, 0]), np.int32)))
    ocr, detections = Ocr(), []
    ocr.read = []
    window, without_score, last_intro_t = None, 0, -1e9
    same = analyze._SameImage(only_last=only_last)   # a varredura (``scan``) lembra todas; ``only_last``: a regra antiga
    for k, name in enumerate(script):
        window, without_score, last_intro_t = analyze._scan_frame(
            k / fps, image(name), [Tile()], fps, window, without_score, last_intro_t, {}, same,
            max(analyze.INTRO_CONTINUOUS_S, 1.6 / fps), ocr, None, Opts(), analyze.ScanStats(), detections, [])
    return [(d.t, d.reading.round_no, d.reading.result) for d in detections], ocr.read


def test_same_image_memory_keeps_every_image_read_in_the_last_minute():
    import numpy as np

    from r6rounds.analyze import SAME_IMAGE_S, _SameImage

    def sig(n):
        return np.full((16, 48), 50 * n, np.int16)

    same = _SameImage()                                              # a varredura
    assert SAME_IMAGE_S == 60 and not same.seen(0, 0.0, sig(1))
    for n in range(1, 31):
        same.remember(0, float(n), sig(n))
    assert all(same.seen(0, 31.0, sig(n)) for n in range(1, 31))    # todas as lidas, não só a última
    assert not same.seen(0, 31.0, sig(31)) and not same.seen(1, 31.0, sig(1))   # cada tela tem as suas
    assert same.seen(0, 61.0, sig(1)) and not same.seen(0, 61.5, sig(1))        # depois de 60 s, lê de novo
    same.remember(0, 70.0, sig(31))                                  # o que passou de 60 s sai da memória
    assert [t for t, _ in same.read[0]] == [float(n) for n in range(10, 31)] + [70.0]
    one = _SameImage(only_last=True)                                 # a reanálise: só a última, como sempre
    one.remember(0, 1.0, sig(1))
    one.remember(0, 2.0, sig(2))
    assert not one.seen(0, 3.0, sig(1)) and one.seen(0, 3.0, sig(2))
    assert one.seen(0, 62.0, sig(2)) and not one.seen(0, 62.5, sig(2))


def test_two_warnings_taking_turns_do_not_use_up_the_attempts_of_the_banner(monkeypatch):
    """Tela parada com dois avisos se alternando e o banner em seguida: cada volta de um aviso
    já lido era lida de novo (a memória só guardava a última imagem) e gastava uma das 4
    tentativas do round; o banner ficava sem OCR."""
    script = ["s1", "s2", "s1", "s2", "b0", "B1", "B1"]
    assert _scripted(monkeypatch, script) == ([(2.5, 1, "W")], ["s1", "s2", "b0", "B1"])
    assert _scripted(monkeypatch, script, only_last=True) == ([], ["s1", "s2", "s1", "s2"])       # a regra antiga


def test_extra_readings_of_new_text_do_not_make_an_old_image_be_read_again(monkeypatch):
    """Achado da revisão da 0.17.11: as tentativas que recomeçam com o texto novo (conserto do
    DZ 12/10) fazem leituras a mais num ponto em que a 0.17.10 já não lia; com a memória de uma
    imagem só, essas leituras tiravam o "s4" da memória, e na janela seguinte ele era lido de
    novo (na 0.17.10 era pulado, sem gastar tentativa): as 4 tentativas acabavam um quadro antes
    do banner. A 0.17.10 lia esse banner, e a 0.17.11 com a memória de uma imagem só, não.
    Lembrando tudo o que leu no último minuto, lê. Os três roteiros: uma leitura a mais; quatro
    (um recomeço inteiro, que tiraria o "s4" também de uma memória de 4 imagens); e quatro em
    dois recomeços."""
    start, end = ["s1", "s2", "s3", "s4"], ["B1", "B1"]
    scripts = {
        19.0: (start + ["."] * 12 + ["s5"] + ["."] * 17 + ["s4", "s6", "s7", "s8"] + end,
               ["s5"], ["s6", "s7", "s8"]),
        20.0: (start + ["."] * 4 + ["s5", "s6", "s7", "s8"] + ["."] * 24 + ["s4", "s9", "s10", "s11"] + end,
               ["s5", "s6", "s7", "s8"], ["s9", "s10", "s11"]),
        22.0: (start + ["."] * 4 + ["s5", "s6"] + ["."] * 4 + ["s7", "s8"] + ["."] * 24 + ["s4", "s9", "s10", "s11"] + end,
               ["s5", "s6", "s7", "s8"], ["s9", "s10", "s11"]),
    }
    for t, (script, extra, last) in scripts.items():
        banner = [(t, 1, "W")]
        assert _scripted(monkeypatch, script) == (banner, start + extra + last + ["B1"])
        assert _scripted(monkeypatch, script, only_last=True) == ([], start + extra + ["s4"] + last)
    monkeypatch.setattr(analyze, "NEW_TEXT_GAP_S", 1e9)              # a 0.17.10: sem recomeço e uma imagem só
    for t, (script, extra, last) in scripts.items():
        assert _scripted(monkeypatch, script, only_last=True) == ([(t, 1, "W")], start + last + ["B1"])


def test_scan_uses_the_memory_of_the_last_minute_and_the_rescan_only_the_last_image():
    """Os roteiros de cima montam a memória à mão: aqui, que a varredura (``scan``) liga a do último
    minuto e a reanálise (``rescan``) continua só com a última imagem. Trocar uma pela outra passava
    em todos os testes (achado da revisão da 0.17.11)."""
    import inspect

    assert inspect.getsource(analyze.scan).count("same = _SameImage()\n") == 1
    assert inspect.getsource(analyze.rescan).count("same = _SameImage(only_last=True)\n") == 1
    assert inspect.getsource(analyze).count("_SameImage(") == 2
