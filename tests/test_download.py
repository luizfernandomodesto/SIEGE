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
    assert source.date is None or len(source.date) == 10      # AAAA-MM-DD quando o site informa
    assert any("download concluído" in line for line in logs)


def test_video_date_from_ytdlp():
    assert video._iso_date("20250622") == "2025-06-22"
    assert video._iso_date("NA") is None and video._iso_date("") is None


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


def _fake_download(errors, japan_seen=None):
    calls = []

    def download(url, folder, *, cookies=None, browser=None, max_height=720, log=print, update=True, fast=True,
                 japan=False):
        calls.append(browser if fast else (browser, "simples"))
        if japan_seen is not None:
            japan_seen.append(japan)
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


def test_japan_option_reaches_every_download_attempt(monkeypatch, tmp_path):
    # live no Japão: rápido, simples e Firefox, todos calculam a data no horário do Japão
    seen = []
    download, calls = _fake_download(["ERROR: falhou", BOT], seen)
    monkeypatch.setattr(job, "download", download)
    monkeypatch.setattr(job, "firefox_has_login", lambda: True)
    job._download("https://youtu.be/x", job.JobSettings(videos_dir=tmp_path, japan=True), print)
    assert calls == [None, (None, "simples"), "firefox"] and seen == [True, True, True]


def test_no_fallback_without_firefox(monkeypatch, tmp_path):
    download, calls = _fake_download([BOT])
    monkeypatch.setattr(job, "download", download)
    monkeypatch.setattr(job, "firefox_has_login", lambda: False)
    with pytest.raises(RuntimeError):
        job._download("https://youtu.be/x", job.JobSettings(videos_dir=tmp_path), print)
    assert calls == [None]


def test_other_errors_are_not_retried_with_firefox(monkeypatch, tmp_path):
    # Erro que não é de login: tenta o download simples uma vez, e não o Firefox.
    download, calls = _fake_download(["ERROR: Video unavailable", "ERROR: Video unavailable"])
    monkeypatch.setattr(job, "download", download)
    monkeypatch.setattr(job, "firefox_has_login", lambda: True)
    with pytest.raises(RuntimeError):
        job._download("https://youtu.be/x", job.JobSettings(videos_dir=tmp_path), print)
    assert calls == [None, (None, "simples")]


def test_fast_download_failure_falls_back_to_simple_download(monkeypatch, tmp_path):
    download, calls = _fake_download(["ERROR: fragment 12 not found, unable to continue"])
    monkeypatch.setattr(job, "download", download)
    logs = []
    source = job._download("https://youtu.be/x", job.JobSettings(videos_dir=tmp_path), logs.append)
    assert source.title == "v" and calls == [None, (None, "simples")]
    assert any("download simples" in line for line in logs)


def test_login_errors_skip_the_simple_download(monkeypatch, tmp_path):
    download, calls = _fake_download([BOT])
    monkeypatch.setattr(job, "download", download)
    monkeypatch.setattr(job, "firefox_has_login", lambda: True)
    job._download("https://youtu.be/x", job.JobSettings(videos_dir=tmp_path), print)
    assert calls == [None, "firefox"]


def test_chrome_error_message_points_to_firefox():
    message = job.explain_error(RuntimeError(CHROME))
    assert "Chrome" in message and "Firefox" in message and "cookies.txt" in message


def test_cleanup_removes_only_old_leftover_videos(tmp_path):
    import os
    import time

    old = time.time() - 7 * 3600
    for name in ("abc_720p.mp4", "abc_720p.mp4.part", "abc.mp4.ytdl"):
        f = tmp_path / name
        f.write_bytes(b"x" * 100)
        os.utime(f, (old, old))
    (tmp_path / "recente_720p.mp4").write_bytes(b"y" * 100)   # análise em andamento
    (tmp_path / "anotacoes.txt").write_text("não é vídeo")
    assert job.cleanup_videos(tmp_path) == 300
    assert sorted(p.name for p in tmp_path.iterdir()) == ["anotacoes.txt", "recente_720p.mp4"]


def test_downloaded_video_is_deleted_even_if_analysis_fails(monkeypatch, tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    monkeypatch.setattr(job, "download", lambda *a, **k: VideoSource(path=video, title="v", video_id="v"))

    def broken_scan(*a, **k):
        raise RuntimeError("vídeo corrompido")
    monkeypatch.setattr(job, "scan", broken_scan)
    settings = job.JobSettings(videos_dir=tmp_path, output_dir=tmp_path / "out", delete_video=True)
    with pytest.raises(RuntimeError):
        job.run_job("https://youtu.be/v", None, settings, log=lambda *_: None)
    assert not video.exists()
