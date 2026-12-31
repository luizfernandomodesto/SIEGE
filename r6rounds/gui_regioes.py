"""A aba "Regiões e Tiers" da janela (0.17.67): os times da planilha, separados por região, com o Tier e a região de cada um.

Pedido do analista (30/12): dois menus por time (Tier e região), uma data ao lado de cada um, os times vindos da planilha, os
períodos de quem mudou de Tier ou de região e um jeito de pôr times novos. Ele tem uns 40 times:

- quem está sem região fica em cima. Escolhida a região, o time vai para o grupo dela e o seguinte sobe para o mesmo lugar;
- no teclado, 1, 2 ou 3 escolhe o Tier e a primeira letra escolhe a região; o Tab passa do Tier para a região e para as datas;
- marcando vários, um clique põe o Tier e a região em todos;
- mudar o que já estava preenchido pergunta: passou a ser outro a partir de um dia, ou estava errado?

Tudo é guardado na hora (``regioes_tiers.py``). O que vai para a planilha é decidido no envio, pelo dia do jogo. Os "jogos
antigos" são um botão à parte, que mostra a conta e pergunta antes de gravar.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field

import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
from tkinter import font as tkfont

from . import oficial_rede, regioes_tiers as R, theme
from .gui_oficial import SETUP_BUTTON, SETUP_CODES, TO_HOME
from .homepage import Home
from .oficial import Sheet, SheetProblem
from .oficial_rede import OficialError

TAB_TEXT = "Regiões e Tiers"
NO_REGION = "Sem região"
OTHER = "outra..."
UPDATE_TEXT = "Atualizar da planilha"
OLD_TEXT = "Preencher jogos antigos..."
WRITTEN_TEXT = "Usar os Tiers da planilha..."
HINT = ('No envio, o Tier e a região vazios da planilha são preenchidos com o que valia no dia do jogo. "Desde" em branco é '
        '"sempre foi assim"; a data é mês/dia/ano, como na planilha.')
NO_COLUMN = ('A Homepage não tem a coluna Region: o Tier vai, e a região só fica guardada aqui. Para ela ir também, escreva '
             'Region numa coluna livre da linha dos títulos da Homepage.')
OLD_SCRIPT = oficial_rede.UPDATE_TAGS.replace("não foram:", "ainda não vão:").replace(" e envie de novo", "")
NAMED = f'A aba "{TAB_TEXT}"'
LABELS = {"tier": "Tier", "region": "região"}


def _gear(text: str) -> str:
    """Os avisos do código citam o botão "Ligação com a planilha...", que está nas janelas de envio. Daqui, é o ⚙."""
    return text.replace(f'"{SETUP_BUTTON}"', f'"{SETUP_BUTTON}", no ⚙ da primeira aba')


def count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _says(kind: str, value: str) -> str:
    return f"tier {value}" if kind == "tier" else value


@dataclass
class Row:
    """As peças da linha de um time."""

    team: R.Team
    marked: tk.BooleanVar
    widgets: list = field(default_factory=list)          # na ordem das colunas
    values: dict = field(default_factory=dict)           # "tier"/"region" -> a caixa do menu
    days: dict = field(default_factory=dict)             # ... e a da data
    typed: dict = field(default_factory=dict)            # ... e o que está escrito nela (vive até o programa acabar de fechar)
    shown: dict = field(default_factory=dict)            # ... e o que o programa pôs nela por último
    note: object = None                                  # os períodos de antes, embaixo do nome
    place: tuple = ()                                    # a linha da grade em que ela está

    def typing(self, kind: str) -> bool:
        """Há uma data que ele escreveu e que ainda não foi lida (só é, quando ele sai da caixa)?"""
        return self.typed[kind].get() != self.shown.get(kind, "")


class RegionsPanel:
    """A aba: os times (``times``), a lista na tela e as leituras da planilha."""

    def __init__(self, app):
        self.app = app
        self.times = R.Times()
        self.broken = ""                       # por que o arquivo não abre: aí nada é gravado
        self.rows: dict[int, Row] = {}         # id(time) -> a linha dele
        self.heads: dict[str, tuple] = {}      # região -> as peças do título do grupo
        self.held: tuple | None = None         # (time, grupo): fica onde está até ele escolher o Tier também
        self.reading = False
        self.looked = False                    # a planilha já foi lida nesta sessão
        self.old_script = False
        self.unsaved = ""                      # por que o que ele mudou por último não foi guardado: a tela diz até conseguir
        self.said = ("", "Muted")              # a última mensagem
        self.page = None
        self.fonts: dict[str, tkfont.Font] = {}

    # ---------------------------------------------------------------- a aba

    def build(self, notebook) -> ttk.Frame:
        app = self.app
        self.notebook = notebook
        page = self.page = ttk.Frame(notebook, padding=(8, 8))
        notebook.add(page, text=TAB_TEXT)
        page.columnconfigure(0, weight=1)
        page.rowconfigure(5, weight=1)
        base = tkfont.nametofont("TkDefaultFont", root=app.root)
        self.fonts = {"bold": tkfont.Font(root=app.root, family=base.cget("family"), size=base.cget("size"), weight="bold")}

        self.summary = ttk.Label(page, justify="left")
        self.summary.grid(row=0, column=0, columnspan=2, sticky="w")
        self.hint = ttk.Label(page, text=HINT, style="Muted.TLabel", justify="left")
        self.hint.grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 0))
        self.message = ttk.Label(page, justify="left")
        self.message.grid(row=2, column=0, columnspan=2, sticky="w", pady=(2, 0))
        for label in (self.summary, self.hint, self.message):
            label.configure(wraplength=app._px(640))         # (a aba não pede mais largura do que a janela já tinha)

        bar = ttk.Frame(page)
        bar.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self.update_button = ttk.Button(bar, text=UPDATE_TEXT, command=self.update_teams)
        self.written_button = ttk.Button(bar, text=WRITTEN_TEXT, command=self.use_written)
        self.old_button = app.oficial.button(bar, OLD_TEXT, self.old_games)
        for column, widget in enumerate((self.update_button, self.written_button, self.old_button)):
            widget.grid(row=0, column=column, padx=(0, 8))
        bar.columnconfigure(3, weight=1)
        ttk.Label(bar, text="Procurar").grid(row=0, column=4, padx=(8, 4))
        self.search = tk.StringVar(master=page)
        ttk.Entry(bar, textvariable=self.search, width=16).grid(row=0, column=5)
        self.search.trace_add("write", lambda *_: self.refresh())

        many = ttk.Frame(page)
        many.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(6, 6))
        self.many_label = ttk.Label(many)
        self.many_label.grid(row=0, column=0, padx=(0, 8))
        self.many = {}
        for column, (kind, text, width) in enumerate((("tier", "Tier", 4), ("region", "Região", 8)), start=0):
            ttk.Label(many, text=text).grid(row=0, column=1 + 2 * column, padx=(0, 4))
            combo = self.many[kind] = ttk.Combobox(many, state="readonly", width=width)
            self._combo(combo, kind)
            combo.grid(row=0, column=2 + 2 * column, padx=(0, 10))
        ttk.Label(many, text="desde").grid(row=0, column=5, padx=(0, 4))
        self.many_day = ttk.Entry(many, width=9)
        self.many_day.grid(row=0, column=6, padx=(0, 10))
        self.many_button = ttk.Button(many, text="Pôr nos marcados", command=self.apply_many)
        self.many_button.grid(row=0, column=7)

        canvas = self.canvas = tk.Canvas(page, highlightthickness=0, height=120)
        scroll = ttk.Scrollbar(page, orient="vertical", command=canvas.yview)
        self.list = ttk.Frame(canvas)
        self.list.columnconfigure(1, minsize=app._px(230))
        self.list.columnconfigure(7, weight=1)               # (o que sobra fica à direita: o menu perto do nome)
        window = canvas.create_window((0, 0), window=self.list, anchor="nw")
        self.list.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.configure(yscrollcommand=scroll.set)
        canvas.grid(row=5, column=0, sticky="nsew")
        scroll.grid(row=5, column=1, sticky="ns")

        add = ttk.Frame(page)
        add.grid(row=6, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self.new_name = tk.StringVar(master=page)
        ttk.Label(add, text="Time que ainda não está na planilha").grid(row=0, column=0, padx=(0, 6))
        self.new_entry = ttk.Entry(add, textvariable=self.new_name, width=24)
        self.new_entry.grid(row=0, column=1)
        self.new_entry.bind("<Return>", lambda _e: self.add_team())
        self.new_button = ttk.Button(add, text="Adicionar", command=self.add_team)
        self.new_button.grid(row=0, column=2, padx=(6, 0))

        def resized(e):
            canvas.itemconfigure(window, width=e.width)

        def wrap(e):
            for label in (self.summary, self.hint, self.message):
                label.configure(wraplength=max(200, e.width - 24))

        canvas.bind("<Configure>", resized)
        page.bind("<Configure>", wrap, add="+")
        notebook.bind("<<NotebookTabChanged>>", lambda _e: self._opened(), add="+")
        try:
            self.times = R.load()
        except R.TimesProblem as exc:
            self.broken = str(exc)
        app.root.bind("<Destroy>", self._closed, add="+")
        self.refresh()
        return page

    def _closed(self, event) -> None:
        """O programa fechado com uma data digitada, ou com o que não deu para guardar antes: guarda agora."""
        if event.widget is not self.app.root or self.broken:
            return
        moved = False
        for row in self.rows.values():
            for kind in R.KINDS:
                if row.typing(kind) and row.team.periods(kind):
                    try:
                        row.team.move(kind, R.read_day(row.typed[kind].get()))
                        moved = True
                    except R.TimesProblem:
                        pass                   # (a data que não serve: fica a de antes, como ao sair da caixa)
        if moved or self.unsaved:
            try:
                R.save(self.times)
            except R.TimesProblem:
                pass

    def apply_theme(self) -> None:
        if self.page is None:
            return
        pal = self.app.palette
        theme.recolor(self.app.root.tk, str(self.canvas), {"background": pal.bg} if pal.dark else None)

    def _opened(self) -> None:
        """Na primeira vez que ele abre a aba, os times da planilha entram sozinhos (é só leitura)."""
        if self.page is not None and self.notebook.select() == str(self.page) and not self.looked and not self.broken \
                and oficial_rede.configured():
            self.update_teams()

    # ---------------------------------------------------------------- os menus

    def _combo(self, combo, kind: str) -> None:
        """O menu: os valores na hora de abrir, a letra que escolhe, e a roda do mouse rolando a lista (senão, passar por cima
        dele trocaria o Tier do time sem ele ver)."""
        def values() -> list[str]:
            return list(R.TIERS) if kind == "tier" else [*self.times.regions, OTHER]

        def opening():
            combo.configure(values=values())
            listbox = theme.combobox_listbox(combo)
            if listbox:
                theme.recolor(self.app.root.tk, listbox, theme.listbox_colors(self.app.palette))

        def typed(event):
            letter = (event.char or "").upper()
            if not letter.strip() or event.state & 0x4:
                return None
            found = [v for v in values() if v != OTHER and v.upper().startswith(letter)]
            if found:                          # (a mesma letra de novo passa para a seguinte)
                now = combo.get()
                combo.set(found[(found.index(now) + 1) % len(found)] if now in found else found[0])
                combo.event_generate("<<ComboboxSelected>>")
            return "break"

        def wheel(event):
            self.app._on_wheel(event)
            return "break"

        combo.configure(values=values(), postcommand=opening)
        combo.bind("<Key>", typed)
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            combo.bind(sequence, wheel)

    def _ask_other(self, before: str) -> str:
        """A região que não está na lista. "" se ele desistiu."""
        text = simpledialog.askstring(TAB_TEXT, "Nome da região, como você quer na planilha:", parent=self.app.root)
        if not (text or "").strip():
            return ""
        try:
            return R.clean("region", text)
        except R.TimesProblem as exc:
            self.say(str(exc), "Err")
            return ""

    # ---------------------------------------------------------------- a lista

    def say(self, text: str = "", style: str = "Muted") -> None:
        """A mensagem da aba. Enquanto o que ele mudou não estiver guardado, ela começa por aí: "entrou na lista" sozinho
        esconderia que não ficou."""
        self.said = (text, style)
        if self.unsaved:
            text, style = f"{self.unsaved}. O que você mudou ainda não está guardado. {text[:1].upper()}{text[1:]}".strip(), "Err"
        self.message.configure(text=_gear(text[:1].upper() + text[1:]), style=f"{style}.TLabel")

    def _group(self, team: R.Team) -> str:
        return self.held[1] if self.held and self.held[0] is team else team.now("region")

    def groups(self) -> list[tuple[str, list[R.Team]]]:
        """Os grupos na ordem da tela: quem está sem região primeiro, e depois as regiões da lista."""
        looked = self.search.get().strip().casefold()
        by: dict[str, list[R.Team]] = {}
        for team in sorted(self.times.teams, key=lambda t: t.name.casefold()):
            if looked in team.name.casefold():
                by.setdefault(self._group(team), []).append(team)
        return [(region, by[region]) for region in ("", *self.times.regions) if region in by]

    def refresh(self) -> None:
        """A tela igual ao que está guardado. As linhas são as mesmas peças, só mudam de lugar: 40 times não piscam."""
        groups = self.groups()
        teams = {id(t) for t in self.times.teams}
        for key in [k for k in self.rows if k not in teams]:
            for widget in (*self.rows[key].widgets, self.rows[key].note):
                widget.destroy()
            del self.rows[key]
        shown: list[Row] = []
        at = 0
        for region, found in groups:
            self._head(region, found, at)
            at += 1
            for team in found:
                row = self.rows.get(id(team)) or self._new_row(team)
                self._place(row, at)
                at += 2
                shown.append(row)
        for region, (*widgets, _var) in self.heads.items():
            if region not in {r for r, _ in groups}:
                for widget in widgets:
                    widget.grid_remove()
        here = {id(r) for r in shown}
        for row in self.rows.values():
            if id(row) not in here:
                row.place = ()
                for widget in (*row.widgets, row.note):
                    widget.grid_remove()
        self._summary()
        self._marked_changed()

    def _head(self, region: str, teams: list[R.Team], at: int) -> None:
        if region not in self.heads:
            var = tk.BooleanVar(master=self.page)
            box = ttk.Checkbutton(self.list, variable=var, command=lambda: self._mark_group(region), takefocus=False)
            name = ttk.Label(self.list, font=self.fonts["bold"])
            tier, reg = (ttk.Label(self.list, text=text, style="Muted.TLabel") for text in ("Tier", "Região"))
            days = [ttk.Label(self.list, text="desde", style="Muted.TLabel") for _ in range(2)]
            self.heads[region] = (box, name, tier, days[0], reg, days[1], var)
        *widgets, var = self.heads[region]
        widgets[1].configure(text=f"{region or NO_REGION} ({len(teams)})")
        for column, widget in enumerate(widgets):
            widget.grid(row=at, column=column, sticky="w", padx=(0, 10), pady=(10 if at else 0, 2))

    def _new_row(self, team: R.Team) -> Row:
        row = Row(team, tk.BooleanVar(master=self.page))
        box = ttk.Checkbutton(self.list, variable=row.marked, command=self._marked_changed, takefocus=False)
        name = ttk.Label(self.list, cursor="hand2")
        name.bind("<Button-1>", lambda _e: (row.marked.set(not row.marked.get()), self._marked_changed()))
        for kind, width in (("tier", 4), ("region", 8)):
            combo = row.values[kind] = ttk.Combobox(self.list, state="readonly", width=width)
            self._combo(combo, kind)
            combo.bind("<<ComboboxSelected>>", lambda _e, k=kind: self._chosen(row, k))
            combo.bind("<FocusIn>", lambda _e: self._in_sight(row), add="+")
        for kind in R.KINDS:
            row.typed[kind] = tk.StringVar(master=self.page)
            day = row.days[kind] = ttk.Entry(self.list, width=9, textvariable=row.typed[kind])
            day.bind("<Return>", lambda _e, k=kind: self._day_typed(row, k))
            day.bind("<FocusOut>", lambda _e, k=kind: self._day_typed(row, k))
            day.bind("<FocusIn>", lambda _e: self._in_sight(row), add="+")
        more = ttk.Button(self.list, text="Períodos...", command=lambda: PeriodsWindow(self, team))
        row.widgets = [box, name, row.values["tier"], row.days["tier"], row.values["region"], row.days["region"], more]
        row.note = ttk.Label(self.list, style="Muted.TLabel")
        self.rows[id(team)] = row
        self._fill(row)
        return row

    def _fill(self, row: Row, read=()) -> None:
        """O que está guardado, nas caixas da linha. A data que ele está digitando fica como está até ele sair da caixa, menos a
        de ``read``, que já foi lida."""
        team = row.team
        row.widgets[1].configure(text=team.name + ("  (posto por você)" if team.manual else ""))
        for kind in R.KINDS:
            row.values[kind].set(team.now(kind))
            if team.periods(kind) and (kind in read or not row.typing(kind)):
                self._put_day(row, kind, R.day_text(team.periods(kind)[-1].since))
        story = "; ".join(filter(None, (team.story(kind) for kind in R.KINDS)))
        row.note.configure(text=f"antes: {story}" if story else "")

    @staticmethod
    def _put_day(row: Row, kind: str, text: str) -> None:
        row.shown[kind] = text
        if row.typed[kind].get() != text:
            row.typed[kind].set(text)

    def _place(self, row: Row, at: int) -> None:
        note = bool(row.note.cget("text"))
        if row.place != (at, note):
            for column, widget in enumerate(row.widgets):
                widget.grid(row=at, column=column, sticky="w", padx=(0, 10), pady=1)
            if note:
                row.note.grid(row=at + 1, column=1, columnspan=6, sticky="w", pady=(0, 3))
            else:
                row.note.grid_remove()
            row.place = (at, note)
        # (o Tab anda na ordem em que as peças estão empilhadas: a do lugar na tela)
        for widget in (*row.values.values(), *row.days.values(), row.widgets[-1]):
            widget.lift()

    def _in_sight(self, row: Row) -> None:
        """O Tab chegou numa linha que está fora da tela: a lista rola até ela."""
        self.page.update_idletasks()
        top, whole, view = row.widgets[1].winfo_y(), self.list.winfo_height(), self.canvas.winfo_height()
        height = row.values["tier"].winfo_height()
        first = self.canvas.canvasy(0)
        if whole <= view:
            return
        if top - 4 < first:
            self.canvas.yview_moveto(max(0, top - 30) / whole)
        elif top + height + 4 > first + view:
            self.canvas.yview_moveto((top + height + 8 - view) / whole)

    def _summary(self) -> None:
        teams = self.times.teams
        for button in (self.new_button, self.update_button, self.written_button):
            button.state(["disabled"] if self.broken or self.reading and button is not self.new_button else ["!disabled"])
        if self.broken:
            text = f"{self.broken}. Nada foi apagado: feche o que estiver usando o arquivo e abra o programa de novo."
        elif self.reading:
            text = "Lendo os times da planilha..."
        elif not teams:
            text = f'Nenhum time ainda. Clique em "{UPDATE_TEXT}" para trazer os da planilha.'
        else:
            left = [count(n, "sem ", "sem ") + LABELS[k] for k in R.KINDS if (n := sum(not t.now(k) for t in teams))]
            text = f"{count(len(teams), 'time', 'times')}. " + (f"Faltam: {' e '.join(left)}." if left else "Todos preenchidos.")
        self.summary.configure(text=text)
        hint = [HINT]
        if self.old_script:
            hint.append(OLD_SCRIPT + ".")
        elif self.times.home_region is False:
            hint.append(NO_COLUMN)
        self.hint.configure(text=_gear("\n".join(h[:1].upper() + h[1:] for h in hint)))

    # ---------------------------------------------------------------- o que ele muda

    def store(self) -> bool:
        """Guarda agora. Se não deu, diz (``say``), e a tela continua como ele deixou."""
        if self.broken:
            return False
        try:
            R.save(self.times)
            self.unsaved = ""
        except R.TimesProblem as exc:
            self.unsaved = str(exc)
        self.say(*self.said)
        return not self.unsaved

    def _listed(self, team: R.Team) -> Row:
        """A linha do time em que ele acabou de mexer. A leitura da planilha pode ter tirado o time da lista com a pergunta
        aberta (ele não está mais nela e estava em branco): ele volta."""
        if not any(t is team for t in self.times.teams):
            self.times.teams.append(team)
        return self.rows.get(id(team)) or self._new_row(team)

    def _chosen(self, row: Row, kind: str) -> None:
        """Ele escolheu no menu. O time que ainda não tinha nada fica com o valor; o que já tinha outro pergunta desde quando."""
        combo, team = row.values[kind], row.team
        value, old = combo.get(), team.now(kind)
        combo.selection_clear()
        if kind == "region" and value == OTHER:
            value = self._ask_other(old)
        if self.broken or not value or value == old:
            if combo.winfo_exists():
                combo.set(old)
            return
        had_focus = self.app.root.focus_lastfor() is combo
        before = [t for region, found in self.groups() if not region for t in found]
        try:
            if old:
                answer = ChangeWindow(self, team, kind, old, value).answer
                if answer is None:
                    if combo.winfo_exists():
                        combo.set(old)
                    return
                changed, since = answer
                team.put(kind, value, since if changed else None)
            else:
                team.put(kind, value, R.read_day(row.typed[kind].get()))
        except R.TimesProblem as exc:
            if combo.winfo_exists():
                combo.set(old)
            self.say(f"{team.name}: {exc}", "Err")
            return
        row = self._listed(team)
        self.say()
        if kind == "region" and not old and not team.now("tier"):
            self.held = (team, "")             # (o Tier dele ainda falta: não foge do mouse)
            self.say(f"{team.name}: escolha o Tier e ele vai para {value}.")
        elif self.held and (self.held[0] is not team or kind == "tier"):
            self.held = None
        self._fill(row, (kind,))
        self.store()
        self.refresh()
        after = [t for region, found in self.groups() if not region for t in found]
        if had_focus and team in before and team not in after and after:      # ele segue no próximo que falta
            follow = after[min(before.index(team), len(after) - 1)]
            self.rows[id(follow)].values["tier"].focus_set()
        elif had_focus:
            self._in_sight(row)

    def _day_typed(self, row: Row, kind: str) -> None:
        """Ele saiu da caixa da data: é o dia em que o de agora começou. Sem Tier (ou região) ainda, ela espera por ele."""
        team, box = row.team, row.days[kind]
        if self.broken or not box.winfo_exists():
            return
        try:
            day = R.read_day(box.get())
            if not team.periods(kind) or day == team.periods(kind)[-1].since:
                if team.periods(kind):
                    self._put_day(row, kind, R.day_text(day))
                return
            team.move(kind, day)
        except R.TimesProblem as exc:
            self.say(f"{team.name}: {exc}", "Err")
            if team.periods(kind):
                self._put_day(row, kind, R.day_text(team.periods(kind)[-1].since))
            return
        self.say(f"{team.name}: {_says(kind, team.now(kind))} "
                 + (f"desde {R.day_text(day)}." if day else "desde sempre."), "Ok")
        self._fill(row, (kind,))
        self.store()
        self.refresh()

    def add_team(self) -> None:
        if self.broken:
            return
        try:
            team = self.times.add(self.new_name.get())
        except R.TimesProblem as exc:
            self.say(str(exc), "Err")
            return
        self.new_name.set("")
        self.search.set("")
        self.store()
        self.refresh()
        self.say(f"{team.name} entrou na lista.", "Ok")
        self.rows[id(team)].values["tier"].focus_set()

    # ---------------------------------------------------------------- vários de uma vez

    def marked(self) -> list[R.Team]:
        """Os marcados que estão à vista: o que a busca escondeu não muda sem ele ver."""
        return [r.team for r in self.rows.values() if r.marked.get() and r.place]

    def _mark_group(self, region: str) -> None:
        on = self.heads[region][-1].get()
        for name, teams in self.groups():
            for team in teams if name == region else ():
                self.rows[id(team)].marked.set(on)
        self._marked_changed()

    def _marked_changed(self) -> None:
        n = len(self.marked())
        self.many_label.configure(text=f"{count(n, 'marcado', 'marcados')}:" if n else "Nos marcados:")
        self.many_button.state(["!disabled" if n and not self.broken else "disabled"])
        for region, teams in self.groups():
            if region in self.heads:
                self.heads[region][-1].set(all(self.rows[id(t)].marked.get() for t in teams if id(t) in self.rows))

    def apply_many(self) -> None:
        teams, wanted = self.marked(), {}
        for kind in R.KINDS:
            value = self.many[kind].get()
            if kind == "region" and value == OTHER:
                value = self._ask_other("")
                if not value:
                    return
            if value:
                wanted[kind] = value
        try:
            since = R.read_day(self.many_day.get())
        except R.TimesProblem as exc:
            self.say(str(exc), "Err")
            return
        if not teams or not wanted:
            self.say("escolha o Tier, a região ou os dois, ao lado do botão", "Err")
            return
        # (sem a data, o que já estava preenchido é corrigido, não ganha um período)
        other = [t.name for t in teams if since is None and any(t.now(k) not in ("", v) for k, v in wanted.items())]
        if other and not messagebox.askyesno(TAB_TEXT, f"{', '.join(other[:8])}{' e outros' if len(other) > 8 else ''} já "
                                             "tem outro valor. Sem a data, ele é corrigido, como se estivesse errado. Se mudou a "
                                             "partir de um dia, clique em Não e escreva o dia em \"desde\".\n\nCorrigir?",
                                             default="no", parent=self.app.root):
            return
        failed = []
        for team in teams:
            try:
                for kind, value in wanted.items():
                    if since is None or team.now(kind) != value:
                        team.put(kind, value, since)
            except R.TimesProblem as exc:
                failed.append(f"{team.name} ({exc})")
            row = self.rows[id(team)]
            row.marked.set(False)
            self._fill(row, tuple(wanted))
        self.held = None
        for combo in self.many.values():
            combo.set("")
        self.many_day.delete(0, "end")
        self.store()
        self.refresh()
        said = " e ".join(_says(k, v) for k, v in wanted.items())
        self.say(f"não deu em {', '.join(failed)}" if failed else f"{count(len(teams), 'time', 'times')}: {said}.",
                 "Err" if failed else "Ok")

    # ---------------------------------------------------------------- a planilha

    def _linked(self) -> bool:
        if oficial_rede.configured():
            return True
        self.app.oficial.open_setup()
        return False

    def _read(self, done) -> None:
        """Lê as duas abas numa thread e chama ``done(home, sheet, clientes, problema)`` na janela. Só leitura: o envio
        continua livre."""
        self.reading = True
        self._summary()
        panel = self.app.oficial
        clients = panel.client(TO_HOME), panel.client()

        def job():
            found, problems, linking = [None, None], [], ""
            for i, (client, make) in enumerate(zip(clients, (Home, Sheet))):
                try:
                    found[i] = make.from_reply(client.read())
                except (OficialError, SheetProblem) as exc:
                    problems.append(str(exc))
                    if getattr(exc, "code", "") in SETUP_CODES:
                        linking = linking or str(exc)
                except Exception as exc:  # noqa: BLE001 - erro do programa: só o tipo, sem os valores
                    problems.append(f"erro do programa ({type(exc).__name__})")
            self.app.queue.put(("regioes_lidas", (linking, done, *found, clients, "; ".join(dict.fromkeys(problems)))))

        threading.Thread(target=job, name="regioes", daemon=True).start()

    def on_event(self, kind: str, data) -> None:
        """Mensagem da thread, já na janela (``App.poll``). O resultado de uma leitura pode abrir uma pergunta, que espera o ``poll``
        terminar esta volta: aberta de dentro dele, a fila de vídeos ficaria parada até ele responder."""
        if kind == "regioes_fala":
            self.say(data)
        else:
            self.app.root.after(1, lambda: self._read_done(*data))

    def _read_done(self, linking: str, done, *found) -> None:
        self.reading = False
        try:
            self._tell_link(linking, found[0])
            done(*found)
        except Exception as exc:  # noqa: BLE001 - um erro aqui não pode parar a janela principal
            self.say(f"erro do programa ({type(exc).__name__})", "Err")
        self._summary()

    def _tell_link(self, linking: str, home) -> None:
        """A leitura mostrou um problema que se resolve na janela da ligação (a chave, o código antigo): ela abre nos passos e diz
        qual é. O aviso de um envio, que é mais completo, fica."""
        panel = self.app.oficial
        text = linking or (OLD_SCRIPT if home is not None and not home.takes_tags else "")
        if text and not panel.trouble or not text and panel.trouble_from == NAMED:
            panel.trouble, panel.trouble_from = text, NAMED

    def update_teams(self) -> None:
        if self.reading or self.broken or not self._linked():
            return
        self.looked = True
        self._read(lambda home, sheet, _clients, problem: self._teams_read(home, sheet, problem))

    def _teams_read(self, home, sheet, problem: str) -> None:
        new = self._learn(home, sheet)
        if home is None and sheet is None:
            self.looked = False
            self.say(f"não consegui ler a planilha: {problem}", "Err")
        elif problem:
            self.say(f"só uma das abas foi lida: {problem}", "Err")
        else:
            self.say(f"{count(new, 'time novo', 'times novos')} da planilha." if new else "Nenhum time novo na planilha.")

    def _learn(self, home, sheet) -> int:
        new = self.times.learn(R.seen_in(home, sheet), whole=home is not None and sheet is not None)
        if home is not None:
            self.times.home_region, self.old_script = "region" in home.columns, not home.takes_tags
        if home is not None or sheet is not None:
            self.store()
            for row in self.rows.values():
                self._fill(row)
            self.refresh()
        return new

    def use_written(self) -> None:
        """Os Tiers que ele já escreveu na Homepage viram os períodos dos times que aqui estão sem Tier. Só se ele pedir."""
        if self.reading or self.broken or not self._linked():
            return
        self._read(self._written_read)

    def _written_read(self, home, sheet, _clients, problem: str) -> None:
        self._learn(home, sheet)
        if home is None:
            self.say(f"não consegui ler a Homepage: {problem}", "Err")
            return
        found, mixed = R.tiers_written(home, self.times)
        unclear = (f"\n\nFicam para você, porque a planilha mistura Tiers: {', '.join(mixed)}." if mixed else "")
        if not found:
            self.say("nenhum time sem Tier aqui tem o Tier claro na Homepage." + unclear.replace("\n\n", " "))
            return
        lines = [f"{name}: " + ", ".join(f"tier {p.value}" + (f" desde {R.day_text(p.since)}" if p.since else "") for p in periods)
                 for name, periods in found.items()]
        shown = "\n".join(lines[:25]) + (f"\n... e mais {len(lines) - 25}" if len(lines) > 25 else "")
        if not messagebox.askyesno(TAB_TEXT, f"Pelo que você já escreveu na Homepage:\n\n{shown}{unclear}\n\nUsar? Só entra em "
                                             "time que está sem Tier aqui, e dá para mudar depois.", parent=self.app.root):
            return
        for name, periods in found.items():
            team = self.times.find(name)
            team.set_periods("tier", periods)
        for row in self.rows.values():
            self._fill(row)
        self.store()
        self.refresh()
        self.say(f"{count(len(found), 'time ficou', 'times ficaram')} com o Tier da Homepage." + unclear.replace("\n\n", " "), "Ok")

    def old_games(self) -> None:
        """Os jogos que já estão na planilha: lê, mostra a conta, pergunta e só então preenche, só em célula vazia."""
        if self.reading or self.broken or self.app.oficial.running or not self._linked():
            return
        if not self.times:
            self.say("preencha primeiro o Tier e a região dos times", "Err")
            return
        self._read(self._old_read)

    def _old_read(self, home, sheet, clients, problem: str) -> None:
        self._learn(home, sheet)
        if home is None or sheet is None:
            self.say(f"não consegui ler a planilha: {problem}. Nada foi gravado", "Err")
            return
        old = R.old_games(self.times, home, sheet)
        notes = []
        if old.different:
            notes.append(f"{count(len(old.different), 'lugar já tem', 'lugares já têm')} outro valor na planilha e "
                         f"{'fica' if len(old.different) == 1 else 'ficam'} como {'está' if len(old.different) == 1 else 'estão'}: a "
                         "lista está no registro da primeira aba.")
            self.app.log("Regiões e Tiers, diferentes na planilha (nada foi trocado):\n  " + "\n  ".join(old.different))
        if old.unknown:
            notes.append(f"Sem resposta para algum jogo: {', '.join(old.unknown[:12])}{'...' if len(old.unknown) > 12 else ''}.")
        said = " ".join(notes)
        if not old.fills:
            self.say(f"não há nada vazio para preencher nos jogos antigos. {said}".strip())
            return
        tiers, regions = old.count("Homepage", ("tier",)), old.count("Homepage", ("region", "regiao"))
        rounds = len(old.fills) - tiers - regions
        lines = [f"{n} {text}" for n, text in ((tiers, "Tier na Homepage"), (regions, "Region na Homepage"),
                                             (rounds, f"Tier na {sheet.tab}")) if n]
        if self.app.oficial.running:
            self.say("há um envio em andamento: espere ele acabar e clique de novo. Nada foi gravado", "Err")
            return
        if not messagebox.askyesno(
                TAB_TEXT, "Células vazias para preencher nos jogos que já estão na planilha, cada uma com o que valia no dia do "
                f"jogo:\n\n{chr(10).join(lines)}\n\n{said}\n\nPreencher agora? Nada que já está escrito é trocado, e tudo fica anotado em "
                f"{R.LOG_FILE}, na pasta dos resultados.", default="no", parent=self.app.root) or self.app.oficial.running:
            self.say("nada foi gravado")
            return
        jobs = [(client, found) for client, tab in zip(clients, ("Homepage", sheet.tab))
                if (found := [f for f in old.fills if f[0] == tab])]
        panel, folder = self.app.oficial, self._folder()
        panel.run(lambda: R.fill_old(jobs, folder, lambda text: self.app.queue.put(("regioes_fala", text)), panel.stop),
                  self._old_written)

    def _folder(self):
        from .job import default_output_dir

        return default_output_dir()

    def _old_written(self, value, problem) -> None:
        done, problems = value or (0, [str(problem)])
        linked = next((p for p in problems if SETUP_BUTTON in p), "")
        if linked:
            self.app.oficial.trouble, self.app.oficial.trouble_from = linked, NAMED
        text = f"{count(done, 'célula preenchida', 'células preenchidas')} nos jogos antigos."
        self.say(" ".join([text, *(f"{p[:1].upper()}{p[1:]}." for p in problems)]), "Err" if problems else "Ok")
        self.app.log(f"Regiões e Tiers: {self.message.cget('text')}")


# --------------------------------------------------------------------------
# As janelas pequenas
# --------------------------------------------------------------------------

class _Dialog:
    """Uma janela pequena por cima da principal, que espera a resposta."""

    def __init__(self, panel: RegionsPanel, title: str):
        self.panel, self.app = panel, panel.app
        root = self.app.root
        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.title(title)
        self.win.resizable(False, False)
        self.win.transient(root)
        self.win.bind("<Escape>", lambda _e: self.win.destroy())
        self.body = ttk.Frame(self.win, padding=14)
        self.body.grid(sticky="nsew")

    def show(self, focus=None) -> None:
        root, win, pal = self.app.root, self.win, self.app.palette
        theme.recolor(root.tk, str(win), {"background": pal.bg} if pal.dark else None)
        win.update_idletasks()
        x = root.winfo_rootx() + max(0, (root.winfo_width() - win.winfo_reqwidth()) // 2)
        y = root.winfo_rooty() + max(0, (root.winfo_height() - win.winfo_reqheight()) // 3)
        win.geometry(f"+{x}+{y}")
        win.deiconify()
        theme.set_title_bar(win, self.app.dark)
        if focus is not None:
            focus.focus_set()
        try:
            win.grab_set()
        except tk.TclError:                    # (ainda não apareceu: fica sem prender o resto)
            pass
        root.wait_window(win)


class ChangeWindow(_Dialog):
    """O time já tinha outro valor: mudou a partir de um dia, ou estava errado? ``answer``: (mudou, dia) ou None (desistiu)."""

    def __init__(self, panel: RegionsPanel, team: R.Team, kind: str, old: str, new: str):
        super().__init__(panel, team.name)
        self.answer = None
        old, new = _says(kind, old), _says(kind, new)
        ttk.Label(self.body, text=f"{team.name}: {old} agora é {new}?").grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(self.body, text=f"Passou a ser {new} em").grid(row=1, column=0, sticky="w", pady=(12, 0))
        self.day = ttk.Entry(self.body, width=10)
        self.day.grid(row=1, column=1, padx=6, pady=(12, 0))
        self.changed = ttk.Button(self.body, text="Mudou nesse dia", command=self._changed)
        self.changed.grid(row=1, column=2, sticky="ew", pady=(12, 0))
        ttk.Label(self.body, text=f"Os jogos de antes continuam {old}. A data é mês/dia/ano.", style="Muted.TLabel").grid(
            row=2, column=0, columnspan=3, sticky="w", pady=(2, 0))
        ttk.Label(self.body, text=f"Estava errado: era {new}").grid(row=3, column=0, columnspan=2, sticky="w", pady=(12, 0))
        self.wrong = ttk.Button(self.body, text="Corrigir", command=lambda: self._close((False, None)))
        self.wrong.grid(row=3, column=2, sticky="ew", pady=(12, 0))
        self.trouble = ttk.Label(self.body, style="Err.TLabel", wraplength=self.app._px(420), justify="left")
        self.trouble.grid(row=4, column=0, columnspan=3, sticky="w", pady=(8, 0))
        ttk.Button(self.body, text="Cancelar", command=self.win.destroy).grid(row=5, column=2, sticky="ew", pady=(8, 0))
        self.last = team.periods(kind)[-1].since
        self.day.bind("<Return>", lambda _e: self._changed())
        self.show(self.day)

    def _close(self, answer) -> None:
        self.answer = answer
        self.win.destroy()

    def _changed(self) -> None:
        try:
            day = R.read_day(self.day.get())
            if day is None:
                raise R.TimesProblem("escreva o dia em que mudou")
            if self.last and day <= self.last:
                raise R.TimesProblem(f"o de agora começou em {R.day_text(self.last)}: a mudança tem que ser depois. Para um "
                                     'período antigo, use o "Períodos..."')
        except R.TimesProblem as exc:
            text = str(exc)
            self.trouble.configure(text=text[:1].upper() + text[1:] + ".")
            return
        self._close((True, day))


class PeriodsWindow(_Dialog):
    """Todos os períodos de um time, para o que mudou mais de uma vez. Nada é guardado antes do "Guardar"."""

    def __init__(self, panel: RegionsPanel, team: R.Team):
        super().__init__(panel, f"Períodos: {team.name}")
        self.team = team
        self.lines: dict[str, list] = {}
        self.boxes: dict[str, ttk.Frame] = {}
        for column, kind in enumerate(R.KINDS):
            side = ttk.Frame(self.body)
            side.grid(row=0, column=column, sticky="nw", padx=(0, 24 if not column else 0))
            ttk.Label(side, text={"tier": "Tier", "region": "Região"}[kind], font=panel.fonts["bold"]).grid(sticky="w")
            box = self.boxes[kind] = ttk.Frame(side)
            box.grid(sticky="w", pady=4)
            self.lines[kind] = []
            for period in team.periods(kind) or [None]:
                self.add(kind, period)
            ttk.Button(side, text="Mais um período", command=lambda k=kind: self.add(k)).grid(sticky="w")
        ttk.Label(self.body, text='Cada um vale a partir do dia dele, até o próximo. "Desde" em branco: sempre. A data é '
                                  "mês/dia/ano.", style="Muted.TLabel", wraplength=self.app._px(420), justify="left").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(10, 0))
        self.trouble = ttk.Label(self.body, style="Err.TLabel", wraplength=self.app._px(420), justify="left")
        self.trouble.grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))
        bar = ttk.Frame(self.body)
        bar.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        bar.columnconfigure(0, weight=1)
        if team.manual:                        # (o da planilha voltaria na leitura seguinte)
            ttk.Button(bar, text="Tirar o time da lista", command=self.remove).grid(row=0, column=0, sticky="w")
        self.save_button = ttk.Button(bar, text="Guardar", command=self.save)
        self.save_button.grid(row=0, column=1, padx=6)
        ttk.Button(bar, text="Cancelar", command=self.win.destroy).grid(row=0, column=2)
        self.show(self.save_button)

    def add(self, kind: str, period: R.Period | None = None) -> None:
        box, at = self.boxes[kind], len(self.lines[kind])
        combo = ttk.Combobox(box, state="readonly", width=8)
        self.panel._combo(combo, kind)
        combo.set(period.value if period else "")
        combo.bind("<<ComboboxSelected>>", lambda _e: self._other(combo))
        word = ttk.Label(box, text="desde")
        day = ttk.Entry(box, width=10)
        day.insert(0, R.day_text(period.since) if period else "")
        line = (combo, day)
        widgets = (combo, word, day, ttk.Button(box, text="✕", width=3, command=lambda: drop()))
        for column, widget in enumerate(widgets):
            widget.grid(row=at, column=column, padx=(0, 6), pady=2)
        self.lines[kind].append(line)

        def drop():
            combo.set("")
            day.delete(0, "end")
            for widget in widgets:
                widget.grid_remove()

    def _other(self, combo) -> None:
        if combo.get() == OTHER:
            combo.set(self.panel._ask_other(""))

    def save(self) -> None:
        found = {}
        try:
            for kind, lines in self.lines.items():
                found[kind] = []
                for combo, day in lines:
                    if combo.get():
                        found[kind].append(R.Period(R.read_day(day.get()), combo.get()))
                    elif day.get().strip():
                        raise R.TimesProblem(f"há uma data sem {LABELS[kind]}: escolha no menu ou tire a linha")
            trial = R.Team(self.team.name)     # (ou entram os dois, ou nenhum)
            for kind, periods in found.items():
                trial.set_periods(kind, periods)
        except R.TimesProblem as exc:
            text = str(exc)
            self.trouble.configure(text=text[:1].upper() + text[1:] + ".")
            return
        for kind, periods in found.items():
            self.team.set_periods(kind, periods)
        panel = self.panel
        row = panel._listed(self.team)
        for kind in R.KINDS:                   # (sem nenhum período, a caixa da data da lista também esvazia)
            panel._put_day(row, kind, "")
        panel._fill(row)
        panel.held = None
        self.win.destroy()
        panel.store()
        panel.refresh()

    def remove(self) -> None:
        self.win.destroy()
        self.panel.times.remove(self.team)
        self.panel.store()
        self.panel.refresh()
