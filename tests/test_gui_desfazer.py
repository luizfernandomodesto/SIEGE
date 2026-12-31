"""A prévia do envio e a janela "Desfazer um envio" (0.17.67), com o script do Google de verdade contra a planilha de mentira."""

from __future__ import annotations

import pytest
from test_gui_oficial import app, button, connect, labels, off, pump, record, text_of            # noqa: F401
from test_homepage import OTHER
from test_oficial import HEADER, block
from test_oficial_desfazer import CLOCK_TAB, DADOS_TAB, OLD, cell_of, edit, look, ours, tab, world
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
