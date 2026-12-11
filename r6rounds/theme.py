"""Modo claro / modo escuro da janela.

O tema claro é o do Windows ("vista"), como sempre foi. O escuro usa o tema
"clam" do Tk, que deixa trocar todas as cores. Os poucos elementos que não são
do ttk (área de log, áreas com rolagem, lista aberta das caixas de escolha) são
pintados à mão e voltam às cores originais no modo claro. No Windows, a barra
de título também fica escura.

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
    dark=True, muted="#a0a3aa", ok="#4cc27a", err="#ff6b6b", icon="#f6c343",
    bg="#1f2023", surface="#2a2c30", raised="#33363b", hover="#3d4046", pressed="#474a51",
    border="#45484e", fg="#e8e8ea", disabled="#6c6f76", accent="#4c8df6",
)


def palette(dark: bool) -> Palette:
    return DARK if dark else LIGHT


def apply_styles(style, dark: bool, light_theme: str) -> Palette:
    """Troca o tema do ttk e (re)configura os estilos do programa. Devolve as cores."""
    pal = palette(dark)
    style.theme_use("clam" if dark else light_theme)
    if dark:
        _dark_ttk(style, pal)
    # Estilos próprios do programa: valem por tema, então são refeitos a cada troca.
    style.configure("Title.TLabel", font=("Segoe UI", 15, "bold"))
    style.configure("Muted.TLabel", foreground=pal.muted)
    style.configure("Head.TLabel", foreground=pal.muted, font=("Segoe UI", 9, "bold"))
    style.configure("Map.TLabel", font=("Segoe UI", 10, "bold"))
    style.configure("Run.TButton", font=("Segoe UI", 10, "bold"), padding=(18, 6))
    style.configure("Ok.TLabel", foreground=pal.ok)
    style.configure("Err.TLabel", foreground=pal.err)
    style.configure("Hit.TLabel", foreground=pal.ok, font=("Segoe UI", 10, "bold"))
    style.configure("Miss.TLabel", foreground=pal.err, font=("Segoe UI", 10, "bold"))
    # ✔ / ✘ da conferência com o gabarito (tabelinha W/L e Bans nos resultados)
    style.configure("HitMark.TLabel", foreground=pal.ok, font=("Segoe UI Symbol", 12, "bold"))
    style.configure("MissMark.TLabel", foreground=pal.err, font=("Segoe UI Symbol", 12, "bold"))
    style.configure("Icon.TButton", padding=(6, 3))
    return pal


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
    style.configure("TCheckbutton", background=p.bg, foreground=p.fg, indicatorbackground=p.surface,
                    indicatorforeground="#ffffff", upperbordercolor=p.border, lowerbordercolor=p.border)
    style.map("TCheckbutton", background=[("active", p.bg)],
              indicatorbackground=[("disabled", p.bg), ("selected", p.accent), ("pressed", p.hover)])
    style.configure("TScrollbar", background=p.raised, troughcolor=p.bg, arrowcolor=p.fg, gripcount=0, **flat)
    style.map("TScrollbar", background=[("pressed", p.pressed), ("active", p.hover)])
    style.configure("TProgressbar", background=p.accent, troughcolor=p.surface, bordercolor=p.border,
                    lightcolor=p.accent, darkcolor=p.accent)
    style.configure("TLabelframe", background=p.bg, bordercolor=p.border, lightcolor=p.bg, darkcolor=p.bg)
    style.configure("TLabelframe.Label", background=p.bg, foreground=p.fg)
    style.configure("ComboboxPopdownFrame", bordercolor=p.border)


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


def _png(rgba: np.ndarray) -> bytes:
    h, w = rgba.shape[:2]
    raw = b"".join(b"\x00" + rgba[row].tobytes() for row in range(h))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
