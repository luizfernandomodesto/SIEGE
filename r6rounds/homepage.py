"""Enviar para a Homepage: o que a linha de cada mapa recebe na aba "(Scrim) Homepage" da planilha oficial.

Pedido do analista (22/12): um botão só dela, separado do que preenche a "Dados das Taticas". Uma linha por mapa,
escrita como ele escreve: dia, time, mapa, o placar de cada lado ("3x3") e o final ("7x5"), os 12 bans em letras
minúsculas ("-" = não baniu, "?" = não deu para ver) e o texto "Link" com o vídeo no começo do mapa. O mapa que ainda
não está lá entra na primeira linha livre, embaixo da última preenchida. As caixinhas são dele. O Tier e a Region (30/12)
são os que ele disse do time, para o dia do jogo, na aba "Regiões e Tiers" (``regioes_tiers.Times``): sem isso ficam em
branco, e sem a coluna Region o resto vai do mesmo jeito (o programa não cria coluna).

Desde a 0.17.62 (a scrim nova): o time da linha nova sai com o mesmo texto do bloco daquele dia e mapa na "Dados das
Taticas" (``Dados``, uma leitura dela antes de planejar), porque os bans de lá são fórmulas que puxam os daqui pelo time,
pelo dia e pelo mapa; depois de gravar, a mesma leitura diz se eles apareceram. A linha que ele só começou (o dia, talvez o
time, sem o mapa) pode ser de outra scrim: não é mais usada sem ele dizer que é a deste mapa.

Desde a 0.17.67 a linha nova não fica no fim: a tabela dele vai do dia mais novo para o mais antigo, e ``order`` diz o lugar de
cada uma. Só as que o programa pôs mudam de lugar; as dele ficam na ordem em que estão.

Só a lógica, como em ``oficial.py`` (de onde vêm as classes do plano e as ajudas): célula vazia é preenchida, célula
com outra coisa vira uma sobreposição para ele decidir, e na dúvida sobre QUAL é a linha nada dela é gravado sem ele
dizer sim. O formato, os ícones dos bans e as caixinhas da linha nova quem põe é o script (``assets/oficial.gs``).
"""

from __future__ import annotations

import datetime as dt
import re
from collections import Counter
from dataclasses import dataclass

from .answers import _plain, canonical_map
from .oficial import (BLOCK, CHOOSE, LINK_FAR_S, Cell, Clash, MapOut, MapPlan, SheetProblem, _clock, _day, _day_text, _has,
                      _label, _link, _of_rounds, _other_match, _outside, _Planner, _safe_text, _same, _same_tier, _same_value, _text, TAG_NOTE, TAGS,
                      tag_unknown)
from .oficial import TAB as DADOS_TAB
from .scoreboard import MAPS

TAB = "(Scrim) Homepage"
# Os 12 bans na ordem de ``bans.SHEET_TITLES`` (nossos DEF, deles ATK, nossos ATK, deles DEF), que é a das colunas:
# atacando, nós banimos defensores e eles, atacantes; defendendo, o contrário.
_BAN_GROUPS = (("atk100tbans", "nosso (ATK)"), ("atkenemybans", "deles (ATK)"),
               ("def100tbans", "nosso (DEF)"), ("defenemybans", "deles (DEF)"))
BANS = tuple(f"ban:{i}" for i in range(12))
_TITLES = {"day": "day", "team": "team", "map": "map", "atk": "atk", "def": "def", "result": "result",
           "vodlink": "link", **{f"{group}{n}": f"ban:{3 * g + n - 1}"
                                 for g, (group, _) in enumerate(_BAN_GROUPS) for n in (1, 2, 3)}}
FIELDS = tuple(_TITLES.values())
# Estas podem faltar, e só vão com o código do Google da 0.17.67 (``TAGS_SCRIPT``): o de antes recusaria o envio inteiro
_TAG_FIELDS = {title: what.lower() for title, what in TAGS.items()}
TAGS_SCRIPT = 6
_NAMES = {"day": "DAY", "team": "TEAM", "map": "MAP", "atk": "ATK", "def": "DEF", "result": "RESULT",
          "link": "VOD LINK", **{f"ban:{3 * g + n - 1}": f"Ban {n} {who}"
                                 for g, (_, who) in enumerate(_BAN_GROUPS) for n in (1, 2, 3)}}
_BAN_RE = re.compile(r"[a-z]{2,5}|-|\?")
NO_READ = "?"
# Os bans dizem que é a mesma partida: com tantos comparados e no máximo tantos diferentes...
BANS_SURE, BANS_WRONG = 9, 2
# ... e que é outra: menos da metade iguais, com pelo menos tantos comparados
BANS_OTHER = 6
# O link dele abre o mapa onde ele quis (até 7 min do nosso, nas lives conferidas): mais longe que isto é outro mapa
WRONG_LINK_S = 900
# O link que o programa escreve nunca abre o vídeo no segundo 0: o link sem o tempo não diz qual dos mapas do vídeo é
FIRST_SECOND = 1
# A 2ª saída da pergunta da linha começada (``MapPlan.fresh``), e o que a janela diz dos bans da outra aba
NEW_LINE = "Não é: usar uma linha nova"
_BARE = "a linha {} só tem o dia{}, sem o mapa: é a deste mapa?"
BANS_SEEN = "bans da Dados: apareceram"
# Da "Dados das Taticas", só estas colunas e as dos bans ("Ban 1 Nosso", "Ban 1 100T"...), achadas pelo título
_DADOS_TITLES = {"teamname": "team", "map": "map", "date": "date", "side": "side"}
_DADOS_BAN_RE = re.compile(r"ban\d.*")


@dataclass(frozen=True)
class Line:
    """Uma linha da tabela. ``start`` tem o nome que o planejador usa (o ``Block`` da outra aba)."""

    start: int
    team: str = ""
    date: dt.date | None = None
    map: str = ""
    key: str = ""                            # o mapa com o nome do programa
    links: tuple[tuple[str, int], ...] = ()  # (id do vídeo, segundo)
    bans: tuple[str, ...] = ("",) * 12
    result: str = ""


@dataclass(frozen=True)
class _Round:
    """Uma linha da "Dados das Taticas" que tem o time, o dia e o mapa."""

    team: str
    date: dt.date
    map: str
    key: str
    side: bool                               # tem o lado: é um round jogado (ou uma strat que ele adiantou)
    bans: bool                               # alguma coluna de ban tem valor
    video: str = ""                          # o vídeo do Round URL da linha ("" sem link)


class Dados:
    """O que a Homepage quer saber da aba "Dados das Taticas" (a resposta "ler" do script): como ela escreve o time de
    cada dia e mapa, para a linha nova sair igual, e se os bans dela, que puxam os da Homepage, já apareceram. Só lê, e só
    as colunas de ``_DADOS_TITLES`` e as dos bans: o resto da aba é assunto de ``oficial.py``."""

    def __init__(self, header: list, rows: list[list]):
        titles = [_plain(h) for h in header]
        at = {name: titles.index(title) for title, name in _DADOS_TITLES.items() if title in titles}
        if len(at) < len(_DADOS_TITLES):
            raise SheetProblem(f'não achei na aba "{DADOS_TAB}" as colunas do time, do mapa, do dia e do lado')
        bans = [i for i, title in enumerate(titles) if _DADOS_BAN_RE.fullmatch(title)]
        url = titles.index("roundurl") if "roundurl" in titles else None
        self.has_bans = bool(bans)
        self.rounds: list[_Round] = []
        for row in rows:
            team, name, side = (_text(row[at[k]]) if at[k] < len(row) else "" for k in ("team", "map", "side"))
            day = _day(row[at["date"]]) if at["date"] < len(row) else None
            if team and name and day:
                link = _link(row[url]) if url is not None and url < len(row) else None
                # (a fórmula que não achou a linha da Homepage mostra um erro, "#N/A": o ban não apareceu)
                self.rounds.append(_Round(team, day, name, canonical_map(name), bool(side), any(
                    _has(row[i]) and not _text(row[i]).startswith("#") for i in bans if i < len(row)), link[0] if link else ""))

    @classmethod
    def from_reply(cls, reply) -> "Dados | None":
        """None se a resposta não serve (a aba mudou, o pedido falhou): a Homepage vai do mesmo jeito, sem esta ajuda."""
        header, rows = (reply or {}).get("cabecalho"), (reply or {}).get("linhas")
        if not isinstance(header, list) or not isinstance(rows, list) or not all(isinstance(r, list) for r in rows):
            return None
        try:
            return cls(header, rows)
        except SheetProblem:
            return None

    def teams(self, day: dt.date, key: str, video: str = "") -> tuple[list[str], bool]:
        """(os times das linhas desse dia e mapa, como estão escritos, o mais comum primeiro; são as linhas deste vídeo?).
        Com o Round URL de ``video`` em alguma linha, só essas contam: o bloco é o desta partida, e o time dele é a prova."""
        here = [r for r in self.rounds if r.date == day and r.key == key]
        linked = [r for r in here if video and r.video == video]
        return [team for team, _ in Counter(r.team for r in linked or here).most_common()], bool(linked)

    def bans(self, day: dt.date, key: str, team: str) -> tuple[bool, _Round] | None:
        """(os bans apareceram?, uma linha de lá, para dizer como estão escritos o time, o dia e o mapa) dos rounds com lado
        desse mapa. None se não há o que olhar: a aba não tem as colunas dos bans, ou ainda não tem esse mapa."""
        played = [r for r in self.rounds if r.side and r.key == key] if self.has_bans else []
        here = [r for r in played if r.date == day]
        mine = [r for r in here if _same(team, r.team)] or here
        # (o bloco do dia vizinho: os bans não puxam com o dia diferente, e ele precisa saber)
        mine = mine or [r for r in played if abs((r.date - day).days) == 1 and _same(team, r.team)]
        if not mine:
            return None
        seen = any(r.bans for r in mine)
        return seen, next(r for r in mine if r.bans == seen)


class Home:
    """A leitura da tabela (a resposta "ler_homepage" do script): as linhas até a última preenchida, com o endereço
    do link no lugar do texto "Link". Não muda: ``apply`` devolve outra.

    ``dados``: a "Dados das Taticas" lida antes de planejar (``Dados``; None = não foi lida), posta por quem envia."""

    dados: Dados | None = None
    filter_lost = False                      # o Google parou no meio com o filtro da tabela fora: o script sabe refazer
    below: tuple = ()                        # as linhas da tabela, na leitura, que ficaram embaixo do fim do filtro
    bare: frozenset = frozenset()            # as células de ícone sem a fórmula: o script a põe quando grava o ban ao lado

    def __init__(self, header: list, rows: list[list], first: int, formulas=(), halfway=(), timed=(), script: int = 0):
        self.script = script                     # a versão do código colado no Google
        self.header = ["" if h is None else str(h) for h in header]
        self.first = first
        self.rows = rows
        self.halfway = tuple(halfway)        # as linhas com os segundos que uma ordenação parada no meio deixou no DAY
        self.timed = tuple(timed)            # as em que alguém pôs uma hora junto com o dia
        self.columns = self._find_columns()
        self._formulas = {(int(r), int(c)) for r, c in formulas}
        self._lines: list[Line] | None = None

    @classmethod
    def from_reply(cls, reply: dict) -> "Home":
        header, rows = (reply or {}).get("cabecalho"), (reply or {}).get("linhas")
        if not isinstance(header, list) or not isinstance(rows, list) or not all(isinstance(r, list) for r in rows):
            raise SheetProblem((reply or {}).get("mensagem") or "a resposta da planilha veio incompleta; tente de novo")
        out = cls(header, rows, int(reply.get("primeira") or 0) or 2, reply.get("formulas") or (), reply.get("metade") or (),
                  reply.get("com_hora") or (), int(reply.get("versao") or 0))
        out.bare = frozenset((int(r), int(c)) for r, c in reply.get("sem_icones") or ())
        out.filter_lost = bool(reply.get("filtro_perdido"))
        if to := int(reply.get("filtro_ate") or 0):
            out.below = tuple(range(max(to + 1, out.first), out.next_free))
        return out

    def _find_columns(self) -> dict[str, int]:
        found: dict[str, int] = {}
        for i, title in enumerate(self.header, start=1):
            name = _TITLES.get(_plain(title))
            if name in found:
                raise SheetProblem(f'a aba "{TAB}" tem duas colunas {_NAMES[name]}: não sei em qual gravar')
            if name:
                found[name] = i
        missing = [_NAMES[f] for f in FIELDS if f not in found]
        if missing:
            raise SheetProblem(f'não achei na aba "{TAB}" {"a coluna" if len(missing) == 1 else "as colunas"} '
                               f'{", ".join(missing)}: o título mudou?')
        tags = [_TAG_FIELDS.get(_plain(title)) for title in self.header]
        return found | {name: tags.index(name) + 1 for name in ("tier", "region") if tags.count(name) == 1}

    @property
    def takes_tags(self) -> bool:
        """O código colado no Google grava o Tier e a Region?"""
        return self.script >= TAGS_SCRIPT

    # ---------------------------------------------------------------- leitura

    def cell(self, row: int, col: int):
        """O valor da célula (coluna 1 = A); "" fora do que foi lido."""
        if not self.first <= row < self.first + len(self.rows) or col < 1:
            return ""
        line = self.rows[row - self.first]
        value = line[col - 1] if col <= len(line) else ""
        return "" if value is None else value

    def get(self, row: int, name: str):
        return self.cell(row, self.columns[name])

    def locked(self, row: int, col: int) -> bool:
        """A célula vem de uma fórmula? (na linha dos títulos, a fórmula enche a coluna)"""
        return (self.first - 1, col) in self._formulas or (row, col) in self._formulas

    @property
    def next_free(self) -> int:
        """A primeira linha livre, embaixo da última preenchida."""
        return self.first + len(self.rows)

    @property
    def next_row(self) -> int:
        return self.next_free

    @property
    def filled(self) -> int:
        """Quantos mapas a tabela tem (para o "Testar e salvar")."""
        return sum(1 for line in self.blocks if line.date and line.key)

    @property
    def blocks(self) -> list[Line]:
        if self._lines is None:
            self._lines = [self._read_line(self.first + i) for i in range(len(self.rows))]
        return self._lines

    def _read_line(self, row: int) -> Line:
        name = _text(self.get(row, "map"))
        links = tuple(x for part in _text(self.get(row, "link")).split() if (x := _link(part)))
        return Line(row, _text(self.get(row, "team")), _day(self.get(row, "day")), name,
                    canonical_map(name) if name else "", links, tuple(_ban(self.get(row, b)) for b in BANS),
                    _score(self.get(row, "result")))

    # ---------------------------------------------------------------- mudança virtual

    def apply(self, cells) -> "Home":
        """Outra ``Home`` com as células gravadas (nada vai para a planilha)."""
        rows = list(self.rows)
        copied: set[int] = set()
        for c in cells:
            if not _same_value(self.cell(c.row, c.col), c.before):
                raise SheetProblem(f"a célula da linha {c.row}, coluna {c.column}, mudou depois da leitura")
            i = c.row - self.first
            while len(rows) <= i:
                rows.append([""] * len(self.header))
                copied.add(len(rows) - 1)
            if i not in copied:
                copied.add(i)
                rows[i] = list(rows[i]) + [""] * (len(self.header) - len(rows[i]))
            rows[i][c.col - 1] = c.after
        out = Home(self.header, rows, self.first, self._formulas, self.halfway, self.timed, self.script)
        out.dados, out.bare = self.dados, self.bare
        out.filter_lost, out.below = self.filter_lost, self.below
        return out


def plan(home: Home, maps: list[MapOut], yes=(), hold=None, around=(), marked=(), fresh=(), times=None) -> list[MapPlan]:
    """O plano de cada mapa, na ordem de ``maps``: as mesmas regras (e os mesmos argumentos) de ``oficial.plan``.

    ``fresh``: as posições dos mapas em que ele respondeu que a linha começada não é a deles (``NEW_LINE``): entram numa
    linha nova. ``marked`` (os de vídeo marcado como scrim nova) não muda nada aqui: a procura pelo link e pelo dia vem
    sempre antes, e o mapa que já está na tabela só completa o que falta."""
    return _HomePlanner(home, list(maps), set(yes), hold, around, marked, fresh, times).run()


# --------------------------------------------------------------------------
# A tabela em ordem
# --------------------------------------------------------------------------

def order(home: Home, ours=(), new=()) -> tuple[list[int], str]:
    """(o número de hoje da linha que fica em cada lugar da tabela, de cima para baixo; por que não dá para ordenar, "" se dá).

    ``new``: as linhas que este envio pôs agora; ``ours``: as de um envio de antes (``enviado_homepage.csv``), que podem ter
    ficado no fim. Só mudam de lugar as do fim da tabela que são de uma dessas duas; a linha que ele digitou, nunca."""
    lines, ours = home.blocks, {*ours, *new}
    cut = len(lines)
    while cut and lines[cut - 1].start in ours:
        cut -= 1
    # (a de um envio de antes que já está no lugar fica onde está)
    while cut < len(lines) and lines[cut].start not in new and (
            not cut or lines[cut].date and lines[cut - 1].date and lines[cut].date <= lines[cut - 1].date):
        cut += 1
    same = [x.start for x in lines]
    fixed, moving = list(lines[:cut]), lines[cut:]
    if not moving:
        down = any(a.date and b.date and a.date < b.date for a, b in zip(lines, lines[1:]))
        at = next((x for x in lines if x.start in new), None) if down else None
        return same, f"há linhas suas embaixo da linha {at.start}" if at else ""
    if bare := next((x for x in lines if x.date is None), None):
        return same, f"a linha {bare.start} está sem o dia"
    if wrong := next((b for a, b in zip(fixed, fixed[1:]) if a.date < b.date), None):
        return same, (f"a tabela já não estava da data mais nova para a mais antiga (veja a linha {wrong.start}). Ordene pelo DAY e "
                      f"envie de novo")
    for line in moving:
        fixed.insert(_place(fixed, line), line)
    out = [x.start for x in fixed]
    moved = [row for row, was in zip(out, same) if row != was]
    if odd := next((row for row in moved if row in home.timed), None):
        return same, f"o DAY da linha {odd} tem uma hora junto com a data"
    if odd := next((row for row in moved if home.locked(row, home.columns["day"])), None):
        return same, f"o DAY da linha {odd} vem de uma fórmula"
    return out, ""


def _place(lines: list[Line], line: Line) -> int:
    """O lugar da linha entre as outras: junto dos mapas do mesmo vídeo, com o último jogado em cima; senão em cima dos mapas do
    mesmo time no dia; senão em cima do dia; senão antes do primeiro dia mais antigo."""
    day = [i for i, x in enumerate(lines) if x.date == line.date]
    for video, second in line.links:
        there = [(i, t) for i in day for v, t in lines[i].links if v == video]
        if there:
            before = [i for i, t in there if t <= second]
            return min(before) if before else max(i for i, _ in there) + 1
    team = [i for i in day if _same(lines[i].team, line.team)]
    if team or day:
        return min(team or day)
    return next((i for i, x in enumerate(lines) if x.date < line.date), len(lines))


def sent_before(home: Home, lines) -> set[int]:
    """As linhas da tabela que um envio de antes pôs inteiras. ``lines``: as do ``enviado_homepage.csv`` (dicionários com os
    títulos dele). A linha tem que continuar com o dia, o time, o mapa e o link que foram gravados: a que ele mudou é dele. A que
    saiu num "Desfazer" também não conta."""
    groups: dict[tuple, dict[str, str]] = {}
    for x in lines:
        name = _TITLES.get(_plain(x.get("coluna") or ""))
        undone = (x.get("situação") or "").startswith("desfeito")
        was, now = (x.get("depois"), x.get("antes")) if undone else (x.get("antes"), x.get("depois"))
        if name in ("day", "team", "map", "link") and not (was or ""):
            groups.setdefault((x.get("quando"), x.get("linha"), undone), {})[name] = (now or "").removeprefix("'")
    whole = set()
    for (*_, undone), g in sorted(groups.items(), key=lambda x: str(x[0][0] or "")):
        if {"day", "team", "map"} <= g.keys():
            line = (g["day"], _plain(g["team"]), canonical_map(g["map"]), _link(g.get("link", "")))
            whole = whole - {line} if undone else whole | {line}
    return {x.start for x in home.blocks if x.date and x.key
            and (x.date.isoformat(), _plain(x.team), x.key, x.links[0] if x.links else None) in whole}


# --------------------------------------------------------------------------
# Os valores, como ele escreve
# --------------------------------------------------------------------------

def _ban(value) -> str:
    """O ban em minúsculas; "" para o que não é um código de operador, "-" ou "?"."""
    text = _text(value).lower()
    return text if _BAN_RE.fullmatch(text) else ""


def _score(value) -> str:
    """"7 X 5" -> "7x5"; "" para o que não é um placar."""
    m = re.fullmatch(r"(\d{1,2})\s*[xX-]\s*(\d{1,2})", _text(value))
    return f"{int(m.group(1))}x{int(m.group(2))}" if m else ""


def scores(out: MapOut) -> tuple[dict[str, str], list[str]]:
    """({"atk": "3x3", "def": "4x2", "result": "7x5"}, o que falta). Sempre o nosso time primeiro. Um round sem W/L ou
    fora da conta deixa o placar em branco: ele digita o certo, e não corrige um errado. O mapa que para antes do round
    12 também: ou acabou ali, ou o fim dele não está no vídeo."""
    rounds = sorted(out.rounds, key=lambda r: r.round)
    missing = sorted(set(range(1, rounds[-1].round + 1)) - {r.round for r in rounds})
    if missing:
        return {}, [f"placar em branco: o programa não tem o resultado {_of_rounds(missing)}"]
    unread = [r.round for r in rounds if not r.result]
    if unread:
        return {}, [f"placar em branco: W/L {_of_rounds(unread)} não lido"]
    found, notes = {}, []
    if len(rounds) == BLOCK:
        found["result"] = _count(rounds)
    else:
        notes.append(f"RESULT em branco: o programa só tem {len(rounds)} rounds ({_count(rounds)}); confira se o mapa "
                     f"acabou aí")
    sideless = [r.round for r in rounds if not r.side]
    if sideless:
        return found, [*notes, f"ATK e DEF em branco: lado {_of_rounds(sideless)} não lido"]
    for side, name in (("Ataque", "atk"), ("Defesa", "def")):
        half = [r for r in rounds if r.side == side]
        if len(half) == BLOCK // 2:
            found[name] = _count(half)
        elif half:
            notes.append(f"{_NAMES[name]} em branco: o programa tem {len(half)} rounds desse lado ({_count(half)}), e não 6")
    return found, notes


def _count(rounds) -> str:
    return f"{sum(r.result == 'W' for r in rounds)}x{sum(r.result == 'L' for r in rounds)}"


def start_of(out: MapOut) -> tuple[str, int] | None:
    """(id do vídeo, segundo) do começo do mapa: o do primeiro round que está no vídeo; None sem link."""
    return next((x for r in sorted(out.rounds, key=lambda r: r.round) if r.in_video and (x := _link(r.url))), None)


def _url(start: tuple[str, int]) -> str:
    """O link do vídeo no começo do mapa, do segundo 1 para cima."""
    return f"https://www.youtube.com/watch?v={start[0]}&t={max(start[1], FIRST_SECOND)}s"


def bans_missing(team: str, day: dt.date, name: str, there: _Round) -> str:
    """O aviso dos bans que não apareceram na "Dados das Taticas", com o time, o dia e o mapa como estão nas duas abas."""
    return (f"os bans da Dados ainda não apareceram para {name} {_day_text(day)}: confira se time, dia e mapa estão escritos "
            f'igual nas duas abas (na Homepage: "{team}", {_day_text(day)}, "{name}"; na {DADOS_TAB}: "{there.team}", '
            f'{_day_text(there.date)}, "{there.map}")')


def _bans_agree(a, b) -> tuple[int, int]:
    """(bans iguais, bans comparados), só dos que os dois lados sabem."""
    both = [(x, y) for x, y in zip(a, b) if x not in ("", NO_READ) and y not in ("", NO_READ)]
    return sum(x == y for x, y in both), len(both)


def _same_bans(line: Line, bans) -> bool:
    """É a mesma partida pelos bans? (no mesmo mapa e no mesmo dia, ou quase)"""
    agree, compared = _bans_agree(line.bans, bans)
    return compared >= BANS_SURE and compared - agree <= BANS_WRONG


def _differ(a, b) -> bool:
    """São os bans de duas partidas diferentes?"""
    agree, compared = _bans_agree(a, b)
    return compared >= BANS_OTHER and 2 * agree < compared


def _other_bans(line: Line, bans) -> bool:
    """Os bans dizem que é outra partida?"""
    return _differ(line.bans, bans)


# --------------------------------------------------------------------------
# Qual linha é a do mapa
# --------------------------------------------------------------------------

class _HomePlanner(_Planner):
    SAME_PLACE = "na mesma linha"

    def _still(self, why: str, alone: MapPlan, p: MapPlan) -> str:
        """Se a linha da dúvida ficou para outro mapa, a pergunta passa a ser a da linha que ele vê agora."""
        moved = alone.rows and alone.kind != "novo" and p.rows != alone.rows
        there = self.used.get(alone.rows[0]) if moved else None
        if why == CHOOSE or not there:
            return why
        other = "outro " if canonical_map(there[0].map) == canonical_map(p.out.map) else ""
        return (f"a linha {alone.rows[0]} ficou para o {other}{self._map_name(there[0].map)[0]}: este mapa entra "
                f"{'numa linha nova' if p.kind == 'novo' else f'na linha {p.rows[0]}'}?")

    def _writable(self) -> set[int]:
        return set(self.sheet.columns.values())

    def _group(self, col: int) -> list[int]:
        return [col]

    def _one(self, out: MapOut) -> MapPlan:
        latest = self._latest(out.opponent) if out.opponent else None
        team = latest.team if latest else out.opponent
        name, listed = self._map_name(out.map)
        label = _label(team, out.date, name)
        why, self._beside, self._asks_begun = _outside(out), False, ""
        if why:
            return MapPlan(out, out.video if out.problem else label, None, "fora", notes=[why])
        bans = tuple(_ban(v) for v in out.bans) if out.bans else ("",) * 12
        notes: list[str] = []
        line, kind, doubts = self._by_link(out, bans, notes)
        known, soft = latest is not None, ""
        theirs, asked = self._from_dados(out, team)
        if theirs and (line is None or not line.team):
            team, known, soft = theirs, True, asked
        elif line is None or not line.team:
            team, known, soft = self._team(out, team, known, bans)
        if line is None:
            odd = doubts
            line, kind, doubts = self._by_day(out, team, bans, notes)
            seen = self.shown.get(id(out))
            if line is None and kind == "novo" and seen and seen not in self.used:       # (o sim foi para esta linha)
                line, kind, doubts = next(x for x in self.sheet.blocks if x.start == seen), "existente", []
            if line is None and kind == "fora":
                return MapPlan(out, label, None, "fora", notes=[*notes, *doubts])
            if line is None:
                doubts = odd + doubts
        if soft and not (line and _same_bans(line, bans)):
            doubts.append(soft)
        if line and not any(line.bans) and any(
                x is not line and x.key in ("", canonical_map(out.map)) and _same_bans(x, bans) and _same(team, x.team)
                and (not x.date or abs((x.date - dt.date.fromisoformat(out.date)).days) <= 1) for x in self.sheet.blocks):
            doubts.append(f"esta partida já está em outra linha, com os mesmos bans: preencho a linha {line.start} também?")
        if team and not known and not (line and line.team):
            doubts.append(f'o time "{_safe_text(team)}" nunca apareceu na Homepage, e é com esse nome que ele entra')
        if not listed and not (line and line.map):
            doubts.append(f'o mapa "{name}" não está na lista de mapas da planilha')
        row = line.start if line else self.sheet.next_free
        if kind == "novo" and (last := self._stray(row)):
            notes.append(f"há alguma coisa escrita embaixo do último mapa (até a linha {last}): a linha nova ficou depois")
        if theirs and not (line and line.team) and latest and latest.team != theirs:
            notes.append(f'o time vai como "{_safe_text(theirs)}", igual ao bloco da {DADOS_TAB}, para os bans aparecerem lá '
                         f'(as outras linhas da Homepage dizem "{latest.team}")')
        elif theirs and not (line and line.team) and not asked and not _same(out.opponent, theirs):
            notes.append(f'o time vai como "{_safe_text(theirs)}", igual ao bloco da {DADOS_TAB} (o título do vídeo diz '
                         f'"{_safe_text(out.opponent)}")')
        if line:
            team, name = line.team or team, line.map or name
        day = line.date if line and line.date else dt.date.fromisoformat(out.date)
        p = MapPlan(out, _label(team, day, name), (row, row), kind, notes=notes)
        p.confirm = "; ".join(dict.fromkeys(doubts))
        spelled = line and theirs and line.team and line.team.casefold() != theirs.casefold() and _same(line.team, theirs)
        if spelled and self._bans_lost(line, day):
            self._clash(p, row, "team", "TEAM", line.team, theirs, theirs)
        self._write(p, row, {"day": day.isoformat(), "team": _safe_text(team), "map": _safe_text(name)}, bans)
        # (a linha do dia vizinho pode estar cheia e ser de outra partida: a pergunta continua, por causa da linha nova)
        if p.confirm and not p.fills and not p.clashes and not self._beside:
            p.notes.insert(0, p.confirm)         # não há o que gravar: nada a perguntar
            p.confirm = ""
        if p.confirm and (kind == "reservado" or self._beside):
            p.fresh = NEW_LINE
        name_new = f'o time "{_safe_text(team)}" nunca apareceu na Homepage, e é com esse nome que ele entra'
        if p.confirm and (kind == "reservado" and p.confirm == _BARE.format(row, " e o time") or p.confirm == name_new):
            p.same = f"{kind}; {_plain(team)}"
        elif p.confirm and p.confirm == self._asks_begun:       # (uma pergunta só para os mapas do vídeo)
            p.same = f"{p.confirm}; {_plain(team)}"
        return p

    def _from_dados(self, out: MapOut, team: str) -> tuple[str, str]:
        """(o time como o bloco deste dia e mapa da "Dados das Taticas" o escreve, a dúvida do nome). ("", "") se ela não foi
        lida, se não tem o mapa nesse dia ou se tem mais de um time que pode ser: aí vale o nome que a Homepage já usa."""
        dados, start = self.sheet.dados, start_of(out)
        there, proven = dados.teams(dt.date.fromisoformat(out.date), canonical_map(out.map),
                                    start[0] if start else "") if dados and out.opponent else ([], False)
        same = [t for t in there if _same(team, t) or _same(out.opponent, t)]
        if same:
            return same[0], ""
        if len(there) == 1:              # (com os links deste vídeo no bloco de lá, ele já disse que é esta partida)
            return there[0], "" if proven else (
                f'o adversário do título ("{out.opponent}") não é o da {DADOS_TAB} nesse dia e mapa ("{there[0]}"): a linha '
                f"entra com o nome de lá")
        return "", ""

    def _bans_lost(self, line: Line, day: dt.date) -> bool:
        """O mesmo time escrito de dois jeitos: a fórmula dos bans da "Dados das Taticas" compara o texto, e eles não aparecem lá?"""
        found = self.sheet.dados.bans(day, line.key, line.team)
        return found is not None and not found[0]

    def _to_new_line(self, out: MapOut) -> bool:
        """Ele respondeu que a linha começada não é deste mapa? (``_Planner.fresh``: a 2ª saída da pergunta)"""
        return id(out) in self.fresh

    def _by_link(self, out: MapOut, bans, notes: list[str]) -> tuple[Line | None, str, list[str]]:
        """A linha que já tem o link deste vídeo neste ponto: é ela, seja qual for o time ou o dia escritos. A de outro
        mapa só com os bans deste; senão é um link colado na linha errada, e fica a dúvida para o mapa que for novo."""
        ours, key = start_of(out), canonical_map(out.map)
        found = [(min(abs(t - ours[1]) for v, t in line.links if v == ours[0]), line) for line in self._lines(out)
                 # (o link sem o tempo, t = 0, não diz qual dos mapas do vídeo é: só vale para a linha deste mapa)
                 if any(v == ours[0] and abs(t - ours[1]) <= LINK_FAR_S and (t or line.key in ("", key))
                        for v, t in line.links)
                 and not self._other_map_here(line, out) and not self._of_namesake(line, out, bans)] if ours else []
        if not found:
            return None, "", []
        _, line = min(found, key=lambda x: (x[1].key != key, x[0]))
        if line.key and line.key != key:
            name = self._map_name(out.map)[0]
            doubt = (f"a linha {line.start} ({line.map}) tem o link deste mesmo ponto do vídeo, e o programa leu {name}: "
                     f"o nome do mapa está certo?")
            if _same_bans(line, bans):
                return line, "existente", [doubt]
            return None, "", [f"{doubt} Se marcar, o {name} entra na linha dele"]
        if line.date and line.date.isoformat() != out.date:
            notes.append(f"o dia da Homepage é {_day_text(line.date)} e o do vídeo {_day_text(out.date)}: o link é o "
                         f"mesmo")
        return line, "existente", []

    def _team(self, out: MapOut, team: str, known: bool, bans) -> tuple[str, bool, str]:
        """(o time como a planilha escreve, se ela o conhece, a dúvida do nome)."""
        if known or not out.opponent:
            return team, known, ""
        key = canonical_map(out.map)
        by_day = self._day_opponents(out).get(key)
        there = [x for x in self.sheet.blocks if by_day and str(x.date) == out.date and x.key == key and _same(by_day, x.team)]
        # (com outros bans em todas, é a partida de outro time, no mesmo dia e no mesmo mapa)
        if by_day and not (there and all(_other_bans(x, bans) for x in there)):
            return by_day, True, (f'o adversário do título ("{out.opponent}") não é o da planilha ("{by_day}"): casou '
                                  f"pelo dia e pelo mapa")
        alike = self._alike(out)
        if alike:
            return alike, True, f'o adversário do título ("{out.opponent}") não está na planilha: parece ser "{alike}"'
        return team, False, ""

    def _by_day(self, out: MapOut, team: str, bans, notes: list[str]) -> tuple[Line | None, str, list[str]]:
        """(linha, "existente"/"reservado"/"novo"/"fora", dúvidas) pelo dia, pelo mapa e pelo time."""
        day = dt.date.fromisoformat(out.date)
        key, name = canonical_map(out.map), self._map_name(out.map)[0]
        same_map = [x for x in self._lines(out) if x.key == key and x.date and not self._elsewhere(x, out, bans)]
        today = [x for x in same_map if x.date == day]
        if not team:
            return self._without_opponent(out, today, bans, name)
        here = [x for x in today if not x.team or _same(team, x.team)]
        score = scores(out)[0].get("result")
        beside = [x for x in same_map if abs((x.date - day).days) == 1 and _same(team, x.team)]
        if not any(_same_bans(x, bans) for x in here):       # (antes da do dia: ele pôs a partida noutro dia, ou sem o dia)
            sure = [x for x in beside if _same_bans(x, bans) and (
                not score or x.result in ("", score) or self._from_this_video(x, out))]
            if len(sure) == 1:
                notes.append(f"o dia da Homepage é {_day_text(sure[0].date)} e o do vídeo {_day_text(day)}: os bans batem")
                return sure[0], "existente", []
            begun = [x for x in self._lines(out) if x.key in ("", key) and not (x.date and x.key) and _same_bans(x, bans)
                     and (not x.date or x.date == day) and (not x.team or _same(team, x.team))
                     and not self._elsewhere(x, out, bans)]
            if begun:
                line = begun[0]
                what = " e ".join(w for w, has in (("o dia", line.date), ("o mapa", line.key), ("o time", line.team)) if not has)
                return line, "existente", [f"a linha {line.start} tem estes mesmos bans, sem {what}: é esta partida?"]
        chosen = self._choose(here, out, bans) if here else (None, "", [])
        if chosen[0]:
            return chosen
        others = [x for x in today if _same_bans(x, bans)]
        if len(others) == 1:
            return others[0], "existente", [f'o adversário do título ("{out.opponent}") não é o da planilha '
                                            f'("{others[0].team}"): casou pelo dia, pelo mapa e pelos bans']
        if here:
            return chosen
        # A linha que ele só começou pode ser de outra scrim do dia (analista, 28/12): é dele a palavra, com as duas saídas
        bare = [x for x in self._lines(out) if x.date == day and not x.map and (not x.team or _same(team, x.team))
                and not any(x.bans) and not x.result and not self._elsewhere(x, out, bans)
                and not self._opens_far(x, out)] if not self._to_new_line(out) else []
        if bare:
            line = min(bare, key=lambda x: self._from_other_video(x, out))
            if self._from_other_video(line, out):
                return line, "reservado", [f"a linha {line.start} está começada com o link de outro vídeo: é deste mapa?"]
            return line, "reservado", [_BARE.format(line.start, " e o time" if line.team else "")]
        dateless = [x for x in self._lines(out) if x.key == key and not x.date and _same(team, x.team)
                    and not _other_bans(x, bans) and not self._elsewhere(x, out, bans)]
        if dateless:
            line = dateless[0]
            return line, "existente", [f"a linha {line.start} tem {name} contra {line.team} sem o dia: é esta partida?"]
        near = [x for x in beside if x.start in self.his and x.start not in self.used and not _other_bans(x, bans)
                and (not score or x.result in ("", score))] if not self._to_new_line(out) else []
        if near:
            line, self._beside = near[0], True
            more = f" (a linha {near[1].start} também tem)" if len(near) > 1 else ""
            return line, "existente", [f"a linha {line.start} tem {name} contra {line.team} em {_day_text(line.date)}, e o vídeo é de "
                                       f"{_day_text(day)}{more}: é a deste mapa?"]
        doubts = []
        if any(x.date == day and x.key == key and _same(team, x.team) for x in self.sheet.blocks):
            doubts.append(f"a Homepage já tem {name} contra {team} em {_day_text(day)}, de outro ponto do vídeo: é outra "
                          f"partida?")
        # (a linha que este envio ainda vai criar muda de número com o que ele marcar: a pergunta não fala dela)
        doubts += [(f"a linha {x.start} tem" if x.start in self.his else "você também está enviando") +
                   f" {name} contra {x.team} em {_day_text(x.date)}, um dia de diferença: é outra partida?"
                   for x in beside if not _other_bans(x, bans) and not self._to_new_line(out)]
        doubts += [f'a linha {x.start} tem {name} nesse dia contra "{x.team}", ainda sem os bans para comparar: o adversário '
                   f"do título está certo?" for x in today if _bans_agree(x.bans, bans)[1] < BANS_OTHER
                   and not (x.result and self._from_other_video(x, out))]           # (a linha completa de outra scrim do dia)
        # (a linha que ele começou de outro jeito: com o placar e sem o mapa, só com o time, com o mapa que ninguém conhece)
        begun = [f"a linha {x.start} está começada ({_safe_text(x.team) or 'sem o time'}, "
                   f"{'mapa ' + _safe_text(x.map) if x.map else 'sem o mapa'}): é outra partida?"
                   for x in self._lines(out) if self._begun(x, out, team, day, bans)]
        self._asks_begun = "; ".join(begun)
        doubts += begun
        # a mesma partida com outro dia na planilha: tudo igual (9 ou 10 bans iguais acontece em jogos diferentes)
        for x in same_map:
            agree, compared = _bans_agree(x.bans, bans)
            if (compared >= BANS_SURE and agree == compared and score and x.result == score and _same(team, x.team)
                    and x not in beside):
                doubts.append(f"a linha {x.start} ({_label(x.team, x.date, x.map)}) tem os mesmos bans e o mesmo placar: "
                              f"pode ser a mesma partida")
        return None, "novo", doubts

    def _begun(self, line: Line, out: MapOut, team: str, day: dt.date, bans) -> bool:
        """É uma linha dele, ainda sem um mapa conhecido, que pode ser a desta partida? (com os bans de outra, ou com o link de outro
        vídeo e outro placar, não é)"""
        return (line.start in self.his and line.start not in self.used and not _other_bans(line, bans)
                and canonical_map(line.map) not in MAPS.values() and line.date in (None, day)
                and bool(line.team or line.date) and (not line.team or _same(team, line.team))
                and not self._to_new_line(out)
                and not (self._from_other_video(line, out) and line.result != scores(out)[0].get("result"))
                and not self._opens_far(line, out) and not self._elsewhere(line, out, bans))

    def _from_this_video(self, line: Line, out: MapOut) -> bool:
        ours = start_of(out)
        return bool(ours) and any(v == ours[0] for v, _ in line.links)

    def _from_other_video(self, line: Line, out: MapOut) -> bool:
        return bool(line.links) and not self._from_this_video(line, out)

    def _opens_far(self, line: Line, out: MapOut) -> bool:
        """O link da linha, ainda sem o mapa, abre outro mapa deste vídeo, ou outro vídeo deste envio que não tem este
        mapa (a scrim em duas partes)?"""
        ours = start_of(out)
        times = [t for v, t in line.links if ours and v == ours[0]]
        if times:
            return all(t and abs(t - ours[1]) > WRONG_LINK_S for t in times)
        maps = {canonical_map(m.map) for m in self.maps if (x := start_of(m)) and any(x[0] == v for v, _ in line.links)}
        return bool(maps) and canonical_map(out.map) not in maps

    def _stray(self, row: int) -> int:
        """A última linha com alguma coisa solta entre o último mapa e a linha nova (0 = nenhuma)."""
        maps = [x.start for x in self.original.blocks if x.date and x.key]
        loose = [n for n in range(max(maps, default=self.sheet.first - 1) + 1, row) if n not in self.used]
        return loose[-1] if loose else 0

    def _elsewhere(self, line: Line, out: MapOut, bans) -> bool:
        """A linha é de outro mapa DESTE vídeo? (outro mapa deste envio já ficou com ela; ou o link dela abre o vídeo
        longe daqui e o vídeo tem dois mapas com este nome, ou os bans são outros)"""
        if self._other_map_here(line, out) or self._of_namesake(line, out, bans):
            return True
        ours = start_of(out)
        # (o link sem o tempo, t = 0, não diz qual dos mapas do vídeo é)
        if not ours or not line.links or not all(v == ours[0] and t and abs(t - ours[1]) > LINK_FAR_S
                                                 for v, t in line.links):
            return False
        key = canonical_map(out.map)
        return _other_bans(line, bans) or any(
            m is not out and canonical_map(m.map) == key and _other_match(m, out) and (x := start_of(m))
            and x[0] == ours[0] and abs(x[1] - ours[1]) > LINK_FAR_S for m in self.maps)

    def _of_namesake(self, line: Line, out: MapOut, bans) -> bool:
        """A linha é de outro mapa deste envio com o mesmo nome (o mapa jogado duas vezes no dia)? Tem os bans dele, ou,
        ainda sem os bans, o link do vídeo dele."""
        others = [(tuple(_ban(v) for v in m.bans), start_of(m)) for m in self.maps
                  if m is not out and m.bans and canonical_map(m.map) == canonical_map(out.map)]
        others = [x for x in others if _differ(x[0], bans)]              # (a mesma partida em dois vídeos não conta)
        if any(line.bans):
            return _other_bans(line, bans) and any(_same_bans(line, theirs) for theirs, _ in others)
        return self._from_other_video(line, out) and any(
            start and v == start[0] and (not t or abs(t - start[1]) <= LINK_FAR_S)
            for _, start in others for v, t in line.links)

    def _without_opponent(self, out: MapOut, today, bans, name: str) -> tuple[Line | None, str, list[str]]:
        sure = [x for x in today if _same_bans(x, bans)]
        found = sure if len(sure) == 1 else today
        if len(found) != 1:
            why = "tem mais de um" if found else "não tem"
            return None, "fora", [f"o título do vídeo não diz o adversário, e a Homepage {why} {name} em "
                                  f"{_day_text(out.date)}"]
        doubts = [] if sure else [f'o título do vídeo não diz o adversário: casou pelo dia e pelo mapa com '
                                  f'"{found[0].team}"']
        return found[0], "existente", doubts

    def _choose(self, lines: list[Line], out: MapOut, bans) -> tuple[Line | None, str, list[str]]:
        """A linha certa entre as do mesmo dia, mapa e time: a dos bans que batem."""
        sure = [x for x in lines if _same_bans(x, bans)]
        if len(sure) == 1:
            return sure[0], "existente", []
        score = scores(out)[0].get("result")
        rest = [x for x in lines if not _other_bans(x, bans)
                or self._from_this_video(x, out) and (not score or x.result in ("", score))]
        if not rest:
            line = lines[0]
            where = f"a linha {line.start}" if line.start in self.his else "outro vídeo deste envio"
            return None, "novo", [f"{where} já é deste dia, mapa e time, com outros bans: é outra partida?"]
        if len(rest) > 1:
            best = max(rest, key=lambda x: (_bans_agree(x.bans, bans)[0], -x.start))
            rows = " e ".join(str(x.start) for x in rest)
            return best, "existente", [f"a Homepage tem mais de uma linha deste mapa no dia ({rows}): escolhi a "
                                       f"{best.start}"]
        line = rest[0]
        if (self._from_other_video(line, out) and _bans_agree(line.bans, bans)[1] < BANS_OTHER
                and not (score and line.result == score)):
            other = " (se for outra, a linha dela você digita)" if score and line.result else ""
            return line, "existente", [f"a linha {line.start} tem o link de outro vídeo, e ainda não tem os bans para "
                                       f"comparar: é a mesma partida?{other}"]
        return line, "existente", []

    # ---------------------------------------------------------------- as células

    def _write(self, p: MapPlan, row: int, keys: dict[str, str], bans) -> None:
        home = self.sheet
        self.locked: dict[str, None] = {}
        found, missing = scores(p.out)
        for name, value in keys.items():
            if not _has(home.get(row, name)) and value:
                self._fill(p, row, name, value)
        for name, what in (("atk", "ATK"), ("def", "DEF"), ("result", "RESULT")):
            self._simple(p, row, name, what, found.get(name, ""), _score)
        if not all(_has(home.get(row, n)) for n in ("atk", "def", "result")):
            p.notes += missing
        self._bans(p, row, bans)
        self._vod(p, row)
        self._tags(p, row, _text(home.get(row, "team")) or keys["team"], keys["day"])
        if self.locked:
            p.notes.append(f"não escrevi em {', '.join(self.locked)}: a célula tem uma fórmula")

    def _bans(self, p: MapPlan, row: int, bans) -> None:
        if not any(v not in ("", NO_READ) for v in bans):
            if not any(_has(self.sheet.get(row, b)) for b in BANS):
                p.notes.append("os bans deste mapa não foram lidos")
            return
        unread = []
        for i, value in enumerate(bans):
            theirs = _text(self.sheet.get(row, BANS[i]))
            if value in ("", NO_READ):
                if not theirs:
                    self._fill(p, row, BANS[i], NO_READ)
                    unread.append(_NAMES[BANS[i]])
                continue                         # (o programa não viu, e a planilha já tem: fica o dela)
            self._simple(p, row, BANS[i], _NAMES[BANS[i]], value, _ban)
        if unread:
            p.notes.append(f'não deu para ver {len(unread)} ban{"s" if len(unread) > 1 else ""}, que '
                           f'{"vão" if len(unread) > 1 else "vai"} como "?": {", ".join(unread)}')

    def _tags(self, p: MapPlan, row: int, team: str, day: str) -> None:
        """O Tier e a Region do time no dia do jogo. A coluna que não existe e a célula com fórmula ficam como estão."""
        for name, what in (("tier", "Tier"), ("region", "Region")) if self.times and self.sheet.takes_tags else ():
            col = self.sheet.columns.get(name)
            if not col or self.sheet.locked(row, col):
                continue
            ours, value = self.times.value(name, team, dt.date.fromisoformat(day)), self.sheet.cell(row, col)
            if not ours:
                if not _has(value):
                    p.notes.append(tag_unknown(what, team))
            elif not _has(value):
                self._fill(p, row, name, ours)
            elif not (_same_tier(value, ours) if name == "tier" else _plain(_text(value)) == _plain(ours)):
                self._clash(p, row, name, what, _text(value), str(ours), ours)

    def _vod(self, p: MapPlan, row: int) -> None:
        """O link do vídeo no começo do mapa. O de outro vídeo da mesma partida fica como está."""
        ours = start_of(p.out)
        value = self.sheet.get(row, "link")
        if ours is None:
            if not _has(value):
                p.notes.append("sem o link do vídeo")
            return
        url = _url(ours)
        if not _has(value):
            self._fill(p, row, "link", url)
            return
        theirs = [x for part in _text(value).split() if (x := _link(part))]
        here = [t for v, t in theirs if v == ours[0]]
        if here and min(abs(t - ours[1]) for t in here) > (WRONG_LINK_S if all(here) else LINK_FAR_S):
            self._clash(p, row, "link", "VOD LINK", _clock(here[0]), _clock(ours[1]), url)
        elif theirs and not here:
            p.notes.append("a linha tem o link de outro vídeo da partida: ficou como está")
        elif not theirs:
            self._clash(p, row, "link", "VOD LINK", _text(value), f"o vídeo em {_clock(ours[1])}", url)

    def _simple(self, p: MapPlan, row: int, name: str, what: str, ours: str, read) -> None:
        """Vazio preenche; diferente, sem contar maiúsculas nem espaços, é sobreposição."""
        value = self.sheet.get(row, name)
        if not ours:
            return
        if not _has(value):
            self._fill(p, row, name, ours)
        elif read(value) != ours:
            self._clash(p, row, name, what, _text(value), ours, ours)

    def _cell(self, row: int, name: str, after) -> Cell | None:
        col = self.sheet.columns[name]
        if self.sheet.locked(row, col):
            self.locked[_NAMES[name]] = None
            return None
        return Cell(row, col, self.sheet.header[col - 1], self.sheet.cell(row, col), after)

    def _fill(self, p: MapPlan, row: int, name: str, after) -> None:
        cell = self._cell(row, name, after)
        if cell:
            p.fills.append(cell)

    def _clash(self, p: MapPlan, row: int, name: str, what: str, theirs: str, ours: str, after) -> None:
        cell = self._cell(row, name, after)
        if cell is None:
            return
        start = start_of(p.out)
        video = self.origin.get((cell.row, cell.col))
        notes = [TAG_NOTE if cell.tag else "", f'preenchido agora pelo vídeo "{video}"' if video else ""]
        p.clashes.append(Clash(p.label, "", what, theirs[:60], ours, (cell,), _url(start) if start else "",
                               "; ".join(n for n in notes if n)))
