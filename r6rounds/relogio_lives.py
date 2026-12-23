"""O relógio das kills das lives já rodadas: a planilha ``relogio_das_kills.xlsx`` de um conjunto (o botão "Relógio das kills").

A live analisada antes de o relógio do round ser lido (0.17.53) não tem a hora das kills, mas a caixa-preta dela
(``caixapreta``, desde a 0.17.49) tem a barra de cima de cada tela, com o relógio, em resolução cheia, a cada 1 a 10 segundos. É
o bastante: numa tela o relógio anda junto com o vídeo, e a reta dele dá a hora de cada linha do feed (``relogio``). Nada é
baixado, e nada do que está na pasta da live muda.

- As kills e as mortes mostradas são sempre as da planilha da live (com o que o analista já corrigiu): uma linha para cada
  uma. A leitura de hoje só dá a hora delas; o que não casar com uma kill da planilha sai "?" (``momentos.fields``).
- Live já com o relógio nas leituras: vale a aba "Relógio das kills" da planilha dela.
- Sem a caixa-preta: na live de uma tela só, as fotos da barra de cima do kills_linhas.npz (uma por linha do feed); nas
  outras, tudo "?".
- O que foi lido da caixa-preta fica em ``relogio.json``, na pasta da live: na próxima vez ela não é lida de novo.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from . import momentos, readings, relogio, report
from .caixapreta import FILE as BOX_FILE, box_path
from .inicio_round import SAME_BANNER_S, _csv_rows, _video_id
from .video import VideoSource

SHEET = "relogio_das_kills.xlsx"
SPANS_FILE = "relogio.json"
READER = 1                    # muda quando a leitura do relógio muda: o relogio.json de antes não vale mais
BOX_SHARE = 0.7               # quanto do tempo de uma live é a leitura da caixa-preta (o resto refaz as kills)

READY, BOX, PHOTOS, NO_BOX, NO_KILLS = "pronta", "caixa-preta", "fotos", "sem caixa-preta", "sem kills"


class Stopped(Exception):
    """Quem pediu mandou parar."""


@dataclass
class Live:
    """Uma live do conjunto e de onde veio a hora das kills dela."""

    name: str
    how: str = ""             # READY, BOX...; "" se deu erro
    problem: str = ""         # o erro que não deixou completar a live (as kills dela saem "?")
    events: int = 0           # kills e mortes
    timed: int = 0            # ... com a hora


@dataclass
class Result:
    path: Path                # a planilha (gravada, se ``saved``)
    lives: list[Live] = field(default_factory=list)
    saved: bool = False
    problem: str = ""         # por que a planilha não foi gravada

    def named(self, how: str) -> list[str]:
        return [live.name for live in self.lives if live.how == how and not live.problem]

    def text(self, most: int | None = None) -> str:
        """O resumo, para a linha de comando e para a janela. ``most``: quantos nomes de lives mostrar em cada lista (a do
        registro vai inteira)."""
        def names(found: list[str]) -> str:
            more = len(found) - most if most is not None else 0
            return ", ".join(found[:most]) + f" e mais {more} (a lista está no registro)" if more > 0 else ", ".join(found)

        out = []
        shown = [live for live in self.lives if live.events]
        if shown:
            events, timed = sum(live.events for live in shown), sum(live.timed for live in shown)
            out.append(f"{_count(len(shown), 'live', 'lives')}: {timed} de {events} kills e mortes com a hora do round"
                       + (f" ({100 * timed / events:.0f}%); as outras saem com \"?\"." if timed < events else "."))
        no_box = self.named(NO_BOX)
        if no_box:
            out.append(f"Sem a caixa-preta ({_count(len(no_box), 'live', 'lives')}, tudo com \"?\"): {names(no_box)}. Ela "
                       "fica na pasta caixa_preta do conjunto e existe nas lives rodadas desde a 0.17.49.")
        photos = self.named(PHOTOS)
        if photos:
            out.append(f"Sem a caixa-preta, com a hora lida das fotos do kill feed (tela única): {names(photos)}.")
        no_kills = self.named(NO_KILLS)
        if no_kills:
            out.append(f"Sem kills lidos (não entram): {names(no_kills)}.")
        out += [f"{live.name}: não deu para completar ({live.problem}); a hora sai com \"?\"." if live.events else
                f"{live.name}: ficou de fora ({live.problem})." for live in self.lives if live.problem]
        if self.problem:
            out.append(self.problem)
        elif self.saved:
            out.append(f"Planilha: {self.path}")
        return "\n".join(out)


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def make(folder, say=lambda text, done: None, stop=lambda: False) -> Result:
    """Faz a ``SHEET`` da pasta (a do conjunto, uma subpasta dele ou a de uma live). ``say(texto, de 0 a 1)``: o andamento;
    ``stop()``: verdadeiro para parar (``Stopped``; nada é gravado, e o que já foi lido das caixas-pretas fica guardado)."""
    folder = Path(folder).resolve()
    sheets = report.video_sheets(folder)
    result = Result(folder / SHEET)
    if not sheets:
        result.problem = "Não achei nenhuma live analisada (planilha.xlsx) nessa pasta."
        return result
    videos = []
    for n, sheet in enumerate(sheets):
        live = Live(sheet.parent.name)

        def tell(text: str, done: float) -> None:
            if stop():
                raise Stopped
            say(f"Live {n + 1} de {len(sheets)}, {live.name}: {text}", (n + done) / len(sheets))

        tell("lendo a planilha", 0.0)
        try:
            rows = report.read_sheet(sheet)
        except Exception:  # noqa: BLE001 - planilha estragada
            rows = []
        if not rows:
            live.problem = "a planilha.xlsx dela está vazia ou não abriu"
            result.lives.append(live)
            continue
        rows = report.up_to_date(rows, live.name)
        try:
            rows, live.how = _timed(rows, sheet.parent, tell)
        except Stopped:
            raise
        except Exception as exc:  # noqa: BLE001 - uma live com problema não para as outras
            live.problem = f"{type(exc).__name__}: {exc}"
        fields = [r for r in report.clock_rows(rows) if r.event != report.CLOCK_EVENTS[momentos.PLANT]]
        live.events, live.timed = len(fields), sum(r.clock != momentos.DOUBT for r in fields)
        result.lives.append(live)
        videos.append(rows)
    say("Gravando a planilha", 1.0)
    rows = report.by_date(videos)
    if not report.clock_rows(rows):
        result.problem = "Nenhuma live dessa pasta tem as kills lidas."
        return result
    try:
        report.write_clock_sheet(rows, result.path)
        result.saved = True
    except OSError:
        result.problem = f"Não deu para gravar a {SHEET}: ela deve estar aberta no Excel. Feche e tente de novo."
    return result


def _timed(rows: list, folder: Path, tell) -> tuple[list, str]:
    """As linhas da planilha da live com a hora de cada kill e de cada morte, e de onde ela veio."""
    if not any(row.kills for row in rows):
        return rows, NO_KILLS
    path = folder / readings.FILE
    data = readings.load(path) if path.exists() else {}
    kills = data.get("kills") or {}
    if "relogio" in kills and any(row.moments for row in rows):
        return rows, READY
    if not kills.get("linhas"):
        return rows, NO_BOX
    spans, how = (kills["relogio"], READY) if "relogio" in kills else _spans(folder, kills, tell)
    tell("vendo a hora de cada kill", BOX_SHARE)
    maps = readings.replay({**data, "kills": {**kills, "relogio": spans}})
    report.apply_round_fixes(maps, folder.name)
    csv_rows = _csv_rows(folder)
    source = VideoSource(folder, folder.name, _video_id(folder, csv_rows))
    return _joined(rows, maps, source, csv_rows), how


def _spans(folder: Path, kills: dict, tell) -> tuple[list, str]:
    """Os trechos do relógio (``relogio``) de uma live que não os tem nas leituras, e de onde vieram."""
    path = next((p for p in (folder / BOX_FILE, box_path(folder)) if p.exists()), None)
    if path is not None:
        stamp = {"leitor": READER, "caixa_preta": path.stat().st_size}
        kept = folder / SPANS_FILE
        try:
            saved = json.loads(kept.read_text(encoding="utf-8"))
            if all(saved.get(key) == value for key, value in stamp.items()):
                return saved["trechos"], BOX
        except (OSError, ValueError, KeyError, AttributeError):
            pass
        box = readings.load_black_box(path)
        left = total = len(box.videos.get("feed", {}).get("t", ()))

        def watch(i: int, n: int) -> None:
            nonlocal left
            tell(f"lendo o relógio na caixa-preta, {100 * i // n}%", BOX_SHARE * i / n)
            left = n - i - 1

        spans = relogio.from_box(box, watch)
        if total and left == total:
            raise OSError("os quadros da caixa-preta não abriram")
        if left:                  # (o ffmpeg parou no meio: vale o que deu para ler, e na próxima vez ela é lida de novo)
            return spans, BOX
        try:
            tmp = kept.with_suffix(".tmp")
            tmp.write_text(json.dumps({**stamp, "trechos": spans}, separators=(",", ":")), encoding="utf-8")
            os.replace(tmp, kept)
        except OSError:           # (sem espaço ou pasta só de leitura: na próxima vez ela é lida de novo)
            pass
        return spans, BOX
    if "ocr" in kills:            # live de uma tela só
        spans = relogio.from_photos(readings.load_kill_crops(folder), kills["linhas"])
        if spans is not None:
            return spans, PHOTOS
    return [], NO_BOX


def _matches(rows: list) -> list[list]:
    """As linhas da planilha de uma live separadas por partida: muda o mapa ou a contagem dos rounds recomeça (o mesmo mapa jogado
    duas vezes seguidas)."""
    groups: list[list] = []
    for row in rows:
        if groups and groups[-1][-1].map == row.map and groups[-1][-1].round < row.round:
            groups[-1].append(row)
        else:
            groups.append([row])
    return groups


def _joined(rows: list, maps: list, source: VideoSource, csv_rows: list[dict]) -> list:
    """As linhas da planilha com os momentos dos rounds refeitos pelas leituras (``maps``). O round da planilha e o refeito têm
    que ser o mesmo: mesmo mapa e número, mesmo W/L e, com o rounds.csv, o banner no mesmo ponto do vídeo."""
    banners: dict[tuple[str, int], list[float]] = {}
    for row in csv_rows:
        if (row.get("round") or "").isdigit() and (row.get("segundos") or "").isdigit():
            banners.setdefault((report.sheet_map_name(row.get("nome_mapa")) or f"Mapa {row.get('mapa')}", int(row["round"])),
                               []).append(float(row["segundos"]))
    free = list(maps)
    out = []
    for group in _matches(rows):
        same = [m for m in free if (report.sheet_map_name(m.name) or f"Mapa {m.number}") == group[0].map]
        # (o mapa jogado duas vezes no vídeo: a partida com mais rounds de mesmo resultado)
        match = max(same, key=lambda m: sum(r.result == ev.result for r, ev in zip(group, m.rounds)), default=None)
        if match is not None:
            free.remove(match)
        rounds = {ev.round_no: ev for ev in match.rounds} if match is not None else {}
        for row in group:
            ev = rounds.get(row.round)
            at = banners.get((row.map, row.round))
            if (ev is not None and ev.kills is not None and row.kills and ev.result == row.result
                    and (not at or ev.placeholder or min(abs(t - ev.t_start) for t in at) <= SAME_BANNER_S)):
                row = row._replace(moments=tuple(
                    m._replace(link=(source.link_at(m.t - momentos.LINK_BEFORE_S) or "") if m.t is not None else "")
                    for m in ev.kills.moments or ()))
            out.append(row)
    return out
