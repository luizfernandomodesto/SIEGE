"""Modo claro / modo escuro da janela.

O tema claro é o do Windows ("vista"), como sempre foi. O escuro usa o tema
"clam" do Tk, que deixa trocar todas as cores, com os tamanhos medidos no tema
claro (botões, campos, caixas de escolha...), para a janela não mudar de
proporção ao trocar de modo. Os poucos elementos que não são
do ttk (área de log, áreas com rolagem, lista aberta das caixas de escolha) são
pintados à mão e voltam às cores originais no modo claro. No Windows, a barra
de título também fica escura. A caixa de marcar do "clam" (marcada com um X) é
trocada por um quadradinho com ✓ desenhado aqui, como a do Windows.

Os ícones (lua no modo claro, sol no escuro) são desenhados aqui mesmo, sem
depender de fonte com esses símbolos.
"""

from __future__ import annotations

import base64
import os
import struct
import zlib
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Palette:
    dark: bool
    muted: str          # textos de ajuda
    ok: str             # "Pronto ✓", ACERTOU
    err: str            # "Erro", ERROU
    icon: str           # cor do ícone do botão de tema
    warn: str = "#e07000"        # "conferir" (a bola laranja do Objetivo)
    bg: str | None = None        # None = cores originais do tema claro
    surface: str | None = None   # campos de texto, log
    raised: str | None = None    # botões
    hover: str | None = None
    pressed: str | None = None
    border: str | None = None
    fg: str | None = None
    disabled: str | None = None
    accent: str | None = None


LIGHT = Palette(dark=False, muted="#6e6e73", ok="#1f9d55", err="#d64545", icon="#4a4f5c")
DARK = Palette(
    dark=True, muted="#a0a3aa", ok="#4cc27a", err="#ff6b6b", icon="#f6c343", warn="#ff9f43",
    bg="#1f2023", surface="#2a2c30", raised="#33363b", hover="#3d4046", pressed="#474a51",
    border="#45484e", fg="#e8e8ea", disabled="#6c6f76", accent="#4c8df6",
)


def palette(dark: bool) -> Palette:
    return DARK if dark else LIGHT


# Estilos cujo tamanho o modo escuro copia do claro: (estilo, widget, opções do recorte de medida).
# O "clam" tem bordas e folgas maiores que o tema do Windows: sem isso, cada linha da fila ficava uns
# 6 px mais alta no modo escuro, e a janela mudava de proporção ao trocar de modo.
SIZED = (("TButton", "Button", {"text": "Arquivo..."}),
         ("Icon.TButton", "Button", {"text": "x"}),
         ("Run.TButton", "Button", {"text": "Analisar fila"}),
         ("TEntry", "Entry", {"width": 10}),
         ("TCombobox", "Combobox", {"width": 10}),
         ("TSpinbox", "Spinbox", {"width": 4}),
         ("TCheckbutton", "Checkbutton", {"text": "x"}))
# Opções copiadas do tema claro como estão (a largura mínima dos botões; o título das molduras na
# borda, como no Windows, e não acima dela), com o valor do Tk quando o tema claro não muda a opção.
COPIED = {("TButton", "width"): None,
          ("TLabelframe", "labeloutside"): False, ("TLabelframe", "labelmargins"): (8, 0, 8, 0)}
TAB_PADDING = (12, 3)              # a folga do texto de cada aba no modo escuro
_LIGHT: dict[str, dict] = {}       # tema claro -> tamanhos medidos nele
_CLAM: dict[tuple[str, str], object] = {}   # (estilo, opção) -> valor original no "clam"


def apply_styles(style, dark: bool, light_theme: str) -> Palette:
    """Troca o tema do ttk e (re)configura os estilos do programa. Devolve as cores."""
    pal = palette(dark)
    if dark and light_theme not in _LIGHT:
        style.theme_use(light_theme)
        _own_styles(style, LIGHT)
        _LIGHT[light_theme] = {"sizes": sizes(style),
                               "copied": {key: style.lookup(*key) for key in COPIED}}
    style.theme_use("clam" if dark else light_theme)
    if dark:
        _dark_ttk(style, pal)
    _own_styles(style, pal)
    if dark:
        _match_sizes(style, _LIGHT[light_theme])
    return pal


def sizes(style, *only: str) -> dict[str, tuple[int, int]]:
    """O tamanho (largura, altura) de cada estilo de ``SIZED`` (ou só de ``only``) no tema atual."""
    from tkinter import ttk

    out = {}
    for name, widget, options in SIZED:
        if only and name not in only:
            continue
        probe = getattr(ttk, widget)(style.master, style=name, **options)
        out[name] = (probe.winfo_reqwidth(), probe.winfo_reqheight())
        probe.destroy()
    return out


def _ints(tk, value) -> list[int]:
    if value is None or value == "":
        return []
    items = value if isinstance(value, (tuple, list)) else tk.splitlist(str(value))
    return [int(round(float(str(v)))) for v in items]


def _match_sizes(style, light: dict) -> None:
    """Acerta a folga interna (padding) de cada estilo do "clam" para ele ficar do tamanho
    que tem no tema claro (``COPIED`` vai copiado antes). Parte sempre do "clam" original,
    então dá o mesmo resultado a cada troca de modo."""
    for (name, option), value in _CLAM.items():
        style.configure(name, **{option: value})
    for (name, option), value in light["copied"].items():
        value = COPIED[name, option] if value == "" else value
        if value is not None:
            _set(style, name, option, value)
    _pad_to(style, light["sizes"])
    # sem folga para tirar, a caixa de número ainda pode ficar mais alta: as setas dela encolhem
    arrows = _ints(style.tk, style.lookup("TSpinbox", "arrowsize"))
    size = arrows[0] if arrows else 10
    while size > 7 and sizes(style, "TSpinbox")["TSpinbox"][1] > light["sizes"]["TSpinbox"][1]:
        size -= 1
        _set(style, "TSpinbox", "arrowsize", size)
    _pad_to(style, light["sizes"])


def _pad_to(style, target: dict[str, tuple[int, int]]) -> None:
    now = sizes(style)
    for name, (w, h) in target.items():
        dw, dh = w - now[name][0], h - now[name][1]
        if not (dw or dh):
            continue
        pad = _ints(style.tk, style.lookup(name, "padding")) or [0]
        pad = (pad * 4)[:4] if len(pad) == 1 else (pad * 2)[:4] if len(pad) == 2 else (pad + [pad[1]])[:4]
        left, top, right, bottom = pad
        _set(style, name, "padding", (max(0, left + dw // 2), max(0, top + dh // 2),
                                      max(0, right + dw - dw // 2), max(0, bottom + dh - dh // 2)))


def _set(style, name: str, option: str, value) -> None:
    """Muda uma opção do "clam", guardando antes o valor original dele (``_CLAM``)."""
    _CLAM.setdefault((name, option), style.lookup(name, option))
    style.configure(name, **{option: value})


def _own_styles(style, pal: Palette) -> None:
    """Estilos próprios do programa: valem por tema, então são refeitos a cada troca."""
    style.configure("Title.TLabel", font=("Segoe UI", 15, "bold"))
    style.configure("Muted.TLabel", foreground=pal.muted)
    style.configure("Head.TLabel", foreground=pal.muted, font=("Segoe UI", 9, "bold"))
    style.configure("Map.TLabel", font=("Segoe UI", 10, "bold"))
    style.configure("Run.TButton", font=("Segoe UI", 10, "bold"), padding=(18, 6))
    style.configure("Ok.TLabel", foreground=pal.ok)
    style.configure("Err.TLabel", foreground=pal.err)
    style.configure("Link.TLabel", foreground=pal.accent or "#0067c0")
    style.configure("Hit.TLabel", foreground=pal.ok, font=("Segoe UI", 10, "bold"))
    style.configure("Miss.TLabel", foreground=pal.err, font=("Segoe UI", 10, "bold"))
    style.configure("Warn.TLabel", foreground=pal.warn, font=("Segoe UI", 10, "bold"))
    # ✔ / ✘ da conferência com o gabarito (tabelinha W/L e Bans nos resultados)
    style.configure("HitMark.TLabel", foreground=pal.ok, font=("Segoe UI Symbol", 12, "bold"))
    style.configure("MissMark.TLabel", foreground=pal.err, font=("Segoe UI Symbol", 12, "bold"))
    style.configure("WarnMark.TLabel", foreground=pal.warn, font=("Segoe UI Symbol", 12, "bold"))
    style.configure("Icon.TButton", padding=(6, 3))
    # (a altura da linha das tabelas é fixa no ttk: sem isto, com a letra maior o texto sai cortado)
    from tkinter import font as tkfont

    line = tkfont.nametofont("TkDefaultFont", root=style.master).metrics("linespace")
    style.configure("Treeview", rowheight=line + 7)
    style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"))


def _dark_ttk(style, p: Palette) -> None:
    flat = dict(bordercolor=p.border, lightcolor=p.raised, darkcolor=p.raised)
    style.configure(".", background=p.bg, foreground=p.fg, fieldbackground=p.surface, troughcolor=p.surface,
                    bordercolor=p.border, lightcolor=p.bg, darkcolor=p.bg, selectbackground=p.accent,
                    selectforeground="#ffffff", insertcolor=p.fg, focuscolor=p.accent)
    style.map(".", foreground=[("disabled", p.disabled)], background=[("disabled", p.bg)])
    style.configure("TButton", background=p.raised, foreground=p.fg, **flat)
    style.map("TButton", background=[("disabled", p.bg), ("pressed", p.pressed), ("active", p.hover)],
              foreground=[("disabled", p.disabled)],
              bordercolor=[("focus", p.accent)])
    field = dict(fieldbackground=p.surface, foreground=p.fg, insertcolor=p.fg, bordercolor=p.border,
                 lightcolor=p.surface, darkcolor=p.surface)
    field_map = dict(fieldbackground=[("disabled", p.bg), ("readonly", p.surface)],
                     foreground=[("disabled", p.disabled)],
                     bordercolor=[("focus", p.accent)], lightcolor=[("focus", p.accent)])
    style.configure("TEntry", **field)
    style.map("TEntry", **field_map)
    style.configure("TCombobox", background=p.raised, arrowcolor=p.fg, **field)
    style.map("TCombobox", **field_map, background=[("pressed", p.pressed), ("active", p.hover)],
              selectbackground=[("readonly", p.surface)], selectforeground=[("readonly", p.fg)])
    style.configure("TSpinbox", background=p.raised, arrowcolor=p.fg, **field)
    style.map("TSpinbox", **field_map, background=[("pressed", p.pressed), ("active", p.hover)])
    style.configure("TCheckbutton", background=p.bg, foreground=p.fg)
    style.map("TCheckbutton", background=[("active", p.bg)])
    _check_indicator(style, p)
    style.configure("TScrollbar", background=p.raised, troughcolor=p.bg, arrowcolor=p.fg, gripcount=0, **flat)
    style.map("TScrollbar", background=[("pressed", p.pressed), ("active", p.hover)])
    style.configure("TProgressbar", background=p.accent, troughcolor=p.surface, bordercolor=p.border,
                    lightcolor=p.accent, darkcolor=p.accent)
    style.configure("TLabelframe", background=p.bg, bordercolor=p.border, lightcolor=p.bg, darkcolor=p.bg)
    style.configure("TLabelframe.Label", background=p.bg, foreground=p.fg)
    style.configure("ComboboxPopdownFrame", bordercolor=p.border)
    style.configure("Treeview", background=p.surface, fieldbackground=p.surface, foreground=p.fg,
                    bordercolor=p.border, lightcolor=p.border, darkcolor=p.border)
    style.map("Treeview", background=[("selected", p.accent)], foreground=[("selected", "#ffffff")])
    style.configure("Treeview.Heading", background=p.raised, foreground=p.fg, relief="flat", **flat)
    style.map("Treeview.Heading", background=[("active", p.hover)])
    # As abas (0.17.62): a escolhida fica da cor da janela, com o texto claro; as outras, mais apagadas. A folga é a
    # mesma na escolhida e nas outras (no "clam" a escolhida cresce, e o texto das abas pulava ao trocar de aba).
    style.configure("TNotebook", background=p.bg, bordercolor=p.border, lightcolor=p.bg, darkcolor=p.bg,
                    tabmargins=(0, 2, 0, 0))
    style.configure("TNotebook.Tab", background=p.surface, foreground=p.muted, bordercolor=p.border,
                    lightcolor=p.surface, darkcolor=p.surface, padding=TAB_PADDING)
    style.map("TNotebook.Tab", background=[("selected", p.bg), ("active", p.hover)],
              foreground=[("selected", p.fg), ("active", p.fg)],
              lightcolor=[("selected", p.bg), ("active", p.hover)], padding=[("selected", TAB_PADDING)])


CHECK_ELEMENT = "R6.Checkbutton.indicator"


def _check_indicator(style, p: Palette) -> None:
    """A caixa de marcar do modo escuro: quadradinho com ✓, como a do Windows no modo claro.
    A do "clam" marca com um X. Desenhada aqui (imagens) e posta no lugar da do "clam"."""
    import tkinter as tk

    if CHECK_ELEMENT not in style.element_names():
        master = style.master
        size = max(13, round(13 * master.winfo_fpixels("1i") / 96))   # 13 px a 100%, como no Windows
        hover_on = _mix(p.accent, "#ffffff", 0.18)
        looks = {"off": (p.surface, p.muted, None), "off_hover": (p.surface, p.accent, None),
                 "on": (p.accent, p.accent, "#ffffff"), "on_hover": (hover_on, hover_on, "#ffffff"),
                 "off_disabled": (p.bg, p.disabled, None), "on_disabled": (p.disabled, p.disabled, p.bg)}
        images = {name: tk.PhotoImage(master=master, data=base64.b64encode(check_png(size, *look)).decode("ascii"))
                  for name, look in looks.items()}
        master._r6_check_images = images            # as imagens somem se ninguém guardar
        style.element_create(CHECK_ELEMENT, "image", images["off"],
                             ("disabled", "selected", images["on_disabled"]), ("disabled", images["off_disabled"]),
                             ("active", "selected", images["on_hover"]), ("selected", images["on"]),
                             ("active", images["off_hover"]), sticky="")
    style.layout("TCheckbutton", _swap_element(style.layout("TCheckbutton"), "Checkbutton.indicator",
                                               CHECK_ELEMENT))


def _swap_element(layout, old: str, new: str):
    return [(new if name == old else name,
             {**opts, "children": _swap_element(opts["children"], old, new)} if "children" in opts else opts)
            for name, opts in layout]


def _mix(a: str, b: str, t: float) -> str:
    ca, cb = ([int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in (a, b))
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(ca, cb))


def check_png(size: int, fill: str, border: str, mark: str | None) -> bytes:
    """PNG da caixa de marcar: quadrado de cantos arredondados com ✓ (``mark``) ou vazio (``None``).
    Sobra uma faixa transparente à direita, a distância até o texto."""
    gap = max(3, round(size * 0.3))
    sub = 4
    n = size * sub
    y, x = (np.mgrid[0:n, 0:n] + 0.5) / n * size      # coordenadas em pixels
    r = size * 0.2
    inner = 1.0                                       # espessura da borda: 1 px

    def rounded(lo: float, hi: float, radius: float):
        cx, cy = np.clip(x, lo + radius, hi - radius), np.clip(y, lo + radius, hi - radius)
        return (x - cx) ** 2 + (y - cy) ** 2 <= radius ** 2

    outer = rounded(0, size, r)
    body = rounded(inner, size - inner, max(r - inner, 0.5))
    tick = np.zeros_like(outer)
    if mark:
        pts = [(0.25, 0.52), (0.43, 0.70), (0.76, 0.32)]
        width = size * 0.075
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            ax, ay, bx, by = ax * size, ay * size, bx * size, by * size
            dx, dy = bx - ax, by - ay
            t = np.clip(((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy), 0, 1)
            tick |= (x - ax - t * dx) ** 2 + (y - ay - t * dy) ** 2 <= width ** 2
    rgb = np.zeros((n, n, 3))
    for layer, color in ((outer, border), (body, fill), (tick & body, mark)):
        if color:
            rgb[layer] = [int(color[i:i + 2], 16) for i in (1, 3, 5)]

    def down(a):
        return a.reshape(size, sub, size, sub, *a.shape[2:]).mean(axis=(1, 3))

    alpha = down(outer.astype(float))
    color = down(rgb * outer[..., None]) / np.maximum(alpha, 1e-9)[..., None]
    rgba = np.zeros((size, size + gap, 4), np.uint8)
    rgba[:, :size, :3] = np.round(np.clip(color, 0, 255)).astype(np.uint8)
    rgba[:, :size, 3] = np.round(alpha * 255).astype(np.uint8)
    return _png(rgba)


# --------------------------------------------------------------------------
# Elementos que não são do ttk
# --------------------------------------------------------------------------

_ORIGINAL: dict[str, dict[str, str]] = {}


def recolor(tkapp, path: str, options: dict[str, str] | None) -> None:
    """Muda opções de cor de um widget (pelo caminho do Tk). ``None`` = volta às originais."""
    saved = _ORIGINAL.setdefault(path, {})
    try:
        if options is None:
            for key, value in saved.items():
                tkapp.call(path, "configure", "-" + key, value)
            return
        for key, value in options.items():
            if key not in saved:
                saved[key] = str(tkapp.call(path, "cget", "-" + key))
            tkapp.call(path, "configure", "-" + key, value)
    except Exception:  # noqa: BLE001 - widget que já foi destruído etc.
        pass


def text_colors(p: Palette) -> dict[str, str] | None:
    if not p.dark:
        return None
    return dict(background=p.surface, foreground=p.fg, insertbackground=p.fg, selectbackground=p.accent,
                selectforeground="#ffffff", highlightbackground=p.border, highlightcolor=p.accent,
                relief="flat", borderwidth="0", highlightthickness="1")


def listbox_colors(p: Palette) -> dict[str, str] | None:
    if not p.dark:
        return None
    return dict(background=p.surface, foreground=p.fg, selectbackground=p.accent, selectforeground="#ffffff")


def combobox_listbox(combo) -> str | None:
    """Caminho da lista que abre embaixo da caixa de escolha (criada na hora, se preciso)."""
    try:
        return str(combo.tk.call("ttk::combobox::PopdownWindow", str(combo))) + ".f.l"
    except Exception:  # noqa: BLE001
        return None


def set_title_bar(root, dark: bool) -> bool:
    """Barra de título escura no Windows 10/11 (nas versões que permitem)."""
    if os.name != "nt":
        return False
    import ctypes

    try:
        root.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id()) or root.winfo_id()
        value = ctypes.c_int(1 if dark else 0)
        # 20 = DWMWA_USE_IMMERSIVE_DARK_MODE; 19 nas versões antigas do Windows 10
        done = any(ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(value),
                                                              ctypes.sizeof(value)) == 0 for attr in (20, 19))
        # redesenha a moldura já (SWP_NOSIZE|NOMOVE|NOZORDER|NOACTIVATE|FRAMECHANGED)
        ctypes.windll.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x37)
        return done
    except Exception:  # noqa: BLE001
        return False


# --------------------------------------------------------------------------
# Ícones
# --------------------------------------------------------------------------

def icon_png(kind: str, size: int, color: str) -> bytes:
    """PNG (fundo transparente) de uma lua (``"moon"``) ou de um sol (``"sun"``)."""
    sub = 4                                     # amostras por pixel: bordas suaves
    n = size * sub
    y, x = (np.mgrid[0:n, 0:n] + 0.5) / n       # coordenadas de 0 a 1
    if kind == "moon":
        lit = (x - 0.5) ** 2 + (y - 0.5) ** 2 <= 0.40 ** 2
        shadow = (x - 0.70) ** 2 + (y - 0.34) ** 2 <= 0.33 ** 2
        shape = lit & ~shadow
    elif kind == "sun":
        cx = cy = 0.5
        shape = (x - cx) ** 2 + (y - cy) ** 2 <= 0.19 ** 2
        for k in range(8):
            a = k * np.pi / 4
            dx, dy = np.cos(a), np.sin(a)
            ax, ay = cx + 0.31 * dx, cy + 0.31 * dy          # raio: segmento de 0,31 a 0,44
            t = np.clip((x - ax) * dx + (y - ay) * dy, 0, 0.13)
            shape |= (x - ax - t * dx) ** 2 + (y - ay - t * dy) ** 2 <= 0.045 ** 2
    else:
        raise ValueError(kind)
    alpha = shape.reshape(size, sub, size, sub).mean(axis=(1, 3))
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    rgba = np.zeros((size, size, 4), np.uint8)
    rgba[..., 0], rgba[..., 1], rgba[..., 2] = r, g, b
    rgba[..., 3] = np.round(alpha * 255).astype(np.uint8)
    return _png(rgba)


def icon_image(kind: str, size: int, color: str, master=None):
    import tkinter as tk

    return tk.PhotoImage(master=master, data=base64.b64encode(icon_png(kind, size, color)).decode("ascii"))


def mark_png(kind: str, size: int, color: str) -> bytes:
    """PNG (fundo transparente) da marca de uma linha da aba "Alertas": uma bola (``"dot"``: o alerta por ver, na cor do
    nível dele) ou um ✓ (``"tick"``: o alerta que ele já viu). Sobra uma faixa transparente à direita, a distância até o
    texto."""
    gap = max(3, round(size * 0.3))
    sub = 4
    n = size * sub
    y, x = (np.mgrid[0:n, 0:n] + 0.5) / n       # coordenadas de 0 a 1
    if kind == "dot":
        shape = (x - 0.5) ** 2 + (y - 0.5) ** 2 <= 0.31 ** 2
    elif kind == "tick":
        shape = np.zeros((n, n), bool)
        pts = [(0.20, 0.54), (0.41, 0.74), (0.80, 0.28)]
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            dx, dy = bx - ax, by - ay
            t = np.clip(((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy), 0, 1)
            shape |= (x - ax - t * dx) ** 2 + (y - ay - t * dy) ** 2 <= 0.075 ** 2
    else:
        raise ValueError(kind)
    alpha = shape.reshape(size, sub, size, sub).mean(axis=(1, 3))
    rgba = np.zeros((size, size + gap, 4), np.uint8)
    rgba[:, :size, :3] = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    rgba[:, :size, 3] = np.round(alpha * 255).astype(np.uint8)
    return _png(rgba)


def mark_image(kind: str, size: int, color: str, master=None):
    import tkinter as tk

    return tk.PhotoImage(master=master, data=base64.b64encode(mark_png(kind, size, color)).decode("ascii"))


def _png(rgba: np.ndarray) -> bytes:
    h, w = rgba.shape[:2]
    raw = b"".join(b"\x00" + rgba[row].tobytes() for row in range(h))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
