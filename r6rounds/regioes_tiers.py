"""Regiões e Tiers: o que o analista disse de cada time, com o dia em que passou a valer.

Pedido dele (30/12): uma aba com todos os times da planilha e, para cada um, o Tier e a região, cada um com uma data. O time que
era tier 1 e virou tier 2 tem dois períodos, e vale sempre o do DIA DO JOGO. Com isso o envio preenche sozinho o Tier (nas duas
abas) e a coluna Region da Homepage, se ela existir.

- Fica em ``regioes_tiers.json``, na pasta das configurações do programa: gravado à parte e trocado no fim, com a cópia da vez
  anterior (``.bak``). O arquivo que não abre nunca é regravado por cima.
- Os times saem da leitura da planilha (``seen_in``) ou são postos por ele (``Team.manual``). Nenhum está no código, e o posto à
  mão não entra no reconhecimento do título do vídeo.
- O jogo de antes do primeiro período, ou de time sem resposta, fica sem Tier e sem Region: nada é deduzido.

A janela é ``gui_regioes.py``; quem usa no envio são os planos de ``oficial.py`` e ``homepage.py`` (``tier`` e ``region``).
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from . import configuracao
from .oficial import MAX_TEXT, Cell, _day, _has, _placeholder, _plain, _safe_text, _same, _same_tier, _text

FILE = "regioes_tiers.json"
FORMAT = 1
TIERS = ("1", "2", "3")                      # os da lista fechada da coluna Tier
REGIONS = ("NA", "SA", "EU", "MENA", "APAC", "CN", "OCE")      # ("outra": o texto que ele escrever)
REGION_TEXT = 20                             # o maior nome de região
KINDS = ("tier", "region")
NAMES = {"tier": "Tier", "region": "Region"}
ALWAYS = "sempre"                            # como a janela mostra o período sem data
HISTORY_RUNS = 3                             # mais trocas de Tier que isto na planilha: ele é que diz
LOG_FILE = "tiers_e_regioes_preenchidos.csv"
LOG_HEADER = ("quando", "aba", "linha", "time", "dia", "mapa", "coluna", "antes", "depois", "situação")
WRITE_AT_ONCE = 400                          # células por gravação, nos jogos antigos


class TimesProblem(ValueError):
    """O que não deu certo, pronto para mostrar."""


@dataclass(frozen=True)
class Period:
    """Um valor e o dia em que passou a valer (None = desde sempre)."""

    since: dt.date | None
    value: str


@dataclass
class Team:
    name: str
    tier: list[Period] = field(default_factory=list)         # sempre do mais antigo para o mais novo
    region: list[Period] = field(default_factory=list)
    manual: bool = False                                     # posto por ele, e ainda não visto na planilha

    def periods(self, kind: str) -> list[Period]:
        return getattr(self, kind)

    def at(self, kind: str, day: dt.date) -> str:
        """O valor que valia nesse dia; "" se ele não disse."""
        return next((p.value for p in reversed(self.periods(kind)) if p.since is None or p.since <= day), "")

    def now(self, kind: str) -> str:
        """O do último período: é o que a janela mostra e o que separa os times por região."""
        return self.periods(kind)[-1].value if self.periods(kind) else ""

    def set_periods(self, kind: str, periods) -> None:
        """Troca todos os períodos. ``TimesProblem`` se dois começam no mesmo dia (não daria para saber qual vale)."""
        found = sorted((Period(p.since, clean(kind, p.value)) for p in periods), key=lambda p: p.since or dt.date.min)
        days = [p.since for p in found]
        if len(set(days)) < len(days):
            raise TimesProblem("há dois períodos sem data: diga o dia em que mudou" if days.count(None) > 1 else
                               "há dois períodos começando no mesmo dia")
        setattr(self, kind, found)

    def put(self, kind: str, value: str, since: dt.date | None = None) -> None:
        """Com o dia: passa a valer a partir dele. Sem o dia: corrige o período de agora (ou diz que sempre foi assim)."""
        old = self.periods(kind)
        if since is None:
            self.set_periods(kind, [*old[:-1], Period(old[-1].since if old else None, value)])
        else:
            self.set_periods(kind, [*(p for p in old if p.since != since), Period(since, value)])

    def move(self, kind: str, since: dt.date | None) -> None:
        """Troca o dia em que o último período começou. Ele continua sendo o último: ``TimesProblem`` se o dia não é depois do
        anterior."""
        *before, last = self.periods(kind)
        if before and (since is None or since <= (before[-1].since or dt.date.min)):
            raise TimesProblem(f'esse time já tem um período antes deste ({day_text(before[-1].since)}): a data tem que ser '
                               f'depois dele. Para mexer nos antigos, use o "Períodos..."')
        self.set_periods(kind, [*before, Period(since, last.value)])

    def story(self, kind: str) -> str:
        """Os períodos de antes do de agora, para mostrar: "tier 1 até 11/19/26"."""
        found = self.periods(kind)
        return ", ".join(f"{'tier ' if kind == 'tier' else ''}{p.value} até {day_text(after.since - dt.timedelta(days=1))}"
                         for p, after in zip(found, found[1:]))


def clean(kind: str, value) -> str:
    """O Tier ou a região como vai para a planilha. ``TimesProblem`` se não serve."""
    text = _safe_text(_text(value))
    if kind == "tier":
        if text not in TIERS:
            raise TimesProblem("o Tier é 1, 2 ou 3")
        return text
    known = next((r for r in REGIONS if _plain(r) == _plain(text)), "")
    if not known and (not _plain(text) or len(text) > REGION_TEXT or not re.match(r"[^\W\d_]", text)):
        raise TimesProblem(f"a região tem que começar com letra e ter até {REGION_TEXT} letras")
    return known or text


def read_day(text: str, today: dt.date | None = None) -> dt.date | None:
    """O dia que ele digitou, como na planilha: mês/dia/ano ("11/20/26", "11/20/2026", ou "11/20" para o último que passou).
    None = desde sempre. ``TimesProblem`` se não é um dia."""
    text = (text or "").strip().lower()
    if text in ("", ALWAYS):
        return None
    m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{4}|\d{2}))?", text)
    today = today or dt.date.today()
    try:
        month, day, year = int(m[1]), int(m[2]), m[3]
        if year:
            found = dt.date(int(year) + (2000 if len(year) == 2 else 0), month, day)
        else:
            found = next(d for y in (today.year, today.year - 1) if (d := dt.date(y, month, day)) <= today)
        if not 2000 <= found.year <= 2100:
            raise ValueError
    except (TypeError, ValueError, StopIteration):
        raise TimesProblem(f'não entendi a data "{text}": escreva mês/dia/ano, como na planilha (ex.: 11/20/26)') from None
    return found


def day_text(day: dt.date | None) -> str:
    return day.strftime("%m/%d/%y") if day else ALWAYS


class Times:
    """Os times e o que ele disse de cada um."""

    def __init__(self, teams=()):
        self.teams: list[Team] = list(teams)
        self.home_region: bool | None = None         # a Homepage tem a coluna Region? (None = ainda não foi lida)

    def __bool__(self) -> bool:
        """Ele já disse alguma coisa de algum time?"""
        return any(t.tier or t.region for t in self.teams)

    def find(self, name: str) -> Team | None:
        """O time com este nome: escrito igual ou, sem nenhum assim, o mesmo time com outro nome ("Team BDS" e "BDS")."""
        key = _plain(name)
        if not key:
            return None
        return next((t for t in self.teams if _plain(t.name) == key), None) or next(
            (t for t in self.teams if _same(t.name, name)), None)

    def tier(self, name: str, day: dt.date) -> int | None:
        team = self.find(name)
        value = team.at("tier", day) if team else ""
        return int(value) if value else None

    def region(self, name: str, day: dt.date) -> str:
        team = self.find(name)
        return team.at("region", day) if team else ""

    def value(self, kind: str, name: str, day: dt.date) -> int | str | None:
        """O que vai para a célula ("" ou None: ele não disse)."""
        return self.tier(name, day) if kind == "tier" else self.region(name, day)

    @property
    def regions(self) -> list[str]:
        """As regiões da lista: as de sempre e as que ele escreveu."""
        mine = {p.value for t in self.teams for p in t.region} - set(REGIONS)
        return [*REGIONS, *sorted(mine, key=str.lower)]

    def add(self, name: str) -> Team:
        """Um time novo, posto por ele. ``TimesProblem`` se ele já está na lista."""
        name = _safe_text(name)[:60].strip()
        if not _plain(name):
            raise TimesProblem("escreva o nome do time, como na planilha")
        if old := self.find(name):
            raise TimesProblem(f'esse time já está na lista, como "{old.name}"')
        team = Team(name, manual=True)
        self.teams.append(team)
        return team

    def remove(self, team: Team) -> None:
        self.teams = [t for t in self.teams if t is not team]

    def learn(self, names, whole: bool = False) -> int:
        """Os times que a planilha tem (o mais recente primeiro). Devolve quantos são novos. ``whole``: a planilha foi lida
        inteira, e o que não está mais nela e não tem nada escrito sai."""
        here: list[Team] = []
        before = len(self.teams)
        for name in names:
            name = _text(name)[:MAX_TEXT]
            if not _plain(name) or _placeholder(name):
                continue
            team = self.find(name)
            if team is None:
                self.teams.append(team := Team(name))
            team.manual = False
            here.append(team)
        new = len(self.teams) - before
        if whole and here:
            self.teams = [t for t in self.teams if t.manual or t.tier or t.region or any(t is h for h in here)]
        return new

    # ---------------------------------------------------------------- o arquivo

    def as_json(self) -> dict:
        def told(periods) -> list:
            return [{"desde": p.since.isoformat() if p.since else "", "valor": p.value} for p in periods]

        return {"formato": FORMAT, "coluna_region": self.home_region, "times": [
            {"nome": t.name, "tier": told(t.tier), "regiao": told(t.region), "posto_a_mao": t.manual}
            for t in sorted(self.teams, key=lambda t: t.name.lower())]}

    @classmethod
    def from_json(cls, data) -> "Times":
        """``TimesProblem`` se não é o arquivo daqui."""
        try:
            if int(data["formato"]) > FORMAT:
                raise TimesProblem("o arquivo das regiões e tiers é de uma versão mais nova do programa")
            out = cls()
            for item in data["times"]:
                team = Team(str(item["nome"]), manual=bool(item.get("posto_a_mao")))
                for kind, key in (("tier", "tier"), ("region", "regiao")):
                    team.set_periods(kind, [Period(dt.date.fromisoformat(p["desde"]) if p["desde"] else None, p["valor"])
                                            for p in item[key]])
                out.teams.append(team)
            seen = data.get("coluna_region")
            out.home_region = seen if isinstance(seen, bool) else None
            return out
        except TimesProblem:
            raise
        except (TypeError, KeyError, ValueError, AttributeError) as exc:
            raise TimesProblem(f"o arquivo {FILE} está estragado ({type(exc).__name__})") from None


def path() -> Path:
    from . import gui            # a mesma pasta das configurações do programa

    return gui._config_path().with_name(FILE)


def load(file: Path | None = None) -> Times:
    """O que está guardado (vazio se não há nada). O arquivo estragado vira ``regioes_tiers_estragado.json`` e vale a cópia da
    vez anterior. ``TimesProblem`` se ele existe e não abre (outro programa segurando) ou é de uma versão mais nova: aí nada
    pode ser gravado por cima."""
    file = file or path()
    copy = file.with_name(file.name + ".bak")
    for place in (file, copy):
        try:
            text = configuracao.insistir(lambda place=place: place.read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue
        except (OSError, UnicodeDecodeError) as exc:
            if isinstance(exc, OSError):
                raise TimesProblem(f"não consegui abrir o arquivo das regiões e tiers ({type(exc).__name__})") from None
            text = ""
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        try:
            return Times.from_json(data)
        except TimesProblem as exc:
            if "mais nova" in str(exc):
                raise
            try:
                os.replace(place, place.with_name("regioes_tiers_estragado.json"))
            except OSError:
                raise exc from None
    return Times()


def save(times: Times, file: Path | None = None) -> None:
    """Grava à parte e troca no fim: uma queda no meio não perde nada. ``TimesProblem`` se não deu."""
    file = file or path()
    partial = file.with_name(file.name + ".tmp")
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        with partial.open("w", encoding="utf-8") as fh:
            json.dump(times.as_json(), fh, ensure_ascii=False, indent=1)
            fh.flush()
            os.fsync(fh.fileno())
        if file.exists():
            configuracao.insistir(lambda: shutil.copy2(file, file.with_name(file.name + ".bak")))
        configuracao.insistir(lambda: os.replace(partial, file))
    except OSError as exc:                   # (quem segura o arquivo costuma soltar logo: ``insistir``)
        raise TimesProblem(f"não consegui guardar as regiões e tiers neste computador ({type(exc).__name__})") from None


# --------------------------------------------------------------------------
# O que a planilha já diz
# --------------------------------------------------------------------------

def seen_in(*sheets) -> list[str]:
    """Os times das planilhas lidas (``oficial.Sheet``, ``homepage.Home``; None = não foi lida), do jogo mais recente para o
    mais antigo: vale o jeito de escrever mais novo."""
    found = [(b.date or dt.date.min, b.team) for sheet in sheets if sheet is not None for b in sheet.blocks if b.team]
    return list(dict.fromkeys(name for _, name in sorted(found, key=lambda x: x[0], reverse=True)))


def tier_of(value) -> str:
    """O Tier de uma célula ("2", 2.0, "Tier 2", "T2") -> "2"; "" para o resto."""
    m = re.fullmatch(r"(?:tier|t)?\s*([1-3])", _text(value), re.I)
    return m[1] if m else ""


def tiers_written(home, times: Times) -> tuple[dict[str, list[Period]], list[str]]:
    """Os períodos de Tier que saem do que ele já escreveu na Homepage, só dos times sem Tier aqui: {nome: períodos} e os times
    em que a planilha mistura demais para saber (ele é que diz). Só é usado se ele pedir."""
    days: dict[str, dict[dt.date, set[str]]] = {}
    col = home.columns.get("tier")
    for line in home.blocks if col else ():
        team = times.find(line.team) if line.team and line.date else None
        value = tier_of(home.cell(line.start, col))
        if team is not None and not team.tier and value:
            days.setdefault(team.name, {}).setdefault(line.date, set()).add(value)
    found, mixed = {}, []
    for name, by_day in sorted(days.items(), key=lambda x: x[0].lower()):
        runs: list[Period] = []
        for day, values in sorted(by_day.items()):
            if len(values) == 1 and (not runs or runs[-1].value not in values):
                runs.append(Period(day if runs else None, *values))
        if len(runs) > HISTORY_RUNS or any(len(v) > 1 for v in by_day.values()):
            mixed.append(name)
        else:
            found[name] = runs
    return found, mixed


# --------------------------------------------------------------------------
# Os jogos antigos, à parte do envio
# --------------------------------------------------------------------------

@dataclass
class OldGames:
    """O que dá para preencher nos jogos que já estão na planilha, só em célula vazia."""

    fills: list[tuple[str, str, str, str, Cell]] = field(default_factory=list)       # (aba, time, dia, mapa, célula)
    different: list[str] = field(default_factory=list)       # o que já está escrito e não bate com a aba: ninguém mexe
    unknown: list[str] = field(default_factory=list)         # os times de que ele ainda não disse

    def count(self, tab: str, title: str) -> int:
        return sum(1 for t, *_, c in self.fills if t == tab and _plain(c.title) in title)


def old_games(times: Times, home=None, sheet=None) -> OldGames:
    """Uma linha da Homepage por mapa (Tier e Region) e, na "Dados das Taticas", o Tier de cada round. A coluna que não existe,
    a célula com fórmula e a que já tem alguma coisa ficam como estão."""
    out, unknown, different = OldGames(), {}, {}
    known: dict[tuple, object] = {}              # (são milhares de rounds de poucos jogos)
    places = []
    if home is not None and home.takes_tags:
        places += [("Homepage", home, line.start, line.team, line.date, line.map) for line in home.blocks]
    if sheet is not None and "tier" in sheet.columns:
        places += [(sheet.tab, sheet, row, _text(sheet.get(row, "team")), _day(sheet.get(row, "date")), _text(sheet.get(row, "map")))
                   for row in range(sheet.first, sheet.last_filled + 1)]
    for tab, where, row, team, day, name in places:
        if not team or not day or not name or _placeholder(team) or _placeholder(name):
            continue
        for kind in KINDS:
            col = where.columns.get(kind)
            if not col or where.locked(row, col):
                continue
            if (kind, team, day) not in known:
                known[kind, team, day] = times.value(kind, team, day)
            ours, value = known[kind, team, day], where.cell(row, col)
            if not ours:
                if not _has(value):
                    unknown.setdefault(f"{team} ({NAMES[kind]})")
            elif not _has(value):
                out.fills.append((tab, team, day.isoformat(), name, Cell(row, col, where.header[col - 1], value, ours)))
            elif not same_tag(kind, value, ours) and not _placeholder(value):
                different.setdefault(f"{tab}, {team} {day_text(day)} {name}: {NAMES[kind]} {_text(value)} na planilha, {ours} aqui")
    out.unknown, out.different = sorted(unknown, key=str.lower), list(different)
    return out


def same_tag(kind: str, value, ours) -> bool:
    """A célula já diz o mesmo?"""
    return _same_tier(value, ours) if kind == "tier" else _plain(_text(value)) == _plain(str(ours))


def fill_old(jobs, folder, say=lambda _: None, stop=None, now=dt.datetime.now) -> tuple[int, list[str]]:
    """Grava os jogos antigos. ``jobs``: (cliente que leu a aba, as células dela). Devolve quantas entraram e o que não foi.
    Só entra o que continua vazio (o script confere cada célula e a linha dela na hora); a célula que a planilha não aceita sai
    da vez, e o resto vai. Tudo o que entrou fica anotado (``LOG_FILE``)."""
    from .oficial import titles
    from .oficial_envio import OficialError

    done, problems = 0, []
    for client, fills in jobs:
        todo, refused = list(fills), 0
        while todo:
            if stop is not None and stop.is_set():
                return done, [*problems, "o programa foi fechado no meio"]
            batch = todo[:WRITE_AT_ONCE]
            tab = batch[0][0]
            say(f"Jogos antigos, {tab}: faltam {len(todo)} células...")
            cells = [c for *_, c in batch]
            try:
                client.write(titles(cells), [(c.row, c.col, c.before, c.after) for c in cells])
            except OficialError as exc:
                named = {(row, col) for row, col, _ in exc.changed}
                bad = [f for f in batch if (f[-1].row, f[-1].col) in named]
                if (exc.code == "valor" or exc.undone) and not exc.unsure and bad:
                    refused += len(bad)
                    why = str(exc)
                    todo = [f for f in todo if f not in bad]
                    continue
                if exc.unsure:
                    append_log(folder, log_rows(batch, "sem certeza se foi", now()))
                problems.append(f"{tab}: {exc}. Clique de novo para o que falta")
                break
            done += len(batch)
            if not append_log(folder, log_rows(batch, "preenchida", now())):
                problems.append(f"não consegui anotar em {LOG_FILE} o que entrou")
            todo = todo[len(batch):]
        if refused:
            problems.append(f"{fills[0][0]}: a planilha não aceitou {refused} células ({why})")
    return done, list(dict.fromkeys(problems))


def log_rows(fills, status: str, now: dt.datetime) -> list[tuple]:
    return [(now.strftime("%Y-%m-%d %H:%M:%S"), tab, c.row, team, day, name, c.column, _text(c.before), _text(c.after), status)
            for tab, team, day, name, c in fills]


def append_log(folder, rows) -> bool:
    """Anota o que entrou em ``tiers_e_regioes_preenchidos.csv`` (não é o arquivo de um envio: o "desfazer" não o usa)."""
    from .oficial_envio import append_sent

    try:
        Path(folder).mkdir(parents=True, exist_ok=True)
    except OSError:
        return False
    return append_sent(folder, rows, LOG_FILE, LOG_HEADER)


def read_log(folder) -> list[dict]:
    with (Path(folder) / LOG_FILE).open(newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh, delimiter=";"))
