"""Fila: um download por vez e até duas análises ao mesmo tempo (o resultado de cada vídeo não muda)."""

import threading
import time

import pytest

from r6rounds import job


def _fake_queue(n_jobs, *, workers, fetch_s=0.02, analyze_s=0.15, fail_fetch=(), fail_analyze=()):
    jobs = list(range(n_jobs))
    state = {"active": 0, "max_active": 0, "on_disk": 0, "max_on_disk": 0, "workers": set()}
    lock = threading.Lock()
    done, errors = [], []

    def next_job():
        return jobs.pop(0) if jobs else None

    def fetch(item):
        time.sleep(fetch_s)
        if item in fail_fetch:
            raise RuntimeError(f"download {item}")
        with lock:
            state["on_disk"] += 1
            state["max_on_disk"] = max(state["max_on_disk"], state["on_disk"])
        return f"video{item}"

    def analyze(item, fetched, worker):
        assert fetched == f"video{item}"
        with lock:
            state["active"] += 1
            state["max_active"] = max(state["max_active"], state["active"])
            state["workers"].add(worker)
        try:
            time.sleep(analyze_s)
            if item in fail_analyze:
                raise RuntimeError(f"análise {item}")
            done.append(item)
        finally:
            with lock:
                state["active"] -= 1
                state["on_disk"] -= 1          # o vídeo é apagado depois da análise

    def on_error(item, exc):
        errors.append((item, str(exc)))

    job.run_queue(next_job, fetch, analyze, on_error, workers=workers)
    return done, errors, state


def test_two_videos_are_analyzed_at_the_same_time():
    t0 = time.monotonic()
    done, errors, state = _fake_queue(6, workers=2)
    assert sorted(done) == list(range(6)) and not errors
    assert state["max_active"] == 2 and state["workers"] == {0, 1}
    assert state["max_on_disk"] <= 3                   # 2 em análise + 1 baixado esperando
    assert time.monotonic() - t0 < 6 * 0.15 * 0.8     # bem menos que um de cada vez


def test_one_at_a_time_keeps_the_old_behavior():
    done, errors, state = _fake_queue(4, workers=1)
    assert done == [0, 1, 2, 3] and state["max_active"] == 1 and state["max_on_disk"] <= 2


def test_errors_do_not_stop_the_queue():
    done, errors, _ = _fake_queue(6, workers=2, fail_fetch={1}, fail_analyze={3})
    assert sorted(done) == [0, 2, 4, 5]
    assert sorted(errors) == [(1, "download 1"), (3, "análise 3")]


@pytest.mark.parametrize("cpus, workers", [(2, 1), (4, 1), (6, 2), (16, 2)])
def test_how_many_videos_at_once(cpus, workers):
    assert job.analysis_workers(cpus) == workers


def test_window_queue_with_two_analyses(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.chdir(tmp_path)          # resultados/ (e o registro.txt) ficam no tmp
    from r6rounds import banner, gui
    from r6rounds.job import Fetched, JobResult
    from r6rounds.video import VideoSource

    active, peak, finishing = [0], [0], [0]
    lock = threading.Lock()
    readers = []

    class FakeReader:
        def __init__(self):
            readers.append(self)

    def fetch_video(item, settings, *, log=print):
        log("  baixando... 50% (10 de 20 MB, 5.0 MB/s)")
        log("  download concluído.")
        return Fetched(item, VideoSource(path=tmp_path / f"{item[-1]}.mp4", title=f"v{item[-1]}"), 1.0)

    def analyze_video(fetched, reader, settings, *, log=print, on_progress=None):
        assert isinstance(reader, FakeReader)
        if fetched.source.title == "v3":
            raise RuntimeError("o download ficou parado por 10 min")
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        try:
            for pct in (0, 50, 100):
                on_progress(pct, "varredura")
                log(f"  varredura {pct}%")
                time.sleep(0.1)
        finally:
            with lock:
                active[0] -= 1
        return JobResult(fetched.source, [], tmp_path / fetched.source.title)

    def finish_video(result, settings, answers_file=None, *, log=print):
        with lock:
            finishing[0] += 1
            assert finishing[0] == 1, "planilha geral escrita por dois vídeos ao mesmo tempo"
        time.sleep(0.05)
        with lock:
            finishing[0] -= 1

    monkeypatch.setattr(banner, "BannerReader", FakeReader)
    monkeypatch.setattr(job, "analysis_workers", lambda cpus=None: 2)
    monkeypatch.setattr(job, "fetch_video", fetch_video)
    monkeypatch.setattr(job, "analyze_video", analyze_video)
    monkeypatch.setattr(job, "finish_video", finish_video)
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        app = gui.build(root)
        monkeypatch.setattr(app, "show_result", lambda row, result: None)
        while len(app.rows) < 4:
            app.add_row()
        for i, row in enumerate(app.rows):
            row.link.set(f"https://youtu.be/video{i}")
        app.start_queue()
        statuses = set()
        deadline = time.monotonic() + 30
        while (app.busy() or not app.queue.empty()) and time.monotonic() < deadline:
            root.update()
            statuses.add(app.status.get())
            time.sleep(0.01)
        root.update()
        assert [r.state for r in app.rows] == [gui.DONE] * 3 + [gui.FAILED]
        assert peak[0] == 2 and len(readers) == 2
        assert any(s.startswith("Analisando 2 vídeos de 4") for s in statuses)
        text = app.log_box.get("1.0", "end")
        assert "Analisando até 2 vídeos ao mesmo tempo" in text
        assert "[1] === https://youtu.be/video0 ===" in text and "[3]   varredura 100%" in text
        assert app.status.get().startswith("Fila terminada: 3 vídeo(s) analisado(s). 1 com erro")
        # o vídeo com erro aparece nos resultados (não some da lista) e o log fica em registro.txt
        failed = app.rows[3].result_frame
        assert failed is not None and failed.cget("text") == "Vídeo 4: https://youtu.be/video3"
        labels = [w.cget("text") for w in failed.winfo_children()]
        assert "ERRO: este vídeo não foi analisado" in labels
        assert any("o download ficou parado" in t for t in labels)
        saved = (tmp_path / "resultados" / gui.LOG_FILE).read_text(encoding="utf-8")
        assert "===== fila iniciada em" in saved and "[1] === https://youtu.be/video0 ===" in saved
        assert "o download ficou parado por 10 min" in saved
    finally:
        root.destroy()
