"""Gera VODs sintéticos e confere o W/L de cada round, de ponta a ponta."""

import golden
import make_grid_video
import make_synthetic_video
import pytest

from r6rounds.analyze import Options, scan
from r6rounds.banner import BannerReader
from r6rounds.report import write_outputs
from r6rounds.video import VideoSource


@pytest.fixture(scope="module")
def reader():
    return BannerReader()


def test_single_pov_vod(tmp_path, reader):
    video = tmp_path / "vod.mp4"
    make_synthetic_video.main(str(video))
    source = VideoSource(path=video, title="sintetico")
    maps = scan(source, reader, Options(), log=lambda *_: None)
    assert [m.letters for m in maps] == [make_synthetic_video.MAP1, make_synthetic_video.MAP2]
    golden.check("single_pov", maps)

    out = write_outputs(source, maps, tmp_path / "out")
    assert (out / "mapa1.txt").read_text().split() == list(make_synthetic_video.MAP1)
    assert (out / "relatorio.html").exists()
    n_rounds = len(make_synthetic_video.MAP1) + len(make_synthetic_video.MAP2)
    # banner de todo round, menos o cinza que só foi resolvido pelo placar
    assert len(list((out / "banners").glob("*.jpg"))) >= n_rounds - 1


def test_discord_grid_live_with_three_matches(tmp_path, reader, monkeypatch):
    from r6rounds import analyze, readings
    from r6rounds.analyze import ScanStats

    # Um leitor de OCR só, como antes da leitura em paralelo (o outro teste da
    # grade usa 2 auxiliares): os dois caminhos têm que dar o gabarito congelado.
    monkeypatch.setattr(analyze, "ocr_helpers", lambda cpus=None: 0)

    video = tmp_path / "grid.mp4"
    make_grid_video.main(str(video))
    stats = ScanStats()
    source = VideoSource(path=video, title="grade")
    maps = scan(source, reader, Options(), log=lambda *_: None, stats=stats)
    assert [m.letters for m in maps] == [p for _, p in make_grid_video.MATCHES]
    golden.check("grid_3_matches", maps)
    # As leituras gravadas com os resultados (leituras.json.gz) refazem as mesmas decisões.
    out = write_outputs(source, maps, tmp_path / "out", readings=stats.readings)
    again = readings.replay(readings.load(out / readings.FILE))
    assert ([{**m, "lobbies": []} for m in golden.fingerprint(again)]
            == [{**m, "lobbies": []} for m in golden.fingerprint(maps)])
    assert [m.name for m in maps] == [n for n, _ in make_grid_video.MATCHES]
    # round ilegível em todas as telas e round sem banner: os dois resolvidos pelo placar
    assert maps[0].rounds[4].how in ("placar", "linha do tempo")
    assert maps[1].rounds[2].how in ("placar", "linha do tempo")
    assert all(ev.score_checked for m in maps for ev in m.rounds)
    # "ROUND 1" no lugar do round 7, sem lobby antes: leitura errada, não remake
    assert not any(m.remake or m.discarded for m in maps)
    assert any("sem lobby antes" in n for n in maps[1].rounds[6].notes)


def test_grid_live_with_keyframes_every_5_s(tmp_path, reader, monkeypatch):
    """Como as lives de vocês ("quadros-chave a cada 5.0 s"): o vídeo inteiro é
    decodificado. Mesmo resultado, e todas as decisões congeladas.

    Com 2 leitores de OCR auxiliares (o que um PC de 12 núcleos usa): as telas
    do mesmo quadro são lidas ao mesmo tempo, sem mudar nenhuma decisão."""
    import subprocess

    from r6rounds import analyze
    from r6rounds.tools import ffmpeg_exe, hidden

    monkeypatch.setattr(analyze, "ocr_helpers", lambda cpus=None: 2)

    grid = tmp_path / "grid.mp4"
    make_grid_video.main(str(grid))
    video = tmp_path / "grid30_gop5.mp4"
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(grid), "-vf", "fps=30", "-c:v", "libx264",
                    "-preset", "veryfast", "-g", "150", "-keyint_min", "150", "-sc_threshold", "0", "-bf", "2",
                    "-crf", "24", "-pix_fmt", "yuv420p", str(video)], check=True, **hidden())
    logs = []
    maps = scan(VideoSource(path=video, title="grade"), reader, Options(), log=logs.append)
    assert any("decodificando o vídeo inteiro" in line for line in logs)
    assert [m.letters for m in maps] == [p for _, p in make_grid_video.MATCHES]
    golden.check("grid_3_matches_keyframes_5s", maps)


def test_two_analyses_at_once_give_the_same_result(tmp_path, reader):
    """A fila analisa dois vídeos ao mesmo tempo (cada um com o seu leitor de OCR):
    cada análise tem que sair idêntica à feita sozinha, decisão por decisão."""
    import threading

    video = tmp_path / "vod.mp4"
    make_synthetic_video.main(str(video))
    source = VideoSource(path=video, title="sintetico")
    alone = golden.fingerprint(scan(source, reader, Options(), log=lambda *_: None))
    results = {}

    def run(name, r):
        results[name] = golden.fingerprint(scan(source, r, Options(), log=lambda *_: None))

    threads = [threading.Thread(target=run, args=(name, r)) for name, r in (("a", reader), ("b", BannerReader()))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results["a"] == alone and results["b"] == alone


def test_ocr_helpers_by_cpu_count():
    """Leitores de OCR extras por análise: cada OCR usa 2 núcleos e, com 6 núcleos
    ou mais, a fila analisa 2 vídeos ao mesmo tempo."""
    from r6rounds.analyze import ocr_helpers

    assert [ocr_helpers(n) for n in (1, 2, 4, 6, 8, 12, 16, 32)] == [0, 0, 1, 0, 1, 2, 3, 3]


def test_light_mode_gives_the_same_result(tmp_path, reader):
    """Uso do computador "leve" (1 vídeo por vez, sem leitores de OCR extras, ffmpeg e
    OpenCV com 2 núcleos): demora mais, mas todas as decisões são as mesmas."""
    from r6rounds import effort

    before = effort.mode()
    effort.set_mode(effort.LIGHT)
    try:
        video = tmp_path / "grid.mp4"
        make_grid_video.main(str(video))
        maps = scan(VideoSource(path=video, title="grade"), reader, Options(), log=lambda *_: None)
    finally:
        effort.set_mode(before)
    assert [m.letters for m in maps] == [p for _, p in make_grid_video.MATCHES]
    golden.check("grid_3_matches", maps)
