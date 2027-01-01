"""Janela do programa: uma fila de vídeos (como uma tabela) e o W/L de cada partida."""

from __future__ import annotations

import logging
import os
import queue
import re
import subprocess
import sys
import threading
import traceback
import webbrowser
from dataclasses import dataclass, field
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from tkinter import font as tkfont

from . import (__version__, configuracao, effort, gui_alertas, gui_desfazer, gui_ia, gui_oficial, gui_regioes, gui_relogio, scrim_nova,
               theme, veredito)
from .tools import FROZEN, IS_WINDOWS

# Fixos desde a 0.17.40 (pedido do analista): sem as opções "Vídeo privado?" (o login é tentado sozinho,
# ``job.AUTO_LOGIN``), "Qualidade" (sempre 1080) e "Máx. rounds por partida" (sempre 12).
QUALITY = 1080
MAX_ROUNDS = 12
# O que a opção "Vídeo privado?" guardava (até a 0.17.39): vira o 1º jeito tentado, até um funcionar.
_OLD_BROWSER_CHOICE = {"Sim, logado no Firefox (recomendado)": "firefox", "Sim, usar arquivo cookies.txt": "cookies.txt",
                       "Sim, logado no Chrome (costuma falhar no Windows)": "chrome",
                       "Sim, logado no Edge (costuma falhar no Windows)": "edge",
                       "Sim, logado no Brave": "brave", "Sim, logado no Opera": "opera"}

ASSETS = Path(__file__).resolve().parent / "assets"

# Situação de cada linha da fila
NEW, QUEUED, RUNNING, DONE, FAILED = "novo", "fila", "rodando", "pronto", "erro"
DUPLICATE = "repetido"   # mesmo vídeo de outra linha da fila: não é analisado de novo
TABLE_VISIBLE_ROWS = 8   # a partir disso a fila ganha barra de rolagem
EDITABLE = slice(2, 6)   # link, Arquivo..., Início e Fim: o que se edita em cada linha da fila
LINK_COLUMN = 2          # a coluna do link, a que estica (a 1 é a caixinha "Scrim nova", desde a 0.17.62)
LOG_FILE = "registro.txt"  # o log da fila, na pasta de resultados
# As abas (0.17.62): a fila e os resultados de sempre numa, os alertas na outra.
QUEUE_TAB = "Fila e resultados"
MARGIN = 16              # a folga entre a borda da janela e o conteúdo (a de antes das abas)
TABS_SIDE = 8            # ... e entre a borda da janela e a moldura das abas
PAGE_PAD = 8             # a folga em cima e embaixo, dentro da moldura das abas
SHELL_TOP = 12           # a folga em cima do cabeçalho
HEADER_GAP = 6           # ... e entre o cabeçalho e as abas
RESULTS_HEIGHT = {True: 130, False: 260}   # a altura dos resultados (tela baixa ou não), antes de descontar as abas
SCRIM_HEAD = "Scrim nova"
SCRIM_TIP = ("Marque se a partida ainda não está na Homepage da planilha.\n"
             "Ao enviar para a oficial, o programa também põe os mapas na Homepage.\n"
             "Na Dados das Taticas ele procura as linhas deste mapa, dia e adversário:\n"
             "se você já digitou as strats, completa só o que está vazio; se não achar, usa um espaço novo.")
VERDICT_LINES = 6        # quantos rounds para olhar o bloco do vídeo mostra (todos estão na aba Alertas)
SCRIM_NOTE = "scrim nova (ao enviar para a oficial, os mapas também vão para a Homepage)"


# O que o registro diz quando a configuração não abriu direito
CONFIG_SAID = {
    configuracao.PRESO: "Outro programa está segurando o arquivo das suas configurações (config.json). Não mexi nele: tento de "
                        "novo sozinho daqui a pouco.",
    configuracao.DA_COPIA: "O arquivo das suas configurações (config.json) sumiu ou estragou. Usei a cópia, com a ligação da "
                           "planilha e os gabaritos.",
    configuracao.PERDIDO: "O arquivo das suas configurações (config.json) estragou e não havia cópia: escolha os gabaritos de "
                          "novo. O estragado fica guardado como config_estragado.json."}


def _config_path() -> Path:
    return configuracao.caminho()


def _load_config() -> dict:
    return configuracao.ler()


def _config_answers(cfg: dict) -> list[str]:
    """Planilhas de gabarito salvas (até a 0.14.0 era uma só, em "answers_file")."""
    if isinstance(cfg.get("answers_files"), list):
        return [str(p) for p in cfg["answers_files"] if p]
    return [cfg["answers_file"]] if cfg.get("answers_file") else []


def _save_config(data: dict) -> bool:
    """Atualiza as chaves informadas, mantendo as outras (ex.: token do GitHub). False se não deu para gravar: o que estava
    guardado continua lá (``configuracao.py``)."""
    return configuracao.guardar(data)


def open_path(path: Path) -> None:
    if IS_WINDOWS:
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        webbrowser.open(path.resolve().as_uri())


# As 6 colunas da conferência com os gabaritos (a tabelinha de cada vídeo e o resumo ao lado de
# "Abrir planilha geral"): o título e o status do mapa (``answers.MapCheck``) que ela mostra.
CHECK_COLUMNS = (("W/L", "status"), ("Placar", "score_status"), ("Bans", "ban_status"),
                 ("Kills", "kill_status"), ("OP", "op_status"), ("Obj", "obj_status"))
HIT, MISS, WARN = "ACERTOU", "ERROU", "CONFERIR"    # os de ``answers`` (lá carregado só quando precisa)


def check_statuses(check) -> list:
    """O status de cada coluna da conferência para um mapa: ACERTOU, ERROU, CONFERIR (a bola
    laranja do Objetivo) ou None (sem gabarito daquilo para o mapa, ou o mapa sem conferência)."""
    return [getattr(check, attr) if check is not None else None for _, attr in CHECK_COLUMNS]


@dataclass
class QueueRow:
    """Uma linha da tabela: um vídeo da fila."""

    id: int
    link: tk.StringVar
    start: tk.StringVar
    end: tk.StringVar
    status: tk.StringVar
    widgets: list = field(default_factory=list)
    state: str = NEW
    error: str | None = None
    result: object | None = None
    result_frame: object | None = None
    # A caixinha "Scrim nova" (0.17.62): a partida ainda não está na planilha. Vale na hora do envio para a oficial, e
    # fica gravada na pasta de resultados do vídeo (``scrim_nova``), que é de onde o envio a lê.
    new_scrim: tk.BooleanVar | None = None
    out_dir: Path | None = None          # a pasta de resultados do vídeo, depois de pronto (onde a marca fica)
    out_key: str | None = None           # ... e de que vídeo ela é (``links.video_key`` do link que foi analisado)
    notes: tuple | None = None           # onde ficam, no bloco do vídeo, os avisos que mudam depois (``_video_notes``)
    note_widgets: list = field(default_factory=list)


def queue_summary(rows: list[QueueRow]) -> dict:
    """O resumo ao lado de "Abrir planilha geral" (pedido do analista em 17/12).

    Os vídeos da fila (as linhas com link, fora as repetidas): quantos já foram analisados (e
    quantos mapas saíram deles), quantos esperam (os que estão sendo analisados agora contam aqui)
    e quantos deram erro. E, em cada coluna da conferência, quantos mapas dos vídeos analisados
    acertaram, erraram, ficaram com a bola laranja (só no Objetivo) ou sem gabarito daquilo: as
    mesmas marcas da tabelinha de cada vídeo, somadas. Os mapas de um vídeo só se sabe depois de
    analisado, então a fila não tem conta de mapas."""
    linked = [r for r in rows if r.link.get().strip() and r.state != DUPLICATE]
    done = [r for r in linked if r.state == DONE and r.result is not None]
    failed = sum(r.state == FAILED for r in linked)
    columns = {head: {HIT: 0, MISS: 0, WARN: 0, None: 0} for head, _ in CHECK_COLUMNS}
    maps = 0
    for row in done:
        checks = {c.map_number: c for c in (getattr(row.result, "checks", None) or [])}
        for match in row.result.maps:
            maps += 1
            for (head, _), status in zip(CHECK_COLUMNS, check_statuses(checks.get(match.number))):
                columns[head][status if status in columns[head] else None] += 1
    return {"fila": len(linked), "analisados": len(done), "mapas": maps, "erro": failed,
            "espera": len(linked) - len(done) - failed, "colunas": columns}


class _ToLog(logging.Handler):
    """Os avisos do ``logging`` do programa (``relogio_lives``) no registro da janela. Pela fila: vêm de qualquer thread."""

    def __init__(self, log):
        super().__init__(logging.WARNING)
        self.log = log

    def emit(self, record) -> None:
        self.log(record.getMessage())


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.queue: queue.Queue = queue.Queue()     # mensagens do trabalho -> janela
        logging.getLogger(__package__).handlers = [_ToLog(self.log)]
        self.jobs: queue.Queue = queue.Queue()      # janela -> trabalho (próximo vídeo)
        self.worker: threading.Thread | None = None
        self.readers: list = []                     # leitores de OCR (um por análise ao mesmo tempo)
        self.log_path: Path | None = None           # registro.txt: o log da fila, para mandar junto
        self.analyzing: dict[int, tuple[float, str]] = {}   # linha -> (%, etapa) das análises em andamento
        self.rows: list[QueueRow] = []
        self.next_row_id = 1
        self.cookies_path: str | None = None
        self.oficial = gui_oficial.OficialPanel(self)   # os botões e as janelas da planilha oficial
        self.clock = gui_relogio.ClockPanel(self)       # o botão "Relógio das kills" e a janela dele
        self.alerts = gui_alertas.AlertsPanel(self)     # a aba "Alertas"
        self.ia = gui_ia.IaPanel(self)                  # ... e, embaixo dela, a chave da IA grátis do Google
        self.regions = gui_regioes.RegionsPanel(self)   # a aba "Regiões e Tiers"
        cfg, found = configuracao.preparar()
        self.config_held = found == configuracao.PRESO   # o arquivo não abriu agora: o que ele tem é lido depois
        self._keeping = False
        self.to_keep: dict = {}                          # o que ele mudou e o arquivo, preso agora, não deixou guardar
        root.bind("<Destroy>", lambda e: e.widget is root and self.to_keep and _save_config(self.to_keep), add="+")

        root.title(f"R6 Rounds {__version__}")
        root.minsize(900, 700)
        try:
            if IS_WINDOWS and (ASSETS / "r6rounds.ico").exists():
                root.iconbitmap(default=str(ASSETS / "r6rounds.ico"))
            elif (ASSETS / "r6rounds.png").exists():
                root.iconphoto(True, tk.PhotoImage(file=str(ASSETS / "r6rounds.png")))
        except tk.TclError:
            pass
        self.style = ttk.Style(root)
        if "vista" in self.style.theme_names():
            self.style.theme_use("vista")
        self.light_theme = self.style.theme_use()        # tema claro: o do Windows
        self.dark = bool(cfg.get("dark_mode", False))
        theme.apply_styles(self.style, self.dark, self.light_theme)

        # O cabeçalho em cima e, embaixo dele, as abas (0.17.62): "Fila e resultados" (o que a janela sempre teve, do
        # mesmo jeito por dentro), "Alertas" e "Regiões e Tiers". O conteúdo continua a ``MARGIN`` px da borda da janela
        # (``_fit_tabs``).
        shell = ttk.Frame(root, padding=(TABS_SIDE, SHELL_TOP, TABS_SIDE, TABS_SIDE))
        shell.pack(fill="both", expand=True)
        shell.columnconfigure(0, weight=1)
        shell.rowconfigure(1, weight=1)

        header = self.header = ttk.Frame(shell)
        header.grid(row=0, column=0, sticky="ew", padx=MARGIN - TABS_SIDE, pady=(0, HEADER_GAP))
        header.columnconfigure(0, weight=1)
        ttk.Label(header, text="R6 Rounds", style="Title.TLabel").grid(row=0, column=0, sticky="w")
        # Os dois botões num quadro só, esticados na altura dele: ficam alinhados em cima e embaixo.
        top_buttons = ttk.Frame(header)
        top_buttons.grid(row=0, column=1, sticky="e")
        # Modo escuro: lua no modo claro, sol no escuro.
        self.theme_button = ttk.Button(top_buttons, style="Icon.TButton", compound="image", command=self.toggle_theme,
                                       takefocus=False)
        self.theme_button.pack(side="left", fill="y", padx=(0, 8))
        Tooltip(self.theme_button, lambda: "Modo claro" if self.dark else "Modo escuro", self)
        self.update_button = ttk.Button(top_buttons, text="Verificar atualização",
                                        command=lambda: self.check_updates(manual=True))
        self.update_button.pack(side="left", fill="y")

        # (pelo teclado: Ctrl+Tab troca de aba, e o Tab para na faixa das abas, onde as setas trocam)
        self.tabs = ttk.Notebook(shell)
        self.tabs.enable_traversal()
        self.tabs.grid(row=1, column=0, sticky="nsew")
        main = ttk.Frame(self.tabs, padding=(MARGIN - TABS_SIDE - 2, PAGE_PAD))
        main.columnconfigure(0, weight=1)
        self.tabs.add(main, text=QUEUE_TAB)

        # ---- fila (tabela) ----
        table_box = self.table_box = ttk.LabelFrame(main, text="Fila de vídeos", padding=(10, 6))
        table_box.grid(row=2, column=0, sticky="nsew")
        table_box.columnconfigure(0, weight=1)
        table_box.rowconfigure(1, weight=1)       # janela baixa: a lista de vídeos encolhe e rola
        # Nome do conjunto (obrigatório desde a 0.17.16): os resultados de todos os vídeos da fila
        # vão para resultados\<nome>, em subpastas de 4 em 4 vídeos (<nome>_parte_1, _parte_2...).
        set_row = ttk.Frame(table_box)
        set_row.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))
        ttk.Label(set_row, text="Nome do conjunto").pack(side="left")
        self.set_name = tk.StringVar()
        self.claimed_set: str | None = None       # conjunto reservado por esta sessão do programa
        self.set_parts = None                     # job.SetParts do conjunto reservado
        self.set_entry = ttk.Entry(set_row, textvariable=self.set_name, width=28)
        self.set_entry.pack(side="left", padx=(6, 8))
        # (sem o texto "obrigatório; subpastas de 4 em 4": tirado a pedido do analista na 0.17.23)
        # A tabela fica dentro de uma área com rolagem: com muitos vídeos (planilha
        # importada) ela não empurra o resto da janela para fora da tela.
        self.table_canvas = tk.Canvas(table_box, highlightthickness=0, height=60)
        self.table_scroll = ttk.Scrollbar(table_box, orient="vertical", command=self.table_canvas.yview)
        self.table = ttk.Frame(self.table_canvas)
        self.table.columnconfigure(LINK_COLUMN, weight=1)
        table_window = self.table_canvas.create_window((0, 0), window=self.table, anchor="nw")
        self.table.bind("<Configure>", lambda _e: self._fit_table())
        def table_resized(e):
            self.table_canvas.itemconfigure(table_window, width=e.width)
            self._table_scrollbar()

        self.table_canvas.bind("<Configure>", table_resized)
        self.table_canvas.configure(yscrollcommand=self.table_scroll.set)
        self.table_canvas.grid(row=1, column=0, sticky="nsew")
        self.table_scroll.grid(row=1, column=1, sticky="ns")
        self.table_scroll.grid_remove()
        for col, text in enumerate(["#", SCRIM_HEAD, "Link do YouTube ou arquivo", "", "Início", "Fim", "Situação", ""]):
            head = ttk.Label(self.table, text=text, style="Head.TLabel")
            head.grid(row=0, column=col, sticky="w", padx=2)
            if text == SCRIM_HEAD:
                Tooltip(head, SCRIM_TIP, self)
        table_buttons = ttk.Frame(table_box)
        table_buttons.grid(row=2, column=0, sticky="w", pady=(6, 0))
        self.add_button = ttk.Button(table_buttons, text="+  Adicionar vídeo", command=self.add_row)
        self.add_button.pack(side="left")
        ttk.Button(table_buttons, text="Importar planilha...", command=self.import_spreadsheet).pack(
            side="left", padx=(8, 0))
        # A fila sempre abre vazia (0.17.38, pedido do analista: o 1º vídeo da fila anterior voltava
        # depois de atualizar o programa). Até a 0.17.37 o link salvo em "last_link" voltava aqui.
        self.add_row()

        # ---- opções (valem para a fila toda) ----
        form = ttk.Frame(main)
        form.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        form.columnconfigure(1, weight=1)      # linhas largas (gabaritos) não empurram a caixa do navegador
        self.comboboxes = []
        # (sem "Vídeo privado?", "Qualidade" e "Máx. rounds por partida" desde a 0.17.40: ver QUALITY)
        # o vídeo baixado é sempre apagado no fim (pelo analista: não há caixinha para guardar)
        # Kills e mortes pelo kill feed: o texto do feed só dá para ler em 1080p.
        kills = ttk.Frame(form)
        kills.grid(row=0, column=0, columnspan=2, sticky="w")
        self.kills = tk.BooleanVar(value=cfg.get("kills", True))
        ttk.Checkbutton(kills, text="Ler kills e mortes (kill feed)", variable=self.kills).pack(side="left")
        # Quanto do PC a fila usa (só muda o tempo: o resultado de cada vídeo é o mesmo).
        load = ttk.Frame(form)
        load.grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))
        ttk.Label(load, text="Uso do computador").pack(side="left")
        saved_effort = cfg.get("effort", effort.LIGHT)
        self.effort = tk.StringVar(value=effort.LABELS.get(saved_effort, effort.LABELS[effort.LIGHT]))
        effort_box = ttk.Combobox(load, textvariable=self.effort, values=list(effort.LABELS.values()),
                                  state="readonly", width=30)
        effort_box.pack(side="left", padx=(4, 8))
        self.comboboxes.append(effort_box)
        # Gabaritos (W/L, bans e/ou kills, quantas planilhas quiser): só para conferir DEPOIS da análise.
        answers = ttk.Frame(form)
        answers.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Label(answers, text="Gabaritos").grid(row=0, column=0, sticky="nw")
        self.answers_box = ttk.Frame(answers)
        self.answers_box.grid(row=0, column=1, sticky="nw", padx=(6, 0))
        answer_buttons = ttk.Frame(answers)
        answer_buttons.grid(row=0, column=2, sticky="nw", padx=(10, 0))
        ttk.Button(answer_buttons, text="Adicionar planilhas...", command=self.pick_answers).pack(side="left")
        ttk.Button(answer_buttons, text="Link do Google...", command=self.pick_sheet_link).pack(side="left",
                                                                                               padx=(4, 0))
        ttk.Button(answer_buttons, text="Tirar todas", command=lambda: self.set_answers([])).pack(side="left",
                                                                                                 padx=(4, 0))
        self.answers_files: list[str] = _config_answers(cfg)
        self.at_open = {"answers": list(self.answers_files), "dark_mode": self.dark, "kills": self.kills.get(),
                        "effort": self.effort.get()}       # (para saber, com a configuração presa, o que foi ele que mudou)
        self.answer_kinds: dict[str, str] = {}
        self._show_answers()

        # ---- ações ----
        actions = ttk.Frame(main)
        actions.grid(row=4, column=0, sticky="ew", pady=(12, 4))
        actions.columnconfigure(1, weight=1)
        self.run_button = ttk.Button(actions, text="Analisar fila", style="Run.TButton", command=self.start_queue)
        self.run_button.grid(row=0, column=0)
        self.progress = ttk.Progressbar(actions, mode="determinate", maximum=100)
        self.progress.grid(row=0, column=1, sticky="ew", padx=(12, 0))
        self.status = tk.StringVar(value="Pronto.")
        ttk.Label(main, textvariable=self.status, style="Muted.TLabel").grid(row=5, column=0, sticky="w")

        small_screen = root.winfo_screenheight() < 900   # notebook: log e resultados mais baixos
        log_frame = ttk.Frame(main)
        log_frame.grid(row=6, column=0, sticky="nsew", pady=(6, 8))
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        self.log_box = tk.Text(log_frame, height=3 if small_screen else 6, font=("Consolas", 9), state="disabled",
                               wrap="word")
        log_scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_box.yview)
        self.log_box.configure(yscrollcommand=log_scroll.set)
        self.log_box.grid(row=0, column=0, sticky="nsew")
        log_scroll.grid(row=0, column=1, sticky="ns")
        # janela baixa: o log encolhe até 2 linhas (depois da fila, antes dos resultados)
        self.log_min = 2 * tkfont.Font(root=root, font=self.log_box.cget("font")).metrics("linespace") + 10

        # ---- resultados (rolável, um bloco por vídeo) ----
        results_box = ttk.LabelFrame(main, text="Resultados", padding=(8, 6))
        results_box.grid(row=7, column=0, sticky="nsew")
        self.main = main
        self.small_screen = small_screen
        for event in ("<Configure>", "<Map>", "<Unmap>"):
            main.bind(event, lambda _e: self._fit_rows(), add="+")
        self._fit_rows()
        results_box.columnconfigure(0, weight=1)
        results_box.rowconfigure(1, weight=1)
        overall = ttk.Frame(results_box)
        overall.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))
        # Um embaixo do outro: cabem na altura do resumo ao lado, que usa a largura que sobra.
        sheets = ttk.Frame(overall)
        sheets.grid(row=0, column=0, sticky="nw")
        ttk.Button(sheets, text="Abrir planilha geral", command=self.open_combined).pack(fill="x")
        ttk.Button(sheets, text="Abrir folha final", command=self.open_final).pack(fill="x", pady=(6, 0))
        clock = ttk.Button(sheets, text=gui_relogio.TITLE, command=self.clock.choose)
        clock.pack(fill="x", pady=(6, 0))
        Tooltip(clock, gui_relogio.TIP, self)
        # Os resultados de uma pasta inteira (também os de outra vez) para a planilha oficial, e a ligação com ela.
        # (Na linha de baixo, a toda a largura: numa janela de 900 px, o resumo ao lado usa a largura que sobra.)
        official = ttk.Frame(overall)
        official.grid(row=1, column=0, columnspan=2, sticky="nw", pady=(6, 0))
        self.oficial.button(official, gui_oficial.FOLDER_TEXT, self.oficial.send_folder).pack(side="left")
        self.oficial.button(official, gui_oficial.HOME_FOLDER_TEXT,
                            lambda: self.oficial.send_folder(gui_oficial.TO_HOME)).pack(side="left", padx=(8, 0))
        undo = self.oficial.button(official, gui_desfazer.TITLE, self.oficial.undo)
        undo.pack(side="left", padx=(8, 0))
        Tooltip(undo, gui_desfazer.TIP, self)
        gear = ttk.Button(official, text="⚙", width=3, style="Icon.TButton", command=self.oficial.open_setup)
        gear.pack(side="left", fill="y", padx=(4, 0))
        Tooltip(gear, "Ligação com a planilha oficial", self)
        # Ao lado (pedido do analista em 17/12): quantos vídeos da fila já foram analisados e quantos
        # esperam e, em cada coluna da conferência, quantos mapas acertaram e erraram (``_show_summary``).
        self.summary = ttk.Frame(overall)
        self.summary.grid(row=0, column=1, sticky="nw", padx=(24, 0))
        self._summary_pending = False
        self._summary_later()          # (a primeira linha da fila veio antes do resumo existir)
        # (a altura que a faixa das abas ocupa sai daqui: ``_fit_tabs``)
        canvas = self.results_canvas = tk.Canvas(results_box, highlightthickness=0,
                                                 height=RESULTS_HEIGHT[small_screen] - 27)
        scroll = ttk.Scrollbar(results_box, orient="vertical", command=canvas.yview)
        self.results = ttk.Frame(canvas)
        self.results.columnconfigure(0, weight=1)
        self.results.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        window = canvas.create_window((0, 0), window=self.results, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(window, width=e.width))
        canvas.configure(yscrollcommand=scroll.set)
        canvas.grid(row=1, column=0, sticky="nsew")
        scroll.grid(row=1, column=1, sticky="ns")
        self.results_hint = ttk.Label(self.results, text="As partidas de cada vídeo aparecem aqui quando ele "
                                                         "termina.", style="Muted.TLabel")
        self.results_hint.grid(row=0, column=0, sticky="w")

        self.alerts.build(self.tabs)
        self.alerts.on_change = self._alerts_changed
        self.ia.build(self.alerts.page, row=5)
        self.regions.build(self.tabs)
        self.apply_theme(self.dark)
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            root.bind_all(sequence, self._on_wheel, add="+")
        root.after(100, self.poll)
        if found != configuracao.CERTO:
            self.log(CONFIG_SAID[found])
        if self.config_held:
            root.after(1000, self._config_later)
        if FROZEN:
            threading.Thread(target=self._cleanup, daemon=True).start()
            if cfg.get("auto_update", True):
                root.after(1500, lambda: self.check_updates(manual=False))

    # ------------------------------------------------------------- a configuração que não abriu

    def _config_later(self, wait: int = 2000) -> None:
        """Tenta de novo até o arquivo abrir, sem ele precisar fazer nada."""
        if not self.config_held:
            return
        if not self.config_opens():
            self.root.after(wait, lambda: self._config_later(min(2 * wait, 60_000)))

    def config_opens(self) -> bool:
        """O arquivo que estava preso já abre? Se abriu agora, a janela mostra o que ele tem."""
        if self.config_held and self._config_again():
            self.log("As suas configurações abriram.")
            self._show_answers()
            self.oficial.config_opened()
        return not self.config_held

    def keep(self, data: dict) -> None:
        """Guarda nas configurações o que ele acabou de mudar. Se o arquivo está preso agora, diz e tenta de novo sozinho."""
        if self.config_held:                             # (já foi dito, e ``_config_again`` junta tudo quando ele abrir)
            _save_config(data)
            return
        waiting, self.to_keep = bool(self.to_keep), self.to_keep | data
        if self._keep_again() and not waiting:
            text = CONFIG_SAID[configuracao.PRESO].replace("Não mexi nele: tento", "O que você mudou vale agora, mas ainda não "
                                                           "está guardado: tento")
            self.log(text)
            self.status.set(text)

    def _keep_again(self, wait: int = 0) -> bool:
        """Tenta guardar o que ficou para trás; True se ainda falta (e tenta outra vez daqui a pouco)."""
        if self.to_keep and _save_config(self.to_keep):
            self.to_keep = {}
            if wait:
                self.log("Agora as suas configurações estão guardadas.")
        if self.to_keep and (wait or not self._keeping):
            self._keeping = True
            self.root.after(max(wait, 2000), lambda: self._keep_again(min(2 * max(wait, 2000), 60_000)))
        elif wait:
            self._keeping = False
        return bool(self.to_keep)

    def _config_again(self) -> bool:
        """O arquivo das configurações não abriu quando o programa abriu, e a janela mostrou a cópia ou nada. Se ele abre
        agora, junta o que está guardado com o que ele mudou enquanto isso: gravar só o que a janela mostrava apagaria os
        gabaritos dele."""
        if not self.config_held:
            return True
        cfg, found = configuracao.preparar()
        if found == configuracao.PRESO:
            return False
        self.config_held = False
        shown = self.at_open["answers"]
        saved = [p for p in _config_answers(cfg) if p in self.answers_files or p not in shown]
        self.answers_files = list(dict.fromkeys([*saved, *(p for p in self.answers_files if p not in shown)]))
        if self.answers_files != _config_answers(cfg):
            self.keep({"answers_files": self.answers_files})
        if self.dark != self.at_open["dark_mode"]:
            self.keep({"dark_mode": self.dark})
        elif bool(cfg.get("dark_mode", False)) != self.dark:
            self.apply_theme(not self.dark)
        if self.kills.get() == self.at_open["kills"]:
            self.kills.set(cfg.get("kills", True))
        if self.effort.get() == self.at_open["effort"]:
            self.effort.set(effort.LABELS.get(cfg.get("effort", effort.LIGHT), effort.LABELS[effort.LIGHT]))
        return True

    # ------------------------------------------------------------- modo escuro

    def toggle_theme(self) -> None:
        self.apply_theme(not self.dark)
        self.keep({"dark_mode": self.dark})

    def apply_theme(self, dark: bool) -> None:
        self.dark = dark
        pal = self.palette = theme.apply_styles(self.style, dark, self.light_theme)
        tkapp = self.root.tk
        bg = {"background": pal.bg} if dark else None
        for widget in (self.root, self.table_canvas, self.results_canvas):
            theme.recolor(tkapp, str(widget), bg)
        theme.recolor(tkapp, str(self.log_box), theme.text_colors(pal))
        for combo in self.comboboxes:
            listbox = theme.combobox_listbox(combo)
            if listbox:
                theme.recolor(tkapp, listbox, theme.listbox_colors(pal))
        # ícone: lua no modo claro (clique para escurecer), sol no escuro
        size = max(16, round(18 * self.root.winfo_fpixels("1i") / 96))
        self.theme_icon = theme.icon_image("sun" if dark else "moon", size, pal.icon, master=self.root)
        self.theme_button.configure(image=self.theme_icon)
        self.oficial.apply_theme()
        self.clock.apply_theme()
        self.alerts.apply_theme()
        self.regions.apply_theme()
        self._fit_tabs()
        self.root.after(10, lambda: theme.set_title_bar(self.root, dark))

    def _cleanup(self) -> None:
        """Na abertura: apaga o instalador da última atualização e vídeos que sobraram."""
        from . import updater
        from .job import cleanup_videos

        freed = updater.cleanup_downloads() + cleanup_videos()
        if freed > 50e6:
            self.log(f"Limpeza: {freed / 1e6:.0f} MB de arquivos temporários apagados.")

    # ------------------------------------------------------------- tabela da fila

    def add_row(self, link: str = "") -> QueueRow:
        row = QueueRow(self.next_row_id, tk.StringVar(value=link), tk.StringVar(), tk.StringVar(),
                       tk.StringVar(value=""), new_scrim=tk.BooleanVar(value=False))
        self.next_row_id += 1
        self.rows.append(row)
        r = len(self.rows)
        number = ttk.Label(self.table, text=str(r))
        # "Scrim nova": à esquerda do link, desmarcada de saída e sempre ligada (também com o vídeo rodando e depois de
        # pronto: só vale na hora do envio para a oficial). O Tab passa por ela, antes do link; o espaço marca.
        scrim = ttk.Checkbutton(self.table, variable=row.new_scrim)
        Tooltip(scrim, SCRIM_TIP, self)
        row.new_scrim.trace_add("write", lambda *_: self._scrim_changed(row))
        entry = ttk.Entry(self.table, textvariable=row.link)
        file_button = ttk.Button(self.table, text="Arquivo...", width=9, command=lambda: self.pick_file(row))
        start = ttk.Entry(self.table, textvariable=row.start, width=8)
        end = ttk.Entry(self.table, textvariable=row.end, width=8)
        status = ttk.Label(self.table, textvariable=row.status, width=22, cursor="hand2")
        status.bind("<Button-1>", lambda _e: self.show_row_error(row))
        remove = ttk.Button(self.table, text="✕", width=3, command=lambda: self.remove_row(row))
        row.widgets = [number, scrim, entry, file_button, start, end, status, remove]
        for widget in (scrim, entry, file_button, start, end, remove):
            widget.bind("<<TraverseIn>>", lambda _e: self._row_in_sight(row), add="+")
        # Vídeo colado enquanto a fila roda: entra no fim da fila na hora.
        row.link.trace_add("write", lambda *_: self._link_changed(row))
        self._grid_rows()
        self._summary_later()
        self._auto_queue(row)
        entry.focus_set()
        self.root.after_idle(lambda: self.table_canvas.yview_moveto(1.0))   # mostra a linha nova
        return row

    def _grid_rows(self) -> None:
        for r, row in enumerate(self.rows, start=1):
            for col, widget in enumerate(row.widgets):
                # (a caixinha no meio da coluna dela, embaixo do título "Scrim nova")
                widget.grid(row=r, column=col, sticky="ew" if col == LINK_COLUMN else "" if col == 1 else "w", padx=2,
                            pady=2)
            row.widgets[0].configure(text=str(r))

    def _row_in_sight(self, row: QueueRow) -> None:
        """O Tab chegou num campo desta linha: a lista rola até a linha aparecer inteira. Na tela baixa só cabe uma
        linha à vista, e a caixinha "Scrim nova" (ou o link) da seguinte seria mexida sem ele ver. O clique do mouse não
        passa por aqui: quem clicou já está vendo."""
        canvas = self.table_canvas
        whole, view = self.table.winfo_height(), canvas.winfo_height()
        placed = [w for w in row.widgets if w.winfo_ismapped()]
        if not placed or whole <= view:
            return
        # (a 1ª linha leva os títulos das colunas junto)
        top = 0 if row is self.rows[0] else min(w.winfo_y() for w in placed) - 2
        bottom = max(w.winfo_y() + w.winfo_height() for w in placed) + 2
        first = canvas.canvasy(0)
        if top < first:
            canvas.yview_moveto(top / whole)
        elif bottom > first + view:
            canvas.yview_moveto((bottom - view) / whole)

    def _fit_table(self) -> None:
        """Altura da área da fila: a tabela inteira até ~8 vídeos; mais que isso, rola."""
        self.table_canvas.configure(scrollregion=self.table_canvas.bbox("all"))
        needed = self.table.winfo_reqheight()
        row_h = self._row_height()
        limit = int(row_h * (TABLE_VISIBLE_ROWS + 0.8))
        limit = min(limit, max(int(row_h * 3.8), int(self.root.winfo_screenheight() * 0.3)))   # tela pequena
        self.table_canvas.configure(height=min(needed, limit))
        self._table_scrollbar()

    def _row_height(self) -> int:
        return max((w.winfo_reqheight() for r in self.rows[:1] for w in r.widgets), default=26) + 4

    def _table_scrollbar(self) -> None:
        """Barra de rolagem da fila quando a tabela não cabe: por ter muitos vídeos, ou porque a
        janela ficou baixa e a fila encolheu (``_fit_rows``)."""
        shown = self.table_canvas.winfo_height() if self.table_canvas.winfo_ismapped() else 0
        room = shown if shown > 1 else int(self.table_canvas.cget("height"))
        if self.table.winfo_reqheight() > room + 1:
            self.table_scroll.grid()
        else:
            self.table_scroll.grid_remove()
            self.table_canvas.yview_moveto(0)

    def _fit_rows(self) -> None:
        """Quem cresce e quem encolhe com a altura da janela. Sobrando altura, vai toda para os
        resultados. Faltando, sai primeiro da lista de vídeos (até umas 2 linhas, que rolam): o
        que importa ver são os resultados, não os links. Só depois os resultados encolhem."""
        # (com a outra aba à vista, esta guarda o tamanho de antes: a conta fica para quando ela voltar)
        short = (self.main.winfo_ismapped() and self.main.winfo_height() > 1
                 and self.main.winfo_height() < self.main.winfo_reqheight())
        keep = self.table_box.winfo_reqheight() - self.table_canvas.winfo_reqheight() + int(self._row_height() * 1.8)
        self.main.rowconfigure(2, weight=100 if short else 0, minsize=keep if short else 0)
        self.main.rowconfigure(6, weight=10 if short else 0, minsize=self.log_min if short else 0)
        self.main.rowconfigure(7, weight=1)

    def _fit_tabs(self) -> None:
        """As abas (0.17.62) não tiram largura nem altura do que a janela já tinha. A moldura delas muda de tema para
        tema (a do Windows, a do modo escuro), então ela é medida a cada troca de modo, numa cópia que nunca aparece na
        tela: a folga dos lados da 1ª aba deixa o conteúdo a ``MARGIN`` px da borda da janela, como antes, e a altura
        que a faixa das abas e a moldura ocupam sai dos resultados (a janela pede a altura que pedia antes).

        A medida não pode sair da janela de verdade: com a altura dos resultados dependendo do tamanho da janela, e o
        tamanho da janela dependendo dela, a janela ficava se redesenhando sem parar quando a letra mudava."""
        inside = 600                                  # (mais largo que os títulos das abas, que também pedem largura)
        probe = ttk.Notebook(self.root)
        for title in (QUEUE_TAB, gui_alertas.TAB_TEXT, gui_regioes.TAB_TEXT):
            probe.add(ttk.Frame(probe, width=inside, height=inside), text=title)
        probe.update_idletasks()
        frame_w, frame_h = probe.winfo_reqwidth() - inside, probe.winfo_reqheight() - inside
        probe.destroy()
        if not (0 <= frame_w <= 2 * MARGIN and 0 <= frame_h <= 80):
            return                                    # (um tema que mede de outro jeito: fica como abriu)
        side = max(0, MARGIN - TABS_SIDE - frame_w // 2)
        padding = (side, PAGE_PAD, side, PAGE_PAD)
        if tuple(int(str(v)) for v in self.main.cget("padding")) != padding:
            self.main.configure(padding=padding)
        # antes das abas: 16 em cima, o cabeçalho com 10 embaixo, e 16 embaixo de tudo. Com elas, o mesmo mais a moldura.
        extra = frame_h + (SHELL_TOP + HEADER_GAP + TABS_SIDE + 2 * PAGE_PAD) - (2 * MARGIN + 10)
        whole = RESULTS_HEIGHT[self.small_screen]
        height = max(whole // 2, whole - max(0, extra))
        if int(self.results_canvas.cget("height")) != height:
            self.results_canvas.configure(height=height)

    def _on_wheel(self, event) -> None:
        """Roda do mouse: rola a área com rolagem (fila ou resultados) que está embaixo do mouse."""
        widget = self.root.winfo_containing(event.x_root, event.y_root)
        up = getattr(event, "delta", 0) > 0 or getattr(event, "num", 0) == 4
        while widget is not None:
            if widget in (self.table_canvas, self.results_canvas, self.regions.canvas) or getattr(widget, "rolls", False):
                widget.yview_scroll(-1 if up else 1, "units")
                return
            widget = widget.master

    def _scrim_changed(self, row: QueueRow) -> None:
        """A caixinha "Scrim nova" mudou. Com o vídeo já pronto, a marca gravada na pasta dele acompanha (é de lá que o
        envio para a oficial a lê) e o bloco dele nos resultados mostra. Se ele colou outro link por cima do vídeo
        pronto, a caixinha já fala do vídeo novo: a pasta do antigo fica como estava."""
        if row.out_dir is not None and row.out_dir.is_dir() and self._still_its_video(row):
            self._save_scrim(row)
        self._video_notes(row)

    def _still_its_video(self, row: QueueRow) -> bool:
        """O link da linha ainda é o do vídeo que ela mostra nos resultados (o da pasta ``row.out_dir``)?"""
        from .links import video_key

        return row.out_key is None or video_key(row.link.get()) == row.out_key

    def _save_scrim(self, row: QueueRow) -> None:
        """Grava (marcada) ou apaga (desmarcada) a marca de scrim nova na pasta de resultados do vídeo."""
        try:
            scrim_nova.gravar(row.out_dir, bool(row.new_scrim.get()))
        except OSError as exc:
            self.log(f"Não deu para gravar a marca de scrim nova em {row.out_dir}: {exc}")

    def _scrim_from_folder(self) -> None:
        """A resposta "é scrim nova" dada na janela do envio marca a pasta do vídeo (``oficial_envio``). A caixinha da
        fila acompanha, para a janela não dizer uma coisa e a pasta outra. Só nesse sentido: desmarcar é com ele."""
        for row in self.rows:
            if (row.out_dir is not None and row.new_scrim is not None and not row.new_scrim.get()
                    and self._still_its_video(row) and scrim_nova.ler(row.out_dir)):
                row.new_scrim.set(True)

    def _link_changed(self, row: QueueRow) -> None:
        if row.state == DUPLICATE:
            self.set_row_state(row, NEW)
        self._auto_queue(row)
        self._summary_later()
        if row.out_dir is not None:
            # outro link por cima de um vídeo pronto: a caixinha "Scrim nova" deixa de valer para a pasta do antigo (e
            # volta a valer se o link voltar)
            self._scrim_changed(row)

    def _auto_queue(self, row: QueueRow) -> None:
        if self.busy() and row.state == NEW and row.link.get().strip():
            if not self._mark_if_duplicate(row):
                self.set_row_state(row, QUEUED)

    def _mark_if_duplicate(self, row: QueueRow) -> bool:
        """Se uma linha ANTERIOR da tabela já tem o mesmo vídeo, marca esta como repetida."""
        from .links import video_key

        key = video_key(row.link.get())
        for number, other in enumerate(self.rows, start=1):
            if other is row:
                return False
            if other.link.get().strip() and other.state != DUPLICATE and video_key(other.link.get()) == key:
                self.set_row_state(row, DUPLICATE, f"Repetido (= linha {number})")
                return True
        return False

    def _keys(self) -> tuple[list | None, list | None, list | None, list]:
        """Gabaritos de W/L, de bans e de kills das planilhas escolhidas (para as colunas de
        gabarito da planilha geral) e todas as partidas delas, também as em branco
        (``answers.listed_rows``); planilha que não abre fica de fora desta vez. A do Google
        vem da cópia baixada (a fila baixa de novo a cada vídeo): a janela não espera a internet."""
        from .answers import combine, listed_rows, read_answer_file

        files = []
        for path in self.answers_files:
            try:
                files.append(read_answer_file(path, cached=True))
            except Exception:  # noqa: BLE001 - planilha aberta/sumiu: fica a coluna que já estava
                pass
        return (*combine(files), listed_rows(files))

    def _answer_kind(self, path: str) -> str:
        """Do que é a planilha, para mostrar na lista (lida uma vez; a do Google, da cópia já baixada)."""
        from .answers import SheetError, read_answer_file

        if path not in self.answer_kinds:
            try:
                kind = read_answer_file(path, cached=True).kind or "não reconhecida"
            except FileNotFoundError:
                kind = "não encontrada"
            except SheetError:
                kind = "não deu para baixar"
            except Exception:  # noqa: BLE001
                kind = "não deu para abrir"
            self.answer_kinds[path] = kind
        return self.answer_kinds[path]

    def _px(self, pixels: int) -> int:
        """Pixels medidos a 100% de escala -> na escala da tela."""
        return round(pixels * self.root.winfo_fpixels("1i") / 96)

    def _show_answers(self) -> None:
        for w in self.answers_box.winfo_children():
            w.destroy()
        if not self.answers_files:
            ttk.Label(self.answers_box, text="nenhuma", style="Muted.TLabel").grid(row=0, column=0, sticky="w")
            return
        from .answers import answer_name

        for r, path in enumerate(self.answers_files):
            kind = self._answer_kind(path)
            bad = kind in ("não reconhecida", "não encontrada", "não deu para abrir", "não deu para baixar")
            # a planilha única tem W/L, bans e kills: o tipo quebra a linha em vez de alargar a janela
            ttk.Label(self.answers_box, text=f"{answer_name(path)}  ({kind})", wraplength=self._px(420),
                      style="Miss.TLabel" if bad else "TLabel").grid(row=r, column=0, sticky="w")
            # em cima da linha, como os botões do lado (no meio, ficava mais baixo que eles quando o
            # nome da planilha quebra em duas ou três linhas)
            ttk.Button(self.answers_box, text="Tirar", width=6,
                       command=lambda p=path: self.set_answers([x for x in self.answers_files if x != p])
                       ).grid(row=r, column=1, sticky="n", padx=(8, 0), pady=(0, 2))

    def open_combined(self) -> None:
        from .report import write_combined_sheet

        path = write_combined_sheet(self.results_folder(), *self._keys())
        if path is None:
            messagebox.showinfo("R6 Rounds", "Ainda não há vídeos analisados (ou a planilha geral está aberta no "
                                             "Excel: feche e tente de novo).")
            return
        open_path(path)

    def open_final(self) -> None:
        """A folha final do conjunto (``folha``), refeita na hora: entra o que ele marcou com "Já vi"."""
        from .folha import mais_recente, refazer

        path = refazer(self.results_folder() if self.claimed_set else mais_recente(self.results_folder()) or self.results_folder())
        if path is None:
            messagebox.showinfo("R6 Rounds", "Ainda não há folha final: ela sai quando o primeiro vídeo do conjunto termina de ser analisado "
                                             "nesta versão. Se ele já terminou, veja o motivo no registro.")
            return
        open_path(path)

    def _answers_ready(self) -> bool:
        """Antes de começar a fila: as planilhas de gabarito escolhidas ainda estão lá?
        Se alguma sumiu (movida, renomeada), avisa agora, e não só no registro depois de
        cada vídeo (a do Google é baixada a cada vídeo; aqui basta a cópia que já existe).
        Devolve False se o analista preferiu não começar."""
        from .answers import read_answer_file
        from .job import answers_problem

        for path in list(self.answers_files):
            try:
                read_answer_file(path, cached=True)
                continue
            except Exception as exc:  # noqa: BLE001
                problem = answers_problem(path, exc)
            choice = messagebox.askyesnocancel(
                "R6 Rounds", f"Gabaritos: {problem}\n\nSem essa planilha, os vídeos são analisados normalmente, "
                             "mas sem a conferência ACERTOU/ERROU dela.\n\nSim: escolher a planilha agora\nNão: "
                             "analisar sem ela\nCancelar: não começar")
            if choice is None:
                return False
            if choice and not self.pick_answers():
                return False
        return True

    def pick_answers(self) -> bool:
        """Adiciona planilhas de gabarito (W/L, bans e/ou kills, o tipo é reconhecido pelos títulos)."""
        from .answers import ANSWERS_TYPES

        chosen = filedialog.askopenfilenames(title="Planilhas de gabarito (W/L, bans e/ou kills)",
                                             filetypes=ANSWERS_TYPES)
        if not chosen:
            return False
        if isinstance(chosen, str):
            chosen = self.root.tk.splitlist(chosen)
        return self.add_answers(chosen)

    def pick_sheet_link(self) -> bool:
        """Adiciona o link de uma planilha do Google Sheets (baixada a cada vídeo, para conferir)."""
        from .answers import is_sheet_link

        link = simpledialog.askstring(
            "Gabarito do Google Sheets",
            "Cole o link da planilha do Google Sheets com os gabaritos.\n\n"
            "Ela precisa estar compartilhada por link: no Google Sheets, Compartilhar > Acesso geral >\n"
            "\"Qualquer pessoa com o link\" (Leitor). Se a planilha oficial não pode ficar assim, use uma\n"
            "cópia com IMPORTRANGE só das abas de gabarito: ela se atualiza sozinha.\n\n"
            "O programa baixa a planilha a cada vídeo (sem internet, usa a última cópia baixada).",
            parent=self.root)
        if not link or not link.strip():
            return False
        if not is_sheet_link(link):
            messagebox.showerror("R6 Rounds", "Isso não é um link de planilha do Google Sheets (o link começa com "
                                              "https://docs.google.com/spreadsheets/d/...).")
            return False
        return self.add_answers([link.strip()])

    def add_answers(self, chosen) -> bool:
        """Lê as planilhas (arquivos ou links do Google) e põe na lista as que têm gabarito."""
        from .answers import answer_name, is_sheet_link, read_answer_file

        added = []
        for path in chosen:
            if is_sheet_link(path):
                self.status.set("Baixando a planilha do Google...")
                self.root.update_idletasks()
            try:
                found = read_answer_file(path)
            except Exception as exc:  # noqa: BLE001
                messagebox.showerror("R6 Rounds", f"Não consegui ler {answer_name(path)}:\n{exc}")
                continue
            if not found.kind:
                messagebox.showwarning(
                    "R6 Rounds", f"Não achei gabarito em {answer_name(path)}. Os títulos (na primeira linha) "
                                 "precisam ser de um gabarito de W/L (Team Name, Round Number, Mapa, W OR L, Date) "
                                 "ou de bans (DAY, TEAM, MAP e, a partir da primeira coluna com \"BANS\" no "
                                 "título, os 12 bans: nossos de defesa, deles de ataque, nossos de ataque, deles "
                                 "de defesa; com a coluna RESULT, o placar final do mapa também é conferido) "
                                 "ou de kills (Map, Date e Kills e Died de cada jogador: Atom Kills, "
                                 "Atom Died, GMZ Kills...; Nome e OPK OR OPD para o primeiro duelo).")
                continue
            if found.note:
                messagebox.showwarning("R6 Rounds", f"Gabaritos: {found.note}.")
            self.answer_kinds[path] = found.kind
            added.append(path)
        if not added:
            return False
        # as planilhas que sumiram (movidas, renomeadas) saem da lista; os links ficam
        keep = [p for p in self.answers_files if p not in added and (is_sheet_link(p) or Path(p).exists())]
        self.set_answers(keep + added)
        self.status.set("Gabaritos: " + "; ".join(f"{answer_name(p)} ({self.answer_kinds[p]})" for p in added) + ".")
        self.recheck_done()
        return True

    def recheck_done(self) -> None:
        """Planilhas de gabarito escolhidas (de novo): os vídeos já analisados nesta
        lista são conferidos agora (resultado, planilha do vídeo e geral)."""
        from .job import check_answers
        from .report import SHEET_FILE, save_video_sheet, write_combined_sheet

        done = [r for r in self.rows if r.state == DONE and r.result is not None and r.result.maps]
        if not done:
            return
        for row in done:
            check_answers(row.result, self.answers_files, log=self.log)
            if row.result.checks:
                if not save_video_sheet(row.result.maps, row.result.out_dir, row.result.source, row.result.checks,
                                        getattr(row.result, "alerts", None), veredito.do_resultado(row.result), same_run=True):
                    self.log(f"Planilha do vídeo sem a coluna Gabarito ({SHEET_FILE} aberta no Excel?).")
            self.show_result(row, row.result)
        if not self.busy():       # com a fila rodando, a planilha geral é refeita depois de cada vídeo
            write_combined_sheet(self.results_folder(), *self._keys())
        self.status.set(f"Gabaritos: {len(done)} vídeo(s) já analisado(s) conferido(s).")

    def set_answers(self, paths) -> None:
        """As planilhas de gabarito (um caminho, uma lista ou nada)."""
        from .job import answer_paths

        self.answers_files = list(dict.fromkeys(answer_paths(paths)))
        if self._config_again():
            self.keep({"answers_files": self.answers_files})
        self._show_answers()

    def import_spreadsheet(self) -> None:
        """Puxa os links de uma planilha (um vídeo por linha) para a fila, sem repetir vídeo.

        Com o nome do conjunto em branco, ele passa a ser o nome da planilha (pedido do
        analista, 0.17.37); um nome já digitado nunca é trocado."""
        from .job import set_name_from_file
        from .links import SPREADSHEET_TYPES, read_links, remove_duplicates, youtube_id

        path = filedialog.askopenfilename(title="Planilha com os links dos vídeos", filetypes=SPREADSHEET_TYPES)
        if not path:
            return
        try:
            found = read_links(path)
        except Exception as exc:  # noqa: BLE001 - arquivo corrompido, formato estranho...
            messagebox.showerror("R6 Rounds", f"Não consegui ler a planilha:\n{exc}")
            return
        youtube = [link for link in found if youtube_id(link)]
        others = [link for link in found if not youtube_id(link)]
        if others and messagebox.askyesno(
                "R6 Rounds", f"A planilha tem {len(others)} link(s) que não são de vídeo do YouTube "
                             f"(ex.: {others[0][:80]}).\n\nIncluir esses também?"):
            youtube = [link for link in found if youtube_id(link) or link in others]
        if not youtube:
            messagebox.showinfo("R6 Rounds", "Não achei links de vídeo nessa planilha.")
            return
        existing = [r.link.get() for r in self.rows if r.link.get().strip()]
        new, repeated = remove_duplicates(youtube, existing)
        empty = [r for r in self.rows if not r.link.get().strip() and r.state in (NEW, QUEUED)]
        for link in new:
            if empty:
                row = empty.pop(0)
                row.new_scrim.set(False)          # (vídeo de lista importada não traz a marca de scrim nova)
                row.link.set(link)
            else:
                self.add_row(link)
        message = f"{len(new)} vídeo(s) adicionado(s) à fila."
        if repeated:
            message += (f" {len(repeated)} link(s) repetido(s) ignorado(s) (o mesmo vídeo já estava na fila "
                        "ou aparecia de novo na planilha, só com outro horário).")
        name = set_name_from_file(path) if new and not self.set_name.get().strip() else None
        if name:
            self.set_name.set(name)
            message += f" Nome do conjunto: \"{name}\" (o nome da planilha)."
        self.status.set(message)
        self.log(f"Planilha {Path(path).name}: {message}")
        if repeated or not new:
            messagebox.showinfo("R6 Rounds", message)

    def remove_row(self, row: QueueRow) -> None:
        if row.state == RUNNING:
            return
        for widget in row.widgets:
            widget.destroy()
        if row.result_frame is not None:
            row.result_frame.destroy()
        self.rows.remove(row)
        self.alerts.remove(row.id)
        if not self.rows:
            self.add_row()
        self._grid_rows()
        self._summary_later()

    def set_row_state(self, row: QueueRow, state: str, text: str | None = None) -> None:
        row.state = state
        self._summary_later()
        labels = {NEW: "", QUEUED: "Na fila", RUNNING: "Começando...", DONE: "Pronto ✓", FAILED: "Erro ✗ (clique)",
                  DUPLICATE: "Repetido"}
        row.status.set(text if text is not None else labels[state])
        editable = state in (NEW, QUEUED, FAILED, DONE, DUPLICATE)
        for widget in row.widgets[EDITABLE]:
            widget.configure(state="normal" if editable else "disabled")
        row.widgets[-1].configure(state="disabled" if state == RUNNING else "normal")
        row.widgets[-2].configure(style="Ok.TLabel" if state == DONE else "Err.TLabel" if state == FAILED else "TLabel")

    def show_row_error(self, row: QueueRow) -> None:
        if row.state == FAILED and row.error:
            messagebox.showerror("R6 Rounds", row.error)

    def pick_file(self, row: QueueRow) -> None:
        path = filedialog.askopenfilename(
            title="Escolha o vídeo",
            filetypes=[("Vídeos", "*.mp4 *.mkv *.webm *.mov *.avi *.flv"), ("Todos os arquivos", "*.*")],
        )
        if path:
            row.link.set(path)

    # ------------------------------------------------------------- execução

    def log(self, text: str) -> None:
        self.queue.put(("log", text))

    def busy(self) -> bool:
        return self.worker is not None and self.worker.is_alive()

    def start_queue(self) -> None:
        if self.busy():
            return
        pending = [r for r in self.rows if r.link.get().strip() and r.state != DONE]
        if not pending:
            if any(r.state == DONE for r in self.rows) and messagebox.askyesno(
                    "R6 Rounds", "Todos os vídeos da fila já foram analisados. Analisar de novo?"):
                pending = [r for r in self.rows if r.link.get().strip()]
            else:
                if not any(r.link.get().strip() for r in self.rows):
                    messagebox.showinfo("R6 Rounds", "Cole o link de pelo menos um vídeo (ou escolha um arquivo).")
                return
        self.config_opens()                                  # (os gabaritos guardados entram antes de a fila começar)
        self.cookies_path = self._cookies_file()
        if not self._claim_set():
            return
        if not self._answers_ready():
            return
        self.effort_mode = effort.mode_from_label(self.effort.get())
        self.keep({"effort": self.effort_mode, "kills": self.kills.get()})
        for row in pending:
            if row.state == DUPLICATE:
                self.set_row_state(row, NEW)
        repeated = 0
        for row in pending:
            if self._mark_if_duplicate(row):
                repeated += 1
            else:
                self.set_row_state(row, QUEUED)
        if repeated:
            self.log(f"{repeated} link(s) repetido(s) na fila (mesmo vídeo de outra linha): não serão analisados "
                     "de novo.")
        if not any(r.state == QUEUED for r in pending):
            return
        self._open_log_file()
        self.run_button.configure(state="disabled")
        self.set_entry.configure(state="disabled")      # o conjunto não muda no meio da fila
        self.progress.configure(value=0)
        self.worker = threading.Thread(target=self.work, daemon=True)
        self.worker.start()

    def _open_log_file(self) -> None:
        """O log da fila também vai para registro.txt, na pasta de resultados: se
        um vídeo der erro, o arquivo mostra o que aconteceu (mande junto com o zip)."""
        from datetime import datetime

        self.log_path = self.results_folder() / LOG_FILE
        try:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a", encoding="utf-8") as fh:
                fh.write(f"\n===== fila iniciada em {datetime.now():%Y-%m-%d %H:%M} "
                         f"(R6 Rounds {__version__}) =====\n")
        except OSError:
            self.log_path = None

    def _save_log(self, text: str) -> None:
        if self.log_path is None:
            return
        try:
            with self.log_path.open("a", encoding="utf-8") as fh:
                fh.write(text.rstrip() + "\n")
        except OSError:
            self.log_path = None      # pasta sumiu, disco cheio: segue sem o arquivo

    def _claim_set(self) -> bool:
        """Confere e reserva o nome do conjunto (a pasta é criada já, para o nome não ser reusado).

        O nome é obrigatório: sem ele a fila não começa."""
        from .job import default_output_dir, set_name_problem
        from .parts import PART_SIZE, SetParts

        name = self.set_name.get().strip()
        root = default_output_dir()
        problem = set_name_problem(name, root, self.claimed_set)
        if problem and not name:
            problem = (f"Dê um nome para o conjunto (em cima da fila): os resultados vão para resultados\\<nome>, "
                       f"em subpastas de {PART_SIZE} em {PART_SIZE} vídeos.")
        if problem:
            messagebox.showerror("R6 Rounds", problem)
            self.set_entry.focus_set()
            return False
        if not (self.claimed_set and self.claimed_set.casefold() == name.casefold()):
            (root / name).mkdir(parents=True, exist_ok=True)
            self.claimed_set = name
            self.set_parts = SetParts(root / name)
            self.log(f"Conjunto \"{name}\": resultados em {root / name}, em subpastas de {PART_SIZE} em "
                     f"{PART_SIZE} vídeos ({name}_parte_1, {name}_parte_2...), na ordem em que os vídeos ficam "
                     "prontos")
        self.set_name.set(self.claimed_set)
        return True

    def results_folder(self) -> Path:
        from .job import default_output_dir

        root = default_output_dir()
        return root / self.claimed_set if self.claimed_set else root

    @staticmethod
    def _cookies_file() -> str | None:
        """O cookies.txt escolhido até a 0.17.39 (se ainda existe); senão o login automático procura
        Documentos\\R6 Rounds\\cookies.txt sozinho."""
        saved = _load_config().get("cookies_file")
        return saved if saved and Path(saved).is_file() else None

    def _next_job(self) -> None:
        """Chamado na janela quando o trabalho pede o próximo vídeo da fila.

        Pode ser pedido enquanto outro vídeo ainda é analisado (o download do
        próximo começa antes): aí não mexe na barra de progresso geral."""
        from .job import AUTO_LOGIN
        from .video import parse_time

        another_running = any(r.state == RUNNING for r in self.rows)
        for row in self.rows:
            # vídeos adicionados durante a análise também entram, na ordem da tabela
            if row.state not in (QUEUED, NEW) or not row.link.get().strip():
                continue
            try:
                start, end = parse_time(row.start.get()), parse_time(row.end.get())
            except ValueError:
                row.error = "Trecho inválido. Use por exemplo 53:00 ou 1:40:00."
                self.set_row_state(row, FAILED)
                continue
            job = {
                "row": row.id, "link": row.link.get().strip().strip('"'), "start": start, "end": end,
                "browser": AUTO_LOGIN, "cookies": self.cookies_path,
                "quality": QUALITY, "delete_video": True,
                "max_rounds": MAX_ROUNDS, "kills": self.kills.get(),
                "answers_files": list(self.answers_files),
                "output_dir": str(self.results_folder()),
                "parts": self.set_parts,
            }
            row.error = None
            self.set_row_state(row, RUNNING)
            if another_running:
                row.status.set("Baixando (próximo)")
            else:
                position = self.rows.index(row) + 1
                self.status.set(f"Vídeo {position} de {len(self.rows)}: começando...")
                self.progress.configure(value=0)
            self.jobs.put(job)
            return
        self.jobs.put(None)

    def work(self) -> None:
        """Roda a fila (numa thread própria). O PC não suspende enquanto isso."""
        from .power import stay_awake

        try:
            with stay_awake(self.log):
                self._work()
        finally:
            self.queue.put(("queue_done", None))

    def _work(self) -> None:
        from .analyze import Options
        from .banner import BannerReader
        from .job import (
            JobSettings, analysis_workers, analyze_video, default_output_dir, explain_error, fetch_video,
            finish_video, run_queue,
        )

        effort.set_mode(getattr(self, "effort_mode", effort.LIGHT))
        from . import job as job_module
        if job_module.remembered_login is None:
            # o jeito de baixar que funcionou da última vez (ou o que a opção "Vídeo privado?" guardava)
            cfg = _load_config()
            job_module.remembered_login = cfg.get("login_ok") or _OLD_BROWSER_CHOICE.get(cfg.get("browser", ""))
        workers = analysis_workers()
        try:
            # um leitor de OCR para cada análise que roda ao mesmo tempo
            while len(self.readers) < workers:
                self.queue.put(("status", "Carregando o leitor de texto (OCR)..."))
                self.readers.append(BannerReader())
        except BaseException as exc:  # noqa: BLE001
            self.log(traceback.format_exc())
            self.queue.put(("fatal", explain_error(exc)))
            return
        if effort.light():
            self.log("Uso do computador: leve (1 vídeo por vez, menos núcleos, prioridade baixa). "
                     "Para terminar mais rápido, escolha \"Rápido\" antes de analisar.")
        if workers > 1:
            self.log(f"Analisando até {workers} vídeos ao mesmo tempo ({os.cpu_count()} núcleos no processador).")
        first: list[dict] = []
        sheets = threading.Lock()      # planilha geral: um vídeo de cada vez

        def settings_for(job: dict) -> JobSettings:
            return JobSettings(
                browser=job["browser"], cookies=job["cookies"], max_height=job["quality"],
                delete_video=job["delete_video"],
                # o yt-dlp se atualiza só no primeiro download da fila
                update_ytdlp=job is first[0],
                output_dir=Path(job["output_dir"]),
                results_root=default_output_dir(),
                parts=job.get("parts"),
                options=Options(start=job["start"], end=job["end"], max_rounds=job["max_rounds"],
                                kills=job.get("kills", False)),
            )

        def next_job() -> dict | None:
            self.queue.put(("next_job", None))
            job = self.jobs.get()
            if job is not None and not first:
                first.append(job)
            return job

        def fetch(job: dict):
            log = self.row_log(job["row"])
            log(f"\n=== {job['link']} ===")
            return fetch_video(job["link"], settings_for(job), log=log)

        def analyze(job: dict, fetched, worker: int) -> None:
            def on_progress(pct: float, label: str, row_id=job["row"]) -> None:
                self.queue.put(("progress", (row_id, pct, label)))

            result = analyze_video(fetched, self.readers[worker], settings_for(job), log=self.row_log(job["row"]),
                                   on_progress=on_progress)
            # os arquivos do vídeo já estão gravados (na subpasta do conjunto): mesmo se a
            # conferência abaixo der erro, ele conta na subpasta dele
            job["out_dir"] = result.out_dir
            # Só agora, com a análise pronta, a planilha de gabaritos é lida e comparada
            # (e as planilhas ganham a coluna Gabarito).
            with sheets:
                finish_video(result, settings_for(job), job["answers_files"], log=self.row_log(job["row"]))
            self.queue.put(("row_done", (job["row"], result)))

        def on_error(job: dict, exc: BaseException) -> None:
            self.log(traceback.format_exc() if exc.__traceback__ else str(exc))
            self.queue.put(("row_error", (job["row"], explain_error(exc), job.get("out_dir"))))

        # O download do vídeo seguinte acontece enquanto os outros são analisados
        # (um baixa pela internet, os outros usam o processador).
        run_queue(next_job, fetch, analyze, on_error, workers=workers)

    def row_log(self, row_id: int):
        """Log de um vídeo da fila: o andamento do download vai para a linha dele."""
        def log(text: str) -> None:
            self.queue.put(("row_log", (row_id, text)))
            label = download_label(text)
            if label:
                self.queue.put(("row_status", (row_id, label)))
        return log

    def _row(self, row_id: int) -> QueueRow | None:
        return next((r for r in self.rows if r.id == row_id), None)

    def _show_analyzing(self) -> None:
        """Barra de baixo: o vídeo em análise (ou os vídeos, quando são dois ao mesmo tempo)."""
        running = [(self._row(row_id), pct, word) for row_id, (pct, word) in self.analyzing.items()]
        running = [(row, pct, word) for row, pct, word in running if row is not None and row.state == RUNNING]
        if not running:
            return
        if len(running) == 1:
            row, pct, word = running[0]
            self.status.set(f"Vídeo {self.rows.index(row) + 1} de {len(self.rows)}: {word.lower()}... {pct:.0f}%")
        else:
            parts = [f"vídeo {self.rows.index(row) + 1} {pct:.0f}%" for row, pct, _ in running]
            self.status.set(f"Analisando {len(running)} vídeos de {len(self.rows)}: " + ", ".join(parts))
        self.progress.configure(value=sum(pct for _, pct, _ in running) / len(running))

    def _append_log(self, text: str) -> None:
        """Escreve no log da janela e no registro.txt (já, não pela fila de mensagens)."""
        self.log_box.configure(state="normal")
        self.log_box.insert("end", text.rstrip() + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")
        self._save_log(text)

    def _video_saved(self, row: QueueRow, out_dir) -> None:
        """Os arquivos do vídeo de uma linha da fila estão na pasta: a marca "scrim nova" dela é gravada lá, como a
        caixinha está agora (ele pode ter marcado com o vídeo já rodando), e trocada se a caixinha mudar depois."""
        from .links import video_key

        row.out_dir, row.out_key = Path(out_dir), video_key(row.link.get())
        self._save_scrim(row)

    def _video_finished(self, out_dir) -> None:
        """O vídeo terminou (ou deu erro depois de gravar os arquivos): se a subpasta dele ficou
        completa, o aviso vai pela fila de mensagens, depois do que já está nela sobre o vídeo
        ("Arquivos salvos em", o erro): a cópia do registro.txt na subpasta sai com isso."""
        if out_dir is None or self.set_parts is None:
            return
        ready = self.set_parts.finished(Path(out_dir))
        if ready is not None:
            self.queue.put(("part_done", ready))

    def _part_ready(self, ready) -> None:
        """Uma subpasta do conjunto ficou pronta: avisa no log e põe nela uma cópia do registro.txt
        (para mandar só a subpasta, com o log junto)."""
        import shutil

        videos = f"{ready.videos} vídeo{'s' if ready.videos != 1 else ''}"
        if ready.again:
            self._append_log(f"Parte {ready.number} do conjunto pronta de novo ({videos}, com vídeo analisado "
                             f"de novo): {ready.folder}. Pode mandar essa pasta de novo.")
        else:
            self._append_log(f"Parte {ready.number} do conjunto pronta ({videos}): {ready.folder}. "
                             "Pode mandar essa pasta.")
        if self.log_path is not None:
            try:
                shutil.copyfile(self.log_path, ready.folder / LOG_FILE)
            except OSError:
                pass

    def poll(self) -> None:
        try:
            while True:
                kind, data = self.queue.get_nowait()
                if kind in ("log", "row_log"):
                    if kind == "row_log":
                        # cada linha com o número do vídeo na fila: com o download do próximo
                        # e duas análises ao mesmo tempo, as linhas de vídeos diferentes se misturam
                        row_id, data = data
                        row = self._row(row_id)
                        tag = f"[{self.rows.index(row) + 1}] " if row is not None else ""
                        data = "\n".join(tag + line if line.strip() else line for line in data.rstrip().split("\n"))
                    self._append_log(data)
                elif kind == "row_status":
                    row_id, text = data
                    row = self._row(row_id)
                    if row is not None and row.state == RUNNING:
                        row.status.set(text)
                elif kind == "status":
                    self.status.set(data)
                elif kind == "next_job":
                    self._next_job()
                elif kind == "progress":
                    row_id, pct, label = data
                    row = self._row(row_id)
                    word = {"varredura": "Analisando", "lobby": "Procurando lobby",
                            "nomes dos adversários": "Lendo os nomes", "ia": "Conferindo com a IA"}.get(label, "Reanalisando")
                    if row is not None:
                        row.status.set(f"{word} {pct:.0f}%")
                        self.analyzing[row_id] = (pct, word)
                        self._show_analyzing()
                elif kind == "row_done":
                    row_id, result = data
                    self.analyzing.pop(row_id, None)
                    row = self._row(row_id)
                    if row is not None:
                        row.result = result
                        self._video_saved(row, result.out_dir)
                        self.set_row_state(row, DONE)
                        self.alerts.show(row, result)
                        self.show_result(row, result)
                    self._video_finished(result.out_dir)
                elif kind == "row_error":
                    row_id, message, out_dir = data
                    self.analyzing.pop(row_id, None)
                    row = self._row(row_id)
                    if row is not None:
                        row.error = message
                        if out_dir is not None:       # (os arquivos do vídeo ficaram gravados: a marca vai com eles)
                            self._video_saved(row, out_dir)
                        self.set_row_state(row, FAILED)
                        self.alerts.remove(row.id)
                        self.show_error(row, message)
                    self._video_finished(out_dir)
                elif kind == "part_done":
                    self._part_ready(data)
                elif kind == "queue_done":
                    self.analyzing.clear()
                    from . import job as job_module
                    if job_module.remembered_login:
                        _save_config({"login_ok": job_module.remembered_login})
                    if self.set_parts is not None:
                        # a última subpasta, mesmo com menos de 4 vídeos, fica pronta no fim da fila
                        # (o aviso vai pela fila de mensagens, depois do log do último vídeo)
                        for ready in self.set_parts.close():
                            self.queue.put(("part_done", ready))
                    self.run_button.configure(state="normal")
                    self.set_entry.configure(state="normal")
                    self.progress.configure(value=100)
                    done = sum(r.state == DONE for r in self.rows)
                    failed = [r for r in self.rows if r.state == FAILED]
                    summary = f"Fila terminada: {done} vídeo(s) analisado(s)."
                    if failed:
                        summary += f" {len(failed)} com erro (clique em 'Erro' na tabela para ver)."
                    self.status.set(summary)
                    if failed and len(failed) == len([r for r in self.rows if r.link.get().strip()]):
                        messagebox.showerror("R6 Rounds", failed[0].error or "Erro.")
                elif kind == "fatal":
                    self.run_button.configure(state="normal")
                    self.set_entry.configure(state="normal")
                    for row in self.rows:
                        if row.state in (QUEUED, RUNNING):
                            self.set_row_state(row, NEW)
                    messagebox.showerror("R6 Rounds", data)
                elif kind.startswith("oficial"):
                    self.oficial.on_event(kind, data)
                    self._scrim_from_folder()
                elif kind.startswith("relogio"):
                    self.clock.on_event(kind, data)
                elif kind.startswith("regioes"):
                    self.regions.on_event(kind, data)
                elif kind.startswith("ia_"):
                    self.ia.on_event(kind, data)
                elif kind.startswith("update"):
                    self.on_update_event(kind, data)
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    # ------------------------------------------------------------- atualização

    def check_updates(self, manual: bool) -> None:
        if not FROZEN:
            if manual:
                messagebox.showinfo("R6 Rounds", "Rodando pelo código-fonte: atualize com 'git pull' "
                                                 "(ou baixe o instalador da página de Releases).")
            return
        self.update_button.configure(state="disabled")
        token = _load_config().get("github_token")

        def worker():
            from . import updater

            try:
                self.queue.put(("update_found", (updater.check(token), manual)))
            except updater.NeedsToken:
                self.queue.put(("update_token", manual))
            except Exception as exc:  # sem internet, GitHub fora do ar...
                self.queue.put(("update_failed", (str(exc), manual)))

        threading.Thread(target=worker, daemon=True).start()

    def on_update_event(self, kind: str, data) -> None:
        from . import updater

        if kind == "update_found":
            self.update_button.configure(state="normal")
            update, manual = data
            if update is None:
                if manual:
                    messagebox.showinfo("R6 Rounds", f"Você já está com a versão mais nova ({__version__}).")
                return
            if self.busy() or self.oficial.running or self.ia.conferindo:
                if manual:
                    waiting = ("a fila" if self.busy() else "o envio para a planilha oficial" if self.oficial.running
                               else "a conferência da IA")
                    messagebox.showinfo("R6 Rounds", f"Há uma versão nova ({update.version}). Espere {waiting} "
                                                     "terminar e clique em 'Verificar atualização' de novo.")
                return
            notes = "\n".join(update.notes.splitlines()[:12])
            if not messagebox.askyesno(
                "Atualização disponível",
                f"Há uma versão nova do R6 Rounds: {update.version} (você tem {__version__}).\n\n"
                f"{notes}\n\nAtualizar agora? O programa vai fechar, instalar e abrir de novo.",
            ):
                return
            self.run_button.configure(state="disabled")
            self.update_button.configure(state="disabled")
            token = _load_config().get("github_token")

            def worker():
                try:
                    path = updater.download(update, token, progress=lambda d, t: self.queue.put(
                        ("update_progress", (d, t))))
                    self.queue.put(("update_ready", path))
                except Exception as exc:
                    self.queue.put(("update_failed", (str(exc), True)))

            threading.Thread(target=worker, daemon=True).start()
            self.status.set("Baixando a atualização...")
        elif kind == "update_progress":
            done, total = data
            if total:
                self.progress.configure(value=100 * done / total)
                self.status.set(f"Baixando a atualização... {100 * done / total:.0f}% de {total / 1e6:.0f} MB")
        elif kind == "update_ready":
            if self.oficial.running:        # não fecha o programa no meio de uma gravação na planilha
                self.root.after(1000, lambda: self.on_update_event(kind, data))
                return
            if self.ia.conferindo:          # (começada durante o download: o programa fecharia no meio de uma pasta)
                self.status.set("Atualização baixada: espera a conferência da IA terminar (o botão \"Parar\" fica na aba Alertas).")
                self.root.after(1000, lambda: self.on_update_event(kind, data))
                return
            self.status.set("Instalando a atualização...")
            try:
                updater.install(data)
            except Exception as exc:
                messagebox.showerror("R6 Rounds", f"Não consegui abrir o instalador: {exc}")
                self.run_button.configure(state="normal")
                self.update_button.configure(state="normal")
                return
            self.root.after(800, self.root.destroy)
        elif kind == "update_token":
            self.update_button.configure(state="normal")
            manual = data
            cfg = _load_config()
            if not manual and cfg.get("token_asked"):
                return  # já perguntou uma vez; não insiste a cada abertura
            _save_config({"token_asked": True})
            token = simpledialog.askstring(
                "Atualização automática",
                "O repositório do R6 Rounds é privado, então para procurar versões novas o programa\n"
                "precisa de um token de leitura do GitHub (passo a passo no README, seção\n"
                "'Atualização automática'). Cole o token aqui, ou cancele para pular:",
                parent=self.root, show="*",
            )
            if token:
                _save_config({"github_token": token.strip()})
                self.check_updates(manual=True)
        elif kind == "update_failed":
            self.update_button.configure(state="normal")
            if not self.busy():
                self.run_button.configure(state="normal")
            message, manual = data
            if manual:
                messagebox.showerror("R6 Rounds", f"Não consegui verificar/baixar a atualização:\n{message}")

    # ------------------------------------------------------------- resultados

    def copy(self, text: str, message: str = "Copiado! Cole na coluna da planilha (Ctrl+V).") -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update()
        self.status.set(message)

    def show_error(self, row: QueueRow, message: str) -> None:
        """Vídeo que deu erro também ganha um quadro nos resultados (não some da lista)."""
        if self.results_hint is not None:
            self.results_hint.destroy()
            self.results_hint = None
        if row.result_frame is not None:
            row.result_frame.destroy()
        position = self.rows.index(row) + 1
        box = ttk.LabelFrame(self.results, text=f"Vídeo {position}: {row.link.get().strip()}", padding=(10, 6))
        box.grid(row=row.id, column=0, sticky="ew", pady=(0, 8))
        box.columnconfigure(0, weight=1)
        row.result_frame = box
        ttk.Label(box, text="ERRO: este vídeo não foi analisado", style="Miss.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(box, text=message, wraplength=760, justify="left").grid(row=1, column=0, sticky="w", pady=(2, 0))
        if self.log_path is not None:
            ttk.Label(box, text=f"O log completo está em {self.log_path} (mande junto se precisar de ajuda).",
                      style="Muted.TLabel", wraplength=760, justify="left").grid(row=2, column=0, sticky="w",
                                                                                pady=(2, 0))

    def show_result(self, row: QueueRow, result) -> None:
        from .report import current_sheet, score_line

        self._summary_later()          # a conferência pode ter mudado (gabaritos escolhidos de novo)
        if self.results_hint is not None:
            self.results_hint.destroy()
            self.results_hint = None
        if row.result_frame is not None:
            row.result_frame.destroy()
        position = self.rows.index(row) + 1
        box = ttk.LabelFrame(self.results, text=f"Vídeo {position}: {result.source.title}", padding=(10, 6))
        box.grid(row=row.id, column=0, sticky="ew", pady=(0, 8))
        row.result_frame = box
        if not result.maps:
            ttk.Label(box, text="Nenhum round encontrado. Confira o link/trecho do vídeo.", style="Miss.TLabel").grid(
                row=0, column=0, columnspan=3, sticky="w")
        checks = {c.map_number: c for c in (getattr(result, "checks", None) or [])}
        # Conferência com os gabaritos (feita depois da análise): tabelinha à direita, sempre com as
        # 6 colunas (pedido do analista em 16/12: até a 0.17.13 as do Placar, dos Kills, do OP e do
        # Objetivo só apareciam com algum mapa conferido nelas, e o 5F 3/12 mostrava só 3): W/L,
        # Placar (a coluna RESULT da planilha), Bans, Kills, primeiro duelo (OPK/OPD) e Objetivo
        # (quem plantou ou desativou). ✔ acertou, ✘ errou, — sem gabarito daquilo para o mapa. O
        # Objetivo nunca fica com —: sem a partida ou o round no gabarito é "ninguém", e a ● laranja
        # é o plant ou a desativação que o programa tem e o gabarito não.
        checked = any(status is not None for c in checks.values()
                      for status in (c.status, c.score_status, c.ban_status, c.kill_status, c.op_status,
                                     c.obj_status))
        first = 1 if checked and result.maps else 0
        columns = [(2 + 2 * i, head) for i, (head, _) in enumerate(CHECK_COLUMNS)]
        copy_col = columns[-1][0] + 1
        box.columnconfigure(copy_col + 1, weight=1)       # a sobra fica à direita de tudo
        # Cada mapa ocupa duas linhas da grade: a dele e, embaixo, a dos botões de copiar quando a
        # janela é estreita demais para eles caberem na frente do mapa (``_place_copy_buttons``).
        map_rows = [first + 2 * i for i in range(len(result.maps))]
        # (widget, folga normal, folga apertada): as folgas entre as colunas, que encolhem quando nem
        # com os botões embaixo a tabelinha cabe no quadro (``_place_copy_buttons``)
        spacing: list[tuple] = []

        def spaced(widget, normal, tight, **grid):
            widget.grid(padx=normal, **grid)
            spacing.append((widget, normal, tight))

        if first:
            for column, head in columns:
                label = ttk.Label(box, text=head, style="Head.TLabel")
                if column == 2:
                    spaced(label, (16, 0), (6, 0), row=0, column=column)
                else:
                    label.grid(row=0, column=column)
                    # um pedaço por linha (o título e cada mapa): os botões que descem não cruzam a linha
                    for r in [0] + map_rows:
                        spaced(ttk.Separator(box, orient="vertical"), 12, 4, row=r, column=column - 1, sticky="ns")
        video_kills = any(ev.kills is not None for m in result.maps for ev in m.rounds)
        copy_frames = []
        for r, match in zip(map_rows, result.maps):
            title = f"Mapa {match.number}" + (f" ({match.name})" if match.name else "")
            if match.remake:
                title += " - remake"
            spaced(ttk.Label(box, text=title, style="Map.TLabel"), (0, 16), (0, 8), row=r, column=0, sticky="w", pady=2)
            # "*" = round antes do começo da gravação (vai como "NOT IN THE VOD" no Copiar W/L)
            letters = " ".join(ev.result + ("*" if ev.before_recording else "") for ev in match.rounds)
            ttk.Label(box, text=f"{score_line(match)}    {letters}", font=("Consolas", 10)).grid(
                row=r, column=1, sticky="w")
            if first:
                check = checks.get(match.number)
                statuses = dict(zip([column for column, _ in columns], check_statuses(check)))
                for column, _ in columns:
                    mark = self._check_mark(box, statuses[column], check)
                    if column == 2:
                        spaced(mark, (16, 0), (6, 0), row=r, column=column)
                    else:
                        mark.grid(row=r, column=column)
            # na frente do mapa, os botões de copiar as colunas dele e o de enviar só ele para a Homepage
            copy_frames.append((self._copy_buttons(box, match, result.source, video_kills), r))
            if match.rounds:
                self.oficial.button(copy_frames[-1][0], gui_oficial.HOME_TEXT,
                                    lambda m=match: self.oficial.send_result(row.id, result, gui_oficial.TO_HOME, m)).pack(
                                        side="left", padx=(6, 0))
        if copy_frames:
            self._place_copy_buttons(box, copy_frames, copy_col, spacing)
        # linha logo abaixo dos mapas (sem mapa, abaixo do aviso de nenhum round: na mesma linha, os
        # botões cobriam o aviso e sobrava só "do vídeo.")
        below = map_rows[-1] + 2 if result.maps else 1
        # (o que fica embaixo ocupa a linha toda, até a coluna da sobra: se for mais largo que as
        # linhas dos mapas, a largura a mais vai para a sobra, sem empurrar os botões de copiar)
        whole_row = copy_col + 2
        buttons = ttk.Frame(box)
        buttons.grid(row=below, column=0, columnspan=whole_row, sticky="w", pady=(6, 0))
        if result.maps:
            ttk.Button(buttons, text="Abrir planilha",
                       command=lambda: open_path(current_sheet(result.out_dir) or result.out_dir)).pack(side="left", padx=(0, 8))
            self.oficial.button(buttons, gui_oficial.SEND_TEXT,
                                lambda: self.oficial.send_result(row.id, result)).pack(side="left", padx=(0, 8))
            if sum(bool(m.rounds) for m in result.maps) > 1:          # (um mapa só já tem o botão dele)
                self.oficial.button(buttons, gui_oficial.HOME_ALL_TEXT,
                                    lambda: self.oficial.send_result(row.id, result, gui_oficial.TO_HOME)).pack(
                                        side="left", padx=(0, 8))
        ttk.Button(buttons, text="Abrir relatório",
                   command=lambda: open_path(result.out_dir / "relatorio.html")).pack(side="left")
        ttk.Button(buttons, text="Abrir pasta", command=lambda: open_path(result.out_dir)).pack(side="left", padx=(8, 0))
        kills_note = getattr(result, "kills_note", None)
        if kills_note:
            ttk.Label(box, text=f"Kills: {kills_note}", style="Muted.TLabel", wraplength=760, justify="left").grid(
                row=below + 4, column=0, columnspan=whole_row, sticky="w", pady=(4, 0))
        # as duas linhas logo abaixo dos botões mudam depois de o vídeo ficar pronto: "scrim nova" e os avisos
        row.notes, row.note_widgets = (box, result, below + 1, whole_row), []
        self._video_notes(row)
        problem = getattr(result, "answers_error", None)
        if problem and result.maps:
            # outra planilha foi conferida: só esta ficou de fora
            head = "Uma planilha de gabarito não foi lida" if result.checks else "Gabarito NÃO conferido"
            ttk.Label(box, text=f"{head}: {problem}", style="Miss.TLabel", wraplength=760,
                      justify="left").grid(row=below + 3, column=0, columnspan=whole_row, sticky="w",
                                           pady=(6, 0))
        self.log(f"Arquivos salvos em: {result.out_dir}")

    def _video_notes(self, row: QueueRow) -> None:
        """O que muda depois no bloco de um vídeo pronto: "scrim nova", como a caixinha da fila está (ao lado dos botões de
        enviar, que é onde ela vale), o "*" e o veredito da live (0.17.66): "pode enviar" ou os rounds para olhar antes.
        Refeitos quando a caixinha muda e quando ele marca um "Já vi"."""
        if row.notes is None:
            return
        box, result, first, whole_row = row.notes
        if box is not row.result_frame or not box.winfo_exists():
            return
        for widget in row.note_widgets:
            widget.destroy()
        row.note_widgets = []
        if not result.maps:
            return
        marked = row.new_scrim is not None and row.new_scrim.get()
        if row.out_dir is not None and not self._still_its_video(row):
            marked = scrim_nova.ler(row.out_dir)      # (outro link colado por cima: vale o que a pasta deste vídeo diz)
        if marked:
            scrim = ttk.Label(box, text=SCRIM_NOTE, style="Ok.TLabel")
            scrim.grid(row=first, column=0, columnspan=whole_row, sticky="w", pady=(4, 0))
            row.note_widgets.append(scrim)
        before = any(ev.before_recording for m in result.maps for ev in m.rounds)
        found = getattr(result, "alerts", None)
        if found is None:
            # (vídeo sem a conferência: o aviso de até a 0.17.61, só do W/L)
            review = sum(ev.result == "?" for m in result.maps for ev in m.rounds)
            warning = f"{review} round(s) com '?': confira no relatório" if review else ""
            verdict = None
        else:
            warning, verdict = "", veredito.do_resultado(result)
        if not (before or warning or verdict):
            return
        # (numa linha só deles: ao lado dos botões, saíam cortados)
        notes = ttk.Frame(box)
        notes.grid(row=first + 1, column=0, columnspan=whole_row, sticky="w", pady=(4, 0))
        row.note_widgets.append(notes)
        if verdict is not None:
            self._show_verdict(row, notes, verdict)
        if before:
            ttk.Label(notes, text="* = antes do começo do vídeo (o Copiar W/L leva \"NOT IN THE VOD\")",
                      style="Muted.TLabel").pack(anchor="w")
        if warning:
            ttk.Label(notes, text=warning, style="Err.TLabel").pack(anchor="w")

    def _show_verdict(self, row: QueueRow, notes, verdict) -> None:
        """O veredito da live embaixo dos botões: a frase (o clique nela vai para a aba Alertas), até ``VERDICT_LINES`` rounds
        para olhar (o clique abre o vídeo no ponto) e o que não foi conferido."""
        seen = self.alerts.seen(row.id)

        def say(text: str, style: str, click=None) -> None:
            label = ttk.Label(notes, text=text, style=style, wraplength=self._px(760), justify="left")
            label.pack(anchor="w")
            if click is not None:
                label.configure(cursor="hand2")
                label.bind("<Button-1>", lambda _e: click())

        to_tab = (lambda: self.alerts.focus(row.id)) if self.alerts.has(row.id) else None
        say(verdict.titulo(seen), "Hit.TLabel" if verdict.pode(seen) else "Miss.TLabel", to_tab)
        left = verdict.falta_olhar(seen)
        for look in left[:VERDICT_LINES]:
            url = look.link.startswith("https://")
            say(f"• {look.texto}" + ("" if url or not look.quando else f" ({look.quando})"), "Link.TLabel" if url else "TLabel",
                (lambda link=look.link: webbrowser.open(link)) if url else None)
        if len(left) > VERDICT_LINES:
            say(f"e mais {len(left) - VERDICT_LINES}: veja a aba Alertas", "Muted.TLabel", to_tab)
        for text in (verdict.nao_conferido(), *verdict.avisos):
            if text:
                say(text, "Muted.TLabel")

    def _alerts_changed(self) -> None:
        """O que falta ver na aba Alertas mudou (um vídeo novo, um "Já vi"): o aviso do bloco de cada vídeo acompanha."""
        for row in self.rows:
            self._video_notes(row)

    def _summary_later(self) -> None:
        """Refaz o resumo da fila quando a janela ficar livre: várias mudanças seguidas (a fila
        começando, os gabaritos conferidos de novo em todos os vídeos) refazem uma vez só."""
        if not getattr(self, "_summary_pending", True):
            self._summary_pending = True
            self.root.after_idle(self._show_summary)

    def _show_summary(self) -> None:
        """A tabelinha ao lado de "Abrir planilha geral" (``queue_summary``): à esquerda a fila
        (vídeos na fila, analisados com os mapas deles, na espera e com erro); à direita, só com
        algum mapa conferido, uma coluna por conferência (W/L, Placar, Bans, Kills, OP e Obj) com
        quantos mapas acertaram (✔), erraram (✘) e, no Obj, ficaram com a bola laranja (●)."""
        self._summary_pending = False
        box = self.summary
        for widget in box.winfo_children():
            widget.destroy()
        s = queue_summary(self.rows)
        # linhas de altura fixa: no modo escuro (tema "clam") cada rótulo é 2 px mais alto, e a
        # tabelinha, só de rótulos, mudava a altura da janela ao trocar de modo
        # (no máximo 4 linhas, a altura da coluna do Obj: o total da fila vai no título)
        ttk.Label(box, text=f"Fila: {s['fila']} vídeo(s)", style="Head.TLabel").grid(row=0, column=0,
                                                                                    columnspan=2, sticky="w")
        lines = [("Analisados", f"{s['analisados']} vídeo(s) ({s['mapas']} mapa(s))"),
                 ("Na espera", f"{s['espera']} vídeo(s)")]
        if s["erro"]:
            lines.append(("Com erro", f"{s['erro']} vídeo(s)"))
        for r, (label, value) in enumerate(lines, start=1):
            ttk.Label(box, text=label, style="Muted.TLabel").grid(row=r, column=0, sticky="w")
            ttk.Label(box, text=value, style="Miss.TLabel" if label == "Com erro" else "TLabel").grid(
                row=r, column=1, sticky="w", padx=(8, 0))
        columns = s["colunas"]
        checked = any(n for count in columns.values() for status, n in count.items() if status is not None)
        for r in range(4):                 # (sem conferência e sem erro, só 3 linhas)
            box.rowconfigure(r, minsize=self._px(22) if checked or r <= len(lines) else 0)
        if not checked:
            return                     # nenhum mapa conferido (sem gabarito escolhido): só a fila
        ttk.Separator(box, orient="vertical").grid(row=0, column=2, rowspan=4, sticky="ns", padx=16)
        # (as contas são de mapas: o título fica em cima das marcas)
        ttk.Label(box, text="Mapas", style="Head.TLabel").grid(row=0, column=3, sticky="w")
        marks = [(HIT, "✔", "Hit.TLabel"), (MISS, "✘", "Miss.TLabel"), (WARN, "●", "Warn.TLabel")]
        for r, (_, symbol, style) in enumerate(marks, start=1):
            ttk.Label(box, text=symbol, style=style).grid(row=r, column=3)
        names = {HIT: "certo(s)", MISS: "errado(s)", WARN: "com a bola laranja (o programa tem um plant ou uma "
                 "desativação que o gabarito não tem)", None: "sem gabarito"}
        for i, (head, _) in enumerate(CHECK_COLUMNS):
            column = 5 + 2 * i
            box.columnconfigure(column, minsize=self._px(38))     # colunas iguais, número no meio
            count = columns[head]
            title = ttk.Label(box, text=head, style="Head.TLabel")
            title.grid(row=0, column=column)
            Tooltip(title, f"{head}: " + ", ".join(f"{count[status]} mapa(s) {name}" for status, name in names.items()
                                                   if status != WARN or head == "Obj"), self)
            ttk.Separator(box, orient="vertical").grid(row=0, column=column - 1, rowspan=4, sticky="ns", padx=8)
            if not any(count[status] for status in (HIT, MISS, WARN)):
                ttk.Label(box, text="—", style="Muted.TLabel").grid(row=1, column=column)   # nenhum mapa conferido
                continue
            for r, (status, _, style) in enumerate(marks, start=1):
                if status == WARN and head != "Obj":
                    continue
                n = count[status]
                ttk.Label(box, text=str(n), style=style if n else "Muted.TLabel").grid(row=r, column=column)

    @staticmethod
    def _place_copy_buttons(box, frames: list, copy_col: int, spacing: list | None = None) -> None:
        """Os botões de copiar de cada mapa na frente dele ou, se a janela for estreita demais para
        caberem (a largura mínima, ou a tela com letra grande), na linha de baixo do mapa: nunca
        cortados, e o W/L do mapa nunca some.

        E se nem assim a tabelinha cabe (a janela na largura mínima com as 6 colunas de conferência e
        um título comprido, "Mapa 1 (Nighthaven Labs) - remake": a coluna do Placar, nova na
        0.17.11, empurrava a do OP e a do Obj para fora do quadro), as folgas entre as colunas
        encolhem (``spacing``: widget, folga normal, folga apertada). É o último recurso: com a
        letra bem maior que a normal (escala do Tk de 1,25 para cima) a tabelinha com todas as
        colunas não cabe na largura mínima nem com as folgas apertadas, só alargando a janela."""
        for frame, r in frames:
            frame.grid(row=r, column=copy_col, columnspan=1, sticky="w", padx=(16, 0), pady=2)
        box.update_idletasks()
        needed = box.winfo_reqwidth()          # a largura com os botões na frente dos mapas
        # ... e só a dos mapas, sem a coluna dos botões (o mais largo deles e a folga de 16)
        columns_needed = needed - max(frame.winfo_reqwidth() for frame, _ in frames) - 16
        state = {"below": False, "tight": False}

        def fit(width: int) -> None:
            below, tight = width < needed, width < columns_needed
            if tight != state["tight"]:
                state["tight"] = tight
                for widget, normal, small in spacing or []:
                    widget.grid_configure(padx=small if tight else normal)
            if below == state["below"]:
                return
            state["below"] = below
            for frame, r in frames:
                if below:
                    # (até a coluna da sobra, como o que fica embaixo dos mapas: não alarga as colunas)
                    frame.grid(row=r + 1, column=0, columnspan=copy_col + 2, sticky="w", padx=(16, 0), pady=(0, 6))
                else:
                    frame.grid(row=r, column=copy_col, columnspan=1, sticky="w", padx=(16, 0), pady=2)

        box.bind("<Configure>", lambda e: fit(e.width), add="+")
        if box.winfo_width() > 1:
            fit(box.winfo_width())        # já tem largura (a medida acima a assentou): sem esperar mudar

    def _copy_buttons(self, box, match, source, video_kills: bool):
        """Os botões de copiar de um mapa, cada um com colunas da planilha.xlsx (uma linha por round,
        para colar a partir da linha do round 1): Copiar OPK/OPD (OPK OR OPD e Nome), Copiar W/L,
        Copiar data e Copiar Killfeed / objetivos (X a AL: Kills, Died e Objetivo de cada jogador).
        Os dois dos kills só aparecem com os kills lidos no vídeo; mapa sem nenhum round lido, ou
        vídeo sem data, deixa o botão apagado (com a dica do porquê)."""
        from .report import date_text, date_tsv, killfeed_tsv, opening_tsv, sheet_text

        frame = ttk.Frame(box)
        name = f"Mapa {match.number}" + (f" ({match.name})" if match.name else "")
        rounds = f"{len(match.rounds)} round(s), uma linha por round: clique na linha do round 1 e cole (Ctrl+V)"
        kills = any(ev.kills is not None for ev in match.rounds)
        date = date_text(source.date if source else None)
        specs = []
        if video_kills:
            specs.append(("Copiar OPK/OPD", lambda: opening_tsv(match), kills,
                          f"{name}: OPK OR OPD e Nome do primeiro duelo (2 colunas, nessa ordem; vazias onde "
                          f"não foi lido), "
                          f"{rounds}.", "Kills não lidos neste mapa"))
        specs.append(("Copiar W/L", lambda: sheet_text(match), True, f"{name}: W/L, {rounds}.", ""))
        specs.append(("Copiar data", lambda: date_tsv(match, source), bool(date), f"{name}: a data ({date}), {rounds}.",
                      "O vídeo não tem data"))
        if video_kills:
            specs.append(("Copiar Killfeed / objetivos", lambda: killfeed_tsv(match), kills,
                          f"{name}: Kills, Died e Objetivo de cada jogador (as 15 colunas de X a AL da planilha), "
                          f"{rounds}.", "Kills não lidos neste mapa"))
        for i, (text, values, enabled, message, why_not) in enumerate(specs):
            button = ttk.Button(frame, text=text, command=lambda v=values, m=message: self.copy(v(), f"Copiado! {m}"))
            button.pack(side="left", padx=(0 if i == 0 else 6, 0))
            if not enabled:
                button.state(["disabled"])
                Tooltip(button, why_not, self)
        return frame

    def _check_mark(self, box, status: str | None, check):
        """✔ verde (ACERTOU), ✘ vermelho (ERROU) ou — (sem gabarito desse tipo para o mapa); no
        Objetivo, também a ● laranja (CONFERIR: o programa tem um plant ou uma desativação que o
        gabarito não tem). Clicar mostra o que foi conferido."""
        if status is None:
            return ttk.Label(box, text="—", style="Muted.TLabel")
        if status == "CONFERIR":
            mark = ttk.Label(box, text="●", style="WarnMark.TLabel", cursor="hand2")
            tip = "O programa tem um plant ou uma desativação que o gabarito não tem"
        else:
            hit = status == "ACERTOU"
            mark = ttk.Label(box, text="✔" if hit else "✘", style="HitMark.TLabel" if hit else "MissMark.TLabel",
                             cursor="hand2")
            tip = status
        mark.bind("<Button-1>", lambda _e, c=check: messagebox.showinfo("Gabarito", c.text()))
        Tooltip(mark, f"{tip} (clique para ver o gabarito)", self)
        return mark


def download_label(text: str) -> str | None:
    """Situação da linha da fila a partir de uma linha do log do download (None: não muda)."""
    stripped = text.strip()
    if stripped.startswith("baixando"):
        # "baixando... 23% (850 de 3700 MB, 12.0 MB/s)" ou "baixando... 850 MB, 12.0 MB/s"
        pct = re.search(r"(\d+)%", stripped)
        size = re.search(r"\.\.\.\s*(\d+) MB", stripped)
        return f"Baixando {pct.group(1)}%" if pct else f"Baixando {size.group(1)} MB" if size else "Baixando"
    if stripped.startswith("O download rápido falhou"):
        return "Baixando de novo"
    if stripped.startswith("download concluído"):
        return "Baixado, na fila"
    return None


class Tooltip:
    """Dica que aparece com o mouse parado em cima de um botão. ``text``: o texto, ou uma função
    que o devolve na hora de mostrar (o do botão de tema muda com o tema)."""

    def __init__(self, widget, text, app: App):
        self.widget, self.text, self.app = widget, text, app
        self.tip = None
        self.pending = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _event=None) -> None:
        self._hide()
        self.pending = self.widget.after(500, self._show)

    def _show(self) -> None:
        pal = self.app.palette
        self.tip = tk.Toplevel(self.widget)
        self.tip.wm_overrideredirect(True)
        x = self.widget.winfo_rootx()
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        self.tip.wm_geometry(f"+{x}+{y}")
        text = self.text() if callable(self.text) else self.text
        tk.Label(self.tip, text=text, padx=6, pady=2, relief="solid", borderwidth=1, justify="left",
                 background=pal.surface if pal.dark else "#ffffe1",
                 foreground=pal.fg if pal.dark else "#1c1c1e").pack()

    def _hide(self, _event=None) -> None:
        if self.pending:
            self.widget.after_cancel(self.pending)
            self.pending = None
        if self.tip is not None:
            self.tip.destroy()
            self.tip = None


def build(root: tk.Tk) -> App:
    return App(root)


def main() -> None:
    root = tk.Tk()
    build(root)
    root.mainloop()


if __name__ == "__main__":
    main()
