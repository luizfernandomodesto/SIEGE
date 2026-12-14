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
        # "Ler kills e mortes" vem marcada: o vídeo é baixado em 1080 mesmo com a qualidade em 720
        assert settings.options.kills and settings.max_height == 720 and job.download_height(settings) == 1080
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
        # caixinha dos kills desmarcada: baixa na qualidade escolhida
        assert not settings.options.kills and job.download_height(settings) == 720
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

        assert any(t.startswith("Gabarito NÃO conferido: a planilha de gabaritos não está mais em")
                   for t in labels(row.result_frame))
        # a planilha foi achada: escolhida de novo, o vídeo já analisado é conferido
        lines = ["Team Name;Round Number;Mapa;W OR L;Date"]
        lines += [f"Shopify;{n};Bank;{r};08/31/26" for n, r in enumerate("WLWLWLWLWLWL", start=1)]
        (tmp_path / "gabarito.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **kw: (str(tmp_path / "gabarito.csv"),))
        assert app.pick_answers()
        texts = labels(row.result_frame)
        # tabelinha W/L | Bans: ✔ no W/L (acertou) e — nos bans (sem gabarito de bans)
        assert {"W/L", "Bans", "✔", "—"} <= set(texts) and "ACERTOU" not in texts
        assert not any("NÃO conferido" in t for t in texts)
        assert (row.result.out_dir / "gabarito.txt").exists()
        # round com kills lidos: botão para copiar as colunas I a AF; e o aviso de por que faltou algum
        assert "Copiar kills (colunas I a AF)" in texts and "Kills: kills não lidos no mapa 2 (teste)" in texts
        assert "Copiar Nome (coluna D)" in texts         # o jogador do primeiro duelo, para a coluna D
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
        assert "Mapa 1, kills: ACERTOU, 1 de 1 round(s)" in (row.result.out_dir / "gabarito.txt").read_text(
            encoding="utf-8")
        assert "Obj" not in texts                 # nenhum Objetivo marcado no gabarito: sem a coluna
        # a mesma planilha com o Objetivo do Atom marcado no round 1: coluna Obj, com "?" (o
        # programa viu o plant e não sabe de quem foi: nem ✔ nem ✘)
        kills = ["Team Name;Round Number;Nome;Map;Date;OPK OR OPD;" + ";".join(
            f"{who} Kills;{who} Died;{who} Objetivo" for who in ("Atom", "GMZ", "Hotancold", "Spiritz", "Kason"))]
        kills.append("Shopify;1;Atom;Bank;08/31/26;OPK;2;FALSE;TRUE;;TRUE;FALSE;;FALSE;FALSE;;FALSE;FALSE;;FALSE;FALSE")
        (tmp_path / "kills.csv").write_text("\n".join(kills) + "\n", encoding="utf-8")
        assert app.pick_answers()
        texts = labels(row.result_frame)
        assert {"W/L", "Bans", "Kills", "OP", "Obj", "?", "✔", "✘"} <= set(texts)
        text = (row.result.out_dir / "gabarito.txt").read_text(encoding="utf-8")
        assert "Mapa 1, kills: ACERTOU, 1 de 1 round(s)" in text          # os kills, como antes
        assert "Mapa 1, objetivo: ?, 0 de 0 round(s), mais 1 sem saber de quem (?)" in text
        assert gui._load_config()["kills"] is False        # a escolha fica guardada para a próxima vez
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
        keys, ban_keys, kill_keys = app._keys()
        assert len(keys) == 4 and len(ban_keys) == 1 and kill_keys is None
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
        if root.winfo_screenheight() > app.main.winfo_reqheight() + 150:
            # sobrando altura, ela vai para os resultados, e a lista volta ao tamanho dela
            table, results = at(app.main.winfo_reqheight() + 100)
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
