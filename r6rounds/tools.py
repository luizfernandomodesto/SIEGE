"""Onde estão as ferramentas externas (ffmpeg, yt-dlp, Deno) e como chamá-las.

No programa instalado (PyInstaller) elas vêm junto, na pasta ``tools``.
Rodando pelo código-fonte, usa o que estiver instalado no Python/PATH.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

IS_WINDOWS = os.name == "nt"
FROZEN = bool(getattr(sys, "frozen", False))


def bundle_dir() -> Path | None:
    """Pasta com os arquivos do programa instalado, ou None rodando do código-fonte."""
    if FROZEN:
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return None


def _bundled(name: str) -> Path | None:
    base = bundle_dir()
    if base is None:
        return None
    path = base / "tools" / (name + (".exe" if IS_WINDOWS else ""))
    return path if path.exists() else None


def hidden() -> dict:
    """kwargs para subprocess: sem janela de console piscando e sem herdar stdin.

    Num programa com janela (sem console) o Windows não tem stdin/stdout válidos
    para herdar, então sempre definimos stdin explicitamente.
    """
    kwargs: dict = {"stdin": subprocess.DEVNULL}
    if IS_WINDOWS:
        kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    return kwargs


def ffmpeg_exe() -> str:
    bundled = _bundled("ffmpeg")
    if bundled:
        return str(bundled)
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:  # pragma: no cover - depende da máquina
        raise SystemExit("ffmpeg não encontrado. Rode 'pip install imageio-ffmpeg' ou instale o ffmpeg.") from exc


def ytdlp_command() -> list[str]:
    bundled = _bundled("yt-dlp")
    if bundled:
        return [str(bundled)]
    if not FROZEN and _has_module("yt_dlp"):
        return [sys.executable, "-m", "yt_dlp"]
    exe = shutil.which("yt-dlp")
    if exe:
        return [exe]
    raise SystemExit("yt-dlp não encontrado. Rode 'pip install yt-dlp'.")


def deno_exe() -> str | None:
    bundled = _bundled("deno")
    if bundled:
        return str(bundled)
    return shutil.which("deno")


def _has_module(name: str) -> bool:
    import importlib.util

    return importlib.util.find_spec(name) is not None


def update_ytdlp(log=print, timeout: float = 90.0) -> None:
    """Atualiza o yt-dlp embutido. O YouTube muda com frequência e versões
    antigas param de baixar; no programa instalado isso roda antes de cada download."""
    bundled = _bundled("yt-dlp")
    if bundled is None:
        return
    try:
        proc = subprocess.run([str(bundled), "-U"], capture_output=True, text=True, errors="replace",
                              timeout=timeout, **hidden())
        last = (proc.stdout.strip().splitlines() or [""])[-1]
        if "Updated" in last or "updated" in last.lower():
            log(f"  yt-dlp: {last}")
    except Exception as exc:  # sem internet para o GitHub, sem permissão, etc.
        log(f"  (não consegui atualizar o yt-dlp: {exc})")
