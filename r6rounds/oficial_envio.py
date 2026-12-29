"""Enviar para a oficial: o envio, do começo ao fim, sem janela nenhuma.

Junta as outras duas partes: ``oficial.py`` diz o que cada célula recebe e ``oficial_rede.py`` lê e grava a
planilha. Quem mostra e pergunta é ``gui_oficial.py``, que roda isto numa thread própria (nada aqui mexe
na janela). A ordem é sempre a mesma:

1. ``Sending.send``: lê a planilha, planeja e grava sozinho as células vazias dos mapas sem dúvida;
2. o que sobra é dele: ``confirm`` (os mapas em que o programa não tem certeza de qual é o bloco) e ``replace``
   (o que já estava preenchido com outra coisa, só o que ele marcou, e só se ainda for o que ele viu).

Cada gravação leva um vídeo e é tudo ou nada. Se a planilha mudou depois da leitura, o script não grava
nada, e aqui ela é lida e planejada de novo (``TRIES`` vezes). Se a resposta se perde no caminho, só outra
leitura diz se a gravação foi feita. O vídeo em que a planilha recusa uma célula (lista fechada, célula
protegida) vai sem o "?" ou sem os personagens, se era isso; se não era, fica de fora, com o motivo, e os outros seguem.

O que foi gravado fica em ``enviado_oficial.csv``, na pasta de cada vídeo: a planilha é também o gabarito, e
uma célula preenchida por aqui não prova que o programa acertou.

Depois da "Dados das Taticas" vêm os horários das kills (``_send_clock``), numa aba à parte, com as regras de
``oficial_relogio``. São um extra: o que der errado neles vira um aviso (``no_clock``) e não muda nada do que já foi feito.
O que entrou e o que saiu dela fica em ``enviado_relogio.csv``.

O envio para a Homepage (``HOMEPAGE``, o outro botão) é o mesmo caminho, com a lógica de ``homepage.py`` no lugar da
de ``oficial.py`` e o arquivo ``enviado_homepage.csv``.

A scrim nova (0.17.62): o vídeo marcado (``Item.new_scrim``, lido da pasta dele) vai para o plano como ``marked``; a pergunta de
um mapa pode ter duas saídas (``MapState.fresh``), e a segunda, "é scrim nova, usar espaço novo", marca o vídeo. Pronta a
"Dados das Taticas" de um vídeo marcado, a janela manda os mapas dele para a Homepage (``Sending.chained``). Lá, o time da linha
nova é o do bloco da "Dados das Taticas" (``Sending.dados`` lê a aba antes de planejar) e, depois de gravar, a mesma leitura diz
se os bans de lá apareceram (``MapState.dados_bans``).
"""

from __future__ import annotations

import copy
import csv
import datetime as dt
import re
import threading
import traceback
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import homepage, oficial, oficial_relogio, scrim_nova
from .answers import canonical_map
from .oficial import (CHOOSE, PICKS_SCRIPT, UNSURE, Cell, Clash, MapOut, MapPlan, SheetProblem, _day, _has, _same, _same_value,
                      _text, maps_from_folder, maps_from_result, titles)
from .oficial_rede import UPDATE_CLOCK, UPDATE_LINK, UPDATE_PICKS, UPDATE_PICKS_AND_CLOCK, OficialError
from .oficial_relogio import ClockClash, MapIn, Swap, Want

SENT_FILE = "enviado_oficial.csv"
GONE = "o lugar deste mapa na planilha ficou vazio depois do envio: gravar de novo?"
# A 2ª saída da pergunta "é scrim nova?" quando o plano não traz o texto dela (``MapPlan.fresh``)
NEW_SPACE = "É scrim nova: usar espaço novo"
SENT_HEADER = ("quando", "linha", "mapa", "round", "coluna", "antes", "depois", "situação")
CLOCK_FILE = "enviado_relogio.csv"
CLOCK_HEADER = ("quando", "mapa", "round", "jogador", "evento", "adversário", "relógio", "pós-plant", "link", "situação")
CLOCK_LINES = 1500           # linhas da aba dos horários por gravação: as novas, as que mudam e as de antes delas
WRITTEN = "gravado"
NO_REPLY = "sem resposta do Google: pode ter sido gravado"
CLOCK_UNSORTED = f'a aba "{oficial_relogio.TAB}" não está na ordem da "{{}}": os rounds novos foram para o fim dela'
TRIES = 3                    # leituras de novo seguidas, sem nada gravado entre elas
PAUSE_S = 3.0                # espera antes de ler de novo (outra gravação em andamento, resposta perdida)
# Recusas em que nada foi gravado e que outra leitura resolve: a planilha não está mais como foi lida
READ_AGAIN = frozenset({"mudou", "cabecalho", "coluna", "linha", "formula", "ocupado"})


@dataclass(frozen=True)
class Tab:
    """A aba que recebe o envio: como se lê a resposta do script, como se planeja e onde se anota."""

    read: object                             # a resposta de "ler" -> a planilha lida
    plan: object                             # ``oficial.plan``
    sent_file: str
    homepage: bool = False                   # uma linha por mapa (e não uma por round)


DADOS = Tab(oficial.Sheet.from_reply, oficial.plan, SENT_FILE)
HOMEPAGE = Tab(homepage.Home.from_reply, homepage.plan, "enviado_homepage.csv", homepage=True)


@dataclass(frozen=True)
class Item:
    """Um mapa a enviar e a pasta de resultados do vídeo dele (onde fica o ``enviado_oficial.csv``)."""

    out: MapOut
    folder: Path | None = None
    # o vídeo dele está marcado como scrim nova (0.17.62): lido da pasta (``scrim_nova.ler``)
    new_scrim: bool = False


def result_items(result) -> list[Item]:
    """Os mapas de um vídeo analisado na janela (``job.JobResult``). A marca de scrim nova vem da pasta dele, como no envio
    de uma pasta: é o único lugar dela."""
    new = scrim_nova.ler(result.out_dir)
    return [Item(m, Path(result.out_dir), new) for m in maps_from_result(result)]


def folder_sheets(folder) -> list[Path]:
    """As planilhas de vídeo da pasta e das subpastas, na ordem de ``maps_from_folder``."""
    from .parts import without_part_folders
    from .report import SHEET_FILE

    return sorted(Path(folder).glob(f"**/{SHEET_FILE}"), key=lambda p: (without_part_folders(p), p))


def folder_items(folder, say=None, clock: bool = True, stop=lambda: False) -> list[Item]:
    """Os mapas de todos os vídeos da pasta, na ordem de ``maps_from_folder`` (o dia mais antigo primeiro), cada
    um com a pasta dele (o mesmo vídeo pode estar em dois conjuntos, com o mesmo nome de pasta). ``say``: recebe o andamento;
    ``clock=False``: sem os horários das kills, que a Homepage não usa; ``stop()``: verdadeiro se o programa foi fechado no meio
    da leitura dos nomes dos adversários (``relogio_lives.Stopped``)."""
    from .relogio_lives import Stopped

    found, sheets = [], folder_sheets(folder)
    for n, sheet in enumerate(sheets):
        where = f"live {n + 1} de {len(sheets)}"

        def tell(done: float) -> None:
            if stop():
                raise Stopped
            if say:
                say(f"Lendo os nomes dos adversários no kill feed (só na primeira vez): {where}, {100 * done:.0f}%...")

        if say:
            say(f"Lendo os resultados do programa: {where}...")
        new = scrim_nova.ler(sheet.parent)
        for m in maps_from_folder(sheet.parent, clock, tell):
            if m.video == sheet.parent.name:             # (e não um vídeo de uma subpasta desta)
                found.append((("" if m.problem else m.date or "9999", n), Item(m, sheet.parent, new)))
    return [item for _, item in sorted(found, key=lambda x: x[0])]


@dataclass
class MapState:
    """Um mapa do envio: o plano de agora e o que já foi feito."""

    item: Item
    plan: MapPlan | None = None
    kind: str = ""                           # como ele entrou: o bloco novo continua "novo" depois de gravado
    left: list[Cell] = field(default_factory=list)      # células vazias ainda não gravadas
    filled: int = 0                          # células vazias preenchidas
    replaced: int = 0                        # sobreposições trocadas
    notes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)   # o que não saiu como devia
    refused: str = ""                        # por que a planilha não aceitou a última gravação do vídeo dele
    asked: set[tuple[int, int]] = field(default_factory=set)     # as células do mapa que estão com "?" na planilha
    # os horários das kills: quantos entraram, quantos saíram "?", os outros rounds que mudaram, {round: por que espera}, avisos
    # e perguntas
    clock_new: int = 0
    clock_unknown: int = 0
    clock_changed: int = 0
    clock_waits: dict[int, str] = field(default_factory=dict)
    clock_notes: list[str] = field(default_factory=list)
    clock_problem: str = ""                                      # por que os horários deste vídeo não foram agora
    clock_clashes: list[ClockClash] = field(default_factory=list)
    exact: bool = False                      # o bloco já tinha o time, o dia e o mapa deste mapa (a trinca bate)
    # na Homepage, depois de gravar: ``homepage.BANS_SEEN`` ou o aviso de que os bans da outra aba não apareceram ("" = nada a dizer)
    dados_bans: str = ""

    @property
    def label(self) -> str:
        return self.plan.label if self.plan else self.item.out.map

    @property
    def outside(self) -> bool:
        """O mapa não vai para a planilha (sem nome, sem data...): o motivo está nas ``notes``."""
        return self.plan is not None and self.plan.rows is None

    @property
    def waiting(self) -> str:
        """Por que o mapa espera a confirmação dele ("" se não espera)."""
        return self.plan.confirm if self.plan is not None and not self.outside else ""

    @property
    def fresh(self) -> str:
        """O texto da 2ª saída da pergunta ("Não é: é scrim nova, usar espaço novo"); "" se ela só tem o sim."""
        if not self.waiting or self.choice:
            return ""
        return getattr(self.plan, "fresh", "") or (NEW_SPACE if self.plan.kind == "novo" and "scrim nova" in self.waiting else "")

    @property
    def only_fresh(self) -> bool:
        """A pergunta só tem a saída do espaço novo (nada na planilha bate com o mapa, ou mais de um bloco pode ser): o sim
        dele é "é scrim nova"."""
        return bool(self.fresh) and self.plan.kind == "novo"

    @property
    def to_check(self) -> int:
        """Quantos rounds esperam que ele confira no vídeo: os com "?" na planilha e os em que o programa não mexeu."""
        return len({row for row, _ in self.asked} | (self.plan.check if self.plan is not None else set()))

    @property
    def choice(self) -> bool:
        """O mapa não tem dúvida nenhuma: só espera ele escolher."""
        return self.waiting == CHOOSE

    @property
    def clashes(self) -> list[Clash]:
        """O que já estava preenchido com outra coisa (de mapa sem confirmação, ainda não é hora de perguntar)."""
        if self.plan is None or self.outside or self.waiting:
            return []
        return [*self.plan.clashes, *self.clock_clashes]


@dataclass
class _Batch:
    """Uma gravação: as células de um vídeo."""

    video: object
    cells: list[tuple[int, Cell]]            # (posição do mapa, célula)
    clashes: list[tuple[int, Clash]] = field(default_factory=list)       # as sobreposições que ela resolve
    same: list[Cell] = field(default_factory=list)       # o que elas mostravam e não muda: tem que continuar igual
    wrote: set[tuple[int, int]] = field(default_factory=set)     # o que entrou, se o Google a cortou no meio
    in_file: bool = False                    # já está no enviado_oficial.csv como "sem resposta"


@dataclass
class _ClockBatch:
    """Uma gravação na aba dos horários: os rounds novos (com a linha em que cada um entra embaixo) e os que mudam."""

    new: list[tuple[int, Want]] = field(default_factory=list)
    swaps: list[Swap] = field(default_factory=list)
    in_file: bool = False                    # já está no enviado_relogio.csv como "sem resposta"

    @property
    def rounds(self) -> list[tuple[Want, list, tuple, bool]]:
        """(o round, as linhas como ficam, as de antes, ele mandou trocar?) de cada um."""
        return [(w, w.rows, (), False) for _, w in self.new] + [(x.want, x.after, x.before, x.asked) for x in self.swaps]

    @property
    def names(self) -> set[tuple[int, ...]]:
        """Os rounds que só ganham nomes: a pergunta deles continua."""
        return {x.want.key for x in self.swaps if x.names}

    @property
    def links(self) -> set[tuple[int, ...]]:
        """Os rounds em que só o "?" de texto da Bomb passa a ser a fórmula: nada muda à vista."""
        return {x.want.key for x in self.swaps if x.link}

    @property
    def blocks(self) -> list[tuple[int, list[list]]]:
        """As linhas novas como o ``write_clock`` as quer: (a linha de cima, as linhas), um bloco para cada lugar."""
        out: dict[int, list[list]] = {}
        for below, want in self.new:
            out.setdefault(below, []).extend(list(row) for row in want.rows)
        return list(out.items())


class Sending:
    """Um envio: os mapas, o que já foi gravado e o que falta perguntar. Uma operação de cada vez
    (``send``, ``confirm``, ``replace``, ``retry``); entre elas, os mapas (``maps``) podem ser lidos pela janela.

    ``error``: por que a última operação parou ("" se foi até o fim), pronto para mostrar, e ``code``, o
    código dele (``OficialError.code``). ``changed``: o que ele marcou e não foi trocado, porque a planilha
    já não era a que ele viu. ``warnings``: avisos do envio todo. ``no_picks``: por que os personagens não foram (o resto
    vai do mesmo jeito), "" se foram ou se o programa não tem nenhum. ``no_clock``: o mesmo, dos horários das kills;
    ``no_link``: por que a Bomb com "?" deles não acompanha a da "Dados das Taticas"; ``clock_left``: tentar de novo
    resolve. ``tab``: a aba (``client`` tem que ser o dela).
    ``only``: só o mapa desta posição de ``items``; os outros são do mesmo vídeo e só ajudam a achar o lugar dele.
    ``choose``: nada é gravado antes de ele escolher os mapas (``confirm``).
    ``dados``: só na Homepage, a função que lê a "Dados das Taticas" (o ``read`` de um cliente dela); None = sem essa ajuda."""

    def __init__(self, client, items, *, tab: Tab = DADOS, only: int | None = None, choose: bool = False, say=None,
                 stop: threading.Event | None = None, now=dt.datetime.now, pause: float = PAUSE_S, dados=None):
        self.client = client
        self.tab = tab
        self.dados = dados if tab.homepage else None
        items = self._items = list(items)        # todos, também os que só ajudam a achar o lugar
        self.maps = [MapState(item) for n, item in enumerate(items) if only in (None, n)]
        # os mapas do plano, na ordem do vídeo: (posição em ``maps``, ou None se é só para ajudar; o mapa)
        self._outs = [(n if only is None else 0 if n == only else None, item.out) for n, item in enumerate(items)]
        self.error = ""
        self.code = ""
        self.changed: list[tuple[int, Clash]] = []
        self.warnings: list[str] = []
        self.no_picks = ""
        self.no_clock = ""
        self.no_link = ""
        self.clock_left = False
        self.trace = ""                      # o erro do programa nos horários, só para o registro
        self._say = say or (lambda text: None)
        self._stop = stop or threading.Event()
        self._now = now
        self._pause = pause
        self._yes: dict[int, str] = {}       # mapa confirmado -> a dúvida que ele leu
        self._new: set[int] = set()          # os confirmados agora, ainda não conferidos com a planilha
        self._shown: dict[int, tuple] = {}   # mapa confirmado -> (as linhas que a janela mostrava no sim, já eram da planilha?)
        self._only: set[int] | None = None   # os que esta operação preenche (None = todos)
        # mapa que esperava e ele não marcou -> a dúvida que ele leu
        self._hold: dict[int, str] = dict.fromkeys(range(len(self.maps)), CHOOSE) if choose else {}
        self._said: set[int] = set()         # os mapas em que ele escolheu a 2ª saída: é scrim nova, espaço (ou linha) novo
        self._dados_seen = False             # a "Dados das Taticas" já foi lida nesta operação (para a Homepage)?
        self._dados_now: homepage.Dados | None = None
        self._doubtful: list[_Batch] = []    # gravações de que não veio resposta
        self._recorded = 0                   # células que com certeza foram gravadas
        self._todo: list[tuple[int, Clash]] = []         # sobreposições marcadas ainda não trocadas
        self._refused: set = set()           # vídeos que a planilha não aceitou nesta operação
        self._marks = True                   # a planilha aceita o "?" nas células em dúvida?
        self._bare: dict[object, str] = {}   # vídeo que ela recusou com um "?", agora sem ele -> o que ela disse
        # a planilha não aceitou um personagem (``_fewer_picks``): "?" = eles vão sem o "?"; "todos" = nenhum vai
        self._picks_out = ""
        self._trial: tuple | None = None     # (o vídeo que vai sem os personagens para ver se eram eles, o que valia antes)
        self._again: set = set()             # vídeos que a planilha recusou sem dizer a célula, e que já foram de novo iguais
        self._missing: set[str] = set()      # as colunas dos personagens que faltavam na última leitura
        self._arrived: set[str] = set()      # as que faltavam e agora há (ele colou o código novo no meio do envio)
        self._sheet = None                   # a planilha como está agora: a última leitura e o que foi gravado depois
        self._unsaved: dict[tuple[int, int], object] = {}     # o que o plano já conta e não foi gravado -> o que há lá
        self._fresh = False                  # a "Dados das Taticas" foi lida nesta operação?
        self._clock_mine: dict[tuple[int, int], list] = {}    # (mapa, round) -> as linhas dele na aba dos horários, certas
        self._clock_named: set[tuple[int, int]] = set()        # ... em que só os nomes mudaram: a troca de depois não conta de novo
        self._clock_follow: set[tuple[int, int]] = set()      # (linha do bloco, round) em que ele mandou trocar algo agora
        self._clock_doubtful: list[_ClockBatch] = []          # gravações dos horários de que não veio resposta
        self._clock_refused: set = set()                      # os vídeos cujos horários a planilha não aceitou agora
        self._clock_last: set = set()                         # ... e os de antes: de novo, eles vão por último
        self._clock_blank: int | None = None                  # as linhas em branco no meio da aba, na primeira leitura
        self._clock_lost = False                              # houve gravação dos horários sem resposta?
        self._clock_todo: list[tuple[int, ClockClash]] = []   # as perguntas dos horários que ele marcou

    # ---------------------------------------------------------------- o que ele pode mandar fazer

    def send(self) -> None:
        """Lê a planilha e preenche as células vazias dos mapas sem dúvida. Repetir não estraga nada: só o que
        ainda está vazio é preenchido."""
        self._only = None
        self._run(self._fill)

    def _fill(self, new=()) -> None:
        for s in self.maps:
            s.dados_bans = ""
        self._new_scrim(new)
        before = self._recorded
        self._read()
        self._loop(self._next_fills)
        if self.tab.homepage:
            self._see_bans(self._recorded > before)

    def confirm(self, positions, fresh=()) -> None:
        """Ele disse sim para estes mapas (posições em ``maps``): preenche as células vazias deles, e o que tinha ficado
        por gravar dos sem dúvida (na Homepage, as linhas novas têm que entrar em ordem). O que ele apagou da planilha
        depois de gravado não volta. Se a dúvida já não é a que ele leu (a planilha mudou), o mapa volta a esperar. O que
        ele não marcou continua esperando.

        ``fresh``: os mapas em que ele escolheu a 2ª saída da pergunta (``MapState.fresh``): não é o bloco que o programa
        achou, é scrim nova e o mapa vai para um espaço novo (na Homepage: não é a linha começada, vai para uma nova)."""
        if any(self.maps[i].waiting for i in (*positions, *fresh)):
            self.retry(positions, fresh)

    def retry(self, positions=(), fresh=()) -> None:
        """De novo depois de uma falha: o que ficou por gravar e os mapas marcados AGORA (``positions``, e ``fresh`` como em
        ``confirm``). O que ele desmarcou não vai, mesmo que já tivesse dito sim, e o que ele apagou da planilha não volta."""
        if all(s.plan is None for s in self.maps):           # (nem a primeira leitura deu certo)
            self.send()
            return
        new = {i for i in fresh if self.maps[i].fresh}
        chosen = {i for i in positions if self.maps[i].waiting} - new
        new |= {i for i in chosen if self.maps[i].only_fresh}        # (a pergunta só tinha essa saída)
        self._yes.update({i: self.maps[i].waiting for i in chosen})
        self._shown.update({i: (self.maps[i].plan.rows, self._in_sheet(self.maps[i].plan.rows, self._sheet)) for i in chosen})
        self._new = set(chosen)
        self._only = chosen | new | {i for i, s in enumerate(self.maps) if s.outside or s.left and not s.waiting}
        # (e o outro vídeo da mesma partida: se a planilha recusar o primeiro, é ele que preenche)
        rows = {self.maps[i].plan.rows for i in self._only} - {None}
        self._only |= {i for i, s in enumerate(self.maps) if s.plan is not None and s.plan.rows in rows}
        for i in chosen | new:
            self._hold.pop(i, None)
        for i in self.waiting:
            if i not in chosen:                  # (o "não é este bloco" também tira o sim de antes)
                self._yes.pop(i, None)
                if i not in new:
                    self._hold.setdefault(i, self.maps[i].waiting)
        self._run(lambda: self._fill(new))

    def _new_scrim(self, positions) -> None:
        """Ele respondeu "é scrim nova" nestes mapas. Na "Dados das Taticas" a resposta vale como a caixinha da fila: a
        marca vai para a pasta do vídeo, e os mapas dele passam a ir como os de vídeo marcado (a Homepage vai junto)."""
        self._said |= set(positions)
        if self.tab.homepage:
            return
        for video in {self._video(i) for i in positions}:
            folder = next(s.item.folder for i, s in enumerate(self.maps) if self._video(i) == video)
            try:
                if folder is not None:
                    scrim_nova.gravar(folder, True)
            except OSError:
                self._warn(f"não consegui gravar a marca de scrim nova na pasta {Path(folder).name} (a pasta mudou de lugar?)")
            self._items = [replace(x, new_scrim=True) if (x.folder or x.out.video) == video else x for x in self._items]
            for i, s in enumerate(self.maps):
                if self._video(i) == video:
                    s.item = replace(s.item, new_scrim=True)

    def chained(self) -> list[Item]:
        """Os mapas que vão em seguida para a Homepage: os dos vídeos marcados como scrim nova em que a "Dados das Taticas"
        ficou pronta (sem erro, sem mapa do vídeo esperando a resposta dele, sem nada recusado nem por gravar). Ela vai
        primeiro porque o time da linha da Homepage tem que ser o do bloco dela."""
        if self.tab.homepage or self.error:
            return []
        videos: dict[object, list[MapState]] = {}
        for i, s in enumerate(self.maps):
            videos.setdefault(self._video(i), []).append(s)
        return [s.item for maps in videos.values()
                if all(s.item.new_scrim and s.plan is not None and not (s.waiting or s.refused or s.left) for s in maps)
                for s in maps if not s.outside]

    def replace(self, chosen) -> None:
        """Troca as sobreposições que ele marcou: pares (posição do mapa, ``Clash`` de ``clashes``)."""
        marked = [(i, x) for i, x in dict.fromkeys(chosen) if x in self.maps[i].clashes]
        self._clock_todo = [(i, x) for i, x in marked if isinstance(x, ClockClash)]
        self._todo = [t for t in marked if t not in self._clock_todo]
        self._run(lambda: self._loop(self._next_clashes))
        self._todo, self._clock_todo = [], []

    # ---------------------------------------------------------------- contas para a janela

    @property
    def filled(self) -> int:
        return sum(s.filled for s in self.maps)

    @property
    def replaced(self) -> int:
        return sum(s.replaced for s in self.maps)

    @property
    def left(self) -> int:
        """Células vazias que ficaram por gravar (o envio parou no meio)."""
        return sum(len(s.left) for s in self.maps if not s.waiting)

    @property
    def notices(self) -> list[str]:
        """O que não foi do envio todo: os personagens e os horários das kills (um aviso só, se é o código antigo no Google)."""
        if (self.no_picks, self.no_clock) == (UPDATE_PICKS, UPDATE_CLOCK):
            return [UPDATE_PICKS_AND_CLOCK]
        n = len({self._video(i) for i, s in enumerate(self.maps) if s.clock_problem})
        refused = n and (f"{f'{n} vídeos ficaram' if n > 1 else '1 vídeo ficou'} sem os horários das kills, porque a planilha não "
                         f"os aceitou: o motivo está embaixo {'de cada um' if n > 1 else 'dele'}")
        return [text for text in (self.no_picks, self.no_clock, refused, self.no_link) if text]

    @property
    def waiting(self) -> list[int]:
        return [i for i, s in enumerate(self.maps) if s.waiting]

    @property
    def clashes(self) -> list[tuple[int, Clash]]:
        return [(i, x) for i, s in enumerate(self.maps) for x in s.clashes]

    # ---------------------------------------------------------------- por dentro

    def _run(self, work) -> None:
        self.error = self.code = ""
        self.warnings, self.changed = [], []
        self._refused, self._again, self._arrived = set(), set(), set()
        self._fresh, self._clock_follow, self.no_clock, self.no_link, self.clock_left = False, set(), "", "", False
        self._dados_seen = False
        self._end_trial()                        # (a de antes parou no meio: ainda não se sabe se eram os personagens)
        for s in self.maps:
            s.refused = ""
        try:
            work()
            for video in list(self._bare):       # (sem o "?" não sobrou nada dele para gravar)
                self._no_marks(video)
        except (OficialError, SheetProblem) as exc:
            self.error, self.code = str(exc), getattr(exc, "code", "planilha")
        finally:
            self._note_doubtful()
        if not self.tab.homepage and not self.error:
            self._send_clock()

    def _read(self) -> None:
        """Lê a planilha, vê o que das gravações sem resposta está nela e planeja tudo de novo."""
        self._check_stop()
        self._say("Lendo a planilha...")
        dados = self._dados_tab() if self.tab.homepage else None
        sheet = self._sheet = self.tab.read(self._reply())
        if self.tab.homepage:
            sheet.dados = dados
        self._settle(sheet)
        self._fresh = True
        if not self.tab.homepage:
            sheet.ours = frozenset().union(*(b.wrote for b in self._doubtful if not b.clashes))
        self._say("Comparando com o que o programa leu...")
        if self._yes:
            self._check_yes(sheet)
        self._free = sheet.next_row              # a primeira linha livre
        if not self.tab.homepage:
            missing = oficial.PICKS.keys() - sheet.columns.keys()
            self._arrived |= self._missing - missing
            self._missing = missing
        plans = self._plans(sheet, self._yes)
        if self._only is not None:               # o que já foi gravado e ele apagou: não volta nem guarda o lugar
            gone = [i for i, p in plans.items() if p.kind == "novo" and p.fills and not p.confirm and i not in self._only]
            if gone:
                self._hold.update(dict.fromkeys(gone, GONE))
                plans = self._plans(sheet, self._yes)
        for i, p in plans.items():
            s = self.maps[i]
            touched = bool(s.filled or s.replaced)
            s.notes = list(dict.fromkeys(s.notes + p.notes)) if touched else list(p.notes)
            s.kind = s.kind if touched else p.kind
            s.exact = s.exact if touched else not self.tab.homepage and _exact(sheet, p)
            if p.rows and not self.tab.homepage:
                s.asked = {(row, col) for row in range(p.rows[0], p.rows[1] + 1) for name, col in sheet.columns.items()
                           if name.startswith(("result", "bomb", "kills:", "obj:", "pick:")) and sheet.cell(row, col) == UNSURE}
            s.plan, s.left = p, [c for c in p.fills if self._only is None or i in self._only or p.confirm or self._late(c)]
        self._unsaved = {}
        self._count_on(s.plan for s in self.maps if s.plan is not None)
        if not self.tab.homepage:
            self._note_picks(sheet)

    def _late(self, c: Cell) -> bool:
        """É um personagem que não foi porque a coluna dele não dava para usar, e agora dá? Vai junto, também nos mapas que
        já tinham sido enviados: a janela não pode dar por enviado o que ficou para trás."""
        return c.pick in self._arrived

    @property
    def tab_name(self) -> str:
        """O nome da aba que recebe o envio, como está na planilha."""
        return getattr(self._sheet, "tab", oficial.TAB)

    @property
    def has_picks(self) -> bool:
        """O programa procurou os personagens em algum mapa deste envio? (a pasta de uma versão antiga não os tem)"""
        return any(oficial.reads_picks(s.item.out.rounds) for s in self.maps if not s.outside)

    def _note_picks(self, sheet) -> None:
        """Os personagens (e os "?" deles) que o programa tem e que não podem ir: o resto vai, e a janela diz por quê."""
        if self._picks_out or not self.has_picks:
            return
        missing = ", ".join(sheet.missing_picks)
        self.no_picks = ("" if not missing else UPDATE_PICKS if sheet.script < PICKS_SCRIPT else
                         f'os personagens de {missing} não foram: não achei a coluna na aba "{sheet.tab}", ou há duas com '
                         f"o mesmo título")

    def _count_on(self, plans) -> None:
        """Os planos contam uns com o que os outros preenchem: guarda o que a planilha tem nessas células até a gravação."""
        for p in plans:
            for c in p.fills:
                self._unsaved.setdefault((c.row, c.col), c.before)

    def _check_yes(self, sheet) -> None:
        """O sim vale para a dúvida que ele leu: se agora é outra, pergunta de novo (e o mapa volta a esperar)."""
        before = dict(self._yes)
        self._drop_yes(sheet)
        self._hold.update({i: why for i, why in before.items() if i not in self._yes})

    def _drop_yes(self, sheet) -> None:
        done = {i for i in self._yes if self.maps[i].filled or self.maps[i].replaced}
        # (os que ainda não foram gravados esperam aqui como esperavam na janela: o plano é o mesmo que ele viu)
        fresh = self._plans(sheet, done, {i: why for i, why in self._yes.items() if i not in done})
        seen = self._plans(sheet, self._yes.keys() - self._new, {i: self._yes[i] for i in self._new & self._yes.keys()})
        self._yes = {i: why for i, why in self._yes.items() if i in done or i not in fresh
                     or was_read(fresh[i].confirm, why) or i in self._new and was_read(seen[i].confirm, why)}
        self._new = set()
        while True:                              # (um sim muda o lugar dos outros: nenhum vale por uma pergunta não lida)
            plans = self._plans(sheet, self._yes)
            other = {i for i, why in self._yes.items() if i in plans and i not in done
                     and (not was_read(plans[i].agreed, why) or self._elsewhere(i, plans[i], sheet))}
            if not other:
                return
            self._yes = {i: why for i, why in self._yes.items() if i not in other}

    def _elsewhere(self, i: int, p: MapPlan, sheet) -> bool:
        """O sim foi dado com a janela mostrando um lugar. O plano de agora põe o mapa em outras linhas, e as de antes ou as
        de agora já são da planilha? Então o sim não vale, mesmo com a pergunta igual à que ele leu (outra resposta do mesmo
        envio pode ter mudado o lugar): o mapa volta a esperar. Só o lugar novo pode mudar de linha (a planilha cresceu, ou
        outro mapa deste envio foi na frente)."""
        if i not in self._shown or p.rows is None:
            return False
        rows, his = self._shown[i]
        return p.rows != rows and (his or self._in_sheet(p.rows, sheet))

    @staticmethod
    def _in_sheet(rows, sheet) -> bool:
        """As linhas já têm alguma coisa na planilha (não são o lugar novo, depois de tudo)?"""
        return rows is not None and sheet is not None and rows[0] < sheet.next_row

    def _plans(self, sheet, yes, held=()) -> dict[int, MapPlan]:
        """O plano de cada mapa (posição -> plano); ``yes``: os que ele confirmou, ``held``: mais alguns que esperam. Os
        dos vídeos que a planilha não aceitou agora ficam de fora, com o plano de antes: guardar o lugar deles deixaria um
        bloco vazio no meio."""
        outs = [(i, out, item.new_scrim) for (i, out), item in zip(self._outs, self._items)
                if i is None or self._video(i) not in self._refused]
        at = {i: n for n, (i, _, _) in enumerate(outs) if i is not None}
        if self._picks_out == "todos":
            sheet = sheet.without_picks()
        plans = self.tab.plan(sheet, [out for _, out, _ in outs], {at[i] for i in yes if i in at},
                              {at[i]: why for i, why in {**self._hold, **dict(held)}.items() if i in at},
                              [n for n, (i, _, _) in enumerate(outs) if i is None],
                              marked=[n for n, (_, _, new) in enumerate(outs) if new],
                              fresh=[at[i] for i in self._said if i in at])
        plans = dict(zip(at, plans))
        for i, p in plans.items():
            bare = not self._marks or self._video(i) in self._bare
            if bare or self._picks_out == UNSURE:            # (o "?" recusado: a célula fica como está)
                p.fills = _without_marks(p.fills, sheet, only_picks=not bare)
                p.clashes = [replace(x, cells=tuple(cells)) for x in p.clashes
                             if (cells := _without_marks(x.cells, sheet, only_picks=not bare))]
                p.notes = _marks_refused(p.notes, only_picks=not bare)
        return plans

    def _dados_tab(self, again: bool = False) -> homepage.Dados | None:
        """A "Dados das Taticas" como a Homepage a usa, lida uma vez por operação (``again``: outra vez, depois de gravar).
        None se não há como ler ou se a leitura falhou: é uma ajuda, e o envio não para por ela."""
        if self.dados is not None and (again or not self._dados_seen):
            self._dados_seen = True
            try:
                self._dados_now = homepage.Dados.from_reply(self._reply(self.dados))
            except OficialError:
                self._dados_now = None
        return self._dados_now if self.dados is not None else None

    def _see_bans(self, wrote: bool) -> None:
        """Depois de gravar na Homepage: os bans da "Dados das Taticas" são fórmulas que puxam os da linha pelo time, pelo
        dia e pelo mapa. Se não apareceram nos rounds com lado, o mapa ganha um aviso com os dois textos; não é erro (a
        planilha pode demorar a refazer as contas). ``wrote``: algo foi gravado agora, e a outra aba é lida de novo (só se
        alguma linha tem ban para puxar)."""
        home, lines = self._sheet, []
        for s in self.maps:
            if s.plan is None or s.outside or s.waiting or s.refused or s.left:
                continue
            row = s.plan.rows[0]
            team, day, name = _text(home.get(row, "team")), _day(home.get(row, "day")), _text(home.get(row, "map"))
            if day and name and any(_has(home.get(row, ban)) for ban in homepage.BANS):
                lines.append((s, team, day, name))
        dados = self._dados_tab(again=wrote) if lines else None
        for s, team, day, name in lines if dados is not None else ():
            found = dados.bans(day, canonical_map(name), team)
            if found is not None:
                s.dados_bans = homepage.BANS_SEEN if found[0] else homepage.bans_missing(team, day, name, found[1])

    def _reply(self, read=None) -> dict:
        """A leitura (``read``: a da aba dos horários). "ocupado" é outra gravação que não terminou (talvez a daqui, de que a
        resposta se perdeu): espera e pede de novo."""
        for left in reversed(range(TRIES)):
            try:
                return (read or self.client.read)()
            except OficialError as exc:
                if exc.code != "ocupado" or not left:
                    raise
            self._stop.wait(self._pause)
            self._check_stop()

    def _loop(self, next_batch) -> None:
        """Grava uma leva depois da outra. Se a planilha mudou, ou se a resposta não veio, lê de novo e segue
        com o que ainda falta."""
        fails = 0
        while (batch := next_batch()) is not None:
            self._check_stop()
            problem = None
            try:
                self.client.write(titles([*(c for _, c in batch.cells), *batch.same]),
                                  [(c.row, c.col, c.before, c.after) for _, c in batch.cells],
                                  [(c.row, c.col, c.before) for c in batch.same])
            except OficialError as exc:
                problem = exc
            if problem is None:
                self._written(batch)
                fails = 0
                continue
            if problem.unsure:
                self._doubtful.append(batch)
            elif problem.code == "valor" or problem.undone:
                if not (self._once_more(batch, problem) or self._fewer_picks(batch, problem)
                        or self._without_marks(batch, problem) or self._try_without_picks(batch, problem)):
                    self._refuse(batch, str(problem))
                fails = -1                   # (não conta contra os outros vídeos)
            elif problem.code not in READ_AGAIN:
                raise problem
            fails += 1
            if fails >= TRIES:
                if problem.code == "mudou":
                    raise OficialError("mudou", "a planilha está mudando enquanto o programa envia (alguém está "
                                                "editando?): espere um pouco e envie de novo. O script do Google "
                                                f"disse: {problem}")
                raise problem
            if problem.unsure or problem.code == "ocupado":
                self._stop.wait(self._pause)
            before = self._recorded
            self._read()
            self._todo = self._find_again(self._todo)
            if self._recorded > before:
                fails = 0                    # a gravação sem resposta tinha sido feita

    def _once_more(self, batch: _Batch, problem: OficialError) -> bool:
        """A gravação falhou sem dizer em qual célula, e tudo voltou como estava: pode ter sido só um tropeço do Google. O
        mesmo pedido vai mais uma vez, antes de culpar o "?", os personagens ou o vídeo."""
        if not problem.undone or problem.changed or batch.video in self._again:
            return False
        self._again.add(batch.video)
        self._stop.wait(self._pause)
        return True

    def _fewer_picks(self, batch: _Batch, problem: OficialError) -> bool:
        """A planilha só não aceitou o personagem de alguém (uma lista na coluna, sem o "?" ou sem a sigla): ele não pode
        segurar o resto. Os personagens vão sem o "?" e, se nem assim, não vão."""
        picks = {(c.row, c.col): c.after for _, c in batch.cells if c.pick}
        cited = {(row, col) for row, col, _ in problem.changed}
        if not cited or not cited <= picks.keys():
            return False
        marks = not self._picks_out and all(picks[at] == UNSURE for at in cited)
        self._picks_out = UNSURE if marks else "todos"
        what = 'o "?" dos personagens não foi' if marks else "os personagens não foram"
        self.no_picks = f"{what}, porque a planilha não aceitou ({problem})"
        return True

    def _try_without_picks(self, batch: _Batch, problem: OficialError) -> bool:
        """A planilha recusou sem dizer a célula, e o "?" não era (a mensagem do Google para uma coluna protegida é assim): o
        vídeo vai sem os personagens. Se nem assim, não eram eles, e tudo volta ao que era (``_refuse``)."""
        if problem.changed or self._picks_out == "todos" or not any(c.pick for _, c in batch.cells):
            return False
        self._trial = batch.video, self._picks_out, self.no_picks
        self._bare.pop(batch.video, None)
        self._picks_out = "todos"
        self.no_picks = f"os personagens não foram, porque a planilha não aceitou ({problem})"
        return True

    def _end_trial(self, video=None) -> None:
        """Não se provou que eram os personagens: eles voltam a ir. ``video``: só se a tentativa era a dele."""
        if self._trial and video in (None, self._trial[0]):
            _, self._picks_out, self.no_picks = self._trial
            self._trial = None

    def _without_marks(self, batch: _Batch, problem: OficialError) -> bool:
        """A planilha não aceitou a gravação e havia um "?" nela (uma caixinha que só aceita sim ou não): o "?" não pode
        segurar o resto, e o vídeo vai de novo sem ele. Aceito assim, o "?" não vai mais em nenhum (``_marks``)."""
        marks = {(c.row, c.col) for _, c in batch.cells if c.after == UNSURE}
        cited = {(row, col) for row, col, _ in problem.changed}
        if not marks or batch.video in self._bare or cited and not cited & marks:
            return False
        self._bare[batch.video] = str(problem)
        return True

    def _no_marks(self, video) -> None:
        """Se a planilha só aceitou o vídeo sem o "?", ele não vai mais em nenhum, e a janela diz."""
        if why := self._bare.pop(video, ""):
            self._marks = False
            self._warn(f'a planilha não aceitou o "?" nas células em dúvida, e elas ficaram vazias ({why})')
            for s in self.maps:
                if any(c.after == UNSURE for c in s.left):
                    s.notes = _marks_refused(s.notes)
                s.left = _without_marks(s.left, self._sheet)

    def _refuse(self, batch: _Batch, why: str) -> None:
        """A planilha não aceita uma célula deste vídeo, e nada dele foi gravado: ler de novo não resolve, e ele
        não pode segurar os outros. Fica de fora até ele mandar de novo."""
        self._refused.add(batch.video)
        self._bare.pop(batch.video, None)        # (o "?" não era o motivo, nem os personagens)
        self._end_trial(batch.video)
        for i in {i for i, _ in batch.cells}:
            self.maps[i].refused = why
        self._todo = [t for t in self._todo if self._video(t[0]) != batch.video]

    def _check_stop(self) -> None:
        if self._stop.is_set():
            raise SheetProblem("o envio parou no meio: o programa foi fechado")

    def _video(self, i: int):
        item = self.maps[i].item
        return item.folder or item.out.video

    def _next_fills(self) -> _Batch | None:
        """As células vazias do próximo vídeo, na ordem das linhas da planilha: se o envio parar no meio, não
        fica um bloco em branco entre dois preenchidos. Na Homepage a ordem é a das linhas novas: o script só aceita a
        primeira livre, e o mesmo vídeo pode ter um mapa numa linha lá de cima."""
        videos: dict[object, list[tuple[int, Cell]]] = {}
        for i, s in enumerate(self.maps):
            if s.left and not s.waiting and self._video(i) not in self._refused:   # (os recusados ficam com o que falta)
                videos.setdefault(self._video(i), []).extend((i, c) for c in s.left)
        if not videos:
            return None
        videos = self._new_lines_first(videos) if self.tab.homepage else self._in_turn(videos)
        video = min(videos, key=lambda v: self._place(videos[v]))
        more = f" (e mais {len(videos) - 1} vídeo(s))" if len(videos) > 1 else ""
        self._say(f"Gravando na planilha: {self.maps[videos[video][0][0]].label}{more}...")
        return _Batch(video, videos[video])

    def _in_turn(self, videos: dict) -> dict:
        """O que cada vídeo já pode gravar na planilha por round. Dois vídeos da mesma partida: a célula em que um põe "?" e
        que o outro sabe só pode ir depois do "?", e o segundo pode ter uma célula mais em cima. Vai antes quem não espera por
        ninguém; se todos esperam (dois mapas, cada um com um vídeo na frente), vai a parte que já pode."""
        now = {v: [(i, c) for i, c in cells if _same_value(self._sheet.cell(c.row, c.col), c.before)]
               for v, cells in videos.items()}
        whole = {v: cells for v, cells in videos.items() if len(now[v]) == len(cells)}
        return whole or {v: cells for v, cells in now.items() if cells} or videos

    def _new_lines_first(self, videos: dict) -> dict:
        """O que cada vídeo já pode gravar na Homepage. O script só aceita linha nova na primeira livre, seguida, e com
        a data: a linha que outro vídeo deste envio ainda vai criar (a mesma partida em grade e em tela única) espera por
        ele. As linhas novas vão antes das que já existem."""
        now = {}
        for video, cells in videos.items():
            own = {c.row for i, c in cells if self.maps[i].plan.kind == "novo"}
            end = self._free
            while end in own:
                end += 1
            now[video] = [(i, c) for i, c in cells if c.row < end]
        ready = {v: cells for v, cells in now.items() if any(c.row >= self._free for _, c in cells)}
        return ready or {v: cells for v, cells in now.items() if cells} or videos

    def _place(self, cells) -> int:
        return min(c.row for _, c in cells)

    def _next_clashes(self) -> _Batch | None:
        """As sobreposições marcadas do próximo vídeo. Duas marcadas que querem coisas diferentes na mesma célula
        (dois vídeos da mesma partida): vale a primeira, e a outra volta para ele. A pergunta dos personagens de um mapa de
        cima não muda qual vídeo vai antes: ela não pode mudar o que fica nas outras colunas."""
        if not self._todo:
            return None
        video = self._video(next((i for i, x in self._todo if x.what != "Personagens"), self._todo[0][0]))
        cells: dict[tuple[int, int], tuple[int, Cell]] = {}
        wanted: dict[tuple[int, int], object] = {}       # (com as kills que já estão certas: o round é um só)
        clashes, rest, same = [], [], []
        for i, x in self._todo:
            if self._video(i) != video:
                rest.append((i, x))
            elif any((c.row, c.col) in wanted and not _same_value(wanted[c.row, c.col], c.after)
                     for c in (*x.cells, *x.same)):
                self.changed.append((i, x))
            else:
                wanted |= {(c.row, c.col): c.after for c in (*x.cells, *x.same)}
                # (o 0 que ainda não foi gravado: a célula continua vazia)
                now, alike = ([replace(c, before=self._unsaved.get((c.row, c.col), c.before)) for c in group]
                              for group in (x.cells, x.same))
                for c in now:
                    cells.setdefault((c.row, c.col), (i, c))
                same += alike
                clashes.append((i, x))
        self._todo = clashes + rest
        self._say(f"Trocando na planilha: {self.maps[clashes[0][0]].label}...")
        return _Batch(video, list(cells.values()), clashes, same)

    # ---------------------------------------------------------------- depois de gravar

    def _written(self, batch: _Batch) -> None:
        """A leva foi gravada: conta, tira do que falta e anota no arquivo da pasta."""
        if notice := getattr(self.client, "notice", ""):
            shape = _numberless(notice)          # (o mesmo aviso, com a linha de agora)
            self.warnings = [w for w in self.warnings if _numberless(w) != shape] + [notice]
        odd = {(row, col): value for row, col, value in self.client.unverified}
        for i, c in batch.cells:
            if (c.row, c.col) in odd:
                self.maps[i].warnings.append(f"a célula da linha {c.row}, coluna {c.column}, ficou com "
                                             f'"{odd[c.row, c.col]}" em vez de "{c.after}": confira na planilha')
        self._sheet = self._sheet.apply(replace(c, before=self._sheet.cell(c.row, c.col), after=odd.get((c.row, c.col), c.after))
                                        for _, c in batch.cells)
        self._count(batch, lambda c: f'a planilha ficou com "{odd[c.row, c.col]}"' if (c.row, c.col) in odd
                    else WRITTEN)
        self._no_marks(batch.video)
        self._again.discard(batch.video)
        if self._trial and self._trial[0] == batch.video:
            self._trial = None                   # (eram os personagens)
        done = {(c.row, c.col) for _, c in batch.cells}
        for old in self._doubtful:                       # era a mesma gravação, agora com resposta
            old.cells = [(i, c) for i, c in old.cells if (c.row, c.col) not in done]
        self._doubtful = [old for old in self._doubtful if old.cells]

    def _count(self, batch: _Batch, status) -> None:
        self._recorded += len(batch.cells)
        self._free = max(self._free, *(c.row + 1 for _, c in batch.cells))
        done = {(c.row, c.col): c for _, c in batch.cells}
        self._unsaved = {at: value for at, value in self._unsaved.items() if at not in done}
        for s in self.maps:
            if s.plan is not None and s.plan.rows and not self.tab.homepage:
                here = {at: c.after for at, c in done.items() if s.plan.rows[0] <= at[0] <= s.plan.rows[1]}
                s.asked = s.asked - here.keys() | {at for at, after in here.items() if after == UNSURE}
        if batch.clashes:
            for i, x in batch.clashes:
                self.maps[i].replaced += 1
                self._clock_follow.add((self.maps[i].plan.rows[0], x.round))
            self._after_replace(batch)
        mine = {i for i, _ in batch.clashes or batch.cells}
        match = {(self.maps[i].plan.rows, self.maps[i].item.out.map) for i in mine}
        for i, s in enumerate(self.maps):        # (o outro vídeo da mesma partida só ainda muda o que contava com estas)
            if s.plan is not None and (s.plan.rows, s.item.out.map) in match:
                rest = [c for c in s.left if (c.row, c.col) not in done
                        or i not in mine and _same_value(done[c.row, c.col].after, c.before)]
                s.filled += len(s.left) - len(rest) if i in mine and not batch.clashes else 0
                s.left = rest
        self._save(batch, status)

    def _after_replace(self, batch: _Batch) -> None:
        """As trocadas saem da lista. A de outro vídeo que mexe nas mesmas células é comparada de novo com o que a planilha
        tem agora: some se queria a mesma coisa, ou mostra o que a troca pôs lá."""
        gone = set(batch.clashes)
        videos = {(c.row, c.col): self.maps[i].item.out.video for i, x in batch.clashes for c in x.cells}
        self._todo = [t for t in self._todo if t not in gone]
        plans = None
        for i, s in enumerate(self.maps):
            if s.plan is None:
                continue
            kept, old = [], [x for x in s.plan.clashes if (i, x) not in gone]
            untouched = {at for x in old if videos.keys().isdisjoint(_places(x)) for at in _places(x)}
            for x in old:
                here = _places(x)
                video = next((videos[at] for at in here if at in videos), None)
                if video is None:
                    kept.append(x)
                    continue
                if plans is None:
                    plans = self._plans(self._sheet, self._yes)
                    self._count_on(plans.values())
                fresh = plans[i].clashes if i in plans and plans[i].rows == s.plan.rows else []
                new = [replace(y, note="; ".join(n for n in (y.note, f'trocado agora pelo vídeo "{video}"') if n))
                       for y in fresh if here & {(c.row, c.col) for c in y.cells} and _places(y).isdisjoint(untouched)]
                untouched.update(at for y in new for at in _places(y))
                if (i, x) in self._todo:
                    self._todo.remove((i, x))
                    self.changed += [(i, y) for y in new]
                kept += new
            s.plan.clashes = kept

    def _find_again(self, todo: list[tuple[int, Clash]]) -> list[tuple[int, Clash]]:
        """Depois de ler de novo: as marcadas que continuam sendo o que ele viu (o mesmo round, a mesma coisa na
        planilha e no programa). As outras voltam para ele olhar."""
        out = []
        halfway = {t for b in self._doubtful for t in b.clashes}
        for i, old in todo:
            s = self.maps[i]
            new = next((x for x in s.clashes if (x.round, x.what, x.sheet, x.program)
                        == (old.round, old.what, old.sheet, old.program)
                        or (i, old) in halfway and _rest_of(old, x)), None)
            # (o que o outro vídeo ainda vai preencher ele não viu na planilha; o 0 de quem não matou não muda nada)
            blank = {(c.row, c.col) for m in self.maps if m is not s for c in m.left if c.after is False or c.after != 0}
            if new is not None and not any((c.row, c.col) in blank for c in new.cells):
                out.append((i, new))
            elif old.what != "Personagens" or self._picks_out != "todos":        # (os que não vão: ``no_picks`` já diz)
                self.changed.append((i, old))
        return out

    # ---------------------------------------------------------------- gravação sem resposta

    def _settle(self, sheet) -> None:
        """Das gravações de que não veio resposta, o que está na planilha agora foi gravado por aqui."""
        kept, found, counted = [], set(), set()
        for batch in reversed(self._doubtful):           # (a mesma célula em duas gravações: conta a última)
            cells = [(i, c) for i, c in batch.cells if (c.row, c.col) not in found]
            here = [(i, c) for i, c in cells if _same_value(sheet.cell(c.row, c.col), c.after)]
            if here:
                places = {(c.row, c.col) for _, c in here}
                found |= places
                batch.wrote |= places
                whole = [t for t in batch.clashes if t not in counted and all((c.row, c.col) in batch.wrote for c in t[1].cells)]
                counted.update(whole)
                self._todo = [t for t in self._todo if t not in whole]
                self._recorded += len(here)
                if not batch.clashes:
                    for i, _ in here:
                        self.maps[i].filled += 1
                for i, x in whole:
                    self.maps[i].replaced += 1
                    self._clock_follow.add((self.maps[i].plan.rows[0], x.round))
                self._save(replace(batch, cells=here), lambda c: WRITTEN)
            batch = replace(batch, cells=[(i, c) for i, c in cells if (c.row, c.col) not in found])
            if batch.cells:
                kept.append(batch)
        self._doubtful = kept[::-1]

    def _note_doubtful(self) -> None:
        """A operação acabou sem saber de alguma gravação: fica escrito no arquivo e na janela."""
        for batch in self._doubtful:
            if not batch.in_file:
                batch.in_file = True
                self._save(batch, lambda c: NO_REPLY)
            self._warn(f"não sei se {len(batch.cells)} célula(s) de {self.maps[batch.cells[0][0]].label} foram "
                       f"gravadas (a resposta do Google não chegou): envie de novo, e o programa confere")

    def _warn(self, text: str) -> None:
        if text not in self.warnings:
            self.warnings.append(text)

    # ---------------------------------------------------------------- os horários das kills

    def _send_clock(self) -> None:
        """A aba dos horários, com a "Dados das Taticas" como ela ficou agora. Nada daqui muda o resultado do resto."""
        self._clock_last |= self._clock_refused
        self.trace, self._clock_refused = "", set()
        for s in self.maps:
            s.clock_problem = ""
        done = self._clock_done()
        try:
            self._clock()
            self.clock_left = bool(self._clock_refused)
        except (OficialError, SheetProblem) as exc:
            code = getattr(exc, "code", "")
            some = "nem todos os horários das kills foram" if self._clock_done() > done else "os horários das kills não foram"
            self.no_clock = UPDATE_CLOCK if code == "versao" else f"{some}: {exc}"
            self.clock_left = code != "versao"
        except Exception as exc:  # noqa: BLE001 - erro do programa: só o tipo e o lugar vão para o registro
            self.no_clock = f"os horários das kills não foram: erro do programa ({type(exc).__name__})"
            self.trace = "".join(traceback.format_tb(exc.__traceback__))
        if self._clock_doubtful:
            rounds = sum(len(b.rounds) for b in self._clock_doubtful)
            self.no_clock = (f"não sei se os horários de {rounds} round(s) foram gravados (a resposta do Google não chegou): "
                             f"envie de novo, e o programa confere")
            for batch in self._clock_doubtful:
                if not batch.in_file:
                    batch.in_file = True
                    self._save_clock(batch, NO_REPLY)

    def _clock_done(self) -> int:
        return sum(s.clock_new + s.clock_changed for s in self.maps)

    def _clock(self) -> None:
        """Lê a aba, grava o que falta e lê de novo a cada gravação (as linhas mudam de lugar), até não faltar nada."""
        swapped = {start for start, _ in self._clock_follow}
        for s in self.maps:
            if s.plan is not None and s.plan.rows and s.plan.rows[0] in swapped:
                s.clock_notes = []                             # (ele trocou as kills: o aviso de antes já não vale)
        sheet = self._sheet
        if not self._fresh and any(r.moments for s in self.maps for r in s.item.out.rounds):
            # (a troca não lê a planilha; outro cliente, para a próxima troca ainda ser conferida com o que ele viu)
            self._say("Lendo a planilha...")
            sheet = self.tab.read(self._reply(copy.copy(self.client).read))
        maps = self._clock_maps(sheet)
        first = oficial_relogio.wanted(sheet, maps)
        self._show_clock(first, asked=False)
        if not first.wants:
            return
        if sheet.script < oficial_relogio.SCRIPT:
            self.no_clock = UPDATE_CLOCK
            return
        if sheet.script < oficial_relogio.LINK_SCRIPT and any(r.bomb == oficial.UNSURE for w in first.wants for r in w.rows):
            self.no_link = UPDATE_LINK                         # (vai tudo, e o "?" como texto)
        fails, alone, again, alike, linked = 0, False, set(), [], set()
        while True:
            self._check_stop()
            self._say("Lendo os horários das kills...")
            tab = oficial_relogio.Tab.from_reply(self._reply(self.client.read_clock))
            self._clock_blank = len(tab.blank) if self._clock_blank is None else self._clock_blank
            plan = oficial_relogio.plan(sheet, maps, tab, self._clock_mine, self._clock_follow)
            # (a fórmula que não pegou voltou a ser "?" de texto: não tenta de novo neste envio)
            plan.swaps = [x for x in plan.swaps if not (x.link and x.want.key in linked)]
            fails = 0 if self._settle_clock(plan) else fails
            self._take_marked(plan)
            self._show_clock(plan)
            self.no_link = UPDATE_LINK if plan.held else self.no_link
            batch, rest = self._clock_batch(plan, alone)
            if not batch.rounds:
                self._say_blank(tab)
                return
            self._say(f"Gravando os horários das kills: {batch.rounds[0][0].label}{rest}...")
            try:
                swaps = [([list(line) for line in x.before], [list(row) for row in x.after]) for x in batch.swaps]
                self.client.write_clock(batch.blocks, swaps, not tab.exists)
            except OficialError as exc:
                here = {self._video(w.at) for w, *_ in batch.rounds}
                fails += 1
                if exc.code == "mexeram":                      # (gravar de novo por cima só atrapalharia: ele volta a aba antes)
                    raise
                if exc.unsure:
                    self._clock_doubtful.append(batch)
                    self._clock_lost = True
                elif exc.undone and not here & again:          # (um tropeço do Google: vai de novo igual, uma vez)
                    again |= here
                elif exc.code == "valor" or exc.undone:
                    fails = 0
                    alone = True                               # (um vídeo não segura os outros)
                    if len(here) == 1:
                        self._clock_refused |= here
                        at, why = batch.rounds[0][0].at, _numberless(str(exc))
                        alike = [*(x for x in alike if x[1] == why), (at, why)]
                        if len(alike) >= TRIES:                # (é a aba, e não o vídeo: são minutos numa pasta grande)
                            for i, _ in alike:
                                self.maps[i].clock_problem = ""
                            raise
                        self.maps[at].clock_problem = f"{oficial_relogio.NONE}{exc}"
                elif exc.code not in READ_AGAIN - {"cabecalho"}:
                    raise
                if fails >= TRIES:
                    raise
                if exc.unsure or exc.undone or exc.code == "ocupado":
                    self._stop.wait(self._pause)
                continue
            fails, alike = 0, []
            linked |= batch.links
            self._clock_written(batch)
            if plan.unsorted and batch.new:
                self._warn(CLOCK_UNSORTED.format(self.tab_name))
            if not rest and not self._clock_lost:
                return                                         # (foi tudo: não precisa ler de novo)

    def _say_blank(self, tab) -> None:
        """O Google pode parar no meio de uma gravação, com as linhas abertas e ainda em branco: ele fica sabendo delas."""
        if self._clock_lost and (more := len(tab.blank) - self._clock_blank) > 0:
            one = more == 1
            where = f" ({'linha' if one else 'linhas'} {oficial._rounds_text(tab.blank)})" if not self._clock_blank else ""
            self._warn(f"o Google parou no meio de uma gravação e deixou {more} {'linha' if one else 'linhas'} em branco na aba "
                       f'"{oficial_relogio.TAB}"{where}: pode apagar')
        self._clock_blank, self._clock_lost = len(tab.blank), False

    def _clock_maps(self, sheet) -> list[MapIn]:
        """Os mapas com o lugar deles. O que ele moveu de linha depois do plano (a troca não lê a planilha de novo) espera."""
        was, out = self._sheet, []
        for i, s in enumerate(self.maps):
            if s.plan is None:
                continue
            start = s.plan.rows[0] if s.plan.rows else None
            moved = start is not None and was is not sheet and any(
                not _same_value(was.get(start + n, name), sheet.get(start + n, name))
                for n in range(oficial.BLOCK) for name in ("round", "map", "date", "team"))
            out.append(MapIn(i, s.item.out, s.label, start, bool(s.waiting), moved))
        return out

    def _show_clock(self, plan: oficial_relogio.Plan, asked: bool = True) -> None:
        """``asked=False``: a aba ainda não foi lida, e as perguntas de antes ficam."""
        for i, s in enumerate(self.maps):
            s.clock_waits = plan.waits.get(i, {})
            s.clock_notes = list(dict.fromkeys([*s.clock_notes, *plan.notes.get(i, ())]))
            s.clock_clashes = [x for at, x in plan.clashes if at == i] if asked else s.clock_clashes

    def _settle_clock(self, plan: oficial_relogio.Plan) -> bool:
        """Das gravações de que não veio resposta, os rounds que a aba agora tem certos foram gravados por aqui."""
        done, lost = False, self._clock_doubtful
        waiting = {x.want.key for x in plan.swaps if x.names}
        self._clock_doubtful = []                              # (o que não está lá vai de novo, com o plano de agora)
        for batch in lost:
            here = _ClockBatch([x for x in batch.new if x[1].key in plan.same],
                               [x for x in batch.swaps if (x.want.key not in waiting if x.names else x.want.key in plan.same)])
            if here.rounds:
                self._clock_written(here)
                done = True
        self._clock_mine |= plan.same
        return done

    def _take_marked(self, plan: oficial_relogio.Plan) -> None:
        """As perguntas que ele marcou e que ainda são as que ele viu passam a ser trocas. As outras voltam para ele."""
        for i, old in self._clock_todo:
            new = next((x for at, x in plan.clashes if (at, x.round) == (i, old.round)), None)
            if new is None:
                continue
            want = next(w for w in plan.wants if w.key == (i, old.round))
            swapped = (want.start, want.round) in self._clock_follow and new.seen == old.seen
            if (new.sheet, new.program) == (old.sheet, old.program) or swapped:
                plan.clashes.remove((i, new))
                plan.swaps = [x for x in plan.swaps if x.want is not want]                # (os nomes vão junto)
                plan.swaps.append(Swap(want, new.before, list(new.after), True))
            else:
                self.changed.append((i, new))
        back = {(i, x.round) for i, x in self.changed if isinstance(x, ClockClash)}
        self._clock_todo = [(i, x) for i, x in self._clock_todo if (i, x.round) not in back]

    def _clock_batch(self, plan: oficial_relogio.Plan, alone: bool) -> tuple[_ClockBatch, str]:
        """Os primeiros rounds que cabem numa gravação, na ordem do envio (``alone``: os de um vídeo só), e quantos mapas ficam
        para depois: a cada gravação a aba é lida de novo."""
        size = {w.key: len(w.rows) for _, w in plan.new} | {x.want.key: len(x.before) + len(x.after) for x in plan.swaps}
        left = sorted((key for key in size if self._video(key[0]) not in self._clock_refused),
                      key=lambda key: (self._video(key[0]) in self._clock_last, key))
        now, lines = set(), 0
        for key in left:
            if now and (lines + size[key] > CLOCK_LINES or alone and self._video(key[0]) != self._video(left[0][0])):
                break
            now.add(key)
            lines += size[key]
        rest = len({key[0] for key in left if key not in now})
        return (_ClockBatch([x for x in plan.new if x[1].key in now], [x for x in plan.swaps if x.want.key in now]),
                f" (e mais {rest} mapa(s))" if rest else "")

    def _clock_written(self, batch: _ClockBatch) -> None:
        if self.client.notice:
            self._warn(self.client.notice)
        if self.client.unverified:
            lines = oficial._rounds_text(row for row, *_ in self.client.unverified)
            self._warn(f'a aba "{oficial_relogio.TAB}" guardou o link de outro jeito nas linhas {lines}: confira')
        for want, rows, before, asked in batch.rounds:
            s = self.maps[want.at]
            if want.key in batch.links:
                continue
            if want.key in batch.names:                          # (o resto do round é dele: não vai atrás de uma troca)
                s.clock_changed += want.key not in self._clock_named
                self._clock_named.add(want.key)
                continue
            at = 1 + oficial_relogio.HEADER.index("Clock")       # (na frente vem o número da linha)
            was = [values[at:at + 2] for values in before]
            put = sum(row.time is not None for row in rows) - sum(any(v not in ("", oficial.UNSURE) for v in x) for x in was)
            unknown = sum(row.time is None for row in rows) - sum(oficial.UNSURE in x for x in was)
            if asked or put <= 0 and unknown <= 0:
                s.clock_changed += want.key not in self._clock_named            # (um round só conta uma vez)
            else:
                s.clock_new += max(put, 0)
                s.clock_unknown += max(unknown, 0)
            self._clock_mine[want.key] = rows
            self._clock_todo = [t for t in self._clock_todo if (t[0], t[1].round) != want.key]
        self._save_clock(batch, "")

    def _save_clock(self, batch: _ClockBatch, status: str) -> None:
        """As linhas que entraram e as que saíram, no ``enviado_relogio.csv`` da pasta de cada vídeo."""
        when = self._now().strftime("%Y-%m-%d %H:%M:%S")
        files: dict[Path, list] = {}
        for want, rows, before, _ in batch.rounds:
            folder = self.maps[want.at].item.folder
            if folder is None:
                continue
            was, now = [tuple(values[8:]) for values in before], [tuple(row[7:]) for row in rows]
            # (a linha que era só o lugar reservado não saiu: ganhou a hora)
            lines = [(x, "saiu") for x in was if x not in now and (x[3] or x[4])]       # (x: de Player a Link)
            lines += [(x, WRITTEN) for x in now if x not in was]
            files.setdefault(folder, []).extend((when, _shown(want.label), want.round, *map(_shown, values), status or what)
                                                for values, what in lines)
        for folder, lines in files.items():
            if not append_sent(folder, lines, CLOCK_FILE, CLOCK_HEADER):
                self._warn(f"não consegui gravar o {CLOCK_FILE} na pasta {Path(folder).name} (a pasta mudou de lugar?)")

    # ---------------------------------------------------------------- enviado_oficial.csv

    def _save(self, batch: _Batch, status) -> None:
        folder = self.maps[batch.cells[0][0]].item.folder
        if folder is None:
            return
        when = self._now().strftime("%Y-%m-%d %H:%M:%S")
        rows = []
        for i, c in sorted(batch.cells, key=lambda x: (x[1].row, x[1].col)):
            p = self.maps[i].plan
            rows.append((when, c.row, _shown(p.label), c.row - p.rows[0] + 1 if p.rows and not self.tab.homepage else "", c.column,
                         _shown(c.before), _shown(c.after), status(c)))
        if not append_sent(folder, rows, self.tab.sent_file):
            self._warn(f"não consegui gravar o {self.tab.sent_file} na pasta {Path(folder).name} (a pasta mudou de lugar?)")


def _exact(sheet, p: MapPlan) -> bool:
    """O bloco do plano já tinha escritos o time, o dia e o mapa deste mapa? (a trinca; o resto é "bate em parte")"""
    block = next((b for b in sheet.blocks if p.rows and b.start == p.rows[0]), None)
    return bool(block and block.key == canonical_map(p.out.map) and str(block.date) == p.out.date
                and _same(p.out.opponent, block.team))


def _places(x: Clash) -> set[tuple[int, int]]:
    """As células de que uma sobreposição fala: as que ela troca e as que ficam como estão."""
    return {(c.row, c.col) for c in (*x.cells, *x.same)}


def _rest_of(old: Clash, new: Clash) -> bool:
    """``new`` é o que falta de ``old``, que o Google cortou no meio? Cada célula está como estava ou como ia ficar, e vai
    ficar como ele aceitou. (O texto muda: a pergunta dos personagens só mostra os jogadores que ainda faltam.)"""
    was = {(c.row, c.col): c for c in (*old.cells, *old.same)}
    return (new.round, new.what) == (old.round, old.what) and all(
        (c.row, c.col) in was and _same_value(c.after, was[c.row, c.col].after)
        and any(_same_value(c.before, v) for v in (was[c.row, c.col].before, was[c.row, c.col].after))
        for c in (*new.cells, *new.same))


def _without_marks(cells, sheet, only_picks: bool = False) -> list[Cell]:
    """As células sem as de "?" (``only_picks``: só o dos personagens): a que outro vídeo resolveria depois parte do que a
    planilha tem agora."""
    now = []
    for c in cells:
        if only_picks and not c.pick or UNSURE not in (c.before, c.after):
            now.append(c)
        elif c.after != UNSURE:
            now.append(replace(c, before=sheet.cell(c.row, c.col)))
    return [c for c in now if not _same_value(c.before, c.after)]


def _marks_refused(notes, only_picks: bool = False) -> list[str]:
    """As notas do mapa, sem dizer que o "?" foi posto quando a planilha não o aceitou."""
    return [n if only_picks and "personagem" not in n else n.replace('pus "?"', 'a planilha não aceitou o "?"') for n in notes]


def _numberless(text: str) -> str:
    return re.sub(r"\d+", "#", text)


def was_read(now: str, why: str) -> bool:
    """Todas as dúvidas de agora estão entre as que ele leu (``why``)?"""
    return set(filter(None, doubt_of(now).split("; "))) <= set(doubt_of(why).split("; "))


# "Você também está enviando o Bank..." vira "a linha 14 tem Bank..." depois de gravado: é a mesma pergunta
_SAME_DOUBT = re.compile(r"(?:a linha \d+|outro vídeo deste envio)(?= já é deste dia)"
                         r"|(?:a linha \d+ tem|você também está enviando)(?= [^;]*, um dia de diferença)")


def doubt_of(text: str) -> str:
    """A dúvida, para comparar com outra: sem o pedaço que diz com que outro vídeo o mapa divide o lugar (muda com o sim
    do outro) nem o número da linha da outra partida."""
    return _SAME_DOUBT.sub("#", re.split(r"; vai (?:no mesmo bloco|na mesma linha) do vídeo ", text)[0])


def _shown(value) -> str:
    """O valor como vai no arquivo. Texto que o Excel leria como fórmula ("=...") leva um apóstrofo na frente."""
    text = str(value).upper() if isinstance(value, bool) else str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@")) else text


def _columns(path: Path) -> int:
    """Quantas colunas tem a primeira linha do arquivo."""
    with path.open(newline="", encoding="utf-8-sig", errors="replace") as fh:
        return len(next(csv.reader(fh, delimiter=";"), ()))


def append_sent(folder, rows, name: str = SENT_FILE, header=SENT_HEADER) -> bool:
    """Acrescenta as linhas ao ``enviado_oficial.csv`` (``name``) da pasta. Aberto no Excel (que não deixa gravar), vai para
    ``enviado_oficial_2.csv``, ``_3``..."""
    folder = Path(folder)
    for n in range(1, 10):
        path = folder / (name if n == 1 else name.replace(".csv", f"_{n}.csv"))
        try:
            new = not path.exists() or not path.stat().st_size
            if not new and _columns(path) != len(header):      # (arquivo de antes de uma coluna nova: as linhas sairiam tortas)
                continue
            with path.open("a", newline="", encoding="utf-8-sig" if new else "utf-8") as fh:
                writer = csv.writer(fh, delimiter=";")
                if new:
                    writer.writerow(header)
                writer.writerows(rows)
            return True
        except OSError:
            continue
    return False
