"""Arquivos de saída: W/L por mapa, CSV e relatório HTML com as imagens dos banners."""

from __future__ import annotations

import csv
import html
import re
from pathlib import Path

import cv2

from .rounds import UNKNOWN, MatchMap, RoundEvent
from .video import VideoSource, format_time


def safe_name(text: str, limit: int = 60) -> str:
    name = re.sub(r"[^\w\-]+", "_", text, flags=re.UNICODE).strip("_")
    return name[:limit] or "video"


def map_title(match: MatchMap) -> str:
    title = f"Mapa {match.number}" + (f" ({match.name})" if match.name else "")
    return title + (" - teve REMAKE" if match.remake else "")


def score_line(match: MatchMap) -> str:
    text = f"{match.wins} W / {match.losses} L"
    if match.unknown:
        text += f" / {match.unknown} ?"
    return text


def score_text(ev: RoundEvent) -> str:
    if ev.score_after is None:
        return ""
    return f"{ev.score_after[0]}-{ev.score_after[1]}"


def tiles_text(ev: RoundEvent) -> str:
    if not ev.tiles_total:
        return ""
    return f"{ev.tiles_agree}/{ev.tiles_total}"


_INFO_NOTES = ("depois do remake",)

# Round jogado antes de a gravação começar: o resultado vem do placar, mas o
# round não está no vídeo. Nas planilhas vai na coluna Observação; na coluna
# de um mapa só (botão "Copiar", mapaN.txt), junto da letra.
NOT_IN_VOD = "NOT IN THE VOD"
# Round em que a partida recriada começou (remake).
REMAKE_NOTE = "REMAKE"


def sheet_value(ev: RoundEvent) -> str:
    """Coluna de um mapa só: a letra, e "NOT IN THE VOD" se o round não está no vídeo."""
    return f"{ev.result} {NOT_IN_VOD}" if ev.before_recording else ev.result


def sheet_note(ev: RoundEvent) -> str:
    """Coluna Observação das planilhas: NOT IN THE VOD e/ou REMAKE (a partida recriada começou neste round)."""
    notes = []
    if ev.before_recording:
        notes.append(NOT_IN_VOD)
    if any(n.startswith("REMAKE") for n in ev.notes):
        notes.append(REMAKE_NOTE)
    return "; ".join(notes)


SHEET_FILE = "planilha.xlsx"
SHEET_HEADER = ("Round", "Mapa", "Resultado", "Adversário", "Data", "Observação", "Gabarito")
SHEET_COLUMNS = len(SHEET_HEADER)

# Data no título: "6/22", "11-4", "11 - 4", "7/30/2025"...
_TITLE_DATE_RE = re.compile(r"(?<!\d)\d{1,2}\s*[-/.]\s*\d{1,2}(?:\s*[-/.]\s*\d{2,4})?(?!\d)")
_SEPARATORS = " -–—|:,;/\\()[]{}"


def opponent_from_title(title: str) -> str:
    """Adversário pelo título da live: o nome que vem antes da data ou, se não
    houver nada antes, logo depois dela. "vs"/"x" na frente são tirados.

    "SR 6/22" -> "SR"; "vs WC - 7/30" -> "WC"; "11 - 4 - CAG" -> "CAG";
    "falcons 11-5 mdsjmnfj" -> "falcons"; "11-4 faze" -> "faze".
    """
    title = (title or "").strip()
    match = _TITLE_DATE_RE.search(title)
    before, after = (title[:match.start()], title[match.end():]) if match else (title, "")

    def clean(text: str) -> str:
        text = text.strip(_SEPARATORS + " ")
        text = re.sub(r"^(?:scrim\s+)?(?:vs\.?|versus|x)\s+", "", text, flags=re.I).strip(_SEPARATORS + " ")
        return text

    name = clean(before)
    if not name:
        rest = clean(after)
        name = re.split(r"\s+[-–—|]\s+|[|(\[]", rest)[0].strip() if rest else ""
    return name


def date_text(iso: str | None) -> str:
    """Data no padrão internacional (ISO 8601): '2025-06-22'."""
    return iso if iso and re.fullmatch(r"\d{4}-\d{2}-\d{2}", iso) else ""


def sheet_rows(maps: list[MatchMap], source: VideoSource | None = None, checks: list | None = None) -> list[tuple]:
    """Uma linha por round, um mapa depois do outro:
    (round, mapa, resultado, adversário, data, observação, gabarito).

    Resultado é só a letra (W, L ou ?). Gabarito: ACERTOU/ERROU do round, se
    houve conferência (``checks``, feita depois da análise) e o gabarito tem o round."""
    from .answers import round_marks

    opponent = opponent_from_title(source.title) if source else ""
    date = source.date if source else None
    keys = {c.map_number: c.key for c in checks or []}
    rows = []
    for m in maps:
        marks = round_marks(keys.get(m.number), [ev.result for ev in m.rounds])
        rows += [(ev.round_no, m.name or f"Mapa {m.number}", ev.result, opponent, date_text(date), sheet_note(ev), mark)
                 for ev, mark in zip(m.rounds, marks)]
    return rows


def _tsv(rows) -> str:
    return "\n".join("\t".join("" if v is None else str(v) for v in row) for row in rows)


def sheet_tsv(maps: list[MatchMap], source: VideoSource | None = None, checks: list | None = None) -> str:
    """As colunas separadas por tabulação: colando no Excel/Google Sheets cada uma vai para sua coluna."""
    return _tsv(sheet_rows(maps, source, checks))


def write_sheet(maps: list[MatchMap], path: Path, source: VideoSource | None = None, checks: list | None = None) -> None:
    """Planilha do Excel (.xlsx), uma linha por round (colunas em SHEET_HEADER), sem biblioteca extra."""
    _write_xlsx([row[:4] + (row[4] or None,) + row[5:] for row in sheet_rows(maps, source, checks)], path)


COMBINED_SHEET_FILE = "planilha_geral.xlsx"


def read_sheet(sheet: Path) -> list[tuple]:
    """Linhas de uma planilha de vídeo (planilha.xlsx), no formato de ``sheet_rows`` (data: AAAA-MM-DD ou None).

    Lê também as planilhas de versões antigas: 5 colunas, com "NOT IN THE VOD"
    junto da letra na coluna Resultado (vai para a Observação)."""
    import datetime

    from .answers import read_tables

    out = []
    for row in read_tables(sheet)[0][1:]:
        row = [c.strip() for c in (row + [""] * SHEET_COLUMNS)[:SHEET_COLUMNS]]
        if not row[0].isdigit():
            continue
        iso = None
        if re.fullmatch(r"\d+(\.\d+)?", row[4]):
            iso = (datetime.date(1899, 12, 30) + datetime.timedelta(days=int(float(row[4])))).isoformat()
        elif re.fullmatch(r"\d{4}-\d{2}-\d{2}", row[4]):
            iso = row[4]
        result, note = row[2], row[5]
        old = re.fullmatch(r"([WL?])\s+(.+)", result)
        if old:                                   # versão antiga: "L NOT IN THE VOD"
            result, note = old.group(1), "; ".join(x for x in (old.group(2), note) if x)
        out.append((int(row[0]), row[1], result, row[3], iso, note, row[6]))
    return out


def with_marks(rows: list[tuple], keys: list) -> list[tuple]:
    """Refaz a coluna Gabarito das linhas de UM vídeo com a planilha de gabaritos.

    Cada mapa (linhas seguidas com o mesmo mapa) procura o gabarito do mesmo
    jeito que a conferência depois da análise: mapa + adversário + data."""
    from .answers import find_key, round_marks

    out: list[tuple] = []
    i = 0
    while i < len(rows):
        j = i
        while j < len(rows) and rows[j][1] == rows[i][1]:
            j += 1
        group = rows[i:j]
        key, _ = find_key(keys, group[0][1], group[0][4], group[0][3])
        marks = round_marks(key, [r[2] for r in group])
        out += [r[:6] + (mark,) for r, mark in zip(group, marks)]
        i = j
    return out


def combined_rows(results_dir: Path, keys: list | None = None) -> list[tuple]:
    """Todas as planilhas de vídeo da pasta (e dos conjuntos dentro dela), da data mais antiga para a mais nova.

    Mesmo dia: um vídeo depois do outro (cada vídeo com seus mapas e rounds na ordem).
    Vídeo sem data (arquivo do computador) fica no fim. Com ``keys`` (planilha de
    gabaritos), a coluna Gabarito é refeita para todos os vídeos, até os antigos."""
    found = []
    for n_video, sheet in enumerate(sorted(results_dir.glob(f"**/{SHEET_FILE}"))):
        try:
            rows = read_sheet(sheet)
        except Exception:  # noqa: BLE001 - planilha corrompida/aberta: fica de fora desta vez
            continue
        if keys is not None:
            rows = with_marks(rows, keys)
        for n_row, row in enumerate(rows):
            found.append(((row[4] is None, row[4] or "", n_video, n_row), row))
    return [r for _, r in sorted(found, key=lambda x: x[0])]


def combined_tsv(results_dir: Path, keys: list | None = None) -> str:
    return _tsv(combined_rows(results_dir, keys))


def write_combined_sheet(results_dir: Path, keys: list | None = None) -> Path | None:
    """Refaz a planilha geral (todos os vídeos, por data). None se não deu (ex.: aberta no Excel)."""
    rows = combined_rows(results_dir, keys)
    if not rows:
        return None
    path = results_dir / COMBINED_SHEET_FILE
    try:
        _write_xlsx(rows, path)
    except OSError:
        return None
    return path


def _write_xlsx(data: list[tuple], path: Path) -> None:
    """Uma linha por round, colunas em SHEET_HEADER (data como data do Excel; ACERTOU verde, ERROU vermelho)."""
    import datetime
    import zipfile
    from xml.sax.saxutils import escape

    def cell(ref: str, value, style: int = 0) -> str:
        if value is None or value == "":
            return ""
        s = f' s="{style}"' if style else ""
        if isinstance(value, int):
            return f'<c r="{ref}"{s}><v>{value}</v></c>'
        return f'<c r="{ref}" t="inlineStr"{s}><is><t xml:space="preserve">{escape(str(value))}</t></is></c>'

    def date_cell(ref: str, iso: str | None) -> str:
        if not iso:
            return ""
        # data de verdade no Excel (dá para ordenar/filtrar): dias desde 30/12/1899
        serial = (datetime.date.fromisoformat(iso) - datetime.date(1899, 12, 30)).days
        return cell(ref, serial, 2)

    mark_style = {"ACERTOU": 3, "ERROU": 4}
    rows = [f'<row r="1">{"".join(cell(c + "1", h, 1) for c, h in zip("ABCDEFG", SHEET_HEADER))}</row>']
    for i, (n, name, result, opponent, iso, note, mark) in enumerate(data, start=2):
        rows.append(f'<row r="{i}">{cell(f"A{i}", n)}{cell(f"B{i}", name)}{cell(f"C{i}", result)}'
                    f'{cell(f"D{i}", opponent)}{date_cell(f"E{i}", iso)}{cell(f"F{i}", note)}'
                    f'{cell(f"G{i}", mark, mark_style.get(mark, 0))}</row>')
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pkg = "http://schemas.openxmlformats.org/package/2006/relationships"
    sheet = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<worksheet xmlns="{main}">'
             '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" '
             'state="frozen"/></sheetView></sheetViews>'
             '<cols><col min="1" max="1" width="9" customWidth="1"/><col min="2" max="2" width="22" customWidth="1"/>'
             '<col min="3" max="3" width="20" customWidth="1"/><col min="4" max="4" width="18" customWidth="1"/>'
             '<col min="5" max="5" width="12" customWidth="1"/><col min="6" max="6" width="24" customWidth="1"/>'
             '<col min="7" max="7" width="11" customWidth="1"/></cols>'
             f'<sheetData>{"".join(rows)}</sheetData></worksheet>')
    files = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/styles.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            '</Types>'),
        "_rels/.rels": (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="{pkg}">'
            f'<Relationship Id="rId1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>'),
        "xl/workbook.xml": (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<workbook xmlns="{main}" xmlns:r="{rel}">'
            '<sheets><sheet name="Rounds" sheetId="1" r:id="rId1"/></sheets></workbook>'),
        "xl/_rels/workbook.xml.rels": (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="{pkg}">'
            f'<Relationship Id="rId1" Type="{rel}/worksheet" Target="worksheets/sheet1.xml"/>'
            f'<Relationship Id="rId2" Type="{rel}/styles" Target="styles.xml"/></Relationships>'),
        "xl/styles.xml": (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<styleSheet xmlns="{main}">'
            '<numFmts count="1"><numFmt numFmtId="164" formatCode="yyyy\\-mm\\-dd"/></numFmts>'
            '<fonts count="4"><font><sz val="11"/><name val="Calibri"/></font>'
            '<font><b/><sz val="11"/><name val="Calibri"/></font>'
            '<font><b/><sz val="11"/><color rgb="FF1F9D55"/><name val="Calibri"/></font>'
            '<font><b/><sz val="11"/><color rgb="FFD64545"/><name val="Calibri"/></font></fonts>'
            '<fills count="2"><fill><patternFill patternType="none"/></fill>'
            '<fill><patternFill patternType="gray125"/></fill></fills>'
            '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            '<cellXfs count="5"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
            '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
            '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
            '<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
            '<xf numFmtId="0" fontId="3" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs>'
            '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
            '</styleSheet>'),
        "xl/worksheets/sheet1.xml": sheet,
    }
    tmp = path.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    tmp.replace(path)


def sheet_text(match: MatchMap) -> str:
    """Coluna do mapa para colar na planilha (uma linha por round)."""
    return "\n".join(sheet_value(ev) for ev in match.rounds)


def needs_review(ev: RoundEvent) -> bool:
    """'?', conflito explícito, remake, ou observação que o placar não confirmou."""
    if ev.result == UNKNOWN or any("conferir" in n or "REMAKE" in n for n in ev.notes):
        return True
    notes = [n for n in ev.notes if not n.startswith(_INFO_NOTES)]
    return bool(notes) and not ev.score_checked


def summary_text(source: VideoSource, maps: list[MatchMap]) -> str:
    lines = [f"Vídeo: {source.title}"]
    if not maps:
        lines.append("Nenhum banner de fim de round encontrado.")
        return "\n".join(lines)
    for match in maps:
        lines.append("")
        lines.append(f"{map_title(match)}: {len(match.rounds)} rounds  ({score_line(match)})")
        lines.extend(sheet_value(ev) for ev in match.rounds)
    doubtful = [(m, ev) for m in maps for ev in m.rounds if needs_review(ev)]
    doubtful += [(m, ev) for m in maps for ev in m.discarded]
    if doubtful:
        lines.append("")
        lines.append("Conferir manualmente:")
        for m, ev in doubtful:
            when = "" if ev.placeholder else f" em {format_time(ev.t_start)}"
            label = f"round {ev.round_no}" if ev not in m.discarded else "round DESCARTADO"
            lines.append(f"  Mapa {m.number} {label}{when}: {ev.result}  "
                         f"({'; '.join(ev.notes) or 'resultado não lido'})")
    return "\n".join(lines)


def write_outputs(source: VideoSource, maps: list[MatchMap], out_dir: Path, timing: str | None = None) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    banners = out_dir / "banners"
    banners.mkdir(exist_ok=True)
    for old in banners.glob("*.jpg"):
        old.unlink()
    for old in out_dir.glob("mapa*.txt"):
        old.unlink()

    for match in maps:
        (out_dir / f"mapa{match.number}.txt").write_text(sheet_text(match) + "\n", encoding="utf-8")
        for ev in match.rounds:
            if ev.thumb is not None:
                cv2.imwrite(str(banners / f"mapa{match.number}_round{ev.round_no:02d}.jpg"), ev.thumb,
                            [cv2.IMWRITE_JPEG_QUALITY, 85])
        for t, img in match.lobby_shots:
            cv2.imwrite(str(banners / _lobby_file(match, t)), img, [cv2.IMWRITE_JPEG_QUALITY, 85])

    summary = summary_text(source, maps)
    if timing:
        summary += f"\n\nTempo: {timing}"
    (out_dir / "resultado.txt").write_text(summary + "\n", encoding="utf-8")

    # ';' + BOM: abre direto no Excel em português.
    with open(out_dir / "rounds.csv", "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh, delimiter=";")
        writer.writerow([
            "mapa", "nome_mapa", "round", "resultado", "placar_apos", "placar_confirmou", "momento",
            "segundos", "link", "como_decidiu", "telas_concordam", "confianca", "linha_principal_lida",
            "motivo_lido", "observacoes",
        ])
        for match in maps:
            for ev in match.rounds + match.discarded:
                discarded = ev in match.discarded
                writer.writerow([
                    match.number, match.name or "", "" if discarded else ev.round_no,
                    f"descartado ({ev.result})" if discarded else ev.result, "" if discarded else score_text(ev),
                    "sim" if ev.score_checked else "",
                    "" if ev.placeholder else format_time(ev.t_start),
                    "" if ev.placeholder else int(ev.t_start),
                    "" if ev.placeholder else (source.link_at(ev.t_start - 3) or ""),
                    ev.how, tiles_text(ev), f"{ev.confidence:.2f}".replace(".", ","),
                    ev.main_text, ev.reason_text, "; ".join(ev.notes),
                ])

    try:
        write_sheet(maps, out_dir / SHEET_FILE, source)
    except OSError:
        pass   # planilha aberta no Excel (arquivo travado): os outros arquivos ficam
    _write_html(source, maps, out_dir / "relatorio.html")
    return out_dir


def lobby_label(match: MatchMap, t: float) -> str:
    """Lobby antes do primeiro round do mapa = a partida foi criada; depois de
    algum round do mapa = a partida foi recriada (remake)."""
    if any(not ev.placeholder and ev.t_start < t for ev in match.rounds):
        return "Lobby do REMAKE (partida recriada no meio do mapa)"
    return "Lobby antes do primeiro round (partida criada, começo do mapa)"


def _lobby_file(match: MatchMap, t: float) -> str:
    return f"lobby_mapa{match.number}_{int(t):05d}s.jpg"


_CSS = """
:root { --bg:#fff; --fg:#1d1d1f; --muted:#6e6e73; --line:#e5e5ea; --w:#1f9d55; --l:#d64545; --u:#b7791f; }
@media (prefers-color-scheme: dark) {
  :root { --bg:#151517; --fg:#f2f2f7; --muted:#a1a1a6; --line:#2c2c2e; --w:#38c172; --l:#ef5753; --u:#f6ad55; }
}
body { margin:0; padding:24px 16px; background:var(--bg); color:var(--fg);
       font:14px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
main { max-width:1100px; margin:0 auto; }
h1 { font-size:20px; margin:0 0 4px; } h2 { font-size:16px; margin:28px 0 8px; }
.muted { color:var(--muted); }
.strip { display:flex; flex-wrap:wrap; gap:4px; margin:8px 0 12px; }
.chip { width:28px; height:28px; border-radius:6px; display:grid; place-items:center;
        font-weight:700; color:#fff; font-size:13px; }
.W { background:var(--w); } .L { background:var(--l); } .\\? { background:var(--u); }
table { border-collapse:collapse; width:100%; }
th, td { text-align:left; padding:6px 8px; border-bottom:1px solid var(--line); vertical-align:middle; }
th { font-size:12px; color:var(--muted); font-weight:600; }
td img { height:64px; border-radius:4px; display:block; }
img.lobby { height:120px; border-radius:4px; display:block; margin-bottom:8px; }
.ok { color:var(--w); font-weight:600; }
.review td { background:color-mix(in srgb, var(--u) 12%, transparent); }
a { color:inherit; }
.wrap { overflow-x:auto; }
"""


def _write_html(source: VideoSource, maps: list[MatchMap], path: Path) -> None:
    esc = html.escape
    parts = [
        "<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width, initial-scale=1'>",
        f"<title>Rounds - {esc(source.title)}</title><style>{_CSS}</style></head><body><main>",
        f"<h1>{esc(source.title)}</h1>",
    ]
    if source.page_url:
        parts.append(f"<div class='muted'><a href='{esc(source.page_url)}'>{esc(source.page_url)}</a></div>")
    if not maps:
        parts.append("<p>Nenhum banner de fim de round encontrado.</p>")
    for match in maps:
        parts.append(f"<h2>{esc(map_title(match))} <span class='muted'>&middot; {len(match.rounds)} rounds "
                     f"&middot; {esc(score_line(match))}</span></h2>")
        parts.append("<div class='strip'>" + "".join(
            f"<div class='chip {esc(ev.result)}' title='Round {ev.round_no}"
            f"{' (' + NOT_IN_VOD + ')' if ev.before_recording else ''}'>{esc(ev.result)}</div>" for ev in match.rounds
        ) + "</div>")
        parts.append("<div class='wrap'><table><tr><th>Round</th><th>Resultado</th><th>Placar depois</th>"
                     "<th>Momento</th><th>Banner</th><th>Telas</th><th>Como</th><th>Observações</th></tr>")
        for ev in match.rounds:
            if ev.placeholder:
                when = "&mdash;"
            else:
                link = source.link_at(ev.t_start - 3)
                when = f"<a href='{esc(link)}'>{format_time(ev.t_start)}</a>" if link else format_time(ev.t_start)
            img = f"banners/mapa{match.number}_round{ev.round_no:02d}.jpg"
            img_tag = (f"<a href='{img}'><img src='{img}' alt='Banner do round {ev.round_no}'></a>"
                       if ev.thumb is not None else "")
            score = esc(score_text(ev))
            if score and ev.score_checked:
                score += " <span class='ok' title='placar confirma o resultado'>&#10003;</span>"
            row_class = " class='review'" if needs_review(ev) else ""
            parts.append(
                f"<tr{row_class}><td>{ev.round_no}</td>"
                f"<td><span class='chip {esc(ev.result)}'>{esc(ev.result)}</span>"
                f"{' <span class=muted>' + NOT_IN_VOD + '</span>' if ev.before_recording else ''}</td>"
                f"<td>{score}</td><td>{when}</td><td>{img_tag}</td><td>{esc(tiles_text(ev))}</td>"
                f"<td>{esc(ev.how)}</td><td>{esc('; '.join(ev.notes))}</td></tr>"
            )
        parts.append("</table></div>")
        for t, _ in match.lobby_shots:
            img = f"banners/{_lobby_file(match, t)}"
            link = source.link_at(t)
            when = f"<a href='{esc(link)}'>{format_time(t)}</a>" if link else format_time(t)
            parts.append(f"<p class='muted'>{esc(lobby_label(match, t))}, visto em {when}:</p>"
                         f"<a href='{img}'><img class='lobby' src='{img}' alt='Lobby em {format_time(t)}'></a>")
        if match.discarded:
            parts.append("<p class='muted'>Descartados (remake / replay na tela): " + "; ".join(
                f"{esc(ev.result)} em {format_time(ev.t_start)} &mdash; {esc('; '.join(ev.notes))}"
                for ev in match.discarded) + "</p>")
    parts.append("</main></body></html>")
    path.write_text("\n".join(parts), encoding="utf-8")
