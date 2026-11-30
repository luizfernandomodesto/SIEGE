"""Arquivos de saída: W/L por mapa, CSV e relatório HTML com as imagens dos banners."""

from __future__ import annotations

import csv
import html
import re
from pathlib import Path

import cv2

from .rounds import UNKNOWN, RoundEvent
from .video import VideoSource, format_time


def safe_name(text: str, limit: int = 60) -> str:
    name = re.sub(r"[^\w\-]+", "_", text, flags=re.UNICODE).strip("_")
    return name[:limit] or "video"


def score_line(rounds: list[RoundEvent]) -> str:
    w = sum(e.result == "W" for e in rounds)
    l = sum(e.result == "L" for e in rounds)
    u = sum(e.result == UNKNOWN for e in rounds)
    text = f"{w} W / {l} L"
    if u:
        text += f" / {u} ?"
    return text


def summary_text(source: VideoSource, maps: list[list[RoundEvent]]) -> str:
    lines = [f"Vídeo: {source.title}"]
    if not maps:
        lines.append("Nenhum banner de fim de round encontrado.")
        return "\n".join(lines)
    for n, rounds in enumerate(maps, start=1):
        lines.append("")
        lines.append(f"Mapa {n}: {len(rounds)} rounds  ({score_line(rounds)})")
        for ev in rounds:
            lines.append(ev.result)
    doubtful = [(n, ev) for n, rounds in enumerate(maps, 1) for ev in rounds if ev.result == UNKNOWN or ev.notes]
    if doubtful:
        lines.append("")
        lines.append("Conferir manualmente:")
        for n, ev in doubtful:
            when = "" if ev.placeholder else f" em {format_time(ev.t_start)}"
            lines.append(f"  Mapa {n} round {ev.round_no}{when}: {ev.result}  ({'; '.join(ev.notes) or 'resultado não lido'})")
    return "\n".join(lines)


def write_outputs(source: VideoSource, maps: list[list[RoundEvent]], out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    banners = out_dir / "banners"
    banners.mkdir(exist_ok=True)

    for n, rounds in enumerate(maps, start=1):
        (out_dir / f"mapa{n}.txt").write_text("\n".join(ev.result for ev in rounds) + "\n", encoding="utf-8")
        for ev in rounds:
            if ev.thumb is not None:
                cv2.imwrite(str(banners / f"mapa{n}_round{ev.round_no:02d}.jpg"), ev.thumb,
                            [cv2.IMWRITE_JPEG_QUALITY, 85])

    (out_dir / "resultado.txt").write_text(summary_text(source, maps) + "\n", encoding="utf-8")

    # ';' + BOM: abre direto no Excel em português.
    with open(out_dir / "rounds.csv", "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh, delimiter=";")
        writer.writerow([
            "mapa", "round", "resultado", "momento", "segundos", "link", "como_decidiu",
            "confianca", "cabecalho_lido", "linha_principal_lida", "motivo_lido", "observacoes",
        ])
        for n, rounds in enumerate(maps, start=1):
            for ev in rounds:
                writer.writerow([
                    n, ev.round_no, ev.result,
                    "" if ev.placeholder else format_time(ev.t_start),
                    "" if ev.placeholder else int(ev.t_start),
                    "" if ev.placeholder else (source.link_at(ev.t_start - 3) or ""),
                    ev.how, f"{ev.confidence:.2f}".replace(".", ","),
                    ev.team_text, ev.main_text, ev.reason_text, "; ".join(ev.notes),
                ])

    _write_html(source, maps, out_dir / "relatorio.html")
    return out_dir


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
a { color:inherit; }
.wrap { overflow-x:auto; }
"""


def _write_html(source: VideoSource, maps: list[list[RoundEvent]], path: Path) -> None:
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
    for n, rounds in enumerate(maps, start=1):
        parts.append(f"<h2>Mapa {n} <span class='muted'>&middot; {len(rounds)} rounds &middot; {esc(score_line(rounds))}</span></h2>")
        parts.append("<div class='strip'>" + "".join(
            f"<div class='chip {esc(ev.result)}' title='Round {ev.round_no}'>{esc(ev.result)}</div>" for ev in rounds
        ) + "</div>")
        parts.append("<div class='wrap'><table><tr><th>Round</th><th>Resultado</th><th>Momento</th>"
                     "<th>Banner</th><th>Lido</th><th>Como</th><th>Observações</th></tr>")
        for ev in rounds:
            if ev.placeholder:
                when = "&mdash;"
            else:
                link = source.link_at(ev.t_start - 3)
                when = f"<a href='{esc(link)}'>{format_time(ev.t_start)}</a>" if link else format_time(ev.t_start)
            img = f"banners/mapa{n}_round{ev.round_no:02d}.jpg"
            img_tag = f"<a href='{img}'><img src='{img}' alt='Banner do round {ev.round_no}'></a>" if ev.thumb is not None else ""
            read = " / ".join(x for x in (ev.team_text, ev.main_text, ev.reason_text) if x)
            parts.append(
                f"<tr><td>{ev.round_no}</td><td><span class='chip {esc(ev.result)}'>{esc(ev.result)}</span></td>"
                f"<td>{when}</td><td>{img_tag}</td><td class='muted'>{esc(read)}</td>"
                f"<td>{esc(ev.how)}</td><td>{esc('; '.join(ev.notes))}</td></tr>"
            )
        parts.append("</table></div>")
    parts.append("</main></body></html>")
    path.write_text("\n".join(parts), encoding="utf-8")
