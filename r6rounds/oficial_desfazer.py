"""Desfazer um envio: a planilha oficial volta a ter o que tinha antes dele (pedido do analista, 0.17.67).

Cada gravação do "Enviar para a oficial" entra no diário (``desfazer_envio.jsonl``, na pasta de resultados do vídeo) ANTES de sair
daqui, com o que cada célula tinha e o que ela ganhou, e depois se sabe se entrou. A resposta que se perde fica como "indo": ao
desfazer, só a planilha diz se aquilo foi gravado.

Desfazer (``Undo.run``) lê a planilha de agora, volta o diário de trás para a frente numa cópia na memória e grava só a diferença:

* a célula que ainda tem o que o envio pôs volta ao que era; a que alguém mudou depois fica como está, e a janela diz qual;
* a linha é achada pelo time, pelo dia, pelo mapa, pelo round e pelo link, e não pelo número (a tabela pode ter mudado de ordem);
* na Homepage, a linha que o envio criou sai inteira, e só se ninguém mexeu nela; na linha que já existia voltam as células;
* na "Kill Timings", o round que o envio pôs sai, e o que ele completou volta às linhas de antes. A linha mexida fica;
* a mesma partida enviada de novo depois (as mesmas linhas, ou os mesmos rounds): o envio mais novo é desfeito primeiro (``newer``);
* o mesmo mapa duas vezes no dia contra o mesmo time: o link diz de qual partida é a linha, e a da outra não é tocada.

O que a planilha recusar (uma célula protegida, um tropeço do Google) é separado do resto, e o envio continua na lista para tentar de
novo. Um envio feito em outra planilha (uma cópia de teste) não aparece na lista: o diário leva um resumo do id dela, nunca o id.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import threading
import time
import uuid
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import homepage, oficial, oficial_relogio
from .answers import canonical_map
from .oficial import SheetProblem, _day, _day_text, _link, _plain, _text, _whole
from .oficial import _same_value as _equal
from .oficial_rede import ORDER_SCRIPT, UPDATE_UNDO, OficialError

DIARY_FILE = "desfazer_envio.jsonl"
GOING, DONE, REFUSED, UNDONE = "indo", "gravado", "recusado", "desfeito"
DADOS, HOME, CLOCK = "dados", "home", "relogio"
TRIES = 3
PAUSE_S = 3.0
BUSY_S = 390.0               # o pedido de antes que o Google ainda roda (a resposta se perdeu) acaba em até 6 min: espera por ele
COUNTED = {"ourpoints": "nosso", "enemypoints": "deles", "wlt": "final"}   # as colunas da Homepage que a fórmula do título enche
CELLS = 3000                 # células por gravação
CLOCK_LINES = 1500           # linhas da "Kill Timings" por gravação
AGAIN = frozenset({"mudou", "linha", "ocupado", "interno"})         # outra leitura resolve
CLOCK_COLUMN = {name: i for i, name in enumerate(oficial_relogio.HEADER)}
BOMB = CLOCK_COLUMN["Bomb"]
LINK = CLOCK_COLUMN["Link"]
SAME_ROUND_S = 300           # dois links do mesmo vídeo até esta distância podem ser do mesmo round


AFTER = 'o envio "{}", de {}, mexeu nas mesmas linhas depois deste: desfaça primeiro aquele, e depois este'


def _same_value(a, b) -> bool:
    """O mesmo valor. O dia sem o formato de data é o mesmo dia (46451 = 5/3/2027): o Google parou entre o valor e o formato."""
    if isinstance(a, str) != isinstance(b, str) and not isinstance(a, bool) and not isinstance(b, bool):
        text, number = (a, b) if isinstance(a, str) else (b, a)
        if re.fullmatch(r"\d{4}-\d\d-\d\d", text) and isinstance(number, (int, float)):
            return _day(text) == dt.date(1899, 12, 30) + dt.timedelta(days=min(max(int(number), 0), 99999))
    return _equal(a, b)


def when_text(when: str) -> str:
    """"2027-03-06 21:30:00" -> "06/03 21:30"."""
    return f"{when[8:10]}/{when[5:7]} {when[11:16]}" if len(when) >= 16 else when


def sheet_mark(sheet_id: str) -> str:
    """O resumo do id da planilha, que não deixa voltar ao id."""
    return hashlib.sha256(f"r6rounds:{sheet_id}".encode()).hexdigest()[:12] if sheet_id else ""


# --------------------------------------------------------------------------
# O diário
# --------------------------------------------------------------------------

class Diary:
    """O diário de um envio (uma janela, com a Homepage que vai em seguida). ``failed``: não deu para escrever nele."""

    def __init__(self, sheet: str = "", title: str = "", now=dt.datetime.now):
        self.send, self.sheet, self.title, self._now = uuid.uuid4().hex[:12], sheet, title, now
        self.folders: list[Path] = []        # as pastas em que este envio escreveu
        self.failed = False
        self._n = 0

    def going(self, folder, tab: str, **what) -> tuple | None:
        """Anota uma gravação que vai sair agora. Devolve o que ``ended`` pede."""
        if folder is None:
            return None
        folder = Path(folder)
        self._n += 1
        mark = (folder, self._n)
        if not write_line(folder, {"envio": self.send, "op": self._n, "estado": GOING, "aba": tab, "quando": _when(self._now()),
                                   "planilha": self.sheet, "titulo": self.title, **what}):
            self.failed = True
            return None
        if folder not in self.folders:
            self.folders.append(folder)
        return mark

    def ended(self, mark, state: str, **more) -> None:
        """``DONE``: o Google disse que gravou; ``REFUSED``: com certeza nada foi gravado."""
        if mark is not None:
            write_line(mark[0], {"envio": self.send, "op": mark[1], "estado": state, **more})


def _when(now: dt.datetime) -> str:
    return now.strftime("%Y-%m-%d %H:%M:%S")


def write_line(folder: Path, line: dict) -> bool:
    try:
        with (folder / DIARY_FILE).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(line, ensure_ascii=False, separators=(",", ":")) + "\n")
        return True
    except OSError:
        return False


@dataclass
class Op:
    """Uma gravação do diário."""

    folder: Path
    data: dict
    state: str = GOING
    extra: dict = field(default_factory=dict)
    left: set | None = None                  # o que ainda falta desfazer dela (None: ainda não se tentou)

    @property
    def sure(self) -> bool:
        return self.state == DONE

    @property
    def key(self) -> tuple:
        return self.folder, self.data["op"]


@dataclass
class Send:
    """Um envio, com as gravações dele em todas as pastas, na ordem em que foram feitas."""

    id: str
    sheet: str
    title: str
    when: str
    ops: list[Op] = field(default_factory=list)

    @property
    def pending(self) -> list[Op]:
        return [op for op in self.ops if op.state != REFUSED and op.left != set()]

    @property
    def tried(self) -> bool:
        """Já se tentou desfazer, e sobrou alguma coisa?"""
        return any(op.left is not None for op in self.ops)

    @property
    def stuck(self) -> bool:
        """Já se tentou até o fim, e só sobrou o que a planilha não deixa mudar?"""
        return self.tried and all(op.extra.get("fim") for op in self.pending)

    @property
    def maps(self) -> list[str]:
        """Os mapas do envio ("Five Fears 03/05 Bank"), sem repetir."""
        out = []
        for op in self.ops:
            for x in op.data.get("linhas") or op.data.get("rounds") or ():
                day, name, team = x.get("dia"), x.get("mapa"), x.get("time")
                out.append(f"{team} {_day_text(day)} {name}")
        return list(dict.fromkeys(out))


def read_diary(folder) -> list[Send]:
    """Os envios de uma pasta. A linha cortada no meio (o PC desligou) é ignorada."""
    folder, sends = Path(folder), {}
    try:
        lines = (folder / DIARY_FILE).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    for text in lines:
        try:
            line = json.loads(text)
            send, op, state = str(line["envio"]), int(line["op"]), line["estado"]
        except (ValueError, KeyError, TypeError):
            continue
        if state == GOING:
            here = sends.setdefault(send, Send(send, str(line.get("planilha") or ""), str(line.get("titulo") or ""),
                                               str(line.get("quando") or "")))
            here.ops.append(Op(folder, line))
        elif found := next((x for x in (sends[send].ops if send in sends else ()) if x.data["op"] == op), None):
            if state == UNDONE:
                found.left = {tuple(x) if isinstance(x, list) else x for x in line.get("falta") or ()}
                found.extra["onde"], found.extra["fim"] = line.get("onde") or {}, bool(line.get("fim"))
            else:
                found.state = state
                found.extra.update({k: v for k, v in line.items() if k not in ("envio", "op", "estado")})
    return list(sends.values())


def sends_of(folders, sheet: str = "") -> list[Send]:
    """Os envios que ainda dá para desfazer nestas pastas, do mais novo para o mais antigo. ``sheet``: só os desta planilha."""
    out: dict[str, Send] = {}
    for folder in dict.fromkeys(Path(f) for f in folders):
        for x in read_diary(folder):
            if x.id in out:
                out[x.id].ops += x.ops
                out[x.id].when = min(out[x.id].when, x.when)
            else:
                out[x.id] = x
    for x in out.values():
        x.ops.sort(key=lambda op: op.data["op"])
    # (no mesmo segundo, o mais novo é o que o diário anotou por último)
    return sorted((x for x in reversed(out.values()) if x.pending and x.sheet == sheet), key=lambda x: x.when, reverse=True)


def all_sends(folder, sheet: str = "") -> list[Send]:
    """O mesmo, de todas as pastas de vídeo dentro da pasta dos resultados."""
    return sends_of(sorted(p.parent for p in Path(folder).glob(f"**/{DIARY_FILE}")), sheet)


# --------------------------------------------------------------------------
# O que o envio anota
# --------------------------------------------------------------------------

def cells_note(sheet, cells, home: bool) -> dict:
    """As células (``Cell``) de uma gravação que vai sair. ``sheet``: a planilha como está agora. Cada linha leva o que serve para
    achá-la depois, já com o que esta gravação põe nela."""
    after = sheet.apply(replace(c, before=sheet.cell(c.row, c.col)) for c in cells)
    end = sheet.next_free if home else None
    lines = []
    for row in sorted({c.row for c in cells}):
        x = _who(after, row, home)
        if home:
            x["nova"] = row >= end
        lines.append(x)
    note = {"linhas": lines, "celulas": [[c.row, c.col, c.title or _title(sheet, c.col), _json(sheet.cell(c.row, c.col)), _json(c.after)]
                                         for c in cells]}
    if home:
        bare = getattr(sheet, "bare", frozenset())
        bans = {sheet.columns[b] for b in homepage.BANS}
        note["icones"] = sorted([c.row, c.col + 1] for c in cells if c.col in bans and (c.row, c.col + 1) in bare)
    return note


def _who(sheet, row: int, home: bool) -> dict:
    """De quem é a linha: o dia, o time, o mapa, o round e o link."""
    get = lambda name: _json(sheet.get(row, name)) if name in sheet.columns else ""       # noqa: E731
    if home:
        return {"linha": row, "dia": get("day"), "time": get("team"), "mapa": get("map"), "link": get("link")}
    return {"linha": row, "dia": get("date"), "time": get("team"), "mapa": get("map"), "round": get("round"), "link": get("url")}


def _title(sheet, col: int) -> str:
    return str(sheet.header[col - 1]) if 0 < col <= len(sheet.header) else ""


def _json(value):
    if value is None:
        return ""
    if isinstance(value, dt.datetime):
        return value.date().isoformat()
    return value.isoformat() if isinstance(value, dt.date) else value


def rounds_note(rounds) -> dict:
    """Os rounds de uma gravação na "Kill Timings": pares (as linhas de antes, as de depois), com os 13 valores de cada uma."""
    out = []
    for before, after in rounds:
        first = (after or before)[0]
        out.append({"dia": _json(first[0]), "time": first[1], "mapa": first[2], "round": first[3],
                    "antes": [[_json(v) for v in row] for row in before], "depois": [[_json(v) for v in row] for row in after]})
    return {"rounds": out}


# --------------------------------------------------------------------------
# Achar a linha
# --------------------------------------------------------------------------

def _key(day, team, name, number=None) -> tuple:
    d = _day(day)
    return d.isoformat() if d else "", _plain(_text(team)), canonical_map(_text(name)) if _text(name) else "", number


class _Finder:
    """Onde está agora cada linha do diário. ``rows``: {linha de agora: (o dia, o time, o mapa, o round, o link)}."""

    def __init__(self, rows: dict[int, tuple]):
        self.rows = rows
        self._by_key: dict[tuple, list[int]] = {}
        self._by_link: dict[tuple, list[int]] = {}
        for row, (day, team, name, number, link) in rows.items():
            self._by_key.setdefault(_key(day, team, name, number), []).append(row)
            for at in _links(link):
                self._by_link.setdefault((at, number), []).append(row)

    def find(self, who: dict, was: int, ours, more=()) -> int | None:
        """``was``: o número dela quando o envio a viu por último; ``ours(linha)``: (quantas células dela ainda são as do envio,
        quantas são outra coisa)."""
        number = _whole(who["round"]) if "round" in who else None
        key = _key(who["dia"], who["time"], who["mapa"], number)
        links = [*_links(who.get("link")), *more]     # (``more``: os que o próprio envio pôs ou tirou desta linha)
        there = self._by_key.get(key, []) if all(key[:3]) else []
        linked = [row for at in links for row in self._by_link.get((at, number), [])]
        # (a mesma linha pelos dois lados; senão a do dia, time e mapa, que ele pode ter trocado o link; senão a do link)
        if near := [r for r in there if r in linked]:
            return self._best(near, was, ours)
        there = [r for r in there if not self._other_match(links, r, ours)]
        for rows in (there, linked):
            if rows:
                return self._best(rows, was, ours)
        if self._by_key.get(key) and all(key[:3]):
            return None                          # (só ficou a outra partida igual do dia: a linha do envio não está mais lá)
        # (o dia, o time e o mapa já não estão nela: só serve o lugar de antes, se o resto ainda é do envio)
        now = self.rows.get(was)
        if now is None or number is not None and now[3] != number:
            return None
        other = sum(1 for a, b in zip(_key(*now[:3])[:3], key[:3]) if a and a != b)
        mine, his = ours(was)
        return was if other <= 1 and mine > his else None

    def _other_match(self, links: list[tuple], row: int, ours) -> bool:
        """A linha tem o dia, o time e o mapa do envio, e o link de outro ponto: é da outra partida igual do dia? Não, se quase tudo
        nela ainda é do envio (ele só trocou o link)."""
        if not _far(links, _links(self.rows[row][4])):
            return False
        mine, his = ours(row)
        return mine < 5 * max(his, 1)

    @staticmethod
    def _best(rows: list[int], was: int, ours) -> int | None:
        if len(rows) == 1:
            return rows[0]
        score = {row: (ours(row)[0] - ours(row)[1], row == was) for row in rows}
        best = max(score.values())
        found = [row for row, x in score.items() if x == best]
        return found[0] if len(found) == 1 else None


def _links(value) -> list[tuple]:
    return [x for part in _text(value).split() if (x := _link(part))]


def _far(a: list[tuple], b: list[tuple]) -> bool:
    """Os dois lados têm link, e nenhum de um está perto de um do outro (outro vídeo, ou outro ponto do mesmo)?"""
    return bool(a and b) and not any(x[0] == y[0] and abs(x[1] - y[1]) <= SAME_ROUND_S for x in a for y in b)


def newer(send: Send) -> Send | None:
    """O envio mais novo que mexeu depois nas mesmas linhas (ou num mesmo round da "Kill Timings") e ainda não foi desfeito.
    Desfeito depois deste, ele poria de volta o que este pôs, ou já não acharia a linha."""
    mine = [(where, links) for op in send.pending for where, links in _touched(op)]
    parents = dict.fromkeys(op.folder.parent for op in send.ops)
    known = sends_of([p.parent for parent in parents for p in sorted(parent.glob(f"*/{DIARY_FILE}"))], send.sheet)
    for x in known:                              # (do mais novo para o mais antigo)
        if x.id == send.id:
            break
        if x.when >= send.when and not x.stuck and any(
                where == at and not _far(links, theirs) for op in x.pending for where, theirs in _touched(op) for at, links in mine):
            return x
    return None


def _touched(op: Op):
    """As linhas em que uma gravação mexeu: (de quem é a linha, os links dela) de cada uma."""
    tab = op.data["aba"]
    if tab == CLOCK:
        for x in op.data["rounds"]:
            yield (tab, *_key(x["dia"], x["time"], x["mapa"], _whole(x["round"]))), _round_links(x)
        return
    for who in op.data["linhas"]:
        yield (tab, *_key(who["dia"], who["time"], who["mapa"], _whole(who["round"]) if "round" in who else None)), _links(who.get("link"))


def _round_links(x: dict) -> list[tuple]:
    """Os links das linhas de um round do diário."""
    return list(dict.fromkeys(at for row in (*x["depois"], *x["antes"]) for at in _links(row[LINK])))


# --------------------------------------------------------------------------
# Desfazer
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Kept:
    """O que não voltou. ``refused``: a planilha não deixou (dá para tentar de novo); senão, alguém mudou depois do envio."""

    tab: str
    text: str
    refused: bool = False


@dataclass
class _Change:
    """Uma célula que volta: ``ops``: as (gravação, chave) que ela resolve."""

    row: int
    col: int
    title: str
    before: object                           # o que ela tem agora
    after: object                            # o que ela tinha antes do envio
    ops: list[tuple[Op, tuple]]
    folder: Path


class Undo:
    """Desfaz um envio (``Send``). ``dados`` e ``home``: as funções que criam o cliente de cada aba.

    Depois de ``run``: ``error`` ("" se foi até o fim) e ``code``; ``kept``: o que ficou; ``cells``, ``lines`` e ``rounds``: quantas
    células, linhas da Homepage e rounds da "Kill Timings" voltaram; ``left``: ainda falta alguma coisa (tentar de novo)."""

    def __init__(self, send: Send, dados, home, *, say=None, stop: threading.Event | None = None, now=dt.datetime.now,
                 pause: float | None = None, clock=time.monotonic):
        self.send = send
        self._clock = clock
        self._make = {DADOS: dados, HOME: home}
        self._say = say or (lambda text: None)
        self._stop = stop or threading.Event()
        self._now, self._pause = now, PAUSE_S if pause is None else pause
        self.error = self.code = ""
        self.kept: list[Kept] = []
        self.warnings: list[str] = []
        self.cells = self.lines = self.rounds = 0
        self._left: dict[tuple, set] = {}                    # gravação -> as chaves que ainda faltam
        self._where: dict[tuple, dict] = {}                  # gravação -> {linha de antes: linha de agora}
        self._made: dict[tuple, object] = {}                 # gravação sem resposta -> a célula é mesmo dela? (``_was_made``)
        self._asked: set[tuple] = set()                     # os rounds da "Kill Timings" que esta vez já pediu para voltar
        self._rows: list[tuple[Path, str, tuple]] = []       # o que vai para os enviado_*.csv

    @property
    def left(self) -> bool:
        return any(self._left.values())

    @property
    def changed(self) -> bool:
        """Alguma coisa já voltou na planilha?"""
        return bool(self.cells or self.lines or self.rounds)

    def run(self) -> None:
        self.error = self.code = ""
        self.kept, self.warnings = [], []
        self.cells = self.lines = self.rounds = 0
        self._rows = []
        ops = self.send.pending
        if after := newer(self.send):
            self.error, self.code = AFTER.format(after.title, when_text(after.when)), "ordem"
            return
        self._made = {}
        self._asked = set()
        self._left = {op.key: set(op.left if op.left is not None else _keys(op)) for op in ops}
        self._where = {op.key: dict(op.extra.get("onde") or {}) for op in ops}
        try:
            by = {tab: [op for op in ops if op.data["aba"] == tab] for tab in (CLOCK, HOME, DADOS)}
            clients = {}
            for tab, make in ((DADOS, by[DADOS] or by[CLOCK]), (HOME, by[HOME])):
                if make:                                     # (tudo é lido antes de qualquer coisa ser gravada)
                    clients[tab] = self._make[tab]()
                    self._say("Lendo a planilha...")
                    self._ask(clients[tab].read)
                    if clients[tab].script < ORDER_SCRIPT:
                        raise OficialError("versao", UPDATE_UNDO)
            if by[CLOCK]:
                self._undo_clock(clients[DADOS], by[CLOCK])
            if by[HOME]:
                self._undo_home(clients[HOME], by[HOME])
            if by[DADOS]:
                self._undo_dados(clients[DADOS], by[DADOS])
        except (OficialError, SheetProblem) as exc:
            self.error, self.code = str(exc), getattr(exc, "code", "planilha")
        finally:
            if self.changed or self.code != "versao":
                self._note(ops)
            self._save()

    # ---------------------------------------------------------------- o que é comum

    def _check_stop(self) -> None:
        if self._stop.is_set():
            raise SheetProblem("parou no meio: o programa foi fechado. O envio continua na lista: desfaça de novo")

    def _ask(self, read):
        left, until = TRIES, self._clock() + BUSY_S
        while True:
            self._check_stop()
            try:
                return read()
            except OficialError as exc:
                busy = exc.code == "ocupado" and self._clock() < until
                left -= not busy
                if exc.code not in ("ocupado", "tempo", "resposta", "rede", "interno") or not left:
                    raise
            if busy:
                self._say("O Google ainda está terminando o pedido de antes. Esperando (pode levar uns 6 minutos)...")
            self._stop.wait(self._pause)

    def _home(self, client):
        """A Homepage. Se o Google parou no meio de uma ordenação (deste desfazer ou de um envio), antes os dias voltam."""
        home = homepage.Home.from_reply(self._ask(client.read))
        if home.halfway:
            self._say("Arrumando os dias da Homepage...")
            self._ask(client.clean_days)
            self._warn(client.notice)
            home = homepage.Home.from_reply(self._ask(client.read))
        return home

    def _keep(self, tab: str, text: str, refused: bool = False) -> None:
        if (x := Kept(tab, text, refused)) not in self.kept:
            self.kept.append(x)

    def _solved(self, ops) -> None:
        for op, key in ops:
            self._left[op.key].discard(key)

    def _note(self, ops) -> None:
        """No diário de cada pasta, o que ainda falta. ("onde": as linhas de agora, para achar o que sobrar delas)"""
        for op in ops:
            left = self._left[op.key]
            was = set(op.left if op.left is not None else _keys(op))
            if op.left is None and left == was and not self.changed and self.error:
                continue                                     # (nada aconteceu com ela)
            op.left = set(left)
            op.extra["onde"], op.extra["fim"] = self._where[op.key], not self.error
            if not write_line(op.folder, {"envio": self.send.id, "op": op.data["op"], "estado": UNDONE, "quando": _when(self._now()),
                                          "falta": sorted(list(k) for k in left), "onde": self._where[op.key], "fim": not self.error}):
                self._warn(f"não consegui anotar na pasta {op.folder.name} o que já foi desfeito (a pasta mudou de lugar?)")

    def _warn(self, text: str) -> None:
        if text and text not in self.warnings:
            self.warnings.append(text)

    def _save(self) -> None:
        """O que voltou, nos ``enviado_*.csv`` da pasta de cada vídeo."""
        from .oficial_envio import CLOCK_FILE, CLOCK_HEADER, HOMEPAGE, SENT_FILE, SENT_HEADER, append_sent

        files = {DADOS: (SENT_FILE, SENT_HEADER), HOME: (HOMEPAGE.sent_file, SENT_HEADER), CLOCK: (CLOCK_FILE, CLOCK_HEADER)}
        groups: dict[tuple, list] = {}
        for folder, tab, row in self._rows:
            groups.setdefault((folder, tab), []).append((_when(self._now()), *row))
        for (folder, tab), rows in groups.items():
            if not append_sent(folder, rows, *files[tab]):
                self._warn(f"não consegui gravar o {files[tab][0]} na pasta {folder.name} (a pasta mudou de lugar?)")

    # ---------------------------------------------------------------- células ("Dados das Taticas" e linhas que já existiam)

    def _undo_dados(self, client, ops: list[Op]) -> None:
        self._cells(client, ops, DADOS, oficial.Sheet.from_reply, lambda sheet: _rows_of(sheet, ("date", "team", "map", "round", "url")))

    def _cells(self, client, ops, tab, read, rows_of, only=None, after=None) -> None:
        """Volta as células, relendo a planilha quando ela muda no meio. ``only``: as chaves (gravação, linha) que interessam."""
        fails, refused, again = 0, set(), set()
        while True:
            self._check_stop()
            self._say("Lendo a planilha...")
            sheet = self._home(client) if tab == HOME else read(self._ask(client.read))
            plan = [x for x in self._plan(sheet, _Finder(rows_of(sheet)), ops, tab, only) if _name(x) not in refused]
            if not plan:
                return
            chunks = _chunks(plan)
            whole = {frozenset(map(_name, x)) for x in chunks}
            while chunks:
                self._check_stop()
                chunk = chunks.pop(0)
                self._say(f"Desfazendo: {len(chunk)} célula(s)...")
                undo = after(sheet, chunk) if after else {}
                try:
                    client.write({x.col: x.title for x in chunk}, [(x.row, x.col, x.before, x.after) for x in chunk], undo=undo)
                except OficialError as exc:
                    names = frozenset(map(_name, chunk))
                    cited = {(row, col) for row, col, _ in exc.changed}
                    if exc.unsure or exc.code in AGAIN and not exc.undone:
                        fails += 1
                        if fails >= TRIES:
                            raise
                        self._stop.wait(self._pause)
                        break                                # (lê de novo: só ela diz o que já voltou)
                    if exc.code not in ("valor", "formula") and not exc.undone:
                        raise
                    # (um tropeço do Google: o mesmo pedido, mais uma vez; os pedaços do meio da procura não esperam)
                    if names not in again and (names in whole or len(chunk) == 1):
                        again.add(names)
                        if exc.undone:
                            self._stop.wait(self._pause)
                        chunks.insert(0, chunk)
                    elif len(chunk) == 1:
                        [x] = chunk
                        refused.add(_name(x))
                        self._keep(tab, f"{_place(x)}: a planilha não deixou mudar{_why(exc)}", True)
                    else:                                    # (separa a célula recusada, ou vai achando por metades)
                        bad = [x for x in chunk if (x.row, x.col) in cited]
                        if bad and len(bad) < len(chunk):
                            parts = [[x for x in chunk if x not in bad], bad]
                        else:
                            parts = [chunk[:len(chunk) // 2], chunk[len(chunk) // 2:]]
                        chunks[:0] = parts
                    continue
                self._warn(client.notice)
                fails = 0
                self.cells += len(chunk)
                sheet = sheet.apply(oficial.Cell(x.row, x.col, x.title, x.before, x.after) for x in chunk)
                for x in chunk:
                    self._solved(x.ops)
                    who = next(w for w in x.ops[0][0].data["linhas"] if w["linha"] == x.ops[0][1][0])
                    self._rows.append((x.folder, tab, (x.row, f"{who['time']} {_day_text(who['dia'])} {who['mapa']}",
                                                       who.get("round", ""), " ".join(x.title.split()), _shown(x.before),
                                                       _shown(x.after), UNDONE)))
            else:
                return

    def _plan(self, sheet, finder: _Finder, ops: list[Op], tab: str, only) -> list[_Change]:
        """O que gravar agora, com o diário voltado de trás para a frente. O que não volta porque mudou já sai resolvido."""
        swapped: dict[tuple, list] = {}                      # a linha -> os links que este envio trocou nela
        for op in self.send.ops:
            for who in op.data["linhas"] if op.data["aba"] == tab else ():
                for row, _, title, before, after in op.data["celulas"]:
                    if row == who["linha"] and _links(before) + _links(after):
                        swapped.setdefault((row, _key(who["dia"], who["time"], who["mapa"])), []).extend(_links(before) + _links(after))
        steps: dict[tuple[int, str], list] = {}              # (linha de agora, coluna) -> [(antes, depois, gravação, chave)]
        for op in ops:
            left = self._left[op.key]
            cells: dict[int, list] = {}
            found: dict[int, int] = {}
            here: dict[int, tuple] = {}
            for row, col, title, before, after in op.data["celulas"]:
                if (row, col) in left and (only is None or (op.key, row) in only):
                    cells.setdefault(row, []).append((col, title, before, after))
            for who in op.data["linhas"]:
                mine = cells.get(who["linha"])
                if not mine:
                    continue
                was = self._where[op.key].get(str(who["linha"]), who["linha"])

                def ours(row, mine=mine):
                    now = [(sheet.cell(row, _column(sheet, title, col, tab) or 0), before, after) for col, title, before, after in mine]
                    return (sum(_same_value(v, a) and not _same_value(b, a) for v, b, a in now),
                            sum(not _same_value(v, a) and not _same_value(v, b) for v, b, a in now))

                row = finder.find(who, was, ours, swapped.get((who["linha"], _key(who["dia"], who["time"], who["mapa"])), ()))
                if row is None:
                    # (o que já está como antes voltou num desfazer cuja resposta se perdeu)
                    if op.sure and not all(_same_value(sheet.cell(was, _column(sheet, title, col, tab) or 0), before)
                                           for col, title, before, _ in mine):
                        self._keep(tab, f"{_who_text(who, False)}: não achei mais as linhas do envio (ou parte delas), e não mexi nelas")
                    self._solved((op, (who["linha"], col)) for col, *_ in mine)
                    continue
                self._where[op.key][str(who["linha"])] = row
                found[who["linha"]] = row
                here[who["linha"]] = (who, mine)
            sure = self._was_made(op, [(sheet.cell(found[n], _column(sheet, title, col, tab) or 0), col, before, after)
                                       for n, (_, mine) in here.items() for col, title, before, after in mine])
            for n, (who, mine) in here.items():
                row = found[n]
                for col, title, before, after in mine:
                    if not sure(col):
                        if _same_value(sheet.cell(row, _column(sheet, title, col, tab) or 0), after) and not _same_value(before, after):
                            self._keep(tab, f'{_who_text(who)}, {" ".join(title.split())}: ficou "{_shown(after)}". É o que o envio ia '
                                            "pôr, mas a gravação parece não ter sido feita: apague você, se não for seu")
                        self._solved([(op, (n, col))])
                        continue
                    steps.setdefault((row, title), []).append((before, after, op, (n, col), who))
        out = []
        for (row, title), chain in sorted(steps.items(), key=lambda x: (x[0][0], x[1][0][3][1])):
            col = _column(sheet, title, chain[0][3][1], tab)
            done = [(op, key) for _, _, op, key, _ in chain]
            if col is None:
                self._keep(tab, f'não achei mais a coluna "{" ".join(title.split())}", e não mexi nela')
                self._solved(done)
                continue
            now = then = sheet.cell(row, col)
            for before, after, *_ in reversed(chain):
                then = before if _same_value(then, after) else then
            if not _same_value(now, then):
                out.append(_Change(row, col, str(sheet.header[col - 1]), now, then, done, chain[-1][2].folder))
            else:
                self._solved(done)
            if not _same_value(then, chain[0][0]) and any(op.sure or self._made.get(op.key, False) is None for _, _, op, *_ in chain):
                who = chain[-1][4]
                self._keep(tab, f'{_who_text(who)}, {" ".join(title.split())}: ficou "{_shown(then)}", que foi mudado depois do envio')
        return out

    def _was_made(self, op: Op, cells: list[tuple]):
        """A gravação cuja resposta se perdeu foi feita? Devolve a pergunta por coluna. A gravação é tudo ou nada: se quase nada dela
        está lá, a célula com o mesmo valor é dele, que a escreveu depois. (O Google pode ter parado no meio, e aí uma coluna inteira
        está lá.) Vale o que se viu na primeira leitura: depois, o próprio desfazer já mudou as células. ``cells``: (o valor de agora,
        coluna, antes, depois)."""
        if op.sure or op.left is not None:
            return lambda col: True
        if op.key not in self._made:
            there: dict[int, list[bool]] = {}
            for now, col, before, after in cells:
                if not _same_value(before, after):
                    there.setdefault(col, []).append(_same_value(now, after))
            every = [x for column in there.values() for x in column]
            whole = 2 * sum(every) >= len(every)
            self._made[op.key] = None if whole else {col for col, column in there.items() if len(column) > 2 and 2 * sum(column) >= len(column)}
        made = self._made[op.key]
        return lambda col: made is None or col in made

    # ---------------------------------------------------------------- Homepage

    def _undo_home(self, client, ops: list[Op]) -> None:
        old = {(op.key, who["linha"]) for op in ops for who in op.data["linhas"] if not who.get("nova")}
        # (a linha que o envio criou pode ter recebido mais alguma coisa em outra gravação dele: vai tudo junto, com ela)
        fresh = {_home_key(who) for op in ops for who in op.data["linhas"] if who.get("nova")}
        old -= {(op.key, who["linha"]) for op in ops for who in op.data["linhas"] if _home_key(who) in fresh}
        if old:
            self._cells(client, ops, HOME, homepage.Home.from_reply, _home_rows, old, lambda sheet, chunk: self._icons(ops, sheet, chunk))
        if any(who.get("nova") for op in ops for who in op.data["linhas"]):
            self._new_lines(client, ops, fresh)

    def _icons(self, ops, sheet, chunk) -> dict:
        """As fórmulas de ícone que o envio pôs ao lado dos bans que voltam a ficar vazios, e o texto dos links que voltam."""
        icons, texts, blank = [], {}, {(x.row, x.col) for x in chunk if x.after == ""}
        for op in ops:
            where = {who["linha"]: self._where[op.key].get(str(who["linha"])) for who in op.data["linhas"]}
            for row, col in op.extra.get("icones", op.data.get("icones") or ()) if op.sure else op.data.get("icones") or ():
                if (where.get(row), col - 1) in blank:
                    icons.append([where[row], col])
            for row, text in op.extra.get("textos") or ():
                if where.get(row):
                    texts.setdefault(str(where[row]), text)
        return {"icones": icons, "textos": texts}

    def _new_lines(self, client, ops, fresh: set) -> None:
        """As linhas que o envio criou saem inteiras, se estão como ele as deixou."""
        fails, refused, alone, once = 0, set(), False, set()
        while True:
            self._check_stop()
            self._say("Lendo a planilha...")
            home = self._home(client)
            out = [x for x in self._plan_lines(home, ops, fresh) if x[0] not in refused]
            if not out:
                return
            out = out[:1] if alone else out
            table = [[home.get(x.start, name) for name in ("day", "team", "map")] for x in home.blocks]
            self._say(f"Tirando da Homepage: {len(out)} linha(s)...")
            try:
                client.remove_lines(table, [(row, _whole_line(home, row), icons) for _, row, icons, *_ in out])
            except OficialError as exc:
                if exc.code not in AGAIN and exc.code != "valor" and not exc.undone and not exc.unsure:
                    raise
                if exc.unsure or exc.code in AGAIN and not exc.undone:
                    fails += 1
                    if fails >= TRIES:
                        raise
                    self._stop.wait(self._pause)
                elif exc.undone and tuple(x[0] for x in out) not in once:
                    once.add(tuple(x[0] for x in out))
                    self._stop.wait(self._pause)
                elif len(out) > 1:
                    alone = True
                else:
                    refused.add(out[0][0])
                    self._keep(HOME, f"{out[0][3]}: a linha ficou na Homepage, porque a planilha não deixou tirar{_why(exc)}", True)
                continue
            self._warn(client.notice)
            fails = 0
            self.lines += len(out)
            for key, row, _, label, done, cells in out:
                self._solved(done)
                folder = done[0][0].folder
                self._rows += [(folder, HOME, (row, label, "", " ".join(title.split()), _shown(value), "", UNDONE)) for title, value in cells]

    def _plan_lines(self, home, ops, fresh) -> list[tuple]:
        """[(a chave da linha, onde ela está, já tinha os ícones?, o nome, o que ela resolve, as células)] das que saem."""
        groups: dict[tuple, list] = {}
        for op in ops:
            for who in op.data["linhas"]:
                mine = [x for x in op.data["celulas"] if x[0] == who["linha"] and (x[0], x[1]) in self._left[op.key]]
                if mine and _home_key(who) in fresh:
                    groups.setdefault(_home_key(who), []).append((op, who, mine))
        finder, out = _Finder(_home_rows(home)), []
        for key, steps in groups.items():
            op, who, _ = steps[-1]
            done = [(op, (x[0], x[1])) for op, _, mine in steps for x in mine]
            label = f"{who['time']} {_day_text(who['dia'])} {who['mapa']}"
            wants: dict[int, list] = {}                      # coluna -> os valores que o envio pode ter deixado nela
            for op, _, mine in steps:
                for _, col, title, before, after in mine:
                    at = _column(home, title, col, HOME)
                    if at is not None:
                        wants[at] = [after] if op.sure else [*wants.get(at, [""]), after]

            def ours(row, wants=wants):
                right = sum(any(_same_value(home.cell(row, col), v) for v in values) for col, values in wants.items())
                return right, len(wants) - right

            sure = any(op.sure for op, *_ in steps)
            row = finder.find(who, who["linha"], ours)
            if row is None:                                  # (já saiu, ou a gravação sem resposta não tinha sido feita)
                self._solved(done)
                continue
            his = [col for col, values in wants.items() if not any(_same_value(home.cell(row, col), v) for v in values)]
            if not sure and len(his) == len(wants):
                self._solved(done)
                continue
            icons = {home.columns[ban] + 1 for ban in homepage.BANS}
            his += [col for col in range(1, len(home.header) + 1) if col not in wants and col not in icons
                    and home.header[col - 1].strip() and home.cell(row, col) not in ("", False) and not _counted(home, row, col)]
            if his:
                names = ", ".join(" ".join(home.header[col - 1].split()) for col in sorted(his))
                self._keep(HOME, f"{label}: a linha {row} ficou inteira, porque alguém mexeu nela depois do envio ({names})")
                self._solved(done)
                continue
            before = any(who["linha"] in (op.extra.get("novas_com_icones") or ()) for op, who, _ in steps)
            out.append((key, row, before, label, done, [(home.header[col - 1], home.cell(row, col)) for col in sorted(wants)]))
        return out

    # ---------------------------------------------------------------- Kill Timings

    def _undo_clock(self, client, ops: list[Op]) -> None:
        fails, refused, alone, once = 0, set(), False, set()
        while True:
            self._check_stop()
            self._say("Lendo os horários das kills...")
            reply = self._ask(lambda: client.read_clock(undo=True))
            if not reply.get("existe"):
                if reply.get("em_branco"):                   # (o Google parou logo depois de criar a aba)
                    self._keep(CLOCK, "essa aba ficou em branco na planilha: apague você, se não for usar")
                self._solved((op, key) for op in ops for key in _keys(op))
                return
            tab = _ClockTab(reply)
            swaps = [x for x in self._plan_clock(tab, ops) if x[0] not in refused]
            if not swaps:
                return
            now, lines = [], 0
            for x in swaps:
                size = sum(len(a) + len(b) for a, b in x[1])
                if now and (alone or lines + size > CLOCK_LINES):
                    break
                now.append(x)
                lines += size
            self._say(f"Desfazendo os horários das kills: {len(now)} round(s)...")
            try:
                client.write_clock((), [pair for x in now for pair in x[1]], undo=True)
            except OficialError as exc:
                if exc.code == "mexeram":
                    raise
                if exc.unsure or exc.code in AGAIN and not exc.undone:
                    fails += 1
                    if fails >= TRIES:
                        raise
                    self._stop.wait(self._pause)
                elif exc.code not in ("valor", "formula") and not exc.undone:
                    raise
                elif exc.undone and tuple(x[0] for x in now) not in once:
                    once.add(tuple(x[0] for x in now))
                    self._stop.wait(self._pause)
                elif len(now) > 1:
                    alone = True
                else:
                    refused.add(now[0][0])
                    self._keep(CLOCK, f"{now[0][2]}: os horários ficaram, porque a planilha não deixou mudar{_why(exc)}", True)
                continue
            self._warn(client.notice)
            fails = 0
            for _, pairs, label, number, done in now:
                self.rounds += 1
                self._solved(done)
                folder = done[0][0].folder
                was, then = [line[1:] for a, _ in pairs for line in a], [row for _, b in pairs for row in b]
                self._rows += [(folder, CLOCK, (label, number, *map(_shown, row[7:]), UNDONE if text else "voltou"))
                               for rows, text in (([r for r in was if r not in then], True), ([r for r in then if r not in was], False))
                               for row in rows]
            if len(now) == len(swaps):
                return

    def _plan_clock(self, tab: "_ClockTab", ops: list[Op]) -> list[tuple]:
        """[(a chave do round, [(as linhas de agora, as que ficam no lugar)], o mapa, o round, o que resolve)]."""
        groups: dict[tuple, list] = {}
        for op in ops:
            for n, x in enumerate(op.data["rounds"]):
                if (n,) in self._left[op.key]:
                    groups.setdefault(_key(x["dia"], x["time"], x["mapa"], _whole(x["round"])), []).append((op, n, x))
        out = []
        for key, steps in groups.items():
            done = [(op, (n,)) for op, n, _ in steps]
            x = steps[-1][2]
            label = f"{x['time']} {_day_text(x['dia'])} {x['mapa']}"
            numbers, others = tab.find(key, [step for *_, step in steps])
            lines = [_Line(n, tab.rows[n], tab.rows[n], n in tab.noted, n in tab.linked) for n in numbers]
            was = list(lines)
            his: list[str] = []
            for op, _, step in reversed(steps):
                lines, odd = _step_back(lines, step["antes"], step["depois"], op.sure)
                his += odd
            if others and not was and key not in self._asked:         # (pedidas antes, elas saíram agora mesmo)
                his = ["só achei as linhas de outra partida deste mapa no dia (os links são de outro ponto), e não mexi nelas"]
            for text in dict.fromkeys(his):
                self._keep(CLOCK, f"{label} round {key[3]}: {text}")
            pairs = _pairs(was, lines)
            if pairs:
                self._asked.add(key)
                out.append((key, pairs, label, key[3], done))
            else:
                self._solved(done)
        return out


@dataclass
class _Line:
    """Uma linha da "Kill Timings": o número dela (None: entra), o que tem agora e o que vai ter."""

    number: int | None
    now: list
    then: list
    noted: bool = False                      # há alguma coisa dele ao lado
    linked: bool = False                     # a Bomb é a fórmula: ela muda sozinha


class _ClockTab:
    def __init__(self, reply: dict):
        self.rows = {int(line[0]): list(line[1:]) for line in reply["linhas"]}
        self.linked, self.noted = set(reply.get("ligadas") or ()), set(reply.get("anotadas") or ())
        self._at: dict[tuple, list[int]] = {}
        for n, row in self.rows.items():
            self._at.setdefault(_key(*row[:3], _whole(row[3])), []).append(n)

    def find(self, key: tuple, steps: list[dict]) -> tuple[list[int], list[int]]:
        """(as linhas do round, as da outra partida igual do dia). Com o dia, o time ou o mapa mudados, as que têm os links dele."""
        links = [at for x in steps for at in _round_links(x)]
        if found := self._at.get(key):
            far = [n for n in found if _far(links, _links(self.rows[n][LINK]))]
            near = [n for n in found if n not in far]
            if len(far) == 1 and near and len(near) < max(len(x["depois"]) for x in steps):
                return found, []                             # (falta uma do envio, e só uma tem outro link: foi ele que o trocou)
            return near, far
        texts = {row[LINK] for x in steps for row in x["depois"]} - {""}
        return [n for n, row in self.rows.items() if row[LINK] in texts and _whole(row[3]) == key[3]], []


def _alike(line: _Line, row: list, but=()) -> bool:
    """A linha (como está na volta do diário) tem o que o envio pôs? A Bomb da fórmula muda sozinha: não conta."""
    return all(_same_value(a, b) or i in but or i == BOMB and line.linked for i, (a, b) in enumerate(zip(line.then, row)))


def _step_back(lines: list[_Line], before: list, after: list, sure: bool) -> tuple[list[_Line], list[str]]:
    """As linhas do round como estavam antes de uma gravação (``before`` -> ``after``), e o que dizer do que ele mudou depois."""
    left, mine, odd = list(lines), {}, []
    for j, row in enumerate(after):                          # as que estão como o envio deixou
        if found := next((x for x in left if not x.noted and _alike(x, row)), None):
            mine[j] = found
            left.remove(found)
    if not sure and not any(row not in before for j, row in enumerate(after) if j in mine):
        return lines, []                                     # (a gravação sem resposta não foi feita)
    pairs, back, his = _pair_rows(before, after), set(), {}
    for j, i in pairs.items():                               # (as que já estão como antes: a volta foi feita, e a resposta se perdeu)
        if j not in mine and (found := next((x for x in left if not x.noted and _alike(x, before[i])), None)):
            back.add(j)
            left.remove(found)
            mine[j] = found
    for but in ((CLOCK_COLUMN["Bomb"],), range(CLOCK_COLUMN["Opponent"], len(CLOCK_COLUMN)), None):       # as que ele mudou em parte
        for j, row in enumerate(after):
            if j in mine or j in his:
                continue
            found = next((x for x in left if (_alike(x, row, but) if but is not None else _close(x.then, row))), None)
            if found:
                his[j] = found
                left.remove(found)
    out = list(left)                                         # (as que não são do envio ficam)
    for j, row in enumerate(after):
        old = before[pairs[j]] if j in pairs else None
        if j in mine:
            if j in back:
                out.append(mine[j])
            elif old is not None:                            # (sem uma de antes, foi o envio que a pôs: sai)
                old = [mine[j].then[i] if i == BOMB and mine[j].linked else value for i, value in enumerate(old)]
                out.append(replace(mine[j], then=old))
        elif j in his:
            line = his[j]
            changed = [i for i, (a, b) in enumerate(zip(line.then, row)) if not _same_value(a, b) and not (i == BOMB and line.linked)]
            who = f"{line.then[CLOCK_COLUMN['Player']]} {line.then[CLOCK_COLUMN['Event']]}"
            what = ", ".join(oficial_relogio.HEADER[i] for i in changed) or "há uma anotação sua ao lado"
            if old is None or line.noted and not changed:
                out.append(line)
                odd.append(f"a linha de {who} ficou, porque alguém mexeu nela depois do envio ({what})")
            else:                                            # (volta o resto da linha, e fica o que ele mudou)
                out.append(replace(line, then=[line.then[i] if i in changed or i == BOMB and line.linked else old[i] for i in range(len(old))]))
                odd.append(f"na linha de {who} ficou o que foi mudado depois do envio ({what})")
        elif old is not None:
            odd.append("uma linha do envio não está mais lá, e não pus de volta a que havia antes")
    out += [_Line(None, [], list(row)) for i, row in enumerate(before) if i not in pairs.values()]
    order = {tuple(map(str, row)): i for i, row in enumerate(before)}
    if not his and not left:                                 # (ninguém mexeu: a ordem de antes)
        out.sort(key=lambda x: order.get(tuple(map(str, x.then)), len(order)))
    return out, odd


def _close(a: list, b: list) -> bool:
    """A mesma linha, com uma ou outra célula mudada: o link é o mesmo, ou quase tudo é igual."""
    same = sum(_same_value(x, y) for x, y in zip(a, b))
    link = CLOCK_COLUMN["Link"]
    return same >= len(b) - 2 or bool(a[link]) and a[link] == b[link] and same >= len(b) - 5


def _pair_rows(before: list, after: list) -> dict[int, int]:
    """{linha de depois: a de antes que virou ela}."""
    out: dict[int, int] = {}
    columns = [range(len(CLOCK_COLUMN)), *([CLOCK_COLUMN[c] for c in names] for names in (
        ("Player", "Event", "Opponent"), ("Player", "Event"), ("Event",)))]
    for cols in columns:
        for j, row in enumerate(after):
            if j not in out:
                i = next((i for i, old in enumerate(before) if i not in out.values()
                          and all(_same_value(old[c], row[c]) for c in cols)), None)
                if i is not None:
                    out[j] = i
    return out


def _pairs(was: list[_Line], now: list[_Line]) -> list[tuple[list, list]]:
    """As trocas a gravar: [([[linha, 13 valores], ...], [[13 valores], ...])]. O script só aceita um round (o mesmo dia, time, mapa e
    número) de cada lado: se as linhas dele não estão escritas igual, vai uma troca por linha."""
    kept = {x.number: x for x in now if x.number is not None}
    gone = [x for x in was if x.number not in kept]
    moved = [x for x in now if (x.number is None or x.then != x.now)]
    if not gone and not moved:
        return []
    # (as que não mudam só entram na troca se a ordem delas importa: há linha saindo, entrando ou mudando)
    before = sorted(gone + [x for x in moved if x.number is not None], key=lambda x: x.number)
    after = [x for x in now if x in moved]
    whole = [[x.number, *x.now] for x in before], [x.then for x in after]
    one = lambda rows: len({tuple(map(str, r[:4])) for r in rows}) <= 1                    # noqa: E731
    if before and one([x.now for x in before]) and one([x.then for x in after]):
        return [whole]
    if not before:
        return []                                            # (só entrariam linhas num round que não está mais lá)
    out = [([[x.number, *x.now]], [x.then] if x in moved else []) for x in before]
    for x in after:
        if x.number is None:
            spot = next((p for p in out if p[1] and p[1][0][:4] == x.then[:4]), None)
            if spot:
                spot[1].append(x.then)
    return out


# --------------------------------------------------------------------------
# Miudezas
# --------------------------------------------------------------------------

def _keys(op: Op) -> set[tuple]:
    """As partes de uma gravação que se desfazem à parte: as células, ou os rounds da "Kill Timings"."""
    if op.data["aba"] == CLOCK:
        return {(n,) for n in range(len(op.data["rounds"]))}
    return {(x[0], x[1]) for x in op.data["celulas"]}


def _rows_of(sheet, names) -> dict[int, tuple]:
    out = {}
    for row in range(sheet.first, sheet.first + len(sheet.rows)):
        day, team, name, number, url = (sheet.get(row, n) if n in sheet.columns else "" for n in names)
        if day or team or name or url or number:
            out[row] = (day, team, name, _whole(number), url)
    return out


def _home_rows(home) -> dict[int, tuple]:
    return {x.start: (home.get(x.start, "day"), home.get(x.start, "team"), home.get(x.start, "map"), None, home.get(x.start, "link"))
            for x in home.blocks}


def _counted(home, row: int, col: int) -> bool:
    """A célula é a conta do placar da linha ("our points", "Enemy Points", "W L T")? Quem a enche é a fórmula do título, que o script
    não conta na leitura: não é coisa que alguém escreveu, e some junto com o placar."""
    kind = COUNTED.get(re.sub(r"\W", "", home.header[col - 1]).lower())
    if kind is None:
        return False
    sides = {}
    for name in ("atk", "def"):
        found = re.fullmatch(r"\s*(\d+)\s*x\s*(\d+)\s*", _text(home.get(row, name)), re.I)
        sides[name] = [int(n) for n in found.groups()] if found else None
    if kind == "final":
        ours, theirs = (sum(s[i] for s in sides.values() if s) for i in (0, 1))
        return _text(home.cell(row, col)) == ("W" if ours > theirs else "L" if ours < theirs else "T")
    side = sides["atk" if col < home.columns["atk"] else "def"]          # (as duas ficam antes do placar do lado delas)
    return side is not None and _equal(home.cell(row, col), side[kind == "deles"])


def _home_key(who: dict) -> tuple:
    return (*_key(who["dia"], who["time"], who["mapa"])[:3], *_links(who.get("link"))[:1])


def _whole_line(home, row: int) -> list:
    return [home.cell(row, col) for col in range(1, len(home.header) + 1)]


def _column(sheet, title: str, col: int, tab: str) -> int | None:
    """A coluna de hoje com este título (a do diário, se ela continua lá)."""
    here = [i for i, t in enumerate(sheet.header, start=1) if _plain(t) == _plain(title)]
    return col if col in here else here[0] if len(here) == 1 else None


def _name(x: _Change) -> tuple:
    return tuple(sorted((str(op.key), key) for op, key in x.ops))


def _chunks(plan: list[_Change]) -> list[list[_Change]]:
    """Pedaços de linhas inteiras."""
    out, count = [[]], Counter(x.row for x in plan)
    last = None
    for x in sorted(plan, key=lambda x: (x.row, x.col)):
        if x.row != last and out[-1] and len(out[-1]) + count[x.row] > CELLS:
            out.append([])
        last = x.row
        out[-1].append(x)
    return out


def _why(exc: OficialError) -> str:
    """O motivo de uma recusa. (O Google fala inglês, e o aviso de célula protegida é comprido.)"""
    return " (a célula está protegida)" if "protected" in str(exc) else f" ({exc})"


def _place(x: _Change) -> str:
    return f"linha {x.row}, {' '.join(x.title.split())}"


def _who_text(who: dict, whole: bool = True) -> str:
    number = f" round {who['round']}" if whole and who.get("round") else ""
    return f"{who['time']} {_day_text(who['dia'])} {who['mapa']}{number}"


def _shown(value) -> str:
    text = str(value).upper() if isinstance(value, bool) else str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@")) else text
