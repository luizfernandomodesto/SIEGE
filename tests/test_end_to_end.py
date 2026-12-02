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


def test_discord_grid_live_with_three_matches(tmp_path, reader):
    video = tmp_path / "grid.mp4"
    make_grid_video.main(str(video))
    maps = scan(VideoSource(path=video, title="grade"), reader, Options(), log=lambda *_: None)
    assert [m.letters for m in maps] == [p for _, p in make_grid_video.MATCHES]
    golden.check("grid_3_matches", maps)
    assert [m.name for m in maps] == [n for n, _ in make_grid_video.MATCHES]
    # round ilegível em todas as telas e round sem banner: os dois resolvidos pelo placar
    assert maps[0].rounds[4].how in ("placar", "linha do tempo")
    assert maps[1].rounds[2].how in ("placar", "linha do tempo")
    assert all(ev.score_checked for m in maps for ev in m.rounds)
    # "ROUND 1" no lugar do round 7, sem lobby antes: leitura errada, não remake
    assert not any(m.remake or m.discarded for m in maps)
    assert any("sem lobby antes" in n for n in maps[1].rounds[6].notes)
