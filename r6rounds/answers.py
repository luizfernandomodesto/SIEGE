"""Gabaritos: conferir o resultado com a planilha de gabaritos do analista.

IMPORTANTE: a planilha só é lida DEPOIS que a análise do vídeo terminou, para
comparar e mostrar ACERTOU / ERROU. Ela nunca entra na análise (nem é passada
para ela): o programa não "aprende" nem tende para o gabarito.

Formato (um round por linha; títulos das colunas em qualquer ordem)::

    Team Name | Round Number | Mapa   | W OR L | Date
    FaZe      | 1            | Bank   | l      | 05/03/26
    FaZe      | 2            | Bank   | w      | 05/03/26

Round sem W/L é round sem gabarito (gabarito pela metade); mapa sem nenhum
W/L, partida sem gabarito. A data pode ser data do Excel ou texto (mês/dia/ano,
como "08/27/26"; dia/mês/ano se algum dia passar de 12; ou 2026-08-27).
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from xml.etree import ElementTree

from .links import _NS, _cell_position, _rels

ANSWERS_TYPES = [("Planilha de gabaritos", "*.xlsx *.xlsm *.csv *.tsv *.txt *.ods"), ("Todos os arquivos", "*.*")]

HIT, MISS = "ACERTOU", "ERROU"

# Títulos de coluna aceitos (sem acento, minúsculas, só letras e números).
_COLUMNS = {
    "opponent": ("teamname", "team", "time", "adversario", "oponente", "opponent", "equipe", "vs", "contra"),
    "round": ("roundnumber", "round", "rodada", "numerodoround"),
    "map": ("mapa", "map", "mapname", "nomedomapa"),
    "result": ("worl", "wl", "resultado", "result", "res", "vitoriaouderrota"),
    "date": ("date", "data", "dia", "matchdate"),
}

# Nomes de mapa: em inglês, abreviados e em português -> o nome que o programa usa.
_MAP_ALIASES = {
    "LABS": "Nighthaven Labs", "NIGHTHAVEN": "Nighthaven Labs", "NIGHTHAVENLABS": "Nighthaven Labs",
    "COVIL": "Lair", "BANCO": "Bank", "FRONTEIRA": "Border", "FORTALEZA": "Fortress", "CONSULADO": "Consulate",
    "CHALE": "Chalet", "ARRANHACEU": "Skyscraper", "PARQUETEMATICO": "Theme Park", "LITORAL": "Coastline",
    "COSTA": "Coastline", "CLUB": "Clubhouse", "CLUBE": "Clubhouse", "CASADECAMPO": "Clubhouse", "VILA": "Villa", "CANAL": "Kanal",
    "ESTADIO": "Stadium", "PLANICIESESMERALDA": "Emerald Plains", "CAFE": "Kafe", "KAFEDOSTOYEVSKY": "Kafe",
}


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", text.lower())


def canonical_map(name: str | None) -> str:
    """'Labs' / 'Nighthaven Labs' / 'Covil' -> mesmo nome."""
    from .scoreboard import MAPS

    key = _plain(name).upper()
    if not key:
        return ""
    return _MAP_ALIASES.get(key) or MAPS.get(key) or (name or "").strip()


# Times: nome usado nas planilhas -> como aparecem nos títulos das lives (e na
# planilha de gabaritos). Comparação sem maiúsculas, espaços nem pontuação.
TEAMS = {
    "SHOPIFY": ("SR", "SHOPIFY", "SHOPIFY REBELLION"),
    "PACKER": ("4F", "FF", "4FUN", "PACKER"),
    "FIVE FEARS": ("5F", "FIVE FEARS"),
    "CLOUD9": ("C9", "CLOUD9", "CLOUD 9"),
    "WILDCARD": ("WC", "WILDCARD", "WILD CARD"),
    "FALCONS": ("FLC", "FALCONS", "TEAM FALCONS"),
    "TEAM LIQUID": ("TL", "TEAM LIQUID", "LIQUID"),
    "DARKZERO": ("DZ", "DARKZERO", "DARK ZERO"),
    # nas planilhas sai "DARKZERO AC" (pedido do analista); "DarkZero Academy" também é ele
    "DARKZERO AC": ("DZ AC", "DZ ACAD", "DZ ACADEMY", "DARKZERO AC", "DARKZERO ACAD", "DARKZERO ACADEMY",
                    "DARK ZERO AC", "DARK ZERO ACADEMY"),
    "OUTLAST": ("OL", "OUTLAST"),
    "FLUXO": ("FX", "FLUXO"),
    "CYCLOPS": ("CAG", "CYCLOPS", "CYCLOPS ATHLETE GAMING"),
    # "HKKM" no título da live de 10/13
    "HAKIKIMORI": ("HKM", "HKKM", "HAKIKIMORI"),
    "AELIX": ("ALX", "AELIX"),
}


def _team_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore")
                  .decode().lower())


_TEAM_BY_KEY = {_team_key(alias): name for name, aliases in TEAMS.items() for alias in (name, *aliases)}


def known_team(name: str | None) -> str | None:
    """Nome do time conhecido ("SR" -> "SHOPIFY", "dz ac" -> "DARKZERO AC"); None se não for um deles."""
    return _TEAM_BY_KEY.get(_team_key(name))


def team_name(name: str | None) -> str:
    """Nome completo do time para as planilhas; nome desconhecido fica como está."""
    return known_team(name) or (name or "").strip()


# Depois do nome de um time, essas palavras indicam OUTRO time (a academia, o
# time feminino...): "TL ACADEMY" não é a TEAM LIQUID.
_OTHER_SQUAD = {"ac", "acad", "academy", "academia", "2", "b", "fe", "fem", "female", "jr", "junior"}


def title_team(name: str | None) -> str:
    """Adversário escrito no título da live, com o nome completo dos times conhecidos.

    Às vezes o título tem lixo depois do time ("x 5f dbnhdbhcbhb"): vale o time
    conhecido das primeiras palavras ("5f" -> FIVE FEARS), a não ser que a
    palavra seguinte seja de outro time do mesmo clube ("TL ACADEMY" fica como está).
    """
    name = (name or "").strip()
    if known_team(name):
        return known_team(name)
    words = name.split()
    for n in range(len(words) - 1, 0, -1):
        if _team_key(words[n]) in _OTHER_SQUAD:
            continue
        team = known_team(" ".join(words[:n]))
        if team:
            return team
    return name


def _initials_match(short: str, full: str) -> bool:
    """'c9' ~ 'cloud9', 'sr' ~ 'shopifyrebellion', 'wc' ~ 'wildcard': letras na ordem, começando igual."""
    if not short or not full or short[0] != full[0] or len(short) > len(full):
        return False
    it = iter(full)
    return all(ch in it for ch in short)


def opponent_score(a: str | None, b: str | None) -> float:
    """Quão parecidos são dois nomes de adversário (0 = nada a ver).

    Times conhecidos (``TEAMS``) batem pela abreviação ("SR" = "Shopify") e
    nunca batem com outro time conhecido ("DZ" não é "DarkZero Academy")."""
    ta, tb = known_team(a), known_team(b)
    if ta and tb:
        return 3.0 if ta == tb else 0.0
    x, y = _plain(team_name(a)), _plain(team_name(b))
    if not x or not y:
        return 0.0
    if x == y:
        return 3.0
    if x.startswith(y) or y.startswith(x):
        return 2.0
    if _initials_match(x, y) or _initials_match(y, x):
        return 1.5
    ratio = SequenceMatcher(None, x, y).ratio()
    return ratio if ratio >= 0.7 else 0.0


# --------------------------------------------------------------------------
# Leitura da planilha
# --------------------------------------------------------------------------

def _xlsx_rows(path: Path) -> list[list[list[str]]]:
    """Linhas de cada aba (lista de abas; cada linha é a lista de textos das colunas A, B, C...)."""
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            root = ElementTree.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root.findall("m:si", _NS):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{_NS['m']}}}t")))
        workbook = ElementTree.fromstring(zf.read("xl/workbook.xml"))
        wb_rels = _rels(zf, "xl/workbook.xml")
        sheets = []
        for sheet in workbook.iter(f"{{{_NS['m']}}}sheet"):
            target = wb_rels.get(sheet.get(f"{{{_NS['r']}}}id"), "").lstrip("/")
            if target:
                sheets.append(target if target.startswith("xl/") else "xl/" + target)
        out = []
        for part in sheets:
            if part not in names:
                continue
            rows: dict[int, dict[int, str]] = {}
            for c in ElementTree.fromstring(zf.read(part)).iter(f"{{{_NS['m']}}}c"):
                kind, v = c.get("t"), c.find("m:v", _NS)
                if kind == "s" and v is not None and (v.text or "").isdigit() and int(v.text) < len(shared):
                    text = shared[int(v.text)]
                elif kind == "inlineStr":
                    text = "".join(t.text or "" for t in c.iter(f"{{{_NS['m']}}}t"))
                else:
                    text = v.text if v is not None and v.text else ""
                r, col = _cell_position(c.get("r"))
                rows.setdefault(r, {})[col] = text
            table = []
            for r in sorted(rows):
                width = max(rows[r]) if rows[r] else 0
                table.append([rows[r].get(col, "") for col in range(1, width + 1)])
            out.append(table)
        return out


def _ods_rows(path: Path) -> list[list[list[str]]]:
    ns = {"table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
          "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
          "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0"}
    with zipfile.ZipFile(path) as zf:
        root = ElementTree.fromstring(zf.read("content.xml"))
    out = []
    for tab in root.iter(f"{{{ns['table']}}}table"):
        table = []
        for row in tab.iter(f"{{{ns['table']}}}table-row"):
            cells = []
            for cell in row.findall("table:table-cell", ns):
                value = (cell.get(f"{{{ns['office']}}}date-value") or cell.get(f"{{{ns['office']}}}value")
                         or " ".join("".join(p.itertext()) for p in cell.findall("text:p", ns)))
                repeat = min(int(cell.get(f"{{{ns['table']}}}number-columns-repeated", "1")), 64)
                cells += [value] * repeat
            repeat = min(int(row.get(f"{{{ns['table']}}}number-rows-repeated", "1")), 2000)
            table += [cells] * (repeat if any(c.strip() for c in cells) else 1)
        out.append(table)
    return out


def _csv_rows(data: bytes) -> list[list[list[str]]]:
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
        return [list(csv.reader(io.StringIO(text), dialect))]
    except csv.Error:
        return [list(csv.reader(io.StringIO(text)))]


def read_tables(path: str | Path) -> list[list[list[str]]]:
    path = Path(path)
    data = path.read_bytes()
    if data[:2] == b"PK":
        with zipfile.ZipFile(path) as zf:
            names = set(zf.namelist())
        if "xl/workbook.xml" in names:
            return _xlsx_rows(path)
        if "content.xml" in names:
            return _ods_rows(path)
    return _csv_rows(data)


def _header(row: list[str]) -> dict[str, int] | None:
    found: dict[str, int] = {}
    for i, cell in enumerate(row):
        key = _plain(cell)
        for field_name, options in _COLUMNS.items():
            if field_name not in found and key in options:
                found[field_name] = i
    return found if {"map", "result", "date"} <= set(found) else None


def _parse_date(value: str, day_first: bool) -> dt.date | None:
    value = (value or "").strip()
    if not value:
        return None
    if re.fullmatch(r"\d+(\.\d+)?", value):                       # data do Excel (dias desde 30/12/1899)
        days = float(value)
        return dt.date(1899, 12, 30) + dt.timedelta(days=int(days)) if 20000 < days < 80000 else None
    m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})", value)
    if m:
        y, mo, d = map(int, m.groups())
    else:
        m = re.match(r"(\d{1,2})\s*[/.-]\s*(\d{1,2})\s*[/.-]\s*(\d{2,4})", value)
        if not m:
            return None
        a, b, y = map(int, m.groups())
        mo, d = (b, a) if day_first else (a, b)
        y += 2000 if y < 100 else 0
    try:
        return dt.date(y, mo, d)
    except ValueError:
        return None


@dataclass
class AnswerKey:
    """Gabarito de um mapa de uma partida."""

    opponent: str
    date: dt.date
    map_name: str
    results: dict[int, str] = field(default_factory=dict)   # round -> W/L (só os preenchidos)
    rows: int = 0                                            # linhas da partida na planilha
    position: int = 0                                        # ordem na planilha (as planilhas de
                                                             # resultado põem os mapas nessa ordem)

    @property
    def partial(self) -> bool:
        return len(self.results) < self.rows

    @property
    def label(self) -> str:
        return f"{self.opponent or '?'}, {self.date.isoformat()}, {self.map_name}"


def load_answer_keys(path: str | Path) -> list[AnswerKey]:
    """Lê a planilha de gabaritos (todas as abas)."""
    keys: list[AnswerKey] = []
    for table in read_tables(path):
        cols = None
        body: list[list[str]] = []
        for row in table:
            if cols is None:
                cols = _header(row)
                continue
            body.append(row)
        if cols is None:
            continue

        def get(row: list[str], name: str) -> str:
            i = cols.get(name)
            return row[i].strip() if i is not None and i < len(row) else ""

        texts = [get(r, "date") for r in body]
        day_first = any(int(m.group(1)) > 12 for t in texts
                        if (m := re.match(r"(\d{1,2})\s*[/.-]\s*\d{1,2}\s*[/.-]\s*\d{2,4}", t)))
        current: AnswerKey | None = None
        last_round = 0
        for n_row, row in enumerate(body):
            date = _parse_date(get(row, "date"), day_first)
            map_name = canonical_map(get(row, "map"))
            if date is None or not map_name:
                current = None
                continue
            opponent = get(row, "opponent")
            round_text = get(row, "round")
            round_no = int(float(round_text)) if re.fullmatch(r"\d+(\.0+)?", round_text) else None
            same = (current is not None and current.date == date and current.map_name == map_name
                    and _plain(current.opponent) == _plain(opponent)
                    and (round_no is None or round_no > last_round))
            if not same:
                current = AnswerKey(opponent, date, map_name, position=len(keys))
                keys.append(current)
                last_round = 0
            if round_no is None:
                round_no = last_round + 1
            last_round = round_no
            current.rows += 1
            letter = _plain(get(row, "result"))[:1].upper()
            if letter in ("W", "L"):
                current.results[round_no] = letter
    return [k for k in keys if k.results]


# --------------------------------------------------------------------------
# Comparação (depois da análise)
# --------------------------------------------------------------------------

@dataclass
class MapCheck:
    map_number: int
    status: str | None              # ACERTOU, ERROU ou None (sem gabarito)
    key: AnswerKey | None = None
    compared: int = 0
    differences: list[str] = field(default_factory=list)
    note: str = ""

    def text(self) -> str:
        if self.status is None:
            return f"Mapa {self.map_number}: sem gabarito ({self.note or 'partida não encontrada na planilha'})"
        partial = (f", gabarito parcial: {self.compared} round(s) conferido(s)"
                   if self.key and self.key.partial else "")
        head = f"Mapa {self.map_number}: {self.status} (gabarito: {self.key.label}{partial})"
        return head + "".join(f"\n    {d}" for d in self.differences)


def find_key(keys: list[AnswerKey], map_name: str | None, date_iso: str | None, opponent: str | None
             ) -> tuple[AnswerKey | None, str]:
    """Gabarito do mesmo mapa, no dia do vídeo, CONTRA O MESMO ADVERSÁRIO.

    O adversário (do título do vídeo) tem que bater com o da planilha, pelo nome,
    pela abreviação (``TEAMS``) ou pelas iniciais ("C9" ~ "Cloud9"): gabarito de outro time nunca é usado,
    mesmo com data e mapa iguais. Com o adversário batendo pelo nome, aceita 1
    dia de diferença (live depois da meia-noite). Sem adversário no título, vale
    só data + mapa, e só se houver um gabarito possível.
    """
    if not map_name:
        return None, "nome do mapa não foi lido"
    if not date_iso:
        return None, "data do vídeo desconhecida"
    date = dt.date.fromisoformat(date_iso)
    target = canonical_map(map_name)
    same_map = [k for k in keys if k.map_name == target]
    on_day = [k for k in same_map if k.date == date]
    if not _plain(opponent):
        if len(on_day) == 1:
            return on_day[0], ""
        if not on_day:
            return None, f"nenhum gabarito de {target} em {date_iso}"
        return None, f"mais de um gabarito de {target} em {date_iso} e o título não diz o adversário"
    for pool, minimum in ((on_day, 0.0), ([k for k in same_map if abs((k.date - date).days) == 1], 2.0)):
        scored = sorted(((opponent_score(opponent, k.opponent), i, k) for i, k in enumerate(pool)),
                        key=lambda x: (-x[0], x[1]))
        scored = [x for x in scored if x[0] > minimum]
        if scored:
            if len(scored) > 1 and scored[0][0] == scored[1][0]:
                return None, f"mais de um gabarito de {target} contra {opponent} perto de {date_iso}"
            return scored[0][2], ""
    others = sorted({k.opponent for k in on_day if k.opponent})
    if others:
        return None, (f"o gabarito de {target} em {date_iso} é contra {', '.join(others)}, "
                      f"não contra {opponent} (do título do vídeo)")
    return None, f"nenhum gabarito de {target} contra {opponent} em {date_iso}" + _maps_nearby(keys, date, opponent)


def _maps_nearby(keys: list[AnswerKey], date: dt.date, opponent: str) -> str:
    """O que a planilha tem contra o mesmo adversário, no dia ou 1 dia antes/depois.

    Mostra quando o mapa está escrito de um jeito que o programa não conhece
    (o "Club" da Falcons 11/04 não batia com o "Clubhouse" do vídeo)."""
    from .scoreboard import MAPS

    known = set(MAPS.values())
    nearby = [k for k in keys if abs((k.date - date).days) <= 1 and opponent_score(opponent, k.opponent) >= 2.0]
    if not nearby:
        return ""
    names = []
    for k in sorted(nearby, key=lambda k: k.position):
        text = f"{k.map_name} ({k.date.isoformat()})"
        if k.map_name not in known:
            text += " - nome de mapa que o programa não conhece"
        if text not in names:
            names.append(text)
    return f"; contra esse time, a planilha tem: {', '.join(names)}"


def compare(maps, source, keys: list[AnswerKey]) -> list[MapCheck]:
    """Confere cada mapa do vídeo com o gabarito da mesma partida (data + mapa; adversário desempata)."""
    from .report import opponent_name

    opponent = opponent_name(source.title) if source is not None else ""
    date_iso = source.date if source is not None else None
    checks = []
    for match in maps:
        key, note = find_key(keys, match.name, date_iso, opponent)
        if key is None:
            checks.append(MapCheck(match.number, None, note=note))
            continue
        diffs = []
        for n, expected in sorted(key.results.items()):
            ours = match.rounds[n - 1].result if n <= len(match.rounds) else None
            if ours != expected:
                diffs.append(f"round {n}: programa {ours or 'não encontrou o round'}, gabarito {expected}")
        checks.append(MapCheck(match.number, MISS if diffs else HIT, key, len(key.results), diffs))
    return checks


def in_answer_key_order(items: list, keys: list[AnswerKey | None]) -> list:
    """Os mapas de UM vídeo na ordem em que estão na planilha de gabaritos
    (``keys[i]``: o gabarito de ``items[i]``). Só muda a ordem das planilhas de
    resultado, para comparar linha a linha; os mapas sem gabarito vêm depois, na
    ordem em que foram jogados."""
    order = sorted(range(len(items)), key=lambda i: (keys[i] is None, keys[i].position if keys[i] else 0, i))
    return [items[i] for i in order]


def round_marks(key: AnswerKey | None, results: list[str]) -> list[str]:
    """ACERTOU/ERROU de cada round do mapa (na ordem), pelo gabarito; "" onde o gabarito não diz nada.

    Mesma conta do ``compare``: o round N do programa contra o round N do gabarito."""
    if key is None:
        return [""] * len(results)
    return ["" if n not in key.results else HIT if result == key.results[n] else MISS
            for n, result in enumerate(results, start=1)]


def checks_text(checks: list[MapCheck]) -> str:
    return "\n".join(c.text() for c in checks)
