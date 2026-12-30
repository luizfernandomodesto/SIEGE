"""As janelas da planilha oficial: ligar o programa com ela e enviar os resultados.

São dois envios, cada um com o seu botão (``Target``): um preenche a aba "Dados das Taticas", round por round, e o
outro (pedido do analista, 22/12) só mexe na Homepage, uma linha por mapa. O vídeo marcado como scrim nova (0.17.62) faz
os dois com um botão só: pronta a "Dados das Taticas", a janela dela abre a da Homepage com os mapas dele
(``SendWindow._to_homepage``).

A lógica está em ``oficial_envio.py`` (e ela usa ``oficial.py`` e ``oficial_rede.py``). Aqui só se mostra e se
pergunta. A conversa com a planilha roda numa thread, uma operação de cada vez; ela só fala com a janela pela
fila de mensagens do programa (``App.queue``, lida em ``App.poll``): as mensagens que começam com "oficial"
vêm para ``OficialPanel.on_event``.

O endereço do script e a chave valem como senha: não vão para o registro nem para mensagem nenhuma.
"""

from __future__ import annotations

import base64
import re
import threading
import traceback
import webbrowser
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont

from . import oficial_rede, theme, veredito
from .homepage import BANS_SEEN, Home
from .oficial import MARKED, PICKS_SCRIPT, Sheet, SheetProblem, _rounds_text
from .oficial_envio import DADOS, HOMEPAGE, Sending, Tab, folder_items, result_items, was_read
from .oficial_rede import OficialError
from .oficial_relogio import NONE as NO_CLOCK
from .oficial_relogio import NONE_IN_MAP, UNSURE_MAP
from .oficial_relogio import LINK_SCRIPT
from .oficial_relogio import SCRIPT as CLOCK_SCRIPT
from .oficial_relogio import TAB as CLOCK_TAB
from .oficial_relogio import WHAT as CLOCK_WHAT
from .oficial_relogio import Tab as ClockTab

SEND_TEXT = "Enviar para a oficial"
FOLDER_TEXT = "Enviar uma pasta para a oficial"
HOME_TEXT = "Enviar para a Homepage"           # o botão de cada mapa
HOME_ALL_TEXT = "Enviar todos para a Homepage"
HOME_FOLDER_TEXT = "Enviar uma pasta para a Homepage"
SETUP_TITLE = "Ligar com a planilha oficial"
PENDING_KEY = "oficial_novo"      # no config.json: a chave do código já copiado e ainda não testado
ASK_FROM = 5                      # pasta com tantos vídeos ou mais: confirma antes de enviar
OPEN_GROUP = 15                   # grupo de sobreposições com até tantas linhas já aparece aberto
PADDING = 14                      # a borda da janela do envio
# Erros que se resolvem na janela da ligação
SETUP_CODES = frozenset({"chave", "login", "endereco", "resposta", "aba", "versao"})


@dataclass(frozen=True)
class Target:
    """Um dos dois envios: a aba e as palavras dela."""

    tab: Tab
    title: str                       # o botão de um vídeo e o título da janela
    log: str                         # como ele aparece no registro
    where: str                       # "enviar todos para ..."
    left: str                        # o que fica para ele preencher
    left_picks: str = ""             # o mesmo, quando os personagens também vão


TO_DADOS = Target(DADOS, SEND_TEXT, "Planilha oficial", "a planilha oficial",
                  'O Strat e o Tier ficam para você preencher. A Bomb que o programa não soube vai com "?".',
                  'O Strat e o Tier ficam para você preencher. A Bomb e o personagem que o programa não soube vão com "?".')
TO_HOME = Target(HOMEPAGE, HOME_TEXT, "Homepage", "a Homepage da planilha oficial",
                 "O Tier e as caixinhas (OPK & OPD, Bomb Stats...) ficam para você.")

# Os grupos da tabela das sobreposições, do que mais importa para o que costuma vir em quantidade
GROUPS = (("Round inteiro", lambda what: what == "Round inteiro"), ("W/L", lambda what: what == "W/L"),
          ("Lado", lambda what: what == "Lado"), ("Bomb", lambda what: what == "Bomb"),
          ("Primeiro duelo", lambda what: what == "Primeiro duelo"),
          ("Kills", lambda what: what == "Kills"), ("Mortes", lambda what: what.endswith(" Died")),
          ("Objetivo", lambda what: what == "Objetivo"), (MARKED, lambda what: what == MARKED),
          ("Personagens", lambda what: what == "Personagens"), (CLOCK_WHAT, lambda what: what == CLOCK_WHAT),
          ("Link do round", lambda what: what == "Round URL"),
          ("Placar", lambda what: what in ("ATK", "DEF", "RESULT")), ("Bans", lambda what: what.startswith("Ban ")),
          ("Link do mapa", lambda what: what == "VOD LINK"),
          ("Outros", lambda what: True))
# Estes o "Marcar todas" não marca: apagam um round que ele deixou de fora ou quem ele viu plantar no vídeo, e trocam links
# que também abrem
BY_HAND = ("Round inteiro", MARKED, "Link do round", "Link do mapa")
BY_HAND_TEXT = "rounds inteiros, links nem o Objetivo que você já marcou"


def count(n: int, one: str, many: str) -> str:
    """"1 célula" / "3 células"."""
    return f"{n} {one if n == 1 else many}"


def capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def group_of(what: str) -> str:
    return next(name for name, belongs in GROUPS if belongs(what))


# --------------------------------------------------------------------------
# A chave do código
# --------------------------------------------------------------------------

def _pending() -> dict:
    from . import gui

    saved = gui._load_config().get(PENDING_KEY)
    return saved if isinstance(saved, dict) else {}


def key_for(link: str, create: bool = False) -> str:
    """A chave do código desta planilha: a mesma toda vez que ele copia (o script já implantado continua valendo),
    e outra para outra planilha (o endereço antigo não responde pela nova). ``create``: sorteia, se não há, e
    guarda à parte; a ligação que está funcionando só é trocada quando a nova passa no teste."""
    from . import gui

    ident = oficial_rede.sheet_id(link)
    if not ident:
        return ""
    saved = oficial_rede.load_settings()
    if saved.key and oficial_rede.sheet_id(saved.link) == ident:
        return saved.key
    waiting = _pending()
    if waiting.get("chave") and oficial_rede.sheet_id(str(waiting.get("link"))) == ident:
        return str(waiting["chave"])
    if not create:
        return ""
    key = oficial_rede.new_key()
    gui._save_config({PENDING_KEY: {"chave": key, "link": link.strip()}})
    if _pending().get("chave") != key:
        raise OSError("não consegui guardar a chave nas configurações do programa")
    return key


# --------------------------------------------------------------------------
# Textos do resultado
# --------------------------------------------------------------------------

def target_of(s: Sending) -> Target:
    return TO_HOME if s.tab.homepage else TO_DADOS


def headline(s: Sending) -> str:
    """O resumo do envio, uma frase por linha."""
    parts = []
    if s.filled:
        maps = sum(1 for m in s.maps if m.filled)
        parts.append(f"{count(s.filled, 'célula vazia preenchida', 'células vazias preenchidas')} em "
                     f"{count(maps, 'mapa', 'mapas')}.")
    if s.replaced:
        parts.append(f"{count(s.replaced, 'troca feita', 'trocas feitas')}.")
    refused = sum(1 for m in s.maps if m.refused)
    if refused:
        parts.append(f"{count(refused, 'mapa ficou', 'mapas ficaram')} de fora, porque a planilha não aceitou uma "
                     f"célula do vídeo: o motivo está embaixo.")
    left = sum(len(m.left) for m in s.maps if not m.waiting and not m.refused)
    if left:
        parts.append(f"{count(left, 'célula vazia ficou', 'células vazias ficaram')} sem preencher: clique em Tentar "
                     f"de novo.")
    if s.changed:
        parts.append(f"{count(len(s.changed), 'marcada não foi trocada', 'marcadas não foram trocadas')}, porque a "
                     f"planilha já não era a que você viu: olhe de novo.")
    if s.clashes:
        n = len(s.clashes)
        parts.append(f"{count(n, 'coisa já estava preenchida', 'coisas já estavam preenchidas')} com outro valor e "
                     f"{'ficou' if n == 1 else 'ficaram'} como {'está' if n == 1 else 'estão'}: marque embaixo o que "
                     f"quer trocar.")
    choices = sum(m.choice for m in s.maps)
    if choices:
        parts.append(f"{count(choices, 'mapa', 'mapas')} para você escolher: só {'vai' if choices == 1 else 'vão'} para a "
                     f"{target_of(s).log} {'se' if choices == 1 else 'os que'} você marcar.")
    if len(s.waiting) > choices:
        parts.append(f"{count(len(s.waiting) - choices, 'mapa espera', 'mapas esperam')} a sua confirmação.")
    outside = sum(m.outside for m in s.maps)
    if outside:
        parts.append(f"{count(outside, 'mapa não foi', 'mapas não foram')} para a planilha.")
    check = sum(m.to_check for m in s.maps)
    clock = clock_lines(s)
    if not parts and not s.error:
        if not s.maps:
            return "Não há nenhum mapa para enviar."
        tab = f'aba "{s.tab_name}"'              # (com os horários embaixo, o que não falta é nela)
        parts.append(f"Tudo o que o programa leu já está na {tab if clock else 'planilha'}." if not check else
                     f"Nada a preencher na {tab}." if clock else "Nada a preencher.")
    parts += clock
    if check:
        asked = ' com "?"' if any(m.asked for m in s.maps) else ""
        parts.append(f"{count(check, 'round', 'rounds')}{asked} para você conferir no vídeo.")
    if any(m.plan is not None and m.plan.rows for m in s.maps):
        # (os personagens não vão com o código antigo no Google, nem de uma pasta que não os tem)
        target = target_of(s)
        parts.append(s.has_picks and not s.no_picks and target.left_picks or target.left)
    return "\n".join(parts)


def clock_lines(s: Sending) -> list[str]:
    """Os horários das kills: quantos foram, quantos rounds esperam e por quê, e os vídeos que não têm hora."""
    parts = []
    new, unknown = (sum(getattr(m, name) for m in s.maps) for name in ("clock_new", "clock_unknown"))
    if new or unknown:
        parts.append(f'{count(new, "horário gravado", "horários gravados")} na aba "{CLOCK_TAB}", em '
                     f"{count(sum(1 for m in s.maps if m.clock_new or m.clock_unknown), 'mapa', 'mapas')}"
                     + (f', e "?" em {count(unknown, "linha", "linhas")}, que o programa não viu.' if unknown else "."))
    if changed := sum(m.clock_changed for m in s.maps):
        parts.append(f'{count(changed, "round acertado", "rounds acertados")} na aba "{CLOCK_TAB}".')
    none = [(i, m) for i, m in enumerate(s.maps) if any(note.startswith(NO_CLOCK) for note in m.clock_notes)]
    maps = {i for i, m in none if NO_CLOCK + NONE_IN_MAP in m.clock_notes}
    for n, one, many in ((len({m.item.out.video for i, m in none if i not in maps}), "vídeo ficou", "vídeos ficaram"),
                         (len(maps), "mapa ficou", "mapas ficaram")):
        if n:
            parts.append(f"{count(n, one, many)} sem os horários das kills: veja por que no aviso "
                         f"{'dele' if n == 1 else 'de cada um'}, embaixo.")
    waits = Counter(why for m in s.maps for why in m.clock_waits.values())
    if waits and not s.no_clock:
        n = sum(waits.values())
        why = "; ".join(f"{k} {text}" if len(waits) > 1 else text for text, k in waits.items())
        parts.append(f"Os horários das kills de {count(n, 'round', 'rounds')} esperam ({why}).")
    return parts


def waiting_rounds(m) -> str:
    """Os rounds de um mapa cujos horários esperam, e por quê ("" se nenhum, ou se o mapa inteiro espera ele)."""
    why: dict[str, list[int]] = {}
    for no, text in m.clock_waits.items():
        if text != UNSURE_MAP:
            why.setdefault(text, []).append(no)
    return "" if not why else "esperam os horários das kills: " + "; ".join(
        f"{'round' if len(rounds) == 1 else 'rounds'} {_rounds_text(rounds)} ({text})" for text, rounds in why.items())


def summary(s: Sending, name: str) -> str:
    """A linha do registro."""
    text = (f"{target_of(s).log} ({name}): {s.filled} célula(s) preenchida(s) em {sum(1 for m in s.maps if m.filled)} de "
            f"{len(s.maps)} mapa(s)")
    for n, what in ((s.replaced, "troca(s) feita(s)"), (len(s.clashes), "coisa(s) já preenchida(s) com outro valor"),
                    (sum(m.choice for m in s.maps), "mapa(s) para escolher"),
                    (sum(bool(m.waiting) and not m.choice for m in s.maps), "mapa(s) à espera de confirmação"),
                    (sum(bool(m.refused) for m in s.maps), "mapa(s) que a planilha não aceitou"),
                    (sum(m.outside for m in s.maps), "mapa(s) fora da planilha"),
                    (sum(m.clock_new for m in s.maps), "horário(s) de kill"),
                    (sum(m.clock_changed for m in s.maps), "round(s) trocado(s) nos horários"),
                    (sum(len(m.clock_waits) for m in s.maps), "round(s) à espera nos horários")):
        if n:
            text += f", {n} {what}"
    return ". ".join([text] + ([f"Parou: {s.error}"] if s.error else []) + [capital(w) for w in (*s.warnings, *s.notices)])


def scrim_text(s: Sending | None) -> str:
    """O que vai ao lado do nome do vídeo: "scrim nova" se ele está marcado (numa pasta, em quantos vídeos)."""
    videos = {(m.item.folder or m.item.out.video): m.item.new_scrim for m in s.maps} if s else {}
    marked = sum(videos.values())
    return "" if not marked else "scrim nova" if len(videos) == 1 else f"scrim nova em {marked} de {len(videos)} vídeos"


def yes_text(m) -> str:
    """A caixinha (a 1ª saída) do mapa que espera a resposta dele."""
    if not m.fresh:
        return "Enviar este mapa"
    if m.only_fresh:                         # só há o espaço novo: nada na planilha bate, ou mais de um bloco pode ser
        return m.fresh
    first, last = m.plan.rows
    return f"É esta linha (linha {first})" if first == last else f"É este bloco (linhas {first} a {last})"


def map_text(m) -> str:
    """O que aconteceu com um mapa, ao lado do nome dele."""
    if m.plan is None or m.outside:
        return ""
    if m.fresh:                              # bate só em parte, ou não está na planilha: o que foi achado é a pergunta
        return f"não gravei nada: {m.waiting}"
    first, last = m.plan.rows
    if first == last:                        # na Homepage (a linha nova fica onde entrou: o programa não ordena)
        text = f"linha nova {first}, no fim da tabela: " if m.kind == "novo" else f"linha {first}: "
    else:
        new = "scrim nova: bloco novo, linhas" if m.item.new_scrim else "bloco novo, linhas"
        where = {"novo": new, "reservado": "espaço reservado, linhas"}.get(m.kind, "linhas")
        text = f"{where} {first} a {last}: "
        if m.kind == "existente" and m.exact and (m.waiting or m.filled or m.replaced or m.left):
            text += "já estavam na planilha (time, dia e mapa batem). "
    if m.waiting:
        n = len(m.plan.clashes)
        blank = count(len(m.left), "célula vazia", "células vazias") if m.left else "nada"
        return text + f"{blank} para preencher" + (f", {n} já com outro valor" if n else "")
    done = [count(m.filled, "célula preenchida", "células preenchidas")] if m.filled else []
    if m.replaced:
        done.append(count(m.replaced, "troca", "trocas"))
    if m.left:
        done.append(f"{count(len(m.left), 'célula', 'células')} por preencher")
    if not done:
        done.append("nenhuma célula vazia para preencher" if m.clashes or m.to_check or m.clock_new else
                    "já estava tudo na planilha")
    if m.clock_new:
        done.append(count(m.clock_new, "horário gravado", "horários gravados"))
    if m.to_check:
        done.append(f"{count(m.to_check, 'round', 'rounds')} para conferir")
    return text + ", ".join(done)


# --------------------------------------------------------------------------
# Na janela principal
# --------------------------------------------------------------------------

class OficialPanel:
    """Os botões da planilha oficial na janela principal e a operação em andamento (uma de cada vez)."""

    def __init__(self, app):
        self.app = app
        self.running = False
        self.stop = threading.Event()        # o programa foi fechado: para depois da gravação em andamento
        self.buttons: list[ttk.Button] = []
        self.windows: dict[object, SendWindow] = {}
        self.setup: SetupWindow | None = None
        app.root.bind("<Destroy>", self._closed, add="+")

    def _closed(self, event) -> None:
        if event.widget is self.app.root:
            self.stop.set()

    # ---------------------------------------------------------------- botões

    def button(self, parent, text: str, command, **options) -> ttk.Button:
        """Um botão que fica apagado enquanto há envio em andamento."""
        made = ttk.Button(parent, text=text, command=command, **options)
        self.buttons = [b for b in self.buttons if b.winfo_exists()] + [made]
        if self.running:
            made.state(["disabled"])
        return made

    def set_running(self, running: bool) -> None:
        self.running = running
        self.buttons = [b for b in self.buttons if b.winfo_exists()]
        for b in self.buttons:
            b.state(["disabled"] if running else ["!disabled"])
        for window in (*self.windows.values(), self.setup):
            if window is not None:
                window.show_running()

    # ---------------------------------------------------------------- pedidos dele

    def send_result(self, key, result, target: Target = TO_DADOS, match=None) -> None:
        """Os botões de um vídeo pronto. ``match``: só este mapa dele. Antes de enviar para a "Dados das Taticas" um vídeo que ainda
        tem round para olhar, ou que não foi conferido por inteiro, pergunta (0.17.66): é a conta do veredito da janela."""
        if self.running or not self._ready():
            return
        if target is TO_DADOS:
            verdict = veredito.do_resultado(result)
            if verdict is not None and match is not None:
                verdict = verdict.do_mapa(match.number)
            text = veredito.pergunta(verdict, self.app.alerts.seen(key)) if verdict is not None else ""
            if text and not messagebox.askyesno(target.title, text, icon="warning", default="no", parent=self.app.root):
                return
        name, only = result.source.title or Path(result.out_dir).name, None
        if match is not None:
            only = [m.number for m in result.maps if m.rounds].index(match.number)       # (como em ``result_items``)
            name += f": Mapa {match.number}" + (f" ({match.name})" if match.name else "")
            key = (key, match.number)
        self._open(key, name, lambda _say: result_items(result), target, only=only)

    def send_folder(self, target: Target = TO_DADOS) -> None:
        """Escolhe uma pasta de resultados e envia os vídeos dela e das subpastas. Para a Homepage, só vão os mapas que
        ele marcar na janela."""
        if self.running or not self._ready():
            return
        start = self.app.results_folder()
        chosen = filedialog.askdirectory(parent=self.app.root, mustexist=True,
                                         title=f"Pasta de resultados para enviar para {target.where}",
                                         initialdir=str(start) if start.is_dir() else None)
        if chosen:
            folder = Path(chosen)
            self._open(folder, f"pasta {folder.name}",
                       lambda say: folder_items(folder, say, not target.tab.homepage, self.stop.is_set), target, folder=True)

    def open_setup(self) -> None:
        if self.setup is None:
            self.setup = SetupWindow(self)
        self.setup.show()

    def _ready(self) -> bool:
        if oficial_rede.configured():
            return True
        self.open_setup()
        return False

    def _open(self, key, name: str, load, target: Target = TO_DADOS, folder: bool = False, only=None) -> None:
        if self.running or not self._ready():
            return
        if target is TO_HOME:                # (cada envio tem a janela dele)
            key = ("homepage", key)
        old = self.windows.pop(key, None)
        if old is not None:
            old.destroy()
        window = self.windows[key] = SendWindow(self, key, name, load, folder, target, only)
        window.start()

    def client(self, target: Target = TO_DADOS) -> oficial_rede.Oficial:
        saved = oficial_rede.load_settings()
        return oficial_rede.Oficial(saved.url, saved.key, homepage=target.tab.homepage)

    # ---------------------------------------------------------------- a thread

    def run(self, work, done) -> None:
        """Roda ``work()`` numa thread e depois ``done(valor, problema)`` na janela. A thread não é das que
        morrem com o programa: fechado no meio de uma gravação, ela ainda anota o que foi gravado."""
        self.set_running(True)

        def job():
            value, problem = None, ""
            try:
                value = work()
            except (OficialError, SheetProblem) as exc:
                problem = exc
            except Exception as exc:  # noqa: BLE001 - erro do programa: só o tipo e o lugar, sem os valores
                where = "".join(traceback.format_tb(exc.__traceback__))
                self.app.queue.put(("log", f"Planilha oficial: erro do programa ({type(exc).__name__})\n{where}"))
                problem = SheetProblem(f"erro do programa ({type(exc).__name__}): o registro da janela principal diz "
                                       f"onde foi")
            self.app.queue.put(("oficial_done", (done, value, problem)))

        threading.Thread(target=job, name="oficial").start()

    def on_event(self, kind: str, data) -> None:
        """Mensagem da thread, já na janela (``App.poll``). Um erro aqui não pode parar a janela principal."""
        try:
            if kind == "oficial_say":
                window, text = data
                window.progress(text)
                if not self.app.busy():
                    self.app.status.set(f"{window.target.log}: {text[:1].lower()}{text[1:]}")
            elif kind == "oficial_done":
                done, value, problem = data
                self.set_running(False)
                done(value, problem)
        except Exception as exc:  # noqa: BLE001
            self.app.log(f"Planilha oficial: a janela do envio falhou ({type(exc).__name__})\n"
                         + "".join(traceback.format_tb(exc.__traceback__)))

    def apply_theme(self) -> None:
        for window in (*self.windows.values(), self.setup):
            if window is not None:
                window.apply_theme()


class _Window:
    """O que as duas janelas têm em comum: o lugar, o ícone, as cores e o fechar."""

    def __init__(self, panel: OficialPanel, title: str, width: int, height: int, minimum: tuple[int, int]):
        self.panel, self.app = panel, panel.app
        root = self.app.root
        self.win = tk.Toplevel(root)
        self.win.withdraw()                        # só aparece pronta, sem piscar
        self.win.title(title)
        room = (root.winfo_screenwidth() - 40, root.winfo_screenheight() - 100)
        width, height = min(self.app._px(width), room[0]), min(self.app._px(height), room[1])
        x = min(max(root.winfo_rootx() + 40, 0), max(root.winfo_screenwidth() - width - 20, 0))
        y = min(max(root.winfo_rooty() + 30, 0), max(root.winfo_screenheight() - height - 70, 0))
        self.win.geometry(f"{width}x{height}+{x}+{y}")
        self.place = (x, y)                        # onde o programa a pôs (``SendWindow._fit``)
        self.win.minsize(min(self.app._px(minimum[0]), room[0]), min(self.app._px(minimum[1]), room[1]))
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Escape>", lambda _e: self.close())

    def show(self) -> None:
        self.win.deiconify()
        self.win.lift()
        self.win.focus_set()
        self.win.after(10, lambda: self.win.winfo_exists() and theme.set_title_bar(self.win, self.app.dark))

    def close(self) -> None:
        raise NotImplementedError

    def show_running(self) -> None:
        """Apaga ou acende os botões, conforme haja envio em andamento."""

    def apply_theme(self) -> None:
        pal = self.app.palette
        theme.recolor(self.app.root.tk, str(self.win), {"background": pal.bg} if pal.dark else None)
        if self.win.winfo_viewable():
            theme.set_title_bar(self.win, pal.dark)


def _tall(widget) -> int:
    """A altura que um widget da grade pede, com a folga de cima e de baixo."""
    space = widget.grid_info()["pady"]
    return widget.winfo_reqheight() + (sum(space) if isinstance(space, tuple) else 2 * int(space))


def _pixels(text, index: str) -> int:
    """Quantos pixels há do começo do texto até a linha de ``index``."""
    found = text.count("1.0", index, "update", "ypixels") or 0      # (None = 0; um par ou um número, conforme o Python)
    return found[0] if isinstance(found, tuple) else found


def _wrapped(label, box, margin: int = 0) -> None:
    """O texto quebra na largura do quadro, e acompanha quando a janela muda de tamanho."""
    box.bind("<Configure>", lambda e: label.configure(wraplength=max(200, e.width - margin)), add="+")


# --------------------------------------------------------------------------
# Ligar com a planilha oficial
# --------------------------------------------------------------------------

class SetupWindow(_Window):
    """Os passos para ligar o programa com a planilha (uma vez só) e o teste, que só lê."""

    def __init__(self, panel: OficialPanel):
        super().__init__(panel, SETUP_TITLE, 760, 560, (620, 480))
        self.win.transient(self.app.root)
        saved, waiting = oficial_rede.load_settings(), _pending()
        self.link = tk.StringVar(value=str(waiting.get("link") or saved.link))
        self.url = tk.StringVar(value="" if waiting else saved.url)
        box = ttk.Frame(self.win, padding=16)
        box.pack(fill="both", expand=True)
        box.columnconfigure(0, weight=1)
        rows = iter(range(30))

        def text(words: str, style: str = "TLabel", pady=(10, 2)) -> None:
            label = ttk.Label(box, text=words, style=style, justify="left")
            label.grid(row=next(rows), column=0, sticky="w", pady=pady)
            _wrapped(label, box, 36)

        text("É uma vez só. A planilha continua privada: só o programa, com a chave dele, consegue ler e gravar.",
             "Muted.TLabel", (0, 0))
        text("1. Cole o link da planilha oficial (o endereço da barra do navegador, com ela aberta). É a do time, "
             "onde vocês escrevem, e não a cópia que o programa usa de gabarito.")
        self.link_entry = ttk.Entry(box, textvariable=self.link)
        self.link_entry.grid(row=next(rows), column=0, sticky="ew")
        text("2. Copie o código e abra o Google Apps Script (entre com a conta que edita a planilha).")
        buttons = ttk.Frame(box)
        buttons.grid(row=next(rows), column=0, sticky="w")
        ttk.Button(buttons, text="Copiar o código", command=self.copy_code).pack(side="left")
        site = oficial_rede.PROJECTS_URL if saved.ready else oficial_rede.CREATE_URL
        ttk.Button(buttons, text="Abrir o Google Apps Script",
                   command=lambda: webbrowser.open(site)).pack(side="left", padx=(8, 0))
        text("O código tem uma chave que vale como senha: não mande para ninguém nem cole em outro lugar.",
             "Muted.TLabel", (4, 0))
        if saved.ready:
            text("Já estava ligado? Abra o projeto que você criou da outra vez, e não um novo (o nome dele pode ser "
                 "\"Projeto sem título\").", "Muted.TLabel", (4, 0))
        text("3. No Apps Script, apague tudo o que está no editor, cole o código (Ctrl+V) e salve (Ctrl+S).")
        text("4. Clique em Implantar > Nova implantação. Na engrenagem, escolha App da Web. Em \"Executar como\", "
             "deixe Eu. Em \"Quem pode acessar\", escolha Qualquer pessoa. Clique em Implantar.")
        if saved.ready:
            text("Se já estava ligado e só o código mudou: em Implantar > Gerenciar implantações, clique no lápis, "
                 "escolha Nova versão e Implantar. O endereço do passo 6 continua o mesmo.", "Muted.TLabel", (4, 0))
        text("5. Clique em Autorizar acesso e escolha a sua conta. O Google avisa que o app não foi verificado (é o "
             "seu próprio script): clique em Avançado e em Acessar (não seguro). Se aparecer uma caixinha, marque; "
             "depois, Continuar ou Permitir. A tela fala de todas as suas planilhas porque o Google não tem permissão "
             "para uma só: o código só abre a do link que você colou.")
        text("6. Copie a URL do App da Web (termina em /exec) e cole aqui.")
        self.url_entry = ttk.Entry(box, textvariable=self.url)
        self.url_entry.grid(row=next(rows), column=0, sticky="ew")
        self.message = ttk.Label(box, justify="left")
        self.message.grid(row=next(rows), column=0, sticky="nw", pady=(12, 0))
        _wrapped(self.message, box, 36)
        last = next(rows)
        box.rowconfigure(last, weight=1)
        foot = ttk.Frame(box)
        foot.grid(row=last, column=0, sticky="sew", pady=(12, 0))
        foot.columnconfigure(0, weight=1)
        ttk.Label(foot, text="O teste só lê a planilha: não grava nada.", style="Muted.TLabel").grid(row=0, column=0,
                                                                                                    sticky="w")
        self.test_button = panel.button(foot, "Testar e salvar", self.test, style="Run.TButton")
        self.test_button.grid(row=0, column=1)
        self.close_button = ttk.Button(foot, text="Fechar", command=self.close)
        self.close_button.grid(row=0, column=2, padx=(8, 0), sticky="ns")
        self.apply_theme()

    def show(self) -> None:
        self.win.update_idletasks()
        # os passos inteiros na tela, com a letra que for
        need = self.win.winfo_reqheight()
        if need > self.win.winfo_height():
            self.win.minsize(self.win.minsize()[0], min(need, self.win.winfo_screenheight() - 100))
        super().show()
        (self.url_entry if self.link.get() else self.link_entry).focus_set()

    def close(self) -> None:
        self.panel.setup = None
        self.win.destroy()
        self.link = self.url = None

    def _say(self, text: str, style: str) -> None:
        self.message.configure(text=text, style=style)
        self.win.update_idletasks()              # um texto comprido não pode empurrar os botões para fora da janela
        need = min(self.win.winfo_reqheight(), self.win.winfo_screenheight() - 100)
        if self.win.winfo_height() < need:
            self.win.geometry(f"{self.win.winfo_width()}x{need}")

    def copy_code(self) -> None:
        link = self.link.get().strip()
        try:
            if not oficial_rede.sheet_id(link):
                oficial_rede.script_text(link, "")          # a mensagem do link errado
            code = oficial_rede.script_text(link, key_for(link, create=True))
        except (ValueError, OSError, RuntimeError) as exc:
            self._say(capital(str(exc)), "Err.TLabel")
            return
        self.app.copy(code, "Código do script copiado.")
        self._say("Código copiado: agora cole no editor do Apps Script (passo 3).", "Ok.TLabel")

    def test(self) -> None:
        link, url = self.link.get().strip(), self.url.get().strip()
        key = key_for(link)
        if not oficial_rede.sheet_id(link):
            problem = "Falta o link da planilha (passo 1): ele começa com https://docs.google.com/spreadsheets/d/"
        elif not key:
            problem = "Falta copiar o código desta planilha (passo 2) e colar no Apps Script."
        elif not oficial_rede.script_url_ok(url):
            problem = ("O endereço do passo 6 tem que ser a URL do App da Web: começa com https://script.google.com/ e "
                       "termina em /exec (não é o da página do editor, nem o que termina em /dev).")
        else:
            problem = ""
        if problem:
            self._say(problem, "Err.TLabel")
            return
        self._say("Lendo a planilha (pode levar alguns segundos)...", "Muted.TLabel")

        def work():
            sheet = Sheet.from_reply(oficial_rede.Oficial(url, key).read())
            try:
                home = Home.from_reply(oficial_rede.Oficial(url, key, homepage=True).read())
            except (OficialError, SheetProblem) as exc:
                home = exc                       # o outro botão funciona assim mesmo
            clock = None
            if sheet.script >= CLOCK_SCRIPT:
                try:
                    clock = ClockTab.from_reply(oficial_rede.Oficial(url, key).read_clock())
                except (OficialError, SheetProblem) as exc:
                    clock = exc
            return sheet, home, clock

        self.panel.run(work, lambda value, problem: self._tested(value, problem, (url, key, link)))

    def _tested(self, value, problem, settings) -> None:
        from . import gui

        if not problem:
            try:
                oficial_rede.save_settings(*settings)
                gui._save_config({PENDING_KEY: {}})
            except OSError as exc:
                problem = exc
        if not self.win.winfo_exists():
            return
        if problem:
            self._say(f"Não deu certo: {problem}", "Err.TLabel")
            return
        sheet, home, clock = value
        rounds, free = sheet.filled_rounds, sheet.next_free()
        place = (f"o próximo mapa novo entra na linha {free}" if free else
                 "não há mais linha livre para mapa novo (crie mais no fim da aba)")
        text = f"Ligado! A planilha tem {count(rounds, 'round preenchido', 'rounds preenchidos')}, e {place}. "
        if sheet.needs_new_script:
            self._say(f"{text}O \"{SEND_TEXT}\" ainda não funciona: os títulos da planilha agora são em inglês, e o código que "
                      f"está no Google é de antes disso. Aqui mesmo, {oficial_rede.UPDATE_STEPS}.", "Err.TLabel")
        elif isinstance(home, Exception):
            if getattr(home, "code", "") == "versao":
                home = f"o código que está no Google é de antes dele. Aqui mesmo, {oficial_rede.UPDATE_STEPS}"
            self._say(f"{text}O botão \"{SEND_TEXT}\" já funciona. O \"{HOME_TEXT}\" ainda não: {home}.", "Err.TLabel")
        elif sheet.script < PICKS_SCRIPT:
            self._say(f"{text}Os botões já funcionam, mas os personagens (Atom OP a Kas OP) e os horários das kills ainda "
                      f"não vão: o código que está no Google é de antes deles. Aqui mesmo, {oficial_rede.UPDATE_STEPS}.",
                      "Err.TLabel")
        elif sheet.script < CLOCK_SCRIPT:
            self._say(f"{text}Os botões já funcionam, mas os horários das kills ainda não vão: o código que está no Google é "
                      f"de antes da coluna \"Opponent\". Aqui mesmo, {oficial_rede.UPDATE_STEPS}.", "Err.TLabel")
        elif isinstance(clock, Exception):
            self._say(f"{text}Os botões já funcionam, mas os horários das kills ainda não vão: {clock}.", "Err.TLabel")
        elif sheet.script < LINK_SCRIPT:
            self._say(f"{text}Os botões já funcionam, mas a Bomb com \"?\" da aba \"{CLOCK_TAB}\" ainda não acompanha a que você "
                      f"preenche na \"{sheet.tab}\": o código que está no Google é de antes disso. Aqui mesmo, "
                      f"{oficial_rede.UPDATE_STEPS}.", "Err.TLabel")
        else:
            times = (f'A aba "{CLOCK_TAB}" tem {count(len(clock.raw), "linha", "linhas")}, '
                     f'{clock.reserved or "nenhuma"} à espera da hora' if clock.exists else
                     f'A aba "{CLOCK_TAB}" é criada no primeiro envio que tiver a hora das kills')
            self._say(f"{text}A Homepage tem {count(home.filled, 'mapa', 'mapas')}, e o próximo entra na linha "
                      f"{home.next_free}. {times}. Agora é só fechar esta janela e clicar em \"{SEND_TEXT}\" ou em "
                      f"\"{HOME_TEXT}\".", "Ok.TLabel")
        self.app.status.set("O programa está ligado com a planilha oficial.")


# --------------------------------------------------------------------------
# O envio
# --------------------------------------------------------------------------

class SendWindow(_Window):
    """O envio de um mapa, de um vídeo ou de uma pasta: o andamento e, no fim, o que foi preenchido, o que espera a
    confirmação dele e o que já estava preenchido com outra coisa. ``only``: só o mapa desta posição do vídeo. A pasta
    inteira para a Homepage começa com ele escolhendo os mapas (``choose``)."""

    def __init__(self, panel: OficialPanel, key, name: str, load, folder: bool, target: Target = TO_DADOS, only=None):
        super().__init__(panel, target.title, 1180, 300, (760, 260))
        self.target, self.only = target, only
        self.choose = folder and target.tab.homepage
        self.height = 0                                    # a que ``_fit`` pôs por último
        self.key, self.name, self.load, self.folder = key, name, load, folder
        self.sending: Sending | None = None
        self.working = False                               # a operação em andamento é deste envio
        self.problem = ""                                  # o erro de antes de o envio começar
        self.marked: set[tuple] = set()                    # as sobreposições marcadas (``_mark_key``)
        self.items: dict[str, tuple] = {}                  # linha da tabela -> (posição do mapa, Clash)
        self.groups: dict[str, tuple[str, list[str]]] = {}     # grupo da tabela -> (nome, as linhas dele)
        self.yes: dict[int, tk.BooleanVar] = {}            # mapa à espera -> a caixinha dele
        self.no: dict[int, tk.BooleanVar] = {}             # ... -> a da 2ª saída ("não é: é scrim nova, usar espaço novo")
        self.asked: dict[int, str] = {}                    # mapa à espera -> a pergunta que estava com a caixinha
        self.chained: set = set()                          # os vídeos que já foram daqui para a Homepage
        self.waiting_widgets: list = []
        self._one = False                                  # uma linha da tabela escolhida: embaixo, ela por extenso
        self._holding = False                              # ``_hold_check`` já marcado para daqui a pouco
        self._scrolled = 0                                 # a altura do texto quando ``_hold_check`` o rolou até a caixinha
        box = self.box = ttk.Frame(self.win, padding=PADDING)
        box.pack(fill="both", expand=True)
        box.columnconfigure(0, weight=1)
        top = ttk.Frame(box)
        top.grid(row=0, column=0, sticky="w")
        ttk.Label(top, text=name, style="Map.TLabel").grid(row=0, column=0, sticky="w")
        self.scrim = ttk.Label(top, style="Muted.TLabel")  # "scrim nova", ao lado do nome do vídeo
        self.scrim.grid(row=0, column=1, sticky="w", padx=(10, 0))
        self.scrim.grid_remove()                           # (vazio, ele ainda ocuparia a altura de uma linha)
        self.head = ttk.Label(box, justify="left")
        self.head.grid(row=1, column=0, sticky="w", pady=(4, 0))
        self.trouble = ttk.Label(box, justify="left", style="Err.TLabel")
        self.trouble.grid(row=2, column=0, sticky="w", pady=(4, 0))
        for label in (self.head, self.trouble):
            _wrapped(label, box, 32)
        self.bar_box = ttk.Frame(box)
        self.bar_box.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        self.bar_box.columnconfigure(0, weight=1)
        self.bar = ttk.Progressbar(self.bar_box, mode="indeterminate")
        self.bar.grid(row=0, column=0, sticky="ew")
        self.step = ttk.Label(self.bar_box, style="Muted.TLabel")
        self.step.grid(row=1, column=0, sticky="w", pady=(2, 0))
        calm = "" if target.tab.homepage else f' Até ele terminar, não ordene nem mexa nas linhas da aba "{CLOCK_TAB}".'
        ttk.Label(self.bar_box, text="Fechar esta janela não para o envio." + calm, style="Muted.TLabel").grid(
            row=2, column=0, sticky="w")
        self._build_maps()
        self._build_table()
        self._build_foot()
        self.apply_theme()

    def _build_maps(self) -> None:
        """Os mapas, num texto que rola: um envio pode ter dezenas deles."""
        self.maps_box = ttk.LabelFrame(self.box, text="Mapas", padding=(8, 6))
        self.maps_box.columnconfigure(0, weight=1)
        self.maps_box.rowconfigure(0, weight=1)
        base = tkfont.nametofont("TkDefaultFont", root=self.app.root)
        self.fonts = {"bold": tkfont.Font(root=self.app.root, family=base.cget("family"), size=base.cget("size"),
                                          weight="bold")}
        self.text = tk.Text(self.maps_box, wrap="word", height=9, font=base, state="disabled", relief="flat",
                            borderwidth=0, highlightthickness=0, cursor="arrow", spacing1=1, spacing3=1)
        scroll = ttk.Scrollbar(self.maps_box, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=scroll.set)
        self.text.grid(row=0, column=0, sticky="nsew")
        for widget in (self.box, self.text):               # (só o texto não basta: escondido, ele não avisa)
            widget.bind("<Configure>", self._resized, add="+")
        scroll.grid(row=0, column=1, sticky="ns")
        self.yes_box = ttk.Frame(self.maps_box)
        self.yes_box.grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.confirm_button = ttk.Button(self.yes_box, text="Enviar os mapas marcados", command=self.confirm_marked)
        self.confirm_button.grid(row=0, column=0)
        self.choose_button = ttk.Button(self.yes_box, command=self._choose_all)      # (só com 2 ou mais para escolher)
        self.choose_button.grid(row=0, column=1, padx=(8, 0))

    def _build_table(self) -> None:
        self.table_box = ttk.LabelFrame(self.box, text="Já estava preenchido com outra coisa", padding=(8, 6))
        self.table_box.columnconfigure(0, weight=1)
        self.table_box.rowconfigure(0, weight=1)
        # (as kills dos cinco, "Atom 1, GMZ 1, Hotancold 1, Spiritz 1, Kason 1", cabem inteiras)
        columns = (("round", "Round", 55), ("what", "O quê", 150), ("sheet", "Na planilha", 275),
                   ("program", "No programa", 275), ("note", "Observação", 200))
        self.tree = ttk.Treeview(self.table_box, columns=[c for c, _, _ in columns], selectmode="extended", height=8)
        self.tree.heading("#0", text="Mapa", anchor="w")
        self.tree.column("#0", width=self.app._px(200), minwidth=self.app._px(160), stretch=True)
        for name, title, width in columns:
            self.tree.heading(name, text=title, anchor="w" if name != "round" else "center")
            self.tree.column(name, width=self.app._px(width), minwidth=self.app._px(50),
                             anchor="w" if name != "round" else "center", stretch=name in ("sheet", "program", "note"))
        if self.target.tab.homepage:                       # (lá é uma linha por mapa)
            self.tree.configure(displaycolumns=[c for c, _, _ in columns if c != "round"])
        self.tree.tag_configure("group", font=self.fonts["bold"])
        scroll = ttk.Scrollbar(self.table_box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self.tree.bind("<Button-1>", self._clicked)
        self.tree.bind("<Double-1>", self._double_clicked)
        self.tree.bind("<space>", self._space)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._show_detail())
        self.detail = ttk.Label(self.table_box, style="Muted.TLabel", justify="left")
        self.detail.grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))
        _wrapped(self.detail, self.table_box, 24)
        marks = ttk.Frame(self.table_box)
        marks.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        marks.columnconfigure(2, weight=1)
        self.mark_all = ttk.Button(marks, text="Marcar todas", command=lambda: self._mark(self._usual(), True))
        self.mark_all.grid(row=0, column=0)
        self.unmark_all = ttk.Button(marks, text="Desmarcar todas",
                                     command=lambda: self._mark(list(self.items), False))
        self.unmark_all.grid(row=0, column=1, padx=(8, 0))
        self.replace_button = ttk.Button(marks, text="Substituir as marcadas", command=self.replace_marked)
        self.replace_button.grid(row=0, column=3)
        self.leave_button = ttk.Button(marks, text="Deixar como está", command=self.close)
        self.leave_button.grid(row=0, column=4, padx=(8, 0))

    def _build_foot(self) -> None:
        foot = ttk.Frame(self.box)
        foot.grid(row=6, column=0, sticky="ew", pady=(10, 0))
        foot.columnconfigure(1, weight=1)
        ttk.Button(foot, text="Ligação com a planilha...", command=self.panel.open_setup).grid(row=0, column=0)
        self.again_button = ttk.Button(foot, text="Tentar de novo", command=self.again)
        self.again_button.grid(row=0, column=2, padx=(0, 8))
        self.again_button.grid_remove()
        self.close_button = ttk.Button(foot, text="Fechar", command=self.close)
        self.close_button.grid(row=0, column=3)

    # ---------------------------------------------------------------- andamento

    def progress(self, text: str) -> None:
        if self.win.winfo_exists():
            self.step.configure(text=text)

    def _tell(self, text: str) -> None:
        """Chamado pela thread: o andamento vai pela fila de mensagens."""
        self.app.queue.put(("oficial_say", (self, text)))

    def show_running(self) -> None:
        if not self.win.winfo_exists():
            return
        running = self.panel.running
        if running and self.working:
            self.bar_box.grid()
            self.bar.start(12)
        else:
            self.bar.stop()
            self.bar_box.grid_remove()
        state = ["disabled"] if running else ["!disabled"]
        for widget in (self.unmark_all, self.again_button, *self.waiting_widgets):
            widget.state(state)
        self._show_marks()
        self._show_yes()

    def _show_yes(self) -> None:
        """O botão dos mapas que esperam a confirmação: só acende com algum marcado."""
        n = sum(var.get() for var in (*self.yes.values(), *self.no.values()))
        self.confirm_button.configure(text=f"Enviar os mapas marcados ({n})" if n else "Enviar os mapas marcados")
        self.confirm_button.state(["!disabled"] if n and not self.panel.running else ["disabled"])
        choices = self._choices()
        self.choose_button.configure(text="Desmarcar todos" if choices and all(self.yes[i].get() for i in choices) else
                                     "Marcar todos" if len(choices) == len(self.yes) else "Marcar os sem dúvida")
        self.choose_button.state(["disabled"] if self.panel.running else ["!disabled"])

    def _choices(self) -> list[int]:
        """Os mapas sem dúvida, que só esperam ele escolher."""
        return [i for i in self.yes if self.sending.maps[i].choice]

    def _choose_all(self) -> None:
        choices = self._choices()
        on = not all(self.yes[i].get() for i in choices)
        for i in choices if on else self.yes:              # (desmarcar é desmarcar todos, também os com pergunta)
            self.yes[i].set(on)
        for var in () if on else self.no.values():
            var.set(False)
        self._show_yes()

    def _picked(self, i: int, second: bool) -> None:
        """Uma das duas saídas da pergunta foi marcada: a outra desmarca."""
        mine, other = (self.no, self.yes) if second else (self.yes, self.no)
        if mine[i].get() and i in other:
            other[i].set(False)
        self._show_yes()

    def _work(self, work, done, first: str) -> None:
        """Uma operação deste envio, na thread. A janela dela mostra o andamento."""
        self.working = True
        self.step.configure(text=first)

        def finished(value, problem):
            self.working = False
            done(value, problem)

        self.panel.run(work, finished)

    def start(self) -> None:
        self.head.configure(text="Vendo o que falta na Homepage. Nada vai sem você escolher." if self.choose else
                            "Enviando...")
        self._place()
        self.show()
        self._work(lambda: self.load(self._tell), self._loaded, "Lendo os resultados do programa...")

    def _loaded(self, items, problem) -> None:
        if problem:
            self.problem = str(problem)
            self.refresh()
            return
        videos = len({item.folder for item in items})
        doubts = self._doubts(items) if self.folder and not self.choose else ""
        if doubts or self.folder and not self.choose and videos >= ASK_FROM:
            # A pergunta espera o App.poll terminar esta volta: aberta de dentro dele, a fila de vídeos ficaria parada
            # até ele responder. Enquanto isso, nenhum outro envio começa.
            self.working = True
            self.panel.set_running(True)
            self.step.configure(text="Esperando a sua resposta...")
            self.win.after(1, lambda: self._ask(items, videos, doubts))
            return
        if not items:
            self.problem = "não achei nenhum vídeo analisado (planilha.xlsx) nessa pasta" if self.folder else ""
        self._send(items)

    @staticmethod
    def _doubts(items) -> str:
        """Os vídeos da pasta que o veredito gravado não deixa enviar sem olhar; "" sem nenhum."""
        from .gui_alertas import read_seen

        folders = dict.fromkeys(item.folder for item in items if item.folder is not None)
        return veredito.pergunta_da_pasta([(folder, read_seen(folder)) for folder in folders])

    def _ask(self, items, videos: int, doubts: str = "") -> None:
        """Pasta com muitos vídeos, ou com vídeo que ainda tem round para olhar (``doubts``): pergunta antes de enviar."""
        try:
            yes = messagebox.askyesno(
                self.target.title,
                f"A {self.name} tem {count(videos, 'vídeo analisado', 'vídeos analisados')} "
                f"({count(len(items), 'mapa', 'mapas')}).\n\n" + (f"{doubts}\n\n" if doubts else "")
                + f"Enviar {'todos' if videos > 1 else 'mesmo assim'} para {self.target.where}? O que estiver vazio é preenchido "
                "sozinho.", parent=self.win, **({"icon": "warning", "default": "no"} if doubts else {}))
        finally:
            self.working = False
            self.panel.set_running(False)
        if yes:
            self._send(items)
        else:
            self._forget()

    def _send(self, items) -> None:
        self.sending = Sending(self.panel.client(self.target), items, tab=self.target.tab, only=self.only,
                               choose=self.choose, say=self._tell, stop=self.panel.stop, dados=self._dados())
        if not items:
            self.refresh()
            return
        self._work(self.sending.send, self._done, "Lendo a planilha...")

    def _dados(self):
        """Para a Homepage, como ler a "Dados das Taticas": o time da linha nova sai escrito como o do bloco de lá."""
        return self.panel.client(TO_DADOS).read if self.target.tab.homepage else None

    def _done(self, _value, problem) -> None:
        self.problem = str(problem or "")
        self.marked -= {_mark_key(*t) for t in self.sending.changed}      # estas ele olha de novo
        text = summary(self.sending, self.name)
        self.app.log(text + (f". {capital(self.problem)}" if self.problem else ""))
        if self.sending.trace:
            self.app.log(f"{CLOCK_TAB}: onde foi o erro do programa\n{self.sending.trace}")
        if not self.app.busy():
            choose = any(m.choice for m in self.sending.maps)
            self.app.status.set(f"{self.target.log}: " + ("o envio parou no meio, veja na janela dele."
                                                        if self.sending.error or self.problem else
                                                        "marque na janela os mapas que vão." if choose else "pronto."))
        hidden = not self.win.winfo_viewable()
        self.refresh()
        if hidden:
            self.show()
        self._to_homepage()

    def _to_homepage(self) -> None:
        """A scrim nova: os vídeos marcados em que a "Dados das Taticas" ficou pronta (sem erro e sem mapa esperando a
        resposta dele) vão em seguida para a Homepage, numa janela dela, cada vídeo uma vez. Os outros, só pelo botão."""
        if self.problem or self.target.tab.homepage:
            return
        items = [x for x in self.sending.chained() if (x.folder or x.out.video) not in self.chained]
        if not items:
            return
        self.chained |= {x.folder or x.out.video for x in items}
        self.app.log(f"Scrim nova ({self.name}): a Dados das Taticas ficou pronta, e agora "
                     f"{count(len(items), 'mapa vai', 'mapas vão')} para a Homepage.")
        self.panel._open((self.key, "scrim nova", len(self.chained)), self.name, lambda _say: items, TO_HOME)

    def again(self) -> None:
        if self.panel.running:
            return
        self.problem = ""
        if self.sending is None or not self.sending.maps:
            self.start()
            return
        self.sending.client = self.panel.client(self.target)     # a ligação pode ter sido refeita
        self.sending.dados = self._dados()
        chosen, fresh = self._chosen(), self._fresh()            # (vale o que está marcado agora)
        self._work(lambda: self.sending.retry(chosen, fresh), self._done, "Lendo a planilha...")

    def _chosen(self) -> list[int]:
        return [i for i, var in self.yes.items() if var.get()]

    def _fresh(self) -> list[int]:
        """Os mapas em que ele marcou a 2ª saída da pergunta."""
        return [i for i, var in self.no.items() if var.get()]

    def confirm_marked(self) -> None:
        chosen, fresh = self._chosen(), self._fresh()
        if (chosen or fresh) and not self.panel.running:
            self._work(lambda: self.sending.confirm(chosen, fresh), self._done, "Lendo a planilha...")

    def replace_marked(self) -> None:
        chosen = [t for t in self.items.values() if _mark_key(*t) in self.marked]
        if chosen and not self.panel.running:
            self._work(lambda: self.sending.replace(chosen), self._done, "Trocando na planilha...")

    def close(self) -> None:
        """Fechar no meio do envio não para nada: a janela some e volta com o resultado."""
        if self.working:
            self.win.withdraw()
        else:
            self._forget()

    def _forget(self) -> None:
        if self.panel.windows.get(self.key) is self:
            del self.panel.windows[self.key]
        self.destroy()

    def destroy(self) -> None:
        self.win.destroy()
        # (as imagens e as variáveis do Tk são apagadas aqui, e não pelo coletor, que pode rodar noutra thread)
        self.checks, self.yes, self.no = {}, {}, {}

    # ---------------------------------------------------------------- o resultado

    def refresh(self) -> None:
        s = self.sending
        error = self.problem or (s.error if s else "")
        code = s.code if s and not self.problem else ""
        started = bool(s and (s.filled or s.replaced or s.warnings))      # (com erro, os horários nem começaram)
        text = headline(s) if s else ""
        self.head.configure(text=text)
        self.scrim.configure(text=scrim_text(s))
        if self.scrim.cget("text"):
            self.scrim.grid()
        else:
            self.scrim.grid_remove()
        lines = [f"{'Parou no meio' if started else 'Não enviei'}: {error}."] if error else []
        if code in SETUP_CODES:
            lines.append("Se precisar mexer na ligação, o botão é o \"Ligação com a planilha...\", embaixo.")
        lines += [capital(w) + "." for w in ([*s.warnings, *s.notices] if s else [])]
        if changed := sum(self._other_question(i) for i in {*self._chosen(), *self._fresh()}):
            lines.append(f"A pergunta de {count(changed, 'mapa marcado', 'mapas marcados')} mudou: leia de novo e, se for "
                         "isso, marque outra vez.")
        self.trouble.configure(text="\n".join(re.sub(r"(?<!\.)\.\.(?!\.)", ".", line) for line in lines))      # (não as "...")
        self._place()
        self._fill_maps()
        self._fill_table()
        self.show_running()
        self._hold_check()
        self._fit()

    def _place(self) -> None:
        """Só aparece o que tem alguma coisa; a tabela, quando existe, fica com a maior parte da altura."""
        s = self.sending
        clashes = bool(s and s.clashes)
        failed = bool(self.problem or s and (s.error or s.left or s.clock_left))
        for widget, wanted in ((self.head, self.head.cget("text")), (self.trouble, self.trouble.cget("text")),
                               (self.again_button, failed), (self.close_button, not clashes),
                               (self.yes_box, bool(s and s.waiting)),
                               (self.choose_button, bool(s and sum(m.choice for m in s.maps) > 1))):
            if wanted:
                widget.grid()
            else:
                widget.grid_remove()
        if s and any(m.plan is not None for m in s.maps):
            self.maps_box.grid(row=4, column=0, sticky="nsew", pady=(10, 0))
        else:
            self.maps_box.grid_remove()
        if clashes:
            self.table_box.grid(row=5, column=0, sticky="nsew", pady=(10, 0))
        else:
            self.table_box.grid_remove()
        self.box.rowconfigure(4, weight=2 if s and s.maps else 0)
        self.box.rowconfigure(5, weight=3 if clashes else 0)

    def _hold_check(self) -> None:
        """Numa tela baixa, a tabela encolhe antes de esconder a caixinha do 1º mapa que espera a confirmação, e nenhum
        dos dois empurra os botões de baixo para fora. Antes de a tabela virar só os títulos, sai a dica embaixo dela. Tudo
        medido na tela: a altura da letra, dos botões e das bordas muda de um computador para outro. Se nem assim a caixinha
        couber, o texto rola até ela."""
        self._holding = False
        if not self.win.winfo_exists():
            return
        rows = {widget: _tall(widget) for widget in self.box.grid_slaves()}
        text, table, maps, lines, hint = self.text, 0, 0, 0, 0
        tight = False
        if self.table_box in rows:
            lines = 2 * int(ttk.Style(self.app.root).lookup("Treeview", "rowheight") or 20)      # os títulos e uma linha
            hint = self.detail.winfo_reqheight() + 4
            table = rows.pop(self.table_box) - self.tree.winfo_reqheight() + lines
            table += 0 if self.detail.winfo_manager() else hint          # (contada mesmo quando não está à vista)
        if self.maps_box in rows and self.waiting_widgets and self.box.winfo_height() > 1:  # (1: ainda não desenhada)
            around, check = rows.pop(self.maps_box) - text.winfo_reqheight(), self.waiting_widgets[0]
            above, whole = _pixels(text, str(check)), _pixels(text, "end")
            need = above + check.winfo_reqheight() + self.app._px(8)
            room = self.box.winfo_height() - 2 * PADDING - sum(rows.values()) - table
            tight = around + need - above > room and not self._one
            if tight:
                table, room = table - hint, room + hint
            # (nem a linha da caixinha cabe: a tabela cede mais, até ficar só com um pedaço dos títulos)
            short = min(max(around + need - above - room, 0), max(lines - self.app._px(6), 0))
            table, room = table - short, room + short
            maps = max(min(around + need, room), 0)
            if text.winfo_height() >= need:
                if self._scrolled:
                    text.yview_moveto(0)
                self._scrolled = 0
            elif self._scrolled not in (0, text.winfo_height()) or not any(
                    w.winfo_ismapped() and w.winfo_y() + w.winfo_height() <= text.winfo_height()
                    for w in self.waiting_widgets):
                text.yview_moveto(min(need - text.winfo_height(), above) / max(whole, 1))
                self._scrolled = text.winfo_height()       # (com mais altura, volta a mostrar a pergunta de cima dela)
        if tight:
            self.detail.grid_remove()
        else:
            self.detail.grid()
        self.box.rowconfigure(4, minsize=maps)
        self.box.rowconfigure(5, minsize=table)

    def _resized(self, _event) -> None:
        """A janela ou o texto mudou de tamanho: as linhas quebram em outro lugar, e a caixinha muda de altura."""
        if not self._holding:
            self._holding = True
            self.app.root.after_idle(self._hold_check)

    def _fit(self) -> None:
        """A altura da janela conforme o que há para mostrar, enquanto ele não a mudar com o mouse. Se do lugar em que ela
        abriu até o fim da tela não couber tudo, ela sobe (o Windows abre cada janela um pouco mais para baixo que a
        anterior, e numa tela baixa a caixinha do mapa em dúvida saía cortada). A que ele arrastou fica onde está."""
        if self.height and abs(self.win.winfo_height() - self.height) > 4:
            return
        self.win.update_idletasks()
        lines = self.text.count("1.0", "end", "displaylines")
        lines = lines[0] if isinstance(lines, tuple) else lines or 1
        self.text.configure(height=min(max(lines + 1, 5), 9 if self.items else 22))
        self.tree.configure(height=min(max(len(self.items) + len(self.groups), 6), 13))
        self.win.update_idletasks()
        need, low, (x, y) = self.win.winfo_reqheight(), self.win.winfo_screenheight() - self.app._px(70), self.place
        now, spot = self.win.winfo_y(), ""
        if abs(self.win.winfo_x() - x) <= 40 and abs(now - y) <= 40 and now + need > low:      # (40: a barra do título)
            now = max(low - need, 0)
            self.place, spot = (x, now), f"+{x}+{now}"
        self.height = min(need, low - now)
        self.win.geometry(f"{self.win.winfo_width()}x{self.height}{spot}")

    # ---------------------------------------------------------------- os mapas

    def _fill_maps(self) -> None:
        text, s = self.text, self.sending
        keep, fresh = ({i for i in marked if not self._other_question(i)} for marked in (self._chosen(), self._fresh()))
        text.configure(state="normal")
        text.delete("1.0", "end")
        for widget in self.waiting_widgets:
            widget.destroy()
        self.waiting_widgets, self.yes, self.no, self.asked = [], {}, {}, {}
        maps = list(enumerate(s.maps)) if s else []
        sections = ((f"Marque os que vão para a {self.target.log}", [x for x in maps if x[1].choice]),
                    ("Precisam da sua confirmação (nada deles foi gravado)",
                     [x for x in maps if x[1].waiting and not x[1].choice]),
                    ("Não foram para a planilha", [x for x in maps if x[1].outside]),
                    ("A planilha não aceitou (nada destes vídeos foi gravado agora)",
                     [x for x in maps if x[1].refused]),
                    ("", [x for x in maps if x[1].plan is not None and not x[1].waiting and not x[1].outside
                          and not x[1].refused]))
        several = sum(bool(found) for _, found in sections) > 1
        for title, found in sections:
            if not found:
                continue
            if several or title:
                text.insert("end", (title or "Na planilha") + "\n", ("section",))
            for i, m in found:
                self._write_map(i, m, i in keep, i in fresh)
        text.delete("end-2c", "end-1c")                     # sem uma linha vazia no fim
        text.configure(state="disabled")

    def _other_question(self, i: int) -> bool:
        """O mapa ainda espera, mas a pergunta já não é a que estava com a caixinha dele."""
        now = self.sending.maps[i].waiting
        return i in self.asked and not was_read(now, self.asked[i])

    def _write_map(self, i: int, m, marked: bool, fresh: bool = False) -> None:
        """Um mapa no texto. O que espera a resposta dele leva a caixinha; a pergunta com duas saídas ("é este bloco" e "não
        é: é scrim nova, usar espaço novo") leva duas, e marcar uma desmarca a outra."""
        text = self.text
        check = second = None
        if m.waiting:
            var = self.yes[i] = tk.BooleanVar(value=marked)
            self.asked[i] = m.waiting
            check = ttk.Checkbutton(text, text=m.label if m.choice else yes_text(m), variable=var,
                                    command=lambda: self._picked(i, False))
            self.waiting_widgets.append(check)
        if m.fresh and not m.only_fresh:
            self.no[i] = tk.BooleanVar(value=fresh and not marked)
            second = ttk.Checkbutton(text, text=m.fresh, variable=self.no[i], command=lambda: self._picked(i, True))
            self.waiting_widgets.append(second)
        if m.choice:                                        # (a caixinha é o próprio nome do mapa: numa pasta são muitos)
            text.window_create("end", window=check)
        else:
            text.insert("end", m.label, ("map",))
        text.insert("end", (f"   {map_text(m)}" if map_text(m) else "") + "\n", ("first",))
        if check is not None and not m.choice:
            if not m.fresh:                                 # (com as duas saídas, a pergunta já está ao lado do nome)
                text.insert("end", f"Por quê: {m.waiting}.\n", ("why",))
            text.insert("end", " ", ("note",))
            text.window_create("end", window=check)
            if second is not None:
                text.insert("end", "   ")
                text.window_create("end", window=second)
            text.insert("end", "\n")
        for warning in (*filter(None, (m.refused, m.clock_problem)), *m.warnings):
            text.insert("end", capital(warning) + "\n", ("bad",))
        if m.dados_bans:                                    # (na Homepage; o que não apareceu é um aviso, não um erro)
            text.insert("end", capital(m.dados_bans) + "\n", ("note" if m.dados_bans == BANS_SEEN else "why",))
        for note in filter(None, (*m.notes, *m.clock_notes, "" if self.sending.no_clock else waiting_rounds(m))):
            text.insert("end", capital(note) + "\n", ("why" if m.outside else "note",))

    # ---------------------------------------------------------------- a tabela

    def _fill_table(self) -> None:
        self.tree.delete(*self.tree.get_children())
        self.items, self.groups = {}, {}
        clashes = self.sending.clashes if self.sending else []
        present = {_mark_key(i, x) for i, x in clashes}
        self.marked &= present
        for name, _ in GROUPS:
            found = [(i, x) for i, x in clashes if group_of(x.what) == name]
            if not found:
                continue
            group = self.tree.insert("", "end", text=name, tags=("group",), open=len(found) <= OPEN_GROUP)
            self.groups[group] = (name, [])
            for i, x in found:
                line = self.tree.insert(group, "end", text=x.map_label,
                                        values=(x.round, x.what, x.sheet, x.program, x.note))
                self.items[line] = (i, x)
                self.groups[group][1].append(line)
        self._show_marks()
        self._show_detail()

    def _show_marks(self) -> None:
        """As caixinhas, a conta de cada grupo e o botão, conforme o que está marcado."""
        if not self.win.winfo_exists():
            return
        on = {line for line, t in self.items.items() if _mark_key(*t) in self.marked}
        for line in self.items:
            self.tree.item(line, image=self.checks["on" if line in on else "off"])
        for group, (name, lines) in self.groups.items():
            n = sum(line in on for line in lines)
            self.tree.item(group, image=self.checks["on" if n == len(lines) else "some" if n else "off"], text=f"{name} ({len(lines)})")
            # (na coluna do lado: junto do nome, "Relógio das kills (12, 3 marcadas)" saía cortado)
            self.tree.set(group, "what", count(n, "marcada", "marcadas") if n else "")
        self.mark_all.state(["!disabled"] if self._usual() and not self.panel.running else ["disabled"])
        self.replace_button.configure(text=f"Substituir as marcadas ({len(on)})" if on else "Substituir as marcadas")
        self.replace_button.state(["!disabled"] if on and not self.panel.running else ["disabled"])

    def _mark(self, lines: list[str], on: bool) -> None:
        if self.panel.running:
            return
        keys = {_mark_key(*self.items[line]) for line in lines}
        self.marked = self.marked | keys if on else self.marked - keys
        self._show_marks()

    def _usual(self) -> list[str]:
        """As linhas que o "Marcar todas" marca."""
        late = self._after_the_kills()
        return [line for name, lines in self.groups.values() if name not in BY_HAND for line in lines if line not in late]

    def _after_the_kills(self) -> set[str]:
        """As do relógio de um round que também tem pergunta das kills ou das mortes: uma leva para a aba dos horários o que está
        na planilha, e a outra troca justamente isso. Trocadas as kills, a do relógio é refeita (ou some)."""
        kills = {(i, x.round) for i, x in self.items.values() if group_of(x.what) in ("Kills", "Mortes")}
        return {line for line, (i, x) in self.items.items() if x.what == CLOCK_WHAT and (i, x.round) in kills}

    def _lines_of(self, line: str) -> list[str]:
        """As linhas de um grupo, ou a própria linha."""
        return self.groups[line][1] if line in self.groups else [line]

    def _toggle(self, line: str) -> None:
        lines = self._lines_of(line)
        self._mark(lines, not all(_mark_key(*self.items[x]) in self.marked for x in lines))

    def _on_check(self, event) -> str:
        """A linha cuja caixinha foi clicada ("" se o clique foi em outro lugar)."""
        if "image" not in str(self.tree.identify_element(event.x, event.y)):
            return ""
        return self.tree.identify_row(event.y)

    def _clicked(self, event):
        line = self._on_check(event)
        if line:
            self._toggle(line)
            self.tree.focus(line)
            return "break"
        return None

    def _double_clicked(self, event):
        """Dois cliques na linha: o vídeo no começo do round. (Na caixinha, são dois cliques nela.)"""
        if self._on_check(event):
            return self._clicked(event)
        line = self.tree.identify_row(event.y)
        if line in self.items and self.tree.identify_region(event.x, event.y) in ("tree", "cell"):
            url = self.items[line][1].url
            if url.startswith("https://"):
                webbrowser.open(url)
            return "break"
        return None

    def _space(self, _event):
        chosen = [x for line in self.tree.selection() for x in self._lines_of(line)]
        if chosen:
            self._mark(chosen, not all(_mark_key(*self.items[x]) in self.marked for x in chosen))
        return "break"

    def _show_detail(self) -> None:
        """A linha escolhida por extenso (na tabela, o texto comprido sai cortado)."""
        chosen = [self.items[line][1] for line in self.tree.selection() if line in self.items]
        self._one = len(chosen) == 1                       # (numa janela baixa, a dica não aparece e a linha sim)
        if self._one:
            x = chosen[0]
            where = f"{x.map_label}, round {x.round}" if x.round != "" else x.map_label
            text = f"{where}, {x.what}: na planilha {x.sheet}; no programa {x.program}."
            self.detail.configure(text=text + (f" {capital(x.note)}." if x.note else ""))
        else:
            by_hand = any(name in BY_HAND for name, _ in self.groups.values())
            late = self._after_the_kills()
            home = self.target.tab.homepage
            text = ("Marque na caixinha (ou com espaço). Dois cliques na linha abrem o vídeo no começo do "
                    f"{'mapa' if home else 'round'}.")
            if by_hand:
                text += (f" \"Marcar todas\" não marca {'os links' if home else BY_HAND_TEXT}: use a caixinha do "
                         "grupo.")
            if late:
                text += (f' O "{CLOCK_WHAT}" do round que também tem pergunta das kills "Marcar todas" não marca: resolva as '
                         "kills primeiro, que a dele se acerta com elas.")
            self.detail.configure(text=text)
        self._resized(None)                                # (só depois do texto novo: ele muda a altura do quadro)

    # ---------------------------------------------------------------- cores

    def apply_theme(self) -> None:
        super().apply_theme()
        pal = self.app.palette
        size = self.app._px(13)
        paper, line, ink = (pal.surface, pal.muted, pal.accent) if pal.dark else ("#ffffff", "#7a7a7a", "#0067c0")
        looks = {"off": (paper, line, None), "on": (ink, ink, "#ffffff"),
                 "some": (theme._mix(paper, ink, 0.45), ink, None)}
        self.checks = {name: tk.PhotoImage(master=self.win, data=base64.b64encode(theme.check_png(size, *look)))
                       for name, look in looks.items()}
        plain = self.app.style.lookup("TFrame", "background") or self.win.cget("background")
        self.text.configure(background=plain, foreground=pal.fg or self.app.style.lookup("TLabel", "foreground")
                            or "black")
        gap = self.app._px(14)
        for tag, options in {"section": dict(font=self.fonts["bold"], foreground=pal.muted, spacing1=8, spacing3=3),
                             "map": dict(font=self.fonts["bold"], spacing1=5), "first": dict(lmargin2=gap),
                             "why": dict(foreground=pal.warn if pal.dark else "#a85400", lmargin1=gap, lmargin2=gap),
                             "note": dict(foreground=pal.muted, lmargin1=gap, lmargin2=gap),
                             "bad": dict(foreground=pal.err, lmargin1=gap, lmargin2=gap)}.items():
            self.text.tag_configure(tag, **options)
        self._show_marks()


def _mark_key(i: int, x) -> tuple:
    """A sobreposição que ele marcou continua marcada se a lista é refeita e ela ainda é a mesma."""
    return i, x.round, x.what, x.sheet, x.program
