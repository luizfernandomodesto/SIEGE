"""A janela "Desfazer um envio" (0.17.67): os envios que ainda dá para desfazer e, desfeito um, o que voltou e o que ficou.

A lógica está em ``oficial_desfazer.py``. O "Desfazer este envio" da janela do envio abre esta já desfazendo."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import oficial_desfazer, oficial_rede
from .gui_oficial import PADDING, SETUP_BUTTON, SETUP_CODES, TO_DADOS, TO_HOME, OficialPanel, _Window, _wrapped, capital, count
from .oficial_desfazer import CLOCK, DADOS, HOME, Undo, when_text
from .oficial_relogio import TAB as CLOCK_TAB

TITLE = "Desfazer um envio"
TIP = ("Põe a planilha oficial de volta como estava antes de um envio.\n"
       "O que alguém mudou depois dele fica como está.")
NONE = 'Nenhum envio para desfazer nesta pasta. (Só dá para desfazer os envios feitos pelo programa a partir desta versão.)'
TABS = {DADOS: "Dados das Taticas", HOME: "Homepage", CLOCK: CLOCK_TAB}


def result_text(u: Undo) -> str:
    """O que voltou, uma frase por linha."""
    parts = []
    if u.cells:
        parts.append(f"{count(u.cells, 'célula voltou', 'células voltaram')} ao que era antes do envio.")
    if u.lines:
        parts.append(f"{count(u.lines, 'linha saiu', 'linhas saíram')} da Homepage.")
    if u.rounds:
        parts.append(f'Os horários de {count(u.rounds, "round voltaram", "rounds voltaram")} ao que eram na aba "{CLOCK_TAB}".')
    if not parts and not u.error:
        parts.append("Nada para voltar: a planilha já não tem o que este envio pôs.")
    if not u.error and not u.left:
        parts.append("Envio desfeito." if not u.kept else "Envio desfeito, menos o que está embaixo.")
    elif u.left and not u.error:
        parts.append("Uma parte não voltou, e o envio continua na lista: veja embaixo e clique em Tentar de novo.")
    return "\n".join(parts)


class UndoWindow(_Window):
    target = SimpleNamespace(log="Desfazer")               # (como a janela do envio, para o andamento)

    def __init__(self, panel: OficialPanel, send=None):
        super().__init__(panel, TITLE, 860, 420, (620, 320))
        self.first = send                                  # o envio que já vem escolhido
        self.folder = Path(self.app.results_folder())
        self.sends: dict[str, oficial_desfazer.Send] = {}
        self.undo: Undo | None = None
        self.last = send                                   # o envio desfeito por último, para o "Tentar de novo"
        self.working = False
        box = self.box = ttk.Frame(self.win, padding=PADDING)
        box.pack(fill="both", expand=True)
        box.columnconfigure(0, weight=1)
        self.head = ttk.Label(box, justify="left")
        self.head.grid(row=0, column=0, sticky="w")
        self.trouble = ttk.Label(box, justify="left", style="Err.TLabel")
        self.trouble.grid(row=1, column=0, sticky="w", pady=(4, 0))
        for label in (self.head, self.trouble):
            _wrapped(label, box, 32)
        self.bar = ttk.Progressbar(box, mode="indeterminate")
        self.bar.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        self.kept_box = ttk.LabelFrame(box, text="O que não voltou", padding=(8, 6))
        self.kept_box.columnconfigure(0, weight=1)
        self.kept_box.rowconfigure(0, weight=1)
        self.text = tk.Text(self.kept_box, wrap="word", height=7, state="disabled", relief="flat", borderwidth=0, highlightthickness=0,
                            cursor="arrow", font="TkDefaultFont", spacing1=1, spacing3=1)
        roll = ttk.Scrollbar(self.kept_box, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=roll.set)
        self.text.grid(row=0, column=0, sticky="nsew")
        roll.grid(row=0, column=1, sticky="ns")
        self.list_box = ttk.LabelFrame(box, text="Envios feitos pelo programa", padding=(8, 6))
        self.list_box.columnconfigure(0, weight=1)
        self.list_box.rowconfigure(0, weight=1)
        columns = (("what", "Envio", 210), ("maps", "Mapas", 300), ("tabs", "Abas", 210))
        self.tree = ttk.Treeview(self.list_box, columns=[c for c, *_ in columns], selectmode="browse", height=8)
        self.tree.heading("#0", text="Quando", anchor="w")
        self.tree.column("#0", width=self.app._px(110), minwidth=self.app._px(100), stretch=False)
        for name, title, width in columns:
            self.tree.heading(name, text=title, anchor="w")
            self.tree.column(name, width=self.app._px(width), minwidth=self.app._px(60), stretch=True)
        roll = ttk.Scrollbar(self.list_box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=roll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        roll.grid(row=0, column=1, sticky="ns")
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self.show_running())
        foot = ttk.Frame(box)
        foot.grid(row=5, column=0, sticky="ew", pady=(10, 0))
        foot.columnconfigure(2, weight=1)
        ttk.Button(foot, text=SETUP_BUTTON, command=self.panel.open_setup).grid(row=0, column=0)
        self.other_button = ttk.Button(foot, text="Procurar em outra pasta...", command=self.other_folder)
        self.other_button.grid(row=0, column=1, padx=(8, 0))
        self.again_button = ttk.Button(foot, text="Tentar de novo", command=self.again)
        self.again_button.grid(row=0, column=3, padx=(0, 8))
        self.undo_button = ttk.Button(foot, text="Desfazer o escolhido", command=self.undo_chosen)
        self.undo_button.grid(row=0, column=4, padx=(0, 8))
        ttk.Button(foot, text="Fechar", command=self.close).grid(row=0, column=5)
        self.apply_theme()
        self.refresh()

    # ---------------------------------------------------------------- andamento

    def progress(self, text: str) -> None:
        if self.win.winfo_exists():
            self.head.configure(text=text)

    def _say(self, text: str) -> None:
        self.app.queue.put(("oficial_say", (self, text)))

    def show_running(self) -> None:
        if not self.win.winfo_exists():
            return
        running = self.panel.running
        if running and self.working:
            self.bar.grid()
            self.bar.start(12)
        else:
            self.bar.stop()
            self.bar.grid_remove()
        for widget, on in ((self.undo_button, bool(self.tree.selection())), (self.again_button, True), (self.other_button, True)):
            widget.state(["!disabled"] if on and not running else ["disabled"])

    def _work(self, work, done, first: str) -> None:
        self.working = True
        self.head.configure(text=first)
        self.trouble.configure(text="")

        def finished(value, problem):
            self.working = False
            if self.win.winfo_exists():
                done(value, problem)
        self.panel.run(work, finished)

    def start(self) -> None:
        self.show()
        if self.first is not None:
            self._undo(self.first)
        else:
            self._look()

    def _look(self) -> None:
        folder, mark = self.folder, self.panel.sheet_mark()
        self._work(lambda: oficial_desfazer.all_sends(folder, mark), self._listed, "Procurando os envios nas pastas dos vídeos...")

    def _listed(self, sends, problem) -> None:
        self.sends = {}
        self.tree.delete(*self.tree.get_children())
        for x in sends or ():
            tabs = dict.fromkeys(TABS[op.data["aba"]] for op in x.pending)
            line = self.tree.insert("", "end", text=when_text(x.when), values=(
                x.title + (" (falta uma parte)" if x.tried else ""), ", ".join(x.maps), ", ".join(tabs)))
            self.sends[line] = x
        if self.sends:
            self.tree.selection_set(next(iter(self.sends)))
        self.refresh()
        if problem:
            self.trouble.configure(text=capital(str(problem)))

    # ---------------------------------------------------------------- o que ele pode mandar fazer

    def other_folder(self) -> None:
        """Os resultados de outro lugar (os enviados com "Enviar uma pasta")."""
        if self.panel.running:
            return
        chosen = filedialog.askdirectory(parent=self.win, mustexist=True, title="Pasta com os resultados enviados",
                                         initialdir=str(self.folder) if self.folder.is_dir() else None)
        if chosen:
            self.folder, self.undo, self.last = Path(chosen), None, None
            self._look()

    def undo_chosen(self) -> None:
        send = next((self.sends.get(line) for line in self.tree.selection()), None)
        if send is None or self.panel.running:
            return
        maps = "\n".join(send.maps[:8]) + (f"\ne mais {len(send.maps) - 8}" if len(send.maps) > 8 else "")
        if messagebox.askyesno(TITLE, f"Desfazer o envio de {when_text(send.when)}?\n\n{maps}\n\nA planilha volta a ter o que tinha antes "
                               "dele. O que alguém mudou depois fica como está.", icon="warning", default="no", parent=self.win):
            self._undo(send)

    def again(self) -> None:
        if self.last is not None and not self.panel.running:
            self._undo(self.last)

    def _undo(self, send) -> None:
        self.last = send
        saved = oficial_rede.load_settings()               # (trocada a ligação no meio, a planilha é a mesma até o fim)
        other = send.sheet != self.panel.sheet_mark(saved)
        self.undo = undo = Undo(send, lambda: self.panel.client(TO_DADOS, saved), lambda: self.panel.client(TO_HOME, saved), say=self._say,
                                stop=self.panel.stop)
        if other:
            undo.error, undo.code = ("este envio foi feito em outra planilha, e não na que está ligada agora. Ligue de novo com aquela "
                                     "para desfazer"), "outra"
            self.refresh(undo.error)
            return
        for window in list(self.panel.windows.values()):       # (as janelas deste envio: o que elas mostram deixou de valer)
            if getattr(getattr(window, "diary", None), "send", None) == send.id:
                window._forget()
        self._work(undo.run, self._undone, "Lendo a planilha...")

    def _undone(self, _value, problem) -> None:
        u = self.undo
        error = str(problem or u.error or "")
        if u.code in SETUP_CODES:
            self.panel.trouble, self.panel.trouble_from = u.error, "O desfazer"
        self.app.log(f"Desfazer ({self.last.title}): {u.cells} célula(s), {u.lines} linha(s) da Homepage e {u.rounds} round(s) dos "
                     f"horários voltaram; {len(u.kept)} coisa(s) ficaram" + (f". Parou: {error}" if error else ""))
        if not self.app.busy():
            self.app.status.set("Desfazer: " + ("parou, veja na janela dele." if error or u.left else "pronto."))
        if not (error or u.left):
            for line, x in list(self.sends.items()):
                if x.id == self.last.id:
                    self.tree.delete(line)
                    del self.sends[line]
        if not self.win.winfo_viewable():
            self.show()
        self.refresh(error)

    # ---------------------------------------------------------------- o resultado

    def refresh(self, error: str = "") -> None:
        u = self.undo
        if u is not None:
            title = f"{self.last.title}, {when_text(self.last.when)}\n"
            self.head.configure(text=(title + result_text(u)).strip())
        else:
            self.head.configure(text="Escolha o envio. A planilha volta a ter o que tinha antes dele." if self.sends else NONE)
        lines = []
        if error:
            # (o do código antigo já diz "não desfiz nada")
            lines.append(capital(error) + "." if error.startswith("não desfiz") else
                         f"{'Parou no meio' if u.changed else 'Não desfiz nada'}: {error}. O envio continua na lista.")
            if u.code in SETUP_CODES - {"versao"}:
                lines.append(f'Se precisar mexer na ligação, o botão é o "{SETUP_BUTTON}", embaixo.')
        lines += [capital(w) + "." for w in (u.warnings if u else ())]
        self.trouble.configure(text="\n".join(lines))
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        kept = u.kept if u else []
        for refused, title in ((True, "A planilha não deixou (dá para tentar de novo)"), (False, "Mudado depois do envio: ficou como está")):
            found = [x for x in kept if x.refused is refused]
            if found:
                self.text.insert("end", title + "\n", ("section",))
                for x in found:
                    self.text.insert("end", f"{TABS[x.tab]}: {x.text}\n", ("line",))
        self.text.delete("end-1c", "end")
        self.text.configure(state="disabled")
        for widget, row, on in ((self.kept_box, 3, bool(kept)), (self.list_box, 4, bool(self.sends) and not kept)):
            if on:
                widget.grid(row=row, column=0, sticky="nsew", pady=(10, 0))
            else:
                widget.grid_remove()
            self.box.rowconfigure(row, weight=1 if on or row == 4 and not kept else 0)
        for widget, on in ((self.trouble, bool(lines)), (self.again_button, bool(u and (error or u.left))),
                           (self.undo_button, bool(self.sends) and not kept), (self.other_button, self.first is None)):
            if on:
                widget.grid()
            else:
                widget.grid_remove()
        self.show_running()

    # ---------------------------------------------------------------- fechar e cores

    def close(self) -> None:
        if self.working:
            self.win.withdraw()                            # (volta com o resultado)
        else:
            if self.panel.windows.get("desfazer") is self:
                del self.panel.windows["desfazer"]
            self.destroy()

    def destroy(self) -> None:
        self.win.destroy()

    def apply_theme(self) -> None:
        super().apply_theme()
        pal, style = self.app.palette, self.app.style
        self.text.configure(background=style.lookup("TFrame", "background") or self.win.cget("background"),
                            foreground=pal.fg or style.lookup("TLabel", "foreground") or "black")
        self.text.tag_configure("section", foreground=pal.muted, spacing1=6, spacing3=2)
        self.text.tag_configure("line", lmargin1=self.app._px(12), lmargin2=self.app._px(12))
