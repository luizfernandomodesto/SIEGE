"""As janelas da planilha oficial: ligar o programa com ela e enviar os resultados.

São dois envios, cada um com o seu botão (``Target``): um preenche a aba "Dados das Taticas", round por round, e o
outro (pedido do analista, 22/12) só mexe na Homepage, uma linha por mapa. O vídeo marcado como scrim nova (0.17.62) faz
os dois com um botão só: pronta a "Dados das Taticas", a janela dela abre a da Homepage com os mapas dele
(``SendWindow._to_homepage``).

O envio tem duas partes (0.17.67): a janela mostra o que vai ser gravado, com a Homepage da scrim nova junto, e só o "Gravar" põe
alguma coisa na planilha. O "Desfazer este envio" põe tudo de volta (``gui_desfazer.py``).

A lógica está em ``oficial_envio.py`` (e ela usa ``oficial.py`` e ``oficial_rede.py``). Aqui só se mostra e se
pergunta. A conversa com a planilha roda numa thread, uma operação de cada vez; ela só fala com a janela pela
fila de mensagens do programa (``App.queue``, lida em ``App.poll``): as mensagens que começam com "oficial"
vêm para ``OficialPanel.on_event``.

O endereço do script e a chave valem como senha: não vão para o registro nem para mensagem nenhuma.

A ligação não se perde (0.17.67): o que ele colou na janela dela fica guardado à parte (``DRAFT_KEY``), mesmo errado e com o
motivo, e a que funciona só é trocada quando a nova passa no teste. Já ligado, a janela abre curta.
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

from . import oficial_desfazer, oficial_rede, regioes_tiers, theme, veredito
from .homepage import BANS_SEEN, Home
from .oficial import MARKED, PICKS_SCRIPT, Sheet, SheetProblem, _rounds_text
from .oficial_envio import DADOS, HOMEPAGE, Sending, Tab, folder_items, result_items, was_read, _names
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
OTHER_PC_TEXT = "Já liguei em outro PC"
FIRST_TEXT = "É a primeira vez que ligo"
TAKE_TEXT = "Pegar o código copiado"
KEEP_TEXT = "Ficar com a ligação de antes"
STEPS_TEXT = "Ver os passos"
TEST_TEXT, TEST_AGAIN_TEXT = "Testar e salvar", "Testar a ligação"
PENDING_KEY = "oficial_novo"      # no config.json: a chave do código já copiado e ainda não testado ("pega": a do outro PC)
DRAFT_KEY = "oficial_rascunho"    # ... e o que ele deixou nos campos da janela da ligação, com o motivo de não ter dado certo
ASK_FROM = 5                      # pasta com tantos vídeos ou mais: confirma antes de enviar
OPEN_GROUP = 15                   # grupo de sobreposições com até tantas linhas já aparece aberto
NOT_YET = "Nada foi gravado ainda. Confira e clique em Gravar."
ONLY_HOME = 'A "Dados das Taticas" já foi gravada. Falta a Homepage: confira e clique em Gravar.'
TO_HOME_TOO = "Se for scrim nova, este Gravar põe também na Homepage os mapas que ainda não estão lá."
MOVED = "A planilha mudou depois do que você viu, e não gravei nada: confira de novo."
MOVED_HOME = "A Homepage mudou depois do que você viu, e não gravei nada nela: confira de novo."
RECORD_TEXT = "Gravar"
UNDO_TEXT = "Desfazer este envio"
PADDING = 14                      # a borda da janela do envio
# Erros que se resolvem na janela da ligação
SETUP_CODES = frozenset({"chave", "login", "endereco", "resposta", "aba", "versao"})
CONFIG_HELD = ("As configurações do programa ainda não abriram: outro programa está segurando o arquivo delas (config.json). Se este PC "
               "já estava ligado, não faça os passos: espere um pouco, feche esta janela e tente de novo.")
LAST_SEND = "O último envio"                      # quem deu o aviso que a janela da ligação mostra (``OficialPanel.trouble_from``)
SETUP_BUTTON = "Ligação com a planilha..."      # (os avisos que mandam trocar o código citam este botão)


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
          ("Tier e Region", lambda what: what in ("Tier", "Region")),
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

def _kept(name: str) -> dict:
    from . import gui

    saved = gui._load_config().get(name)
    return saved if isinstance(saved, dict) else {}


def _pending() -> dict:
    return _kept(PENDING_KEY)


def _is_of(pending: dict, link: str) -> bool:
    """A chave que espera o teste é a desta planilha?"""
    ident = oficial_rede.sheet_id(link)
    return bool(ident and pending.get("chave")) and oficial_rede.sheet_id(str(pending.get("link"))) == ident


def _keep_key(key: str, link: str, **more) -> None:
    """Guarda à parte a chave que ainda não passou no teste."""
    from . import gui

    if not gui._save_config({PENDING_KEY: {"chave": key, "link": link.strip(), **more}}) or _pending().get("chave") != key:
        raise OSError("não consegui guardar a chave nas configurações do programa")


def key_for(link: str, create: bool = False) -> str:
    """A chave do código desta planilha: a mesma toda vez que ele copia (o script já implantado continua valendo),
    e outra para outra planilha (o endereço antigo não responde pela nova). A que espera o teste vem antes da que está
    ligada: pega do outro PC, é ela que o código copiado tem que levar, ou ele desligaria o outro. ``create``: sorteia, se não
    há, e guarda à parte; a ligação que está funcionando só é trocada quando a nova passa no teste."""
    ident = oficial_rede.sheet_id(link)
    if not ident:
        return ""
    waiting = _pending()
    if _is_of(waiting, link):
        return str(waiting["chave"])
    saved = oficial_rede.load_settings()
    if saved.key and oficial_rede.sheet_id(saved.link) == ident:
        return saved.key
    if not create:
        return ""
    key = oficial_rede.new_key()
    _keep_key(key, link)
    return key


# --------------------------------------------------------------------------
# Textos do resultado
# --------------------------------------------------------------------------

def target_of(s: Sending) -> Target:
    return TO_HOME if s.tab.homepage else TO_DADOS


def only_new(home: Sending) -> bool:
    """O que o "Gravar" poria agora na Homepage é só linha nova, de partida que não está lá? (quem diz é o plano: ``homepage.plan``)
    A linha já começada espera ele ver. O mapa em dúvida e o valor diferente nunca vão sem a resposta dele, e não seguram os outros;
    só com dúvida, não há o que gravar."""
    ready = [m for m in home.maps if m.left and not m.waiting]
    return all(m.kind == "novo" for m in ready) and bool(ready or not home.waiting)


def headline(s: Sending, after: bool = False) -> str:
    """O resumo do envio, uma frase por linha."""
    if s.preview:
        return preview_text(s, after)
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
        left = s.has_picks and not s.no_picks and target.left_picks or target.left
        parts.append(left if not s.times or s.no_tags else left.replace("O Strat e o Tier ficam", "O Strat fica")
                     .replace("O Tier e as caixinhas", "As caixinhas"))       # (o Tier que a aba não diz é dito no mapa)
    return "\n".join(parts)


def preview_text(s: Sending, after: bool = False) -> str:
    """O resumo da prévia: o que o "Gravar" vai pôr na planilha. Nada foi gravado ainda. (Com erro, é ele que aparece.)
    ``after``: é a Homepage que vai em seguida, e a "Dados das Taticas" já foi."""
    if s.error:
        return ""
    parts = [MOVED_HOME if after else MOVED] if s.moved else []
    parts.append(ONLY_HOME if after else NOT_YET)
    if book := getattr(s.client, "book", ""):              # (ligado numa cópia para testar, é aqui que ele vê em qual vai)
        parts.append(f'Planilha: "{book}".')
    ready = [m for m in s.maps if m.left and not m.waiting]
    if ready:
        parts.append(f"{count(sum(len(m.left) for m in ready), 'célula vazia vai', 'células vazias vão')} ser "
                     f"{'preenchida' if sum(len(m.left) for m in ready) == 1 else 'preenchidas'} em {count(len(ready), 'mapa', 'mapas')}.")
    if rows := sum(m.clock_will for m in s.maps):
        parts.append(f'{count(rows, "horário de kill vai", "horários de kill vão")} para a aba "{CLOCK_TAB}".')
    if s.home is not None and (lines := sum(bool(m.left) and not m.waiting for m in s.home.maps)):
        parts.append(f"{count(lines, 'mapa vai', 'mapas vão')} para a Homepage (scrim nova).")
    if s.unordered:
        parts.append("As linhas de um envio de antes, que ficaram no fim da Homepage, vão para o lugar delas pela data.")
    if s.clashes:
        n = len(s.clashes)
        parts.append(f"{count(n, 'coisa já está preenchida', 'coisas já estão preenchidas')} com outro valor e "
                     f"{'fica' if n == 1 else 'ficam'} como {'está' if n == 1 else 'estão'}. Depois de gravar, você escolhe se quer "
                     "trocar.")
    if s.waiting:
        parts.append(f"{count(len(s.waiting), 'mapa espera', 'mapas esperam')} a sua confirmação. Dos que perguntam, só vão os que "
                     "você marcar.")
        if not s.tab.homepage and any(s.maps[i].fresh for i in s.waiting):
            parts.append(TO_HOME_TOO)
    if outside := sum(m.outside for m in s.maps):
        parts.append(f"{count(outside, 'mapa não vai', 'mapas não vão')} para a planilha.")
    if check := sum(m.to_check for m in s.maps):
        parts.append(f"{count(check, 'round', 'rounds')} para você conferir no vídeo.")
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
    if s.preview:
        return ". ".join([f"{target_of(s).log} ({name}): nada gravado ainda, {sum(len(m.left) for m in s.maps if not m.waiting)} "
                          f"célula(s) por gravar em {len(s.maps)} mapa(s)"] + ([f"Parou: {s.error}"] if s.error else [])
                         + [capital(w) for w in (*s.warnings, *s.notices)])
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


def map_text(m, preview: bool = False) -> str:
    """O que aconteceu com um mapa, ao lado do nome dele. ``preview``: o que vai acontecer."""
    if m.plan is None or m.outside:
        return ""
    if m.fresh:                              # bate só em parte, ou não está na planilha: o que foi achado é a pergunta
        return f"não gravei nada: {m.waiting}"
    first, last = m.plan.rows
    if first == last and preview and m.kind == "novo":
        text = "linha nova, que vai para o lugar dela pela data: "
    elif first == last:                      # na Homepage (a linha nova vai para o lugar dela pela data; na dúvida, fica no fim)
        text = (f"linha nova {first}, {'em ordem pela data' if m.in_order else 'no fim da tabela'}: " if m.kind == "novo" else
                f"linha {first}: ")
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
    if preview:
        will = [f"{count(len(m.left), 'célula vazia', 'células vazias')} para preencher"] if m.left else []
        if m.clock_will:
            will.append(count(m.clock_will, "horário de kill", "horários de kill"))
        if m.clashes:
            will.append(f"{len(m.clashes)} já com outro valor")
        return text + (", ".join(will) if m.left or m.clock_will else ", ".join(["nenhuma célula vazia para preencher", *will])
                       if will else "já está tudo na planilha")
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
        self.trouble = ""                    # por que o último envio parou, se foi pela ligação (a janela dela abre nos passos)
        self.trouble_from = LAST_SEND        # (ou a aba que leu a planilha)
        self.draft: dict | None = None       # o rascunho da ligação que não deu para gravar no config.json
        app.root.bind("<Destroy>", self._closed, add="+")

    def _closed(self, event) -> None:
        if event.widget is self.app.root:
            self.stop.set()
            if self.setup is not None:       # (o programa fechado com a janela da ligação aberta: o que ele colou fica)
                self.setup.keep()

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

    def open_setup(self, steps: bool | None = None) -> None:
        """A janela da ligação. ``steps``: já nos passos, ou não; sem dizer, só abre neles se falta alguma coisa (não está
        ligado, há uma ligação nova pela metade, ou o último envio parou por causa dela)."""
        self.app.config_opens()
        if self.setup is None:
            self.setup = SetupWindow(self, steps)
        elif steps or self.trouble:
            self.setup.show_steps()
        self.setup.show()

    def sent(self, sending: Sending, problem) -> None:
        """Um envio acabou: ficou algum problema que se resolve na janela da ligação?"""
        if problem:
            return
        asked = [w for w in (*sending.warnings, *sending.notices) if SETUP_BUTTON in w]
        if sending.error and sending.code in SETUP_CODES:
            self.trouble, self.trouble_from = sending.error, LAST_SEND
        elif asked:
            self.trouble, self.trouble_from = asked[0], LAST_SEND
        elif not sending.error:
            self.trouble = ""

    def _ready(self) -> bool:
        self.app.config_opens()              # (o arquivo que estava preso na abertura pode ter soltado)
        if oficial_rede.configured():
            return True
        self.open_setup()
        return False

    def _open(self, key, name: str, load, target: Target = TO_DADOS, folder: bool = False, only=None, after=None) -> None:
        """``after``: a janela da "Dados das Taticas" de que este envio para a Homepage é a continuação."""
        if self.running or not self._ready():
            return
        if target is TO_HOME:                # (cada envio tem a janela dele)
            key = ("homepage", key)
        old = self.windows.pop(key, None)
        if old is not None:
            old.destroy()
        window = self.windows[key] = SendWindow(self, key, name, load, folder, target, only, after)
        window.start()

    def undo(self, send=None) -> None:
        """A janela de desfazer: a lista dos envios ou, com ``send`` (``oficial_desfazer.Send``), já desfazendo este."""
        from .gui_desfazer import UndoWindow

        if self.running or not self._ready():
            return
        old = self.windows.pop("desfazer", None)
        if old is not None:
            old.destroy()
        window = self.windows["desfazer"] = UndoWindow(self, send)
        window.start()

    @staticmethod
    def sheet_mark(saved=None) -> str:
        """O resumo do id da planilha ligada (ou da de ``saved``), para o diário do desfazer."""
        return oficial_desfazer.sheet_mark(oficial_rede.sheet_id((saved or oficial_rede.load_settings()).link))

    def config_opened(self) -> None:
        """As configurações, que estavam presas na abertura, abriram (``App._config_again``): os passos de quem nunca ligou não
        servem para quem já está ligado."""
        if self.setup is not None and self.setup.held:
            self.setup.config_opened()

    def times(self):
        """O Tier e a região de cada time, como estão guardados agora (uma cópia: a aba pode mudar no meio do envio). Se o
        arquivo não abre, o envio vai sem eles e o registro diz."""
        try:
            return regioes_tiers.load()
        except regioes_tiers.TimesProblem as exc:
            self.app.log(f"Regiões e Tiers: {exc}. O envio vai sem eles.")
            return None

    def client(self, target: Target = TO_DADOS, saved=None) -> oficial_rede.Oficial:
        """``saved``: a ligação (``oficial_rede.Settings``); sem dizer, a que vale agora."""
        saved = saved or oficial_rede.load_settings()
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
        self.width = width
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


class _Rolling:
    """Um quadro que rola quando não cabe na janela. O lugar da barra fica sempre reservado, e os textos quebram antes dela."""

    def __init__(self, parent, app):
        self.app = app
        self.outer = ttk.Frame(parent)
        self.outer.columnconfigure(0, weight=1)
        self.outer.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(self.outer, highlightthickness=0, width=1, height=1)
        self.canvas.rolls = True                             # (a roda do mouse: ``App._on_wheel``)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.bar = ttk.Scrollbar(self.outer, orient="vertical", command=self.canvas.yview)
        self.outer.columnconfigure(1, minsize=self.bar.winfo_reqwidth() + app._px(6))
        self.canvas.configure(yscrollcommand=self._moved)
        self.inner = ttk.Frame(self.canvas)
        self.inner.columnconfigure(0, weight=1)
        self.place = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.labels: list[ttk.Label] = []
        self.canvas.bind("<Configure>", lambda e: self.wrap(e.width))
        self.inner.bind("<Configure>", lambda _e: self.measure())

    def wrap(self, width: int) -> None:
        self.canvas.itemconfigure(self.place, width=width)
        for label in self.labels:
            label.configure(wraplength=max(200, width - self.app._px(4)))

    def measure(self) -> None:
        height = self.inner.winfo_reqheight()
        self.canvas.configure(height=height, scrollregion=(0, 0, 1, height))

    def _moved(self, first, last) -> None:
        self.bar.set(first, last)
        if float(first) <= 0 and float(last) >= 1:
            self.bar.grid_remove()
        else:
            self.bar.grid(row=0, column=1, sticky="nse")

    def see(self, widget) -> None:
        """Rola até o widget aparecer inteiro."""
        total, top = max(1, self.inner.winfo_reqheight()), widget.winfo_rooty() - self.inner.winfo_rooty()
        first, last = (part * total for part in self.canvas.yview())
        if top < first:
            self.canvas.yview_moveto(top / total)
        elif top + widget.winfo_height() > last:
            self.canvas.yview_moveto((top + widget.winfo_height() - (last - first)) / total)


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
    """A ligação do programa com a planilha e o teste dela, que só lê.

    Já ligado, abre curta: diz que não precisa fazer nada, e os passos ficam atrás de um botão (``steps``: ver
    ``OficialPanel.open_setup``). Os passos são dois: os da primeira vez, em que ele cola no Google o código daqui, e os de
    quem já ligou em outro PC (``other``), em que ele traz o código que já está lá, para os dois usarem a mesma chave."""

    def __init__(self, panel: OficialPanel, steps: bool | None = None):
        super().__init__(panel, SETUP_TITLE, 760, 560, (620, 200))
        self.win.transient(self.app.root)
        self.link, self.url = tk.StringVar(), tk.StringVar()
        self.other = False
        self.reason, self.reason_of = "", ("", "")           # por que não deu certo, e com que link e URL
        draft = self._load()
        for var in (self.link, self.url):
            var.trace_add("write", lambda *_: self._show_keep())
        self.box = box = ttk.Frame(self.win, padding=16)
        box.pack(fill="both", expand=True)
        box.columnconfigure(0, weight=1)
        box.rowconfigure(0, weight=1)
        self.short = self._build_short(box)
        self.steps = _Rolling(box, self.app)
        self.message = ttk.Label(box, justify="left")
        self.message.grid(row=1, column=0, sticky="nw", pady=(12, 0))
        _wrapped(self.message, box, 36)
        foot = ttk.Frame(box)
        foot.grid(row=2, column=0, sticky="sew", pady=(12, 0))
        foot.columnconfigure(0, weight=1)
        ttk.Label(foot, text="O teste só lê a planilha: não grava nada.", style="Muted.TLabel").grid(row=0, column=0,
                                                                                                    sticky="w")
        self.test_button = panel.button(foot, TEST_TEXT, self.test, style="Run.TButton")
        self.test_button.grid(row=0, column=1)
        self.close_button = ttk.Button(foot, text="Fechar", command=self.close)
        self.close_button.grid(row=0, column=2, padx=(8, 0), sticky="ns")
        # (na linha de baixo: ao lado dos outros, não caberia com a letra grande)
        self.keep_button = panel.button(foot, KEEP_TEXT, self.keep_old)
        self.keep_button.grid(row=1, column=0, columnspan=3, sticky="w", pady=(8, 0))
        self._build_steps()
        self.in_steps = False
        if steps or steps is None and (draft or panel.trouble or not oficial_rede.configured()):
            self.show_steps()
        else:
            self.show_short()
        self.held = self.app.config_held     # (as configurações não abriram: não dá para saber se este PC está ligado)
        if self.held:
            self._say(CONFIG_HELD, "Err.TLabel")
        elif self.reason:
            self._say(f"Da última vez: {self.reason}", "Err.TLabel")
        elif panel.trouble:
            self._say(f"{panel.trouble_from} avisou: {panel.trouble}.", "Err.TLabel")
        self.apply_theme()

    # ---------------------------------------------------------------- o que fica guardado

    def _load(self) -> bool:
        """Os campos como ele deixou. Devolve se há uma ligação nova pela metade."""
        saved, waiting = oficial_rede.load_settings(), _pending()
        draft = _kept(DRAFT_KEY) if self.panel.draft is None else self.panel.draft
        link, url, reason = (str(draft.get(name) or "") for name in ("link", "url", "motivo"))
        self.other = bool(draft.get("outro_pc") if draft else waiting.get("pega"))
        if not draft:
            link, url = (str(waiting.get("link") or ""), "") if waiting else (saved.link, saved.url)
        self.link.set(link)
        self.url.set(url)
        self.reason, self.reason_of = reason, (link, url)
        return bool(draft or waiting)

    def _fields(self) -> tuple[str, str]:
        return self.link.get().strip(), self.url.get().strip()

    def _is_saved(self) -> bool:
        """Os campos são os da ligação que já vale (ou estão vazios) e não há chave nova esperando o teste?"""
        saved, (link, url) = oficial_rede.load_settings(), self._fields()
        same = (link, oficial_rede.clean_script_url(url)) == (saved.link, saved.url)
        return (same or not link and not url) and not _pending()

    def config_opened(self) -> None:
        """Agora dá para saber se este PC está ligado. O que ele já escreveu nos campos fica."""
        self.held = False
        if any(self._fields()):
            self._say("As configurações do programa abriram.", "Muted.TLabel")
            return
        draft = self._load()
        self._build_steps()
        if draft or not oficial_rede.configured():
            self.show_steps()
        else:
            self.show_short()
        self._say("As configurações do programa abriram." + (f" Da última vez: {self.reason}" if self.reason else ""), "Muted.TLabel")
        self.apply_theme()

    def keep(self) -> None:
        """Guarda o que está nos campos, certo ou errado, com o motivo se foi com eles que não deu certo."""
        link, url = self._fields()
        if self.held and not (link or url):      # (em branco porque as configurações não abriram: o que há nelas fica)
            return
        draft = {} if self._is_saved() else {"link": link, "url": url, "outro_pc": self.other,
                                             "motivo": self.reason if self.reason_of == (link, url) else ""}
        self._store(draft)

    def _store(self, draft: dict) -> None:
        from . import gui

        if draft == _kept(DRAFT_KEY) or gui._save_config({DRAFT_KEY: draft}):
            self.panel.draft = None
        else:
            self.panel.draft = draft             # não deu para gravar agora: vale até fechar o programa

    def keep_old(self) -> None:
        """Desiste da ligação nova: a de antes, que nunca deixou de valer, volta aos campos."""
        from . import gui

        if self.panel.running or not oficial_rede.configured():
            return
        if not gui._save_config({DRAFT_KEY: {}, PENDING_KEY: {}}):
            self._say("Não consegui mexer nas configurações do programa agora. Tente de novo.", "Err.TLabel")
            return
        self.panel.draft = None
        self._load()
        self._build_steps()
        self.show_short()
        self._say("Ficou a ligação de antes. Nada mudou na planilha nem no Google.", "Ok.TLabel")

    def _show_keep(self) -> None:
        """O botão de desistir só aparece quando há de que desistir."""
        if not hasattr(self, "keep_button"):
            return
        if self.in_steps and oficial_rede.configured() and not self._is_saved():
            self.keep_button.grid()
        else:
            self.keep_button.grid_remove()

    # ---------------------------------------------------------------- o que aparece

    def _build_short(self, box) -> ttk.Frame:
        short = ttk.Frame(box)
        short.columnconfigure(0, weight=1)
        for row, (words, style) in enumerate((
                ("Este PC já está ligado com a planilha oficial. Não precisa fazer nada.", "TLabel"),
                (f"Para ligar outro PC, abra esta janela nele e clique em \"{OTHER_PC_TEXT}\". Este continua ligado.",
                 "Muted.TLabel"))):
            label = ttk.Label(short, text=words, style=style, justify="left")
            label.grid(row=row, column=0, sticky="w", pady=(0, 6))
            _wrapped(label, box, 36)
        ttk.Button(short, text=STEPS_TEXT, command=self.show_steps).grid(row=2, column=0, sticky="w", pady=(4, 0))
        return short

    def _build_steps(self) -> None:
        roll = self.steps
        for old in roll.inner.winfo_children():
            old.destroy()
        roll.labels = []
        rows = iter(range(30))
        ready = oficial_rede.configured()

        def text(words: str, style: str = "TLabel", pady=(10, 2)) -> None:
            label = ttk.Label(roll.inner, text=words, style=style, justify="left")
            label.grid(row=next(rows), column=0, sticky="w", pady=pady)
            roll.labels.append(label)

        def entry(variable) -> ttk.Entry:
            made = ttk.Entry(roll.inner, textvariable=variable)
            made.grid(row=next(rows), column=0, sticky="ew", padx=(0, self.app._px(4)))
            made.bind("<KeyRelease>", lambda _e: roll.see(made))
            return made

        def buttons(*made) -> None:
            frame = ttk.Frame(roll.inner)
            frame.grid(row=next(rows), column=0, sticky="w")
            for n, (words, command) in enumerate(made):
                ttk.Button(frame, text=words, command=command).pack(side="left", padx=(8 if n else 0, 0))

        self.link_entry = None
        if self.other:
            text("Os dois PCs vão usar a mesma ligação, e nenhum desliga o outro. Não mude nada no Google.", "Muted.TLabel", (0, 0))
            text("1. Abra o Google Apps Script com a mesma conta da outra vez e entre no projeto que você já criou (o nome dele "
                 "pode ser \"Projeto sem título\"). Clique no código, selecione tudo (Ctrl+A) e copie (Ctrl+C).")
            buttons(("Abrir o Google Apps Script", lambda: webbrowser.open(oficial_rede.PROJECTS_URL)))
            text("2. Volte aqui e clique no botão.")
            buttons((TAKE_TEXT, self.take_code))
            text("O código tem uma chave que vale como senha: ela não aparece aqui, e o programa a apaga da área de "
                 "transferência.", "Muted.TLabel", (4, 0))
            text("3. No Apps Script, clique em Implantar > Gerenciar implantações, copie a URL do App da Web (termina em /exec) "
                 "e cole aqui.")
            self.url_entry = entry(self.url)
            text("Nunca ligou em nenhum PC?", "Muted.TLabel", (14, 2))
            buttons((FIRST_TEXT, lambda: self._switch(False)))
        else:
            text("É uma vez só. A planilha continua privada: só o programa, com a chave dele, consegue ler e gravar.",
                 "Muted.TLabel", (0, 0))
            text("Já ligou o programa em outro PC? Não cole um código novo no Google, porque ele desligaria o outro:",
                 "Muted.TLabel", (6, 2))
            buttons((OTHER_PC_TEXT, lambda: self._switch(True)))
            text("1. Cole o link da planilha oficial (o endereço da barra do navegador, com ela aberta). É a do time, "
                 "onde vocês escrevem, e não a cópia que o programa usa de gabarito.")
            self.link_entry = entry(self.link)
            text("2. Copie o código e abra o Google Apps Script (entre com a conta que edita a planilha).")
            site = oficial_rede.PROJECTS_URL if ready else oficial_rede.CREATE_URL
            buttons(("Copiar o código", self.copy_code), ("Abrir o Google Apps Script", lambda: webbrowser.open(site)))
            text("O código tem uma chave que vale como senha: não mande para ninguém nem cole em outro lugar.",
                 "Muted.TLabel", (4, 0))
            if ready:
                text("Já estava ligado? Abra o projeto que você criou da outra vez, e não um novo (o nome dele pode ser "
                     "\"Projeto sem título\").", "Muted.TLabel", (4, 0))
            text("3. No Apps Script, apague tudo o que está no editor, cole o código (Ctrl+V) e salve (Ctrl+S).")
            text("4. Clique em Implantar > Nova implantação. Na engrenagem, escolha App da Web. Em \"Executar como\", "
                 "deixe Eu. Em \"Quem pode acessar\", escolha Qualquer pessoa. Clique em Implantar.")
            if ready:
                text("Se já estava ligado e só o código mudou: em Implantar > Gerenciar implantações, clique no lápis, "
                     "escolha Nova versão e Implantar. O endereço do passo 6 continua o mesmo.", "Muted.TLabel", (4, 0))
            text("5. Clique em Autorizar acesso e escolha a sua conta. O Google avisa que o app não foi verificado (é o "
                 "seu próprio script): clique em Avançado e em Acessar (não seguro). Se aparecer uma caixinha, marque; "
                 "depois, Continuar ou Permitir. A tela fala de todas as suas planilhas porque o Google não tem permissão "
                 "para uma só: o código só abre a do link que você colou.")
            text("6. Copie a URL do App da Web (termina em /exec) e cole aqui.")
            self.url_entry = entry(self.url)
        roll.wrap(max(roll.canvas.winfo_width(), 1) if self.win.winfo_viewable() and roll.outer.winfo_ismapped() else
                  self.width - 2 * 16 - roll.bar.winfo_reqwidth() - self.app._px(6))
        roll.canvas.yview_moveto(0)

    def _switch(self, other: bool) -> None:
        """Entre os passos da primeira vez e os de quem já ligou em outro PC."""
        self.other = other
        self._build_steps()
        self._say("", "TLabel")
        self.apply_theme()
        self.show_steps()
        self._fit(shrink=True)

    def show_steps(self) -> None:
        self.in_steps = True
        self.short.grid_remove()
        self.steps.outer.grid(row=0, column=0, sticky="nsew")
        self.test_button.configure(text=TEST_TEXT)
        self._show_keep()
        self._fit()

    def show_short(self) -> None:
        self.in_steps = False
        self.steps.outer.grid_remove()
        self.short.grid(row=0, column=0, sticky="new")
        self.test_button.configure(text=TEST_AGAIN_TEXT)
        self._show_keep()
        self._fit(shrink=True)

    def _fit(self, shrink: bool = False) -> None:
        """A altura que o conteúdo pede, até a da tela (daí para cima, os passos rolam), sem sair por baixo dela."""
        self.win.update_idletasks()
        self.steps.measure()
        self.win.update_idletasks()
        screen, scale = self.win.winfo_screenheight(), self.app._px(1000) / 1000
        size, x, y = re.fullmatch(r"(\d+x\d+)\+(-?\d+)\+(-?\d+)", self.win.geometry()).groups()
        width, now = (int(n) for n in size.split("x"))
        need = min(self.win.winfo_reqheight(), screen - 100)
        self.win.minsize(self.win.minsize()[0], min(need, round(480 * scale)))
        if need > now or shrink:
            top = min(int(y), max(0, screen - need - 70))
            self.win.geometry(f"{width}x{need}" + (f"+{x}+{top}" if top != int(y) else ""))
            self.win.update_idletasks()

    def show(self) -> None:
        self._fit()
        super().show()
        if self.in_steps:
            (self.link_entry if self.link_entry is not None and not self.link.get() else self.url_entry).focus_set()

    def close(self) -> None:
        self.keep()
        self.panel.setup = None
        self.win.destroy()
        self.link = self.url = None

    def _say(self, text: str, style: str) -> None:
        self.message.configure(text=text, style=style)
        self._fit()                              # um texto comprido não pode empurrar os botões para fora da janela

    def _wrong(self, text: str) -> None:
        """Não deu certo: diz por quê, e o motivo fica guardado com o que ele colou."""
        self.reason, self.reason_of = text, self._fields()
        self.keep()
        self._say(text, "Err.TLabel")
        self._show_keep()

    # ---------------------------------------------------------------- o que ele pede

    def copy_code(self) -> None:
        link = self.link.get().strip()
        try:
            if not oficial_rede.sheet_id(link):
                oficial_rede.script_text(link, "")          # a mensagem do link errado
            code = oficial_rede.script_text(link, key_for(link, create=True))
        except (ValueError, OSError, RuntimeError) as exc:
            self._wrong(capital(str(exc)) + ("" if str(exc).endswith((".", ")")) else "."))
            return
        self.app.copy(code, "Código do script copiado.")
        self.keep()
        self._say("Código copiado: agora cole no editor do Apps Script (passo 3).", "Ok.TLabel")
        self._show_keep()

    def take_code(self) -> None:
        """Traz a chave do código que já está no Google (o que ele colou lá pelo outro PC), sem mostrá-la."""
        try:
            copied = self.app.root.clipboard_get()
        except tk.TclError:                      # vazia, ou com uma imagem
            copied = ""
        before = oficial_rede.sheet_id(self.link.get())
        try:
            link, key = oficial_rede.read_script(copied)
            _keep_key(key, link, pega=True)
        except (ValueError, OSError) as exc:
            self._say(capital(str(exc)) + ".", "Err.TLabel")
            return
        self.app.root.clipboard_clear()          # a chave vale como senha: não fica para ser colada noutro lugar
        changed = before and before != oficial_rede.sheet_id(link)
        if before != oficial_rede.sheet_id(link):
            self.link.set(link)
        self.keep()
        self._say("Peguei o código. Agora cole a URL (passo 3) e clique em Testar e salvar."
                  + (" Atenção: a planilha desse código não é a do link que estava aqui. Vai valer a do código." if changed else ""),
                  "Ok.TLabel")
        self._show_keep()
        self.url_entry.focus_set()

    def _is_linked(self, link: str, url: str) -> bool:
        """É a ligação que já vale neste PC?"""
        saved = oficial_rede.load_settings()
        return saved.ready and (saved.link, saved.url) == (link, oficial_rede.clean_script_url(url)) and not _pending()

    def test(self) -> None:
        link, url = self._fields()
        key, step = key_for(link), 3 if self.other else 6
        if self.other and not (_pending().get("pega") and _is_of(_pending(), link)) and not self._is_linked(link, url):
            problem = f"Falta pegar o código (passo 2): copie o código no Apps Script e clique em {TAKE_TEXT}."
        elif not oficial_rede.sheet_id(link):
            problem = "Falta o link da planilha (passo 1): ele começa com https://docs.google.com/spreadsheets/d/"
        elif not key:
            problem = "Falta copiar o código desta planilha (passo 2) e colar no Apps Script."
        elif not oficial_rede.script_url_ok(url):
            problem = (f"O endereço do passo {step} tem que ser a URL do App da Web: começa com https://script.google.com/ e "
                       "termina em /exec (não é o da página do editor, nem o que termina em /dev).")
        else:
            problem = ""
        if problem:
            self._wrong(problem)
            return
        self.keep()                              # (o programa pode fechar antes da resposta)
        self._say("Lendo a planilha (pode levar alguns segundos)...", "Muted.TLabel")

        def work():
            dados = oficial_rede.Oficial(url, key)
            sheet = Sheet.from_reply(dados.read())
            sheet.book = dados.book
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

        url, key, link = settings
        if not problem:
            try:
                oficial_rede.save_settings(*settings)
                self.panel.trouble = ""
                if _pending().get("chave") == key:       # (outra, copiada ou pega durante o teste, fica)
                    gui._save_config({PENDING_KEY: {}})
            except OSError as exc:
                problem = exc
        # ele pode ter fechado (e aberto de novo) a janela durante o teste
        window = self if self.win.winfo_exists() else self.panel.setup
        if window is None:
            kept = _kept(DRAFT_KEY)
            if (kept.get("link"), kept.get("url")) == (link, url):
                self._store({**kept, "motivo": f"Não deu certo: {problem}"} if problem else {})
            if problem:
                if getattr(problem, "code", "") in SETUP_CODES and not kept:
                    self.panel.trouble, self.panel.trouble_from = str(problem), "O teste da ligação"
                self.app.status.set("O teste da ligação com a planilha oficial não deu certo: abra a janela dela para ver.")
            else:
                self.app.status.set("O programa está ligado com a planilha oficial.")
            return
        window._show_test(value, problem, settings)

    def _show_test(self, value, problem, settings) -> None:
        url, _key, link = settings
        if self._fields() != (link, url):        # ele já mexeu nos campos: o que aconteceu não é mais com eles
            self.keep()
            self._show_keep()
            self._say(f"O teste anterior não deu certo: {problem}" if problem else
                      "A ligação testada passou e já vale. O que está nos campos agora ainda não foi testado.",
                      "Err.TLabel" if problem else "Muted.TLabel")
            return
        if problem:
            if getattr(problem, "code", "") in SETUP_CODES:
                if self._is_linked(link, url):   # a que já valia parou de funcionar
                    self.panel.trouble, self.panel.trouble_from = str(problem), "O teste da ligação"
                self.show_steps()
            self._wrong(f"Não deu certo: {problem}")
            return
        self.reason = ""
        self.keep()
        self._show_keep()
        sheet, home, clock = value
        rounds, free = sheet.filled_rounds, sheet.next_free()
        place = (f"o próximo mapa novo entra na linha {free}" if free else
                 "não há mais linha livre para mapa novo (crie mais no fim da aba)")
        named = f'"{sheet.book}" ' if sheet.book else ""
        text = f"Ligado! A planilha {named}tem {count(rounds, 'round preenchido', 'rounds preenchidos')}, e {place}. "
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
        elif home.script < oficial_rede.ORDER_SCRIPT:             # (a mesma versão que grava o Tier e a Region: ``TAGS_SCRIPT``)
            self._say(f"{text}Os botões já funcionam, mas o Tier e a Region da Homepage ainda não vão, e as linhas novas dela ainda "
                      f"ficam no fim da tabela, em vez de irem para o lugar delas pela data: o código que está no Google é de antes "
                      f"disso. Aqui mesmo, {oficial_rede.UPDATE_STEPS}.", "Err.TLabel")
        else:
            times = (f'A aba "{CLOCK_TAB}" tem {count(len(clock.raw), "linha", "linhas")}, '
                     f'{clock.reserved or "nenhuma"} à espera da hora' if clock.exists else
                     f'A aba "{CLOCK_TAB}" é criada no primeiro envio que tiver a hora das kills')
            self._say(f"{text}A Homepage tem {count(home.filled, 'mapa', 'mapas')}, e o próximo entra no lugar "
                      f"dele pela data. {times}. Agora é só fechar esta janela e clicar em \"{SEND_TEXT}\" ou em "
                      f"\"{HOME_TEXT}\".", "Ok.TLabel")
        if str(self.message.cget("style")) == "Err.TLabel":      # (o que falta fazer está nos passos, os de copiar o código daqui)
            if self.other:
                self.other = False
                self._build_steps()
                self.apply_theme()
            self.show_steps()
        self.app.status.set("O programa está ligado com a planilha oficial.")


# --------------------------------------------------------------------------
# O envio
# --------------------------------------------------------------------------

class SendWindow(_Window):
    """O envio de um mapa, de um vídeo ou de uma pasta: o andamento e, no fim, o que foi preenchido, o que espera a
    confirmação dele e o que já estava preenchido com outra coisa. ``only``: só o mapa desta posição do vídeo. A pasta
    inteira para a Homepage começa com ele escolhendo os mapas (``choose``)."""

    def __init__(self, panel: OficialPanel, key, name: str, load, folder: bool, target: Target = TO_DADOS, only=None,
                 after: SendWindow | None = None):
        super().__init__(panel, target.title, 1180, 300, (760, 260))
        self.target, self.only = target, only
        self.choose = folder and target.tab.homepage
        self.height = 0                                    # a que ``_fit`` pôs por último
        self.key, self.name, self.load, self.folder = key, name, load, folder
        self.sending: Sending | None = None
        self.after = after                                 # a janela da "Dados das Taticas" que abriu esta
        # a ligação deste envio: trocada no meio dele, a planilha de cada gravação e a do diário têm que ser a mesma
        self.saved = after.saved if after else oficial_rede.load_settings()
        # o diário do "Desfazer": o envio e a Homepage que vai em seguida são um só
        self.diary = after.diary if after else oficial_desfazer.Diary(panel.sheet_mark(self.saved), name)
        self.times = None                                  # o Tier e a região de cada time, lidos no começo do envio
        self.working = False                               # a operação em andamento é deste envio
        self.problem = ""                                  # o erro de antes de o envio começar
        self.marked: set[tuple] = set()                    # as sobreposições marcadas (``_mark_key``)
        self.items: dict[str, tuple] = {}                  # linha da tabela -> (posição do mapa, Clash)
        self.groups: dict[str, tuple[str, list[str]]] = {}     # grupo da tabela -> (nome, as linhas dele)
        self.yes: dict[int, tk.BooleanVar] = {}            # mapa à espera -> a caixinha dele
        self.no: dict[int, tk.BooleanVar] = {}             # ... -> a da 2ª saída ("não é: é scrim nova, usar espaço novo")
        self.places: dict[int, dict] = {}                  # ... -> {bloco: a caixinha dele}, quando mais de um pode ser o do mapa
        self.asked: dict[int, str] = {}                    # mapa à espera -> a pergunta que estava com a caixinha
        self.pressed = False                               # ele já clicou em "Gravar" nesta janela
        self.went_on = False                               # a Homepage que vai em seguida já foi gravada sem esperar outro clique
        self.homes: list[SendWindow] = []                  # as janelas da Homepage que foram em seguida desta
        if after:
            after.homes.append(self)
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
        self.marks_box = marks
        self.leave_button = ttk.Button(marks, text="Deixar como está", command=self.close)
        self.leave_button.grid(row=0, column=4, padx=(8, 0))

    def _build_foot(self) -> None:
        foot = ttk.Frame(self.box)
        foot.grid(row=6, column=0, sticky="ew", pady=(10, 0))
        foot.columnconfigure(2, weight=1)
        ttk.Button(foot, text=SETUP_BUTTON, command=self.panel.open_setup).grid(row=0, column=0)
        self.undo_button = ttk.Button(foot, text=UNDO_TEXT, command=self.undo)
        self.undo_button.grid(row=0, column=1, padx=(8, 0))
        self.undo_button.grid_remove()
        self.again_button = ttk.Button(foot, text="Tentar de novo", command=self.again)
        self.again_button.grid(row=0, column=3, padx=(0, 8))
        self.again_button.grid_remove()
        self.record_button = ttk.Button(foot, text=RECORD_TEXT, command=self.record)
        self.record_button.grid(row=0, column=4, padx=(0, 8))
        self.record_button.grid_remove()
        self.close_button = ttk.Button(foot, text="Fechar", command=self.close)
        self.close_button.grid(row=0, column=5)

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
        for widget in (self.unmark_all, self.again_button, self.undo_button, *self.waiting_widgets):
            widget.state(state)
        self._show_marks()
        self._show_yes()

    def _show_yes(self) -> None:
        """O botão dos mapas que esperam a confirmação: só acende com algum marcado."""
        n = sum(1 + len(self.sending.maps[i].also) for i in self._answered())
        s = self.sending
        self.record_button.state(["!disabled"] if not self.panel.running and s and (
            n or s.unordered or s.home and s.home.todo or any((m.left or m.clock_will) and not m.waiting for m in s.maps)) else ["disabled"])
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
        for var in () if on else (*self.no.values(), *(var for found in self.places.values() for var in found.values())):
            var.set(False)
        self._show_yes()

    def _picked(self, i: int, picked) -> None:
        """Uma das saídas da pergunta foi marcada (``picked``, a caixinha dela): as outras desmarcam."""
        for var in filter(None, (self.yes.get(i), self.no.get(i), *self.places.get(i, {}).values())) if picked.get() else ():
            if var is not picked:
                var.set(False)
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
                            "Vendo o que falta na planilha. Nada é gravado sem você conferir.")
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
                + f"Enviar {'todos' if videos > 1 else 'mesmo assim'} para {self.target.where}? Antes de gravar, a janela "
                "mostra o que vai ser preenchido.", parent=self.win, **({"icon": "warning", "default": "no"} if doubts else {}))
        finally:
            self.working = False
            self.panel.set_running(False)
        if yes:
            self._send(items)
        else:
            self._forget()

    def _send(self, items) -> None:
        self.times = self.after.times if self.after else self.panel.times()        # (as duas abas com os mesmos)
        ready = self.after.sending.home if self.after else None
        same = ready is not None and [id(m.item) for m in ready.maps] == [id(x) for x in items]
        self.sending = ready if same else self._new(self.target, items, self.only, self.choose)
        if not items:
            self.refresh()
            return
        if same:
            ready.client = self.panel.client(self.target, self.saved)
        if same and only_new(ready):                       # (ele já viu o que vai: grava, se nada mudou)
            self._work(ready.record, self._done, "Lendo a planilha...")
        else:
            self._work(self.sending.send if self.choose else self.sending.propose, self._done, "Lendo a planilha...")

    def _new(self, target: Target, items, only=None, choose: bool = False) -> Sending:
        homes = None if target.tab.homepage else lambda found: self._new(TO_HOME, found)
        return Sending(self.panel.client(target, self.saved), items, tab=target.tab, only=only, choose=choose, say=self._tell,
                       stop=self.panel.stop, dados=self._dados(target), diary=self.diary, homes=homes, times=self.times)

    def _dados(self, target: Target):
        """Para a Homepage, como ler a "Dados das Taticas": o time da linha nova sai escrito como o do bloco de lá."""
        return self.panel.client(TO_DADOS, self.saved).read if target.tab.homepage else None

    def _goes_on(self, problem) -> bool:
        """A Homepage que vai em seguida e não tem nada para ele responder vai com o "Gravar" que ele já deu (``only_new``). Sem esse
        clique (a "Dados das Taticas" já estava completa, e a Homepage não foi lida na prévia), ela mostra a prévia dela.
        Uma vez só: se a planilha mudar no meio, a prévia fica."""
        s = self.sending
        if self.after is None or not self.after.pressed or self.went_on or problem or s.error or not s.preview or not only_new(s):
            return False
        self.went_on = True
        self._work(s.record, self._done, "Gravando na Homepage...")
        return True

    def _done(self, _value, problem) -> None:
        if self._goes_on(problem):
            return
        self.problem = str(problem or "")
        self.panel.sent(self.sending, problem)
        self.marked -= {_mark_key(*t) for t in self.sending.changed}      # estas ele olha de novo
        text = summary(self.sending, self.name)
        self.app.log(text + (f". {capital(self.problem)}" if self.problem else ""))
        if self.sending.trace:
            self.app.log(f"{CLOCK_TAB}: onde foi o erro do programa\n{self.sending.trace}")
        if not self.app.busy():
            choose = any(m.choice for m in self.sending.maps)
            self.app.status.set(f"{self.target.log}: " + ("o envio parou no meio, veja na janela dele."
                                                        if self.sending.error or self.problem else
                                                        "marque na janela os mapas que vão." if choose else
                                                        "nada foi gravado ainda, confira na janela e clique em Gravar."
                                                        if self.sending.preview else
                                                        "há mapa esperando a sua resposta na janela."
                                                        if self.sending.waiting else "pronto."))
        hidden = not self.win.winfo_viewable()
        self.refresh()
        if hidden:
            self.show()
        if self.after is not None and self.after.win.winfo_exists() and self in self.after.homes:
            self.after.refresh()                           # (lá, "Na Homepage (scrim nova)" diz o que foi gravado)
        self._to_homepage()

    def _to_homepage(self) -> None:
        """A scrim nova: os vídeos marcados em que a "Dados das Taticas" ficou pronta (sem erro e sem mapa esperando a
        resposta dele) vão em seguida para a Homepage, numa janela dela, cada vídeo uma vez. Os outros, só pelo botão."""
        if self.problem or self.target.tab.homepage or self.sending.preview:
            return
        items = [x for x in self.sending.chained() if (x.folder or x.out.video) not in self.chained]
        if not items:
            return
        self.chained |= {x.folder or x.out.video for x in items}
        self.app.log(f"Scrim nova ({self.name}): a Dados das Taticas ficou pronta, e agora "
                     f"{count(len(items), 'mapa vai', 'mapas vão')} para a Homepage.")
        self.panel._open((self.key, "scrim nova", len(self.chained)), self.name, lambda _say: items, TO_HOME, after=self)

    def again(self) -> None:
        if self.panel.running:
            return
        self.problem = ""
        old, self.saved = self.saved, oficial_rede.load_settings()                # a ligação pode ter sido refeita
        if self.panel.sheet_mark(old) != self.panel.sheet_mark(self.saved):       # é outra planilha: outro envio, desde a prévia
            self.diary, self.after = oficial_desfazer.Diary(self.panel.sheet_mark(self.saved), self.name), None
            self.sending, self.chained, self.marked, self.homes, self.pressed = None, set(), set(), [], False
        if self.sending is None or not self.sending.maps:
            self.start()
            return
        self.sending.client = self.panel.client(self.target, self.saved)
        self.sending.dados = self._dados(self.target)
        if self.sending.preview:                                 # (nada foi gravado: a prévia de novo, e outro clique para gravar)
            self.pressed = False
            self._work(self.sending.propose, self._done, "Lendo a planilha...")
            return
        chosen, fresh = self._chosen(), self._fresh()            # (vale o que está marcado agora)
        self._work(lambda: self.sending.retry(chosen, fresh), self._done, "Lendo a planilha...")

    def _chosen(self) -> list[int]:
        return [i for i, var in self.yes.items() if var.get()]

    def _fresh(self) -> list:
        """Os mapas em que ele marcou a 2ª saída da pergunta, e (mapa, bloco) dos em que ele escolheu um entre vários."""
        return [i for i, var in self.no.items() if var.get()] + [
            (i, text) for i, found in self.places.items() for text, var in found.items() if var.get()]

    def _answered(self) -> set:
        """Os mapas em que alguma saída está marcada."""
        return {*self._chosen(), *(x[0] if isinstance(x, tuple) else x for x in self._fresh())}

    def record(self) -> None:
        """O "Gravar" da prévia, com os mapas marcados."""
        if self.panel.running or not (self.sending and self.sending.preview):
            return
        self.pressed = True
        chosen, fresh = self._chosen(), self._fresh()
        self._work(lambda: self.sending.record(chosen, fresh), self._done, "Lendo a planilha...")

    def _sent(self):
        """O que este envio gravou, para desfazer (None: nada)."""
        return next((x for x in oficial_desfazer.sends_of(self.diary.folders, self.diary.sheet) if x.id == self.diary.send), None)

    def undo(self) -> None:
        """O "Desfazer este envio": pergunta, e a janela de desfazer mostra o que voltou."""
        send = None if self.panel.running else self._sent()
        if send is None or not messagebox.askyesno(
                UNDO_TEXT, "Desfazer este envio? A planilha volta a ter o que tinha antes dele, nas abas em que ele mexeu. O que alguém "
                "mudou depois do envio fica como está.", icon="warning", default="no", parent=self.win):
            return
        for window in [w for w in self.panel.windows.values() if getattr(w, "diary", None) is self.diary]:
            window._forget()                               # (o que elas mostram deixou de valer)
        self.panel.undo(send)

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
            if self.after is not None and self.after.win.winfo_exists() and not self.after.working:
                self.after.refresh()                       # (o que falta na Homepage já não está na janela dela)

    def _forget(self) -> None:
        if self.panel.windows.get(self.key) is self:
            del self.panel.windows[self.key]
        self.destroy()

    def destroy(self) -> None:
        self.win.destroy()
        # (as imagens e as variáveis do Tk são apagadas aqui, e não pelo coletor, que pode rodar noutra thread)
        self.checks, self.yes, self.no, self.places = {}, {}, {}, {}

    # ---------------------------------------------------------------- o resultado

    def refresh(self) -> None:
        s = self.sending
        self.table_box.configure(text="Já está preenchido com outra coisa" if s and s.preview else "Já estava preenchido com outra coisa")
        error = self.problem or (s.error if s else "")
        code = s.code if s and not self.problem else ""
        started = bool(s and (s.filled or s.replaced or s.warnings))      # (com erro, os horários nem começaram)
        text = headline(s, self.after is not None) if s else ""
        self.head.configure(text=text)
        self.scrim.configure(text=scrim_text(s))
        if self.scrim.cget("text"):
            self.scrim.grid()
        else:
            self.scrim.grid_remove()
        lines = [f"{'Parou no meio' if started and not s.preview else 'Não enviei'}: {error}."] if error else []
        if code in SETUP_CODES:
            lines.append("Se precisar mexer na ligação, o botão é o \"Ligação com a planilha...\", embaixo.")
        lines += [capital(w) + "." for w in ([*s.warnings, *s.notices] if s else [])]
        if changed := sum(self._other_question(i) for i in self._answered()):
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
        preview = bool(s and s.preview)
        failed = bool(self.problem or s and (s.error or s.left or s.clock_left))
        for widget, wanted in ((self.head, self.head.cget("text")), (self.trouble, self.trouble.cget("text")),
                               (self.again_button, bool(self.problem or s and s.error) if preview else failed),
                               (self.close_button, not clashes or preview),
                               (self.record_button, preview and not s.error), (self.marks_box, not preview),
                               (self.undo_button, not self.working and self._sent() is not None),
                               (self.yes_box, bool(s and s.waiting) and not preview),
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
        home = bool(self._homes())                          # (os títulos das partes têm mais espaço em volta)
        self.text.configure(height=min(max(lines + (3 if home else 1), 5), 9 if self.items else 22))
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
        keep, fresh = ({x for x in marked if not self._other_question(x[0] if isinstance(x, tuple) else x)}
                       for marked in (self._chosen(), self._fresh()))
        text.configure(state="normal")
        text.delete("1.0", "end")
        for widget in self.waiting_widgets:
            widget.destroy()
        self.waiting_widgets, self.yes, self.no, self.places, self.asked = [], {}, {}, {}, {}
        maps = list(enumerate(s.maps)) if s else []
        sections = ((f"Marque os que vão para a {self.target.log}", [x for x in maps if x[1].choice]),
                    ("Precisam da sua confirmação (nada deles foi gravado)",
                     [x for x in maps if x[1].waiting and not x[1].choice]),
                    ("Não vão para a planilha" if s and s.preview else "Não foram para a planilha", [x for x in maps if x[1].outside]),
                    ("A planilha não aceitou (nada destes vídeos foi gravado agora)",
                     [x for x in maps if x[1].refused]),
                    ("", [x for x in maps if x[1].plan is not None and not x[1].waiting and not x[1].outside
                          and not x[1].refused]))
        homes = self._homes()
        several = sum(bool(found) for _, found in sections) > 1 or bool(homes)
        for title, found in sections:
            if not found:
                continue
            if several or title:
                text.insert("end", (title or "Na planilha") + "\n", ("section",))
            for i, m in found:
                self._write_map(i, m, i in keep, i in fresh, next((x[1] for x in fresh if isinstance(x, tuple) and x[0] == i), ""))
        for home in homes:
            self._write_home(home)
        text.delete("end-2c", "end-1c")                     # sem uma linha vazia no fim
        text.configure(state="disabled")

    def _homes(self) -> list[Sending]:
        """O que foi para a Homepage a partir desta janela; na prévia, o que vai."""
        s = self.sending
        if s is None or self.problem:
            return []
        return [w.sending for w in self.homes if w.sending] or ([s.home] if s.home is not None else [])

    def _write_home(self, home: Sending) -> None:
        """A Homepage da scrim nova: na prévia, o que vai; depois de gravar, o que entrou e o que falta, e onde."""
        text, maps = self.text, [m for m in home.maps if m.plan is not None]
        window = next((w for w in self.homes if w.sending is home), None)          # (sem ela, a Homepage ainda nem começou)
        opened = window is not None and bool(window.win.winfo_exists())
        if window is None:
            parts = [("Vai para a Homepage (scrim nova)" if home.preview else "Na Homepage (scrim nova)", maps)]
        else:
            done = [] if home.error else [m for m in maps if not m.waiting and not m.left]
            left = [m for m in maps if m not in done]
            where = "veja a janela dela" if opened else 'use o botão "Enviar para a Homepage"'
            parts = [("Na Homepage (scrim nova)", done)] * bool(done) + [
                (f"Falta gravar na Homepage: {where}", left)] * bool(left or home.error)
        for title, found in parts:
            text.insert("end", title + "\n", ("section",))
            for m in found:
                said = map_text(m, home.preview) or capital(m.notes[0] if m.notes else "não vai para a Homepage")
                text.insert("end", m.label, ("map",))
                text.insert("end", f"   {said}\n", ("first",))
                if m.waiting:
                    why = f"{capital(m.waiting)}. " if not m.fresh else ""
                    asks = ("A janela da Homepage pergunta depois de gravar." if window is None else
                            "A janela da Homepage pergunta." if opened else "")
                    text.insert("end", f"{why}{asks}".strip() + "\n", ("why",))
                for warning in (*filter(None, (m.refused,)), *m.warnings):
                    text.insert("end", capital(warning) + "\n", ("bad",))
        for why in filter(None, (home.error, *home.warnings, *home.notices)):
            text.insert("end", capital(why) + "\n", ("why",))

    def _other_question(self, i: int) -> bool:
        """O mapa ainda espera, mas a pergunta já não é a que estava com a caixinha dele."""
        now = self.sending.maps[i].waiting
        return i in self.asked and not was_read(now, self.asked[i])

    def _write_map(self, i: int, m, marked: bool, fresh: bool = False, place: str = "") -> None:
        """Um mapa no texto. O que espera a resposta dele leva a caixinha; a pergunta com duas saídas ("é este bloco" e "não
        é: é scrim nova, usar espaço novo") leva duas, ou uma para cada bloco que pode ser, e marcar uma desmarca as outras. O que
        tem a mesma pergunta de outro mapa do vídeo não leva nenhuma: a resposta de lá vale para ele."""
        text = self.text
        exits = []

        def ask(what: str, on: bool) -> tk.BooleanVar:
            var = tk.BooleanVar(value=on)
            exits.append(ttk.Checkbutton(text, text=what, variable=var, command=lambda: self._picked(i, var)))
            self.waiting_widgets.append(exits[-1])
            return var

        if m.follows is None and m.waiting:
            self.asked[i] = m.waiting
            if m.options:
                self.places[i] = {what: ask(what, what == place) for what in m.options}
            else:
                self.yes[i] = ask(m.label if m.choice else yes_text(m), marked)
            if m.fresh and not m.only_fresh:
                self.no[i] = ask(m.fresh, fresh and not marked)
        check = exits[0] if exits else None
        if m.choice:                                        # (a caixinha é o próprio nome do mapa: numa pasta são muitos)
            text.window_create("end", window=check)
        else:
            text.insert("end", m.label, ("map",))
        said = (map_text(m, self.sending.preview) if m.follows is None else
                f"vale a resposta do {self.sending.maps[m.follows].item.out.map}, em cima")
        text.insert("end", (f"   {said}" if said else "") + "\n", ("first",))
        if check is not None and not m.choice:
            if not m.fresh:                                 # (com as duas saídas, a pergunta já está ao lado do nome)
                text.insert("end", f"Por quê: {m.waiting}.\n", ("why",))
            if m.also:
                text.insert("end", f"A resposta vale também para {_names(m.also)}.\n", ("why",))
            for n, box in enumerate(exits):
                text.insert("end", "\n " if n and m.options else "   " if n else " ", ("note",))
                text.window_create("end", window=box)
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
            self.tree.item(line, image="" if self.sending.preview else self.checks["on" if line in on else "off"])
        for group, (name, lines) in self.groups.items():
            n = sum(line in on for line in lines)
            self.tree.item(group, image="" if self.sending.preview else
                           self.checks["on" if n == len(lines) else "some" if n else "off"], text=f"{name} ({len(lines)})")
            # (na coluna do lado: junto do nome, "Relógio das kills (12, 3 marcadas)" saía cortado)
            self.tree.set(group, "what", count(n, "marcada", "marcadas") if n else "")
        self.mark_all.state(["!disabled"] if self._usual() and not self.panel.running else ["disabled"])
        self.replace_button.configure(text=f"Substituir as marcadas ({len(on)})" if on else "Substituir as marcadas")
        self.replace_button.state(["!disabled"] if on and not self.panel.running else ["disabled"])

    def _mark(self, lines: list[str], on: bool) -> None:
        if self.panel.running or self.sending.preview:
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
        line = "" if self.sending.preview else self._on_check(event)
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
            self.detail.configure(text="Dois cliques na linha abrem o vídeo no começo do " + ("mapa." if home else "round.")
                                  if self.sending and self.sending.preview else text)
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
