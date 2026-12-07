"""Ponto de entrada do programa instalado (R6Rounds.exe)."""

import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

# Logo depois de uma atualização, uma DLL recém-copiada pode ficar presa por
# alguns segundos (antivírus examinando o arquivo novo): "DLL load failed while
# importing _multiarray_umath: O arquivo já está sendo usado por outro processo".
# Aí o programa espera um pouco e abre de novo (outro processo, do zero), em
# vez de mostrar o erro. Só na abertura: erro depois de aberto não reabre.
RETRY_ENV = "R6ROUNDS_TENTATIVA"
RETRIES = 6
RETRY_WAIT_S = 3.0
_IN_USE = ("sendo usado por outro processo", "being used by another process", "[WinError 32]")


def _crash_log(text: str) -> Path:
    folder = Path(os.environ.get("APPDATA") or Path.home()) / "R6 Rounds"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "erro.txt"
    path.write_text(text, encoding="utf-8")
    return path


def file_in_use(exc: BaseException | None) -> bool:
    """O erro (ou um erro que o causou) é de arquivo preso por outro processo."""
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        if getattr(exc, "winerror", None) == 32 or any(text in str(exc) for text in _IN_USE):
            return True
        exc = exc.__cause__ or exc.__context__
    return False


def _open_again(args: list[str]) -> int | None:
    """Abre o programa de novo depois de uma pausa; None se já tentou demais."""
    tries = int(os.environ.get(RETRY_ENV, "0") or 0)
    if not getattr(sys, "frozen", False) or tries >= RETRIES:
        return None
    time.sleep(RETRY_WAIT_S)
    env = dict(os.environ, **{RETRY_ENV: str(tries + 1), "PYINSTALLER_RESET_ENVIRONMENT": "1"})
    return subprocess.call([sys.executable, *args], env=env)


def main() -> int:
    args = sys.argv[1:]
    selftest = bool(args) and args[0] == "--selftest"
    try:
        if selftest:
            from r6rounds.selftest import run
        else:
            from r6rounds.gui import main as gui_main
    except Exception as exc:
        if file_in_use(exc):
            code = _open_again(args)
            if code is not None:
                return code
        raise
    if selftest:
        return run(args[1] if len(args) > 1 else None, gui="--sem-janela" not in args)
    gui_main()
    return 0


def crash(args: list[str]) -> int:
    log = _crash_log(traceback.format_exc())
    if args and args[0] == "--selftest":
        # Autoteste (CI): nunca abre janela, que ninguém vai fechar.
        if len(args) > 1:
            Path(args[1]).write_text("FALHOU ao abrir o programa:\n" + traceback.format_exc(), encoding="utf-8")
        return 1
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("R6 Rounds", f"O programa encontrou um erro e precisa fechar.\n\nDetalhes em:\n{log}")
    except Exception:
        pass
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException:  # noqa: BLE001 - programa sem console: mostra o erro numa janela
        sys.exit(crash(sys.argv[1:]))
