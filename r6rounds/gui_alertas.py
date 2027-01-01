"""A aba "Alertas" da janela (0.17.62): o que o programa leu sem ter certeza, uma linha por dúvida.

Pedido do analista (28/12): a conferência que era feita à mão, com o zip, passa a ser do próprio programa, e as dúvidas
aparecem numa aba nova. A aba não decide nada: mostra os alertas que a conferência deixou em cada vídeo
(``conferencia.conferir``, em ``JobResult.alerts``) ou gravou na pasta dele (``alertas.json``, pelo "Abrir uma pasta...").

- Em árvore: vídeo, mapa, alerta; o alerta agrupado por mapa abre nos rounds dele. Os vídeos na ordem da fila, os mapas
  na ordem do vídeo, os rounds de 1 a 12 e, no round, "?" antes de conferir antes de só para saber: a ordem em que ele
  preenche a planilha.
- Dois cliques na linha abrem o vídeo no ponto do alerta (só link ``https://``). O alerta escolhido aparece por extenso
  embaixo, com o que vai para a planilha.
- "Já vi" deixa o alerta cinza e o tira do contador do título da aba. As chaves ficam em ``alertas_vistos.json``, na
  pasta do vídeo; a resposta ele continua dando na planilha, onde o "?" está.
"""

from __future__ import annotations

import json
import os
import traceback
import webbrowser
from dataclasses import dataclass, field
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, ttk
from tkinter import font as tkfont

from . import conferencia as C
from . import theme, veredito

TAB_TEXT = "Alertas"
EMPTY = "Nenhum alerta até agora. O que o programa ler sem ter certeza aparece aqui, com o link do vídeo no ponto da dúvida."
OLD_RUN = "rodada antes da 0.17.62: sem alertas gravados"
NOT_SAVED = "os alertas não foram gravados na análise"
NO_ALERTS = "nenhum alerta"
WHOLE_VIDEO = "vídeo inteiro"
HINT = "Escolha um alerta para ver por extenso. Dois cliques na linha abrem o vídeo no ponto do alerta."
SEEN_TEXT, UNSEEN_TEXT = "Já vi", "Desfazer o já vi"
# Os filtros de cima: o nível, o texto da caixinha e se ela começa marcada (o "só para saber" é o grosso do ruído)
FILTERS = ((C.DUVIDA, '"?"', True), (C.CONFERIR, "conferir", True), (C.SABER, "só para saber", False))
COUNTED = (C.DUVIDA, C.CONFERIR)          # os níveis que entram no contador do título da aba
# As colunas depois da primeira (a da árvore, "Vídeo / Mapa"): nome, título, largura a 100% e alinhamento. Quem
# reparte a largura da tabela entre elas é ``_fit_columns``: a que sobra vai para o "Por quê"; faltando, todas encolhem.
TREE_WIDTH = 240
COLUMNS = (("round", "Round", 52, "center"), ("what", "O quê", 118, "w"), ("level", "Nível", 100, "w"),
           ("read", "O programa leu", 106, "w"), ("why", "Por quê", 150, "w"), ("time", "Hora", 56, "e"))
STRETCH = "why"                           # a coluna que fica com a largura que sobra
TABLE_SIZE = (600, 150)                   # o tamanho que a tabela pede, a 100% (ela fica com o que sobra da janela)
SEEN = "visto"                            # a marca (imagem) e a cor da linha do alerta já visto


@dataclass
class Video:
    """Um vídeo da aba: os alertas dele e os que já foram vistos."""

    key: object                           # ("fila", id da linha) ou a pasta dele (a que veio do "Abrir uma pasta...")
    title: str
    folder: Path | None                   # a pasta de resultados do vídeo: onde fica o ``alertas_vistos.json``
    alerts: list | None                   # None = pasta rodada antes da 0.17.62 (sem ``alertas.json``)
    seen: set = field(default_factory=set)
    row_id: int | None = None             # a linha da fila; None = veio de uma pasta
    verdict: object | None = None         # ``veredito.Veredito`` (0.17.66); None = a pasta não tem


@dataclass(frozen=True)
class Node:
    """O que uma linha da tabela mostra: um vídeo, um mapa dele, um alerta ou um round de um alerta agrupado."""

    video: Video
    key: tuple                            # o nome da linha de uma montagem da tabela para a outra
    alert: object | None = None           # ``conferencia.Alerta``
    child: tuple | None = None            # (round, t, link) do alerta agrupado por mapa

    @property
    def link(self) -> str:
        """O link que os dois cliques abrem: o do round (no agrupado) ou o do alerta; "" na linha de vídeo e de mapa."""
        found = self.child[2] if self.child is not None else getattr(self.alert, "link", "")
        return found or ""

    @property
    def t(self) -> float | None:
        return self.child[1] if self.child is not None else getattr(self.alert, "t", None)


def _n(n: int, one: str, many: str) -> str:
    """"1 alerta" / "3 alertas"."""
    return f"{n} {one if n == 1 else many}"


def _clock(t: float | None) -> str:
    """A hora do vídeo como o resto do programa a escreve (1:02:10); "" sem ela."""
    if t is None:
        return ""
    from .video import format_time

    return format_time(t)


def read_seen(folder) -> set[str]:
    """As chaves (``conferencia.chave``) dos alertas que ele já marcou como vistos nessa pasta de vídeo."""
    try:
        data = json.loads((Path(folder) / C.VISTOS).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return set()
    found = data.get("vistos") if isinstance(data, dict) else None
    return {key for key in found if isinstance(key, str)} if isinstance(found, list) else set()


def write_seen(folder, seen) -> bool:
    """Grava as chaves vistas na pasta do vídeo (sem nenhuma, apaga o arquivo). Falso se não deu: a pasta sumiu ou não
    deixa gravar. A pasta nunca é criada só para isso."""
    path = Path(folder) / C.VISTOS
    try:
        if not seen:
            path.unlink(missing_ok=True)
            return True
        partial = path.with_name(path.name + ".tmp")
        partial.write_text(json.dumps({"formato": C.FORMATO, "vistos": sorted(seen)}, ensure_ascii=False, indent=1),
                           encoding="utf-8")
        os.replace(partial, path)
        return True
    except OSError:
        return False


def folder_videos(folder) -> list[Video]:
    """Os vídeos de uma pasta de resultados e das subpastas, na ordem do "Enviar uma pasta"
    (``oficial_envio.folder_sheets``): cada pasta com a planilha de um vídeo, com os alertas gravados nela (None na
    que foi rodada antes da 0.17.62) e o que ele já viu."""
    from .oficial_envio import folder_sheets

    found = []
    for sheet in folder_sheets(folder):
        place = sheet.parent
        title = C.video_gravado(place).get("titulo") or place.name
        found.append(Video(_same(place), title, place, C.ler(place), read_seen(place),
                           verdict=veredito.da_pasta(place)))
    return found


def _same(folder) -> Path:
    """A pasta de um jeito só, para o mesmo vídeo não aparecer duas vezes (na fila e na pasta aberta)."""
    try:
        return Path(folder).resolve()
    except OSError:
        return Path(folder)


def _not_saved(video) -> bool:
    """A gravação dos alertas deste vídeo falhou (``conferencia.SEM_GRAVAR``): não é rodada antiga."""
    return video.alerts is None and video.folder is not None and (Path(video.folder) / C.SEM_GRAVAR).is_file()


def _why_none(videos) -> list[str]:
    """Os vídeos sem a lista de alertas, contados pelo motivo."""
    lost = sum(map(_not_saved, videos))
    old = sum(v.alerts is None for v in videos) - lost
    return [f"{_n(n, 'vídeo', 'vídeos')} {text}" for n, text in ((old, f"de {OLD_RUN}"), (lost, f"sem a lista: {NOT_SAVED}")) if n]


class AlertsPanel:
    """A aba "Alertas": os vídeos que ela mostra (os da fila desta sessão e os da pasta aberta) e a tabela."""

    def __init__(self, app):
        self.app = app
        self.videos: dict[object, Video] = {}
        self.nodes: dict[str, Node] = {}
        self.marks: dict[str, tk.PhotoImage] = {}
        self.fonts: dict[str, tkfont.Font] = {}
        self.page = None
        self.on_change = None                  # chamado quando o que falta ver muda (o aviso do bloco de cada vídeo)

    # ---------------------------------------------------------------- a aba

    def build(self, notebook) -> ttk.Frame:
        """Monta a aba dentro do ``ttk.Notebook`` da janela e devolve a página dela."""
        app = self.app
        self.notebook = notebook
        page = self.page = ttk.Frame(notebook, padding=(8, 8))
        notebook.add(page, text=TAB_TEXT)
        page.columnconfigure(0, weight=1)
        page.rowconfigure(2, weight=1)
        base = tkfont.nametofont("TkDefaultFont", root=app.root)
        self.fonts = {"bold": tkfont.Font(root=app.root, family=base.cget("family"), size=base.cget("size"),
                                          weight="bold")}

        self.summary = ttk.Label(page, text=EMPTY, justify="left", wraplength=app._px(640))
        self.summary.grid(row=0, column=0, columnspan=2, sticky="w")
        page.bind("<Configure>", lambda e: self.summary.configure(wraplength=max(200, e.width - 24)), add="+")

        bar = ttk.Frame(page)
        bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(6, 6))
        bar.columnconfigure(len(FILTERS) + 2, weight=1)
        ttk.Label(bar, text="Mostrar", style="Muted.TLabel").grid(row=0, column=0, padx=(0, 6))
        self.levels = {}
        for column, (level, text, on) in enumerate(FILTERS, start=1):
            self.levels[level] = tk.BooleanVar(master=page, value=on)
            ttk.Checkbutton(bar, text=text, variable=self.levels[level], command=self.refresh).grid(
                row=0, column=column, padx=(0, 10))
        self.hide_seen = tk.BooleanVar(master=page, value=False)
        ttk.Checkbutton(bar, text="Esconder os já vistos", variable=self.hide_seen, command=self.refresh).grid(
            row=0, column=len(FILTERS) + 1, padx=(14, 0))
        self.folder_button = ttk.Button(bar, text="Abrir uma pasta...", command=self.choose_folder)
        self.folder_button.grid(row=0, column=len(FILTERS) + 3, sticky="e")

        # A tabela num quadro de tamanho pedido fixo: as colunas esticam até a largura da janela, e sem isso a tabela
        # passaria a PEDIR essa largura (a janela crescia uns px a cada troca de modo com a aba à vista).
        holder = self.holder = ttk.Frame(page, width=app._px(TABLE_SIZE[0]), height=app._px(TABLE_SIZE[1]))
        holder.grid(row=2, column=0, columnspan=2, sticky="nsew")
        holder.grid_propagate(False)
        holder.columnconfigure(0, weight=1)
        holder.rowconfigure(0, weight=1)
        tree = self.tree = ttk.Treeview(holder, columns=[name for name, *_ in COLUMNS], selectmode="extended", height=6)
        tree.heading("#0", text="Vídeo / Mapa", anchor="w")
        tree.column("#0", width=app._px(TREE_WIDTH), minwidth=app._px(30), stretch=False)
        for name, title, width, anchor in COLUMNS:
            tree.heading(name, text=title, anchor=anchor)
            tree.column(name, width=app._px(width), minwidth=app._px(30), anchor=anchor, stretch=False)
        self.fitted = None
        tree.bind("<Configure>", lambda e: self._fit_columns(e.width), add="+")
        scroll = self.scroll = ttk.Scrollbar(holder, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        tree.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self.spare = 0
        holder.bind("<Configure>", lambda e: self._fit_height(e.height), add="+")
        tree.bind("<<ThemeChanged>>", lambda _e: page.after_idle(self._fit_height), add="+")
        tree.bind("<Double-1>", self._double_clicked)
        tree.bind("<Return>", lambda _e: self.open_link() and "break")
        tree.bind("<<TreeviewSelect>>", lambda _e: self._show_detail())
        tree.bind("<<TraverseIn>>", lambda _e: self._arrived(), add="+")

        # O alerta escolhido por extenso (na tabela, o texto comprido sai cortado). Altura fixa: a tabela não pula.
        self.detail = tk.Text(page, wrap="word", height=6, width=20, font=base, state="disabled", relief="flat", borderwidth=0,
                              highlightthickness=0, cursor="arrow", spacing1=1, spacing3=1, takefocus=False)
        self.detail.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        buttons = ttk.Frame(page)
        buttons.grid(row=4, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.open_button = ttk.Button(buttons, text="Abrir no YouTube", command=self.open_link)
        self.open_button.pack(side="left")
        self.copy_button = ttk.Button(buttons, text="Copiar o link", command=self.copy_link)
        self.copy_button.pack(side="left", padx=(8, 0))
        self.seen_button = ttk.Button(buttons, text=SEEN_TEXT, command=self.toggle_seen)
        self.seen_button.pack(side="left", padx=(8, 0))
        self.refresh()
        return page

    def _fit_columns(self, width: int) -> None:
        """Reparte a largura da tabela entre as colunas, cada vez que ela muda: com folga, a sobra vai para o
        "Por quê" (o texto mais comprido); sem folga (janela estreita com a letra grande do Windows), todas encolhem
        na mesma proporção, para a "Hora" não sair da tabela. Quem arrasta uma divisória fica com ela até mudar o
        tamanho da janela."""
        if width == self.fitted or width <= 1:
            return
        self.fitted = width
        px = self.app._px
        wanted = {"#0": px(TREE_WIDTH), **{name: px(size) for name, _title, size, _anchor in COLUMNS}}
        room = width - 4                                      # (a borda da tabela)
        total = sum(wanted.values())
        if room >= total:
            wanted[STRETCH] += room - total
        else:
            wanted = {name: max(px(20), size * room // total) for name, size in wanted.items()}
        for name, size in wanted.items():
            self.tree.column(name, width=size)

    def _fit_height(self, height: int | None = None) -> None:
        """A tabela fica com um número inteiro de linhas: o que sobra da altura (menos de uma linha) fica em branco
        embaixo dela. Com meia linha no fim, o Tk a conta como linha à vista: descendo com a seta, ou depois de um "Já
        vi" com os vistos escondidos, o alerta escolhido ficava com uns 5 px aparecendo."""
        if not self.holder.winfo_exists():
            return
        height = self.holder.winfo_height() if height is None else height
        line = int(self.app.style.lookup("Treeview", "rowheight") or 20)
        head = self.tree.winfo_reqheight() - int(self.tree.cget("height")) * line       # os títulos e a borda
        spare = (height - head) % line if height >= head + line else 0
        if spare != self.spare:
            self.spare = spare
            for widget in (self.tree, self.scroll):
                widget.grid_configure(pady=(0, spare))

    def _arrived(self) -> None:
        """O Tab chegou na tabela. Sem nenhuma linha em foco as setas do teclado não andam (o ttk parte da linha em
        foco): com nada escolhido, fica escolhida a primeira."""
        if self.tree.selection():
            return
        item = self.tree.focus() or next(iter(self.tree.get_children()), "")
        if item:
            self._choose(item)

    # ---------------------------------------------------------------- os vídeos

    def show(self, row, result) -> None:
        """O vídeo de uma linha da fila ficou pronto (ou foi analisado de novo): os alertas dele entram no lugar dos que
        havia. Vídeo sem a conferência (``alerts`` None) não entra na aba: "nenhum alerta" seria dizer que ela foi
        feita. Um erro aqui não pode parar a janela principal."""
        try:
            found = getattr(result, "alerts", None)
            if found is None:
                self.remove(row.id)
                return
            alerts = list(found)
            folder = Path(result.out_dir) if getattr(result, "out_dir", None) is not None else None
            title = getattr(result.source, "title", None) or (folder.name if folder is not None else "vídeo")
            key = ("fila", row.id)
            self.videos[key] = Video(key, title, folder, alerts, read_seen(folder) if folder is not None else set(),
                                     row.id, veredito.do_resultado(result))
            if folder is not None:                     # a mesma pasta, aberta antes pelo "Abrir uma pasta...": fica a da fila
                self.videos.pop(_same(folder), None)
            self.refresh()
            self._changed()
        except Exception as exc:  # noqa: BLE001
            self._failed(exc)

    def remove(self, row_id: int) -> None:
        """A linha saiu da fila (ou o vídeo dela deu erro ao ser analisado de novo): os alertas dela saem da aba."""
        try:
            if self.videos.pop(("fila", row_id), None) is not None:
                self.refresh()
                self._changed()
        except Exception as exc:  # noqa: BLE001
            self._failed(exc)

    def choose_folder(self) -> None:
        """O botão "Abrir uma pasta...": os alertas gravados numa pasta de resultados (de outra vez, de outro conjunto)."""
        start = self.app.results_folder()
        chosen = filedialog.askdirectory(parent=self.app.root, mustexist=True,
                                         title="Pasta de resultados para ver os alertas",
                                         initialdir=str(start) if start.is_dir() else None)
        if chosen:
            self.open_folder(Path(chosen))

    def open_folder(self, folder: Path) -> int:
        """Mostra os vídeos dessa pasta e das subpastas, no lugar dos da pasta aberta antes (os da fila ficam). Devolve
        quantos vídeos achou."""
        found = folder_videos(folder)
        queued = {_same(v.folder) for v in self.videos.values() if v.row_id is not None and v.folder is not None}
        self.videos = {key: v for key, v in self.videos.items() if v.row_id is not None}
        for video in found:
            if video.key not in queued:
                self.videos[video.key] = video
        self.refresh()
        self._changed()
        old = sum(v.alerts is None for v in found)
        text = f"Alertas: {_n(len(found), 'vídeo', 'vídeos')} na pasta {folder.name}"
        if not found:
            text = f"Alertas: não achei vídeo analisado na pasta {folder.name}"
        elif old:
            text += f" ({'; '.join(_why_none(found))})"
        self.app.status.set(text + ".")
        return len(found)

    def has(self, row_id: int) -> bool:
        return ("fila", row_id) in self.videos

    def pending(self, row_id: int | None = None) -> int:
        """Quantos alertas "?" e de conferir ele ainda não viu: de todos os vídeos da aba (o contador do título) ou só
        do vídeo de uma linha da fila (o aviso do bloco dele)."""
        videos = self.videos.values() if row_id is None else [v for v in self.videos.values() if v.row_id == row_id]
        return sum(a.nivel in COUNTED and C.chave(a) not in v.seen for v in videos for a in v.alerts or ())

    def seen(self, row_id: int) -> set[str]:
        """O que ele já marcou como visto no vídeo de uma linha da fila."""
        video = self.videos.get(("fila", row_id))
        return set(video.seen) if video is not None else set()

    def focus(self, row_id: int) -> None:
        """Vai para a aba e escolhe o vídeo dessa linha da fila (o clique no aviso do bloco dele)."""
        self.notebook.select(self.page)
        for item, node in self.nodes.items():
            if node.video.row_id == row_id and node.alert is None and len(node.key) == 1:
                self.tree.item(item, open=True)
                self._choose(item)
                break

    def _choose(self, item: str) -> None:
        """Escolhe uma linha da tabela e já mostra o alerta dela (sem esperar o aviso do Tk, que chega depois)."""
        self.tree.selection_set(item)
        self.tree.focus(item)
        self.tree.see(item)
        self._show_detail()

    def _changed(self) -> None:
        if self.on_change is not None:
            self.on_change()

    def _failed(self, exc: BaseException) -> None:
        self.app.log(f"Alertas: a aba falhou ({type(exc).__name__})\n" + "".join(traceback.format_tb(exc.__traceback__)))

    def _ordered(self) -> list[Video]:
        """Os vídeos na ordem da aba: os da fila, na ordem dela, e depois os da pasta aberta."""
        place = {row.id: i for i, row in enumerate(self.app.rows)}
        queued = sorted((v for v in self.videos.values() if v.row_id is not None),
                        key=lambda v: place.get(v.row_id, len(place)))
        return queued + [v for v in self.videos.values() if v.row_id is None]

    def _title(self, video: Video) -> str:
        """O nome do vídeo na aba: como no bloco dele nos resultados ("Vídeo 2: ...") se está na fila."""
        for position, row in enumerate(self.app.rows, start=1):
            if row.id == video.row_id:
                return f"Vídeo {position}: {video.title}"
        return video.title

    # ---------------------------------------------------------------- a tabela

    def _visible(self, video: Video, alert) -> bool:
        level = self.levels.get(alert.nivel)
        if level is not None and not level.get():
            return False
        return not (self.hide_seen.get() and C.chave(alert) in video.seen)

    def refresh(self) -> None:
        """Refaz a tabela (um vídeo novo, um filtro, um "Já vi"), mantendo o que estava aberto, escolhido e à vista, e
        acerta o resumo e o contador do título da aba."""
        if self.page is None:
            return
        tree = self.tree
        was_open = {self.nodes[item].key: bool(tree.item(item, "open")) for item in self.nodes if tree.get_children(item)}
        chosen = {self.nodes[item].key for item in tree.selection() if item in self.nodes}
        top = tree.yview()[0]
        tree.delete(*tree.get_children())
        self.nodes = {}
        for video in self._ordered():
            self._fill_video(video)
        again = [item for item, node in self.nodes.items() if node.key in chosen]
        for item, node in self.nodes.items():
            if node.key in was_open and tree.get_children(item):
                tree.item(item, open=was_open[node.key])
        tree.selection_set(again)
        if again:
            tree.focus(again[0])              # (as setas do teclado partem da linha em foco, que a tabela nova não tem)
        tree.yview_moveto(top)
        self._count()
        self._show_detail()

    def _add(self, parent: str, node: Node, text: str, values=(), **options) -> str:
        item = self.tree.insert(parent, "end", text=text, values=values, **options)
        self.nodes[item] = node
        return item

    def _fill_video(self, video: Video) -> None:
        title = self._title(video)
        if video.alerts is None:
            self._add("", Node(video, (video.key,)), title, ("", "", "", "", NOT_SAVED if _not_saved(video) else OLD_RUN, ""), tags=("old",))
            return
        shown = [(n, a) for n, a in enumerate(video.alerts) if self._visible(video, a)]
        # (a conta do vídeo vai na coluna ao lado: na 1ª, o título comprido saía cortado)
        amount = _n(len(video.alerts), "alerta", "alertas") if video.alerts else NO_ALERTS
        if len(shown) != len(video.alerts):
            amount = f"{len(shown)} de {amount}"
        # (e, na mesma linha, o veredito da live: "pode enviar" ou quantos rounds olhar antes)
        verdict = f"{video.verdict.titulo(video.seen)} {video.verdict.nao_conferido()}".strip() if video.verdict is not None else ""
        top = self._add("", Node(video, (video.key,)), title, ("", amount, "", "", verdict, ""), open=True,
                        tags=("group",) if video.alerts else ("old",))
        by_map: dict[int, list] = {}
        for n, alert in shown:
            by_map.setdefault(alert.mapa, []).append((n, alert))
        for mapa in sorted(by_map):                                # (os do vídeo inteiro, mapa 0, primeiro)
            found = sorted(by_map[mapa], key=lambda x: (x[1].round, _level(x[1])))
            name = WHOLE_VIDEO if mapa == 0 else found[0][1].mapa_nome or f"Mapa {mapa}"
            parent = top if mapa == 0 else self._add(top, Node(video, (video.key, mapa)), f"{name} ({len(found)})",
                                                     open=True, tags=("group",))
            for n, alert in found:
                seen = C.chave(alert) in video.seen
                tags = (SEEN,) if seen else ()
                mark = self.marks.get(SEEN if seen else alert.nivel)      # (nível que esta versão não conhece: sem marca)
                options = {"image": mark} if mark is not None else {}
                what = alert.celula + (f" ({alert.jogador})" if alert.jogador else "")
                item = self._add(parent, Node(video, (video.key, "alerta", n), alert), name,
                                 (alert.round or "", what, C.NOME_DO_NIVEL.get(alert.nivel, alert.nivel), alert.leu,
                                  alert.motivo, _clock(alert.t)), tags=tags, **options)
                for k, child in enumerate(alert.filhos):
                    self._add(item, Node(video, (video.key, "alerta", n, k), alert, tuple(child)), f"round {child[0]}",
                              (child[0], "", "", "", "", _clock(child[1])), tags=tags)

    def _count(self) -> None:
        n = self.pending()
        self.notebook.tab(self.page, text=f"{TAB_TEXT} ({n})" if n else TAB_TEXT)
        self.summary.configure(text=self._summary())

    def _summary(self) -> str:
        """A linha de cima: '12 alertas em 3 vídeos: 4 com "?", 6 para conferir, 2 só para saber'."""
        if not self.videos:
            return EMPTY
        videos = [v for v in self.videos.values() if v.alerts is not None]
        alerts = [a for v in videos for a in v.alerts]
        parts = []
        if alerts:
            text = f"{_n(len(alerts), 'alerta', 'alertas')} em {_n(len(videos), 'vídeo', 'vídeos')}: {C.resumo(alerts)}"
            seen = sum(C.chave(a) in v.seen for v in videos for a in v.alerts)
            parts.append(text + (f" ({_n(seen, 'já visto', 'já vistos')})" if seen else ""))
        elif videos:
            parts.append(f"Nenhum alerta em {_n(len(videos), 'vídeo', 'vídeos')}")
        parts += _why_none(self.videos.values())
        text = "; ".join(parts)
        return text[:1].upper() + text[1:] + "."

    # ---------------------------------------------------------------- o alerta escolhido

    def _chosen(self) -> list[Node]:
        return [self.nodes[item] for item in self.tree.selection() if item in self.nodes]

    def _under(self, item: str):
        """A linha e tudo o que está embaixo dela na árvore."""
        yield item
        for child in self.tree.get_children(item):
            yield from self._under(child)

    def _chosen_alerts(self) -> list[tuple[Video, object]]:
        """Os alertas das linhas escolhidas (a linha de um vídeo ou de um mapa vale por todos os que estão à vista
        embaixo dela), cada um uma vez só."""
        found: dict[tuple, tuple] = {}
        for item in self.tree.selection():
            for inner in self._under(item):
                node = self.nodes.get(inner)
                if node is not None and node.alert is not None:
                    found.setdefault((id(node.video), node.key[:3]), (node.video, node.alert))
        return list(found.values())

    def _one(self) -> Node | None:
        """A linha escolhida, se é uma só e é de um alerta (ou de um round dele)."""
        chosen = self._chosen()
        return chosen[0] if len(chosen) == 1 and chosen[0].alert is not None else None

    def _show_detail(self) -> None:
        """O alerta escolhido por extenso e os botões que valem para ele."""
        chosen, one = self._chosen(), self._one()
        lines = self._detail(chosen[0]) if len(chosen) == 1 else [(HINT, "muted")] if not chosen else [
            (f"{_n(len(self._chosen_alerts()), 'alerta escolhido', 'alertas escolhidos')}.", "muted")]
        text = self.detail
        text.configure(state="normal")
        text.delete("1.0", "end")
        for n, (line, tag) in enumerate(lines):
            text.insert("end", ("\n" if n else "") + line, (tag,) if tag else ())
        text.configure(state="disabled")
        link = one.link if one is not None else ""
        for button in (self.open_button, self.copy_button):
            button.state(["!disabled"] if link.startswith("https://") else ["disabled"])
        alerts = self._chosen_alerts()
        self.seen_button.state(["!disabled"] if alerts else ["disabled"])
        undo = bool(alerts) and all(C.chave(a) in v.seen for v, a in alerts)
        self.seen_button.configure(text=UNSEEN_TEXT if undo else SEEN_TEXT)

    def _detail(self, node: Node) -> list[tuple[str, str]]:
        """As linhas do texto de baixo para uma linha da tabela: (texto, estilo)."""
        video, alert = node.video, node.alert
        title = self._title(video)
        if alert is None and len(node.key) == 1:
            if video.alerts is None:
                if _not_saved(video):
                    return [(title, "title"), (f"{NOT_SAVED[:1].upper()}{NOT_SAVED[1:]}: o disco pode estar cheio, ou outro programa com o "
                                               "arquivo aberto. O resto da análise foi gravado. Analise o vídeo de novo.", "")]
                return [(title, "title"), (f"{OLD_RUN[:1].upper()}{OLD_RUN[1:]}. Para ver os alertas deste vídeo, analise "
                                           "o vídeo de novo nesta versão.", "")]
            found = video.alerts
            seen = sum(C.chave(a) in video.seen for a in found)
            count = (f"{_n(len(found), 'alerta', 'alertas')}: {C.resumo(found)}" if found else NO_ALERTS.capitalize())
            verdict = [] if video.verdict is None else [(video.verdict.titulo(video.seen), "title"), *(
                (text, "") for text in (video.verdict.nao_conferido(), *video.verdict.avisos) if text)]
            return [(title, "title"), *verdict,
                    (count + (f" ({_n(seen, 'já visto', 'já vistos')})" if seen else "") + ".", ""),
                    (f"Pasta: {video.folder}" if video.folder is not None else "", "muted")]
        if alert is None:
            found = [a for a in video.alerts or () if a.mapa == node.key[1]]
            name = next((a.mapa_nome for a in found if a.mapa_nome), f"Mapa {node.key[1]}")
            return [(f"{title}: {name}", "title"), (f"{_n(len(found), 'alerta', 'alertas')}: {C.resumo(found)}.", "")]
        round_no = node.child[0] if node.child is not None else alert.round
        where = ", ".join(x for x in (alert.mapa_nome or (WHOLE_VIDEO if not alert.mapa else f"Mapa {alert.mapa}"),
                                      f"round {round_no}" if round_no else "",
                                      alert.celula + (f" ({alert.jogador})" if alert.jogador else "")) if x)
        lines = [(f"{title}: {where}", "title")]
        if alert.leu:
            lines.append((f"O programa leu: {alert.leu}", ""))
        lines.append((f"Por quê: {alert.motivo}", ""))
        end = {C.DUVIDA: 'Vai como "?" para a planilha (a resposta você dá lá).',
               C.CONFERIR: "O valor lido foi mantido: confira no vídeo."}.get(
                   alert.nivel, "O valor lido foi mantido (é só para saber).")
        when = _clock(node.t)
        grouped = node.child is None and bool(alert.filhos)
        if when:
            end += f" No vídeo: {when}" + ("." if node.link else " (vídeo de arquivo: sem link).")
        elif not node.link and not grouped:
            end += " Sem link para este alerta."
        if grouped:
            # (no vídeo de arquivo os rounds não têm link: a setinha mostra a hora de cada um)
            which = "dele" if len(alert.filhos) == 1 else "de cada um"
            go = (("ir a ele" if len(alert.filhos) == 1 else "ir a cada um")
                  if any(len(f) > 2 and f[2] for f in alert.filhos) else f"ver a hora {which}")
            rounds, moments = len({f[0] for f in alert.filhos}), len(alert.filhos)
            # (há alerta com mais de um lance no mesmo round: diz os dois números)
            where = _n(rounds, "round", "rounds") if rounds == moments else (
                f"{_n(moments, 'lance', 'lances')} em {_n(rounds, 'round', 'rounds')}")
            end += f" Vale para {where}: abra a setinha da linha para {go}."
        if C.chave(alert) in video.seen:
            end += " Você já viu."
        lines.append((end, "muted"))
        return lines

    def _double_clicked(self, event):
        """Dois cliques na linha de um alerta: o vídeo no ponto dele. (Na setinha, e nas linhas de vídeo e de mapa, os
        dois cliques abrem e fecham a árvore, como sempre.)"""
        node = self.nodes.get(self.tree.identify_row(event.y))
        if node is None or node.alert is None or "indicator" in str(self.tree.identify_element(event.x, event.y)):
            return None
        if self.tree.identify_region(event.x, event.y) not in ("tree", "cell"):
            return None
        # (sem link para abrir, fica o que o Tk faz: abrir e fechar os rounds do alerta agrupado)
        return "break" if self._open(node.link) else None

    @staticmethod
    def _open(link: str) -> bool:
        if not link.startswith("https://"):
            return False
        webbrowser.open(link)
        return True

    def open_link(self) -> bool:
        """O botão "Abrir no YouTube" (e a tecla Enter): o vídeo no ponto do alerta escolhido."""
        one = self._one()
        return one is not None and self._open(one.link)

    def copy_link(self) -> None:
        one = self._one()
        if one is not None and one.link.startswith("https://"):
            self.app.copy(one.link, "Link copiado.")

    def toggle_seen(self) -> None:
        """O botão "Já vi": marca os alertas escolhidos como vistos (ou desfaz, se todos já estavam) e grava na pasta de
        cada vídeo. Com "Esconder os já vistos" ligado, a escolha passa para o alerta seguinte."""
        alerts = self._chosen_alerts()
        if not alerts:
            return
        mark = not all(C.chave(a) in v.seen for v, a in alerts)
        following = self._following() if mark and self.hide_seen.get() else None
        changed = {}
        for video, alert in alerts:
            (video.seen.add if mark else video.seen.discard)(C.chave(alert))
            changed[id(video)] = video
        for video in changed.values():
            if video.folder is not None and not write_seen(video.folder, video.seen):
                self.app.log(f"Alertas: não deu para gravar o \"já vi\" em {video.folder} (vale até fechar o programa).")
        self.refresh()
        if following is not None and not self.tree.selection():
            for item, node in self.nodes.items():
                if node.key == following:
                    self._choose(item)
                    break
        self._changed()

    def _following(self) -> tuple | None:
        """A linha de alerta que vem depois das escolhidas, na ordem da tabela (para a escolha não se perder quando as
        vistas somem)."""
        chosen = {inner for item in self.tree.selection() for inner in self._under(item)}
        last = None
        for item, node in self.nodes.items():              # (na ordem em que a tabela foi montada)
            if item in chosen:
                last = item
            elif last is not None and node.alert is not None and node.child is None:
                return node.key
        return None

    # ---------------------------------------------------------------- cores

    def apply_theme(self) -> None:
        """As cores que não são do ttk (o texto de baixo) e as marcas das linhas, refeitas a cada troca de modo."""
        if self.page is None:
            return
        pal = self.app.palette
        size = self.app._px(12)
        colors = {C.DUVIDA: pal.err, C.CONFERIR: pal.warn, C.SABER: pal.accent or "#0067c0"}
        self.marks = {level: theme.mark_image("dot", size, color, master=self.page) for level, color in colors.items()}
        self.marks[SEEN] = theme.mark_image("tick", size, pal.muted, master=self.page)
        self.tree.tag_configure("group", font=self.fonts["bold"])
        self.tree.tag_configure("old", foreground=pal.muted, font=self.fonts["bold"])
        self.tree.tag_configure(SEEN, foreground=pal.muted)
        plain = self.app.style.lookup("TFrame", "background") or self.page.winfo_toplevel().cget("background")
        self.detail.configure(background=plain, foreground=pal.fg or self.app.style.lookup("TLabel", "foreground")
                              or "black")
        self.detail.tag_configure("title", font=self.fonts["bold"])
        self.detail.tag_configure("muted", foreground=pal.muted)
        self.refresh()


def _level(alert) -> int:
    """A posição do nível na ordem da aba ("?" primeiro); nível que esta versão não conhece vai para o fim."""
    return C.NIVEIS.index(alert.nivel) if alert.nivel in C.NIVEIS else len(C.NIVEIS)
