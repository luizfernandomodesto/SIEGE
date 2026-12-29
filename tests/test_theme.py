"""Modo claro / escuro: ícones e troca de tema na janela."""

import struct
import zlib

import numpy as np
import pytest

from r6rounds import theme


def _decode_png(data: bytes) -> np.ndarray:
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, idat, size = 8, b"", None
    while pos < len(data):
        length, tag = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        assert struct.unpack(">I", data[pos + 8 + length:pos + 12 + length])[0] == zlib.crc32(tag + body)
        if tag == b"IHDR":
            size = struct.unpack(">II", body[:8])
        elif tag == b"IDAT":
            idat += body
        pos += 12 + length
    w, h = size
    raw = zlib.decompress(idat)
    rows = [raw[y * (w * 4 + 1) + 1:(y + 1) * (w * 4 + 1)] for y in range(h)]
    return np.frombuffer(b"".join(rows), np.uint8).reshape(h, w, 4)


@pytest.mark.parametrize("kind", ["moon", "sun"])
def test_icons_are_transparent_pngs_in_the_given_color(kind):
    img = _decode_png(theme.icon_png(kind, 24, "#f6c343"))
    assert img.shape == (24, 24, 4)
    assert img[0, 0, 3] == 0 and img[-1, -1, 3] == 0            # cantos transparentes
    assert (img[..., 3] == 255).sum() > 20                       # desenho de verdade
    assert {tuple(px) for px in img[img[..., 3] > 0][:, :3]} == {(0xF6, 0xC3, 0x43)}


def test_moon_and_sun_look_different():
    moon = _decode_png(theme.icon_png("moon", 24, "#000000"))[..., 3]
    sun = _decode_png(theme.icon_png("sun", 24, "#000000"))[..., 3]
    assert sun[12, 12] == 255                                    # sol: centro cheio
    assert moon[6, 18] == 0 and moon[18, 6] == 255               # lua: recorte em cima à direita


def test_dark_palette_has_readable_text():
    def luminance(color):
        c = np.array([int(color[i:i + 2], 16) for i in (1, 3, 5)]) / 255
        c = np.where(c <= 0.03928, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]

    def contrast(a, b):
        hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
        return (hi + 0.05) / (lo + 0.05)

    d = theme.DARK
    for color in (d.fg, d.muted, d.ok, d.err):
        assert contrast(color, d.bg) >= 4.5, color
    assert contrast(d.fg, d.surface) >= 4.5 and contrast(d.fg, d.raised) >= 4.5


def test_window_switches_between_light_and_dark(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    from r6rounds import gui

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        app = gui.build(root)
        root.update()
        light_theme = app.style.theme_use()
        log_bg = app.log_box.cget("background")
        assert not app.dark
        app.toggle_theme()
        root.update()
        assert app.dark and app.style.theme_use() == "clam"
        assert app.log_box.cget("background") == theme.DARK.surface
        assert str(app.table_canvas.cget("background")) == theme.DARK.bg
        assert gui._load_config()["dark_mode"] is True               # lembra na próxima abertura
        app.toggle_theme()
        root.update()
        assert not app.dark and app.style.theme_use() == light_theme
        assert app.log_box.cget("background") == log_bg              # cores originais de volta
        assert gui._load_config()["dark_mode"] is False
    finally:
        root.destroy()


def test_window_opens_in_dark_mode_when_saved(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    from r6rounds import gui

    gui._save_config({"dark_mode": True})
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        app = gui.build(root)
        root.update()
        assert app.dark and app.style.theme_use() == "clam"
    finally:
        root.destroy()


def test_dark_mode_keeps_the_window_proportions(tmp_path, monkeypatch):
    """Trocar de modo não muda a proporção da janela: no escuro (tema "clam"), botões, campos
    e caixas ficavam mais altos, e a fila e o "Analisar fila" desciam (cada linha uns 6 px)."""
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    from r6rounds import gui

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        app = gui.build(root)
        for i in range(12):
            app.add_row(f"https://www.youtube.com/live/video{i}")

        def measure():
            for _ in range(3):
                root.update()
            sizes = theme.sizes(app.style)
            # (a janela inteira: a moldura das abas muda de um tema para o outro, e a página desconta o que ela ocupa)
            return sizes, app._row_height(), root.winfo_reqwidth(), root.winfo_reqheight()

        light = measure()
        app.toggle_theme()
        dark = measure()
        assert app.dark
        # (sobra um pouco onde a folga já é zero, como na caixa de número com as setas)
        for name, (w, h) in light[0].items():
            dw, dh = dark[0][name]
            assert abs(dw - w) <= 3 and abs(dh - h) <= 3, name
        assert abs(dark[1] - light[1]) <= 1                           # linha da fila (antes: +6 px)
        assert abs(dark[2] - light[2]) <= 8 and abs(dark[3] - light[3]) <= 8
        app.toggle_theme()
        app.toggle_theme()                                            # de novo: o mesmo tamanho
        assert measure() == dark
    finally:
        root.destroy()


def test_dark_checkbox_is_a_box_with_a_tick_not_an_x():
    """No modo escuro, a caixa de marcar do "clam" mostrava um X; agora é o quadradinho com ✓,
    como a do Windows no modo claro."""
    on = _decode_png(theme.check_png(13, "#4c8df6", "#4c8df6", "#ffffff"))
    off = _decode_png(theme.check_png(13, "#2a2c30", "#a0a3aa", None))
    assert on.shape[0] == 13 and on.shape[1] > 13 and (on[:, 13:, 3] == 0).all()   # folga até o texto
    white = (on[..., :3].min(axis=2) > 230) & (on[..., 3] == 255)
    assert white.sum() >= 8
    rows, cols = np.nonzero(white)
    # ✓: a perna curta desce da esquerda até embaixo e a longa sobe até a direita (um X teria os 4 cantos)
    assert white[2:5, 2:5].sum() == 0 and white[2:5, 9:12].sum() > 0 and white[9:12, 2:5].sum() == 0
    assert cols.min() <= 5 and cols.max() >= 8 and rows.max() >= 8
    assert not ((off[..., :3].min(axis=2) > 230) & (off[..., 3] > 0)).any()          # desmarcada: vazia
    assert off[6, 6, 3] == 255 and tuple(off[6, 6, :3]) == (0x2A, 0x2C, 0x30)


def test_dark_mode_uses_the_tick_checkbox(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    from r6rounds import gui

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        app = gui.build(root)
        root.update()

        def elements(layout):
            for name, opts in layout:
                yield name
                yield from elements(opts.get("children", []))

        assert theme.CHECK_ELEMENT not in elements(app.style.layout("TCheckbutton"))
        app.toggle_theme()
        app.toggle_theme()
        app.toggle_theme()
        root.update()
        assert app.dark
        assert theme.CHECK_ELEMENT in list(elements(app.style.layout("TCheckbutton")))
        assert "Checkbutton.indicator" not in list(elements(app.style.layout("TCheckbutton")))
    finally:
        root.destroy()
