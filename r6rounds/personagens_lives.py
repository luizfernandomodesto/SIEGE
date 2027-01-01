"""Os personagens das lives já rodadas, pela caixa-preta (o botão "Relógio das kills" e o "Enviar para a oficial").

A live analisada antes de os personagens serem lidos (0.17.53) não tem os nicks da escolha, mas a caixa-preta dela (desde a
0.17.49) tem a barra de cima de cada tela em resolução cheia, a cada 1 a 10 segundos: os cinco ícones do nosso time na fase de
ação. De quem é cada um sai do dono de cada tela, que o kill feed já deu (``donos_barra``). Nada é baixado, e a planilha da live
não muda: o que foi lido fica no ``FILE``, na pasta dela, e o botão de enviar para a oficial preenche com ele só o que está vazio.

- Vale para a live de várias telas com as leituras dos ícones (``kills.icones``, desde a 0.17.39): a geometria da barra de cada tela
  é a que a análise mediu no vídeo inteiro.
- A fase de ação sai do relógio do round (``relogio``), que o botão lê antes.
- Live com os personagens na planilha (rodada desde a 0.17.53): vale a planilha.
- Quem chama é o ``relogio_lives``, que refaz as kills da live uma vez só para a hora delas e para os personagens.
"""

from __future__ import annotations

import json
import os
import zipfile
import zlib
from bisect import bisect_right
from pathlib import Path

import cv2
import numpy as np

from . import na_acao, readings, relogio
from .avisos import warn
from .caixapreta import FILE as BOX_FILE, _span, box_path
from .donocard import NAMES as PLAYERS
from .icones import region

FILE = "personagens.json"
# Muda quando o personagens.json de antes não vale mais: a caixa-preta seria aberta de novo. Moldes novos não o mudam: o que foi lido com
# os de antes segue valendo, com a nota mínima deles ("moldes", ``na_acao.low_note``).
READER = 1
COUNT = 3                 # muda quando a decisão muda (``donos_barra``, ``personagens``): os personagens são refeitos no envio
READS = 20                # quadros lidos por tela em cada fase de ação: os primeiros, com quase todos vivos
GOOD_ICONS = 0.75          # a nota média dos cinco ícones no lugar certo (de .80 a .95 nas lives de treino; no errado, até .68)
SAME_PHASE_S = 8.0        # o relógio da mesma fase acaba na mesma hora do vídeo, com a folga de um pulo da transmissão


def from_box(box, geometry: list, spans: list[list], tell=None) -> list[list]:
    """As linhas de ``na_acao.ActionWatcher.to_list`` de uma live pela caixa-preta dela. ``geometry``: a "geometria" dos ícones das
    leituras; ``spans``: os trechos do relógio (``relogio``). ``tell(quadro, total)``: o andamento."""
    known: dict[int, tuple[list[float], list[tuple]]] = {}
    for t, tile, *geo in geometry:
        times, geos = known.setdefault(int(tile), ([], []))
        times.append(t)
        geos.append(tuple(geo))
    kept = box.index["regiao"]
    windows: list[dict] = []
    open_: dict[int, dict] = {}
    good: dict[int, tuple] = {}
    frames, total = box.frames("feed"), len(box.videos.get("feed", {}).get("t", ()))
    try:
        for i, t, image in frames:
            if tell is not None:
                tell(i, total)
            for index, _, _, w, h, x, y, cw, ch in box.tiles(i):
                span = relogio.span_at(spans, index, t) if index in known else None
                k = bisect_right(known[index][0], t) - 1 if span is not None else -1
                if k < 0 or not relogio.is_action(spans, span):
                    continue
                now = open_.get(index)
                if now is None or abs(now["end"] - span[relogio.END]) > SAME_PHASE_S:
                    now = open_[index] = {"tile": index, "end": span[relogio.END], "t0": t, "notes": []}
                    windows.append(now)
                if len(now["notes"]) >= READS:
                    continue
                x0, y0, x1, y1 = _span((0, 0, w, h), kept, (cw, ch))
                part = image[y:y + ch, x:x + cw]
                if (y1 - y0, x1 - x0) != part.shape[:2]:
                    part = cv2.resize(part, (x1 - x0, y1 - y0), interpolation=cv2.INTER_CUBIC)
                tile = np.zeros((h, w, 3), np.uint8)
                tile[y0:y1, x0:x1] = part[:h - y0, :w - x0]
                top = region(tile)
                if top is not None:
                    now["t1"] = t
                    now["notes"].append(_icons(top, known[index][1][k], good, index))
    finally:
        frames.close()                               # (parada no meio: o ffmpeg e a pasta temporária dele saem já)
    return [na_acao.window_row(w["tile"], w["t0"], w["t1"], min(2, int((w["end"] - w["t0"]) // 60)), w["notes"]) for w in windows if w["notes"]]


def _icons(top: np.ndarray, geo: tuple, good: dict[int, tuple], tile: int) -> list[dict[str, np.ndarray]]:
    """``na_acao.read_icons`` de uma tela. O placar às vezes é achado no lugar errado (com o "10", de dois algarismos, a barra do round
    12 saía deslocada em todas as telas: M80 6/23 Bank, OL 8/28 Chalet), mas a barra não sai do lugar: vale também o último em que os
    ícones desta tela se pareceram com personagens (``good``), e fica o que dá os ícones mais parecidos."""
    def alike(icons) -> float:
        return float(np.mean([max(by[side].max() for side in na_acao.SIDES) for by in icons]))

    before = good.get(tile, geo)
    icons = na_acao.read_icons(top, geo)
    if max(abs(a - b) for a, b in zip(before, geo)) > na_acao.GEO_FAR:
        there = na_acao.read_icons(top, before)
        if alike(there) > alike(icons):
            return there
    if alike(icons) >= GOOD_ICONS:
        good[tile] = geo
    return icons


def with_icons(folder: Path, data: dict, spans: list[list], tell=lambda text, done: None) -> dict:
    """As leituras de uma live já rodada com os ícones da caixa-preta dela, como as de uma live da 0.17.53 (``kills.personagens``): o
    ``readings.replay`` faz o resto. Sem de onde tirar (ou com a caixa-preta que não abre), as leituras como estavam: os
    personagens são só mais uma coluna, e a hora das kills não pode depender deles."""
    kills = data.get("kills") or {}
    if kills.get("personagens") or not kills.get("linhas"):
        path = _box(folder)
        found = any((kills.get("personagens") or {}).get(key) for key in ("corridas", "lugares", "acao"))
        if path is not None and not found and "acao" not in _saved(folder):
            # (a análise procurou e não achou nenhum: não há mais o que ler, e o envio não pede o botão de novo)
            _write(Path(folder) / FILE, {"leitor": READER, "caixa_preta": path.stat().st_size, "acao": []})
        return data
    saved = _saved(folder)
    rows, molds = saved.get("acao"), saved.get("moldes", 1)
    if rows is None:
        molds = na_acao.MOLDS_NOW
        geometry = [] if "ocr" in kills else (kills.get("icones") or {}).get("geometria") or []        # (o "ocr" é da tela única)
        rows = _from_box(folder, geometry, spans, tell)
    return {**data, "kills": {**kills, "personagens": {"jogadores": list(PLAYERS), "moldes": molds, "acao": rows}}} if rows else data


def _from_box(folder: Path, geometry: list, spans: list[list], tell) -> list[list]:
    """Os ícones lidos da caixa-preta, já guardados no ``FILE``; [] sem ela. A que só abre até um pedaço vale, e é lida de novo na
    próxima vez. (Na live de uma tela só não há de quem comparar: fica guardado que não há o que ler.)"""
    path = _box(folder)
    if path is None or geometry and not spans:
        return []
    left = 1

    def watch(i: int, n: int) -> None:
        nonlocal left
        left = n - i - 1
        tell(f"lendo os personagens na caixa-preta, {100 * i // n}%", i / n)

    try:
        rows = from_box(readings.load_black_box(path), geometry, spans, watch) if geometry else []
        if not left or not geometry:
            _write(folder / FILE, {"leitor": READER, "moldes": na_acao.MOLDS_NOW, "caixa_preta": path.stat().st_size, "acao": rows})
        return rows
    except BROKEN as exc:
        warn(folder, "não consegui ler os personagens (Atom OP a Kas OP) na caixa-preta", exc)
        return []


def keep(folder: Path, groups: list[list]) -> None:
    """Guarda os personagens de cada round (``groups``: as linhas da planilha, ``SheetRow``, de cada partida), já refeitos com os
    ícones da caixa-preta: é o que o envio para a oficial usa."""
    saved = _saved(folder)
    if saved.get("acao"):
        done = [[(row.map, row.round, row.result, list(row.picks)) for row in group] for group in groups]
        _write(folder / FILE, {**saved, **_stamp(folder), "partidas": done})


def waiting(folder: Path) -> bool:
    """A live tem a caixa-preta, e os personagens dela ainda não foram lidos (o botão "Relógio das kills" não passou por ela)?"""
    return _box(folder) is not None and "acao" not in _saved(folder)


def count(rows: list, folder: Path) -> tuple[int, int]:
    """(personagens lidos da caixa-preta da live, de quantos), para o resumo do botão."""
    if not _saved(folder).get("acao"):
        return 0, 0
    return sum(pick not in ("", na_acao.DOUBT) for row in rows for pick in row.picks), len(PLAYERS) * sum(bool(row.kills) for row in rows)


def kept(groups: list[list], folder: Path, again) -> list:
    """As linhas da planilha de uma live antiga (``groups``, por partida) com os personagens que o botão "Relógio das kills" já leu; como
    estão se ele não passou, ou se a planilha já os tem (a análise dela, ou o que o analista escreveu). A caixa-preta nunca é aberta
    aqui; se a conta mudou (``COUNT``), ``again()`` refaz as linhas com o que foi lido dela."""
    rows = [row for group in groups for row in group]
    if any(row.picks for row in rows):
        return rows
    saved = _load(folder)                                # (estragado: o erro sobe, e ``relogio_lives.with_picks`` avisa e põe "?")
    if not saved.get("acao"):
        return rows
    done = saved.get("partidas") or []
    if ({key: saved.get(key) for key in _stamp(folder)} != _stamp(folder)
            or [was[0][0] for was in done] != [group[0].map for group in groups]):
        found = again()
        return [row._replace(picks=new.picks) for row, new in zip(rows, found)] if len(found) == len(rows) else rows
    out = []
    for group, was in zip(groups, done):
        picks = {(no, result): tuple(read) for _, no, result, read in was}
        out += [row._replace(picks=picks.get((row.round, row.result), ())) for row in group]
    return out


BROKEN = (OSError, zipfile.BadZipFile, zlib.error, EOFError, ValueError, LookupError, AttributeError, TypeError, cv2.error)


def _stamp(folder: Path) -> dict:
    """O que faz os personagens guardados valerem: a mesma conta (``COUNT``) sobre as mesmas leituras."""
    return {"conta": COUNT, "leituras": (folder / readings.FILE).stat().st_size}


def _saved(folder: Path) -> dict:
    """``_load``, com o que não abre valendo {}: a caixa-preta é lida de novo."""
    try:
        return _load(folder)
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def _load(folder: Path) -> dict:
    """O ``FILE`` da live, se é da leitura de hoje e da caixa-preta que está lá (ou da que ele já apagou); {} se não, ou sem ele. O
    arquivo estragado é erro."""
    try:
        text = (folder / FILE).read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    saved = json.loads(text)
    box = _box(folder)
    good = saved["leitor"] == READER and isinstance(saved["acao"], list)
    return saved if good and (box is None or box.stat().st_size == saved["caixa_preta"]) else {}


def _write(path: Path, saved: dict) -> None:
    try:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(saved, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, path)
    except OSError as exc:    # (sem espaço ou pasta só de leitura: na próxima vez é lido de novo)
        warn(path.parent, "não consegui guardar os personagens já lidos, e eles vão ser lidos de novo", exc)


def _box(folder: Path) -> Path | None:
    return next((p for p in (Path(folder) / BOX_FILE, box_path(folder)) if p.exists()), None)
