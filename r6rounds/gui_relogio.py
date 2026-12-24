"""O botão "Relógio das kills": a planilha ``relogio_das_kills.xlsx`` de um conjunto já rodado (``relogio_lives``).

O trabalho (ler as caixas-pretas e refazer as kills de cada live, até um minuto por live) fica numa thread. A janela dele mostra
o andamento e, no fim, quantas kills ficaram com a hora e quais lives não têm caixa-preta; a planilha abre sozinha."""

from __future__ import annotations

import threading
import traceback
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import effort
from .gui_oficial import PADDING, _Window, _wrapped

TITLE = "Relógio das kills"
CANCELLED = "Cancelado: nenhuma planilha foi gravada. O que já foi lido das caixas-pretas fica guardado para a próxima vez."
NAMES = 12                    # quantas lives de cada lista a janela diz pelo nome
TIP = "Uma planilha com o que o relógio do round marcava em cada kill e em cada morte nossa, também nas lives já rodadas"


class ClockPanel:
    """O botão na janela principal e o trabalho em andamento (um de cada vez)."""

    def __init__(self, app):
        self.app = app
        self.window: ClockWindow | None = None
        self.stop = threading.Event()
        app.root.bind("<Destroy>", self._closed, add="+")

    def _closed(self, event) -> None:
        if event.widget is self.app.root:
            self.stop.set()

    @property
    def running(self) -> bool:
        return self.window is not None and self.window.working

    def choose(self) -> None:
        """O clique no botão: escolhe a pasta do conjunto. Com o trabalho andando, mostra a janela dele."""
        if self.running:
            self.window.show()
            return
        start = self.app.results_folder()
        chosen = filedialog.askdirectory(parent=self.app.root, mustexist=True,
                                         title="Pasta do conjunto para fazer a planilha do relógio das kills",
                                         initialdir=str(start) if start.is_dir() else None)
        if chosen:
            self.open(Path(chosen))

    def open(self, folder: Path) -> None:
        if self.running:
            return
        if self.window is not None:
            self.window.win.destroy()
        self.window = ClockWindow(self, folder)
        self.window.start()

    def on_event(self, kind: str, data) -> None:
        """Mensagem da thread, já na janela (``App.poll``). Um erro aqui não pode parar a janela principal."""
        window, *rest = data
        if window is not self.window or not window.win.winfo_exists():
            return
        try:
            window.progress(*rest) if kind == "relogio_say" else window.finished(*rest)
        except Exception as exc:  # noqa: BLE001
            self.app.log(f"{TITLE}: a janela falhou ({type(exc).__name__})\n" + "".join(traceback.format_tb(exc.__traceback__)))

    def apply_theme(self) -> None:
        if self.window is not None and self.window.win.winfo_exists():
            self.window.apply_theme()


class ClockWindow(_Window):
    """O andamento e o resultado de uma pasta."""

    def __init__(self, panel: ClockPanel, folder: Path):
        super().__init__(panel, TITLE, 640, 260, (480, 220))
        self.folder, self.working, self.path = folder, False, None
        self.ready = None                          # o resultado pronto, se só faltou gravar (a planilha aberta no Excel)
        # (os botões têm lugar antes do texto: com a tela baixa, é o texto comprido que fica cortado)
        foot = ttk.Frame(self.win, padding=(PADDING, 12, PADDING, PADDING))
        foot.pack(side="bottom", fill="x")
        foot.columnconfigure(0, weight=1)
        box = ttk.Frame(self.win, padding=(PADDING, PADDING, PADDING, 0))
        box.pack(fill="both", expand=True)
        box.columnconfigure(0, weight=1)
        box.rowconfigure(3, weight=1)
        ttk.Label(box, text=f"Pasta {folder.name}", style="Map.TLabel").grid(row=0, column=0, sticky="w")
        self.head = ttk.Label(box, justify="left")
        self.head.grid(row=1, column=0, sticky="w", pady=(6, 0))
        _wrapped(self.head, box, 2 * PADDING + 8)
        self.bar_box = ttk.Frame(box)
        self.bar_box.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        self.bar_box.columnconfigure(0, weight=1)
        self.bar = ttk.Progressbar(self.bar_box, mode="determinate", maximum=100)
        self.bar.grid(row=0, column=0, sticky="ew")
        self.step = ttk.Label(self.bar_box, style="Muted.TLabel", justify="left")
        self.step.grid(row=1, column=0, sticky="w", pady=(4, 0))
        _wrapped(self.step, box, 2 * PADDING + 8)
        self.again_button = ttk.Button(foot, text="Tentar de novo", command=self.start)
        self.open_button = ttk.Button(foot, text="Abrir a planilha", command=self.open_sheet)
        self.close_button = ttk.Button(foot, text="Fechar", command=self.close)
        for column, button in enumerate((self.again_button, self.open_button, self.close_button)):
            button.grid(row=0, column=column, padx=(8, 0), sticky="e")
        self.apply_theme()

    # ---------------------------------------------------------------- andamento

    def start(self) -> None:
        self.working = True
        self.panel.stop.clear()
        self.head.configure(text="As kills são as da planilha de cada live. A hora das lives antigas sai da caixa-preta delas: "
                                 "nada é baixado e nada muda nas planilhas que já existem.")
        self.bar.configure(value=0)
        self.step.configure(text="Começando...")
        self.bar_box.grid()
        self.again_button.grid_remove()
        self.open_button.grid_remove()
        self.close_button.configure(text="Cancelar")
        self.close_button.state(["!disabled"])
        self.show()
        # (com a fila andando, vale o uso do computador dela)
        mode = None if self.app.busy() else effort.mode_from_label(self.app.effort.get())
        threading.Thread(target=self._work, args=(mode, self.ready), name="relogio", daemon=True).start()

    def _work(self, mode: str | None, ready) -> None:
        """Na thread: só fala com a janela pela fila de mensagens. ``ready``: as linhas já prontas da outra vez, só para gravar."""
        from .relogio_lives import Stopped, make

        put = self.app.queue.put
        try:
            if mode is not None:
                effort.set_mode(mode)
            result = (ready.save() if ready is not None else
                      make(self.folder, lambda text, done: put(("relogio_say", (self, text, done))), self.panel.stop.is_set))
            put(("relogio_done", (self, result, "")))
        except Stopped:
            put(("relogio_done", (self, None, "")))
        except Exception as exc:  # noqa: BLE001
            put(("log", f"{TITLE}: erro do programa ({type(exc).__name__}: {exc})\n"
                        + "".join(traceback.format_tb(exc.__traceback__))))
            put(("relogio_done", (self, None, f"Erro do programa ({type(exc).__name__}): o registro da janela principal diz "
                                              "onde foi.")))

    def progress(self, text: str, done: float) -> None:
        if not self.panel.stop.is_set():
            self.bar.configure(value=100 * done)
            self.step.configure(text=text)

    def finished(self, result, problem: str) -> None:
        self.working = False
        self.bar_box.grid_remove()
        self.close_button.configure(text="Fechar")
        self.close_button.state(["!disabled"])
        saved = result is not None and result.saved
        self.ready = result if result is not None and result.rows and not saved else None
        text = problem or CANCELLED
        self.head.configure(text=result.text(NAMES) if result is not None else text)
        self.app.log(f"{TITLE}, pasta {self.folder.name}: {result.text() if result is not None else text}")
        if saved:
            self.path = result.path
            self.open_button.grid()
        elif result is None or result.lives or result.in_use:
            self.again_button.grid()
        self._fit()
        self.show()
        if saved:
            self.win.after(1, self.open_sheet)      # (fora do App.poll: um aviso na tela não para as mensagens da fila)

    def _fit(self) -> None:
        """A altura para o texto todo (a lista das lives sem caixa-preta pode ser comprida), até a da tela."""
        self.win.update_idletasks()
        room = self.app.root.winfo_screenheight() - 100
        self.win.geometry(f"{self.win.winfo_width()}x{min(max(self.win.winfo_reqheight(), self.win.winfo_height()), room)}")

    def open_sheet(self) -> None:
        from .gui import open_path

        try:
            open_path(self.path)
        except OSError as exc:
            messagebox.showerror("R6 Rounds", f"Não deu para abrir a planilha: {exc}\n\nEla está em {self.path}", parent=self.win)

    def close(self) -> None:
        """Com o trabalho andando, cancela (a thread para em até uns segundos); parado, fecha."""
        if self.working:
            self.panel.stop.set()
            self.step.configure(text="Cancelando...")
            self.close_button.state(["disabled"])
        else:
            self.win.destroy()
