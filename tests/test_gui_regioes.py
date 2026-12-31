"""A aba "Regiões e Tiers": a tela, o que é guardado e o que ela grava. Os times são inventados e nada sai para o Google: a
planilha é a de mentira (``test_gui_oficial``) ou a do simulador."""

from __future__ import annotations

import datetime as dt
import json

import pytest
from test_gui_oficial import app, connect, pump  # noqa: F401 - ``app`` é a janela dos testes
from test_homepage import NAMES, book, line
from test_oficial_rede import Google, needs_node
from test_regioes_tiers import REGION, TITLES
from test_oficial import HEADER, WLS, block

from r6rounds import gui, gui_regioes, oficial_rede
from r6rounds import regioes_tiers as R
from r6rounds.gui_regioes import ChangeWindow, PeriodsWindow
from r6rounds.regioes_tiers import Period

D = dt.date


def panel_with(app, *names):  # noqa: F811
    panel = app.regions
    app.tabs.select(str(panel.page))
    panel.times.learn(names)
    panel.refresh()
    app.root.update()
    return panel


def row_of(panel, name):
    return panel.rows[id(panel.times.find(name))]


def choose(panel, name, kind, value):
    combo = row_of(panel, name).values[kind]
    combo.set(value)
    combo.event_generate("<<ComboboxSelected>>")
    panel.app.root.update()


def on_screen(panel) -> list[str]:
    """O que se lê na lista, de cima para baixo: os títulos dos grupos e os times."""
    found = [(w[1].winfo_y(), w[1].cget("text")) for w in panel.heads.values() if w[1].winfo_ismapped()]
    found += [(r.widgets[1].winfo_y(), r.widgets[1].cget("text")) for r in panel.rows.values() if r.widgets[1].winfo_ismapped()]
    return [text for _, text in sorted(found)]


def answer(monkeypatch, cls, act):
    """Em vez de esperar o clique dele numa janela que prende a principal, faz ``act(janela)`` e fecha."""
    def show(self, focus=None):
        act(self)
        if self.win.winfo_exists():
            self.win.destroy()

    monkeypatch.setattr(cls, "show", show)


def test_the_teams_go_to_the_group_of_the_region_as_he_chooses(app):  # noqa: F811
    panel = panel_with(app, "Alfa", "Bravo", "Charlie")
    assert on_screen(panel) == ["Sem região (3)", "Alfa", "Bravo", "Charlie"]
    assert "3 times" in panel.summary.cget("text") and "3 sem Tier e 3 sem região" in panel.summary.cget("text")
    choose(panel, "Alfa", "tier", "1")
    assert on_screen(panel)[1] == "Alfa"
    choose(panel, "Alfa", "region", "EU")
    assert on_screen(panel) == ["Sem região (2)", "Bravo", "Charlie", "EU (1)", "Alfa"]
    # a região antes do Tier: ele não foge até o Tier ser escolhido (ou até mexer em outro)
    choose(panel, "Charlie", "region", "NA")
    assert on_screen(panel) == ["Sem região (2)", "Bravo", "Charlie", "EU (1)", "Alfa"]
    choose(panel, "Charlie", "tier", "2")
    assert on_screen(panel) == ["Sem região (1)", "Bravo", "NA (1)", "Charlie", "EU (1)", "Alfa"]
    saved = R.load()
    assert saved.tier("Alfa", D(2020, 1, 1)) == 1 and saved.region("Charlie", D(2020, 1, 1)) == "NA"
    panel.search.set("cha")
    app.root.update()
    assert on_screen(panel) == ["NA (1)", "Charlie"]


def test_the_keyboard_fills_the_whole_list(app):  # noqa: F811
    panel = panel_with(app, "Alfa", "Bravo", "Charlie")
    app.root.deiconify()
    row = row_of(panel, "Alfa")
    row.values["tier"].focus_force()
    app.root.update()
    for keys in ("1", "e"):
        focus = app.root.focus_lastfor()
        focus.event_generate(f"<Key-{keys}>")
        app.root.update()
        if keys == "1":
            assert focus.tk_focusNext() is row.values["region"]
            row.values["region"].focus_force()
            app.root.update()
    assert (panel.times.find("Alfa").now("tier"), panel.times.find("Alfa").now("region")) == ("1", "EU")
    assert app.root.focus_lastfor() is row_of(panel, "Bravo").values["tier"]          # segue no próximo que falta


def test_the_wheel_over_a_menu_never_changes_the_team(app):  # noqa: F811
    panel = panel_with(app, "Alfa")
    choose(panel, "Alfa", "tier", "2")
    combo = row_of(panel, "Alfa").values["tier"]
    for event in ("<Button-4>", "<Button-5>"):
        combo.event_generate(event)
    app.root.update()
    assert combo.get() == "2" and panel.times.find("Alfa").now("tier") == "2"


def test_a_team_that_changed_of_tier_keeps_the_old_period(app, monkeypatch):  # noqa: F811
    panel = panel_with(app, "Alfa")
    choose(panel, "Alfa", "tier", "1")
    said = []

    def changed(window):
        window._changed()                                         # sem o dia: diz, e não fecha
        said.append(window.trouble.cget("text"))
        window.day.insert(0, "11/20/26")
        window._changed()

    answer(monkeypatch, ChangeWindow, changed)
    choose(panel, "Alfa", "tier", "2")
    team, row = panel.times.find("Alfa"), row_of(panel, "Alfa")
    assert team.tier == [Period(None, "1"), Period(D(2026, 11, 20), "2")] and said == ["Escreva o dia em que mudou."]
    assert row.note.cget("text") == "antes: tier 1 até 11/19/26" and row.days["tier"].get() == "11/20/26"
    # "estava errado": corrige o de agora, sem período novo; e desistir não muda nada
    answer(monkeypatch, ChangeWindow, lambda w: w.wrong.invoke())
    choose(panel, "Alfa", "tier", "3")
    assert team.tier == [Period(None, "1"), Period(D(2026, 11, 20), "3")]
    answer(monkeypatch, ChangeWindow, lambda w: None)
    choose(panel, "Alfa", "tier", "1")
    assert team.now("tier") == "3" and row.values["tier"].get() == "3" and R.load().teams == panel.times.teams


def test_the_date_beside_the_menu(app):  # noqa: F811
    panel = panel_with(app, "Alfa")
    row, team = row_of(panel, "Alfa"), panel.times.find("Alfa")

    def day(text, kind="tier"):
        row.days[kind].delete(0, "end")
        row.days[kind].insert(0, text)
        panel._day_typed(row, kind)

    day("11/20/26")                                                # antes do Tier: espera por ele
    assert not team.tier
    choose(panel, "Alfa", "tier", "2")
    assert team.tier == [Period(D(2026, 11, 20), "2")]
    day("ontem")
    assert "Não entendi" in panel.message.cget("text") or "não entendi" in panel.message.cget("text")
    assert row.days["tier"].get() == "11/20/26"
    day("12/1/26")
    assert team.tier == [Period(D(2026, 12, 1), "2")] and row.days["tier"].get() == "12/01/26"
    team.set_periods("tier", [Period(D(2026, 1, 1), "1"), Period(D(2026, 12, 1), "2")])
    for wrong in ("", "12/31/25"):                                 # passaria para antes do período de antes
        day(wrong)
        assert [p.since for p in team.tier] == [D(2026, 1, 1), D(2026, 12, 1)]
    team.set_periods("tier", [Period(D(2026, 1, 1), "1")])
    day("")
    assert team.tier == [Period(None, "1")] and row.days["tier"].get() == "sempre"


def test_many_teams_at_once(app, monkeypatch):  # noqa: F811
    panel = panel_with(app, "Alfa", "Bravo", "Charlie", "Delta")
    asked = []
    monkeypatch.setattr(gui_regioes.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or False)
    assert panel.many_button.instate(["disabled"])
    panel.heads[""][0].invoke()                                    # a caixinha do grupo marca todos
    row_of(panel, "Delta").widgets[0].invoke()
    assert [t.name for t in panel.marked()] == ["Alfa", "Bravo", "Charlie"]
    panel.many["tier"].set("1")
    panel.many["region"].set("SA")
    panel.many_button.invoke()
    app.root.update()
    assert on_screen(panel) == ["Sem região (1)", "Delta", "SA (3)", "Alfa", "Bravo", "Charlie"] and not asked
    assert not panel.marked() and len([t for t in R.load().teams if t.region]) == 3
    # quem já tem outro valor: sem a data pergunta; com a data, ganha um período
    row_of(panel, "Alfa").widgets[0].invoke()
    panel.many["tier"].set("2")
    panel.many_button.invoke()
    assert len(asked) == 1 and panel.times.find("Alfa").now("tier") == "1"
    panel.many_day.insert(0, "11/20/26")
    panel.many_button.invoke()
    assert panel.times.find("Alfa").tier == [Period(None, "1"), Period(D(2026, 11, 20), "2")] and len(asked) == 1


def test_a_new_team_and_a_region_that_is_not_in_the_list(app, monkeypatch):  # noqa: F811
    panel = panel_with(app, "Alfa")
    for name, ok in (("", False), ("alfa", False), ("Time Novo", True)):
        panel.new_name.set(name)
        panel.new_button.invoke()
        assert (panel.message.cget("style") == "Ok.TLabel") == ok
    app.root.update()
    assert "Time Novo" in on_screen(panel)[2] and R.load().find("Time Novo").manual
    monkeypatch.setattr(gui_regioes.simpledialog, "askstring", lambda *a, **k: "Lua")
    choose(panel, "Time Novo", "tier", "3")
    choose(panel, "Time Novo", "region", gui_regioes.OTHER)
    assert panel.times.find("Time Novo").now("region") == "Lua" and "Lua (1)" in on_screen(panel)
    monkeypatch.setattr(gui_regioes.simpledialog, "askstring", lambda *a, **k: None)
    choose(panel, "Alfa", "region", gui_regioes.OTHER)
    assert row_of(panel, "Alfa").values["region"].get() == "" and not panel.times.find("Alfa").region
    answer(monkeypatch, PeriodsWindow, lambda w: w.remove())
    PeriodsWindow(panel, panel.times.find("Time Novo"))
    assert not R.load().find("Time Novo")


def test_the_window_of_the_periods(app, monkeypatch):  # noqa: F811
    panel = panel_with(app, "Alfa")
    team = panel.times.find("Alfa")

    def fill(window):
        [(combo, day)] = window.lines["tier"]
        combo.set("1")
        window.add("tier")
        combo, day = window.lines["tier"][1]
        combo.set("2")
        window.save()                                              # dois sem data
        assert "dois períodos sem data" in window.trouble.cget("text") and not team.tier
        day.insert(0, "11/20/26")
        window.save()

    answer(monkeypatch, PeriodsWindow, fill)
    PeriodsWindow(panel, team)
    assert team.tier == [Period(None, "1"), Period(D(2026, 11, 20), "2")] and R.load().teams == panel.times.teams
    assert row_of(panel, "Alfa").values["tier"].get() == "2"


def test_a_file_that_does_not_open_is_never_written_over(monkeypatch, tmp_path, app):  # noqa: F811
    file = R.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps({"formato": 99, "times": []})
    file.write_text(text, encoding="utf-8")
    panel = gui_regioes.RegionsPanel(app)
    panel.build(app.tabs)
    panel.new_name.set("Time Novo")
    panel.add_team()
    panel.update_teams()
    assert "versão mais nova" in panel.summary.cget("text") and file.read_text(encoding="utf-8") == text
    assert app.oficial.times() is None
    pump(app)
    assert "O envio vai sem eles" in app.log_box.get("1.0", "end")


# --------------------------------------------------------------------------
# A planilha (o simulador do Google)
# --------------------------------------------------------------------------

def google() -> Google:
    def game(when, team, tier="", name="Bank"):
        def make(row):
            cells = line(when=when, team=team, name=name, result="7x5", row=row)
            cells[NAMES["tier"] - 1] = tier
            return cells
        return make

    data = book(game("2027-01-01", "Alfa", 1), game("2027-02-01", "Alfa"), game("2027-02-01", "Bravo"), titles=TITLES)
    data["abas"][1] = {"nome": "Dados das Taticas", "linhas": [
        list(HEADER), *block("Alfa", "2027-02-01", "Bank", "", WLS), *block("Charlie", "2027-02-02", "Bank", "", WLS)]}
    return Google(data)



@needs_node
def test_opening_the_tab_brings_the_teams_and_the_old_games_ask_first(app, monkeypatch, tmp_path):  # noqa: F811
    script = google()
    connect(monkeypatch, script)
    monkeypatch.setattr(gui_regioes.RegionsPanel, "_folder", lambda self: tmp_path / "pasta")
    asked, yes = [], [False]
    monkeypatch.setattr(gui_regioes.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or yes[0])
    panel = app.regions
    app.tabs.select(str(panel.page))
    app.root.update()
    done = lambda: not panel.reading  # noqa: E731
    pump(app, done)
    assert on_screen(panel) == ["Sem região (3)", "Alfa", "Bravo", "Charlie"] and panel.times.home_region is True
    # os Tiers da planilha, só se ele pedir
    assert not panel.times
    yes[0] = True
    panel.written_button.invoke()
    pump(app, done)
    assert panel.times.find("Alfa").tier == [Period(None, "1")] and "Alfa: tier 1" in asked[-1]
    choose(panel, "Alfa", "region", "EU")
    before = json.dumps(script.sheet)
    yes[0] = False
    panel.old_button.invoke()
    pump(app, done)
    assert "1 Tier na Homepage\n2 Region na Homepage\n12 Tier na Dados das Taticas" in asked[-1]
    assert json.dumps(script.sheet) == before and not (tmp_path / "pasta").exists()
    yes[0] = True
    panel.old_button.invoke()
    pump(app, done)
    assert panel.message.cget("text") == "15 células preenchidas nos jogos antigos."
    log = R.read_log(tmp_path / "pasta")
    assert len(log) == 15 and {r["depois"] for r in log} == {"1", "EU"} and {r["time"] for r in log} == {"Alfa"}
    home = script.sheet["abas"][2]["linhas"]
    assert [r[REGION - 1]["v"] if isinstance(r[REGION - 1], dict) else r[REGION - 1] for r in home[6:9]] == ["EU", "EU", ""]
    panel.old_button.invoke()
    pump(app, done)
    assert "não há nada vazio" in panel.message.cget("text").lower() and len(R.read_log(tmp_path / "pasta")) == 15


@needs_node
def test_without_the_link_the_button_opens_the_setup(app, monkeypatch):  # noqa: F811
    opened = []
    monkeypatch.setattr(app.oficial, "open_setup", lambda: opened.append(1))
    app.tabs.select(str(app.regions.page))
    app.root.update()
    assert not opened and not app.regions.reading                  # abrir a aba não abre janela nenhuma
    app.regions.update_button.invoke()
    assert opened and not oficial_rede.configured()


def test_the_tab_does_not_make_the_window_bigger(app):  # noqa: F811
    panel_with(app, *(f"Time {n}" for n in range(45)))
    width = app.root.winfo_reqwidth()
    assert width <= 900 and gui.gui_regioes.TAB_TEXT == "Regiões e Tiers"


@pytest.mark.parametrize("dark", [False, True])
def test_forty_teams_are_redrawn_fast(app, dark):  # noqa: F811
    import time

    app.apply_theme(dark)
    panel = panel_with(app, *(f"Time {n}" for n in range(45)))
    start = time.monotonic()
    choose(panel, "Time 0", "tier", "1")
    choose(panel, "Time 0", "region", "EU")
    assert time.monotonic() - start < 1.5


def test_the_send_uses_what_the_tab_says_and_the_setup_says_when_the_code_is_old(app, monkeypatch, tmp_path):  # noqa: F811
    from test_gui_oficial import homepage, items, open_send
    from test_oficial import map_out
    from test_oficial_envio import FakeScript, shopify

    script = FakeScript(shopify(), block("Five Fears", "2027-03-05", "Border", ""), spare=6)
    script.home = {**homepage(), "versao": 5}
    connect(monkeypatch, script)
    panel = panel_with(app, "Five Fears")
    pump(app, lambda: not panel.reading)
    assert "ainda não vão" in panel.hint.cget("text") and "Ligação com a planilha" in panel.hint.cget("text")
    choose(panel, "Five Fears", "tier", "2")
    window = open_send(app, items(tmp_path, map_out()))
    tier = HEADER.index("Tier")
    assert [r[tier] for r in script.data["linhas"][12:24]] == [2] * 12
    assert "O Strat fica para você preencher" in window.head.cget("text")
    app.oficial.open_setup()
    monkeypatch.setitem(script.data, "versao", 6)
    app.oficial.setup.test()
    pump(app)
    said = app.oficial.setup.message.cget("text")
    assert "o Tier e a Region da Homepage ainda não vão" in said and "Nova versão" in said
