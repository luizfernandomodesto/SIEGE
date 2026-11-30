"""Ponto de entrada do programa instalado (R6Rounds.exe)."""

import os
import sys
import traceback
from pathlib import Path


def _crash_log(text: str) -> Path:
    folder = Path(os.environ.get("APPDATA") or Path.home()) / "R6 Rounds"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "erro.txt"
    path.write_text(text, encoding="utf-8")
    return path


def main() -> int:
    args = sys.argv[1:]
    if args and args[0] == "--selftest":
        from r6rounds.selftest import run

        return run(args[1] if len(args) > 1 else None, gui="--sem-janela" not in args)
    from r6rounds.gui import main as gui_main

    gui_main()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException:  # noqa: BLE001 - programa sem console: mostra o erro numa janela
        log = _crash_log(traceback.format_exc())
        try:
            import tkinter as tk
            from tkinter import messagebox

            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("R6 Rounds", f"O programa encontrou um erro e precisa fechar.\n\nDetalhes em:\n{log}")
        except Exception:
            pass
        sys.exit(1)
