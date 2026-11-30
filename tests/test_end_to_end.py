"""Gera um VOD sintético (2 mapas) e confere o W/L de cada round."""

import importlib.util
import os

from r6rounds.analyze import Options, scan
from r6rounds.banner import BannerReader
from r6rounds.report import write_outputs
from r6rounds.video import VideoSource

HERE = os.path.dirname(__file__)


def _load_generator():
    spec = importlib.util.spec_from_file_location("make_synthetic_video", os.path.join(HERE, "make_synthetic_video.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_synthetic_vod(tmp_path):
    gen = _load_generator()
    video = tmp_path / "vod.mp4"
    gen.main(str(video))
    source = VideoSource(path=video, title="sintetico")
    maps = scan(source, BannerReader(), Options(), log=lambda *_: None)
    got = ["".join(ev.result for ev in rounds) for rounds in maps]
    assert got == [gen.MAP1, gen.MAP2]

    out = write_outputs(source, maps, tmp_path / "out")
    assert (out / "mapa1.txt").read_text().split() == list(gen.MAP1)
    assert (out / "relatorio.html").exists()
    assert len(list((out / "banners").glob("*.jpg"))) == len(gen.MAP1) + len(gen.MAP2)
