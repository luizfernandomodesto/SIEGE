"""Fila: um download por vez e até duas análises ao mesmo tempo (o resultado de cada vídeo não muda)."""

import threading
import time
from pathlib import Path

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


def test_set_parts_four_videos_each_in_the_order_they_finish(tmp_path):
    """Conjunto em subpastas de 4 em 4 vídeos (pedido do analista, 0.17.16): ele manda cada uma
    assim que fica pronta. A parte fica pronta quando os 4 vídeos dela terminam (em qualquer
    ordem), uma vez só; no fim da fila a última, com menos, também; a fila seguinte começa outra."""
    parts = job.SetParts(tmp_path / "junho")
    one, two = tmp_path / "junho" / "junho_parte_1", tmp_path / "junho" / "junho_parte_2"
    placed = [parts.place(f"v{i}") for i in range(6)]
    assert [p.parent for p in placed] == [one] * 4 + [two] * 2 and all(p.is_dir() for p in placed)
    assert [parts.finished(placed[i]) for i in (2, 0, 4, 3)] == [None] * 4
    assert parts.finished(placed[1]) == job.PartReady(1, one, 4)
    assert parts.finished(placed[1]) is None                 # não avisa de novo
    assert parts.finished(placed[5]) is None                 # a parte 2 tem só 2: espera o fim da fila
    assert parts.close() == [job.PartReady(2, two, 2)]
    assert parts.close() == []
    # o mesmo vídeo analisado de novo volta para a pasta dele (sem diferença de maiúsculas, como no Windows)
    assert parts.place("V0") == placed[0] and parts.finished(placed[0]) is None
    # fila nova no mesmo conjunto: parte nova (a 2 já foi avisada e mandada)
    assert parts.place("v6").parent.name == "junho_parte_3" and parts.finished(placed[0].parent.parent
                                                                                 / "junho_parte_3" / "v6") is None
    # no fim da fila, a parte 1 (com o vídeo refeito) é avisada de novo
    three = tmp_path / "junho" / "junho_parte_3"
    assert parts.close() == [job.PartReady(1, one, 4, again=True), job.PartReady(3, three, 1)]


def test_set_parts_video_that_fails_to_save_frees_its_place(tmp_path):
    parts = job.SetParts(tmp_path / "julho")
    a, b = parts.place("a"), parts.place("b")
    (b / "leituras.json.gz").write_bytes(b"parte do que foi gravado")
    parts.forget(b)                                          # deu erro ao gravar: a pasta sai
    assert not b.exists() and a.exists()
    four = [a] + [parts.place(n) for n in ("c", "d", "e")]
    assert {p.parent.name for p in four} == {"julho_parte_1"}
    assert [parts.finished(p) for p in four[:3]] == [None] * 3 and parts.finished(four[3]).videos == 4
    alone = job.SetParts(tmp_path / "agosto")
    v = alone.place("v")
    alone.forget(v)
    assert not (tmp_path / "agosto" / "agosto_parte_1").exists() and alone.close() == []
    assert alone.place("w").parent.name == "agosto_parte_1"     # o número não é pulado


def test_set_parts_place_freed_in_an_earlier_part_goes_to_the_next_video(tmp_path):
    """Com duas análises: a parte 1 encheu (d gravando), a outra análise abriu a parte 2, e o d
    deu erro. A vaga dele vai para o próximo vídeo que ficar pronto, e a parte 1 é avisada com 4
    assim que ele termina (sem esperar o fim da fila)."""
    parts = job.SetParts(tmp_path / "set")
    a, b, c, d = (parts.place(n) for n in "abcd")
    assert [parts.finished(p) for p in (a, b, c)] == [None] * 3
    e = parts.place("e")
    assert e.parent.name == "set_parte_2"
    parts.forget(d)
    f = parts.place("f")
    assert f.parent == a.parent
    assert parts.finished(f) == job.PartReady(1, a.parent, 4)
    assert parts.finished(e) is None and parts.close() == [job.PartReady(2, e.parent, 1)]


def test_set_parts_folder_that_cannot_be_created_takes_no_place(tmp_path):
    parts = job.SetParts(tmp_path / "set")
    a = parts.place("a")
    (a.parent / "b").write_text("um arquivo com o nome da pasta do vídeo")
    with pytest.raises(OSError):
        parts.place("b")
    others = [parts.place(n) for n in "cde"]
    assert {p.parent for p in others} == {a.parent}
    assert [parts.finished(p) for p in [a] + others][-1] == job.PartReady(1, a.parent, 4)
    # a parte nova que não pôde ser criada também não gasta o número
    alone = job.SetParts(tmp_path / "um", size=1)
    first = alone.place("a")
    (tmp_path / "um" / "um_parte_2").write_text("arquivo")
    with pytest.raises(OSError):
        alone.place("b")
    (tmp_path / "um" / "um_parte_2").unlink()
    assert alone.place("b").parent.name == "um_parte_2" and first.parent.name == "um_parte_1"


def test_set_parts_video_analyzed_again(tmp_path):
    """Analisado de novo: volta para a pasta dele, e a parte (já avisada) é avisada de novo no fim
    da fila. Se a gravação nova der erro, a pasta fica como está e a parte espera ele terminar."""
    parts = job.SetParts(tmp_path / "set", size=2)
    a, b = parts.place("a"), parts.place("b")
    assert parts.finished(a) is None and parts.finished(b) == job.PartReady(1, a.parent, 2)
    assert parts.close() == []
    assert parts.place("A") == a
    (a / "planilha.xlsx").write_text("análise antiga")
    parts.forget(a)
    assert (a / "planilha.xlsx").exists() and parts.close() == []
    assert parts.place("a") == a and parts.finished(a) is None
    assert parts.close() == [job.PartReady(1, a.parent, 2, again=True)] and parts.close() == []


def test_set_parts_continue_after_the_parts_already_on_disk(tmp_path):
    (tmp_path / "junho" / "junho_parte_2").mkdir(parents=True)
    (tmp_path / "junho" / "outro_parte_9").mkdir()
    assert job.SetParts(tmp_path / "junho").place("v").parent.name == "junho_parte_3"


def test_set_parts_with_two_analyses_at_the_same_time(tmp_path):
    parts = job.SetParts(tmp_path / "set")
    ready, lock = [], threading.Lock()

    def worker(names):
        for name in names:
            out = parts.place(name)
            time.sleep(0.002)
            done = parts.finished(out)
            if done is not None:
                with lock:
                    ready.append(done)

    threads = [threading.Thread(target=worker, args=([f"{k}{i}" for i in range(6)],)) for k in "ab"]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    ready += parts.close()
    assert sorted((r.number, r.videos) for r in ready) == [(1, 4), (2, 4), (3, 4)]
    assert sorted(len(list(r.folder.iterdir())) for r in ready) == [4, 4, 4]


def _fetched(tmp_path, i):
    from r6rounds.video import VideoSource

    return job.Fetched(f"https://youtu.be/abcdefghij{i}",
                       VideoSource(path=tmp_path / f"{i}.mp4", title=f"SR 6/2{i}", video_id=f"abcdefghij{i}"))


def test_analysis_goes_to_the_part_folder_and_a_failed_save_frees_the_place(tmp_path, monkeypatch):
    monkeypatch.setattr(job, "scan", lambda source, reader, options, **kw: [])
    root = tmp_path / "resultados"
    parts = job.SetParts(root / "junho")
    settings = job.JobSettings(output_dir=root / "junho", results_root=root, parts=parts, videos_dir=tmp_path)

    def fetched(i):
        return _fetched(tmp_path, i)

    first = job.analyze_video(fetched(0), None, settings, log=lambda *_: None)
    assert first.out_dir == root / "junho" / "junho_parte_1" / "SR_6_20_abcdefghij0"
    assert (first.out_dir / "resultado.txt").is_file()
    write_outputs = job.write_outputs

    def broken(source, maps, out_dir, **kwargs):
        (out_dir / "leituras.json.gz").write_bytes(b"gravou isto e parou")
        raise OSError("disco cheio")

    monkeypatch.setattr(job, "write_outputs", broken)
    with pytest.raises(OSError):
        job.analyze_video(fetched(1), None, settings, log=lambda *_: None)
    assert not (first.out_dir.parent / "SR_6_21_abcdefghij1").exists()
    monkeypatch.setattr(job, "write_outputs", write_outputs)
    assert [job.analyze_video(fetched(i), None, settings, log=lambda *_: None).out_dir.parent.name
            for i in (2, 3, 4, 5)] == ["junho_parte_1"] * 3 + ["junho_parte_2"]
    # sem conjunto (linha de comando), direto na pasta de resultados, como antes
    plain = job.analyze_video(fetched(6), None, job.JobSettings(output_dir=root, videos_dir=tmp_path),
                              log=lambda *_: None)
    assert plain.out_dir == root / "SR_6_26_abcdefghij6"


def test_analysis_takes_its_place_when_it_finishes(tmp_path, monkeypatch):
    """O lugar na subpasta é dado quando a análise termina, não quando começa: o vídeo 0 começa
    antes e termina depois do 1 (partes de 1 vídeo, para a ordem aparecer)."""
    one_done = threading.Event()

    def scan(source, reader, options, **kw):
        if source.title.endswith("0"):
            assert one_done.wait(10)
        return []

    monkeypatch.setattr(job, "scan", scan)
    root = tmp_path / "resultados"
    settings = job.JobSettings(output_dir=root / "junho", results_root=root, videos_dir=tmp_path,
                               parts=job.SetParts(root / "junho", size=1))
    out = {}

    def run(i):
        out[i] = job.analyze_video(_fetched(tmp_path, i), None, settings, log=lambda *_: None).out_dir
        if i == 1:
            one_done.set()

    first = threading.Thread(target=run, args=(0,))
    first.start()
    time.sleep(0.05)
    run(1)
    first.join(10)
    assert (out[1].parent.name, out[0].parent.name) == ("junho_parte_1", "junho_parte_2")


def test_queue_opens_empty_even_with_the_old_saved_link(tmp_path, monkeypatch):
    """0.17.38 (pedido do analista): a fila abre vazia; o link que a 0.17.37 e as anteriores
    guardavam ("last_link") não volta mais depois de atualizar o programa."""
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    from r6rounds import gui

    config = tmp_path / "R6 Rounds" / "config.json"
    config.parent.mkdir(parents=True)
    config.write_text('{"last_link": "https://www.youtube.com/watch?v=Isws61l1emk&t=468s"}', encoding="utf-8")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        app = gui.build(root)
        assert len(app.rows) == 1 and app.rows[0].link.get() == ""
    finally:
        root.destroy()


def test_imported_spreadsheet_names_an_unnamed_set(tmp_path, monkeypatch):
    """0.17.37 (pedido do analista): com o nome do conjunto em branco, importar a planilha dá a ele
    o nome da planilha; um nome já digitado não muda, nem uma planilha sem vídeo novo dá nome."""
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    from r6rounds import gui, links

    sheet = {"path": str(tmp_path / "kills_0.17.36.xlsx")}
    monkeypatch.setattr(gui.filedialog, "askopenfilename", lambda **kw: sheet["path"])
    found = {"links": ["https://www.youtube.com/watch?v=R0n8p_I5tDg&t=132s"]}
    monkeypatch.setattr(links, "read_links", lambda path: list(found["links"]))
    monkeypatch.setattr(gui.messagebox, "showinfo", lambda *a, **kw: None)
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        app = gui.build(root)
        app.import_spreadsheet()
        assert app.set_name.get() == "kills_0.17.36"
        assert [r.link.get() for r in app.rows if r.link.get()] == found["links"]
        sheet["path"] = str(tmp_path / "outra.xlsx")
        found["links"] = ["https://www.youtube.com/watch?v=rGBGqzgLtwk&t=240s"]
        app.import_spreadsheet()                                # nome já preenchido: fica
        assert app.set_name.get() == "kills_0.17.36"
        app.set_name.set("  ")
        app.import_spreadsheet()                                # só vídeo repetido: nada novo, sem nome
        assert app.set_name.get().strip() == ""
        found["links"] = ["https://www.youtube.com/watch?v=HzjGjaDu5eA&t=92s"]
        app.import_spreadsheet()
        assert app.set_name.get() == "outra"
    finally:
        root.destroy()


def test_window_needs_a_set_name_and_sends_videos_to_parts_of_four(tmp_path, monkeypatch):
    """Sem nome de conjunto a fila não começa; com ele, os vídeos saem em subpastas de 4 em 4
    (na ordem em que ficam prontos), cada uma avisada no log e com uma cópia do registro.txt."""
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    from r6rounds import banner, gui
    from r6rounds.video import VideoSource

    class FakeReader:
        pass

    def fetch_video(item, settings, *, log=print):
        i = item[-1]
        return job.Fetched(item, VideoSource(path=tmp_path / f"{i}.mp4", title=f"SR 6/2{i}",
                                             video_id=f"abcdefghij{i}"), 1.0)

    def scan(source, reader, options, **kw):
        time.sleep(0.05 if source.title[-1] in "13" else 0.01)
        return []

    real_finish = job.finish_video
    broken = ["SR_6_22"]

    def finish_video(result, settings, answers=None, *, log=print):
        # a conferência do vídeo 2 dá erro depois de gravar os arquivos (na 1ª fila)
        if broken and result.out_dir.name.startswith(broken[0]):
            raise RuntimeError("gabarito quebrado")
        return real_finish(result, settings, answers, log=log)

    monkeypatch.setattr(banner, "BannerReader", FakeReader)
    monkeypatch.setattr(job, "analysis_workers", lambda cpus=None: 2)
    monkeypatch.setattr(job, "fetch_video", fetch_video)
    monkeypatch.setattr(job, "scan", scan)
    monkeypatch.setattr(job, "finish_video", finish_video)
    errors = []
    monkeypatch.setattr(gui.messagebox, "showerror", lambda title, text: errors.append(text))
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        app = gui.build(root)
        while len(app.rows) < 5:
            app.add_row()
        for i, row in enumerate(app.rows):
            row.link.set(f"https://youtu.be/abcdefghij{i}")
        app.set_name.set("   ")
        app.start_queue()
        assert not app.busy() and len(errors) == 1 and "Dê um nome para o conjunto" in errors[0]
        assert all(r.state == gui.NEW for r in app.rows)
        app.set_name.set("junho")

        def run_queue():
            app.start_queue()
            deadline = time.monotonic() + 30
            while (app.busy() or not app.queue.empty()) and time.monotonic() < deadline:
                root.update()
                time.sleep(0.01)
            root.update()

        run_queue()
        assert len(errors) == 1 and [r.state for r in app.rows] == [gui.DONE] * 2 + [gui.FAILED] + [gui.DONE] * 2
        folder = tmp_path / "resultados" / "junho"
        one, two = folder / "junho_parte_1", folder / "junho_parte_2"
        videos = {p.name: sorted(x.name for x in p.iterdir() if x.is_dir()) for p in (one, two)}
        assert [len(videos[one.name]), len(videos[two.name])] == [4, 1]
        assert sorted(videos[one.name] + videos[two.name]) == [f"SR_6_2{i}_abcdefghij{i}" for i in range(5)]
        assert {r.result.out_dir.parent.resolve() for r in app.rows if r.result} == {one, two}
        text = app.log_box.get("1.0", "end")
        assert f"Parte 1 do conjunto pronta (4 vídeos): {Path('resultados', 'junho', one.name)}. " \
               "Pode mandar essa pasta." in text
        assert f"Parte 2 do conjunto pronta (1 vídeo): {Path('resultados', 'junho', two.name)}." in text
        assert text.index("Parte 1 do conjunto pronta") < text.index("Parte 2 do conjunto pronta")
        # o registro vai junto com cada parte, até o aviso dela
        copy1 = (one / gui.LOG_FILE).read_text(encoding="utf-8")
        assert "Parte 1 do conjunto pronta" in copy1 and "Parte 2 do conjunto pronta" not in copy1
        assert "Parte 2 do conjunto pronta" in (two / gui.LOG_FILE).read_text(encoding="utf-8")
        assert "Parte 2 do conjunto pronta" in (folder / gui.LOG_FILE).read_text(encoding="utf-8")
        # a cópia de cada parte tem o log de todos os vídeos dela: onde foram salvos e o erro do
        # vídeo cuja conferência falhou (ele fica na parte: os arquivos dele estão lá)
        for part in (one, two):
            copy = (part / gui.LOG_FILE).read_text(encoding="utf-8")
            for name in videos[part.name]:
                if name.startswith("SR_6_22"):
                    assert "gabarito quebrado" in copy
                else:
                    assert f"Arquivos salvos em: {Path('resultados', 'junho', part.name, name)}" in copy
        # a linha com erro, rodada de novo: volta para a pasta dela, e a parte é avisada de novo
        broken.clear()
        failed_part = next(p for p in (one, two) if any(n.startswith("SR_6_22") for n in videos[p.name]))
        run_queue()
        assert [r.state for r in app.rows] == [gui.DONE] * 5 and len(errors) == 1
        assert app.rows[2].result.out_dir.parent.resolve() == failed_part
        assert sorted(x.name for x in folder.iterdir() if x.is_dir()) == [one.name, two.name]
        text = app.log_box.get("1.0", "end")
        assert f"Parte {failed_part.name[-1]} do conjunto pronta de novo" in text
        assert "Pode mandar essa pasta de novo." in (failed_part / gui.LOG_FILE).read_text(encoding="utf-8")
    finally:
        root.destroy()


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
        # a janela baixa sempre em 1080 (sem a opção "Qualidade" desde a 0.17.40), com 12 rounds no máximo
        assert settings.options.kills and settings.max_height == 1080 and job.download_height(settings) == 1080
        assert settings.options.max_rounds == 12 and settings.browser == job.AUTO_LOGIN
        # o vídeo baixado é sempre apagado no fim, mesmo com "não apagar" guardado de uma versão antiga
        assert settings.delete_video is True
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
    gui._save_config({"delete_video": False})       # escolha guardada por uma versão antiga
    try:
        app = gui.build(root)
        monkeypatch.setattr(app, "show_result", lambda row, result: None)
        heads = [w.cget("text") for w in app.table.grid_slaves(row=0)]
        assert "Situação" in heads and "Japão" not in heads       # sem caixinha Japão: a data vem da lista

        def texts(widget):
            out = []
            for child in widget.winfo_children():
                try:
                    out.append(str(child.cget("text")))
                except tk.TclError:
                    pass
                out += texts(child)
            return out
        # sem caixinha "Apagar o vídeo baixado": ele é sempre apagado
        shown = texts(root)
        assert "Ler kills e mortes (kill feed)" in shown and not any("Apagar o vídeo" in t for t in shown)
        while len(app.rows) < 4:
            app.add_row()
        for i, row in enumerate(app.rows):
            row.link.set(f"https://youtu.be/video{i}")
        app.set_name.set("teste")                  # nome do conjunto: obrigatório desde a 0.17.16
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
        saved = (tmp_path / "resultados" / "teste" / gui.LOG_FILE).read_text(encoding="utf-8")
        assert "===== fila iniciada em" in saved and "[1] === https://youtu.be/video0 ===" in saved
        assert "o download ficou parado por 10 min" in saved
    finally:
        root.destroy()


def test_missing_answer_key_is_shown_and_rechecked(tmp_path, monkeypatch):
    """A planilha de gabaritos saiu do lugar (Agosto: foi movida da Área de
    Trabalho): avisa ao começar a fila, cada vídeo mostra "Gabarito NÃO conferido"
    e, escolhendo a planilha de novo, os vídeos já analisados são conferidos."""
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    from test_rounds import _video

    from r6rounds import banner, gui
    from r6rounds.job import Fetched, JobResult
    from r6rounds.report import write_outputs
    from r6rounds.killfeed import RoundKills
    from r6rounds.rounds import build_rounds
    from r6rounds.video import VideoSource

    class FakeReader:
        pass

    def fetch_video(item, settings, *, log=print):
        return Fetched(item, VideoSource(path=tmp_path / "v.mp4", title="vs SR - 8/31", date="2026-08-31"), 1.0)

    def analyze_video(fetched, reader, settings, *, log=print, on_progress=None):
        # caixinha dos kills desmarcada: a janela baixa em 1080 do mesmo jeito (sem "Qualidade" desde a 0.17.40)
        assert not settings.options.kills and job.download_height(settings) == 1080
        maps = build_rounds(_video("WLWLWLWLWLWL"))
        maps[0].name = "Bank"
        # (com um plant nosso visto no round, sem saber de quem: "?" no Objetivo)
        maps[0].rounds[0].kills = RoundKills(kills={"Atom": 2}, died={"GMZ"}, objective=(None, "plant"))
        out = write_outputs(fetched.source, maps, settings.output_dir / "sr")
        return JobResult(fetched.source, maps, out, kills_note="kills não lidos no mapa 2 (teste)")

    monkeypatch.setattr(banner, "BannerReader", FakeReader)
    monkeypatch.setattr(job, "analysis_workers", lambda cpus=None: 1)
    monkeypatch.setattr(job, "fetch_video", fetch_video)
    monkeypatch.setattr(job, "analyze_video", analyze_video)
    asked = []
    monkeypatch.setattr(gui.messagebox, "askyesnocancel", lambda title, text: asked.append(text) or False)
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        app = gui.build(root)
        assert app.kills.get()                  # vem marcada
        app.kills.set(False)
        app.set_answers(str(tmp_path / "Desktop" / "gabarito w l.xlsx"))     # não existe mais
        app.rows[0].link.set("https://youtu.be/video0")
        app.set_name.set("agosto")
        app.start_queue()
        deadline = time.monotonic() + 30
        while (app.busy() or not app.queue.empty()) and time.monotonic() < deadline:
            root.update()
            time.sleep(0.01)
        root.update()
        assert len(asked) == 1 and "não está mais em" in asked[0] and "gabarito w l.xlsx" in asked[0]
        row = app.rows[0]
        assert row.state == gui.DONE

        def labels(widget):
            out = []
            for w in widget.winfo_children():
                try:
                    out.append(str(w.cget("text")))
                except tk.TclError:
                    pass
                out += labels(w)
            return out

        def buttons(widget):
            out = []
            for w in widget.winfo_children():
                if isinstance(w, gui.ttk.Button):
                    out.append(w)
                out += buttons(w)
            return out

        assert any(t.startswith("Gabarito NÃO conferido: a planilha de gabaritos não está mais em")
                   for t in labels(row.result_frame))
        # a planilha foi achada: escolhida de novo, o vídeo já analisado é conferido
        lines = ["Team Name;Round Number;Mapa;W OR L;Date"]
        lines += [f"Shopify;{n};Bank;{r};08/31/26" for n, r in enumerate("WLWLWLWLWLWL", start=1)]
        (tmp_path / "gabarito.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **kw: (str(tmp_path / "gabarito.csv"),))
        assert app.pick_answers()
        texts = labels(row.result_frame)
        # tabelinha: ✔ no W/L (acertou) e — nas outras (só a planilha de W/L); as 6 colunas sempre
        assert {"W/L", "Placar", "Bans", "Kills", "OP", "Obj", "✔", "—"} <= set(texts) and "ACERTOU" not in texts
        assert not any("NÃO conferido" in t for t in texts)
        assert (row.result.out_dir / "gabarito.txt").exists()
        # na frente do mapa, os 4 botões de copiar (com kills lidos); e o aviso de por que faltou algum
        assert {"Copiar OPK/OPD", "Copiar W/L", "Copiar data", "Copiar Killfeed / objetivos"} <= set(texts)
        assert "Kills: kills não lidos no mapa 2 (teste)" in texts
        assert {"Abrir planilha", "Abrir relatório", "Abrir pasta"} <= set(texts)
        assert not any(t.startswith(("Copiar tudo", "Copiar kills", "Copiar Nome")) or t == "Copiar" for t in texts)
        from r6rounds.report import killfeed_tsv

        def clicked(text):
            [button] = [w for w in buttons(row.result_frame) if w.cget("text") == text]
            button.invoke()
            return root.clipboard_get()

        # cada botão copia as colunas do mapa, uma linha por round, como na planilha
        assert clicked("Copiar W/L") == "\n".join("WLWLWLWLWLWL")
        assert clicked("Copiar data") == "\n".join(["2026-08-31"] * 12)
        assert clicked("Copiar OPK/OPD") == "\n".join(["\t"] * 12)        # sem linha do feed
        killfeed = clicked("Copiar Killfeed / objetivos")
        assert killfeed == killfeed_tsv(row.result.maps[0])
        assert killfeed.split("\n")[0].split("\t") == ["2", "FALSE", "?", "0", "TRUE", "?"] + ["0", "FALSE", "?"] * 3
        # com a planilha de kills também: colunas Kills (✔ no round 1, o único do gabarito) e OP
        # (✘: o gabarito diz Atom OPK, e o round de teste não tem linha do feed)
        kills = ["Team Name;Round Number;Nome;Map;Date;OPK OR OPD;" + ";".join(
            f"{who} Kills;{who} Died" for who in ("Atom", "GMZ", "Hotancold", "Spiritz", "Kason"))]
        kills.append("Shopify;1;Atom;Bank;08/31/26;OPK;2;FALSE;;TRUE;;FALSE;;FALSE;;FALSE")
        (tmp_path / "kills.csv").write_text("\n".join(kills) + "\n", encoding="utf-8")
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **kw: (str(tmp_path / "kills.csv"),))
        assert app.pick_answers()
        texts = labels(row.result_frame)
        assert {"W/L", "Bans", "Kills", "OP", "✔", "✘"} <= set(texts)
        text = (row.result.out_dir / "gabarito.txt").read_text(encoding="utf-8")
        assert "Mapa 1, kills: ACERTOU, 1 de 1 round(s)" in text
        # a coluna Obj sempre conferida (16/12): a planilha sem as colunas do Objetivo é "ninguém
        # plantou", e o plant que o programa viu no round 1 (sem saber de quem) é a bola laranja
        assert "Obj" in texts and "●" in texts and "?" not in texts
        assert ("Mapa 1, objetivo: CONFERIR, 11 de 11 round(s), mais 1 com plant ou desativação que o "
                "gabarito não tem") in text
        # a mesma planilha com o Objetivo do Atom marcado no round 1: o plant visto sem saber de quem
        # foi, num round com o nome no gabarito, é acerto (pedido do analista em 16/12)
        kills = ["Team Name;Round Number;Nome;Map;Date;OPK OR OPD;" + ";".join(
            f"{who} Kills;{who} Died;{who} Objetivo" for who in ("Atom", "GMZ", "Hotancold", "Spiritz", "Kason"))]
        kills.append("Shopify;1;Atom;Bank;08/31/26;OPK;2;FALSE;TRUE;;TRUE;FALSE;;FALSE;FALSE;;FALSE;FALSE;;FALSE;FALSE")
        (tmp_path / "kills.csv").write_text("\n".join(kills) + "\n", encoding="utf-8")
        assert app.pick_answers()
        texts = labels(row.result_frame)
        assert {"W/L", "Bans", "Kills", "OP", "Obj", "✔", "✘"} <= set(texts) and "●" not in texts
        text = (row.result.out_dir / "gabarito.txt").read_text(encoding="utf-8")
        assert "Mapa 1, kills: ACERTOU, 1 de 1 round(s)" in text          # os kills, como antes
        assert "Mapa 1, objetivo: ACERTOU, 12 de 12 round(s)" in text
        # e a planilha de um mapa por linha com a coluna RESULT (a Homepage): coluna Placar, entre o
        # W/L e os Bans; o 6x6 do programa não é o 7x5 do gabarito (✘), e o clique diz os dois
        home = [["DAY", "TEAM", "MAP", "100T BANS", "", "", "ENEMY BANS", "", "", "100T BANS", "", "", "ENEMY BANS",
                 "", "", "RESULT"], ["08/31/26", "Shopify", "Bank", *[""] * 12, "7x5"]]
        (tmp_path / "home.csv").write_text("\n".join(";".join(line) for line in home) + "\n", encoding="utf-8")
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **kw: (str(tmp_path / "home.csv"),))
        assert app.pick_answers()
        texts = labels(row.result_frame)
        heads = [t for t in texts if t in ("W/L", "Placar", "Bans", "Kills", "OP", "Obj")]
        assert heads == ["W/L", "Placar", "Bans", "Kills", "OP", "Obj"]
        text = (row.result.out_dir / "gabarito.txt").read_text(encoding="utf-8")
        assert "home.csv (bans e placar final, 1 mapa(s))" in text
        assert "Mapa 1, placar final: ERROU, programa 6x6, gabarito 7x5 (gabarito: Shopify, 2026-08-31, Bank)" in text
        assert "Mapa 1, bans: sem conferência (os bans deste mapa estão em branco no gabarito)" in text
        shown = []
        monkeypatch.setattr(gui.messagebox, "showinfo", lambda title, message: shown.append(message))

        def marks(widget):
            found = []
            for w in widget.winfo_children():
                if isinstance(w, gui.ttk.Label) and str(w.cget("text")) in ("✔", "✘"):
                    found.append(w)
                found += marks(w)
            return found

        by_column = {int(w.grid_info()["column"]): w for w in marks(row.result_frame)}
        assert by_column[2].cget("text") == "✔" and by_column[4].cget("text") == "✘"     # W/L certo, placar errado
        by_column[4].event_generate("<Button-1>")
        root.update()
        assert shown and "placar final: ERROU, programa 6x6, gabarito 7x5" in shown[-1]
        from r6rounds.report import read_sheet
        last = read_sheet(row.result.out_dir / "planilha.xlsx")[-1]
        assert (last.score, last.score_check) == ("6x6", "ERROU: gabarito 7x5")
        assert gui._load_config()["kills"] is False        # a escolha fica guardada para a próxima vez
    finally:
        root.destroy()


def test_copy_buttons_go_below_the_map_when_the_window_is_narrow():
    """Os botões de copiar ficam na frente do mapa; se não couberem (janela estreita, letra
    grande), descem para a linha de baixo do mapa em vez de cortar os botões e o W/L."""
    tk = pytest.importorskip("tkinter")
    from r6rounds import gui

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        holder = tk.Frame(root, width=2000, height=200)
        holder.pack()
        box = gui.ttk.Frame(holder)
        box.place(x=0, y=0, width=700)
        tk.Frame(box, width=500, height=10).grid(row=0, column=0)        # o mapa e o W/L dele
        copy = tk.Frame(box, width=300, height=10)                          # os botões
        gui.App._place_copy_buttons(box, [(copy, 0)], copy_col=1)
        root.update()
        assert (int(copy.grid_info()["row"]), int(copy.grid_info()["column"])) == (1, 0)    # 500 + 300 > 700
        box.place_configure(width=1200)
        root.update()
        assert (int(copy.grid_info()["row"]), int(copy.grid_info()["column"])) == (0, 1)
        box.place_configure(width=700)
        root.update()
        assert int(copy.grid_info()["row"]) == 1

        # e as folgas entre as colunas (``spacing``) encolhem quando nem com os botões embaixo o
        # mapa cabe: 500 do mapa + 16 de folga = 516 (com medidas fixas, igual em qualquer letra)
        def pad(widget):
            return tuple(int(str(v)) for v in root.tk.splitlist(widget.grid_info()["padx"]))

        tight_box = gui.ttk.Frame(holder)
        tight_box.place(x=0, y=50, width=900)
        wl = tk.Frame(tight_box, width=500, height=10)
        wl.grid(row=0, column=0, padx=(0, 16))
        buttons = tk.Frame(tight_box, width=300, height=10)
        gui.App._place_copy_buttons(tight_box, [(buttons, 0)], copy_col=1, spacing=[(wl, (0, 16), (0, 4))])
        root.update()
        assert pad(wl) == (0, 16) and int(buttons.grid_info()["row"]) == 0       # 900: tudo na frente
        for width, row, padx in ((600, 1, (0, 16)), (510, 1, (0, 4)), (600, 1, (0, 16)), (900, 0, (0, 16))):
            tight_box.place_configure(width=width)
            root.update()
            assert (int(buttons.grid_info()["row"]), pad(wl)) == (row, padx), width
    finally:
        root.destroy()


def _pump(root, probe=lambda: None, hold=0.3, limit=15.0):
    """Roda a janela até ``probe()`` ficar igual por ``hold`` segundos e 10 voltas (ou ``limit``).
    Tempo fixo não serve: na máquina lenta do CI, 0,3 s eram uma ou duas voltas, e o teste media a
    janela antes de o redimensionamento chegar nela."""
    last, since, same, end = object(), time.monotonic(), 0, time.monotonic() + limit
    while time.monotonic() < end:
        root.update()
        time.sleep(0.01)
        now = probe()
        if now != last:
            last, since, same = now, time.monotonic(), 0
            continue
        same += 1
        if same >= 10 and time.monotonic() - since >= hold:
            return


def _result_box(app, root, result, width=900):
    """O quadro de um vídeo nos resultados, com a janela na largura dada e já desenhada."""
    root.geometry(f"{width}x900")
    _pump(root, lambda: (root.winfo_width(), root.winfo_height()))
    app.show_result(app.rows[0], result)
    frame = app.rows[0].result_frame
    _pump(root, lambda: (root.winfo_width(), frame.winfo_width(), frame.winfo_height(), frame.winfo_reqwidth()))
    return frame


def _copy_frames(gui, box):
    return [f for f in box.winfo_children() if isinstance(f, gui.ttk.Frame) and any(
        isinstance(b, gui.ttk.Button) and b.cget("text") == "Copiar W/L" for b in f.winfo_children())]


def test_wide_line_below_the_maps_does_not_push_the_copy_buttons(tmp_path, monkeypatch):
    """O que fica embaixo dos mapas (os botões de abrir, os avisos do "*" e do "?", o aviso dos
    kills, o da planilha de gabarito não lida) pode ser mais largo que as linhas dos mapas. Os
    botões de copiar continuam colados no mapa (antes, a largura a mais era repartida entre as
    colunas, e os botões iam para a direita até sair do quadro)."""
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    import types

    from test_rounds import _video

    from r6rounds import gui
    from r6rounds.rounds import build_rounds
    from r6rounds.video import VideoSource

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        app = gui.build(root)
        long_note = "kills não lidos nos mapas 1 e 2: " + "a tela do jogador não foi achada no vídeo; " * 4
        for kills_note, answers_error in ((None, None), (long_note, None), (long_note, long_note)):
            maps = build_rounds(_video("WLWLWLWLWLWL", "LLWWLLWWLLWW"))
            maps[0].name, maps[1].name = "Lair", "Bank"         # nomes curtos: a linha de baixo é a mais larga
            maps[0].rounds[0].before_recording = True          # o aviso do "*" embaixo dos botões de abrir
            maps[1].rounds[3].result = "?"                     # e o do "?"
            result = types.SimpleNamespace(
                source=VideoSource(path=tmp_path / "x.mp4", title="vs SR - 8/31", date="2026-08-31"), maps=maps,
                out_dir=tmp_path / "out", checks=[], kills_note=kills_note, answers_error=answers_error)
            # (na largura mínima, com o "*" e o botão da Homepage, eles descem para a linha de baixo)
            box = _result_box(app, root, result, width=1020)
            frames = _copy_frames(gui, box)
            assert len(frames) == 2
            if kills_note:
                # (com o botão da Homepage, a linha do mapa passou da largura em que o aviso quebra: aqui ele quebra
                # quase no fim do quadro, para continuar mais largo que ela)
                for w in box.grid_slaves():
                    if w.winfo_class() == "TLabel" and str(w.cget("text")).endswith(long_note):
                        w.configure(wraplength=box.winfo_width() - 10)
                _pump(root, lambda: (box.winfo_width(), box.winfo_reqwidth(), frames[0].winfo_x()))
            copy_col = int(frames[0].grid_info()["column"])
            assert copy_col > 1 and all(int(f.grid_info()["row"]) in (0, 2) for f in frames)   # na frente do mapa
            # o fim da última coluna dos mapas: o widget que mais avança antes da coluna dos botões
            edge = max(w.winfo_x() + w.winfo_width() for w in box.grid_slaves()
                       if int(w.grid_info()["column"]) < copy_col and int(w.grid_info()["columnspan"]) == 1)
            for frame in frames:
                assert frame.winfo_x() == edge + 16, (kills_note, answers_error)
                assert frame.winfo_x() + frame.winfo_width() <= box.winfo_width()
            # (e o que fica embaixo é mesmo mais largo que as linhas dos mapas: o caso do defeito. Sem o aviso
            # comprido, só com os botões e a linha do "*" e do "?", isso depende da letra: no Windows, 2 px a menos)
            wide = [w for w in box.grid_slaves() if int(w.grid_info()["columnspan"]) > copy_col]
            assert wide
            if kills_note:
                assert max(w.winfo_reqwidth() for w in wide) > frames[0].winfo_x() + frames[0].winfo_width()
    finally:
        root.destroy()


def test_the_check_table_always_has_the_six_columns(tmp_path, monkeypatch):
    """Pedido do analista (16/12): as 6 colunas de conferência em todos os vídeos. O 5F 3/12 (W/L,
    placar e bans no gabarito, sem os kills da partida) mostrava só W/L, Placar e Bans. Sem gabarito
    daquilo, "—"; o Objetivo nunca: sem a partida na planilha de kills é "ninguém" (✔ se o programa
    também não tem plant)."""
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    import datetime as dt
    import types

    from test_rounds import _video

    from r6rounds import answers as A
    from r6rounds import gui
    from r6rounds.rounds import build_rounds
    from r6rounds.video import VideoSource

    maps = build_rounds(_video("WLWLWLWLWLWL"))
    day = dt.date(2026, 12, 3)
    c = A.MapCheck(1, A.HIT, A.AnswerKey("5F", day, "Lair", {1: "W"}, rows=12), 1, wl_checked=True)
    c.bans_checked, c.ban_key, c.ban_mark = True, A.BanKey("5F", day, "Lair", ["AZA"] * 12), A.HIT
    c.score_checked, c.score_key = True, A.BanKey("5F", day, "Lair", [""] * 12, score="9x3")
    c.score_mark, c.score_ours = A.HIT, "9x3"
    c.kills_checked, c.kill_note = True, "mapa não encontrado na planilha de kills"
    c.obj_marks, c.obj_differences = A.objective_marks(None, {n: () for n in range(1, 13)})
    assert (c.kill_status, c.op_status, c.obj_status) == (None, None, A.HIT)
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        app = gui.build(root)
        source = VideoSource(path=tmp_path / "x.mp4", title="5F 3/12 STATS", date="2026-12-03")
        result = types.SimpleNamespace(source=source, maps=maps, out_dir=tmp_path / "out", kills_note=None,
                                       answers_error=None, checks=[c])
        box = _result_box(app, root, result, width=1400)
        heads = {w.grid_info()["column"]: w.cget("text") for w in box.grid_slaves(row=0)
                 if isinstance(w, gui.ttk.Label)}
        assert [heads[col] for col in sorted(heads)] == ["W/L", "Placar", "Bans", "Kills", "OP", "Obj"]
        marks = {w.grid_info()["column"]: w.cget("text") for w in box.grid_slaves(row=1)
                 if isinstance(w, gui.ttk.Label) and w.grid_info()["column"] >= 2}
        assert [marks[col] for col in sorted(marks)] == ["✔", "✔", "✔", "—", "—", "✔"]
    finally:
        root.destroy()


def test_check_columns_fit_in_the_narrowest_window(tmp_path, monkeypatch):
    """Com as 6 colunas de conferência (W/L, Placar, Bans, Kills, OP, Obj) e um título comprido
    ("Mapa 1 (Nighthaven Labs) - remake"), a janela na largura mínima (900) cortava a coluna do OP
    e a do Obj: a do Placar, nova na 0.17.11, empurrava as duas para fora do quadro. As folgas
    entre as colunas encolhem quando a tabelinha não cabe, e voltam quando a janela alarga."""
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    import datetime as dt
    import types

    from test_rounds import _video

    from r6rounds import answers as A
    from r6rounds import gui
    from r6rounds.killfeed import RoundKills
    from r6rounds.rounds import build_rounds
    from r6rounds.video import VideoSource

    def check(number, name):
        day = dt.date(2026, 8, 31)
        c = A.MapCheck(number, A.HIT, wl_checked=True)
        c.key, c.compared = A.AnswerKey("Shopify", day, name, {1: "W"}, rows=12), 1
        c.bans_checked, c.ban_key, c.ban_mark = True, A.BanKey("Shopify", day, name, ["AZA"] * 12), f"{A.MISS}: Nosso DEF 2"
        c.score_checked, c.score_key = True, A.BanKey("Shopify", day, name, [""] * 12, score="7x5")
        c.score_mark, c.score_ours = A.HIT, "7x5"
        c.kills_checked, c.kill_key = True, A.KillKey("Shopify", day, name)
        c.kill_marks, c.op_marks, c.obj_marks = {1: A.HIT}, {1: A.MISS}, {1: A.HIT}
        if number == 2:           # um plant que só o programa tem: a bola laranja
            c.obj_marks = {1: A.HIT, 2: f"{A.WARN}: {A.UNSURE}"}
        return c

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        app = gui.build(root)
        maps = build_rounds(_video("WLWLWLWLWLWL", "LLWWLLWWLLWW"))
        maps[0].name, maps[1].name, maps[0].remake = "Nighthaven Labs", "Bank", True
        maps[0].rounds[0].before_recording = True
        for m in maps:
            m.rounds[1].kills = RoundKills(kills={"Atom": 1}, died={"GMZ"})
        source = VideoSource(path=tmp_path / "x.mp4", title="vs SR - 8/31", date="2026-08-31")
        result = types.SimpleNamespace(source=source, maps=maps, out_dir=tmp_path / "out", kills_note=None,
                                       answers_error=None, checks=[check(m.number, m.name) for m in maps])
        box = _result_box(app, root, result, width=1400)
        heads = [w.cget("text") for w in box.grid_slaves(row=0) if isinstance(w, gui.ttk.Label)]
        assert sorted(heads) == sorted(["W/L", "Placar", "Bans", "Kills", "OP", "Obj"])
        # a coluna do Objetivo (a última da tabelinha): ✔ no mapa 1 e a bola laranja no mapa 2
        obj = [box.grid_slaves(row=r, column=12)[0] for r in (1, 3)]
        assert [(w.cget("text"), str(w.cget("style"))) for w in obj] == [("✔", "HitMark.TLabel"),
                                                                          ("●", "WarnMark.TLabel")]
        separators = [w for w in box.grid_slaves() if isinstance(w, gui.ttk.Separator)]

        def edge():
            """O fim da última coluna da tabelinha (tudo que ocupa uma coluna só, fora os botões)."""
            return max(w.winfo_x() + w.winfo_width() for w in box.grid_slaves()
                       if int(w.grid_info()["columnspan"]) == 1 and not isinstance(w, gui.ttk.Frame))

        def state():
            return (root.winfo_width(), box.winfo_width(), edge(),
                    sorted({str(w.grid_info()["padx"]) for w in separators}))

        def resize(width):
            """Muda a largura da janela e espera a tabelinha assentar: a janela mudar de largura e
            nada mais mexer por 0,3 s. (Com 0,3 s corridos e pronto, na máquina lenta do CI as
            medidas ainda eram as da largura anterior, e as folgas "não encolhiam".)"""
            before = root.winfo_width()
            root.geometry(f"{width}x900")
            # (enquanto a janela não muda de largura, nada conta como "assentou")
            _pump(root, lambda: time.monotonic() if width != before and root.winfo_width() == before else state())

        wide = edge()
        assert {str(w.grid_info()["padx"]) for w in separators} == {"12"}
        for width in (900, 950, 900):
            resize(width)
            # a tabelinha inteira dentro do quadro, com a letra que for (a do Windows é mais estreita
            # que a do Linux: lá, a 950 de largura as folgas normais já cabem)
            assert edge() <= box.winfo_width(), (width, state())
            pads = {str(w.grid_info()["padx"]) for w in separators}
            assert pads in ({"4"}, {"12"}), (width, state())
            if box.winfo_width() < wide:                         # com as folgas normais não cabia: encolheram
                assert pads == {"4"} and edge() < wide, (width, wide, state())
            for frame in _copy_frames(gui, box):                 # e os botões de copiar, embaixo do mapa, inteiros
                assert int(frame.grid_info()["column"]) == 0, (width, state())
                assert frame.winfo_x() + frame.winfo_width() <= box.winfo_width(), (width, state())
        resize(1400)                                             # a janela larga volta às folgas de sempre
        assert edge() == wide and {str(w.grid_info()["padx"]) for w in separators} == {"12"}, (wide, state())
    finally:
        root.destroy()


def test_tooltip_takes_plain_text_or_a_function():
    """A dica de um botão de copiar apagado ("Kills não lidos neste mapa") e a do ✔/✘ são um
    texto; a do botão de tema, uma função. Com o texto, a dica dava erro ao aparecer e ficava
    um quadrado vazio na tela."""
    tk = pytest.importorskip("tkinter")
    import types

    from r6rounds import gui

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        errors = []
        root.report_callback_exception = lambda *exc: errors.append(exc)
        app = types.SimpleNamespace(palette=types.SimpleNamespace(dark=False, surface="#222222", fg="#ffffff"))
        for text, shown in (("Kills não lidos neste mapa", "Kills não lidos neste mapa"),
                            (lambda: "Modo escuro", "Modo escuro")):
            button = gui.ttk.Button(root, text="Copiar OPK/OPD")
            button.pack()
            button.state(["disabled"])
            tip = gui.Tooltip(button, text, app)
            root.update()
            tip._show()
            root.update()
            [label] = tip.tip.winfo_children()
            assert label.cget("text") == shown
            tip._hide()
            assert tip.tip is None
        assert not errors
    finally:
        root.destroy()


def test_any_number_of_answer_files_each_recognized(tmp_path, monkeypatch):
    """Gabaritos: quantas planilhas o analista quiser; a janela mostra de que tipo
    cada uma é (W/L ou bans). A planilha única da 0.14.0 continua escolhida."""
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    import datetime as dt

    from test_answers import _ban_sheet, _sheet
    from test_links import _xlsx

    from r6rounds import gui

    _sheet(tmp_path / "wl.xlsx")
    _ban_sheet(tmp_path / "bans.xlsx", [(dt.date(2026, 11, 1), "LOS", "Fortress", ["aza"] * 12)])
    _xlsx(tmp_path / "links.xlsx", [("Links", [("A1", "https://youtu.be/abc", "s", None)])])
    gui._save_config({"answers_file": str(tmp_path / "wl.xlsx")})          # configuração da 0.14.0
    warned = []
    monkeypatch.setattr(gui.messagebox, "showwarning", lambda title, text: warned.append(text))
    monkeypatch.setattr(gui.filedialog, "askopenfilenames",
                        lambda **kw: (str(tmp_path / "bans.xlsx"), str(tmp_path / "links.xlsx")))
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        app = gui.build(root)
        assert app.answers_files == [str(tmp_path / "wl.xlsx")]
        assert app.pick_answers()
        assert app.answers_files == [str(tmp_path / "wl.xlsx"), str(tmp_path / "bans.xlsx")]
        assert len(warned) == 1 and "links.xlsx" in warned[0]                 # não é gabarito: não entra
        texts = [str(w.cget("text")) for w in app.answers_box.winfo_children() if isinstance(w, gui.ttk.Label)]
        assert texts == ["wl.xlsx  (W/L, 4 mapa(s))", "bans.xlsx  (bans, 1 mapa(s))"]
        assert gui._load_config()["answers_files"] == app.answers_files
        keys, ban_keys, kill_keys, listed = app._keys()
        assert len(keys) == 4 and len(ban_keys) == 1 and kill_keys is None
        assert {k.map_name for k in listed} >= {k.map_name for k in keys}       # as partidas listadas
        app.set_answers([str(tmp_path / "bans.xlsx")])                         # "Tirar" da de W/L
        assert app._keys()[0] is None
    finally:
        root.destroy()


def test_short_window_shrinks_the_video_list_not_the_results(tmp_path, monkeypatch):
    """Diminuindo a altura da janela, a lista de vídeos encolhe primeiro (e rola), não os
    resultados; os avisos entre parênteses óbvios saíram; o sol/lua tem a altura do
    "Verificar atualização"."""
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    from r6rounds import gui

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        app = gui.build(root)
        for i in range(26):
            app.add_row(f"https://www.youtube.com/live/video{i}")

        def at(height):
            root.geometry(f"1087x{height}")
            for _ in range(5):
                root.update()
            return app.table_canvas.winfo_height(), app.results_canvas.winfo_height()

        # a altura que dá depende da tela (no CI do Windows, 768 px): as contas vão pelo que a
        # janela pediu e pelo que ela ganhou
        root.update()
        table_req, results_req = int(app.table_canvas.cget("height")), int(app.results_canvas.cget("height"))
        floor = app._row_height() * 1.8 + 2
        short = 0
        for height in (900, 800, 700):
            table, results = at(height)
            if app.main.winfo_height() >= app.main.winfo_reqheight():
                continue                                       # coube tudo: nada encolhe
            short += 1
            assert table < table_req and app.table_scroll.winfo_ismapped()
            assert table >= app._row_height()                  # sobram umas 2 linhas, que rolam
            # os resultados só perdem altura depois de a lista chegar no mínimo
            assert results >= 0.85 * results_req or table <= floor
        assert short                                           # 26 vídeos não cabem em 900 px
        if root.winfo_screenheight() > root.winfo_reqheight() + 150:
            # sobrando altura, ela vai para os resultados, e a lista volta ao tamanho dela
            # (a altura pedida é a da janela: desde a 0.17.62 a fila fica dentro de uma aba)
            table, results = at(root.winfo_reqheight() + 100)
            assert results > results_req and table == table_req

        def texts(widget):
            out = []
            for w in widget.winfo_children():
                try:
                    out.append(str(w.cget("text")))
                except tk.TclError:
                    pass
                out += texts(w)
            return out

        shown = " ".join(texts(root))
        for gone in ("Cole os links", "um link por linha", "ex.: julho", "leve: demora", "quantas quiser"):
            assert gone not in shown
        theme, update = app.theme_button, app.update_button
        assert (theme.winfo_rooty(), theme.winfo_height()) == (update.winfo_rooty(), update.winfo_height())
    finally:
        root.destroy()


def test_video_without_rounds_shows_the_whole_warning(tmp_path, monkeypatch):
    """Vídeo sem nenhum round: o aviso fica numa linha e os botões embaixo dele (na mesma linha,
    os botões cobriam o aviso e sobrava só "do vídeo.", M80 6/15 na 0.17.2)."""
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    from r6rounds import gui
    from r6rounds.job import JobResult
    from r6rounds.video import VideoSource

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        app = gui.build(root)
        row = app.rows[0]
        app.show_result(row, JobResult(VideoSource(path=tmp_path / "v.mp4", title="M80 6/15"), [], tmp_path / "m80"))
        root.update()
        cells = {}
        for w in row.result_frame.winfo_children():
            text = str(w.cget("text")) if "text" in w.keys() else ""
            cells[text or w.winfo_class()] = int(w.grid_info()["row"])
        warning = cells["Nenhum round encontrado. Confira o link/trecho do vídeo."]
        assert warning == 0 and cells["TFrame"] == 1
    finally:
        root.destroy()


def test_results_summary_counts_the_queue_and_each_check_column(tmp_path, monkeypatch):
    """Pedido do analista (17/12): ao lado de "Abrir planilha geral", quantos vídeos da fila já
    foram analisados (e quantos mapas saíram deles) e quantos esperam e, em cada coluna da
    conferência, quantos mapas acertaram, erraram e, no Obj, ficaram com a bola laranja. Saíram o
    "Copiar planilha geral" e os textos entre parênteses; o "Tirar" do gabarito fica em cima da
    linha, alinhado com os botões do lado, mesmo com o nome da planilha quebrando em três linhas."""
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    import datetime as dt
    import types

    from test_rounds import _video

    from r6rounds import answers as A
    from r6rounds import gui
    from r6rounds.rounds import build_rounds
    from r6rounds.video import VideoSource

    def check(number, name, ban=A.HIT, obj=None):
        day = dt.date(2026, 7, 30)
        c = A.MapCheck(number, A.HIT, wl_checked=True)
        c.key, c.compared = A.AnswerKey("WC", day, name, {1: "W"}, rows=12), 1
        c.bans_checked, c.ban_key = True, A.BanKey("WC", day, name, ["AZA"] * 12)
        c.ban_mark = ban
        c.obj_marks = obj or {1: A.HIT}
        return c

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        app = gui.build(root)
        texts = {str(w.cget("text")) for w in _all_widgets(root) if "text" in w.keys()}
        assert "Copiar planilha geral" not in texts
        assert not [t for t in texts if t.startswith("(obrigatório") or t.startswith("(baixa o vídeo")
                    or t.startswith("(todos os vídeos")]
        # o "Tirar" em cima da linha, como os botões do lado (no meio, ficava mais baixo)
        fake = str(tmp_path / "gabarito.xlsx")
        app.answer_kinds[fake] = "W/L, 396 mapa(s) + bans e placar final, 404 mapa(s) + kills e OPK/OPD, 265 mapa(s)"
        app.set_answers([fake])
        tirar = [w for w in app.answers_box.winfo_children() if isinstance(w, gui.ttk.Button)]
        assert [str(w.grid_info()["sticky"]) for w in tirar] == ["n"]

        def shown():
            """O resumo como aparece: (linha, coluna) -> texto."""
            root.update()
            return {(int(w.grid_info()["row"]), int(w.grid_info()["column"])): str(w.cget("text"))
                    for w in app.summary.winfo_children() if isinstance(w, gui.ttk.Label)}

        # sem vídeo na fila: só a fila, zerada (e sem as colunas da conferência)
        assert shown() == {(0, 0): "Fila: 0 vídeo(s)", (1, 0): "Analisados", (1, 1): "0 vídeo(s) (0 mapa(s))",
                           (2, 0): "Na espera", (2, 1): "0 vídeo(s)"}
        app.rows[0].link.set("https://www.youtube.com/watch?v=abcdefghijk")      # a linha que já abre vazia
        for i in range(4):
            app.add_row(f"https://www.youtube.com/watch?v=abcdefghij{i}")
        app.add_row("https://www.youtube.com/watch?v=abcdefghij0")      # o mesmo vídeo de outra linha
        app._mark_if_duplicate(app.rows[-1])
        assert app.rows[-1].state == gui.DUPLICATE
        maps = build_rounds(_video("LLWWLWLWLWLW", "WWWWWLWWWLWW", "LLWLLWLLWWLL"))
        source = VideoSource(path=tmp_path / "x.mp4", title="vs WC - 7/30", date="2026-07-30")
        results = [
            # vídeo 1: o Kafe com a bola laranja, o Border com o ban errado, o Labs sem gabarito
            types.SimpleNamespace(source=source, maps=maps, out_dir=tmp_path / "a", kills_note=None,
                                  answers_error=None,
                                  checks=[check(1, "Kafe", obj={1: A.HIT, 2: f"{A.WARN}: {A.UNSURE}"}),
                                          check(2, "Border", ban=f"{A.MISS}: Nosso DEF 2")]),
            # vídeo 2: um mapa só, com o Objetivo errado
            types.SimpleNamespace(source=source, maps=maps[:1], out_dir=tmp_path / "b", kills_note=None,
                                  answers_error=None, checks=[check(1, "Kafe", obj={1: f"{A.MISS}: x"})]),
        ]
        for row, result in zip(app.rows, results):
            row.result = result
            app.set_row_state(row, gui.DONE)
            app.show_result(row, result)
        app.set_row_state(app.rows[2], gui.FAILED)
        app.set_row_state(app.rows[3], gui.RUNNING)
        app.set_row_state(app.rows[4], gui.QUEUED)
        summary = gui.queue_summary(app.rows)
        assert {k: v for k, v in summary.items() if k != "colunas"} == {
            "fila": 5, "analisados": 2, "mapas": 4, "erro": 1, "espera": 2}
        counts = {head: tuple(c[s] for s in (A.HIT, A.MISS, A.WARN, None)) for head, c in summary["colunas"].items()}
        assert counts == {"W/L": (3, 0, 0, 1), "Placar": (0, 0, 0, 4), "Bans": (2, 1, 0, 1),
                          "Kills": (0, 0, 0, 4), "OP": (0, 0, 0, 4), "Obj": (1, 1, 1, 1)}
        cells = shown()
        assert cells[(0, 0)] == "Fila: 5 vídeo(s)"
        assert [cells[(r, 1)] for r in (1, 2, 3)] == ["2 vídeo(s) (4 mapa(s))", "2 vídeo(s)", "1 vídeo(s)"]
        assert cells[(3, 0)] == "Com erro"
        heads = {c: t for (r, c), t in cells.items() if r == 0 and c >= 5}
        assert list(heads.values()) == ["W/L", "Placar", "Bans", "Kills", "OP", "Obj"]
        column = {t: c for c, t in heads.items()}
        # ✔ / ✘ / ● de cada coluna; sem nenhum mapa conferido, "—"; a bola laranja só no Obj
        assert [cells.get((r, column["Bans"])) for r in (1, 2, 3)] == ["2", "1", None]
        assert [cells.get((r, column["Obj"])) for r in (1, 2, 3)] == ["1", "1", "1"]
        assert [cells.get((r, column["Kills"])) for r in (1, 2, 3)] == ["—", None, None]
        assert [cells.get((r, column["W/L"])) for r in (1, 2, 3)] == ["3", "0", None]
        # o vídeo com erro volta para a fila: o resumo acompanha
        app.set_row_state(app.rows[2], gui.QUEUED)
        cells = shown()
        assert (3, 0) not in cells and cells[(2, 1)] == "3 vídeo(s)"
    finally:
        root.destroy()


def _all_widgets(widget):
    yield widget
    for child in widget.winfo_children():
        yield from _all_widgets(child)


def test_window_has_no_login_quality_or_max_rounds_options(tmp_path, monkeypatch):
    """0.17.40 (pedido do analista): sem "Vídeo privado?" (o login é tentado sozinho), "Qualidade" (sempre
    1080) e "Máx. rounds por partida" (sempre 12). O jeito de baixar que funcionou fica guardado; a escolha
    antiga de "Vídeo privado?" vira o 1º jeito tentado."""
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    from r6rounds import banner, gui
    from r6rounds.video import VideoSource

    gui._save_config({"browser": "Sim, logado no Firefox (recomendado)", "quality": "720", "max_rounds": 9})
    monkeypatch.setattr(job, "remembered_login", None)
    seen = []

    def fetch_video(item, settings, *, log=print):
        seen.append((settings.browser, settings.max_height, settings.options.max_rounds, job.remembered_login))
        job.remembered_login = "sem login"
        return job.Fetched(item, VideoSource(path=tmp_path / "1.mp4", title="SR 6/21", video_id="abcdefghij1"), 1.0)

    monkeypatch.setattr(banner, "BannerReader", lambda: object())
    monkeypatch.setattr(job, "analysis_workers", lambda cpus=None: 1)
    monkeypatch.setattr(job, "fetch_video", fetch_video)
    monkeypatch.setattr(job, "scan", lambda source, reader, options, **kw: [])
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        app = gui.build(root)

        def texts(widget):
            out = []
            for child in widget.winfo_children():
                try:
                    out.append(str(child.cget("text")))
                except tk.TclError:
                    pass
                out += texts(child)
            return out
        labels = " | ".join(texts(root))
        assert "Vídeo privado?" not in labels and "Qualidade" not in labels and "Máx. rounds" not in labels
        assert "Ler kills e mortes" in labels
        app.rows[0].link.set("https://youtu.be/abcdefghij1")
        app.set_name.set("junho")
        app.start_queue()
        deadline = time.monotonic() + 30
        while (app.busy() or not app.queue.empty()) and time.monotonic() < deadline:
            root.update()
            time.sleep(0.01)
        root.update()
        assert seen == [(job.AUTO_LOGIN, 1080, 12, "firefox")]
        assert gui._load_config()["login_ok"] == "sem login"
    finally:
        root.destroy()


def test_queue_has_the_new_scrim_checkbox_left_of_the_link(tmp_path, monkeypatch):
    """0.17.62 (pedido do analista, 28/12): na frente de cada link, a caixinha "Scrim nova". Fica entre o "#" e o link,
    começa desmarcada, nunca desliga (nem com o vídeo rodando nem depois de pronto) e explica o que faz ao passar o
    mouse. A fila continua abrindo com uma linha vazia, e vídeo de lista importada não traz a marca."""
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    from r6rounds import gui, links

    monkeypatch.setattr(gui.filedialog, "askopenfilename", lambda **kw: str(tmp_path / "lista_inventada.xlsx"))
    monkeypatch.setattr(links, "read_links", lambda path: [f"https://www.youtube.com/watch?v=INVENTADO{i:02d}&t=10s"
                                                           for i in range(3)])
    monkeypatch.setattr(gui.messagebox, "showinfo", lambda *a, **kw: None)
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        app = gui.build(root)
        root.update()
        heads = sorted(app.table.grid_slaves(row=0), key=lambda w: int(w.grid_info()["column"]))
        assert [w.cget("text") for w in heads] == ["#", "Scrim nova", "Link do YouTube ou arquivo", "", "Início", "Fim",
                                                   "Situação", ""]
        assert len(app.rows) == 1 and app.rows[0].link.get() == ""
        row = app.rows[0]
        number, box, entry = row.widgets[:3]
        assert (number.winfo_class(), box.winfo_class(), entry.winfo_class()) == ("TLabel", "TCheckbutton", "TEntry")
        assert [int(w.grid_info()["column"]) for w in (number, box, entry)] == [0, 1, 2]
        assert number.winfo_rootx() < box.winfo_rootx() < entry.winfo_rootx()      # à ESQUERDA do link
        head = heads[1]
        assert head.winfo_rootx() <= box.winfo_rootx() and \
            box.winfo_rootx() + box.winfo_width() <= head.winfo_rootx() + head.winfo_width()   # embaixo do título
        assert row.new_scrim.get() is False and "selected" not in box.state()
        box.invoke()
        assert row.new_scrim.get() is True
        box.invoke()
        assert row.new_scrim.get() is False
        # o link continua sendo a coluna que estica, e a caixinha nunca desliga
        wide = entry.winfo_width()
        root.geometry("1100x760")
        _pump(root, lambda: (root.winfo_width(), entry.winfo_width()))
        assert entry.winfo_width() > wide
        for state in (gui.QUEUED, gui.RUNNING, gui.DONE, gui.FAILED, gui.DUPLICATE, gui.NEW):
            app.set_row_state(row, state)
            assert "disabled" not in box.state(), state
            assert str(entry.cget("state")) == ("disabled" if state == gui.RUNNING else "normal")
            assert str(row.widgets[-1].cget("state")) == ("disabled" if state == gui.RUNNING else "normal")
        # a dica: o texto do desenho, sem link nem endereço de planilha
        tip = " ".join(gui.SCRIM_TIP.split())
        assert tip.startswith("Marque se a partida ainda não está na Homepage da planilha.")
        assert "o programa também põe os mapas na Homepage" in tip and "se não achar, usa um espaço novo." in tip
        assert "http" not in tip and "docs.google" not in tip
        assert max(len(line) for line in gui.SCRIM_TIP.split("\n")) < 110       # quebrada: cabe na tela
        # vídeo de lista importada não traz a marca, nem na linha vazia que ele tinha marcado antes
        row.new_scrim.set(True)
        app.import_spreadsheet()
        assert [r.link.get() for r in app.rows] == [f"https://www.youtube.com/watch?v=INVENTADO{i:02d}&t=10s"
                                                    for i in range(3)]
        assert [r.new_scrim.get() for r in app.rows] == [False, False, False]
        assert all(r.widgets[1].winfo_class() == "TCheckbutton" for r in app.rows)
    finally:
        root.destroy()


def _ready_video(tmp_path, name, results="WLWLWLWLWLWL", alerts=None):
    """Um vídeo inventado, pronto, com a pasta de resultados criada."""
    from test_rounds import _video

    from r6rounds.job import JobResult
    from r6rounds.rounds import build_rounds
    from r6rounds.video import VideoSource

    out = tmp_path / "resultados" / name
    out.mkdir(parents=True)
    maps = build_rounds(_video(results))
    maps[0].name = "Bank"
    return JobResult(VideoSource(path=tmp_path / f"{name}.mp4", title=f"vs Inventados - {name}", date="2026-12-28"),
                     maps, out, alerts=alerts)


def _texts(widget):
    out = []
    for w in widget.winfo_children():
        if "text" in w.keys():
            out.append(str(w.cget("text")))
        out += _texts(w)
    return out


def test_new_scrim_mark_is_saved_with_the_video_and_follows_the_checkbox(tmp_path, monkeypatch):
    """0.17.62: a marca "scrim nova" é gravada na pasta do vídeo quando ele fica pronto (é de lá que o envio para a
    oficial a lê), aparece no bloco dele nos resultados, e acompanha a caixinha se ele mudar depois. Vídeo sem a marca
    não ganha arquivo."""
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    from r6rounds import gui, scrim_nova

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        app = gui.build(root)
        first, second, third = app.rows[0], app.add_row("https://www.youtube.com/watch?v=INVENTADO02"), app.add_row(
            "https://www.youtube.com/watch?v=INVENTADO03")
        first.link.set("https://www.youtube.com/watch?v=INVENTADO01")
        results = [_ready_video(tmp_path, f"video{i}") for i in (1, 2, 3)]
        for row in (first, second, third):
            app.set_row_state(row, gui.RUNNING)
        first.new_scrim.set(True)                       # marcada com o vídeo já rodando: vale
        assert not any(scrim_nova.ler(r.out_dir) for r in results)      # (antes de ficar pronto, nada na pasta)
        app.queue.put(("row_done", (first.id, results[0])))
        app.queue.put(("row_done", (second.id, results[1])))
        app.poll()
        root.update()
        assert scrim_nova.ler(results[0].out_dir) is True
        assert scrim_nova.ler(results[1].out_dir) is False
        assert not (results[1].out_dir / scrim_nova.ARQUIVO).exists()
        assert gui.SCRIM_NOTE in _texts(first.result_frame) and gui.SCRIM_NOTE not in _texts(second.result_frame)
        # mudou depois de pronto: o arquivo e o bloco acompanham, nos dois sentidos
        first.new_scrim.set(False)
        second.widgets[1].invoke()
        root.update()
        assert scrim_nova.ler(results[0].out_dir) is False and scrim_nova.ler(results[1].out_dir) is True
        assert gui.SCRIM_NOTE not in _texts(first.result_frame) and gui.SCRIM_NOTE in _texts(second.result_frame)
        # a linha "scrim nova" tem uma linha só dela no bloco, na largura toda (não empurra os botões de copiar)
        [note] = [w for w in second.result_frame.grid_slaves() if "text" in w.keys() and w.cget("text") == gui.SCRIM_NOTE]
        assert int(note.grid_info()["columnspan"]) > 1
        assert [w for w in second.result_frame.grid_slaves(row=int(note.grid_info()["row"]))] == [note]
        # vídeo que deu erro depois de gravar os arquivos: a marca vai para a pasta do mesmo jeito
        third.new_scrim.set(True)
        app.queue.put(("row_error", (third.id, "erro inventado", results[2].out_dir)))
        app.poll()
        assert scrim_nova.ler(results[2].out_dir) is True
        # ele respondeu "é scrim nova" na janela do envio (ela marca a pasta): a caixinha e o bloco acompanham, e
        # desmarcar depois continua valendo
        assert not first.new_scrim.get() and not scrim_nova.ler(results[0].out_dir)
        scrim_nova.gravar(results[0].out_dir, True)
        app.queue.put(("oficial_done", (lambda value, problem: None, None, None)))
        app.poll()
        root.update()
        assert first.new_scrim.get() is True and gui.SCRIM_NOTE in _texts(first.result_frame)
        assert second.new_scrim.get() is True and third.new_scrim.get() is True      # (as outras ficam como estavam)
        first.new_scrim.set(False)
        app.queue.put(("oficial_done", (lambda value, problem: None, None, None)))
        app.poll()
        assert not first.new_scrim.get() and not scrim_nova.ler(results[0].out_dir)
        # a pasta sumiu (ele apagou): a caixinha não a cria de novo
        (results[1].out_dir / scrim_nova.ARQUIVO).unlink()
        for leftover in results[1].out_dir.iterdir():
            leftover.unlink()
        results[1].out_dir.rmdir()
        second.new_scrim.set(False)
        second.new_scrim.set(True)
        assert not results[1].out_dir.exists()
    finally:
        root.destroy()


@pytest.mark.parametrize("dark", [False, True])
def test_thirty_videos_and_the_tabs_fit_a_768_screen(tmp_path, monkeypatch, dark):
    """0.17.62: com as abas, a janela continua cabendo na tela de 768 px de altura. Com 30 vídeos na fila (lista
    importada), "Analisar fila" continua à vista; a janela não pede mais altura do que pedia sem as abas; e a aba dos
    alertas cabe inteira, até os botões de baixo."""
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    from r6rounds import gui

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        app = gui.build(root)
        app.apply_theme(dark)
        _pump(root, lambda: (root.winfo_reqheight(), app.main.winfo_height()))
        if root.winfo_screenheight() < 900:
            # a altura de antes das abas, na tela baixa: 730 no claro e 733 no escuro (o tema do Windows difere em
            # poucos px, e a conta é feita com a janela desenhada)
            assert root.winfo_reqheight() <= 740, root.winfo_reqheight()
        while len(app.rows) < 30:
            app.add_row(f"https://www.youtube.com/live/INVENTADO{len(app.rows):03d}")
        for height in (768, 700):
            root.geometry(f"1024x{height}")
            _pump(root, lambda: (root.winfo_height(), app.main.winfo_height(), app.table_canvas.winfo_height()))
            # (o Windows não deixa a janela passar da tela: numa de 768, a parte de dentro fica com 749)
            assert height - 40 <= root.winfo_height() <= height
            height = root.winfo_height()
            window_end = root.winfo_rooty() + height
            button = app.run_button
            assert button.winfo_ismapped() and button.winfo_rooty() + button.winfo_height() <= window_end
            assert app.table_scroll.winfo_ismapped()                   # a fila rola dentro do quadro dela
            assert app.results_canvas.winfo_rooty() + app.results_canvas.winfo_height() <= window_end
            assert app.tabs.winfo_rooty() + app.tabs.winfo_height() <= window_end
            app.tabs.select(app.alerts.page)
            _pump(root, lambda: app.alerts.tree.winfo_height())
            last = app.alerts.seen_button
            assert last.winfo_ismapped() and last.winfo_rooty() + last.winfo_height() <= window_end
            assert app.alerts.tree.winfo_height() > 100                # a tabela fica com a altura que sobra
            app.tabs.select(app.main)
            _pump(root, lambda: app.main.winfo_height())
            assert button.winfo_ismapped()
        # o conteúdo da 1ª aba fica onde ficava: a 16 px das bordas da janela (no tema claro do Windows, 15: a moldura das
        # abas é mais grossa à direita do que à esquerda, e a folga desconta a metade da soma)
        assert abs(app.main.winfo_rootx() + int(str(app.main.cget("padding")[0])) - root.winfo_rootx() - 16) <= 1
    finally:
        root.destroy()


@pytest.mark.parametrize("dark", [False, True])
@pytest.mark.parametrize("size, scale", [(11, 1.0), (11, 1.25), (9, 1.75)])
def test_letters_that_grow_with_the_window_open_do_not_loop(tmp_path, monkeypatch, dark, size, scale):
    """0.17.62: a altura dos resultados desconta a moldura das abas. Quando essa conta saía do tamanho da janela, a
    letra crescendo com a janela aberta (o Windows com a letra maior) deixava a janela se redesenhando sem parar. A
    conta não pode depender do tamanho da janela: a janela assenta, e na altura que ela mesma pede."""
    tk = pytest.importorskip("tkinter")
    from tkinter import font as tkfont
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    from r6rounds import gui

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    before = root.tk.call("tk", "scaling")        # (a escala é da tela, não da janela: fica para os testes seguintes)
    try:
        root.tk.call("tk", "scaling", 96 / 72)
        app = gui.build(root)
        app.apply_theme(dark)
        root.update()
        looped = []

        def give_up():                    # (se o laço voltar, o teste falha em vez de ficar preso)
            looped.append(True)
            for widget in (app.main, app.tabs, app.alerts.page):
                widget.unbind("<Configure>")

        watchdog = root.after(4000, give_up)
        root.tk.call("tk", "scaling", scale * 96 / 72)
        for name in ("TkDefaultFont", "TkTextFont"):
            tkfont.nametofont(name, root=root).configure(size=size)
        for _ in range(8):
            root.update()
        root.after_cancel(watchdog)
        assert not looped
        # (a janela assenta na altura que pede; se ela não cabe na tela, o Windows a deixa na altura da tela)
        _pump(root, lambda: (root.winfo_height(), root.winfo_reqheight()))
        asked, tall = root.winfo_reqheight(), root.winfo_height()
        assert tall == asked or asked > tall >= root.winfo_screenheight() - 40
        _pump(root, lambda: (root.winfo_height(), root.winfo_reqheight()))
        assert (root.winfo_reqheight(), root.winfo_height()) == (asked, tall)
    finally:
        root.tk.call("tk", "scaling", before)
        root.destroy()


def test_selftest_window_check_passes_with_the_tabs(tmp_path, monkeypatch):
    """O autoteste do instalador abre a janela com as duas abas, nos dois modos, e mostra na aba Alertas a pasta de um
    vídeo com alertas gravados (as linhas, a marca de cada nível, o contador e o "Já vi"). Se a aba parar de mostrar,
    o autoteste falha: é ele que roda no .exe antes de publicar."""
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    from r6rounds import gui_alertas, selftest

    try:
        tk.Tk().destroy()
    except tk.TclError:
        pytest.skip("sem tela")
    text = selftest.window()
    assert "janela abriu" in text and "abas e alertas ok" in text and "modo escuro ok" in text
    for broken, value, why in (("folder_videos", lambda folder: [], "não achou o vídeo da pasta"),
                               ("write_seen", lambda folder, seen: False, "não ficou gravado")):
        with monkeypatch.context() as patch:
            patch.setattr(gui_alertas, broken, value)
            with pytest.raises(AssertionError, match=why):
                selftest.window()
        if tk._default_root is not None:                     # (a janela do autoteste que falhou ficou aberta)
            tk._default_root.destroy()


def test_tab_key_reaches_the_new_scrim_checkbox(tmp_path, monkeypatch):
    """0.17.62: a caixinha "Scrim nova" está no caminho do Tab, antes do link da linha dela, e o espaço marca (sem o
    mouse não dava para marcar). O resto do caminho continua como era: link, Arquivo..., Início, Fim, ✕. E a lista
    rola até a linha em que o Tab chegou: numa janela baixa só cabe uma linha à vista, e a caixinha da 2ª seria marcada
    sem ele ver."""
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    from r6rounds import gui

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        app = gui.build(root)
        first, second = app.rows[0], app.add_row("https://www.youtube.com/watch?v=INVENTADO02")

        def ends(row):
            """Onde a linha começa e acaba, na lista."""
            return (min(w.winfo_y() for w in row.widgets), max(w.winfo_y() + w.winfo_height() for w in row.widgets))

        # a janela baixa até caber uma linha só (a altura de cada linha muda de um computador para outro)
        root.minsize(900, 400)
        for height in range(728, 480, -8):
            root.geometry(f"900x{height}")
            _pump(root, lambda: (root.winfo_height(), app.table_canvas.winfo_height()), hold=0.1)
            if app.table_canvas.winfo_height() < ends(second)[1] - ends(first)[0]:
                break
        app.table_canvas.yview_moveto(0)
        root.update()
        assert app.table_canvas.winfo_height() < ends(second)[1] - ends(first)[0]

        def press(key):
            root.focus_get().event_generate(key)
            root.update()

        first.widgets[2].focus_force()                       # o link da 1ª linha
        root.update()
        walked = []
        for _ in range(7):
            press("<Tab>")
            walked.append(root.focus_get())
        box = second.widgets[1]
        assert walked == [first.widgets[3], first.widgets[4], first.widgets[5], first.widgets[7], box,
                          second.widgets[2], second.widgets[3]]

        def in_sight(row):
            canvas = app.table_canvas
            tops = [w.winfo_rooty() - canvas.winfo_rooty() for w in row.widgets]
            return min(tops) >= 0 and max(t + w.winfo_height() for t, w in zip(tops, row.widgets)) <= canvas.winfo_height()

        assert in_sight(second) and not in_sight(first)       # (o Tab passou para a 2ª linha: é ela que está à vista)
        first.widgets[7].focus_force()
        root.update()
        app.table_canvas.yview_moveto(0)
        root.update()
        press("<Tab>")
        assert root.focus_get() is box and in_sight(second)
        assert second.new_scrim.get() is False
        press("<space>")
        assert second.new_scrim.get() is True and first.new_scrim.get() is False
        press("<space>")
        assert second.new_scrim.get() is False
        press("<Shift-Tab>")                                  # de volta: o ✕ da linha de cima, com os títulos à vista
        assert root.focus_get() is first.widgets[7] and in_sight(first)
        assert app.table_canvas.canvasy(0) == 0
        # o clique do mouse não rola nada: só o Tab
        app.table_canvas.yview_moveto(1.0)
        root.update()
        where = app.table_canvas.canvasy(0)
        first.widgets[2].focus_force()
        root.update()
        assert app.table_canvas.canvasy(0) == where
    finally:
        root.destroy()


def test_new_scrim_checkbox_is_of_the_link_in_front_of_it(tmp_path, monkeypatch):
    """0.17.62: a caixinha fala do link que está na frente dela. Com outro link colado por cima de um vídeo pronto,
    marcar ou desmarcar não mexe na pasta do vídeo antigo (o envio para a oficial leria a marca errada e criaria
    espaço novo sem perguntar), e o bloco do antigo continua dizendo o que a pasta dele diz. Quando o vídeo novo fica
    pronto, a marca vai para a pasta dele."""
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    from r6rounds import gui, scrim_nova

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        app = gui.build(root)
        first, second = app.rows[0], app.add_row("https://www.youtube.com/watch?v=INVENTADO02&t=10s")
        first.link.set("https://www.youtube.com/watch?v=INVENTADO01")
        old_1, old_2, new_1 = (_ready_video(tmp_path, name) for name in ("video1", "video2", "video9"))
        second.new_scrim.set(True)
        app.queue.put(("row_done", (first.id, old_1)))
        app.queue.put(("row_done", (second.id, old_2)))
        app.poll()
        root.update()
        assert not scrim_nova.ler(old_1.out_dir) and scrim_nova.ler(old_2.out_dir)
        # outro vídeo por cima do 1º (pronto, sem marca): marcar é do vídeo novo
        first.link.set("https://www.youtube.com/watch?v=INVENTADO09")
        first.new_scrim.set(True)
        root.update()
        assert not scrim_nova.ler(old_1.out_dir)
        assert gui.SCRIM_NOTE not in _texts(first.result_frame)       # (o bloco ainda é o do vídeo antigo)
        # outro vídeo por cima do 2º (pronto, marcado): desmarcar não tira a marca do antigo
        second.link.set("https://www.youtube.com/watch?v=INVENTADO08")
        second.new_scrim.set(False)
        root.update()
        assert scrim_nova.ler(old_2.out_dir) and gui.SCRIM_NOTE in _texts(second.result_frame)
        # a resposta "é scrim nova" na janela do envio marca a pasta do vídeo antigo: a caixinha, que já é de outro
        # link, não é marcada por isso
        app.queue.put(("oficial_done", (lambda value, problem: None, None, None)))
        app.poll()
        assert second.new_scrim.get() is False
        # o link de volta (o mesmo vídeo, com outro ponto de começo): a caixinha volta a valer para a pasta dele
        second.link.set("https://www.youtube.com/watch?v=INVENTADO02&t=95s")
        root.update()
        assert not scrim_nova.ler(old_2.out_dir) and gui.SCRIM_NOTE not in _texts(second.result_frame)
        second.new_scrim.set(True)
        assert scrim_nova.ler(old_2.out_dir) and gui.SCRIM_NOTE in _texts(second.result_frame)
        # o vídeo novo da 1ª linha fica pronto: a marca vai para a pasta DELE, e a do antigo continua sem
        app.queue.put(("row_done", (first.id, new_1)))
        app.poll()
        root.update()
        assert scrim_nova.ler(new_1.out_dir) and not scrim_nova.ler(old_1.out_dir)
        assert gui.SCRIM_NOTE in _texts(first.result_frame)
        first.new_scrim.set(False)
        assert not scrim_nova.ler(new_1.out_dir)
    finally:
        root.destroy()


def test_marked_video_goes_through_the_real_queue_to_the_folder_and_the_alerts_tab(tmp_path, monkeypatch):
    """0.17.62, de ponta a ponta pela fila de verdade (só o download e a leitura do vídeo são de mentira): a caixinha
    marcada antes de "Analisar fila" vira o ``scrim_nova.txt`` na pasta do vídeo quando ele fica pronto, e desmarcar
    depois apaga; os alertas que a conferência de verdade deixou (``conferencia.conferir``, gravados pelo
    ``write_outputs``) aparecem na aba, iguais aos do ``alertas.json`` da pasta; e abrir a pasta de resultados pelo
    "Abrir uma pasta..." não repete os vídeos da fila."""
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    from test_rounds import _video

    from r6rounds import banner, conferencia, gui, scrim_nova, veredito
    from r6rounds.job import Fetched, JobResult
    from r6rounds.report import write_outputs
    from r6rounds.rounds import build_rounds
    from r6rounds.video import VideoSource

    class FakeReader:
        pass

    def fetch_video(item, settings, *, log=print):
        number = item[-2:]
        return Fetched(item, VideoSource(path=tmp_path / f"{number}.mp4", title=f"vs Inventados {number}",
                                         video_id=f"INVENTADO{number}", date="2026-12-28"), 1.0)

    def analyze_video(fetched, reader, settings, *, log=print, on_progress=None):
        maps = build_rounds(_video("WLWLWLWLWLWL"))
        maps[0].name = "Bank"
        maps[0].rounds[3].result = "?"                       # um W/L não lido: vai como "?" (alerta do grupo 1)
        out = Path(settings.output_dir) / f"vs_Inventados_{fetched.source.video_id}"
        alerts = conferencia.conferir(maps, fetched.source)
        write_outputs(fetched.source, maps, out, alerts=alerts)
        return JobResult(fetched.source, maps, out, alerts=alerts)

    monkeypatch.setattr(banner, "BannerReader", FakeReader)
    monkeypatch.setattr(job, "analysis_workers", lambda cpus=None: 1)
    monkeypatch.setattr(job, "fetch_video", fetch_video)
    monkeypatch.setattr(job, "analyze_video", analyze_video)
    monkeypatch.setattr(job, "finish_video", lambda result, settings, answers_file=None, *, log=print: None)
    errors = []
    # (um aviso de erro na tela pararia o teste esperando o clique: vira falha)
    monkeypatch.setattr(gui.messagebox, "showerror", lambda title, text, **kw: errors.append(text))
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        app = gui.build(root)
        root.report_callback_exception = lambda *exc: errors.append(exc)
        first, second = app.rows[0], app.add_row("https://www.youtube.com/watch?v=INVENTADO02")
        first.link.set("https://www.youtube.com/watch?v=INVENTADO01")
        first.widgets[1].invoke()                            # "Scrim nova" na frente do 1º link
        app.set_name.set("conjunto_inventado")
        app.start_queue()
        deadline = time.monotonic() + 60
        while (app.busy() or not app.queue.empty()) and time.monotonic() < deadline:
            root.update()
            time.sleep(0.01)
        root.update()
        assert not errors, errors
        assert [r.state for r in app.rows] == [gui.DONE, gui.DONE]
        out_1, out_2 = first.result.out_dir, second.result.out_dir
        assert out_1 != out_2 and first.out_dir == out_1
        assert scrim_nova.ler(out_1) is True and (out_1 / scrim_nova.ARQUIVO).is_file()
        assert scrim_nova.ler(out_2) is False
        assert gui.SCRIM_NOTE in _texts(first.result_frame) and gui.SCRIM_NOTE not in _texts(second.result_frame)
        # os alertas: os da conferência, os mesmos da pasta, com o link do vídeo no ponto
        panel = app.alerts
        for row, out in ((first, out_1), (second, out_2)):
            found = row.result.alerts
            assert found and conferencia.ler(out) == found
            shown = [n.alert for n in panel.nodes.values() if n.video.row_id == row.id and n.alert is not None
                     and n.child is None]
            counted = [a for a in found if a.nivel in (conferencia.DUVIDA, conferencia.CONFERIR)]
            assert sorted(shown, key=found.index) == counted            # (os "só para saber" ficam escondidos)
            assert panel.pending(row.id) == len(counted)
            # o veredito: o mesmo na janela, na pasta e no resultado.txt; com "?" e sem kill feed, nunca "pode enviar"
            verdict = veredito.do_resultado(row.result)
            assert verdict.olhar and not verdict.pode() and verdict.titulo() in _texts(row.result_frame)
            assert veredito.da_pasta(out) == verdict
            assert f"Veredito: {verdict.titulo()}" in (out / "resultado.txt").read_text(encoding="utf-8")
            # o W/L não lido do round 4 está lá como dúvida, com o link do vídeo dele no ponto
            doubts = [a for a in found if a.nivel == conferencia.DUVIDA and a.round == 4]
            assert doubts and all(a.link.startswith(f"https://www.youtube.com/watch?v={row.result.source.video_id}&t=")
                                  for a in doubts)
        total = panel.pending()
        assert app.tabs.tab(panel.page, "text") == f"Alertas ({total})" and total == panel.pending(first.id) * 2
        # a pasta de resultados aberta pelo "Abrir uma pasta...": os dois vídeos da fila não aparecem duas vezes
        assert panel.open_folder(app.results_folder()) == 2
        assert [panel.tree.item(i, "text") for i in panel.tree.get_children()] == [
            "Vídeo 1: vs Inventados 01", "Vídeo 2: vs Inventados 02"]
        assert panel.pending() == total
        # desmarcar depois de pronto apaga a marca da pasta; marcar a outra grava
        first.widgets[1].invoke()
        second.widgets[1].invoke()
        assert not (out_1 / scrim_nova.ARQUIVO).exists() and scrim_nova.ler(out_2) is True
        assert not errors
    finally:
        root.destroy()
