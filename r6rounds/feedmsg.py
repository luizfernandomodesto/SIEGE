"""Mensagens do jogo no kill feed que não são kill (live em grade).

A leitura dos nomes da grade acha o nick do jogador no começo de "Atom.100T has found the bombs"
e a linha vira kill ou morte de um dos nossos; com ela, o primeiro duelo do round sai errado (14 dos
erros de treino da 0.17.26 eram essa linha). "Friendly Fire turned off until Action Phase" (começo
da preparação) também vira kill às vezes. As linhas recortadas em resolução cheia
(``killfeed.line_crops``) dizem quais são mensagem, e elas ficam de fora da decisão.

O desenho da frase muda de live para live (quem grava, o tamanho da tela na grade, o OBS, a nitidez:
o texto tem uns 4 px de altura), então nenhum molde fixo serve para todas. O jeito é adaptativo:

1. um molde geral de cada mensagem (``assets/killfeed_mensagens.npz``, montado com recortes de lives
   de treino) só escolhe os candidatos: a faixa clara da frase com nota >= ``CAND``;
2. dos candidatos com mais nota, o grupo mais denso dos que se parecem entre si (só as letras: o
   pedaço menos a média na horizontal, ``_letters``) é a semente do molde da live, que é refeito com
   os recortes que bateram nele (até ``ROUNDS`` voltas);
3. a nota de cada recorte é a semelhança das letras com o molde da live; o corte de cada tipo é
   ``GAP`` acima do percentil 95 das notas das linhas comuns da própria live (as abaixo de
   ``REFINE``; no mínimo ``MIN_CUT``): onde o molde da live encosta nas linhas comuns, o corte sobe;
4. a linha é mensagem quando um recorte dela passa do corte e o outro (se houver) também lembra a
   mensagem (``OTHER`` abaixo do corte): a linha que a leitura emendou de uma mensagem com uma kill
   que entrou por cima fica;
5. o desenho também muda de tela para tela na mesma live (tamanho da tela, recorte deslocado), e o
   molde da live inteira sai da tela onde a frase está mais nítida. Então cada tela aprende o seu:
   a mensagem aparece no feed de todos ao mesmo tempo, e as linhas da tela que nasceram (``DT``) nos
   momentos das mensagens achadas no passo 4 são as candidatas a semente do molde dessa tela (o
   grupo mais denso delas, como no passo 2, e as voltas do passo 3 só com os recortes da tela). A
   linha que for mensagem pelo molde da tela ou pelo da live inteira fica de fora.

Tipo de mensagem com menos de ``MIN_CAND`` candidatos na live, ou sem um grupo semente de pelo menos
``MIN_GROUP`` recortes parecidos, não é filtrado (fica como era); tela sem grupo semente de
``MIN_GROUP`` fica só com o molde da live inteira.
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

MOLDS_FILE = Path(__file__).resolve().parent / "assets" / "killfeed_mensagens.npz"

SHAPE = (19, 286)       # o recorte da linha na grade de referência (ROW_H + 2 CROP_PAD por CROP_LEFT + ...)
ROWS = (1, 17)          # faixa de linhas do recorte onde a frase é procurada
X0 = 120                # a frase fica na metade direita do recorte (o feed é alinhado à direita)
OPEN_K = 5              # tophat: o recorte menos a abertura 5x5 (tira o fundo, fica o texto claro)
LETTERS_W = 9           # "só letras": menos a média de 9 px na horizontal (faixa lisa vira zero)
MIN_STD = 6.0           # janela sem textura de letra (listra, parede lisa) não conta
CAND = 0.80             # nota do molde geral para ser candidato
MIN_CAND = 20           # menos candidatos que isso: esse tipo de mensagem não é filtrado na live
INIT = 40               # candidatos de maior nota olhados para achar o grupo semente
PAIR = 0.60             # dois candidatos "se parecem" (só letras, folga de 2 px)
MIN_GROUP = 12          # o grupo semente precisa de tantos candidatos parecidos (senão, não há mensagem)
REFINE = 0.70           # recortes que refazem o molde da live na volta seguinte
ROUNDS = 3              # voltas do molde da live
MAX_SEEDS = 400         # no máximo esses recortes (os de maior nota) entram no molde da live
GAP = 0.20              # o corte: percentil 95 das notas comuns da live + GAP ...
MIN_CUT = 0.60          # ... e no mínimo isto
OTHER = 0.15            # o outro recorte da linha precisa de corte - OTHER
DT = 1.5                # s: a mesma mensagem nasce no feed de todas as telas nesse intervalo
TILE_INIT = 80          # linhas da tela nascidas nos momentos das mensagens olhadas para o grupo semente

_molds: dict | None = None


def molds() -> dict[str, np.ndarray]:
    global _molds
    if _molds is None:
        with np.load(MOLDS_FILE) as z:
            _molds = {k: z[k].astype(np.float32) for k in z.files}
    return _molds


def _tophat(crop: np.ndarray) -> np.ndarray:
    if crop.shape != SHAPE:
        crop = cv2.resize(crop, SHAPE[::-1], interpolation=cv2.INTER_AREA)
    c = crop.astype(np.float32)
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (OPEN_K, OPEN_K))
    return (c - cv2.morphologyEx(c, cv2.MORPH_OPEN, k))[ROWS[0]:ROWS[1], X0:]


def _letters(a: np.ndarray) -> np.ndarray:
    return (a - cv2.blur(a, (LETTERS_W, 1), borderType=cv2.BORDER_REFLECT)).astype(np.float32)


def _textured(h: np.ndarray, th: int, tw: int) -> np.ndarray:
    """Janelas (do tamanho do molde) com textura de letra: desvio das letras >= MIN_STD."""
    m1 = cv2.boxFilter(h, -1, (tw, th), anchor=(0, 0), borderType=cv2.BORDER_CONSTANT)
    m2 = cv2.boxFilter(h * h, -1, (tw, th), anchor=(0, 0), borderType=cv2.BORDER_CONSTANT)
    sd = np.sqrt(np.maximum(m2 - m1 * m1, 0))
    return sd[:h.shape[0] - th + 1, :h.shape[1] - tw + 1] >= MIN_STD


def _best(img: np.ndarray, tpl: np.ndarray, ok: np.ndarray) -> tuple[float, tuple[int, int]]:
    r = cv2.matchTemplate(img, tpl, cv2.TM_CCOEFF_NORMED)
    r = np.where(ok, r, -1.0).astype(np.float32)
    _, mx, _, loc = cv2.minMaxLoc(r)
    return float(mx), loc


def _general(tops: list, letters: list, mold: np.ndarray) -> tuple[np.ndarray, list, list]:
    """Nota do molde geral em cada recorte, onde ela está e as janelas com textura de letra."""
    th, tw = mold.shape
    ok = [_textured(h, th, tw) for h in letters]
    general = np.zeros(len(tops))
    loc = []
    for i, t in enumerate(tops):
        general[i], l = _best(t, mold, ok[i])
        loc.append(l)
    return general, loc, ok


def _learn(init: list, idx: list, loc: list, letters: list, ok: list, shape: tuple,
           scores: np.ndarray) -> dict:
    """O grupo semente (o recorte de ``init`` com mais recortes parecidos e esses), o molde refeito com
    os recortes de ``idx`` que bateram nele e o corte: escreve em ``scores`` a nota dos recortes de
    ``idx`` (fica zero se não há grupo semente de ``MIN_GROUP``). Devolve o info."""
    th, tw = shape

    def window(i: int, l: tuple[int, int]) -> np.ndarray:
        pad = cv2.copyMakeBorder(letters[i], 1, 1, 2, 2, cv2.BORDER_REFLECT)
        return pad[l[1]:l[1] + th + 2, l[0]:l[0] + tw + 4]

    def piece(i: int, l: tuple[int, int]) -> np.ndarray:
        return letters[i][l[1]:l[1] + th, l[0]:l[0] + tw]

    sim = np.array([[1.0 if a == b else cv2.matchTemplate(window(b, loc[b]), piece(a, loc[a]),
                                                          cv2.TM_CCOEFF_NORMED).max()
                     for b in init] for a in init])
    center = int(np.argmax((sim >= PAIR).sum(1)))
    seeds = [init[k] for k in range(len(init)) if sim[center, k] >= PAIR]
    info = {"grupo": len(seeds), "sementes": 0, "corte": None}
    if len(seeds) < MIN_GROUP:
        # a mensagem se repete igual (grupo de 20 a 40 dos 40 nas lives de treino); um grupo pequeno é
        # de linhas comuns parecidas por acaso (6 numa live sem mensagem): não há molde
        return info
    at = {i: loc[i] for i in idx}
    idx_a = np.array(idx)
    for _ in range(ROUNDS):
        ref = piece(seeds[0], at[seeds[0]])
        parts = []
        for i in seeds:
            w = window(i, at[i])
            _, _, _, l = cv2.minMaxLoc(cv2.matchTemplate(w, ref, cv2.TM_CCOEFF_NORMED))
            parts.append(w[l[1]:l[1] + th, l[0]:l[0] + tw])
        live = np.mean(parts, axis=0).astype(np.float32)
        for i in idx:
            s, at[i] = _best(letters[i], live, ok[i])
            scores[i] = max(s, 0.0)
        sub = scores[idx_a]
        new = [int(idx_a[k]) for k in np.argsort(-sub, kind="stable")[:MAX_SEEDS] if sub[k] >= REFINE]
        if len(new) < 3 or set(new) == set(seeds):
            break
        seeds = new
    info["sementes"] = len(seeds)
    # o corte vem das linhas comuns (as notas abaixo de REFINE): não depende de quantas mensagens há
    bulk = scores[idx_a][scores[idx_a] < REFINE]
    info["corte"] = round(max(MIN_CUT, float(np.percentile(bulk, 95)) + GAP), 3) if len(bulk) else None
    return info


def _hits(per_line: dict, scores: np.ndarray, cut: float | None) -> list[int]:
    """As linhas (de ``per_line``: linha -> recortes) com um recorte acima do corte e o outro perto."""
    if cut is None:
        return []
    out = []
    for j, ii in per_line.items():
        ss = [float(scores[i]) for i in ii]
        if max(ss) >= cut and (len(ss) == 1 or min(ss) >= cut - OTHER):
            out.append(j)
    return out


def message_lines(crops: dict | None) -> dict | None:
    """As linhas (índices em "linhas" do leituras.json.gz) que são mensagem do jogo, pelos recortes
    do kills_linhas.npz (``killfeed.line_crops``): {"linhas": [...], "tipos": {tipo: info}}. None
    sem recortes."""
    if crops is None or not len(crops.get("recortes", [])):
        return None
    from .killfeed import CROP_OBS

    keep = [i for i, k in enumerate(crops["obs"]) if int(k) in CROP_OBS]
    rec = [crops["recortes"][i] for i in keep]
    line = [int(crops["linha"][i]) for i in keep]
    tiles = [int(crops["tela"][i]) for i in keep] if crops.get("tela") is not None else None
    born: dict[int, float] = {}
    if crops.get("t") is not None:
        for i in keep:
            j = int(crops["linha"][i])
            born[j] = min(born.get(j, np.inf), float(crops["t"][i]))
    tops = [_tophat(c) for c in rec]
    letters = [_letters(t) for t in tops]
    per_line: dict[int, list[int]] = {}
    for i, j in enumerate(line):
        per_line.setdefault(j, []).append(i)
    by_tile: dict[int, list[int]] = {}
    for i, k in enumerate(tiles or []):
        by_tile.setdefault(k, []).append(i)
    found: set[int] = set()
    kinds = {}
    for name, mold in molds().items():
        general, loc, ok = _general(tops, letters, mold)
        order = np.argsort(-general, kind="stable")
        cand = [int(i) for i in order[:MAX_SEEDS] if general[i] >= CAND]
        info: dict = {"candidatos": len(cand), "sementes": 0, "corte": None}
        scores = np.zeros(len(tops), np.float32)
        if len(cand) >= MIN_CAND:
            info.update(_learn(cand[:INIT], list(range(len(tops))), loc, letters, ok, mold.shape, scores))
        hits = set(_hits(per_line, scores, info["corte"]))
        if hits and tiles is not None and born:
            # cada tela com o seu molde: sementes nas linhas dela nascidas junto com as mensagens achadas
            when = np.array(sorted({born[j] for j in hits}))
            per_tile = {}
            for k, idx in sorted(by_tile.items()):
                near = [i for i in idx if np.abs(when - born[line[i]]).min() <= DT]
                if len(near) < MIN_GROUP:
                    continue
                near.sort(key=lambda i: -general[i])
                own = np.zeros(len(tops), np.float32)
                tinfo = _learn(near[:TILE_INIT], idx, loc, letters, ok, mold.shape, own)
                lines_k = {j: [i for i in ii if tiles[i] == k] for j, ii in per_line.items()
                           if tiles[ii[0]] == k}
                more = set(_hits(lines_k, own, tinfo["corte"])) - hits
                tinfo["linhas"] = len(more)
                per_tile[str(k)] = tinfo
                found.update(more)
            info["telas"] = per_tile
        info["linhas"] = len(hits) + sum(v["linhas"] for v in info.get("telas", {}).values())
        kinds[name] = info
        found.update(hits)
    return {"linhas": sorted(found), "tipos": kinds}


def add_to_readings(data: dict, crops: dict | None) -> dict:
    """Leituras de antes da 0.17.27 (sem "mensagens"), de live em grade, com os recortes do
    kills_linhas.npz: marca as linhas que são mensagem do jogo, como a análise de agora faria (para
    refazer e conferir as lives já rodadas). Devolve ``data``."""
    kills = data.get("kills")
    if (kills and kills.get("linhas") and not kills.get("nota") and "ocr" not in kills
            and "mensagens" not in kills and crops is not None):
        messages = message_lines(crops)
        if messages is not None:
            kills["mensagens"] = messages
    return data


def indices(messages: dict | list | None) -> list[int]:
    """Os índices das linhas que são mensagem do jogo (de ``message_lines`` ou já a lista), para o
    ``messages`` de ``killfeed.decide``."""
    if not messages:
        return []
    return [int(j) for j in (messages["linhas"] if isinstance(messages, dict) else messages)]


def summary(messages: dict | None) -> str:
    if not messages:
        return ""
    names = {"bombs": '"has found the bombs"', "ff": '"Friendly Fire turned off"'}
    parts = [f"{names.get(k, k)}: {v['linhas']}" for k, v in messages["tipos"].items() if v.get("linhas")]
    return (f"{len(messages['linhas'])} linha(s) do feed eram mensagem do jogo e ficaram de fora"
            + (f" ({', '.join(parts)})" if parts else ""))
