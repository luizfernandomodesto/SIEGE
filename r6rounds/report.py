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
# round não está no vídeo. Vai junto da letra na planilha.
NOT_IN_VOD = "NOT IN THE VOD"


def sheet_value(ev: RoundEvent) -> str:
    """O que vai na linha da planilha: a letra, e "NOT IN THE VOD" se o round não está no vídeo."""
    return f"{ev.result} {NOT_IN_VOD}" if ev.before_recording else ev.result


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
