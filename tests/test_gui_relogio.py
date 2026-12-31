"""O botão "Relógio das kills" e a janela dele, com lives de verdade (``test_relogio_lives``). Sem tela (sem DISPLAY), estes testes
são pulados."""

from __future__ import annotations

import threading
import time

import pytest
from test_relogio_lives import GRID, ONE, SEEN, clocks, near, put

from r6rounds import gui, gui_relogio, relogio, relogio_lives, report


@pytest.fixture
def app(monkeypatch, tmp_path):
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path / "config"))
    monkeypatch.chdir(tmp_path)
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela para abrir a janela")
    root.tk.call("tk", "scaling", 96 / 72)            # a letra do Windows a 100%, em qualquer tela
    app = gui.build(root)
    app.opened = []
    monkeypatch.setattr(gui, "open_path", app.opened.append)
    yield app
    try:
        root.destroy()
    except tk.TclError:                               # o teste já fechou o programa
        pass


def pump(app, until, limit=60.0):
    end = time.monotonic() + limit
    while not until():
        app.root.update()
        assert time.monotonic() < end, "a janela não terminou a tempo"
        time.sleep(0.005)
    app.root.update()


def click(app, monkeypatch, folder):
    """O clique no botão de verdade, com a pasta já escolhida."""
    monkeypatch.setattr(gui_relogio.filedialog, "askdirectory", lambda **_: str(folder))
    button = _button(app.root, gui_relogio.TITLE)
    button.invoke()
    return app.clock.window


def _button(widget, text):
    if widget.winfo_class() == "TButton" and widget.cget("text") == text:
        return widget
    return next((found for child in widget.winfo_children() if (found := _button(child, text)) is not None), None)


def shown(button) -> bool:
    return bool(button.winfo_manager())


def test_the_button_makes_the_sheet_of_the_folder_and_opens_it(app, monkeypatch, tmp_path):
    put(tmp_path / "conjunto", ONE)
    (put(tmp_path / "conjunto", GRID) / "caixa_preta.zip").unlink()
    window = click(app, monkeypatch, tmp_path / "conjunto")
    assert app.clock.running and window.close_button.cget("text") == "Cancelar" and not shown(window.open_button)
    seen = set()
    pump(app, lambda: seen.add(window.step.cget("text")) or not app.clock.running)
    path = tmp_path / "conjunto" / relogio_lives.SHEET
    pump(app, lambda: app.opened)
    assert app.opened == [path]
    near(clocks(path, "CYCLOPS", 1), SEEN[ONE])
    text = window.head.cget("text")
    assert "7 de 17 kills e mortes" in text and f"Sem a caixa-preta (1 live, tudo com \"?\"): {GRID}." in text
    assert any("lendo o relógio na caixa-preta" in x for x in seen)
    assert window.close_button.cget("text") == "Fechar" and shown(window.open_button) and not shown(window.again_button)
    assert not window.bar_box.winfo_manager() and text.splitlines()[0] in app.log_box.get("1.0", "end")
    window.open_button.invoke()
    assert app.opened == [path, path]
    window.close_button.invoke()
    assert not window.win.winfo_exists()


def test_cancel_and_try_again(app, monkeypatch, tmp_path):
    put(tmp_path / "conjunto", ONE)
    reading, go, real = threading.Event(), threading.Event(), relogio.from_box

    def slow(box, tell):
        reading.set()
        go.wait(30)
        return real(box, tell)
    monkeypatch.setattr(relogio, "from_box", slow)
    window = click(app, monkeypatch, tmp_path / "conjunto")
    pump(app, reading.is_set)
    assert click(app, monkeypatch, tmp_path) is window                       # (andando, o botão só mostra a janela)
    window.close_button.invoke()
    app.root.update()
    assert window.step.cget("text") == "Cancelando..." and window.close_button.instate(["disabled"])
    go.set()
    pump(app, lambda: not app.clock.running)
    assert window.head.cget("text") == gui_relogio.CANCELLED and not (tmp_path / "conjunto" / relogio_lives.SHEET).exists()
    assert shown(window.again_button) and not app.opened
    window.again_button.invoke()
    pump(app, lambda: app.opened)
    assert "7 de 7 kills e mortes" in window.head.cget("text")


def test_the_sheet_open_in_excel_can_be_tried_again(app, monkeypatch, tmp_path):
    put(tmp_path / "conjunto", ONE)
    real = report.write_clock_sheet

    def locked(*_):
        raise PermissionError(13, "em uso")
    monkeypatch.setattr(report, "write_clock_sheet", locked)
    window = click(app, monkeypatch, tmp_path / "conjunto")
    pump(app, lambda: not app.clock.running)
    assert "aberta no Excel" in window.head.cget("text") and shown(window.again_button) and not app.opened
    monkeypatch.setattr(report, "write_clock_sheet", real)
    monkeypatch.setattr(relogio_lives, "make", lambda *_: pytest.fail("leu as lives de novo"))     # (só faltava gravar)
    window.again_button.invoke()
    pump(app, lambda: app.opened)
    assert "7 de 7 kills e mortes" in window.head.cget("text")


def test_the_sheet_already_open_in_excel_is_said_at_once(app, monkeypatch, tmp_path):
    put(tmp_path / "conjunto", ONE)
    locked = tmp_path / "conjunto" / relogio_lives.SHEET
    locked.mkdir()                                                       # (o que não deixa gravar, aqui, é uma pasta com o nome dela)
    window = click(app, monkeypatch, tmp_path / "conjunto")
    pump(app, lambda: not app.clock.running)
    assert "aberta no Excel" in window.head.cget("text") and shown(window.again_button)
    locked.rmdir()
    window.again_button.invoke()
    pump(app, lambda: app.opened)
    assert "7 de 7 kills e mortes" in window.head.cget("text")


def test_cancel_while_the_last_live_ends(app, monkeypatch, tmp_path):
    """Cancelar enquanto as kills da última live são refeitas (uns 10 s numa live inteira) gravava e abria a planilha assim mesmo."""
    from r6rounds import readings

    put(tmp_path / "conjunto", ONE)
    working, go, real = threading.Event(), threading.Event(), readings.replay

    def slow(data):
        working.set()
        go.wait(30)
        return real(data)
    monkeypatch.setattr(readings, "replay", slow)
    window = click(app, monkeypatch, tmp_path / "conjunto")
    pump(app, working.is_set)
    window.close_button.invoke()
    go.set()
    pump(app, lambda: not app.clock.running)
    assert window.head.cget("text") == gui_relogio.CANCELLED and not (tmp_path / "conjunto" / relogio_lives.SHEET).exists()


def test_the_buttons_stay_in_a_window_with_a_long_text(app, monkeypatch, tmp_path):
    """Uma pasta com muitas lives com problema: o texto não empurra os botões para fora da janela."""
    lives = [relogio_lives.Live(f"vs_ADVERSARIO_12_{n:02d}_STATS_abcdefghijk", how, "a caixa-preta dela está estragada" if not how else "", 10, 0)
             for how in ("", relogio_lives.NO_BOX, relogio_lives.PHOTOS, relogio_lives.NO_KILLS) for n in range(30)]
    monkeypatch.setattr(relogio_lives, "make", lambda *_: relogio_lives.Result(tmp_path / "x.xlsx", lives, True))
    window = click(app, monkeypatch, tmp_path)
    pump(app, lambda: app.opened)
    app.root.update()
    for button in (window.open_button, window.close_button):
        assert button.winfo_ismapped()
        bottom = button.winfo_rooty() + button.winfo_height()
        assert bottom <= window.win.winfo_rooty() + window.win.winfo_height()
        assert button.winfo_height() >= button.winfo_reqheight()


def test_nothing_chosen_an_empty_folder_and_an_error_of_the_program(app, monkeypatch, tmp_path):
    assert click(app, monkeypatch, "") is None
    empty = tmp_path / "vazia"
    empty.mkdir()
    window = click(app, monkeypatch, empty)
    pump(app, lambda: not app.clock.running)
    assert "Não achei nenhuma live analisada" in window.head.cget("text") and not shown(window.again_button)

    def boom(*_):
        raise ValueError("quebrou")
    monkeypatch.setattr(relogio_lives, "make", boom)
    window = click(app, monkeypatch, empty)
    pump(app, lambda: not app.clock.running)
    assert "Erro do programa (ValueError)" in window.head.cget("text") and "quebrou" in app.log_box.get("1.0", "end")


def test_the_dark_mode_and_the_long_lists(app, monkeypatch, tmp_path):
    lives = [relogio_lives.Live(f"live {n:02d}", relogio_lives.NO_BOX, "", 10, 0) for n in range(40)]
    result = relogio_lives.Result(tmp_path / "x.xlsx", lives, True)
    monkeypatch.setattr(relogio_lives, "make", lambda *_: result)
    window = click(app, monkeypatch, tmp_path)
    pump(app, lambda: app.opened)
    text = window.head.cget("text")
    assert "live 11 e mais 28 (a lista está no registro)" in text and "live 12" not in text
    assert "live 39" in app.log_box.get("1.0", "end")
    app.apply_theme(True)
    assert str(window.win.cget("background")) == app.palette.bg


def test_closing_the_program_stops_the_work(app, monkeypatch, tmp_path):
    put(tmp_path / "conjunto", ONE)
    click(app, monkeypatch, tmp_path / "conjunto")
    panel = app.clock
    app.root.destroy()
    assert panel.stop.is_set()
    worker = next((t for t in threading.enumerate() if t.name == "relogio"), None)
    if worker is not None:
        worker.join(30)
        assert not worker.is_alive()


def test_a_swallowed_error_is_said_in_the_log_of_the_window(app, tmp_path):
    """O erro que não para o trabalho (``relogio_lives._warn``) sai no registro da janela e no registro.txt, venha de que thread vier."""
    folder = put(tmp_path / "conjunto", GRID)
    app.log_path = tmp_path / "registro.txt"
    (folder / relogio_lives.readings.FILE).write_bytes(b"estragado")
    thread = threading.Thread(target=relogio_lives.kept, args=(report.read_sheet(folder / "planilha.xlsx"), folder))
    thread.start()
    pump(app, lambda: "Atenção" in app.log_box.get("1.0", "end"))
    thread.join()
    text = app.log_path.read_text(encoding="utf-8")
    assert GRID in text and "BadGzipFile" in text and text.count("Atenção") == 1
