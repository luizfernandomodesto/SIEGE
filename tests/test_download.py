"""Testa o download (yt-dlp como programa separado) com um vídeo local via file://."""

import subprocess

from r6rounds import tools, video


def test_download_parses_ytdlp_output(tmp_path, monkeypatch):
    src = tmp_path / "src" / "partida.mp4"
    src.parent.mkdir()
    subprocess.run([tools.ffmpeg_exe(), "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=10",
                    "-t", "2", "-pix_fmt", "yuv420p", str(src)], check=True, **tools.hidden())
    base = tools.ytdlp_command()
    monkeypatch.setattr(video, "ytdlp_command", lambda: base + ["--enable-file-urls"])
    logs = []
    source = video.download(src.resolve().as_uri(), tmp_path / "videos", log=logs.append, update=False)
    assert source.path.exists() and source.path.parent == tmp_path / "videos"
    assert source.video_id == "partida"
    assert source.title == "partida"
    assert any("download concluído" in line for line in logs)


def test_download_reports_ytdlp_error(tmp_path, monkeypatch):
    base = tools.ytdlp_command()
    monkeypatch.setattr(video, "ytdlp_command", lambda: base + ["--enable-file-urls"])
    try:
        video.download((tmp_path / "nao_existe.mp4").as_uri(), tmp_path / "videos", log=lambda *_: None,
                       update=False)
    except RuntimeError as exc:
        assert "ERROR" in str(exc)
    else:
        raise AssertionError("deveria falhar")
