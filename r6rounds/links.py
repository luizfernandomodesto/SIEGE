"""Links de vídeo: ler de uma planilha e tirar os repetidos.

Dois links são o mesmo vídeo quando têm o mesmo ID do YouTube, mesmo com
parâmetros diferentes (``?si=...``, ``&t=3064``: o programa analisa o vídeo
inteiro de qualquer jeito)::

    https://www.youtube.com/live/CtfI9QzdeJs?si=W57Vss2lLmLeabJL&t=3064
    https://youtu.be/CtfI9QzdeJs?t=6505
    https://www.youtube.com/watch?v=CtfI9QzdeJs
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from xml.etree import ElementTree

SPREADSHEET_TYPES = [
    ("Planilhas e listas de links", "*.xlsx *.xlsm *.csv *.txt *.tsv *.ods *.xls"),
    ("Todos os arquivos", "*.*"),
]

# Só caracteres de URL (ASCII): o link termina no primeiro espaço, aspas,
# parêntese, vírgula, ponto e vírgula ou byte estranho (planilha .xls).
_URL_RE = re.compile(
    r"(?:https?://|(?<![\w./])(?:www\.|m\.)?(?:youtube\.com|youtu\.be)/)[A-Za-z0-9\-._~:/?#@!$&*+=%]+", re.I)
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_YT_HOSTS = ("youtube.com", "youtu.be", "youtube-nocookie.com")


def youtube_id(link: str) -> str | None:
    """ID do vídeo num link do YouTube (watch, live, youtu.be, shorts, embed), ou None."""
    text = link.strip()
    if not re.match(r"^https?://", text, re.I):
        text = "https://" + text
    try:
        url = urlparse(text)
    except ValueError:
        return None
    host = (url.hostname or "").lower()
    if not any(host == h or host.endswith("." + h) for h in _YT_HOSTS):
        return None
    candidate = None
    if host.endswith("youtu.be"):
        candidate = url.path.strip("/").split("/")[0]
    else:
        query = parse_qs(url.query)
        if query.get("v"):
            candidate = query["v"][0]
        else:
            parts = [p for p in url.path.split("/") if p]
            if len(parts) >= 2 and parts[0] in ("live", "shorts", "embed", "v", "e"):
                candidate = parts[1]
    return candidate if candidate and _ID_RE.match(candidate) else None


def video_key(link: str) -> str:
    """Chave para achar repetidos: o ID do YouTube, ou o próprio texto (outros sites, arquivos)."""
    vid = youtube_id(link)
    if vid:
        return "youtube:" + vid
    text = link.strip().strip('"')
    return text.lower() if re.match(r"^https?://", text, re.I) else str(Path(text)).lower()


def remove_duplicates(links: list[str], existing: list[str] = ()) -> tuple[list[str], list[str]]:
    """Mantém o primeiro de cada vídeo. Devolve (novos, repetidos)."""
    seen = {video_key(link) for link in existing if link.strip()}
    unique, repeated = [], []
    for link in links:
        key = video_key(link)
        if key in seen:
            repeated.append(link)
        else:
            seen.add(key)
            unique.append(link)
    return unique, repeated


def links_in_text(text: str) -> list[str]:
    """Links (http/https e do YouTube sem "https://") num texto, na ordem em que aparecem."""
    out = []
    for match in _URL_RE.finditer(text or ""):
        link = match.group(0).rstrip(".:!?'\"")
        if not re.match(r"^https?://", link, re.I):
            link = "https://" + link
        out.append(link)
    return out


# --------------------------------------------------------------------------
# Leitura das planilhas
# --------------------------------------------------------------------------

_NS = {
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "pr": "http://schemas.openxmlformats.org/package/2006/relationships",
}


def _cell_position(ref: str) -> tuple[int, int]:
    """'B12' -> (12, 2)."""
    match = re.match(r"([A-Z]+)(\d+)", ref or "")
    if not match:
        return (0, 0)
    col = 0
    for ch in match.group(1):
        col = col * 26 + ord(ch) - 64
    return int(match.group(2)), col


def _rels(zf: zipfile.ZipFile, part: str) -> dict[str, str]:
    folder, name = part.rsplit("/", 1) if "/" in part else ("", part)
    rels_path = f"{folder}/_rels/{name}.rels" if folder else f"_rels/{name}.rels"
    if rels_path not in zf.namelist():
        return {}
    root = ElementTree.fromstring(zf.read(rels_path))
    return {rel.get("Id"): rel.get("Target", "") for rel in root.findall("pr:Relationship", _NS)}


def _xlsx_links(path: Path) -> list[str]:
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
            target = wb_rels.get(sheet.get(f"{{{_NS['r']}}}id"), "")
            if target:
                target = target.lstrip("/")
                sheets.append(target if target.startswith("xl/") else "xl/" + target)
        out: list[str] = []
        for part in sheets:
            if part not in names:
                continue
            root = ElementTree.fromstring(zf.read(part))
            cells: dict[tuple[int, int], list[str]] = {}
            for c in root.iter(f"{{{_NS['m']}}}c"):
                texts = []
                kind = c.get("t")
                v = c.find("m:v", _NS)
                if kind == "s" and v is not None and (v.text or "").isdigit() and int(v.text) < len(shared):
                    texts.append(shared[int(v.text)])
                elif kind == "inlineStr":
                    texts.append("".join(t.text or "" for t in c.iter(f"{{{_NS['m']}}}t")))
                elif v is not None and v.text:
                    texts.append(v.text)
                f = c.find("m:f", _NS)
                if f is not None and f.text:
                    texts.append(f.text)                 # =HYPERLINK("https://...", "texto")
                cells.setdefault(_cell_position(c.get("r")), []).extend(texts)
            sheet_rels = _rels(zf, part)
            for link in root.iter(f"{{{_NS['m']}}}hyperlink"):   # link "por trás" do texto da célula
                target = sheet_rels.get(link.get(f"{{{_NS['r']}}}id"), "")
                if target:
                    cells.setdefault(_cell_position(link.get("ref", "").split(":")[0]), []).insert(0, target)
            for pos in sorted(cells):
                seen_here = set()
                for text in cells[pos]:
                    for found in links_in_text(text):
                        if found not in seen_here:
                            seen_here.add(found)
                            out.append(found)
        return out


def _ods_links(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as zf:
        root = ElementTree.fromstring(zf.read("content.xml"))
    out: list[str] = []
    xlink = "{http://www.w3.org/1999/xlink}href"
    for el in root.iter():
        if el.get(xlink):
            out += links_in_text(el.get(xlink))
        for text in (el.text, el.tail):
            if text:
                out += links_in_text(text)
    return out


def _text_links(data: bytes) -> list[str]:
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    out: list[str] = []
    try:
        for row in csv.reader(io.StringIO(text), csv.Sniffer().sniff(text[:4096], delimiters=",;\t")):
            for cell in row:
                out += links_in_text(cell)
        return out
    except csv.Error:
        return links_in_text(text)


def _xls_links(data: bytes) -> list[str]:
    """Planilha antiga (.xls): os textos ficam em latin-1 ou UTF-16 dentro do arquivo."""
    found: list[tuple[int, str]] = []
    for encoding, offset, step in (("latin-1", 0, 1), ("utf-16-le", 0, 2), ("utf-16-le", 1, 2)):
        text = data[offset:].decode(encoding, errors="ignore")
        for match in _URL_RE.finditer(text):
            found.append((offset + match.start() * step, match.group(0)))
    found.sort()
    return [link for _, text in found for link in links_in_text(text)]


def read_links(path: str | Path) -> list[str]:
    """Todos os links de uma planilha ou lista (uma linha por vídeo), na ordem das linhas.

    Aceita .xlsx/.xlsm (Excel, Google Sheets baixado como Excel), .ods,
    .csv/.tsv/.txt e .xls antigo. Lê o texto das células e também os links
    "por trás" do texto (hiperlinks).
    """
    path = Path(path)
    data = path.read_bytes()
    suffix = path.suffix.lower()
    if data[:2] == b"PK":                 # .xlsx, .xlsm, .ods (zip)
        with zipfile.ZipFile(path) as zf:
            names = set(zf.namelist())
        if "xl/workbook.xml" in names:
            return _xlsx_links(path)
        if "content.xml" in names:
            return _ods_links(path)
    if suffix == ".xls" or data[:4] == b"\xd0\xcf\x11\xe0":
        return _xls_links(data)
    return _text_links(data)
