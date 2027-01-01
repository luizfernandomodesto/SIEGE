"""A prévia do envio e a janela "Desfazer um envio" (0.17.67), com o script do Google de verdade contra a planilha de mentira."""

from __future__ import annotations

import pytest
from test_gui_oficial import app, button, connect, labels, off, pump, record, text_of            # noqa: F401
from test_homepage import OTHER, TITLES
from test_oficial import HEADER, block
from test_oficial_desfazer import CLOCK_TAB, DADOS_TAB, HOME_TAB, OLD, cell_of, edit, look, ours, tab, world
from test_oficial_rede import KEY, SHEET, needs_node

from r6rounds import gui_desfazer, gui_oficial
from r6rounds import oficial_desfazer as U
from r6rounds import oficial_envio as E

pytestmark = needs_node


@pytest.fixture
def live(app, monkeypatch, tmp_path):                                                                # noqa: F811
    """(o programa, a planilha, a pasta dos resultados), com a pergunta de confirmar respondida com sim."""
    script = world()
    connect(monkeypatch, script)
    monkeypatch.setattr(U, "PAUSE_S", 0)
    monkeypatch.setattr(app, "results_folder", lambda: tmp_path / "lives")
    (tmp_path / "lives").mkdir()
    monkeypatch.setattr(gui_oficial.messagebox, "askyesno", lambda *a, **kw: True)
    return app, script, tmp_path / "lives"


def opened(app, folder, *maps, new=True):                                                           # noqa: F811
    for m in maps:
        (folder / m.video).mkdir(exist_ok=True)
    items = [E.Item(m, folder / m.video, new) for m in maps]
    app.oficial._open("video", "vs Five Fears - 3/5", lambda say: items)
    pump(app)
    return app.oficial.windows["video"]


TWO = ours(), ours("Kafe", "bcdefghijkl", OTHER, date="2027-03-08")


def test_send_shows_everything_first_and_undo_puts_it_all_back(live):
    app, script, folder = live                                                                       # noqa: F811
    before = look(script)
    window = opened(app, folder, *TWO)
    # a prévia: as três abas, e nada gravado
    said = window.head.cget("text").splitlines()
    assert said[0] == "Nada foi gravado ainda. Confira e clique em Gravar."
    assert '120 horários de kill vão para a aba "Kill Timings".' in said and "2 mapas vão para a Homepage (scrim nova)." in said
    assert "Vai para a Homepage (scrim nova)" in text_of(window) and look(script) == before
    assert not list(folder.glob("*/*")) and not window.undo_button.winfo_ismapped()
    filled = sum(len(m.left) for m in window.sending.maps)
    record(app, window)
    assert look(script) != before and window.sending.filled == filled
    home = app.oficial.windows[("homepage", (window.key, "scrim nova", 2))]
    assert home.sending is window.sending.home and home.sending.filled == 38 and not home.sending.preview
    text = text_of(window)
    assert "Na Homepage (scrim nova)" in text and "Vai para" not in text and text.count("19 células preenchidas") == 2
    assert window.undo_button.winfo_ismapped() and home.undo_button.winfo_ismapped()
    window.undo_button.invoke()                              # as três abas de uma vez, e as duas janelas do envio fecham
    pump(app)
    [undo] = app.oficial.windows.values()
    assert isinstance(undo, gui_desfazer.UndoWindow) and look(script) == before
    said = undo.head.cget("text")
    assert "Envio desfeito." in said and "2 linhas saíram da Homepage." in said and "24 rounds voltaram" in said
    assert not undo.trouble.winfo_ismapped() and not undo.again_button.winfo_ismapped()
    every = "\n".join([labels(undo.win), app.log_box.get("1.0", "end")])
    assert KEY not in every and SHEET not in every and "http" not in labels(undo.win)
    undo.close()
    assert not app.oficial.windows


def test_a_sheet_that_changed_after_the_preview_is_shown_again(live):
    app, script, folder = live                                                                       # noqa: F811
    window = opened(app, folder, *TWO)
    filled = sum(len(m.left) for m in window.sending.maps)
    lines = next(t for t in script.sheet["abas"] if t["nome"] == DADOS_TAB)["linhas"]
    lines.insert(1, [{"v": ""} for _ in lines[1]])           # (alguém pôs uma linha: os blocos novos seriam outras linhas)
    now = look(script)
    window.record_button.invoke()
    pump(app)
    said = window.head.cget("text")
    assert said.startswith("A planilha mudou depois do que você viu, e não gravei nada: confira de novo.\nNada foi gravado ainda.")
    assert look(script) == now and window.sending.preview and window.record_button.winfo_ismapped()
    assert "2 mapas vão para a Homepage (scrim nova)." in said
    window.record_button.invoke()
    pump(app)
    assert not window.sending.preview and window.sending.filled == filled and tab(script, DADOS_TAB)[14][HEADER.index("Map")][1] == "Border"


def test_a_change_that_does_not_matter_does_not_stop(live):
    app, script, folder = live                                                                       # noqa: F811
    window = opened(app, folder, *TWO)
    edit(script, DADOS_TAB, 3, HEADER.index("Strat") + 1, "outra coisa")
    window.record_button.invoke()
    pump(app)
    assert not window.sending.preview and window.sending.filled


def test_closing_the_preview_records_nothing(live):
    app, script, folder = live                                                                       # noqa: F811
    before = look(script)
    window = opened(app, folder, *TWO)
    window.close_button.invoke()
    app.root.update()
    assert not app.oficial.windows and look(script) == before and not list(folder.glob("*/*"))


def test_the_differences_are_seen_in_the_preview_and_chosen_after(live):
    """O que já está com outro valor aparece na prévia, sem caixinha; depois de gravar, ele escolhe o que trocar."""
    app, script, folder = live                                                                       # noqa: F811
    script.sheet = world(blocks=(OLD, block("Five Fears", "2027-03-05", "Border", rounds={1: {"Nome": "Atom"}}))).sheet
    window = opened(app, folder, ours(), new=False)
    assert window.sending.clashes
    assert window.table_box.winfo_ismapped() and not window.replace_button.winfo_ismapped() and window.close_button.winfo_ismapped()
    assert "já está preenchida com outro valor" in window.head.cget("text")
    record(app, window)
    assert window.replace_button.winfo_ismapped() and tab(script, DADOS_TAB)[13][HEADER.index("Nome")][1] == "Atom"


def test_the_main_window_undoes_a_chosen_send(live):
    app, script, folder = live                                                                       # noqa: F811
    before = look(script)
    record(app, opened(app, folder, *TWO))
    for window in list(app.oficial.windows.values()):
        window.close()
    button(app.root, gui_desfazer.TITLE).invoke()
    pump(app)
    [window] = app.oficial.windows.values()
    [line] = window.tree.get_children()
    assert window.tree.set(line, "maps") == "Five Fears 03/05 Border, Five Fears 03/08 Kafe"
    assert window.tree.set(line, "tabs") == "Dados das Taticas, Kill Timings, Homepage" and not off(window.undo_button)
    window.undo_button.invoke()
    pump(app)
    assert look(script) == before and not window.tree.get_children() and "Envio desfeito." in window.head.cget("text")
    window.close()
    button(app.root, gui_desfazer.TITLE).invoke()
    pump(app)
    [window] = app.oficial.windows.values()
    assert window.head.cget("text").startswith("Nenhum envio para desfazer") and not window.undo_button.winfo_ismapped()


def test_what_stays_is_said_and_tried_again(live):
    """Consertos 2 e 4: a célula protegida e a Bomb digitada ficam, a janela diz quais, e "Tentar de novo" termina."""
    app, script, folder = live                                                                       # noqa: F811
    before = look(script)
    window = opened(app, folder, *TWO)
    record(app, window)
    col = HEADER.index("Bomb") + 1
    cell_of(script, DADOS_TAB, 20, col)["protegida"] = True
    edit(script, CLOCK_TAB, 3, U.BOMB + 1, "(Border) Tellers")
    window.undo_button.invoke()
    pump(app)
    [undo] = app.oficial.windows.values()
    text = undo.text.get("1.0", "end")
    assert not undo.trouble.cget("text")
    assert "A planilha não deixou (dá para tentar de novo)" in text and "Dados das Taticas: linha 20, Bomb" in text
    assert "Mudado depois do envio: ficou como está" in text and "Kill Timings: Five Fears 03/05 Border round 1" in text
    assert "o envio continua na lista" in undo.head.cget("text") and undo.again_button.winfo_ismapped()
    del cell_of(script, DADOS_TAB, 20, col)["protegida"]
    undo.again_button.invoke()
    pump(app)
    assert "Envio desfeito." in undo.head.cget("text") and not undo.again_button.winfo_ismapped()
    assert look(script)[:3] == before[:3] and len(tab(script, CLOCK_TAB)) == 1


def test_undo_with_an_old_script_says_what_to_do(live):
    """Conserto 6: o código que está no Google é de antes: "Não desfiz nada", e o botão da ligação abre nos passos."""
    app, script, folder = live                                                                       # noqa: F811
    window = opened(app, folder, *TWO)
    record(app, window)
    now = look(script)
    script.code = script.code.replace("VERSAO = 6", "VERSAO = 5")
    window.undo_button.invoke()
    pump(app)
    [undo] = app.oficial.windows.values()
    said = undo.trouble.cget("text")
    assert said.startswith("Não desfiz nada: o código que está no Google é de antes") and look(script) == now
    assert undo.again_button.winfo_ismapped() and app.oficial.trouble
    button(undo.win, gui_oficial.SETUP_BUTTON).invoke()
    app.root.update()
    assert app.oficial.setup is not None and app.oficial.setup.steps
    app.oficial.setup.win.destroy()


# ------------------------------------------------------------------ um Gravar só (0.17.72): o desfazer de cada fim da Homepage

def answered(app, folder, *maps):                                                                   # noqa: F811
    """A live sem a marca: ele responde "é scrim nova" na prévia e clica uma vez em Gravar."""
    window = opened(app, folder, *maps, new=False)
    for widget in window.waiting_widgets:
        widget.invoke()
    window.record_button.invoke()
    pump(app)
    return window


def home_of(app):                                                                                   # noqa: F811
    [home] = [w for w in app.oficial.windows.values() if w.target is gui_oficial.TO_HOME]
    return home


def undone(app, script, window, before):                                                            # noqa: F811
    """Desfeito pela janela ``window``: as três abas como antes (a "Kill Timings", que o envio criou, fica só com os títulos)."""
    assert window.undo_button.winfo_ismapped() and not off(window.undo_button)
    window.undo_button.invoke()
    pump(app)
    [undo] = app.oficial.windows.values()
    assert "Envio desfeito." in undo.head.cget("text") and not undo.trouble.winfo_ismapped()
    assert look(script) == before


@pytest.mark.parametrize("by", ["dados", "homepage"])
def test_one_click_writes_the_three_tabs_and_undo_clears_them(live, by):
    app, script, folder = live                                                                       # noqa: F811
    before = look(script)
    window = answered(app, folder, *TWO)
    home = home_of(app)
    assert not home.sending.preview and home.sending.filled == 38 and len(tab(script, CLOCK_TAB)) > 1
    # as duas janelas dizem o que entrou na Homepage, e as duas desfazem
    said = text_of(window)
    assert "Na Homepage (scrim nova)" in said and said.count("19 células preenchidas") == 2 and "Falta gravar" not in said
    assert text_of(home).count("19 células preenchidas") == 2 and "38 células vazias preenchidas em 2 mapas" in home.head.cget("text")
    assert window.undo_button.winfo_ismapped() and home.undo_button.winfo_ismapped()
    undone(app, script, window if by == "dados" else home, before)


@pytest.mark.parametrize("new", [False, True])
@pytest.mark.parametrize("fail", ["ocupado", "sem internet"])
def test_undo_when_the_homepage_stopped_by_an_error(live, monkeypatch, fail, new):
    """A "Dados das Taticas" e os horários foram, e a Homepage parou: o desfazer tira só o que entrou."""
    app, script, folder = live                                                                       # noqa: F811
    before, lines, down = look(script), tab(script, HOME_TAB), [True]

    def post(url, body, timeout):
        if down[0] and b"gravar_homepage" in body:
            if fail == "ocupado":
                return b'{"ok": false, "erro": "ocupado", "mensagem": "outra"}'
            raise ConnectionRefusedError("sem internet")
        return script(url, body, timeout)

    connect(monkeypatch, post)
    if new:
        window = opened(app, folder, *TWO)
        record(app, window)
    else:
        window = answered(app, folder, *TWO)
    home = home_of(app)
    assert home.sending.error and not home.sending.filled and tab(script, HOME_TAB) == lines and look(script) != before
    assert home.trouble.cget("text") and home.again_button.winfo_ismapped() and "19 células preenchidas" not in text_of(window)
    undone(app, script, window, before)


def test_try_again_finishes_the_homepage_and_undo_still_clears_everything(live, monkeypatch):
    app, script, folder = live                                                                       # noqa: F811
    before, down = look(script), [True]

    def post(url, body, timeout):
        if down[0] and b"gravar_homepage" in body:
            raise ConnectionRefusedError("sem internet")
        return script(url, body, timeout)

    connect(monkeypatch, post)
    window = answered(app, folder, *TWO)
    down[0] = False
    home = home_of(app)
    home.again_button.invoke()
    pump(app)
    assert not home.sending.error and home.sending.filled == 38 and text_of(window).count("19 células preenchidas") == 2
    undone(app, script, window, before)


def already_home(app, script, folder, bare=False, **changed) -> None:                                           # noqa: F811
    """A Homepage com a linha do Border, mudada como ``changed`` diz (título -> valor), ou só com o dia
    (``bare``); as outras duas abas, como no começo."""
    record(app, opened(app, folder, ours()))
    row = next(i for i, r in enumerate(tab(script, HOME_TAB), start=1) if "abcdefghijk" in str(r))
    for col, (_, value, _) in enumerate(tab(script, HOME_TAB)[row - 1], start=1) if bare else ():
        if col > 2 and value != "" and "f" not in cell_of(script, HOME_TAB, row, col):
            edit(script, HOME_TAB, row, col, "")
    for title, value in changed.items():
        edit(script, HOME_TAB, row, next(c for c, t in TITLES.items() if t.strip() == title), value)
    script.sheet["abas"] = [t for t in script.sheet["abas"] if t["nome"] != CLOCK_TAB]
    next(t for t in script.sheet["abas"] if t["nome"] == DADOS_TAB)["linhas"] = world().sheet["abas"][1]["linhas"]
    for w in list(app.oficial.windows.values()):
        w.close()


HELD = "Falta gravar na Homepage: veja a janela dela"


@pytest.mark.parametrize("new", [False, True])
def test_undo_when_the_homepage_waits_for_him(live, new):
    """A linha dele já está na Homepage só começada (sem o RESULT): a Homepage espera, e o desfazer não toca nela."""
    app, script, folder = live                                                                       # noqa: F811
    already_home(app, script, folder, RESULT="")
    before, lines = look(script), tab(script, HOME_TAB)
    if new:
        window = opened(app, folder, ours())
        record(app, window)
    else:
        window = answered(app, folder, ours())
    home = home_of(app)
    assert home.sending.preview and gui_oficial.ONLY_HOME in home.head.cget("text") and tab(script, HOME_TAB) == lines
    assert len(tab(script, CLOCK_TAB)) == 60 and HELD in text_of(window)
    undone(app, script, window, before)


def test_a_begun_line_holds_the_homepage_and_undo_takes_what_he_recorded_later(live):
    """Um mapa com a linha começada e outro novo: nada vai sozinho. Ele clica na janela da Homepage, e o desfazer tira tudo."""
    app, script, folder = live                                                                       # noqa: F811
    already_home(app, script, folder, RESULT="")
    before, lines = look(script), tab(script, HOME_TAB)
    window = answered(app, folder, *TWO)
    home = home_of(app)
    assert home.sending.preview and tab(script, HOME_TAB) == lines
    record(app, home)
    assert tab(script, HOME_TAB) != lines and HELD not in text_of(window)
    undone(app, script, window, before)


def test_a_doubt_does_not_hold_the_new_line_and_is_said_apart(live):
    """Um mapa novo e um em dúvida (a linha dele só tem o dia): o novo entra, e a janela diz qual falta."""
    app, script, folder = live                                                                       # noqa: F811
    already_home(app, script, folder, bare=True)
    before = look(script)
    window = answered(app, folder, *TWO)
    home = home_of(app)
    assert home.sending.filled == 19 and home.sending.waiting
    text = text_of(window)
    went, held = text.index("Na Homepage (scrim nova)"), text.index(HELD)
    assert went < text.index("Kafe", went) < held < text.index("Border", held) and "pronto" not in app.status.get()
    undone(app, script, window, before)


def test_only_a_doubt_writes_nothing_and_does_not_say_it_is_done(live):
    app, script, folder = live                                                                       # noqa: F811
    already_home(app, script, folder, bare=True)
    before, lines = look(script), tab(script, HOME_TAB)
    window = answered(app, folder, ours())
    home = home_of(app)
    assert home.sending.preview and home.record_button.winfo_ismapped() and tab(script, HOME_TAB) == lines
    assert "pronto" not in app.status.get() and HELD in text_of(window) and "Na Homepage (scrim nova)" not in text_of(window)
    # fechada sem gravar, a janela da Dados diz por onde mandar; o desfazer continua nela
    home.close()
    app.root.update()
    assert 'Falta gravar na Homepage: use o botão "Enviar para a Homepage"' in text_of(window)
    undone(app, script, window, before)


def test_the_homepage_is_never_written_without_a_click(live, monkeypatch):
    """A "Dados das Taticas" já completa e o Google ocupado quando a prévia foi ler a Homepage: a janela dela abre na prévia."""
    app, script, folder = live                                                                       # noqa: F811
    lines = next(t for t in script.sheet["abas"] if t["nome"] == HOME_TAB)["linhas"]
    record(app, opened(app, folder, *TWO))
    next(t for t in script.sheet["abas"] if t["nome"] == HOME_TAB)["linhas"] = lines
    for w in list(app.oficial.windows.values()):
        w.close()
    before, busy, done = look(script), [True], gui_oficial.SendWindow._done

    def post(url, body, timeout):
        if busy[0] and b"homepage" in body:
            return b'{"ok": false, "erro": "ocupado", "mensagem": "outra"}'
        return script(url, body, timeout)

    connect(monkeypatch, post)
    monkeypatch.setattr(E, "PAUSE_S", 0)
    monkeypatch.setattr(gui_oficial.SendWindow, "_done", lambda self, *a: (busy.__setitem__(0, False), done(self, *a)))
    opened(app, folder, *TWO)
    home = home_of(app)
    assert look(script) == before and home.sending.preview and home.record_button.winfo_ismapped()
    record(app, home)
    assert home.sending.filled == 38


def test_an_error_in_the_first_part_does_not_send_him_to_a_window_that_is_not_there(live, monkeypatch):
    app, script, folder = live                                                                       # noqa: F811
    before, down = look(script), [False]

    def post(url, body, timeout):
        if down[0] and b'"gravar' in body:
            raise ConnectionRefusedError("sem internet")
        return script(url, body, timeout)

    connect(monkeypatch, post)
    window = opened(app, folder, *TWO)
    down[0] = True
    window.record_button.invoke()
    pump(app)
    assert window.sending.error and list(app.oficial.windows.values()) == [window] and look(script) == before
    assert "veja a janela dela" not in text_of(window) and window.again_button.winfo_ismapped()


def test_a_map_already_there_is_not_said_to_be_missing(live):
    """O Kafe já está inteiro na Homepage, e a linha do Border só tem o dia: só o Border falta."""
    app, script, folder = live                                                                       # noqa: F811
    record(app, opened(app, folder, TWO[1]))
    for w in list(app.oficial.windows.values()):
        w.close()
    already_home(app, script, folder, bare=True)
    text = text_of(answered(app, folder, *TWO))
    went, held = text.index("Na Homepage (scrim nova)"), text.index(HELD)
    assert went < text.index("Kafe", went) < held < text.index("Border", held) and "Kafe" not in text[held:]


def test_undoing_from_the_main_window_closes_the_windows_of_that_send(live):
    app, script, folder = live                                                                       # noqa: F811
    already_home(app, script, folder, RESULT="")
    before = look(script)
    answered(app, folder, ours())
    button(app.root, gui_desfazer.TITLE).invoke()
    pump(app)
    undo = app.oficial.windows["desfazer"]
    undo.tree.selection_set(undo.tree.get_children()[0])
    undo.undo_button.invoke()
    pump(app)
    assert list(app.oficial.windows.values()) == [undo] and look(script) == before


def test_try_again_after_a_failed_click_asks_for_another_click(live, monkeypatch):
    """A Dados completa, e o Gravar sem internet: o "Tentar de novo" só lê, mesmo se aí a Homepage falhar na prévia."""
    app, script, folder = live                                                                       # noqa: F811
    lines = next(t for t in script.sheet["abas"] if t["nome"] == HOME_TAB)["linhas"]
    record(app, opened(app, folder, *TWO))
    next(t for t in script.sheet["abas"] if t["nome"] == HOME_TAB)["linhas"] = lines
    for w in list(app.oficial.windows.values()):
        w.close()
    before, down, done = look(script), [""], gui_oficial.SendWindow._done

    def post(url, body, timeout):
        if down[0] == "tudo" or down[0] and b"homepage" in body:
            raise ConnectionRefusedError("sem internet")
        return script(url, body, timeout)

    connect(monkeypatch, post)
    window = opened(app, folder, *TWO)
    down[0] = "tudo"
    window.record_button.invoke()
    pump(app)
    down[0] = "homepage"
    monkeypatch.setattr(gui_oficial.SendWindow, "_done", lambda self, *a: (down.__setitem__(0, ""), done(self, *a)))
    window.again_button.invoke()
    pump(app)
    assert look(script) == before and home_of(app).sending.preview
