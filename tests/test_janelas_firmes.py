"""As janelas quando algo dá errado (0.17.67): o que não deu para guardar é dito, o que ele digitou não some, a fila de vídeos não
para, e quem é mandado mexer na ligação acha os passos. A planilha é a de mentira e os times são inventados."""

from __future__ import annotations

import datetime as dt
import io
import json
import threading
import time

import pytest
from test_configuracao import held  # noqa: F401 - os arquivos que outro programa está segurando
from test_gui_oficial import SHEET, app, button, connect, homepage, items, labels, pump, record  # noqa: F401 - ``app``: a janela
from test_gui_regioes import choose, google, panel_with, row_of
from test_ligacao import OTHER_KEY, put, said, setup, shown, works
from test_oficial import map_out
from test_oficial_envio import KEY, URL, FakeScript, half_done, shopify
from test_oficial_rede import needs_node

from r6rounds import gui, gui_oficial, gui_regioes, oficial_rede
from r6rounds import regioes_tiers as R
from r6rounds.regioes_tiers import Period

DAY = dt.date(2026, 11, 20)


def slow_google(monkeypatch) -> threading.Event:
    """Liga o Google de mentira, que só responde depois do ``set()``: a leitura está no meio até o teste dizer que acabou."""
    script, answer = google(), threading.Event()

    def post(*a, **k):
        answer.wait(20)
        return script(*a, **k)

    connect(monkeypatch, post)
    return answer


# ------------------------------------------------------------------ a ligação

def test_linked_in_another_pc_with_an_old_script_shows_the_button_the_message_names(app, monkeypatch):  # noqa: F811
    script = works(monkeypatch)
    script.data["versao"] = script.home["versao"] = 5
    gui._save_config({"oficial": {}})
    w = setup(app)
    button(w.win, gui_oficial.OTHER_PC_TEXT).invoke()
    put(app, oficial_rede.script_text(SHEET, KEY))
    w.take_code()
    w.url.set(URL)
    w.test()
    pump(app)
    assert oficial_rede.configured() and "Copiar o código" in said(w)
    assert shown(button(w.win, "Copiar o código")) and not w.other
    w.copy_code()                              # o mesmo código, com a mesma chave: o outro PC continua ligado
    assert KEY in app.root.clipboard_get()


@pytest.fixture
def held_at_start(monkeypatch, tmp_path, held):  # noqa: F811
    """O programa aberto com o config.json preso e sem cópia. Devolve (a janela, o que está preso)."""
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    (tmp_path / "R6 Rounds").mkdir()
    (tmp_path / "R6 Rounds" / "config.json").write_text(
        json.dumps({"oficial": {"url": URL, "chave": KEY, "link": SHEET}, "oficial_rascunho": {"link": "x", "url": "y"}}), encoding="utf-8")
    held.add("config.json")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela para abrir a janela")
    yield gui.build(root), held
    held.clear()
    root.destroy()


def test_a_config_held_at_the_start_is_said_in_the_link_window(held_at_start):
    """Sem isso, "Enviar" abria os passos de quem nunca ligou, sem dizer por quê."""
    a, holding = held_at_start
    a.oficial.send_folder()
    a.root.update()
    assert "As configurações do programa ainda não abriram" in said(a.oficial.setup)
    holding.clear()
    a._config_later()                          # soltou: a janela passa a dizer o que vale, e o rascunho dele continua lá
    a.root.update()
    w = a.oficial.setup
    assert "abriram" in said(w) and w.link.get() == "x" and oficial_rede.configured()
    w.close()
    assert gui._load_config()["oficial_rascunho"]["url"] == "y"


def test_closing_the_link_window_with_the_config_held_loses_nothing(held_at_start):
    a, holding = held_at_start
    a.oficial.open_setup()
    holding.clear()
    a.oficial.setup.close()
    assert gui._load_config()["oficial_rascunho"] == {"link": "x", "url": "y"}


def test_what_the_config_did_not_keep_is_said_and_tried_again(app, held, tmp_path):  # noqa: F811
    sheet = tmp_path / "g.xlsx"
    sheet.write_bytes(b"")
    gui._save_config({"dark_mode": False})
    held.add("config.json")
    app.set_answers([str(sheet)])
    app.root.update()
    assert "ainda não está guardado" in app.status.get() and "config.json" in app.status.get()
    app.toggle_theme()                         # (a 2ª mudança vai junto, sem outro aviso)
    held.clear()
    app._keep_again(2000)
    now = gui._load_config()
    assert now["answers_files"] == [str(sheet)] and now["dark_mode"] is True and not app.to_keep


def test_what_the_config_did_not_keep_goes_when_the_program_closes(app, held, tmp_path):  # noqa: F811
    held.add("config.json")
    gui.configuracao._ultima.clear()
    gui._config_path().parent.mkdir(parents=True, exist_ok=True)
    with io.open(gui._config_path(), "w") as fh:
        fh.write("{}")
    app.toggle_theme()
    held.clear()
    app.root.destroy()
    assert gui._load_config().get("dark_mode") is True


# ------------------------------------------------------------------ a aba "Regiões e Tiers"

@pytest.fixture
def no_saving(monkeypatch):
    def save(*_a, **_k):
        raise R.TimesProblem("não consegui guardar as regiões e tiers neste computador (PermissionError)")

    monkeypatch.setattr(R, "save", save)


def test_a_new_team_that_was_not_saved_is_said(app, no_saving):  # noqa: F811
    panel = panel_with(app, "Alfa")
    panel.new_name.set("Bravo")
    panel.new_button.invoke()
    text = panel.message.cget("text")
    assert "ainda não está guardado" in text and "Bravo entrou na lista" in text and str(panel.message.cget("style")) == "Err.TLabel"


def test_many_teams_that_were_not_saved_are_said_until_they_are(app, monkeypatch):  # noqa: F811
    panel = panel_with(app, "Alfa", "Bravo")
    with monkeypatch.context() as m:
        m.setattr(R.os, "replace", lambda *_a: (_ for _ in ()).throw(PermissionError(13, "em uso")))
        for name in ("Alfa", "Bravo"):
            row_of(panel, name).marked.set(True)
        panel._marked_changed()
        panel.many["tier"].set("1")
        panel.many_button.invoke()
        assert "ainda não está guardado" in panel.message.cget("text")
    choose(panel, "Alfa", "region", "EU")
    assert "guardado" not in panel.message.cget("text")
    assert [t.now("tier") for t in R.load().teams] == ["1", "1"]


def test_a_file_held_for_an_instant_is_saved(app, monkeypatch):  # noqa: F811
    panel, real, fails = panel_with(app, "Alfa"), R.os.replace, [1, 1]

    def replace(a, b):
        if str(b).endswith(R.FILE) and fails:
            fails.pop()
            raise PermissionError(13, "em uso")
        return real(a, b)

    monkeypatch.setattr(R.os, "replace", replace)
    panel.new_name.set("Bravo")
    panel.new_button.invoke()
    assert R.load().find("Bravo") and panel.message.cget("text") == "Bravo entrou na lista."


@needs_node
def test_the_day_he_is_typing_stays_when_the_reading_ends(app, monkeypatch):  # noqa: F811
    """A leitura começa sozinha quando ele abre a aba, e acaba com ele já digitando."""
    answer = slow_google(monkeypatch)
    panel = app.regions
    panel.times.learn(["Alfa"])
    panel.times.find("Alfa").put("tier", "1")
    panel.refresh()
    app.tabs.select(str(panel.page))
    app.root.update()
    assert panel.reading
    day = row_of(panel, "Alfa").days["tier"]
    day.focus_force()
    day.delete(0, "end")
    day.insert(0, "11/20/26")
    answer.set()
    pump(app, lambda: not panel.reading)
    assert day.get() == "11/20/26"
    day.event_generate("<FocusOut>")
    app.root.update()
    assert R.load().find("Alfa").tier == [Period(DAY, "1")]


@pytest.mark.parametrize("typed,since", [("11/20/26", DAY), ("99/99", None)])
def test_the_day_typed_just_before_closing_the_program_is_kept(app, typed, since):  # noqa: F811
    panel = panel_with(app, "Alfa")
    choose(panel, "Alfa", "tier", "1")
    day = row_of(panel, "Alfa").days["tier"]
    day.delete(0, "end")
    day.insert(0, typed)
    app.root.destroy()
    assert R.load().find("Alfa").tier == [Period(since, "1")]


@needs_node
@pytest.mark.parametrize("which", ["written_button", "old_button"])
def test_the_question_does_not_stop_the_queue(app, monkeypatch, which):  # noqa: F811
    connect(monkeypatch, google())
    panel, seen = panel_with(app, "Alfa"), []
    pump(app, lambda: not panel.reading)
    if which == "old_button":
        choose(panel, "Alfa", "tier", "1")

    def ask(*_a, **_k):
        app.queue.put(("status", "andou"))
        end = time.monotonic() + 3
        while time.monotonic() < end and app.status.get() != "andou":
            app.root.update()
            time.sleep(0.01)
        seen.append(app.status.get())
        return False

    monkeypatch.setattr(gui_regioes.messagebox, "askyesno", ask)
    getattr(panel, which).invoke()
    pump(app, lambda: not panel.reading and seen)
    assert seen == ["andou"]


@needs_node
def test_periods_of_a_team_the_reading_took_away_are_saved(app, monkeypatch):  # noqa: F811
    answer = slow_google(monkeypatch)
    panel, errors, opened = app.regions, [], []
    panel.times.learn(["Zeta"])
    panel.refresh()
    app.root.report_callback_exception = lambda *a: errors.append(repr(a[1]))
    app.tabs.select(str(panel.page))
    app.root.update()
    assert panel.reading
    real = gui_regioes.PeriodsWindow.__init__
    monkeypatch.setattr(gui_regioes.PeriodsWindow, "__init__", lambda self, *a: (opened.append(self), real(self, *a))[1])

    def wait(_win):
        answer.set()
        pump(app, lambda: not panel.reading)
        assert panel.times.find("Zeta") is None
        opened[0].lines["tier"][0][0].set("2")
        opened[0].save_button.invoke()

    monkeypatch.setattr(app.root, "wait_window", wait)
    row_of(panel, "Zeta").widgets[-1].invoke()
    app.root.update()
    assert not errors and R.load().find("Zeta").now("tier") == "2" and panel.rows[id(panel.times.find("Zeta"))].place


def gear(app):  # noqa: F811
    """Clica no ⚙ da primeira aba e devolve a janela da ligação."""
    app.oficial.open_setup()
    app.root.update()
    return app.oficial.setup


def test_an_old_script_seen_by_the_tab_opens_the_steps(app, monkeypatch):  # noqa: F811
    script = FakeScript(shopify())
    script.home = {**homepage(), "versao": 5}
    connect(monkeypatch, script)
    panel = panel_with(app, "Alfa")
    pump(app, lambda: not panel.reading)
    assert "no ⚙ da primeira aba" in panel.hint.cget("text")
    w = gear(app)
    assert w.in_steps and 'A aba "Regiões e Tiers" avisou' in said(w)
    w.close()
    script.home["versao"] = homepage()["versao"]
    panel.update_teams()                       # trocado o código, a aba não avisa mais
    pump(app, lambda: not panel.reading)
    assert not app.oficial.trouble and not gear(app).in_steps


def test_a_wrong_key_seen_by_the_tab_opens_the_steps(app, monkeypatch):  # noqa: F811
    connect(monkeypatch, FakeScript(shopify()))
    oficial_rede.save_settings(URL, OTHER_KEY, SHEET)
    panel = panel_with(app, "Alfa")
    pump(app, lambda: not panel.reading)
    assert gear(app).in_steps


# ------------------------------------------------------------------ a planilha trocada com uma janela de envio aberta

def test_another_sheet_linked_in_the_middle_starts_another_send(app, monkeypatch, tmp_path):  # noqa: F811
    """O diário do "Desfazer" diz de que planilha é cada gravação: a do envio e a dele têm que ser a mesma."""
    other = "https://docs.google.com/spreadsheets/d/outra_planilha_de_mentira_0123456789/edit"
    script = FakeScript(shopify(), half_done(), spare=6)
    script.home = homepage()
    connect(monkeypatch, script)
    app.oficial._open("v", "vs Five Fears", lambda _say: items(tmp_path, map_out()))
    pump(app)
    window = app.oficial.windows["v"]
    first, mark = window.diary, app.oficial.sheet_mark()
    assert window.sending.preview and first.sheet == mark
    oficial_rede.save_settings(URL, KEY, other)
    window.again()
    pump(app)
    assert window.sending.preview and window.diary is not first and window.diary.sheet == app.oficial.sheet_mark() != mark
    record(app, window)
    assert window._sent() is not None and window._sent().sheet == app.oficial.sheet_mark()
    assert labels(window.win)
