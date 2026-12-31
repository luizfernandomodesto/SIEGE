"""A caixa-preta (``caixapreta``): o que ela grava, quando, e que uma falha dela nunca atrapalha a análise."""

import json
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from r6rounds import caixapreta as cx
from r6rounds import readings, tools
from r6rounds.analyze import Options, ScanStats, scan
from r6rounds.video import VideoSource

CLIP_DZ = Path(__file__).parent / "data" / "dz_12_10_fortress_round1_avisos_e_banner.mp4"
FIVE = [(0, (10, 180, 626, 352)), (1, (648, 180, 626, 352)), (2, (1284, 180, 626, 352)),
        (3, (328, 542, 626, 352)), (4, (966, 542, 626, 352))]


def _frame(t=0):
    """Um quadro 1080p com um desenho diferente em cada tela (blocos, que o H.264 guarda bem)."""
    out = np.zeros((1080, 1920, 3), np.uint8)
    for i, (x, y, w, h) in FIVE:
        rng = np.random.default_rng(100 * i + int(t))
        blocks = rng.integers(40, 200, (h // 32 + 1, w // 32 + 1, 1)).repeat(3, axis=2)
        out[y:y + h, x:x + w] = blocks.repeat(32, axis=0).repeat(32, axis=1)[:h, :w]
    return out


def _feed(index=0, lines=()):
    """O rastreio de uma tela: ``lines`` = [(nasceu, vista, última)]."""
    return SimpleNamespace(index=index, prof=object(), right_lines=0,
                           active=[{"birth": b, "seen": n, "last": last, "pos": 0} for b, n, last in lines])


def _recorder(log=None, windows=((0.0, 70.0, 180.0),)):
    box = cx.Recorder(log if log is not None else (lambda *_: None))
    box._windows = list(windows)
    box._starts = [w[0] for w in windows]
    return box


def _boxes(frame):
    return [(i, rect, frame) for i, rect in FIVE]


# ---------------------------------------------------------------- o mosaico

@pytest.mark.parametrize("rects", [
    FIVE,
    [(i, (x, y, 800, 450)) for i, (x, y) in enumerate(((0, 0), (900, 0), (0, 500), (900, 500)))],
    [(i, (x, y, 960, 540)) for i, (x, y) in enumerate(((0, 0), (960, 0), (0, 540), (960, 540)))],
    [(i, (x, 100, 940, 528)) for i, x in enumerate((0, 960))],
    [(0, (0, 0, 1920, 1080))],
    [(i, (640 * (i % 3), 300 * (i // 3), 504, 282)) for i in range(6)],
    [(-1, (0, 0, 1920, 1080)), (0, (50, 50, 60, 40))],
    [(0, (0, 0, 1280, 720)), *((i, (1300, 200 * i, 320, 180)) for i in range(1, 5))],
])
def test_each_tile_has_its_place(rects):
    layout = cx.pack(rects)
    used = np.zeros((cx.CANVAS[1], cx.CANVAS[0]), int)
    for _, _, _, tw, th, x, y, w, h in layout:
        assert x % cx.STEP == y % cx.STEP == 0 and w % 2 == h % 2 == 0
        assert x + w <= cx.CANVAS[0] and y + h <= cx.CANVAS[1]
        used[y:y + h, x:x + w] += 1
        # em resolução cheia
        assert abs(w - (cx.REGION[1] - cx.REGION[0]) * tw) <= 2
        assert abs(h - (cx.REGION[3] - cx.REGION[2]) * th) <= 2
    assert used.max() == 1
    assert {row[0] for row in layout} == {i for i, r in rects if r[2] >= 80}
    # embaixo fica livre para o card da morte
    assert max(row[6] + row[8] for row in layout) <= cx.CARD_Y


def test_too_many_tiles_get_smaller_not_lost():
    rects = [(i, (0, 100 * i, 900, 506)) for i in range(6)]
    layout = cx.pack(rects)
    assert len(layout) == 6 and max(row[6] + row[8] for row in layout) <= cx.CARD_Y
    assert len(cx.pack([(i, (0, 0, 900, 506)) for i in range(60)])) > 5
    assert cx.pack([]) == []


def test_mosaic_blanks_the_corner_and_places_the_cards():
    frame = np.full((1080, 1920, 3), 200, np.uint8)
    layout = cx.pack(FIVE)
    tiles = dict.fromkeys(range(5), frame)
    image, cards = cx.mosaic(layout, tiles, cards=[3, 4])
    assert [c[0] for c in cards] == [3, 4] and image[cx.CARD_Y + 5, 5, 0] == 200
    assert image[100, 5, 0] == 0 and image[5, 5, 0] == 200 and image[100, 400, 0] == 200
    whole, _ = cx.mosaic(layout, tiles, corner=True)             # escolha de operador: os bans ficam nesse canto
    assert whole[100, 5, 0] == 200 and not whole[cx.CARD_Y:].any()


def test_tile_found_too_narrow_keeps_the_end_of_the_line():
    """SSG 8/30: uma das telas foi achada com 606 px (ela tem 626): o fim da linha do feed tem que entrar."""
    frame = np.zeros((1080, 1920, 3), np.uint8)
    frame[260:272, 1286 + 600:1286 + 618] = 255                      # o ícone de quem morreu, na ponta da linha
    layout = cx.pack([(5, (1286, 172, 606, 330))])
    image, _ = cx.mosaic(layout, {5: frame})
    _, _, _, _, _, x, y, w, h = layout[0]
    assert (image[y:y + h, x:x + w] == 255).all(axis=2).sum() == 12 * 18
    # e o que passa do quadro (tela única, de borda a borda) fica preto
    image, _ = cx.mosaic(cx.pack([(0, (0, 0, 1920, 1080))]), {0: np.full((1080, 1920, 3), 200, np.uint8)})
    assert image[5, 1490, 0] == 200 and image[5, 1540, 0] == 0


# ---------------------------------------------------------------- quando gravar

def _times(box, name="feed"):
    s = box.streams.get(name)
    return dict(zip(s.index["t"], s.index["motivo"])) if s else {}


def _room(box):
    """Espera a fila esvaziar: na análise há tempo entre os quadros, e aqui eles vêm sem pausa. Sem isto, a ffmpeg que
    demora a abrir (computador recém-ligado) perde um quadro. Só o ritmo muda: os limites da fila são os do programa."""
    until = time.monotonic() + 30.0
    while box._queue.qsize():
        assert time.monotonic() < until, "a fila não andou"
        time.sleep(0.005)


def test_records_the_moments_that_matter(tmp_path):
    logs = []
    box = _recorder(logs.append)
    frame = np.zeros((1080, 1920, 3), np.uint8)
    for t in np.arange(0.0, 190.0, 0.5):
        lines = [(104.0, int((t - 104) * 2) + 1, t)] if 104 <= t <= 110 else []
        _room(box)
        box.look(float(t), frame, _boxes(frame), [_feed(i, lines) for i in range(5)])
    assert box.finish() is box and box.error is None and not box.lost
    got = _times(box)
    for lo, hi, why in ((10, 40, "escolha"), (104, 105.5, "feed"), (106, 110, "feed"), (177, 179, "banner"),
                        (180, 186, "banner")):
        assert any(lo <= t <= hi and w == why for t, w in got.items()), (lo, hi, why, got)
    assert not [t for t in got if 40 < t < 70]                       # preparação: nada
    idle = [t for t in got if 70 <= t < 100]
    assert 2 <= len(idle) <= 4
    assert len(got) < 40
    assert _times(box, "quadro")
    path = box.store(tmp_path)
    assert path.name == cx.FILE and not list(tmp_path.glob("*.parte")) and "Caixa-preta" in logs[-1]
    with zipfile.ZipFile(path) as z:
        assert sorted(z.namelist()) == ["feed.mkv", "indice.json", "quadro.mkv"] and z.testzip() is None
    assert not Path(box._folder.name).exists()


def test_death_card_only_with_a_kill_or_without_the_bar():
    frame = np.full((1080, 1920, 3), 60, np.uint8)
    red = frame.copy()
    x, y, w, h = FIVE[3][1]
    red[y:y + h, x:x + w] = (20, 20, 160)

    def run(lines, bar):
        box = _recorder()
        puts = []
        box._put = lambda job: puts.append(job) or True
        rows = []
        for t in np.arange(90.0, 104.0, 0.5):
            hit = 100.0 <= t < 101.5
            f = red if hit else frame
            rows += [[t, i, 0 if hit and i == 3 and not bar else 1, []] for i in range(5)]
            now = [(100.0, int((t - 100) * 2) + 1, t)] if lines and t >= 100 else []
            box.look(float(t), f, _boxes(f), [_feed(i, now) for i in range(5)], rows)
        return [(job[1], job[6]) for job in puts if job[0] == "feed" and job[6]], box

    cards, box = run(lines=True, bar=True)
    assert cards[0] == (100.0, (3,)) and len(cards) == cx.CARD_MAX
    assert {r[1] for r in box.reds} == {3}
    assert run(lines=False, bar=False)[0][0] == (100.0, (3,))        # a barra de cima sumiu: morreu
    assert run(lines=False, bar=True)[0] == []                       # só levou tiro


def test_red_wall_is_not_a_death():
    frame = np.full((1080, 1920, 3), (20, 20, 160), np.uint8)
    box = _recorder()
    puts = []
    box._put = lambda job: puts.append(job) or True
    for t in np.arange(90.0, 110.0, 0.5):
        lines = [(100.0, int((t - 100) * 2) + 1, t)] if t >= 100 else []
        box.look(float(t), frame, _boxes(frame), [_feed(i, lines) for i in range(5)])
    assert not [job for job in puts if job[0] == "feed" and job[6]]


def test_tiles_the_feed_does_not_read_are_always_recorded():
    frame = _frame()
    small = [(-1 - i, (10 + 520 * i, 100, 504, 282), frame) for i in range(3)]
    box = _recorder()
    puts = []
    box._put = lambda job: puts.append(job) or True
    for t in np.arange(80.0, 100.0, 0.5):
        box.look(float(t), frame, small, [])
    feed = [job for job in puts if job[0] == "feed"]
    assert len(feed) == 5 and set(feed[0][3]) == {-1, -2, -3}
    # nenhuma tela achada: o quadro inteiro, mais vezes
    puts.clear()
    for t in np.arange(120.0, 140.0, 0.5):
        box.look(float(t), frame, [], [])
    assert len([job for job in puts if job[0] == "full"]) == 5


def test_budget_cuts_the_frames():
    frame = np.zeros((1080, 1920, 3), np.uint8)

    def count(mb, lines=True):
        box = _recorder(windows=[(200.0 * i, 200.0 * i + 70, 200.0 * i + 180) for i in range(36)])
        puts = []
        box._put = lambda job: puts.append(job) or True
        box.streams = {"feed": SimpleNamespace(mb=mb), "quadro": SimpleNamespace(mb=0.0)}
        for t in np.arange(80.0, 170.0, 0.5):
            box.look(float(t), frame, _boxes(frame), [_feed(i, [(80.0, 9, t)] if lines else []) for i in range(5)])
        return [job[1] for job in puts if job[0] == "feed"]

    assert len(count(5.0, lines=False)) <= len(count(0.5, lines=False)) / 1.8
    cut, full = count(5.0), count(0.5)
    assert len(cut) < len(full) * 0.8
    # com linha no feed (ela fica uns 6 s na tela), nunca mais de 4 s sem um quadro
    assert max(np.diff(cut)) <= 4.0


@pytest.mark.parametrize("rounds, times", [(12, 1.0), (36, 1.0), (60, 60 / 36)])
def test_long_lives_get_more_room(monkeypatch, rounds, times):
    """O tamanho é por round: numa live de 5 mapas, o último não fica sem nada."""
    from r6rounds import killfeed

    evs = [SimpleNamespace(t_start=200.0 * i + 180, round_no=i % 12 + 1) for i in range(rounds)]
    monkeypatch.setattr(killfeed, "_windows", lambda maps: [(ev, ev.t_start - 180, ev.t_start + 5, 75.0) for ev in evs])
    monkeypatch.setattr(killfeed, "_holes", lambda maps: [])
    box = cx.Recorder(lambda *_: None, rounds * 300.0)
    box.plan([SimpleNamespace(number=1, rounds=evs)])
    assert box.error is None and len(box.rounds) == rounds
    assert box.mb["feed"] == pytest.approx(cx.MB["feed"] * times)
    assert box.mb["geral"] == pytest.approx(cx.MB["geral"] * max(1.0, rounds * 300 / cx.NORMAL_S))


# ---------------------------------------------------------------- a leitura de volta

def test_box_gives_back_the_pixels(tmp_path):
    box = _recorder()
    frame = _frame()
    kept = frame.copy()
    for t in np.arange(80.0, 96.0, 0.5):
        box.look(float(t), frame, _boxes(frame), [_feed(i, [(80.0, 9, t)]) for i in range(5)])
    assert (frame == kept).all()                                     # só olha
    assert box.finish().store(tmp_path)
    got = readings.load_black_box(tmp_path)
    assert got.index["formato"] == cx.FORMAT and got.index["quadro"] == [1920, 1080]
    found = list(got.frames("feed", 85.0, 90.0))
    assert found and all(85.0 <= t <= 90.0 for _, t, _ in found)
    i, _, image = found[0]
    for index, part in got.cut(i, image).items():
        x, y, w, h = FIVE[index][1]
        x0, y0 = x + int(cx.REGION[0] * w), y
        want = frame[y0:y0 + part.shape[0], x0:x0 + part.shape[1]].astype(int)
        part = part[:, :want.shape[1]]                               # (a última tela acaba na borda do quadro)
        half = part.shape[1] // 2                                    # à direita do canto apagado
        assert np.abs(part.astype(int) - want)[:, half:].mean() < 8
    whole = got.rebuild(i, image)
    assert whole.shape == (1080, 1920, 3)
    x, y, w, h = FIVE[4][1]
    spot = np.s_[y + 40:y + 130, x + w // 2 + 40:x + w - 20]
    assert np.abs(whole[spot].astype(int) - frame[spot]).mean() < 8
    assert readings.load_black_box(tmp_path / "outra") is None


def test_every_frame_comes_back_in_its_place(tmp_path):
    """O quadro n do vídeo é o n do índice (nenhum repetido, pulado nem trocado pelo H.264)."""
    box = _recorder()
    box.layouts = [cx.pack([FIVE[0]])]
    x, y, w, _ = FIVE[0][1]
    left = x + int(cx.REGION[0] * w)
    for n in range(90):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        for bit in range(7):                                         # o número do quadro, em blocos claros e escuros
            frame[y + 5:y + 45, left + 24 * bit:left + 24 * (bit + 1)] = 220 if n >> bit & 1 else 20
        while not box._put(("feed", float(n), 0, {0: frame}, "feed", False, ())):
            pass
    assert box.finish().store(tmp_path)
    got = [(i, t, sum(int(image[25, 24 * bit + 12, 0] > 120) << bit for bit in range(7)))
           for i, t, image in readings.load_black_box(tmp_path).frames("feed")]
    assert got == [(n, float(n), n) for n in range(90)]


# ---------------------------------------------------------------- falhas

def _drive(box, n=60):
    frame = _frame()
    for t in np.arange(80.0, 80.0 + n / 2, 0.5):
        box.look(float(t), frame, _boxes(frame), [_feed(i, [(80.0, 9, t)]) for i in range(5)])


def test_without_ffmpeg_only_a_warning(monkeypatch, tmp_path):
    monkeypatch.setattr(tools, "ffmpeg_exe", lambda: str(tmp_path / "nao_existe"))
    logs = []
    box = _recorder(logs.append)
    _drive(box)
    assert box.finish() is None and box.error
    assert len(logs) == 1 and "a análise continua igual" in logs[0]


def test_ffmpeg_that_dies_only_a_warning(monkeypatch):
    real = subprocess.Popen
    monkeypatch.setattr(cx.subprocess, "Popen",
                        lambda cmd, **kw: real([sys.executable, "-c", "import sys; sys.exit('disco cheio')"], **kw))
    logs = []
    box = _recorder(logs.append)
    _drive(box)
    box.finish()
    box.discard()
    assert box.error and len(logs) == 1


def test_ffmpeg_that_hangs_never_holds_the_analysis(monkeypatch):
    real = subprocess.Popen
    monkeypatch.setattr(cx.subprocess, "Popen",
                        lambda cmd, **kw: real([sys.executable, "-c", "import time; time.sleep(60)"], **kw))
    monkeypatch.setattr(cx, "PUT_S", 0.01)
    monkeypatch.setattr(cx, "FINISH_S", 0.5)
    logs = []
    box = _recorder(logs.append)
    frame = _frame()
    for t in np.arange(80.0, 380.0, 0.5):
        box.look(float(t), frame, _boxes(frame), [_feed(i, [(80.0, 9, t)]) for i in range(5)])
    assert box.lost >= 1
    box.finish()
    box.discard()
    assert box.error and not box._thread.is_alive() and len(logs) == 1


def test_full_disk_when_saving_keeps_the_readings(monkeypatch, tmp_path):
    logs = []
    box = _recorder(logs.append)
    _drive(box, 10)
    box = box.finish()

    class Full(zipfile.ZipFile):
        def open(self, name, mode="r", *args, **kwargs):
            if getattr(name, "filename", name).endswith(".mkv"):
                raise OSError(28, "No space left on device")
            return super().open(name, mode, *args, **kwargs)

    monkeypatch.setattr(cx.zipfile, "ZipFile", Full)
    (tmp_path / cx.FILE).write_bytes(b"de outra analise")
    path = readings.save(tmp_path, {"formato": readings.FORMAT, cx.KEY: box})
    assert readings.load(path) == {"formato": readings.FORMAT}
    assert [p.name for p in tmp_path.iterdir()] == [readings.FILE]
    assert "No space left" in logs[-1]


def test_slow_moment_loses_frames_but_not_the_rest_of_the_live(monkeypatch, tmp_path):
    """O computador engasga (o ffmpeg fica sem vez): os quadros da hora se perdem, a espera é curta e, quando passa,
    a caixa-preta volta a gravar."""
    real, hold = cx.Recorder._do_feed, threading.Event()

    def slow(self, *args):
        hold.wait(30)
        real(self, *args)

    monkeypatch.setattr(cx.Recorder, "_do_feed", slow)
    monkeypatch.setattr(cx, "PUT_S", 0.05)
    monkeypatch.setattr(cx, "WAIT_S", 0.3)
    frame, box = _frame(), _recorder(windows=((0.0, 70.0, 900.0),))
    t0 = time.perf_counter()
    for t in np.arange(80.0, 400.0, 0.5):
        box.look(float(t), frame, _boxes(frame), [_feed(i, [(80.0, 9, t)]) for i in range(5)])
    assert time.perf_counter() - t0 < 10 and box.waited < 1.0
    assert box.lost > 50 and box.error is None
    hold.set()
    while box._queue.qsize():
        time.sleep(0.01)
    monkeypatch.setattr(cx, "WAIT_S", 30.0)
    for t in np.arange(500.0, 520.0, 0.5):
        box.look(float(t), frame, _boxes(frame), [_feed(i, [(80.0, 9, t)]) for i in range(5)])
    assert box.finish() is box and box.error is None
    assert [t for t in _times(box) if t >= 500.0]
    assert box.store(tmp_path) and readings.load_black_box(tmp_path).index["perdidos"] == box.lost


def test_almost_full_disk_is_left_for_the_sheets(monkeypatch, tmp_path):
    logs = []
    box = _recorder(logs.append)
    _drive(box, 10)
    monkeypatch.setattr(cx.shutil, "disk_usage", lambda _: SimpleNamespace(free=50e6))
    assert box.finish().store(tmp_path) is None
    assert not list(tmp_path.iterdir()) and "disco quase cheio" in logs[-1]


def test_antivirus_holding_the_new_file_is_only_a_wait(monkeypatch, tmp_path):
    box = _recorder()
    _drive(box, 10)
    real, calls = cx.os.replace, []

    def busy(src, dst):
        calls.append(src)
        if len(calls) < 3:
            raise PermissionError(13, "Acesso negado")
        real(src, dst)

    monkeypatch.setattr(cx.os, "replace", busy)
    monkeypatch.setattr(cx.time, "sleep", lambda _: None)
    assert box.finish().store(tmp_path) and len(calls) == 3
    assert [p.name for p in tmp_path.iterdir()] == [cx.FILE]


def test_folder_that_cannot_be_written_is_only_a_warning(monkeypatch, tmp_path):
    logs = []
    box = _recorder(logs.append)
    _drive(box, 10)
    (tmp_path / "arquivo").write_text("no lugar da pasta")
    assert box.finish().store(tmp_path / "arquivo" / "live") is None and len(logs) == 1
    # sem lugar para a pasta temporária
    monkeypatch.setattr(cx.tempfile, "tempdir", str(tmp_path / "tambem_nao"))
    box = _recorder(logs.append)
    _drive(box, 10)
    assert box.finish() is None and box.error and len(logs) == 2


@pytest.mark.parametrize("text", [
    r"No space left on device: 'C:\Users\Fulano de Tal\AppData\Local\Temp\caixa\feed.mkv'",
    r"No space left on device: 'C:\\Users\\Fulano de Tal\\feed.mkv'",
    "C:/Users/Fulano de Tal/feed.mkv: I/O error", r"\\servidor\Fulano\feed.mkv", "/home/fulano/x/feed.mkv: I/O error"])
def test_nothing_of_the_computer_in_the_error(text):
    said = cx._plain(OSError(text))
    assert "ulano" not in said and "feed.mkv" in said and said.startswith("OSError: ")


@pytest.mark.parametrize("where", ["_look", "_put", "_do_feed"])
def test_any_error_inside_is_swallowed(monkeypatch, where):
    def boom(*args, **kwargs):
        raise MemoryError("sem memória")

    monkeypatch.setattr(cx.Recorder, where, boom)

    def bad_log(*_):
        raise RuntimeError("nem o registro")

    box = _recorder(bad_log)
    _drive(box, 10)
    box.scan_frame(1.0, _frame(), False, False)
    until = time.monotonic() + 30.0                 # o erro da fila vem de outra linha de execução: antes do ``plan(None)``
    while box.error is None and time.monotonic() < until:
        time.sleep(0.01)
    box.plan(None)
    box.finish()
    box.discard()
    assert "sem memória" in box.error


def test_one_bad_frame_is_only_lost(tmp_path):
    box = _recorder()
    _drive(box, 10)
    frame = _frame()
    box.look(86.0, frame, [(0, (1900, 1070, 626, 352), frame), (1, (-5, 3000, 626, 352), frame)], [])
    box._put(("feed", 86.5, 99, {}, "feed", False, ()))              # mosaico que não existe
    _drive(box, 10)
    assert box.finish() is box and box.error is None and box.lost == 1
    assert box.store(tmp_path)


def test_the_first_lost_frame_is_said(monkeypatch, tmp_path):
    """Um quadro torto não desliga a caixa-preta, mas o registro diz quantos se perderam e qual foi o primeiro erro."""
    logs = []
    box = _recorder(logs.append)
    _drive(box, 10)
    box._put(("feed", 86.5, 99, {}, "feed", False, ()))              # mosaico que não existe
    _drive(box, 10)
    assert box.finish().store(tmp_path) and box.error is None
    assert "1 perdidos, 1 por erro (o primeiro: IndexError: " in logs[-1]
    assert readings.load_black_box(tmp_path).index["erro"] is None   # (o relógio não a trata como parada no meio)


@pytest.mark.parametrize("where", [("_look",), ("_do_feed", "_do_full")])
def test_all_frames_lost_is_said(monkeypatch, where):
    """Todos os quadros com erro, e menos deles que o de desligar: antes a live ficava sem a caixa-preta e sem aviso."""
    def boom(*args, **kwargs):
        raise ValueError("recorte torto")

    for name in where:
        monkeypatch.setattr(cx.Recorder, name, boom)
    monkeypatch.setattr(cx, "MAX_BAD", 10 ** 6)
    logs = []
    box = _recorder(logs.append)
    _drive(box, 10)
    assert box.finish() is None and len(logs) == 1 and "ValueError: recorte torto" in logs[0]


def test_all_frames_lost_to_a_busy_computer_is_said(monkeypatch):
    monkeypatch.setattr(cx.Recorder, "_put", lambda self, job: setattr(self, "lost", self.lost + 1))
    logs = []
    box = _recorder(logs.append)
    _drive(box, 10)
    assert box.finish() is None and len(logs) == 1 and "o computador não deu conta" in logs[0]


def test_an_exit_inside_the_thread_does_not_hang_it(monkeypatch):
    def leave(*args, **kwargs):
        raise SystemExit("saiu")

    monkeypatch.setattr(cx.Recorder, "_do_feed", leave)
    monkeypatch.setattr(cx.Recorder, "_do_full", leave)
    logs = []
    box = _recorder(logs.append)
    _drive(box, 10)
    assert box.finish() is None and len(logs) == 1 and "SystemExit: saiu" in logs[0]


@pytest.mark.parametrize("held", [False, True])
def test_the_old_box_that_goes_is_said(monkeypatch, tmp_path, held):
    logs = []
    box = _recorder(logs.append)
    _drive(box, 10)
    (tmp_path / cx.FILE).write_bytes(b"de outra analise")
    monkeypatch.setattr(cx.shutil, "disk_usage", lambda _: SimpleNamespace(free=50e6))
    if held:
        monkeypatch.setattr(cx.Path, "unlink", lambda self, **_: (_ for _ in ()).throw(PermissionError(13, "em uso")))
    assert box.finish().store(tmp_path) is None and len(logs) == 1 and "disco quase cheio" in logs[0]
    assert ("continua na pasta" in logs[0]) == held == (tmp_path / cx.FILE).exists() and ("foi apagada" in logs[0]) == (not held)


def test_without_a_box_the_old_file_goes(tmp_path):
    (tmp_path / cx.FILE).write_bytes(b"de outra analise")
    readings.save(tmp_path, {"formato": readings.FORMAT})
    assert not (tmp_path / cx.FILE).exists()


# ---------------------------------------------------------------- na análise

def test_real_full_screen_live_same_readings_with_and_without_the_box(tmp_path):
    """16 s de verdade de uma live de uma tela só: as leituras e os rounds são os mesmos, com e sem a caixa-preta."""
    from r6rounds.banner import BannerReader

    reader, got = BannerReader(), {}
    for name in ("com", "sem"):
        stats, logs = ScanStats(), []
        maps = scan(VideoSource(path=CLIP_DZ, title="vs DZ - 12/10"), reader,
                    Options(rescan=False, lobby=False, box=name == "com"), log=logs.append, stats=stats)
        (tmp_path / name).mkdir()
        readings.save(tmp_path / name, stats.readings)
        got[name] = json.dumps(readings.load(tmp_path / name / readings.FILE), sort_keys=True), [m.letters for m in maps]
    assert got["com"] == got["sem"]
    assert not (tmp_path / "sem" / cx.FILE).exists()
    box = readings.load_black_box(tmp_path / "com")
    assert "banner" in box.videos["geral"]["motivo"] and box.index["erro"] is None
    assert len(list(box.frames("geral"))) == len(box.videos["geral"]["t"]) >= 2


def test_analysis_that_breaks_leaves_nothing_behind(monkeypatch, tmp_path):
    from r6rounds import analyze

    monkeypatch.setattr(cx.tempfile, "tempdir", str(tmp_path))
    made = []
    real = cx.Recorder
    monkeypatch.setattr(cx, "Recorder", lambda *args: made.append(real(*args)) or made[-1])

    def boom(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(analyze, "_finish_scan", boom)
    from r6rounds.banner import BannerReader

    with pytest.raises(KeyboardInterrupt):
        scan(VideoSource(path=CLIP_DZ, title="x"), BannerReader(), Options(rescan=False, lobby=False),
             log=lambda *_: None)
    assert made[0].streams and not made[0]._thread.is_alive()
    assert not list(tmp_path.glob(cx.PREFIX + "*"))


def test_in_a_set_with_parts_the_box_stays_out_of_the_folder_that_is_sent(tmp_path):
    """O zip da subpasta (4 lives) não leva a caixa-preta: ela fica em <conjunto>/caixa_preta/<vídeo>.zip."""
    live = tmp_path / "junho" / "junho_parte_2" / "SSG 6 16"
    live.mkdir(parents=True)
    assert cx.box_path(live) == tmp_path / "junho" / "caixa_preta" / "SSG 6 16.zip"
    assert cx.box_path(tmp_path / "SSG 6 16") == tmp_path / "SSG 6 16" / cx.FILE
    box, frame = _recorder(), _frame()
    for t in np.arange(80.0, 84.0, 0.5):
        box.look(float(t), frame, _boxes(frame), [_feed(i, [(80.0, 9, t)]) for i in range(5)])
    data = {cx.KEY: box if box.finish() else None}
    readings.save(live, data)
    assert [p.name for p in live.iterdir()] == [readings.FILE]
    assert readings.load_black_box(live) is not None
    readings.save(live, {})                             # analisada de novo sem ela: a velha não fica
    assert readings.load_black_box(live) is None
