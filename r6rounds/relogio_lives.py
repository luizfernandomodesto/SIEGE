"""O relógio das kills das lives já rodadas: a planilha ``relogio_das_kills.xlsx`` de um conjunto (o botão "Relógio das kills").

A live analisada antes de o relógio do round ser lido (0.17.53) não tem a hora das kills, mas a caixa-preta dela
(``caixapreta``, desde a 0.17.49) tem a barra de cima de cada tela, com o relógio, em resolução cheia, a cada 1 a 10 segundos. É
o bastante: numa tela o relógio anda junto com o vídeo, e a reta dele dá a hora de cada linha do feed (``relogio``). Nada é
baixado, e nada do que está na pasta da live muda.

- As kills e as mortes mostradas são sempre as da planilha da live (com o que o analista já corrigiu): uma linha para cada
  uma. A leitura de hoje só dá a hora delas; o que não casar com uma kill da planilha sai "?" (``momentos.fields``).
- Live já com o relógio nas leituras: vale a aba "Relógio das kills" da planilha dela.
- Sem a caixa-preta inteira: na live de uma tela só, as fotos da barra de cima do kills_linhas.npz (uma por linha do feed); nas
  outras, "?" no que faltar.
- O que foi lido da caixa-preta fica em ``relogio.json``, na pasta da live: na próxima vez ela não é lida de novo, e ele vale
  também se ela já foi apagada.
"""

from __future__ import annotations

import json
import os
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from . import momentos, readings, relogio, report
from .caixapreta import FILE as BOX_FILE, box_path
from .inicio_round import SAME_BANNER_S, _csv_rows, _video_id, folder_links
from .video import VideoSource

SHEET = "relogio_das_kills.xlsx"
SPANS_FILE = "relogio.json"
READER = 1                    # muda quando a leitura do relógio muda: o relogio.json de antes não vale mais
BOX_SHARE = 0.7               # quanto do tempo de uma live é a leitura da caixa-preta (o resto refaz as kills)

READY, BOX, PHOTOS, NO_BOX, NO_KILLS = "pronta", "caixa-preta", "fotos", "sem caixa-preta", "sem kills"
NO_READINGS = "sem leituras"


IN_USE = f"Não deu para gravar a {SHEET}: ela deve estar aberta no Excel. Feche e tente de novo."


class Stopped(Exception):
    """Quem pediu mandou parar."""


class _Broken(Exception):
    """Um arquivo da live que não abre: o texto é o que o analista lê; o erro de verdade (``__cause__``) vai para o registro."""


@dataclass
class Live:
    """Uma live do conjunto e de onde veio a hora das kills dela."""

    name: str
    how: str = ""             # READY, BOX...; "" se deu erro
    problem: str = ""         # o que não deixou completar a live (a hora que faltar sai "?")
    events: int = 0           # kills e mortes
    timed: int = 0            # ... com a hora
    detail: str = ""          # o erro do programa por trás do ``problem``, só para o registro
    unread: int = 0           # rounds em que as kills são "?"


@dataclass
class Result:
    path: Path                # a planilha (gravada, se ``saved``)
    lives: list[Live] = field(default_factory=list)
    saved: bool = False
    problem: str = ""         # por que a planilha não foi gravada
    in_use: bool = False      # ... porque ela está aberta no Excel (fechando, dá para tentar de novo)
    rows: list = field(default_factory=list, repr=False)          # as linhas já prontas (``save``)

    def named(self, how: str) -> list[str]:
        return [live.name for live in self.lives if live.how == how and not live.problem]

    def save(self) -> "Result":
        """Grava a planilha com as linhas prontas. Com ela aberta no Excel, é só chamar de novo: nada é lido outra vez."""
        self.problem, self.in_use = "", False
        try:
            report.write_clock_sheet(self.rows, self.path)
            self.saved = True
        except PermissionError:
            self.problem, self.in_use = IN_USE, True
        except OSError as exc:
            self.problem = f"Não deu para gravar a {SHEET}: confira se há espaço no disco ({exc.strerror or type(exc).__name__})."
        return self

    def text(self, most: int | None = None) -> str:
        """O resumo, para a linha de comando e para a janela. ``most``: quantos nomes de lives mostrar em cada lista (a do
        registro vai inteira, com os erros do programa)."""
        def names(found: list[str]) -> str:
            more = len(found) - most if most is not None else 0
            return ", ".join(found[:most]) + f" e mais {more} (a lista está no registro)" if more > 0 else ", ".join(found)

        out = []
        shown = [live for live in self.lives if live.events]
        if shown:
            events, timed = sum(live.events for live in shown), sum(live.timed for live in shown)
            out.append(f"{_count(len(shown), 'live', 'lives')}: {timed} de {events} kills e mortes com a hora do round"
                       + (f" ({100 * timed / events:.0f}%); as outras saem com \"?\"." if timed < events else "."))
        unread = sum(live.unread for live in self.lives)
        if unread:
            out.append(f"{_count(unread, 'round', 'rounds')} com as kills \"?\" (quase nada do feed foi lido): na planilha só "
                       "estão as que apareceram, embaixo de um aviso.")
        no_box = self.named(NO_BOX)
        if no_box:
            out.append(f"Sem a caixa-preta ({_count(len(no_box), 'live', 'lives')}, tudo com \"?\"): {names(no_box)}. Ela "
                       "fica na pasta caixa_preta do conjunto e existe nas lives rodadas desde a 0.17.49.")
        no_readings = self.named(NO_READINGS)
        if no_readings:
            out.append(f"Sem o {readings.FILE} na pasta da live ({_count(len(no_readings), 'live', 'lives')}, tudo com \"?\"): "
                       f"{names(no_readings)}.")
        photos = self.named(PHOTOS)
        if photos:
            out.append(f"Sem a caixa-preta inteira, com a hora lida das fotos do kill feed (tela única): {names(photos)}.")
        no_kills = self.named(NO_KILLS)
        if no_kills:
            out.append(f"Sem kills lidos (não entram): {names(no_kills)}.")
        broken = [live for live in self.lives if live.problem]
        for live in broken[:most]:
            why = live.problem + (f": {live.detail}" if live.detail and most is None else "")
            out.append(f"{live.name}: não deu para completar ({why}); a hora que falta sai com \"?\"." if live.events else
                       f"{live.name}: ficou de fora ({why}).")
        if len(broken) > len(broken[:most]):
            out.append(f"E mais {_count(len(broken) - most, 'live', 'lives')} com problema (a lista está no registro).")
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
    if _in_use(result.path):              # (melhor dizer já do que depois de ler tudo)
        result.problem, result.in_use = IN_USE, True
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
        except Exception as exc:  # noqa: BLE001 - planilha estragada
            rows, live.detail = [], f"{type(exc).__name__}: {exc}"
        if not rows:
            live.problem = "a planilha.xlsx dela está vazia ou não abriu"
            result.lives.append(live)
            continue
        rows = _linked(report.up_to_date(rows, live.name), sheet.parent)
        try:
            rows = _timed(rows, sheet.parent, live, tell)
        except Stopped:
            raise
        except Exception as exc:  # noqa: BLE001 - uma live com problema não para as outras
            cause = exc.__cause__ if isinstance(exc, _Broken) else exc
            live.problem = str(exc) if isinstance(exc, _Broken) else "erro do programa"
            live.detail = f"{type(cause).__name__}: {cause}" if cause is not None else ""
        fields = report.clock_rows(rows)
        live.unread = sum(r.event == report.CLOCK_EVENTS[momentos.UNREAD] for r in fields)
        fields = [r for r in fields if r.event in (report.CLOCK_EVENTS[momentos.KILL], report.CLOCK_EVENTS[momentos.DEATH])]
        live.events, live.timed = len(fields), sum(r.clock != momentos.DOUBT for r in fields)
        result.lives.append(live)
        videos.append(rows)
    done = {sheet.parent for sheet in sheets}
    result.lives += [Live(path.parent.name, problem=f"a análise dela não terminou: não tem a {report.SHEET_FILE}")
                     for path in sorted(folder.glob(f"**/{readings.FILE}")) if path.parent not in done]
    if stop():                            # (cancelado enquanto a última live acabava)
        raise Stopped
    say("Gravando a planilha", 1.0)
    rows = report.by_date(videos)
    if not report.clock_rows(rows):
        result.problem = "Nenhuma live dessa pasta tem as kills lidas."
        return result
    result.rows = rows
    return result.save()


def _in_use(path: Path) -> bool:
    """A planilha de antes está aberta no Excel (ele não deixa gravar por cima)."""
    try:
        with open(path, "r+b"):
            return False
    except FileNotFoundError:
        return False
    except OSError:
        return True


def _linked(rows: list, folder: Path) -> list:
    """As linhas com o link do começo do round, também na planilha de antes de a coluna "Link do round" existir: é o que a kill sem
    hora mostra."""
    if all(row.link or not row.kills for row in rows):
        return rows
    try:
        links = folder_links(folder)
    except Exception:  # noqa: BLE001 - leituras estragadas: fica sem o link
        return rows
    return [row if row.link else row._replace(link=links.get((row.map, row.round), "")) for row in rows]


def _timed(rows: list, folder: Path, live: Live, tell) -> list:
    """As linhas da planilha da live com a hora de cada kill e de cada morte. ``live`` fica com de onde ela veio e o que faltou."""
    if not any(row.kills for row in rows):
        live.how = NO_KILLS
        return rows
    path = folder / readings.FILE
    timed = any(m.clock != momentos.DOUBT for row in rows for m in row.moments)
    if not path.exists():
        live.how = READY if timed else NO_READINGS
        return rows
    try:
        data = readings.load(path)
        kills = data.get("kills") or {}
    except Exception as exc:  # noqa: BLE001 - qualquer erro aqui é o arquivo
        if timed:
            live.how = READY
            return rows
        raise _Broken(f"o {readings.FILE} dela está estragado") from exc
    if "relogio" in kills and any(row.moments for row in rows):
        live.how = READY
        return rows
    if not kills.get("linhas"):
        live.how = NO_BOX
        return rows
    if "relogio" in kills:
        spans, live.how = kills["relogio"], READY
    else:
        spans = _spans(folder, kills, live, tell)
    tell("vendo a hora de cada kill", BOX_SHARE)
    maps = readings.replay({**data, "kills": {**kills, "relogio": spans}})
    report.apply_round_fixes(maps, folder.name)
    csv_rows = _csv_rows(folder)
    source = VideoSource(folder, folder.name, _video_id(folder, csv_rows))
    return _joined(rows, maps, source, csv_rows)


def _spans(folder: Path, kills: dict, live: Live, tell) -> list:
    """Os trechos do relógio (``relogio``) de uma live que não os tem nas leituras: da caixa-preta; sem ela, ou com ela pela
    metade, das fotos da live de uma tela só."""
    path = next((p for p in (folder / BOX_FILE, box_path(folder)) if p.exists()), None)
    kept, spans = folder / SPANS_FILE, []
    if path is None:
        saved = _saved(kept)                       # (apagada depois de lida: vale o que ficou guardado dela)
        live.how = NO_BOX if saved is None else BOX
        spans, live.problem = saved or ([], "")
    else:
        live.how = BOX
        try:
            spans, live.problem = _box_spans(path, kept, tell)
        except _Broken as exc:
            live.problem, live.detail = str(exc), f"{type(exc.__cause__).__name__}: {exc.__cause__}" if exc.__cause__ else ""
    if (live.how == NO_BOX or live.problem) and "ocr" in kills:      # live de uma tela só
        try:
            photos = relogio.from_photos(readings.load_kill_crops(folder), kills["linhas"])
        except Exception as exc:  # noqa: BLE001 - o arquivo das fotos estragado: fica como sem elas
            photos, live.detail = None, "; ".join(x for x in (live.detail, f"fotos: {type(exc).__name__}: {exc}") if x)
        if photos:
            live.how, live.problem = PHOTOS, ""
            return photos
    return spans


def _saved(kept: Path, **stamp) -> tuple[list, str] | None:
    """O que já foi lido da caixa-preta (``SPANS_FILE``), com o que dizer dela; None se não há, se é de outra leitura do relógio
    ou se não é o do ``stamp``."""
    try:
        saved = json.loads(kept.read_text(encoding="utf-8"))
        if all(saved.get(key) == value for key, value in {"leitor": READER, **stamp}.items()):
            return saved["trechos"], saved.get("falta", "")
    except (OSError, ValueError, KeyError, AttributeError):
        pass
    return None


def _box_spans(path: Path, kept: Path, tell) -> tuple[list, str]:
    """Os trechos do relógio lidos da caixa-preta (ou do ``SPANS_FILE``, se ela já foi lida) e, se ela não tem a live toda, o que
    dizer dela."""
    size = path.stat().st_size
    saved = _saved(kept, caixa_preta=size)
    if saved is not None:
        return saved
    left = total = 0

    def watch(i: int, n: int) -> None:
        nonlocal left
        tell(f"lendo o relógio na caixa-preta, {100 * i // n}%", BOX_SHARE * i / n)
        left = n - i - 1

    try:
        box = readings.load_black_box(path)
        left = total = len(box.videos.get("feed", {}).get("t", ()))
        # (a gravação que para no meio, sem espaço no disco, deixa o que já tinha gravado e o erro no índice)
        missing = "a caixa-preta dela parou de gravar no meio da análise" if box.index.get("erro") or not total else ""
        spans = relogio.from_box(box, watch)
    except (zipfile.BadZipFile, zlib.error, EOFError, ValueError, LookupError, AttributeError, TypeError) as exc:
        raise _Broken("a caixa-preta dela está estragada") from exc
    except OSError as exc:
        raise _Broken("não deu para abrir a caixa-preta dela") from exc
    if total and left == total:
        raise _Broken("os quadros da caixa-preta dela não abriram")
    if left:                  # (o ffmpeg parou no meio: vale o que deu para ler, e na próxima vez ela é lida de novo)
        return spans, "a caixa-preta dela só foi lida até um pedaço; tente de novo"
    try:
        tmp = kept.with_suffix(".tmp")
        tmp.write_text(json.dumps({"leitor": READER, "caixa_preta": size, **({"falta": missing} if missing else {}), "trechos": spans},
                                  separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, kept)
    except OSError:           # (sem espaço ou pasta só de leitura: na próxima vez ela é lida de novo)
        pass
    return spans, missing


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
