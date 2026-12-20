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


def test_japan_live_gets_the_date_from_the_list(tmp_path, monkeypatch):
    # o mesmo caminho do download de verdade: o id do vídeo está na lista do Japão
    src = tmp_path / "src" / "DqrYlVf1RzE.mp4"
    src.parent.mkdir()
    subprocess.run([tools.ffmpeg_exe(), "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=10",
                    "-t", "1", "-pix_fmt", "yuv420p", str(src)], check=True, **tools.hidden())
    base = tools.ytdlp_command()
    monkeypatch.setattr(video, "ytdlp_command", lambda: base + ["--enable-file-urls"])
    source = video.download(src.resolve().as_uri(), tmp_path / "videos", log=lambda *_: None, update=False)
    assert source.video_id == "DqrYlVf1RzE" and source.date == "2026-11-05"     # Falcons, data da lista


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


def _fake_download(errors):
    calls = []

    def download(url, folder, *, cookies=None, browser=None, max_height=720, log=print, update=True, fast=True):
        calls.append(browser if fast else (browser, "simples"))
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


@pytest.mark.parametrize("browser, error", [(None, BOT), ("chrome", CHROME)])
def test_firefox_login_also_falls_back_to_simple_download(monkeypatch, tmp_path, browser, error):
    # M80 6/15 na 0.17.4: o login do Chrome falhou, o Firefox baixou do jeito rápido, faltou o
    # pedaço 5 e o erro foi direto para a tela, sem tentar o download simples com o Firefox.
    download, calls = _fake_download([error, "ERROR: fragment 5 not found, unable to continue"])
    monkeypatch.setattr(job, "download", download)
    monkeypatch.setattr(job, "firefox_has_login", lambda: True)
    logs = []
    settings = job.JobSettings(browser=browser, videos_dir=tmp_path)
    source = job._download("https://youtu.be/x", settings, logs.append)
    assert source.title == "v" and calls == [browser, "firefox", ("firefox", "simples")]
    assert any("Firefox" in line for line in logs) and any("download simples" in line for line in logs)


def test_firefox_simple_download_failure_reaches_the_screen(monkeypatch, tmp_path):
    fragment = "ERROR: fragment 5 not found, unable to continue"
    download, calls = _fake_download([CHROME, fragment, "ERROR: unable to download video data: HTTP Error 403"])
    monkeypatch.setattr(job, "download", download)
    monkeypatch.setattr(job, "firefox_has_login", lambda: True)
    with pytest.raises(RuntimeError, match="403"):
        job._download("https://youtu.be/x", job.JobSettings(browser="chrome", videos_dir=tmp_path), print)
    assert calls == ["chrome", "firefox", ("firefox", "simples")]


def test_missing_fragment_message_says_the_video_did_not_come_whole():
    message = job.explain_error(RuntimeError("ERROR: fragment 5 not found, unable to continue"))
    assert "pedaço" in message and "fragment 5" in message
    message = job.explain_error(RuntimeError("o vídeo baixado veio incompleto (0:04:10 de 3:20:00)"))
    assert "pedaço" in message and "incompleto" in message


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


# ---------------------------------------------------------------- andamento e download parado

import sys  # noqa: E402
import textwrap  # noqa: E402


def _progress(done, total="NA", estimate="NA", speed="NA", index="NA", count="NA", status="downloading"):
    return f"{done} {total} {estimate} {speed} {index} {count} {status}"


def test_progress_never_shows_a_fake_100_percent():
    # Começo de um download em que o yt-dlp ainda não sabe o tamanho: a estimativa
    # é igual ao que já baixou. Antes aparecia "100% de 0 MB" e não mudava mais.
    pct, text = video.DownloadProgress.describe(video.DownloadProgress.parse(_progress(350000, estimate=350000)))
    assert pct is None and "100%" not in text and "0 MB" in text
    pct, text = video.DownloadProgress.describe(
        video.DownloadProgress.parse(_progress(850e6, estimate=850e6, speed=12e6)))
    assert pct is None and text.strip() == "baixando... 850 MB, 12.0 MB/s"


def test_progress_from_fragments_or_total_size():
    pct, text = video.DownloadProgress.describe(
        video.DownloadProgress.parse(_progress(900e6, estimate=920e6, speed=8.5e6, index=230, count=1000)))
    assert pct == 23 and text.strip() == "baixando... 23% (900 de 920 MB, 8.5 MB/s)"
    pct, text = video.DownloadProgress.describe(video.DownloadProgress.parse(_progress(1850e6, total=3700e6)))
    assert pct == 50 and text.strip() == "baixando... 50% (1850 de 3700 MB)"
    pct, _ = video.DownloadProgress.describe(video.DownloadProgress.parse(_progress(5e6, status="finished")))
    assert pct == 100


def test_video_already_downloaded_shows_its_size():
    # O yt-dlp acha o vídeo já baixado: "terminou" sem bytes baixados. Antes saía "100% (0 de 4920 MB)".
    pct, text = video.DownloadProgress.describe(video.DownloadProgress.parse(_progress("NA", total=4920e6,
                                                                                     status="finished")))
    assert pct == 100 and text.strip() == "baixando... 100% (4920 de 4920 MB)"


def test_progress_is_logged_every_10_percent_or_every_30_seconds():
    logs = []
    progress = video.DownloadProgress(logs.append)
    progress.update(_progress(1e6, estimate=1e6), now=0)          # tamanho desconhecido: só MB
    progress.update(_progress(2e6, estimate=2e6), now=10)         # 10 s depois: não repete
    progress.update(_progress(9e6, estimate=9e6), now=31)         # 30 s depois: escreve de novo
    progress.update(_progress(10e6, index=5, count=100), now=32)  # primeira porcentagem
    progress.update(_progress(11e6, index=9, count=100), now=33)
    progress.update(_progress(30e6, index=15, count=100), now=34)
    assert [line.strip() for line in logs] == ["baixando... 1 MB", "baixando... 9 MB", "baixando... 5% (10 MB)",
                                               "baixando... 15% (30 MB)"]


def test_retry_warnings_show_up_in_the_log_at_most_once_a_minute():
    logs = []
    progress = video.DownloadProgress(logs.append)
    retry = "[download] Got error: HTTP Error 403: Forbidden. Retrying fragment 12 (1/10)..."
    for t in (0, 20, 59, 61):
        progress.warning(retry, now=t)
    progress.warning("[youtube] Extracting URL: https://youtu.be/x", now=200)
    assert len(logs) == 2 and all("aviso do download" in line and "403" in line for line in logs)


def _fake_ytdlp(tmp_path, monkeypatch, body: str):
    script = tmp_path / "fake_ytdlp.py"
    script.write_text(textwrap.dedent(body), encoding="utf-8")
    monkeypatch.setattr(video, "ytdlp_command", lambda: [sys.executable, str(script)])


@pytest.mark.parametrize("body", [
    # nada chega do yt-dlp
    """
    import time
    print("R6META x\\thttps://youtu.be/x\\t\\t\\t\\t\\tpartida", flush=True)
    time.sleep(60)
    """,
    # o yt-dlp continua mandando andamento, mas sem nenhum byte novo
    """
    import time
    print("R6META x\\thttps://youtu.be/x\\t\\t\\t\\t\\tpartida", flush=True)
    for _ in range(600):
        print("R6PROG 5000000 NA 5000000 NA 3 1000 downloading", flush=True)
        time.sleep(0.1)
    """,
])
def test_stalled_download_is_stopped(tmp_path, monkeypatch, body):
    import time

    _fake_ytdlp(tmp_path, monkeypatch, body)
    monkeypatch.setattr(video, "STALL_S", 1.5)
    monkeypatch.setattr(video, "_POLL_S", 0.2)
    t0 = time.monotonic()
    with pytest.raises(RuntimeError, match="parado"):
        video.download("https://youtu.be/x", tmp_path / "videos", log=lambda *_: None, update=False)
    assert time.monotonic() - t0 < 20
    # não é erro de login: o programa tenta de novo com o download simples
    assert not job._needs_login(RuntimeError("o download ficou parado por 5 min"))


def test_slow_download_that_keeps_moving_is_not_stopped(tmp_path, monkeypatch):
    # devagar, mas sempre com bytes novos; e a etapa final (juntar o arquivo) pode demorar
    out = tmp_path / "videos" / "x_720p.mp4"
    _fake_ytdlp(tmp_path, monkeypatch, f"""
    import pathlib, time
    print("R6META x\\thttps://youtu.be/x\\t\\t\\t\\t20250622\\tpartida", flush=True)
    for i in range(1, 11):
        print(f"R6PROG {{i * 1000000}} NA {{i * 1000000}} 1000000 {{i}} 10 downloading", flush=True)
        time.sleep(0.4)
    print("R6PROG 10000000 10000000 NA NA 10 10 finished", flush=True)
    print("[FixupM3u8] Fixing MPEG-TS in MP4 container", flush=True)
    time.sleep(2.5)
    pathlib.Path({str(out)!r}).write_bytes(b"x")
    print("R6FILE " + {str(out)!r}, flush=True)
    """)
    monkeypatch.setattr(video, "STALL_S", 1.5)
    monkeypatch.setattr(video, "_POLL_S", 0.2)
    logs = []
    source = video.download("https://youtu.be/x", tmp_path / "videos", log=logs.append, update=False)
    assert source.path == out and source.date == "2025-06-22"
    assert any("100%" in line for line in logs) and any("download concluído" in line for line in logs)


def test_queue_row_shows_download_progress():
    gui = pytest.importorskip("r6rounds.gui")
    assert gui.download_label("  baixando... 23% (850 de 3700 MB, 12.0 MB/s)") == "Baixando 23%"
    assert gui.download_label("  baixando... 850 MB, 12.0 MB/s") == "Baixando 850 MB"
    assert gui.download_label("O download rápido falhou (o download ficou parado por 5 min); tentando o "
                              "download simples...") == "Baixando de novo"
    assert gui.download_label("  download concluído.") == "Baixado, na fila"
    assert gui.download_label("  aviso do download: Got error: HTTP Error 403") is None


# ---------------------------------------------------------------- vídeo incompleto (M80 6/15 na 0.17.2)

def _clip(path, seconds):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([tools.ffmpeg_exe(), "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=10",
                    "-t", str(seconds), "-pix_fmt", "yuv420p", str(path)], check=True, **tools.hidden())
    return path


def test_reading_that_stops_before_the_end_is_retried_without_gpu_and_then_fails(tmp_path, monkeypatch):
    """O arquivo diz 200 s e o ffmpeg para em 20 s: tenta de novo sem a GPU do ponto onde parou e,
    parando de novo, dá erro (antes a análise seguia com os 20 s e saía "Nenhum round encontrado")."""
    clip = _clip(tmp_path / "v.mp4", 20)
    assert [t for t, _ in video.iter_frames(clip, 1.0)] == [float(t) for t in range(20)]   # inteiro: sem erro
    real = video.probe
    monkeypatch.setattr(video, "probe", lambda p: (*real(p)[:2], 200.0))
    got = []
    with pytest.raises(video.VideoReadError) as err:
        for t, _ in video.iter_frames(clip, 1.0):
            got.append(t)
    assert got == [float(t) for t in range(20)]
    assert (err.value.reached, err.value.expected) == (20.0, 200.0) and "0:20 de 3:20" in str(err.value)
    # trecho pedido que acaba antes do fim do arquivo: não é erro
    assert len(list(video.iter_frames(clip, 1.0, start=5.0, end=15.0))) == 10


def test_the_registro_says_how_the_video_was_read(tmp_path, monkeypatch):
    """O registro diz, por etapa, quantas passadas do ffmpeg, qual decodificador (GPU ou CPU),
    quanto a análise esperou por quadro e a CPU: para medir no PC do analista. Os quadros são os
    mesmos de sempre."""
    clip = _clip(tmp_path / "v.mp4", 6)
    mark = video.stage_mark()
    frames = [(t, f.tobytes()) for t, f in video.iter_frames(clip, 1.0)]
    stages: dict = {}
    video.add_stage(stages, "varredura", mark)
    a = stages["varredura"]
    assert (a["passes"], a["frames"]) == (1, 6) and len(frames) == 6
    (decoder,) = a["dec"]
    assert decoder.startswith(("GPU ", "CPU")), decoder
    text = video.stages_text(stages)
    assert text.startswith("varredura 0:") and "1 passada(s) do ffmpeg" in text and "6 quadros" in text
    assert "esperando quadro" in text and "CPU do Python" in text
    # leitura que para no meio (ex.: achou o lobby): conta os quadros entregues
    mark = video.stage_mark()
    for i, _ in enumerate(video.iter_frames(clip, 1.0)):
        if i == 3:
            break
    stages = {}
    video.add_stage(stages, "lobby", mark)
    assert (stages["lobby"]["passes"], stages["lobby"]["frames"]) == (1, 4)
    # sem o arquivo do que o ffmpeg diz (ex.: disco cheio), os quadros são os mesmos
    monkeypatch.setattr(video, "_stderr_file", lambda: None)
    assert [(t, f.tobytes()) for t, f in video.iter_frames(clip, 1.0)] == frames
    assert video.decode_meter().decoders["?"] == 1

    def said(text: str | None, hwaccel: bool = True) -> str:
        if text is None:
            return video._decoder_used(None, hwaccel)
        f = tmp_path / "err.txt"
        f.write_text(text)
        return video._decoder_used(open(f, "rb"), hwaccel)

    assert said("Using auto hwaccel type d3d11va with new default device.\n") == "GPU d3d11va"
    assert said("Using auto hwaccel type d3d11va with new default device.\n"
                "[h264 @ 0x1] Failed setup for format d3d11: hwaccel initialisation returned error.\n"
                ) == "CPU (GPU d3d11va recusou)"
    assert said("Device creation failed: -1.\nAuto hwaccel disabled: no device found.\n") == "CPU (sem GPU)"
    assert said("", hwaccel=False) == "CPU (de novo, sem GPU)"
    assert said("Stream mapping:\n") == "?" and said(None) == "?"


def test_download_shorter_than_the_video_is_deleted_and_fails(tmp_path, monkeypatch):
    clip = _clip(tmp_path / "src" / "partida.mp4", 2)
    out = tmp_path / "videos" / "x_1080p.mp4"
    for duration, complete in ((3600, False), (2, True), ("", True)):
        _fake_ytdlp(tmp_path, monkeypatch, f"""
        import shutil
        print("R6META x\\thttps://youtu.be/x\\t\\t\\t\\t\\tpartida", flush=True)
        print("R6DUR {duration}", flush=True)
        print("R6PROG 1000 1000 NA NA 1 1 finished", flush=True)
        shutil.copy({str(clip)!r}, {str(out)!r})
        print("R6FILE " + {str(out)!r}, flush=True)
        """)
        out.parent.mkdir(exist_ok=True)
        if complete:
            assert video.download("https://youtu.be/x", tmp_path / "videos", log=lambda *_: None,
                                  update=False).path == out
        else:
            with pytest.raises(RuntimeError, match=r"incompleto \(0:02 de 1:00:00\)"):
                video.download("https://youtu.be/x", tmp_path / "videos", log=lambda *_: None, update=False)
            assert not out.exists()          # apagado: o download simples não reaproveita o arquivo


def test_broken_downloaded_file_is_deleted_when_the_reading_fails(tmp_path, monkeypatch):
    clip = _clip(tmp_path / "videos" / "x_1080p.mp4", 1)

    def scan(*_a, **_k):
        raise video.VideoReadError(20.0, 200.0)

    monkeypatch.setattr(job, "scan", scan)
    settings = job.JobSettings(output_dir=tmp_path / "out", videos_dir=tmp_path / "videos")
    fetched = job.Fetched("https://youtu.be/x", VideoSource(path=clip, title="M80 6/15"), 1.0)
    with pytest.raises(video.VideoReadError):
        job.analyze_video(fetched, None, settings, log=lambda *_: None)
    assert not clip.exists()
    # arquivo do próprio analista (não baixado): nunca é apagado
    mine = _clip(tmp_path / "meu.mp4", 1)
    with pytest.raises(video.VideoReadError):
        job.analyze_video(job.Fetched(str(mine), VideoSource(path=mine, title="meu")), None, settings,
                          log=lambda *_: None)
    assert mine.exists()


# ---- login automático (0.17.40: a janela não tem mais a opção "Vídeo privado?") ----

def _auto(monkeypatch, tmp_path, errors, *, firefox=True, browsers=(), remembered=None, cookies=None):
    download, calls = _fake_download(list(errors))
    monkeypatch.setattr(job, "download", download)
    monkeypatch.setattr(job, "firefox_has_login", lambda: firefox)
    monkeypatch.setattr(job, "browser_has_profile", lambda name: name in browsers)
    monkeypatch.setattr(job, "default_cookies_file", lambda: tmp_path / "nao_existe.txt")
    monkeypatch.setattr(job, "remembered_login", remembered)
    logs = []
    settings = job.JobSettings(browser=job.AUTO_LOGIN, cookies=cookies, videos_dir=tmp_path)
    return settings, calls, logs


def test_auto_login_public_video_downloads_without_login(monkeypatch, tmp_path):
    settings, calls, logs = _auto(monkeypatch, tmp_path, [])
    assert job._download("https://youtu.be/x", settings, logs.append).title == "v"
    assert calls == [None] and job.remembered_login == "sem login"


def test_auto_login_goes_down_the_list_and_remembers_what_worked(monkeypatch, tmp_path):
    # sem login: o YouTube pede login; Firefox: não deu para ler; Chrome: baixa
    settings, calls, logs = _auto(monkeypatch, tmp_path, [BOT, "ERROR: could not find firefox cookies database"],
                                  browsers=("chrome", "opera"))
    job._download("https://youtu.be/x", settings, logs.append)
    assert calls == [None, "firefox", "chrome"] and job.remembered_login == "chrome"
    assert any("Chrome" in line for line in logs)
    # o próximo vídeo começa pelo que funcionou
    download, calls2 = _fake_download([])
    monkeypatch.setattr(job, "download", download)
    job._download("https://youtu.be/y", settings, logs.append)
    assert calls2 == ["chrome"]


def test_auto_login_uses_the_cookies_file_when_it_exists(monkeypatch, tmp_path):
    cookies = tmp_path / "cookies.txt"
    cookies.write_text("# Netscape HTTP Cookie File\n")
    seen = []
    settings, calls, logs = _auto(monkeypatch, tmp_path, [BOT], firefox=False, cookies=str(cookies))

    def download(url, folder, *, cookies=None, browser=None, max_height=720, log=print, update=True, fast=True):
        seen.append((browser, cookies))
        if len(seen) == 1:
            raise RuntimeError(BOT)
        return VideoSource(path=folder / "v.mp4", title="v", video_id="v")
    monkeypatch.setattr(job, "download", download)
    job._download("https://youtu.be/x", settings, logs.append)
    assert seen == [(None, None), (None, str(cookies))] and job.remembered_login == "cookies.txt"


def test_auto_login_other_errors_go_straight_to_the_screen(monkeypatch, tmp_path):
    # erro que não é de login: o download simples uma vez, e nenhum outro jeito de login
    settings, calls, logs = _auto(monkeypatch, tmp_path, ["ERROR: Video unavailable", "ERROR: Video unavailable"],
                                  browsers=("chrome",))
    with pytest.raises(RuntimeError, match="unavailable"):
        job._download("https://youtu.be/x", settings, logs.append)
    assert calls == [None, (None, "simples")]


def test_auto_login_all_fail_shows_the_login_message(monkeypatch, tmp_path):
    settings, calls, logs = _auto(monkeypatch, tmp_path, [BOT, BOT, CHROME], browsers=("chrome",))
    with pytest.raises(RuntimeError) as err:
        job._download("https://youtu.be/x", settings, logs.append)
    assert calls == [None, "firefox", "chrome"]
    message = job.explain_error(err.value)      # o pedido de login, não o erro do Chrome (o último)
    assert "pediu login" in message and "sozinho" in message and "Firefox" in message and "cookies.txt" in message


def test_auto_login_fragment_error_with_a_login_still_tries_the_simple_download(monkeypatch, tmp_path):
    settings, calls, logs = _auto(monkeypatch, tmp_path, [BOT, "ERROR: fragment 5 not found, unable to continue"])
    assert job._download("https://youtu.be/x", settings, logs.append).title == "v"
    assert calls == [None, "firefox", ("firefox", "simples")]
