"""A janela da ligação com a planilha oficial (0.17.67): o que ele colou não se perde, a ligação que funciona não é trocada antes
da hora, e dois PCs usam a mesma chave. Planilha inventada e script do Google de mentira, na memória."""

# ruff: noqa: F811
from __future__ import annotations

import json

import pytest
from test_gui_oficial import OTHER, SHEET, app, button, connect, homepage, items, labels, open_send, pump  # noqa: F401
from test_oficial import FIVE, map_out
from test_oficial_envio import KEY, URL, FakeScript, half_done, shopify

from r6rounds import gui, gui_oficial, oficial_rede

NEW_URL = "https://script.google.com/macros/s/AKfycb_outro_endereco_de_mentira/exec"
OTHER_KEY = "outra_chave_de_mentira_9876543210_zyxwvutsrq"


def setup(app, **how):
    app.oficial.open_setup(**how)
    app.root.update()
    return app.oficial.setup


def said(w) -> str:
    return w.message.cget("text")


def shown(widget) -> bool:
    return bool(widget.winfo_ismapped())


@pytest.fixture(autouse=True)
def board(app, monkeypatch):
    """A área de transferência destes testes na memória: a de verdade é uma só para os testes que rodam ao mesmo tempo."""
    held = [""]

    def get():
        if not held[0]:
            raise gui_oficial.tk.TclError("CLIPBOARD selection doesn't exist or form \"STRING\" not defined")
        return held[0]

    monkeypatch.setattr(app.root, "clipboard_get", get)
    monkeypatch.setattr(app.root, "clipboard_clear", lambda: held.__setitem__(0, ""))
    monkeypatch.setattr(app.root, "clipboard_append", lambda text: held.__setitem__(0, held[0] + text))


def clipboard(app) -> str:
    try:
        return app.root.clipboard_get()
    except gui_oficial.tk.TclError:
        return ""


def put(app, text):
    app.root.clipboard_clear()
    app.root.clipboard_append(text)


def works(monkeypatch, *blocks):
    script = FakeScript(shopify(), *blocks, spare=6)
    script.home, script.data["versao"] = homepage(), 5
    connect(monkeypatch, script)
    # (a mesma implantação nos dois endereços)
    monkeypatch.setattr(oficial_rede, "_post", lambda url, body, timeout: script(URL if url == NEW_URL else url, body, timeout))
    return script


# ------------------------------------------------------------------ o que ele colou fica

def test_what_he_pasted_stays_even_when_it_is_wrong(app, monkeypatch):
    """Na 0.17.66 o link e a URL sumiam ao fechar a janela, e ele começava do zero."""
    w = setup(app)
    w.link.set(SHEET)
    w.copy_code()
    w.url.set("https://script.google.com/home/projects/abc/edit")
    w.test()
    why = said(w)
    assert "/exec" in why
    w.close()
    w = setup(app)
    assert (w.link.get(), w.url.get()) == (SHEET, "https://script.google.com/home/projects/abc/edit")
    assert said(w) == f"Da última vez: {why}" and shown(w.url_entry) and not oficial_rede.configured()
    w.url.set(NEW_URL)                                         # arrumou e fechou sem testar: o motivo já não vale
    w.close()
    w = setup(app)
    assert w.url.get() == NEW_URL and not said(w)
    w.link.set("isto não é um link")                           # também o que não é link nenhum
    w.copy_code()
    w.close()
    assert setup(app).link.get() == "isto não é um link" and "Da última vez: Esse não é o link" in said(app.oficial.setup)


def test_a_test_that_fails_keeps_the_reason_and_the_connection_that_works(app, monkeypatch, tmp_path):
    script = works(monkeypatch, half_done())
    w = setup(app, steps=True)
    w.url.set(NEW_URL)
    script.offline = True
    w.test()
    pump(app)
    assert "Não deu certo: não consegui falar com o Google" in said(w)
    w.close()
    assert oficial_rede.load_settings() == oficial_rede.Settings(URL, KEY, SHEET)
    w = setup(app)
    assert w.in_steps and w.url.get() == NEW_URL and said(w).startswith("Da última vez: Não deu certo: não consegui falar")
    script.offline = False                                     # o envio continua com a de antes, enquanto isso
    assert "120 células vazias preenchidas" in open_send(app, items(tmp_path, map_out())).head.cget("text")
    w.test()
    pump(app)
    assert said(w).startswith("Ligado!") and oficial_rede.load_settings().url == NEW_URL
    w.close()
    assert not gui._load_config()[gui_oficial.DRAFT_KEY] and not setup(app).in_steps


def test_he_can_keep_the_connection_he_had(app, monkeypatch):
    works(monkeypatch)
    w = setup(app, steps=True)
    assert not shown(w.keep_button)                            # nada mudou: não há de que desistir
    w.link.set(OTHER)
    w.copy_code()
    app.root.update()
    assert shown(w.keep_button)
    w.close()
    w = setup(app)
    w.keep_button.invoke()
    app.root.update()
    assert not w.in_steps and (w.link.get(), w.url.get()) == (SHEET, URL) and "Ficou a ligação de antes" in said(w)
    assert oficial_rede.load_settings() == oficial_rede.Settings(URL, KEY, SHEET) and not gui_oficial._pending()
    w.close()
    assert not setup(app).in_steps
    app.oficial.setup.show_steps()
    app.oficial.setup.url.set(NEW_URL)                         # só mexeu num campo: também dá para desistir
    app.root.update()
    assert shown(app.oficial.setup.keep_button)


def test_closing_the_program_keeps_the_fields(app, monkeypatch):
    w = setup(app)
    w.link.set(SHEET)
    w.url.set(NEW_URL)
    app.root.destroy()
    assert gui._load_config()[gui_oficial.DRAFT_KEY] == {"link": SHEET, "url": NEW_URL, "outro_pc": False, "motivo": ""}


@pytest.mark.parametrize("again", [False, True])
@pytest.mark.parametrize("offline", [False, True])
def test_the_window_closed_during_the_test(app, monkeypatch, offline, again):
    """A resposta vale do mesmo jeito, com a janela fechada ou aberta de novo."""
    script = works(monkeypatch)
    script.offline = offline
    w = setup(app, steps=True)
    w.url.set(NEW_URL)
    w.test()
    w.close()
    if again:
        setup(app)
    pump(app)
    assert oficial_rede.load_settings().url == (URL if offline else NEW_URL)
    w = setup(app)
    assert w.url.get() == NEW_URL and w.in_steps == (offline or again)
    assert ("não consegui falar com o Google" in said(w)) == offline
    assert again or offline or not said(w)


def test_a_config_that_does_not_save_keeps_the_fields_until_the_program_closes(app, monkeypatch):
    w = setup(app)
    w.link.set(SHEET)
    monkeypatch.setattr(gui, "_save_config", lambda data: False)
    w.copy_code()
    assert "não consegui guardar a chave" in said(w).lower() and not clipboard(app)
    w.close()
    assert setup(app).link.get() == SHEET


# ------------------------------------------------------------------ já ligado, e quando o envio para

def test_already_linked_it_opens_short(app, monkeypatch):
    works(monkeypatch)
    w = setup(app)
    assert "Este PC já está ligado" in labels(w.short) and shown(w.short) and not shown(w.steps.outer)
    short = w.win.winfo_height()
    w.test_button.invoke()
    pump(app)
    assert said(w).startswith("Ligado!") and not w.in_steps
    button(w.win, gui_oficial.STEPS_TEXT).invoke()
    app.root.update()
    assert shown(w.url_entry) and not shown(w.short) and w.win.winfo_height() > short
    w.close()
    assert not gui._load_config().get(gui_oficial.DRAFT_KEY)    # olhar os passos não deixa nada pela metade


def test_a_sending_stopped_by_the_connection_opens_the_steps(app, monkeypatch, tmp_path):
    script = works(monkeypatch, half_done())
    monkeypatch.setattr("test_oficial_envio.KEY", OTHER_KEY)   # outro PC trocou o código do Google
    window = open_send(app, items(tmp_path, map_out()))
    assert "a chave do programa não é a do script" in window.trouble.cget("text")
    assert gui_oficial.OTHER_PC_TEXT in window.trouble.cget("text")
    button(window.win, gui_oficial.SETUP_BUTTON).invoke()
    app.root.update()
    w = app.oficial.setup
    assert w.in_steps and "O último envio avisou: a chave do programa não é" in said(w)
    monkeypatch.setattr("test_oficial_envio.KEY", KEY)
    window.again_button.invoke()
    pump(app)
    assert "120 células" in window.head.cget("text") and not app.oficial.trouble
    w.close()
    assert not setup(app).in_steps
    app.oficial.setup.close()
    script.offline = True                                      # sem internet não é da ligação
    open_send(app, items(tmp_path, map_out()), key="outro")
    assert not app.oficial.trouble and not setup(app).in_steps


def test_a_sending_that_asks_for_the_new_code_opens_the_steps(app, monkeypatch, tmp_path):
    script = works(monkeypatch, half_done())
    script.data["versao"] = 2                                  # (o código de antes dos personagens)
    window = open_send(app, items(tmp_path, map_out(picks=FIVE)))
    assert "Troque o código" in window.trouble.cget("text")
    w = setup(app)
    assert w.in_steps and "O último envio avisou: os personagens" in said(w)


def test_an_old_code_found_by_the_test_shows_the_steps(app, monkeypatch):
    script = works(monkeypatch)
    script.data["versao"] = 2
    w = setup(app)
    w.test_button.invoke()
    pump(app)
    app.root.update()
    assert "Aqui mesmo, clique em Copiar o código" in said(w) and w.in_steps and shown(button(w.win, "Copiar o código"))


# ------------------------------------------------------------------ dois PCs, uma chave

def test_the_second_pc_uses_the_key_that_is_already_in_google(app, monkeypatch):
    """Copiar um código novo no 2º PC desligava o 1º: a chave dele deixava de ser a do script."""
    script = works(monkeypatch)
    gui._save_config({"oficial": {}})                          # este é o 2º PC: nunca foi ligado
    w = setup(app)
    button(w.win, gui_oficial.OTHER_PC_TEXT).invoke()
    app.root.update()
    button(w.win, "Abrir o Google Apps Script").invoke()
    assert app.opened == [oficial_rede.PROJECTS_URL]
    w.url.set(URL)
    w.test()
    assert "passo 2" in said(w) and gui_oficial.TAKE_TEXT in said(w) and not app.oficial.running
    for wrong, why in (("", "não é o código do programa"), ("um texto qualquer", "não é o código do programa"),
                       (f"const CHAVE = '{KEY}';", "não veio inteiro"),
                       (oficial_rede.script_text(SHEET, KEY) + oficial_rede.script_text(SHEET, OTHER_KEY), "não veio inteiro")):
        put(app, wrong)
        w.take_code()
        assert why in said(w) and KEY not in said(w) and not gui_oficial._pending() and clipboard(app) == wrong
    put(app, oficial_rede.script_text(SHEET, KEY).replace("\n", "\r\n"))
    button(w.win, gui_oficial.TAKE_TEXT).invoke()
    assert "Peguei o código" in said(w) and not clipboard(app) and not oficial_rede.configured()
    assert KEY not in labels(w.win) and oficial_rede.sheet_id(w.link.get()) == oficial_rede.sheet_id(SHEET)
    w.close()                                                  # fechou no meio: continua de onde parou, nos mesmos passos
    w = setup(app)
    assert w.other and w.url.get() == URL and button(w.win, gui_oficial.TAKE_TEXT) is not None
    w.test()
    pump(app)
    assert said(w).startswith("Ligado!") and oficial_rede.load_settings().key == KEY and not gui_oficial._pending()
    assert set(script.log) <= {"ler", "ler_homepage", "ler_relogio"}
    w.test()                                                   # de novo, já ligado: não pede o código outra vez
    pump(app)
    assert said(w).startswith("Ligado!")


def test_copy_the_code_carries_the_key_taken_from_the_other_pc(app, monkeypatch):
    """Este PC tinha a chave dele e pegou a do outro: atualizar o código não pode voltar à antiga, que desligaria o outro."""
    monkeypatch.setattr("test_oficial_envio.KEY", OTHER_KEY)
    works(monkeypatch)
    w = setup(app, steps=True)
    w._switch(True)
    w.test()                                                   # a chave antiga ainda está aqui, e o teste diz que não serve
    pump(app)
    assert "a chave do programa não é a do script" in said(w)
    w.url.set(NEW_URL)
    w.test()                                                   # com outra URL, sem pegar o código: manda para o passo 2
    assert "passo 2" in said(w) and not app.oficial.running
    put(app, oficial_rede.script_text(SHEET, OTHER_KEY))
    w.take_code()
    button(w.win, gui_oficial.FIRST_TEXT).invoke()
    button(w.win, "Copiar o código").invoke()
    assert OTHER_KEY in clipboard(app) and KEY not in clipboard(app)
    assert oficial_rede.load_settings().key == KEY             # a de antes só sai quando a nova passa
    w.test()
    pump(app)
    assert said(w).startswith("Ligado!") and oficial_rede.load_settings().key == OTHER_KEY
    w.copy_code()
    assert OTHER_KEY in clipboard(app)


def test_the_code_of_another_sheet_is_said(app, monkeypatch):
    works(monkeypatch)
    w = setup(app, steps=True)
    w._switch(True)
    put(app, oficial_rede.script_text(OTHER, OTHER_KEY))
    w.take_code()
    assert "não é a do link que estava aqui" in said(w) and oficial_rede.load_settings().link == SHEET
    assert oficial_rede.sheet_id(w.link.get()) == oficial_rede.sheet_id(OTHER)


# ------------------------------------------------------------------ cabe na tela

@pytest.mark.parametrize("other", [False, True])
@pytest.mark.parametrize("letter, height", [(1, 1080), (1, 768), (1.25, 768), (1.5, 768), (1.5, 1080)])
def test_the_steps_fit_or_roll_and_the_text_breaks_before_the_bar(app, monkeypatch, letter, height, other):
    app.root.tk.call("tk", "scaling", letter * 96 / 72)
    monkeypatch.setattr(gui_oficial.tk.Misc, "winfo_screenheight", lambda _self: height)
    works(monkeypatch)
    w = setup(app, steps=True)
    w._switch(other)
    w._say("Um aviso comprido. " * 20, "Err.TLabel")
    app.root.update()
    bottom = w.win.winfo_rooty() + w.win.winfo_height()
    assert w.win.winfo_height() <= height - 100
    for widget in (w.message, w.test_button, w.close_button):
        assert shown(widget) and widget.winfo_rooty() + widget.winfo_height() <= bottom
    roll = w.steps
    edge = roll.canvas.winfo_rootx() + roll.canvas.winfo_width()
    assert edge <= roll.outer.winfo_rootx() + roll.outer.winfo_width() - roll.bar.winfo_reqwidth()
    for widget in roll.inner.winfo_children():
        assert widget.winfo_rootx() + widget.winfo_width() <= edge
        assert widget not in roll.labels or widget.winfo_width() >= widget.winfo_reqwidth()      # nada cortado
    rolls = roll.inner.winfo_reqheight() > roll.canvas.winfo_height()
    assert shown(roll.bar) == rolls
    roll.canvas.yview_moveto(0)
    app.root.update()
    roll.see(w.url_entry)                                      # o campo em que ele digita sempre aparece
    app.root.update()
    top, low = w.url_entry.winfo_rooty(), w.url_entry.winfo_rooty() + w.url_entry.winfo_height()
    assert roll.canvas.winfo_rooty() <= top and low <= roll.canvas.winfo_rooty() + roll.canvas.winfo_height()


def test_nothing_of_the_connection_is_written_in_the_draft_reason(app, monkeypatch):
    works(monkeypatch)
    w = setup(app, steps=True)
    monkeypatch.setattr("test_oficial_envio.KEY", OTHER_KEY)
    w.url.set(NEW_URL)
    w.test()
    pump(app)
    kept = json.dumps(gui._load_config()[gui_oficial.DRAFT_KEY]["motivo"])
    assert kept and KEY not in kept and NEW_URL not in kept
