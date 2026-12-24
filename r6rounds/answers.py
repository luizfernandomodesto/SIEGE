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

Gabarito dos bans (um mapa por linha)::

    DAY   | TEAM    | MAP      | 100T BANS   | ENEMY BANS     | 100T BANS   | ENEMY BANS
    46331 | Falcons | Fortress | wam aza mir | sna gla grim   | sna yin gla | kai mir ban

As 12 colunas de bans começam na primeira coluna com "BAN" no título: nossos 3
bans de defensores, os 3 deles de atacantes, nossos 3 de atacantes e os 3 deles
de defensores, seja qual for o lado em que começamos (a mesma ordem das colunas
de bans das planilhas do programa). "-" = não baniu; "?" ou em branco = não
conferido.

Na mesma tabela (um mapa por linha), a coluna RESULT, se houver, é o gabarito do
placar final do mapa: "7x5", o nosso time primeiro (a Homepage da planilha do
analista). O "Placar final" do programa é conferido com ela.

O analista escolhe quantas planilhas quiser; cada aba é reconhecida pelos
títulos (W/L ou bans), e uma planilha pode ter abas dos dois tipos.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import re
import threading
import unicodedata
import zipfile
from dataclasses import dataclass, field, replace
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
    "FIVE FEARS": ("5F", "FIVE FEARS", "5 FEARS"),      # "vs 5 Fears 05/07" (maio)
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
    # "ADAK" no título da live de 10/31 (Japão): é o Weibo (pelo analista)
    "WEIBO": ("ADAK", "WBG", "WEIBO", "WEIBO GAMING"),
    # "FearX" no título, "BFX" na planilha: a sigla do BNK FearX
    "FEARX": ("BFX", "FEARX", "BNK FEARX"),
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


def is_clock_tab(table: list[list[str]]) -> bool:
    """A aba "Relógio das kills" das planilhas do programa (``report.CLOCK_COLUMNS``)."""
    from .report import CLOCK_COLUMNS

    header = [_plain(title) for title, _ in CLOCK_COLUMNS]
    before = [title for title in header if title != _plain("Opponent")]      # (a de antes da coluna "Opponent")
    return bool(table) and any([_plain(c) for c in table[0][:len(x)]] == x for x in (header, before))


def _has_a_line_for_each_kill(table: list[list[str]]) -> bool:
    """É a aba "Relógio das kills" das planilhas do programa ou a "Kill Timings" da oficial? Os outros títulos delas são os de um
    gabarito, mas estes três juntos só há nelas (nas primeiras linhas, se ele puser alguma coisa em cima dos títulos)."""
    titles = [{_plain(c) for c in row} for row in table[:5]]
    return any({"jogador", "evento", "relogio"} <= t or {"player", "event", "clock"} <= t for t in titles)


def answer_tables(path: str | Path) -> list[list[list[str]]]:
    """As abas em que o gabarito é procurado: todas, menos a "Relógio das kills" da planilha do programa e a "Kill Timings" da
    oficial, que têm uma linha por kill (cada uma viraria uma partida)."""
    return [t for t in read_tables(path) if not _has_a_line_for_each_kill(t)]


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


def _day_first(texts: list[str]) -> bool:
    """Datas em texto com dia antes do mês? (algum "dia" passa de 12)"""
    return any(int(m.group(1)) > 12 for t in texts
               if (m := re.match(r"(\d{1,2})\s*[/.-]\s*\d{1,2}\s*[/.-]\s*\d{2,4}", t)))


def load_answer_keys(path: str | Path) -> list[AnswerKey]:
    """Lê a planilha de gabaritos de W/L (todas as abas)."""
    return _answer_keys_from(answer_tables(path)) or []


def _list_unmapped(listed: list | None, opponent: str, date, seen: set) -> None:
    """A partida listada com o time e o dia e o mapa ainda em branco também é um jogo do dia (para
    ``video_opponents``: o time do título que está na planilha nesse dia não é "fora da planilha")."""
    if listed is None or date is None or not _plain(opponent) or (_plain(opponent), date) in seen:
        return
    seen.add((_plain(opponent), date))
    listed.append(AnswerKey(opponent, date, ""))


def _answer_keys_from(tables: list[list[list[str]]], listed: list | None = None) -> list[AnswerKey] | None:
    """Gabaritos de W/L das abas; None se nenhuma aba tem os títulos de um gabarito de W/L. ``listed``
    recebe todas as partidas lidas, também as em branco (``video_opponents``)."""
    keys: list[AnswerKey] = []
    found = False
    unmapped: set = set()
    for table in tables:
        cols = None
        body: list[list[str]] = []
        for row in table:
            if cols is None:
                cols = _header(row)
                continue
            body.append(row)
        if cols is None:
            continue
        found = True

        def get(row: list[str], name: str) -> str:
            i = cols.get(name)
            return row[i].strip() if i is not None and i < len(row) else ""

        day_first = _day_first([get(r, "date") for r in body])
        current: AnswerKey | None = None
        last_round = 0
        for n_row, row in enumerate(body):
            date = _parse_date(get(row, "date"), day_first)
            map_name = canonical_map(get(row, "map"))
            if date is None or not map_name:
                _list_unmapped(listed, get(row, "opponent"), date, unmapped)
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
    if not found:
        return None
    if listed is not None:
        listed += keys
    return [replace(k, position=i) for i, k in enumerate(k for k in keys if k.results)]


# --------------------------------------------------------------------------
# Gabarito dos bans
# --------------------------------------------------------------------------

BAN_COUNT = 12
_BAN_COLUMNS = {
    "date": ("day", "dia", "date", "data", "matchdate"),
    "opponent": ("team", "teamname", "time", "adversario", "oponente", "opponent", "equipe", "vs", "contra"),
    "map": ("map", "mapa", "mapname", "nomedomapa"),
    # o placar final do mapa ("7x5", o nosso time primeiro): a coluna RESULT da Homepage
    "score": ("result", "resultado", "resultadofinal", "placar", "placarfinal", "score", "finalscore"),
}
_NO_BAN = {"-", "–", "—", "NOBAN", "SEMBAN", "NONE"}
_SCORE_RE = re.compile(r"(\d{1,2})\s*[xX×:–-]\s*(\d{1,2})")


def score_value(text: str) -> str:
    """Placar final como nas planilhas do programa ("7 X 5" -> "7x5"); "" se não é um placar.
    "0x0" também dá "": nenhum mapa acaba assim (é a linha do mapa ainda sem os pontos)."""
    m = _SCORE_RE.fullmatch(str(text or "").strip())
    if not m or not (int(m.group(1)) or int(m.group(2))):
        return ""
    return f"{int(m.group(1))}x{int(m.group(2))}"


def blank_score(text: str) -> bool:
    """Célula do placar final em branco: vazia, ou só com sinais, zeros e o "x" ("0x0", "-", "?",
    "x": a linha do mapa ainda sem os pontos, ou a marca de quem não tem o placar)."""
    return not re.sub(r"[\W_]|[xX×0]", "", str(text or ""))


def has_scores(ban_keys: list[BanKey]) -> bool:
    """A tabela tem a coluna do placar final com alguma coisa (um placar, ou o que não foi
    entendido como placar)? A planilha só de bans não mostra nada do placar."""
    return any(k.score or k.score_text for k in ban_keys)


@dataclass
class BanKey:
    """Gabarito de um mapa pela tabela de um mapa por linha (a Homepage do analista): os bans e,
    se a tabela tem a coluna, o placar final."""

    opponent: str
    date: dt.date
    map_name: str
    values: list[str]          # 12 siglas, na ordem das colunas de bans das planilhas; "" ou "?" = não conferido
    position: int = 0
    score: str = ""            # placar final do mapa, "7x5" (o nosso time primeiro); "" = sem gabarito
    # o que a célula do placar tem quando está preenchida e não é um placar ("8x7 OT", ou a data em
    # que a planilha transforma um "7-5" digitado): o mapa fica sem a conferência e diz o que leu
    score_text: str = ""

    @property
    def label(self) -> str:
        return f"{self.opponent or '?'}, {self.date.isoformat()}, {self.map_name}"

    @property
    def has_bans(self) -> bool:
        """Algum ban preenchido? (mapa só com o placar final não tem conferência de bans)"""
        return any(v not in ("", "?") for v in self.values)


def _ban_header(row: list[str]) -> dict | None:
    """Títulos de uma tabela de bans: dia, time, mapa, o placar final (se houver) e os títulos
    com "ban" (``groups``).
    Tabela com número do round é de um round por linha: as colunas "Ban 1 Nosso"... de lá
    não são o gabarito dos bans (na planilha do analista, ficam com #REF!)."""
    found: dict = {}
    groups: list[int] = []
    for i, cell in enumerate(row):
        key = _plain(cell)
        if key in _KILL_COLUMNS["round"]:
            return None
        for field_name, options in _BAN_COLUMNS.items():
            if field_name not in found and key in options:
                found[field_name] = i
                break
        else:
            if "ban" in key:
                groups.append(i)
    if not groups or not {"date", "map"} <= set(found):
        return None
    found["groups"] = groups
    return found


_BAN_CODE = re.compile(r"[A-Z0-9]{2,6}|[-?]")     # o que cabe numa coluna de ban ("TAC", "GRIM", "-")


def _ban_columns(header: list[str], groups: list[int], rows: list[list[str]]) -> list[int]:
    """As 12 colunas com as siglas dos bans (``rows``: as linhas de mapa da tabela).

    Com quatro títulos com "ban" ("100T BANS", "ENEMY BANS"...), cada um tem três bans: em colunas
    seguidas (modelo antigo) ou uma sim, uma não (planilha do Google: a sigla numa coluna oculta e
    o ícone ao lado, que sai vazio). Vale o jeito, o mesmo nos quatro, que acha mais siglas nas
    linhas de mapa: uma anotação solta num ícone, um ban ainda em branco em todos os mapas ou o
    último grupo cortado (cópia com IMPORTRANGE até a coluna AF) não desalinham os outros. Uma sim,
    uma não só se cabe antes do título seguinte (empate: o grupo com 6 colunas decide). Fora isso,
    vale o modelo antigo: as 12 colunas seguidas a partir do primeiro título com "ban"."""
    if len(groups) != BAN_COUNT // 3:
        return list(range(groups[0], groups[0] + BAN_COUNT))
    titled = [j for j, c in enumerate(header) if c.strip()]
    spans = [next((j for j in titled if j > g), g + 99) - g for g in groups]

    def codes(j: int) -> int:
        return sum(1 for r in rows if j < len(r) and _BAN_CODE.fullmatch(ban_value(r[j])))

    def columns(step: int) -> list[int]:
        return [g + k * step for g in groups for k in range(3)]

    steps = [1] + ([2] if all(span > 4 for span in spans[:-1]) else [])
    step = max(steps, key=lambda st: (sum(codes(j) for j in columns(st)), st == 2 and spans[0] >= 6))
    return columns(step)


def ban_value(text: str) -> str:
    """Sigla como nas planilhas: maiúsculas, sem espaços; "sem ban" -> "-"."""
    value = re.sub(r"\s+", "", str(text or "")).upper()
    return "-" if value in _NO_BAN else value


def load_ban_keys(path: str | Path) -> list[BanKey]:
    """Lê a planilha de gabarito dos bans (todas as abas; uma linha por mapa)."""
    return _ban_keys_from(answer_tables(path)) or []


def _ban_keys_from(tables: list[list[list[str]]], listed: list | None = None) -> list[BanKey] | None:
    """Gabaritos dos bans das abas; None se nenhuma aba tem os títulos de um gabarito de bans. ``listed``
    recebe todas as linhas de mapa lidas, também as em branco (``video_opponents``)."""
    keys: list[BanKey] = []
    found = False
    unmapped: set = set()
    for table in tables:
        cols = header = None
        body: list[list[str]] = []
        for row in table:
            if cols is None:
                cols, header = _ban_header(row), row
                continue
            body.append(row)
        if cols is None:
            continue
        found = True

        def get(row: list[str], name: str) -> str:
            i = cols.get(name)
            return row[i].strip() if i is not None and i < len(row) else ""

        day_first = _day_first([get(r, "date") for r in body])
        maps = [(row, date, map_name) for row in body
                for date, map_name in [(_parse_date(get(row, "date"), day_first), canonical_map(get(row, "map")))]
                if date is not None and map_name]
        for row in body:
            if not canonical_map(get(row, "map")):
                _list_unmapped(listed, get(row, "opponent"), _parse_date(get(row, "date"), day_first), unmapped)
        columns = _ban_columns(header, cols["groups"], [row for row, _, _ in maps])
        for row, date, map_name in maps:
            values = [ban_value(row[j]) if j < len(row) else "" for j in columns]
            cell = get(row, "score")
            score = score_value(cell)
            key = BanKey(get(row, "opponent"), date, map_name, values, position=len(keys), score=score,
                         score_text="" if score or blank_score(cell) else cell)
            if listed is not None:
                listed.append(key)
            if key.has_bans or key.score:
                keys.append(key)
    return keys if found else None


# --------------------------------------------------------------------------
# Gabarito dos kills (e do primeiro duelo: Nome + OPK/OPD)
# --------------------------------------------------------------------------

# Jogadores do nosso time e como aparecem nos títulos das colunas ("GMZ Kills", "Gomez OP",
# "Hot 1vX"...), na ordem da planilha. O nome de cada um é o do programa (killfeed.NAMES).
KILL_PLAYERS = {"Atom": ("atom",), "GMZ": ("gmz", "gomez"), "Hotancold": ("hotancold", "hot"),
                "Spiritz": ("spiritz", "spi"), "Kason": ("kason", "kas")}
_KILL_COLUMNS = {
    "date": ("date", "data", "dia", "day", "matchdate"),
    "opponent": ("teamname", "team", "time", "adversario", "oponente", "opponent", "equipe", "vs", "contra"),
    "round": ("roundnumber", "round", "rodada", "numerodoround"),
    "map": ("map", "mapa", "mapname", "nomedomapa"),
    "op_name": ("nome", "name", "jogador", "player"),
    "op_kind": ("opkoropd", "opkopd", "opkouopd", "opening", "op"),
}
_KILLS_WORDS = ("kills", "kill", "abates")
ROUND_MAX_KILLS = 5          # 5 adversários: mais que isso num round é o total do mapa
_DIED_WORDS = ("died", "morreu", "death", "morte")
# Objetivo: a caixinha de quem plantou ou desativou no round ("Atom Objetive", "Kason Objetivo")
_OBJ_WORDS = ("objetivo", "objetive", "objective", "objetivos", "obj")
_TRUE = {"1", "TRUE", "VERDADEIRO", "SIM", "X", "YES"}


@dataclass
class KillRound:
    """O gabarito de um round: kills e mortes do nosso time, o primeiro duelo e o Objetivo."""

    kills: dict[str, int] | None = None       # None: kills não preenchidos neste round
    died: set[str] = field(default_factory=set)
    opening: tuple[str, str] | None = None    # ("Spiritz", "OPK"); None: não preenchido
    # quem tem o Objetivo marcado (plantou ou desativou; vazio = ninguém); None: não conferido
    objective: frozenset[str] | None = None


@dataclass
class KillKey:
    """Gabarito dos kills de um mapa (linhas seguidas da planilha, uma por round)."""

    opponent: str
    date: dt.date
    map_name: str
    rounds: dict[int, KillRound] = field(default_factory=dict)
    position: int = 0

    @property
    def label(self) -> str:
        return f"{self.opponent or '?'}, {self.date.isoformat()}, {self.map_name}"


def _kill_header(row: list[str]) -> dict | None:
    found: dict = {}
    for i, cell in enumerate(row):
        key = _plain(cell)
        for field_name, options in _KILL_COLUMNS.items():
            if field_name not in found and key in options:
                found[field_name] = i
                break
        else:
            for who, prefixes in KILL_PLAYERS.items():
                for prefix in prefixes:
                    rest = key[len(prefix):] if key.startswith(prefix) else None
                    if rest in _KILLS_WORDS:
                        found.setdefault(("kills", who), i)
                    elif rest in _DIED_WORDS:
                        found.setdefault(("died", who), i)
                    elif rest in _OBJ_WORDS:
                        found.setdefault(("obj", who), i)      # (planilha antiga não tem: sem conferência)
    players = all(("kills", who) in found and ("died", who) in found for who in KILL_PLAYERS)
    return found if players and {"date", "map"} <= set(found) else None


def opening_value(name: str, kind: str) -> tuple[str, str] | None:
    """("Gomez", "OPK") da planilha -> como o programa escreve; None se não é um duelo
    ("Not in the VOD", "Not Played", vazio)."""
    from .killfeed import OPENING_NAMES

    kind = _plain(kind).upper()
    names = {_plain(n): n for n in KILL_PLAYERS} | {_plain(v): v for v in OPENING_NAMES.values()}
    for who, prefixes in KILL_PLAYERS.items():
        names.update({p: OPENING_NAMES.get(who, who) for p in prefixes})
    who = names.get(_plain(name))
    if kind not in ("OPK", "OPD") or who is None:
        return None
    return OPENING_NAMES.get(who, who), kind


def load_kill_keys(path: str | Path) -> list[KillKey]:
    """Lê a planilha de gabarito dos kills (todas as abas; uma linha por round)."""
    return _kill_keys_from(answer_tables(path)) or []


def _kill_keys_from(tables: list[list[list[str]]], listed: list | None = None) -> list[KillKey] | None:
    """Gabaritos dos kills das abas; None se nenhuma aba tem os títulos de um gabarito de kills
    (Kills e Died de cada jogador do time, mapa e data).

    Um round entra na conferência dos kills se o mapa tem algum kill ou morte marcados e
    o round tem alguma coisa preenchida (um kill, uma morte ou o primeiro duelo): as
    linhas que o analista ainda não assistiu vêm com todas as caixinhas desmarcadas.
    Gabarito que não fecha não é conferido (senão uma leitura certa sairia ERROU). Na planilha
    do Google, as lives de maio têm de tudo:
    - jogador com mais de 5 kills num round (o total do mapa digitado no round 12, com os
      outros rounds sem kills): os kills do mapa inteiro ficam de fora;
    - mais de 5 kills do time num round (cada jogador com 5 ou menos): só aquele round sai;
    - primeiro duelo de quem não tem kill (OPK) ou não morreu (OPD): os kills do round estão pela
      metade (mortes marcadas, kills ainda não) ou não fecham com o primeiro duelo. Só o primeiro
      duelo é conferido: ele é o mesmo das planilhas antigas, os kills de maio entraram depois.

    Objetivo (a caixinha de quem plantou ou desativou): entra cada round que o analista preencheu
    (algum kill ou morte marcados, o primeiro duelo, ou o Objetivo de alguém); nele, sem nenhuma
    caixinha marcada = ninguém plantou nem desativou (a planilha sem as colunas do Objetivo não
    confere nada). Até a 0.17.11 só os mapas com algum Objetivo
    marcado eram conferidos (nos outros, a caixinha desmarcada era "não preenchido") e a coluna do
    Objetivo ficava vazia na maioria dos mapas; o analista pediu a conferência sempre: sem plant
    dos dois lados é acerto, e o plant ou a desativação que só o programa tem é "conferir"
    (``WARN``, a bola laranja), não erro (``objective_marks``). O round sem nada preenchido
    ("Not in the VOD", ou a linha que o analista ainda não assistiu) fica com o Objetivo None
    aqui; desde a 0.17.14 a conferência conta ele como "ninguém" (``objective_marks``).

    "?" numa célula (o botão "Enviar para a oficial" o põe no que o programa não soube) é "ninguém sabe ainda": os
    kills do round não são conferidos, nem o Objetivo sem nome."""
    from .killfeed import OPENING_NAMES

    player_of = {v: k for k, v in OPENING_NAMES.items()}     # "Gomez" (primeiro duelo) -> "GMZ"
    keys: list[KillKey] = []
    found = False
    marked: dict[int, set[int]] = {}          # chave -> rounds com algum kill/morte marcado
    with_objective: dict[int, set[int]] = {}  # chave -> rounds com o Objetivo de alguém marcado
    unfinished: set[tuple[int, int]] = set()  # (chave, round) cujos kills não fecham
    totals: set[int] = set()                  # chaves com o total do mapa digitado num round
    unmapped: set = set()
    for table in tables:
        cols = None
        body: list[list[str]] = []
        for row in table:
            if cols is None:
                cols = _kill_header(row)
                continue
            body.append(row)
        if cols is None:
            continue
        found = True

        def get(row: list[str], name) -> str:
            i = cols.get(name)
            return row[i].strip() if i is not None and i < len(row) else ""

        day_first = _day_first([get(r, "date") for r in body])
        # (planilha sem as colunas do Objetivo: nada a conferir, não é "ninguém plantou")
        with_boxes = any(("obj", who) in cols for who in KILL_PLAYERS)
        current: KillKey | None = None
        last_round = 0
        for row in body:
            date = _parse_date(get(row, "date"), day_first)
            map_name = canonical_map(get(row, "map"))
            if date is None or not map_name:
                _list_unmapped(listed, get(row, "opponent"), date, unmapped)
                current = None
                continue
            opponent = get(row, "opponent")
            round_text = get(row, "round")
            round_no = int(float(round_text)) if re.fullmatch(r"\d+(\.0+)?", round_text) else None
            same = (current is not None and current.date == date and current.map_name == map_name
                    and _plain(current.opponent) == _plain(opponent)
                    and (round_no is None or round_no > last_round))
            if not same:
                current = KillKey(opponent, date, map_name, position=len(keys))
                keys.append(current)
                last_round = 0
            if round_no is None:
                round_no = last_round + 1
            last_round = round_no
            kills, died = {}, set()
            # ("?": o botão "Enviar para a oficial" ou o analista ainda não sabe; não há o que conferir)
            asked = {what for what in ("kills", "obj") for who in KILL_PLAYERS if get(row, (what, who)) == UNSURE}
            for who in KILL_PLAYERS:
                text = get(row, ("kills", who))
                kills[who] = int(float(text)) if re.fullmatch(r"\d+(\.0+)?", text) else 0
                if get(row, ("died", who)).upper() in _TRUE:
                    died.add(who)
            objective = (frozenset(who for who in KILL_PLAYERS if get(row, ("obj", who)).upper() in _TRUE)
                         if with_boxes else None)
            if not objective and "obj" in asked:
                objective = None
            rk = KillRound(kills, died, opening_value(get(row, "op_name"), get(row, "op_kind")), objective)
            current.rounds[round_no] = rk
            if any(kills.values()) or died:
                marked.setdefault(id(current), set()).add(round_no)
            if objective:
                with_objective.setdefault(id(current), set()).add(round_no)
            if max(kills.values()) > ROUND_MAX_KILLS:
                totals.add(id(current))
            elif sum(kills.values()) > ROUND_MAX_KILLS or "kills" in asked:
                unfinished.add((id(current), round_no))
            if rk.opening is not None:
                who = player_of.get(rk.opening[0], rk.opening[0])
                if (rk.opening[1] == "OPK" and not kills.get(who)) or (rk.opening[1] == "OPD" and who not in died):
                    unfinished.add((id(current), round_no))
    for key in keys:
        done = marked.get(id(key), set())
        planted = with_objective.get(id(key), set())
        # (com o total do mapa digitado num round, os kills dele não dizem que o round foi assistido)
        watched = planted if id(key) in totals else planted | done
        for n, rk in key.rounds.items():
            if n not in watched and rk.opening is None:
                rk.objective = None             # round sem nada preenchido: fora da conferência
            if (not done or (n not in done and rk.opening is None) or (id(key), n) in unfinished
                    or id(key) in totals):
                rk.kills = None
    if not found:
        return None
    if listed is not None:
        listed += keys                   # (também as partidas em branco: ``video_opponents``)
    useful = [k for k in keys if any(r.kills is not None or r.opening is not None or r.objective is not None
                                     for r in k.rounds.values())]
    return [replace(k, position=i) for i, k in enumerate(useful)]


def kill_marks(key: KillKey | None, rounds: dict[int, object], skip=()
               ) -> tuple[dict[int, str], dict[int, str], list[str]]:
    """Confere os kills e o primeiro duelo de cada round com o gabarito.

    ``rounds``: round -> (kills {jogador: n}, died {jogadores}, opening (Nome, OPK/OPD) ou None),
    ou None se o kill feed não foi lido no round; ``skip``: os rounds que não estão no vídeo
    (``not_in_vod``), fora da conferência. Devolve as colunas "Gabarito kills"
    (ACERTOU, ou "ERROU: Atom Kills, GMZ Died" com as colunas erradas) e "Gabarito OP"
    (ACERTOU/ERROU) de cada round, e as diferenças em palavras."""
    if key is None:
        return {}, {}, []
    kill_col, op_col, diffs = {}, {}, []
    for n in sorted(key.rounds):
        if n in skip:
            continue
        truth = key.rounds[n]
        ours = rounds.get(n)
        if truth.kills is not None:
            if ours is None:
                kill_col[n] = f"{MISS}: kill feed não lido"
                diffs.append(f"round {n}: kill feed não lido no round, gabarito {_kills_text(truth.kills, truth.died)}")
            else:
                wrong, words = [], []
                for who in KILL_PLAYERS:
                    k = ours[0].get(who, 0)
                    if k != truth.kills.get(who, 0):
                        wrong.append(f"{who} Kills")
                        words.append(f"{who} {k} kill(s), gabarito {truth.kills.get(who, 0)}")
                    d = who in ours[1]
                    if d != (who in truth.died):
                        wrong.append(f"{who} Died")
                        words.append(f"{who} {'morreu' if d else 'vivo'}, gabarito "
                                     f"{'morreu' if who in truth.died else 'vivo'}")
                kill_col[n] = HIT if not wrong else f"{MISS}: " + ", ".join(wrong)
                if words:
                    diffs.append(f"round {n}: " + "; ".join(words))
        if truth.opening is not None:
            got = ours[2] if ours is not None else None
            op_col[n] = HIT if got == truth.opening else MISS
            if got != truth.opening:
                diffs.append(f"round {n}, primeiro duelo: programa {' '.join(got) if got else 'não leu'}, "
                             f"gabarito {' '.join(truth.opening)}")
    return kill_col, op_col, diffs


# Objetivo: o programa viu o plant (ou a desativação) nosso e não sabe de quem ("?" nas 5 colunas).
# Num round em que o gabarito tem o nome de alguém, é acerto (pedido do analista em 16/12: o plant
# ou a desativação foi visto, só o dono ficou em aberto). Até a 0.17.13 saía "?: Hotancold".
UNSURE = "?"
# Objetivo: o programa tem um plant ou uma desativação num round em que o gabarito não tem nenhum
# (ou que o gabarito não preencheu). Não é erro (a caixinha pode só não ter sido marcada): é para
# conferir. Na janela, a bola laranja; na coluna "Gabarito objetivo", "CONFERIR: Kason Objetivo"
# (ou "CONFERIR: ?").
WARN = "CONFERIR"
_OBJ_KINDS = {"plant": "plantou", "defuse": "desativou"}


def objective_marks(key: KillKey | None, rounds: dict[int, object], skip=()) -> tuple[dict[int, str], list[str]]:
    """Confere o Objetivo (quem plantou ou desativou) de cada round do mapa com o gabarito.

    ``rounds``: round -> o Objetivo do programa (``killfeed.RoundKills.objective``): () ninguém,
    (jogador, "plant"/"defuse"), (None, ...) plant ou desativação nossa sem saber de quem, ou None
    se não foi lido no round. ``skip``: os rounds que não estão no vídeo (NOT IN THE VOD), que
    ficam de fora. Devolve a coluna "Gabarito objetivo" de cada round e as diferenças em palavras.

    Regra do analista (16/12): só três marcas, nunca "sem conferência". O round que o gabarito não
    preencheu (ou o mapa sem gabarito de kills) conta como "ninguém plantou nem desativou". (Desde
    18/12, o mapa que não está em parte nenhuma da planilha nem chega aqui: ``in_answer_key``.)
    - ACERTOU: o mesmo dos dois lados (ninguém nos dois, ou o mesmo nome), ou o programa viu o
      plant ou a desativação sem saber de quem e o gabarito tem o nome de alguém;
    - ERROU: o gabarito tem um nome e o programa outro, ninguém, ou nada lido no round
      ("ERROU: não lido");
    - CONFERIR (a bola laranja): o programa tem um plant ou uma desativação e o gabarito ninguém.
    Plant e desativação valem igual: a planilha só tem a caixinha. O round que o programa não leu e
    em que o gabarito não tem nome não tem o que discordar: ACERTOU (numa tela só, o último round do
    mapa costuma ficar sem o ícone)."""
    col, diffs = {}, []
    truths = key.rounds if key is not None else {}
    for n in sorted(set(rounds) | {m for m, r in truths.items() if r.objective}):
        if n in skip:
            continue
        truth = truths[n].objective if n in truths else None
        names = [who for who in KILL_PLAYERS if truth and who in truth]
        expected = ", ".join(names) or "ninguém"
        ours = rounds.get(n)
        if ours is None:
            col[n] = f"{MISS}: não lido" if names else HIT
            if names:
                diffs.append(f"round {n}, objetivo: não lido no round, gabarito {expected}")
            continue
        who, kind = ours if ours else (None, "")
        did = _OBJ_KINDS.get(kind, "plantou ou desativou")
        if ours and not names:
            col[n] = f"{WARN}: {who or UNSURE}" + (" Objetivo" if who else "")
            diffs.append(f"round {n}, objetivo: programa {f'{who} ({did})' if who else f'diz que alguém do time {did} (?)'}"
                         f", gabarito ninguém")
            continue
        if ours and who is None:
            col[n] = HIT                # visto, sem o dono: vale o nome do gabarito
            continue
        got = {who} if ours else set()
        wrong = [f"{p} Objetivo" for p in KILL_PLAYERS if (p in got) != (p in names)]
        col[n] = HIT if not wrong else f"{MISS}: " + ", ".join(wrong)
        if wrong:
            diffs.append(f"round {n}, objetivo: programa {f'{who} ({did})' if ours else 'ninguém'}, "
                         f"gabarito {expected}")
    return col, diffs


def objective_wrong_columns(text: str, mark: str = MISS) -> set[str]:
    """As colunas de Objetivo erradas ("Kason Objetivo"...), pelo texto da coluna "Gabarito
    objetivo"; com ``mark=WARN``, as de conferir ("?" = as 5: o programa viu um plant ou uma
    desativação, sem saber de quem, que o gabarito não tem)."""
    if not (text or "").startswith(mark) or ":" not in text:
        return set()
    return {n.strip() for n in text.split(":", 1)[1].split(",")}


def _kills_text(kills: dict[str, int], died: set[str]) -> str:
    return ", ".join(f"{who} {kills.get(who, 0)}{' X' if who in died else ''}" for who in KILL_PLAYERS)


def kill_wrong_columns(text: str) -> set[str]:
    """As colunas de kills erradas ("Atom Kills", "GMZ Died"...), pelo texto da coluna "Gabarito kills"."""
    if not (text or "").startswith(MISS) or ":" not in text:
        return set()
    return {n.strip() for n in text.split(":", 1)[1].split(",")}


# --------------------------------------------------------------------------
# Várias planilhas de gabarito (W/L e/ou bans)
# --------------------------------------------------------------------------

@dataclass
class AnswerFile:
    """Uma planilha de gabarito escolhida, reconhecida pelos títulos das abas."""

    path: str
    keys: list[AnswerKey] | None        # None: nenhuma aba de W/L
    ban_keys: list[BanKey] | None       # None: nenhuma aba de bans
    kill_keys: list[KillKey] | None = None   # None: nenhuma aba de kills
    # planilha do Google lida da cópia baixada antes (sem internet): o aviso, com a data da cópia
    note: str | None = None
    # todas as partidas das abas, também as que ainda estão em branco (só o dia, o mapa e o time
    # importam): o time do título listado e ainda não preenchido não é "desconhecido" (``video_opponents``)
    listed: list = field(default_factory=list)

    @property
    def kind(self) -> str:
        """Do que é a planilha, em palavras ("" = não reconhecida)."""
        parts = []
        if self.keys is not None:
            parts.append(f"W/L, {len(self.keys)} mapa(s)")
        if self.ban_keys is not None:
            scores = " e placar final" if has_scores(self.ban_keys) else ""
            parts.append(f"bans{scores}, {len(self.ban_keys)} mapa(s)")
        if self.kill_keys is not None:
            parts.append(f"kills e OPK/OPD, {len(self.kill_keys)} mapa(s)")
        return " + ".join(parts)


def read_answer_file(path: str | Path, *, cached: bool = False) -> AnswerFile:
    """Lê uma planilha de gabarito de qualquer tipo (W/L, bans, kills, ou várias em abas diferentes).
    ``path`` também pode ser o link de uma planilha do Google Sheets (``fetch_sheet``; com
    ``cached``, a cópia já baixada serve, sem esperar a internet: só para mostrar o tipo na janela)."""
    link = is_sheet_link(str(path))
    local, note = fetch_sheet(str(path), cached=cached) if link else (path, None)
    keys, ban_keys, kill_keys, listed = _read_keys(Path(local))
    return AnswerFile(str(path).strip() if link else str(path), keys, ban_keys, kill_keys, note, listed)


_parsed: dict[str, tuple[tuple[int, int], tuple]] = {}   # arquivo -> (data e tamanho, gabaritos lidos)


def _read_keys(local: Path) -> tuple:
    """Os gabaritos de W/L, bans e kills do arquivo, lidos de novo só se ele mudou: a planilha do
    Google inteira (milhares de linhas) leva alguns segundos, e a janela e a fila leem várias vezes."""
    st = local.stat()
    stamp = (st.st_mtime_ns, st.st_size)
    name = str(local.resolve())
    hit = _parsed.get(name)
    if hit and hit[0] == stamp:
        return hit[1]
    tables = answer_tables(local)
    listed: list = []
    keys = (_answer_keys_from(tables, listed), _ban_keys_from(tables, listed), _kill_keys_from(tables, listed),
            listed)
    _parsed[name] = (stamp, keys)
    return keys


# --------------------------------------------------------------------------
# Planilha do Google Sheets pelo link
# --------------------------------------------------------------------------
# A planilha precisa estar compartilhada como "Qualquer pessoa com o link pode ver" (ou publicada
# na Web): o programa baixa a planilha inteira como .xlsx (todas as abas, só os valores) e lê como
# um arquivo. A planilha oficial pode continuar fechada: uma cópia com IMPORTRANGE só das abas de
# gabarito, essa sim compartilhada por link, se atualiza sozinha.

_SHEET_RE = re.compile(r"(?:https?://)?docs\.google\.com/spreadsheets/(?:u/\d+/)?d/(e/)?([A-Za-z0-9_-]{10,})")
SHEET_FRESH_S = 120.0          # baixada há menos que isso: usa a mesma (vários vídeos lidos juntos)
SHEET_TIMEOUT_S = 30.0
# link -> (quando foi baixada ou tentada, relógio do processo; o aviso, se ficou a cópia antiga)
_fetched: dict[str, tuple[float, str | None]] = {}
_fetching = threading.Lock()        # a janela e a fila podem pedir a mesma planilha ao mesmo tempo


class SheetError(RuntimeError):
    """A planilha do Google não pôde ser baixada (e não há cópia baixada antes)."""


def is_sheet_link(text: str) -> bool:
    return bool(_SHEET_RE.match((text or "").strip()))


def sheet_id(text: str) -> str | None:
    """O código da planilha do link (o mesmo com outra aba, ?gid= ou ?usp=); None se não é link."""
    m = _SHEET_RE.match((text or "").strip())
    return (m.group(1) or "") + m.group(2) if m else None


def sheet_export_url(link: str) -> str:
    """O endereço que devolve a planilha inteira em .xlsx."""
    m = _SHEET_RE.match(link.strip())
    if not m:
        raise ValueError(f"não é link de planilha do Google: {link}")
    if m.group(1):                                       # publicada na Web (.../d/e/2PACX.../pubhtml)
        return f"https://docs.google.com/spreadsheets/d/e/{m.group(2)}/pub?output=xlsx"
    return f"https://docs.google.com/spreadsheets/d/{m.group(2)}/export?format=xlsx"


def answer_name(path: str) -> str:
    """Nome da planilha para mostrar: o do arquivo, ou "planilha do Google (...fim do código)"."""
    m = _SHEET_RE.match((path or "").strip())
    if m:
        return f"planilha do Google (…{m.group(2)[-6:]})"
    return Path(path).name


def sheets_cache_dir() -> Path:
    import os

    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".cache")
    return Path(base) / "R6 Rounds" / "gabaritos"


def _download(url: str, timeout: float) -> bytes:
    import urllib.request

    request = urllib.request.Request(url, headers={"User-Agent": "R6Rounds"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def fetch_sheet(link: str, *, cache_dir: Path | None = None, download=None, now: float | None = None,
                cached: bool = False) -> tuple[Path, str | None]:
    """Baixa a planilha do link para a pasta de cache e devolve (arquivo, aviso).

    Baixada há menos de ``SHEET_FRESH_S``: usa a mesma (a fila lê os gabaritos várias vezes por vídeo).
    Sem internet (ou o Google fora do ar): usa a última cópia baixada, com o aviso dizendo de quando
    ela é. Planilha que não está compartilhada por link: o Google devolve a página de login em vez
    da planilha, e aí é erro (``SheetError``) com o que fazer, mesmo com cópia antiga (senão a
    conferência seguiria para sempre com ela, sem ninguém perceber). ``cached``: se já há cópia
    baixada, usa ela sem baixar de novo."""
    m = _SHEET_RE.match(link.strip())
    if not m:
        raise SheetError(f"não é link de planilha do Google: {link}")
    import time

    folder = cache_dir or sheets_cache_dir()
    target = folder / f"gabarito_{m.group(2)}.xlsx"
    key, clock = link.strip(), time.monotonic() if now is None else now
    # a cópia que já serve não espera o download que outra parte do programa esteja fazendo
    hit = _usable_copy(key, target, clock, cached)
    if hit is not None:
        return hit
    with _fetching:
        return _usable_copy(key, target, clock, cached) or _fetch_locked(key, target, download, clock)


def _usable_copy(key: str, target: Path, clock: float, cached: bool) -> tuple[Path, str | None] | None:
    if not target.exists():
        return None
    if cached:
        return target, None
    last = _fetched.get(key)
    if last is not None and clock - last[0] < SHEET_FRESH_S:
        return target, last[1]
    return None


def _old_copy_note(target: Path, problem: str) -> str:
    when = dt.datetime.fromtimestamp(target.stat().st_mtime).strftime("%d/%m %H:%M")
    return f"{problem}: usando a cópia baixada em {when}, que pode estar desatualizada"


def _fetch_locked(key: str, target: Path, download, clock: float) -> tuple[Path, str | None]:
    try:
        data = (download or _download)(sheet_export_url(key), SHEET_TIMEOUT_S)
    except Exception as exc:  # noqa: BLE001 - sem internet, Google fora do ar, link apagado...
        code = getattr(exc, "code", None)
        if code in (401, 403):
            raise SheetError(_NOT_SHARED) from exc
        if code == 404:
            raise SheetError("não achei a planilha do Google desse link: ela foi apagada, ou não está "
                             "compartilhada por link (no Google Sheets, Compartilhar > Acesso geral > "
                             "\"Qualquer pessoa com o link\")") from exc
        if target.exists():
            # (sem tentar de novo por um tempo: cada tentativa sem internet pode levar 30 s)
            note = _old_copy_note(target, f"não consegui baixar a planilha do Google ({exc})")
            _fetched[key] = (clock, note)
            return target, note
        raise SheetError(f"não consegui baixar a planilha do Google ({exc}) e não há cópia baixada antes") from exc
    if data[:2] != b"PK":
        raise SheetError(_NOT_SHARED)
    part = target.with_suffix(".baixando")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        part.write_bytes(data)
        _replace(part, target)
    except OSError as exc:
        # (antivírus ou a cópia aberta noutra leitura): fica a cópia de antes, se houver
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass
        if not target.exists():
            raise SheetError(f"baixei a planilha do Google, mas não consegui gravar em {target.parent} ({exc})") from exc
        return target, _old_copy_note(target, f"baixei a planilha do Google, mas não consegui gravar a cópia nova ({exc})")
    _fetched[key] = (clock, None)
    return target, None


def _replace(part: Path, target: Path, tries: int = 5) -> None:
    """Troca a cópia; no Windows, falha enquanto alguém lê a de antes: tenta de novo um pouco depois."""
    import time

    for attempt in range(tries):
        try:
            part.replace(target)
            return
        except PermissionError:
            if attempt == tries - 1:
                raise
            time.sleep(0.2)


_NOT_SHARED = ("a planilha do Google não está compartilhada por link: no Google Sheets, clique em "
               "Compartilhar e, em Acesso geral, escolha \"Qualquer pessoa com o link\" (Leitor)")


def combine(files: list[AnswerFile]) -> tuple[list[AnswerKey] | None, list[BanKey] | None, list[KillKey] | None]:
    """Os gabaritos de W/L, de bans e de kills de todas as planilhas, na ordem em que foram
    escolhidas (None = nenhuma planilha daquele tipo).

    O mesmo mapa (dia, mapa e adversário) preenchido em duas planilhas entra uma vez só: vale o
    da planilha do Google; entre arquivos, o da escolhida por último. Senão a planilha do Google
    junto das planilhas antigas deixaria todo mapa com "mais de um gabarito" e nada seria conferido."""
    rank = sorted(range(len(files)), key=lambda i: (not is_sheet_link(files[i].path), -i))

    def merged(get, filled, carry=None):
        lists = [get(f) for f in files]
        if all(x is None for x in lists):
            return None

        def twin(i: int, k, j: int, o) -> bool:
            """O mesmo mapa da mesma partida em duas planilhas: dia, mapa e time batem, e nenhum
            dos dois bate melhor com outra linha da planilha do outro (o "LOS" de uma não é o
            par do "LOS Academy" da outra, se ela também tem o "LOS")."""
            match = _map_match(k, o)
            return match >= 2.0 and (match >= 3.0 or not (
                any(_map_match(k, x) > match for x in lists[j] or [])
                or any(_map_match(x, o) > match for x in lists[i] or [])))

        chosen: list[tuple] = []                       # (planilha, gabarito) que já entraram
        dropped: list[tuple] = []                      # os que saíram: o mapa veio de outra planilha
        for i in rank:
            for k in lists[i] or []:
                twins = [(j, o) for j, o in chosen if j != i and twin(i, k, j, o)]
                if any(filled(o) for _, o in twins) or (twins and not filled(k)):
                    dropped.append((i, k))
                    continue                           # o mapa já veio de uma planilha que vale mais
                gone = {id(o) for _, o in twins}               # (o das outras estava em branco)
                dropped += [c for c in chosen if id(c[1]) in gone]
                chosen = [c for c in chosen if id(c[1]) not in gone]
                chosen.append((i, k))
        keep = {(i, id(k)) for i, k in chosen}       # (a mesma planilha lida duas vezes traz os mesmos objetos)
        out = [(i, k) for i, x in enumerate(lists) for k in x or [] if (i, id(k)) in keep]
        if carry is not None:
            dropped.sort(key=lambda c: rank.index(c[0]))
            out = carry(out, dropped, twin)
        return [replace(k, position=n) for n, (_, k) in enumerate(out)]

    def with_dropped_scores(out: list[tuple], dropped: list[tuple], twin) -> list[tuple]:
        """O mapa com os bans numa planilha e o placar final em outra (a linha que saiu acima, em
        branco nos bans) fica com os dois: o placar de quem saiu vai para a linha que ficou no
        lugar dela, quando é uma só e está sem placar. Nunca para a linha de um time de nome
        parecido que tem a sua própria linha, nem para o mapa que já tem o placar em outra linha
        (ele ficaria com dois)."""
        for j, o in dropped:
            if o.score:
                mates = [n for n, (i, k) in enumerate(out) if i != j and twin(i, k, j, o)]
                if len(mates) == 1 and not out[mates[0]][1].score:
                    i, k = out[mates[0]]
                    out[mates[0]] = (i, replace(k, score=o.score))
        return out

    return (merged(lambda f: f.keys, lambda k: bool(k.results)),
            merged(lambda f: f.ban_keys, lambda k: k.has_bans, with_dropped_scores),
            merged(lambda f: f.kill_keys, lambda k: True))


def _map_match(a, b) -> float:
    """Quanto dois gabaritos são do mesmo mapa da mesma partida: 0 = não são (outro dia, outro
    mapa ou outro time); 3 = dia, mapa e time iguais; entre os dois, time de nome parecido."""
    if a.date != b.date or a.map_name != b.map_name:
        return 0.0
    if not _plain(a.opponent) or not _plain(b.opponent):
        return 3.0 if not _plain(a.opponent) and not _plain(b.opponent) else 0.0
    return opponent_score(a.opponent, b.opponent)


def _same_map(a, b) -> bool:
    """Dois gabaritos do mesmo mapa da mesma partida?"""
    return _map_match(a, b) >= 2.0


def ban_marks(key: BanKey | None, values) -> tuple[str, list[int], list[str]]:
    """Confere os 12 bans de um mapa (na ordem das colunas da planilha) com o gabarito.

    Devolve o texto da coluna "Gabarito bans" ("ACERTOU", ou "ERROU: Nosso DEF 2,
    Deles ATK 3" com as colunas erradas), as colunas erradas e as diferenças, em
    palavras. Texto vazio: sem gabarito, sem bans lidos ou nada preenchido no
    gabarito. Ban que o programa não viu ("?") e o gabarito tem conta como erro
    (como o round que o programa não achou)."""
    from .bans import SHEET_TITLES

    if key is None or not values:
        return "", [], []
    wrong, diffs, compared = [], [], 0
    for i, expected in enumerate(key.values):
        if expected in ("", "?"):
            continue
        compared += 1
        ours = ban_value(values[i]) if i < len(values) else ""
        if ours != expected:
            wrong.append(i)
            diffs.append(f"{SHEET_TITLES[i]}: programa {ours or '?'}, gabarito {expected}")
    if not compared:
        return "", [], []
    return (HIT if not wrong else f"{MISS}: " + ", ".join(SHEET_TITLES[i] for i in wrong)), wrong, diffs


def ban_wrong_columns(text: str) -> set[int]:
    """As colunas de bans erradas, pelo texto da coluna "Gabarito bans" (para pintar de vermelho)."""
    from .bans import SHEET_TITLES

    if not (text or "").startswith(MISS):
        return set()
    index = {_plain(t): i for i, t in enumerate(SHEET_TITLES)}
    names = text.split(":", 1)[1] if ":" in text else ""
    return {index[_plain(n)] for n in names.split(",") if _plain(n) in index}


def score_mark(key: BanKey | None, results: list[str]) -> str:
    """Confere o placar final de um mapa (``results``: o W, L ou ? de cada round do programa)
    com o do gabarito (a coluna RESULT da linha do mapa: mesmo dia, mapa e adversário).

    Devolve o texto da coluna "Gabarito placar": "ACERTOU", ou "ERROU: gabarito 7x5"; vazio
    sem gabarito (mapa não achado ou placar em branco). Round que o programa deixou sem
    decisão ("7x4 (1 ?)") não fecha com placar nenhum: é erro, como no W/L."""
    from .report import final_score

    if key is None or not key.score:
        return ""
    return HIT if final_score(list(results)) == key.score else f"{MISS}: gabarito {key.score}"


# --------------------------------------------------------------------------
# Comparação (depois da análise)
# --------------------------------------------------------------------------

@dataclass
class MapCheck:
    map_number: int
    status: str | None              # ACERTOU, ERROU ou None (sem gabarito) do W/L
    key: AnswerKey | None = None
    compared: int = 0
    differences: list[str] = field(default_factory=list)
    note: str = ""
    wl_checked: bool = True         # False: só a planilha de gabarito dos bans foi escolhida
    # Bans (planilha de gabarito dos bans), se ela foi escolhida
    bans_checked: bool = False
    ban_key: BanKey | None = None
    ban_mark: str = ""              # coluna "Gabarito bans": ACERTOU / "ERROU: Nosso DEF 2, ..." / ""
    ban_differences: list[str] = field(default_factory=list)
    ban_note: str = ""
    # Placar final (a coluna RESULT da mesma planilha dos bans), se a planilha tem a coluna
    score_checked: bool = False
    score_key: BanKey | None = None  # a linha do mapa com o placar (quase sempre a mesma dos bans)
    score_mark: str = ""            # coluna "Gabarito placar": ACERTOU / "ERROU: gabarito 7x5" / ""
    score_ours: str = ""            # o placar final do programa ("7x5"; "7x4 (1 ?)")
    score_note: str = ""            # por que o placar ficou sem conferência
    # Kills e primeiro duelo (planilha de gabarito dos kills), se ela foi escolhida
    kills_checked: bool = False
    kill_key: KillKey | None = None
    kill_marks: dict[int, str] = field(default_factory=dict)    # round -> coluna "Gabarito kills"
    op_marks: dict[int, str] = field(default_factory=dict)      # round -> coluna "Gabarito OP"
    kill_differences: list[str] = field(default_factory=list)
    kill_note: str = ""
    # Objetivo (as caixinhas de quem plantou ou desativou, na mesma planilha dos kills)
    obj_marks: dict[int, str] = field(default_factory=dict)     # round -> coluna "Gabarito objetivo"
    obj_differences: list[str] = field(default_factory=list)
    # o adversário do título não está na planilha (``video_opponents``): conferido pelo dia e pelo
    # mapa, ou por que não foi
    opponent_note: str = ""

    @property
    def ban_status(self) -> str | None:
        return self.ban_mark.split(":")[0] if self.ban_mark else None

    @property
    def score_status(self) -> str | None:
        """ACERTOU ou ERROU do placar final; None sem gabarito do placar para o mapa."""
        return self.score_mark.split(":")[0] if self.score_mark else None

    @property
    def kill_status(self) -> str | None:
        """ACERTOU se todos os rounds conferidos acertaram os kills e as mortes; None sem conferência."""
        if not self.kill_marks:
            return None
        return HIT if all(m == HIT for m in self.kill_marks.values()) else MISS

    @property
    def op_status(self) -> str | None:
        if not self.op_marks:
            return None
        return HIT if all(m == HIT for m in self.op_marks.values()) else MISS

    @property
    def obj_status(self) -> str | None:
        """ERROU se algum round errou o Objetivo; senão CONFERIR (``WARN``) se em algum o programa
        tem um plant ou uma desativação que o gabarito não tem; senão ACERTOU. None só sem nenhum
        round conferido (nenhuma planilha de kills escolhida, o mapa que não está em parte nenhuma
        da planilha, ou o mapa sem rounds no vídeo)."""
        marks = list(self.obj_marks.values())
        if not marks:
            return None
        for status in (MISS, WARN):
            if any(m.startswith(status) for m in marks):
                return status
        return HIT

    def text(self) -> str:
        lines = [f"Mapa {self.map_number}: {self.opponent_note}"] if self.opponent_note else []
        if self.wl_checked:
            if self.status is None:
                lines.append(f"Mapa {self.map_number}: sem gabarito ({self.note or 'partida não encontrada na planilha'})")
            else:
                partial = (f", gabarito parcial: {self.compared} round(s) conferido(s)"
                           if self.key and self.key.partial else "")
                lines.append(f"Mapa {self.map_number}: {self.status} (gabarito: {self.key.label}{partial})")
                lines += [f"    {d}" for d in self.differences]
        if self.score_checked:
            if self.score_status is None:
                why = self.score_note or "mapa não encontrado na planilha do placar final"
                lines.append(f"Mapa {self.map_number}, placar final: sem conferência ({why})")
            else:
                found = (self.score_ours if self.score_status == HIT
                         else f"programa {self.score_ours}, gabarito {self.score_key.score}")
                lines.append(f"Mapa {self.map_number}, placar final: {self.score_status}, {found} "
                             f"(gabarito: {self.score_key.label})")
        if self.bans_checked:
            if self.ban_status is None:
                why = self.ban_note or "mapa não encontrado na planilha de bans"
                lines.append(f"Mapa {self.map_number}, bans: sem conferência ({why})")
            else:
                lines.append(f"Mapa {self.map_number}, bans: {self.ban_status} (gabarito: {self.ban_key.label})")
                lines += [f"    {d}" for d in self.ban_differences]
        if self.kills_checked:
            if self.kill_status is None and self.op_status is None:
                why = self.kill_note or ("o gabarito deste mapa não tem kills nem primeiro duelo"
                                         if self.kill_key is not None else "mapa não encontrado na planilha de kills")
                lines.append(f"Mapa {self.map_number}, kills: sem conferência ({why})")
            else:
                for name, status, marks in (("kills", self.kill_status, self.kill_marks),
                                            ("primeiro duelo (OPK/OPD)", self.op_status, self.op_marks)):
                    if status is not None:
                        right = sum(m == HIT for m in marks.values())
                        lines.append(f"Mapa {self.map_number}, {name}: {status}, {right} de {len(marks)} round(s) "
                                     f"(gabarito: {self.kill_key.label})")
                lines += [f"    {d}" for d in self.kill_differences]
            if self.obj_status is None and self.kill_key is None:
                lines.append(f"Mapa {self.map_number}, objetivo: sem conferência (mapa não encontrado na planilha)")
            if self.obj_status is not None:
                marks = list(self.obj_marks.values())
                extra = sum(m.startswith(WARN) for m in marks)
                line = (f"Mapa {self.map_number}, objetivo: {self.obj_status}, {marks.count(HIT)} de "
                        f"{len(marks) - extra} round(s)")
                if extra:
                    line += f", mais {extra} com plant ou desativação que o gabarito não tem"
                label = self.kill_key.label if self.kill_key is not None else "sem a partida na planilha: ninguém"
                lines.append(f"{line} (gabarito: {label})")
                lines += [f"    {d}" for d in self.obj_differences]
        return "\n".join(lines)


# Palavras que não mudam o time ("Team BDS" é o "BDS"; "SESH Esports" é o "SESH")
_GENERIC_WORDS = {"team", "esports", "esport", "gaming", "gg", "club", "clan"}


def _words(name: str | None) -> list[str]:
    return re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKD", team_name(name)).encode("ascii", "ignore")
                      .decode().lower())


def _squad(name: str | None) -> set[str]:
    """As palavras do nome que indicam outro time do mesmo clube ("ACADEMY", "2", "FE"...)."""
    return set(_words(name)) & _OTHER_SQUAD


def _same_team(a: str, b: str) -> bool:
    """Dois adversários da planilha são o mesmo time? O mesmo time conhecido (``TEAMS``) ou o mesmo nome sem
    as palavras que não mudam o time ("Team BDS" e "BDS", "SESH" e "SESH Esports"). Nome que só começa
    igual não ("M8" e "M80" são dois times), nem o time e a academia dele ("LOS" e "LOS Academy"). Os
    dois em branco também são o mesmo."""
    if not _plain(a) or not _plain(b):
        return not _plain(a) and not _plain(b)
    ka, kb = known_team(a), known_team(b)
    if ka and kb:
        return ka == kb
    core_a = "".join(w for w in _words(a) if w not in _GENERIC_WORDS and w not in _OTHER_SQUAD)
    core_b = "".join(w for w in _words(b) if w not in _GENERIC_WORDS and w not in _OTHER_SQUAD)
    same = core_a == core_b if core_a and core_b else _plain(a) == _plain(b)
    return same and _squad(a) == _squad(b)


def listed_rows(files: list) -> list:
    """Todas as partidas listadas nas planilhas escolhidas (``AnswerFile.listed``), também as em branco."""
    return [k for f in files for k in (getattr(f, "listed", None) or [])]


def video_opponents(map_names, date_iso: str | None, opponent: str | None, *sheets) -> tuple[dict[str, str], str]:
    """O adversário com que cada mapa do vídeo procura o gabarito quando o do título não está na planilha
    (pedido do analista, 18/12: o time de nome que o programa não conhece, como era o "5 Fears" antes de
    entrar em ``TEAMS``, deixava a live inteira sem conferência).

    Devolve ({mapa: adversário da planilha}, aviso). Vazio, o vídeo procura como sempre, com o
    adversário do título (e os mapas ficam sem conferência). Os mapas são conferidos pelo dia e pelo
    mapa, contra o time que a planilha tem, só sem nenhuma dúvida:

    - o adversário do título não é um time conhecido (``TEAMS``: um time conhecido fora da planilha é
      outro jogo) e não se parece com nenhum time da planilha do dia antes ao dia depois do vídeo
      (``opponent_score`` nem ``_same_team``: "BDS" é o "Team BDS"), contando as partidas listadas e
      ainda em branco, também as sem o mapa (``listed_rows``);
    - TODOS os mapas do vídeo estão na planilha no dia do vídeo, cada um contra um time só, e o mesmo
      time em todos ("dois Bank no mesmo dia contra dois adversários diferentes" é dúvida, palavras do
      analista; o mapa do vídeo que não está no dia é sinal de outro jogo);
    - nenhum mapa do vídeo ficou sem nome (o mapa sem nome pode ser de outro jogo do dia);
    - esse time e o do título são do mesmo elenco (o "TL Academy" não é conferido com a Team Liquid);
    - nenhum outro jogo do dia antes ao dia depois tem tantos mapas do vídeo (``_better_match``: a live
      pode ser de outro dia).

    A procura depois fica no dia do vídeo (``same_day`` do ``find_key``). O aviso diz o que aconteceu
    (vai no gabarito.txt de cada mapa). ``sheets``: as listas do W/L, dos bans e placar, dos kills e as
    partidas listadas (None = não escolhida)."""
    sheets = [s for s in sheets if s]
    if not _plain(opponent) or known_team(opponent) or not date_iso or not sheets:
        return {}, ""                    # sem adversário no título, ou um time conhecido: como sempre
    date = dt.date.fromisoformat(date_iso)
    nearby = [k for s in sheets for k in s if abs((k.date - date).days) <= 1]
    if any(opponent_score(opponent, k.opponent) > 0 or _same_team(opponent, k.opponent) for k in nearby):
        return {}, ""                    # o título bate com algum time da planilha: procura como sempre
    map_names = list(map_names)
    targets = list(dict.fromkeys(canonical_map(m) for m in map_names if not _unnamed(m)))
    per_map: dict[str, list[str]] = {}
    for target in targets:
        teams: list[str] = []
        for k in nearby:
            if k.date == date and k.map_name == target and not any(_same_team(k.opponent, t) for t in teams):
                teams.append(k.opponent)
        per_map[target] = teams
    if not any(per_map.values()):
        return {}, ""                    # nenhum mapa do vídeo no dia: nada a dizer
    who = f'o adversário do título ("{opponent}") não está na planilha'
    day = date.isoformat()
    unnamed = [m for m in map_names if _unnamed(m)]
    if unnamed:
        return {}, (f"{who}, e {'um mapa' if len(unnamed) == 1 else f'{len(unnamed)} mapas'} do vídeo "
                    f"{'ficou' if len(unnamed) == 1 else 'ficaram'} sem nome (pode ser outro jogo do dia): "
                    f"sem conferência")
    for target, teams in per_map.items():
        if len(teams) > 1:
            return {}, (f"{who}, e a planilha tem {target} contra mais de um time em {day} "
                        f"({', '.join(t or '?' for t in teams)}): sem conferência")
    teams = []
    for found_teams in per_map.values():
        if found_teams and not any(_same_team(found_teams[0], t) for t in teams):
            teams.append(found_teams[0])
    if len(teams) > 1:
        return {}, (f"{who}, e os mapas do vídeo batem com times diferentes nesse dia "
                    f"({', '.join(t or '?' for t in teams)}): sem conferência")
    team = teams[0]
    missing = [target for target, found_teams in per_map.items() if not found_teams]
    if missing:
        return {}, (f"{who}, e {', '.join(missing)} do vídeo não {'está' if len(missing) == 1 else 'estão'} "
                    f"na planilha em {day} (o jogo de {team or '?'} nesse dia pode ser outro): sem conferência")
    if _squad(team) != _squad(opponent):
        return {}, f"{who}, e o time da planilha nesse dia ({team or '?'}) é de outro elenco: sem conferência"
    rival = _better_match(targets, date, team, nearby)
    if rival:
        return {}, (f"{who}, e {rival} tem tantos mapas do vídeo quanto {team or '?'} em {day}: "
                    f"sem conferência (a live pode ser de outro dia)")
    return {target: team for target in targets}, f"{who}: conferido pelo dia e pelo mapa, contra {team or '?'}"


_NO_NAME_RE = re.compile(r"Mapa \d+")


def _unnamed(map_name) -> bool:
    """O mapa do vídeo sem nome lido: None na análise, "Mapa N" nas planilhas de resultado."""
    return not map_name or bool(_NO_NAME_RE.fullmatch(str(map_name).strip()))


def _better_match(targets, date: dt.date, team: str, nearby: list) -> str:
    """Outro jogo da planilha (um time num dia, do dia antes ao dia depois do vídeo) com tantos mapas do
    vídeo quanto o do ``team`` no dia do vídeo: "time (dia)", ou "" se o do dia do vídeo é o que tem mais.

    A data do vídeo é a do começo da live; a da planilha pode ser a do dia seguinte (live depois da
    meia-noite) ou a do título. Sem o adversário para casar, o mapa do dia do vídeo pode ser de outro jogo:
    o jogo de verdade, no dia vizinho, tem os mapas do vídeo (medido nas lives de treino com a data mudada
    um dia para trás e para frente)."""
    targets = set(targets)
    games: list[tuple[str, dt.date, set]] = []
    for k in nearby:
        if k.map_name not in targets:
            continue
        for name, day, maps in games:
            if day == k.date and _same_team(name, k.opponent):
                maps.add(k.map_name)
                break
        else:
            games.append((k.opponent, k.date, {k.map_name}))
    ours = max((len(maps) for name, day, maps in games if day == date and _same_team(name, team)), default=0)
    for name, day, maps in games:
        if not (day == date and _same_team(name, team)) and len(maps) >= ours:
            return f"{name or '?'} ({day.isoformat()})"
    return ""


def in_answer_key(map_name: str | None, date_iso: str | None, opponent: str | None, *sheets,
                  same_day: bool = False) -> bool:
    """O mapa (dia, mapa e adversário, como no ``find_key``) está em alguma parte da planilha de
    gabaritos (``sheets``: as listas do W/L, dos bans e placar, dos kills; None = não escolhida),
    mesmo com a linha em branco ou em mais de uma linha? Sem ele em parte nenhuma (o adversário do
    título não bate, outra data), o Objetivo fica sem conferência."""
    return any(sheet is not None and _find_rows(sheet, map_name, date_iso, opponent, same_day)[0] for sheet in sheets)


def find_key(keys: list[AnswerKey], map_name: str | None, date_iso: str | None, opponent: str | None,
             same_day: bool = False) -> tuple[AnswerKey | None, str]:
    """Gabarito do mesmo mapa, no dia do vídeo, CONTRA O MESMO ADVERSÁRIO.

    O adversário (do título do vídeo) tem que bater com o da planilha, pelo nome,
    pela abreviação (``TEAMS``) ou pelas iniciais ("C9" ~ "Cloud9"): gabarito de outro time nunca é usado,
    mesmo com data e mapa iguais. Com o adversário batendo pelo nome, aceita 1
    dia de diferença (live depois da meia-noite). Sem adversário no título, vale
    só data + mapa, e só se houver um gabarito possível. ``same_day``: sem o dia vizinho (o adversário
    veio de ``video_opponents``, pelo dia do vídeo).
    """
    rows, note = _find_rows(keys, map_name, date_iso, opponent, same_day)
    return (rows[0], "") if len(rows) == 1 else (None, note)


def _find_rows(keys: list, map_name: str | None, date_iso: str | None, opponent: str | None,
               same_day: bool = False) -> tuple[list, str]:
    """A procura do ``find_key``: as linhas que valem para o mapa e, sem uma linha só, o motivo.
    Uma linha: é o gabarito. Mais de uma: empataram (o motivo é "mais de um gabarito"). Nenhuma:
    o motivo diz o que a planilha tem."""
    if not map_name:
        return [], "nome do mapa não foi lido"
    if not date_iso:
        return [], "data do vídeo desconhecida"
    date = dt.date.fromisoformat(date_iso)
    target = canonical_map(map_name)
    same_map = [k for k in keys if k.map_name == target]
    on_day = [k for k in same_map if k.date == date]
    if not _plain(opponent):
        if len(on_day) == 1:
            return on_day, ""
        if not on_day:
            return [], f"nenhum gabarito de {target} em {date_iso}"
        return on_day, f"mais de um gabarito de {target} em {date_iso} e o título não diz o adversário"
    neighbors = [] if same_day else [k for k in same_map if abs((k.date - date).days) == 1]
    for pool, minimum in ((on_day, 0.0), (neighbors, 2.0)):
        scored = sorted(((opponent_score(opponent, k.opponent), i, k) for i, k in enumerate(pool)),
                        key=lambda x: (-x[0], x[1]))
        scored = [x for x in scored if x[0] > minimum]
        if scored:
            best = [k for score, _, k in scored if score == scored[0][0]]
            return best, (f"mais de um gabarito de {target} contra {opponent} perto de {date_iso}"
                          if len(best) > 1 else "")
    others = sorted({k.opponent for k in on_day if k.opponent})
    if others:
        return [], (f"o gabarito de {target} em {date_iso} é contra {', '.join(others)}, "
                    f"não contra {opponent} (do título do vídeo)")
    return [], f"nenhum gabarito de {target} contra {opponent} em {date_iso}" + _maps_nearby(keys, date, opponent)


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


def round_kills(match) -> dict[int, tuple | None]:
    """Round (na ordem do mapa, como no W/L) -> (kills, mortes, primeiro duelo) lidos do kill feed,
    ou None se o feed não foi lido no round."""
    out = {}
    for n, ev in enumerate(match.rounds, start=1):
        rk = getattr(ev, "kills", None)
        out[n] = None if rk is None or getattr(rk, "not_read", False) else (dict(rk.kills), set(rk.died), rk.opening)
    return out


def round_objectives(match) -> dict[int, tuple | None]:
    """Round (na ordem do mapa) -> o Objetivo lido (``killfeed.RoundKills.objective``): () ninguém,
    (jogador ou None, "plant"/"defuse"), ou None se não foi lido no round."""
    return {n: getattr(getattr(ev, "kills", None), "objective", None) for n, ev in enumerate(match.rounds, start=1)}


# Mapa achado na planilha (a linha dele tem os bans, ou o placar final) sem o que conferir
BLANK_SCORE = "o placar final deste mapa está em branco no gabarito"
BLANK_BANS = "os bans deste mapa estão em branco no gabarito"


def odd_score(text: str) -> str:
    """O motivo do placar sem conferência quando a célula tem alguma coisa que não é um placar.
    Só números e sinais ("46208", "05/07/2026", "7:05:00") é o que sobra de um "7-5" ou "7:5"
    digitado numa célula comum: a planilha guarda uma data ou uma hora."""
    if re.search(r"[^\W\d_]", text):
        how = 'escreva só o placar, como em "7x5"'
    else:
        how = 'a planilha transforma "7-5" em data e "7:5" em hora; escreva o placar como "7x5"'
    return f'o placar final deste mapa no gabarito não foi entendido ("{text}"): {how}'


def find_map_keys(ban_keys: list[BanKey], map_name: str | None, date_iso: str | None, opponent: str | None,
                  same_day: bool = False) -> tuple[BanKey | None, str, BanKey | None, str]:
    """Os gabaritos de um mapa na tabela de um mapa por linha: (o dos bans, por que não achou, o
    do placar final, por que não achou).

    Primeiro a linha do mapa na tabela inteira, com a procura do ``find_key`` (dia, mapa e
    adversário); os bans e o placar final saem DELA. O que ela não tem fica "em branco no
    gabarito": nunca vem da linha de outro time de nome parecido (o RESULT em branco do "LOS
    Academy" não é o do "LOS" do mesmo dia e mapa) nem da linha do dia vizinho. O mesmo mapa
    em duas linhas (dia, mapa e adversário iguais: os bans numa, o placar final na outra): cada
    um sai da linha que o tem, e a linha só com o placar, que desde a 0.17.11 entra na lista,
    não deixa os bans da outra com "mais de um gabarito". Duas linhas com a mesma coisa, ou de
    times diferentes, continuam sendo "mais de um gabarito"; e duas linhas com bans diferentes
    são dois jogos do mesmo mapa no dia: o placar que só uma delas tem não se sabe de qual
    jogo é, e também não é conferido."""
    rows, note = _find_rows(ban_keys, map_name, date_iso, opponent, same_day)
    if any(not _same_map(rows[0], k) for k in rows[1:]):
        rows = []                                  # empate entre times diferentes: não se sabe qual é o do vídeo
    with_bans = [k for k in rows if k.has_bans]
    with_score = [k for k in rows if k.score]
    two_games = any(k.values != with_bans[0].values for k in with_bans[1:])
    ban = with_bans[0] if len(with_bans) == 1 else None
    score = with_score[0] if len(with_score) == 1 and not two_games else None
    odd = next((k.score_text for k in rows if k.score_text), "")
    why_ban = "" if ban else BLANK_BANS if rows and not with_bans else note
    why_score = "" if score else (odd_score(odd) if odd else BLANK_SCORE) if rows and not with_score else note
    return ban, why_ban, score, why_score


def not_in_vod(match) -> set[int]:
    """Os rounds (na ordem do mapa) que não estão no vídeo (NOT IN THE VOD: jogados antes de a
    gravação começar): ficam fora da conferência dos kills, do primeiro duelo e do Objetivo (o
    resultado deles vem do placar e o W/L continua conferido). CAG 12/4, 2º vídeo: os rounds 1 a 4
    do Kafe saíam "ERROU: kill feed não lido"."""
    return {n for n, ev in enumerate(match.rounds, start=1) if getattr(ev, "before_recording", False)}


def compare(maps, source, keys: list[AnswerKey] | None, ban_keys: list[BanKey] | None = None,
            kill_keys: list[KillKey] | None = None, kills_note: str | None = None,
            listed: list | None = None) -> list[MapCheck]:
    """Confere cada mapa do vídeo com o gabarito da mesma partida (data + mapa; adversário desempata):
    o W/L com ``keys``, os bans e o placar final com ``ban_keys`` e os kills, o primeiro duelo e o
    Objetivo com ``kill_keys`` (None = planilha não escolhida). ``kills_note``: por que a análise
    não leu os kills. ``listed``: todas as partidas das planilhas, também as em branco
    (``listed_rows``), para o adversário do título que não está na planilha (``video_opponents``)."""
    from .report import final_score, source_opponent

    title_opponent = source_opponent(source)
    date_iso = source.date if source is not None else None
    # o adversário do título que não está na planilha: cada mapa sem dúvida procura pelo time que a
    # planilha tem no dia (``video_opponents``, pedido do analista em 18/12)
    found, opponent_note = video_opponents([m.name for m in maps], date_iso, title_opponent,
                                           keys, ban_keys, kill_keys, listed)
    checks = []
    for match in maps:
        exact = bool(match.name) and canonical_map(match.name) in found
        opponent = found[canonical_map(match.name)] if exact else title_opponent
        if keys is None:
            check = MapCheck(match.number, None, wl_checked=False)
        else:
            key, note = find_key(keys, match.name, date_iso, opponent, exact)
            if key is None:
                check = MapCheck(match.number, None, note=note)
            else:
                diffs = []
                for n, expected in sorted(key.results.items()):
                    ours = match.rounds[n - 1].result if n <= len(match.rounds) else None
                    if ours != expected:
                        diffs.append(f"round {n}: programa {ours or 'não encontrou o round'}, gabarito {expected}")
                check = MapCheck(match.number, MISS if diffs else HIT, key, len(key.results), diffs)
        if ban_keys is not None:
            check.bans_checked = True
            # (a planilha só de bans, sem a coluna do placar final, não mostra nada do placar)
            check.score_checked = has_scores(ban_keys)
            check.ban_key, check.ban_note, check.score_key, check.score_note = find_map_keys(
                ban_keys, match.name, date_iso, opponent, exact)
            if check.ban_key is not None:
                if match.bans is None:
                    check.ban_note = "os bans não foram lidos nesta análise"
                else:
                    check.ban_mark, _, check.ban_differences = ban_marks(check.ban_key, match.bans.sheet_values())
            if check.score_key is not None:
                results = [ev.result for ev in match.rounds]
                check.score_mark, check.score_ours = score_mark(check.score_key, results), final_score(results)
        if kill_keys is not None:
            check.kills_checked = True
            check.kill_key, check.kill_note = find_key(kill_keys, match.name, date_iso, opponent, exact)
            skip = not_in_vod(match)
            if check.kill_key is not None:
                ours = round_kills(match)
                if all(v is None for v in ours.values()):
                    check.kill_note = kills_note or "os kills não foram lidos nesta análise (caixinha \"Ler kills e mortes\")"
                else:
                    check.kill_marks, check.op_marks, check.kill_differences = kill_marks(check.kill_key, ours, skip)
            # O Objetivo: o round sem nada no gabarito, ou o mapa que está na planilha sem a partida
            # na parte dos kills (5F 3/12), é "ninguém"; o mapa que não está em parte nenhuma da
            # planilha fica sem conferência, "—" como as outras colunas (analista, 18/12: G2 5/6)
            if in_answer_key(match.name, date_iso, opponent, keys, ban_keys, kill_keys, same_day=exact):
                check.obj_marks, check.obj_differences = objective_marks(check.kill_key, round_objectives(match), skip)
        if opponent_note and (not found or exact):
            check.opponent_note = opponent_note
        checks.append(check)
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
