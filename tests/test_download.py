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


# ---------------------------------------------------------------- login do YouTube

import pytest  # noqa: E402

from r6rounds import job  # noqa: E402
from r6rounds.video import VideoSource  # noqa: E402

BOT = "ERROR: [youtube] edLh24A8LeU: Sign in to confirm you’re not a bot. Use --cookies-from-browser or --cookies"
CHROME = ("ERROR: Could not copy Chrome cookie database. See  https://github.com/yt-dlp/yt-dlp/issues/7271  "
          "for more info")


def _fake_download(errors):
    calls = []

    def download(url, folder, *, cookies=None, browser=None, max_height=720, log=print, update=True):
        calls.append(browser)
        if errors:
            raise RuntimeError(errors.pop(0))
        return VideoSource(path=folder / "v.mp4", title="v", video_id="v")
    return download, calls


@pytest.mark.parametrize("browser, error", [(None, BOT), ("chrome", CHROME), ("edge", BOT)])
def test_falls_back_to_firefox_login(monkeypatch, tmp_path, browser, error):
    download, calls = _fake_download([error])
    monkeypatch.setattr(job, "download", download)
    monkeypatch.setattr(job, "firefox_has_login", lambda: True)
    logs = []
    settings = job.JobSettings(browser=browser, videos_dir=tmp_path)
    source = job._download("https://youtu.be/x", settings, logs.append)
    assert source.title == "v" and calls == [browser, "firefox"]
    assert any("Firefox" in line for line in logs)


def test_no_fallback_without_firefox(monkeypatch, tmp_path):
    download, calls = _fake_download([BOT])
    monkeypatch.setattr(job, "download", download)
    monkeypatch.setattr(job, "firefox_has_login", lambda: False)
    with pytest.raises(RuntimeError):
        job._download("https://youtu.be/x", job.JobSettings(videos_dir=tmp_path), print)
    assert calls == [None]


def test_other_errors_are_not_retried(monkeypatch, tmp_path):
    download, calls = _fake_download(["ERROR: Video unavailable"])
    monkeypatch.setattr(job, "download", download)
    monkeypatch.setattr(job, "firefox_has_login", lambda: True)
    with pytest.raises(RuntimeError):
        job._download("https://youtu.be/x", job.JobSettings(videos_dir=tmp_path), print)
    assert calls == [None]


def test_chrome_error_message_points_to_firefox():
    message = job.explain_error(RuntimeError(CHROME))
    assert "Chrome" in message and "Firefox" in message and "cookies.txt" in message
