"""Quanto do computador a análise usa.

- **Leve** (o padrão na janela): um vídeo por vez, um leitor de OCR por análise,
  o ffmpeg e o OpenCV com 2 núcleos cada, o programa preso a um terço dos
  núcleos do processador (12 núcleos: 4; o ffmpeg e o yt-dlp herdam isso) e com
  prioridade abaixo do normal (o que mais estiver aberto no PC passa na frente).
  A placa de vídeo decodifica um vídeo por vez, no ritmo da análise.
- **Rápido**: o que a fila fazia até a 0.14.6. Com 6 núcleos ou mais, 2 vídeos
  ao mesmo tempo, leitores de OCR extras, o ffmpeg com até 6 núcleos.

Só muda quanto tempo a fila leva: cada vídeo é analisado do mesmo jeito, quadro a
quadro, e nenhuma decisão muda.
"""

from __future__ import annotations

import os
import sys

LIGHT, FAST = "leve", "rapido"
LABELS = {LIGHT: "Leve (1 vídeo por vez)", FAST: "Rápido (usa o computador todo)"}
LIGHT_THREADS = 2

# Fora da janela (linha de comando, testes) vale o de antes.
_mode = FAST
_all_cpus: list[int] | None = None        # núcleos que o processo podia usar antes do modo leve


def set_mode(mode: str) -> str:
    """Escolhe o modo (``LIGHT`` ou ``FAST``) e aplica o que vale para o processo todo."""
    global _mode
    _mode = mode if mode in LABELS else LIGHT
    _apply_opencv()
    _apply_priority()
    _apply_affinity()
    return _mode


def light_cores(cpus: int) -> int:
    """Núcleos que o modo leve usa: um terço, no mínimo 2."""
    return max(2, cpus // 3)


def pick_cpus(allowed: list[int]) -> list[int]:
    """Os núcleos do modo leve, entre os ``allowed``: um sim, um não primeiro (num
    processador com 2 threads por núcleo, ficam núcleos de verdade diferentes)."""
    n = min(len(allowed), light_cores(len(allowed)))
    ordered = allowed[0::2] + allowed[1::2]
    return sorted(ordered[:n])


def mode() -> str:
    return _mode


def light() -> bool:
    return _mode == LIGHT


def mode_from_label(label: str) -> str:
    return next((m for m, text in LABELS.items() if text == label), LIGHT)


def _apply_opencv() -> None:
    try:
        import cv2

        # negativo: volta ao padrão do OpenCV (todos os núcleos)
        cv2.setNumThreads(LIGHT_THREADS if light() else -1)
    except Exception:  # noqa: BLE001
        pass


def _apply_affinity() -> None:
    """Prende o processo (e o que ele abrir depois: ffmpeg, yt-dlp) aos núcleos do
    modo leve; no rápido, devolve todos. O número de threads de cada etapa não muda
    por causa disso, então as contas são as mesmas: só sobra menos processador."""
    global _all_cpus
    try:
        if sys.platform == "win32":
            import ctypes

            kernel32 = ctypes.windll.kernel32
            handle = kernel32.GetCurrentProcess()
            proc_mask, sys_mask = ctypes.c_size_t(), ctypes.c_size_t()
            if not kernel32.GetProcessAffinityMask(handle, ctypes.byref(proc_mask), ctypes.byref(sys_mask)):
                return
            if _all_cpus is None:
                _all_cpus = [i for i in range(64) if proc_mask.value >> i & 1]
            cpus = pick_cpus(_all_cpus) if light() else _all_cpus
            kernel32.SetProcessAffinityMask(handle, ctypes.c_size_t(sum(1 << i for i in cpus)))
        elif hasattr(os, "sched_setaffinity"):
            if _all_cpus is None:
                _all_cpus = sorted(os.sched_getaffinity(0))
            cpus = pick_cpus(_all_cpus) if light() else _all_cpus
            # no Linux vale por thread: todas as que já existem, e as novas herdam
            tasks = os.listdir("/proc/self/task") if os.path.isdir("/proc/self/task") else ["0"]
            for tid in tasks:
                try:
                    os.sched_setaffinity(int(tid), cpus)
                except OSError:
                    pass
    except Exception:  # noqa: BLE001
        pass


def _apply_priority() -> None:
    """Windows: prioridade abaixo do normal no modo leve. O ffmpeg e o yt-dlp,
    abertos pelo programa, herdam essa prioridade."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        below_normal, normal = 0x4000, 0x20
        kernel32 = ctypes.windll.kernel32
        kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), below_normal if light() else normal)
    except Exception:  # noqa: BLE001
        pass
