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

Tipo de mensagem com menos de ``MIN_CAND`` candidatos na live (o molde geral não serve para o desenho dela: nas lives
de maio a frase "Friendly Fire turned off" tem uma caixa escura atrás e dá 0,55-0,69) procura o grupo semente nos
``FALLBACK_N`` recortes de maior nota acima de ``FALLBACK_FLOOR``, fora das linhas que já são outra mensagem (no FaZe
5/3 o grupo pegava as "has found the bombs"), desde a 0.17.45: FaZe 5/3 +198 linhas, SSG 5/21 +128, Tryout 5/7 +104,
todas a frase. Sem um grupo semente de pelo menos ``MIN_GROUP`` recortes parecidos, o tipo não é filtrado (fica como
era); tela sem grupo semente de ``MIN_GROUP`` fica só com o molde da live inteira.

Mensagens raras (``assets/killfeed_mensagens_raras.npz``): "X has left the game" e "X is the new Squad
Leader" aparecem poucas vezes numa live (o jogador que cai e volta), e a leitura dos nomes também acha o
nick no começo delas (Packer 5/24 Bank round 8: "Spiritz.100T has left the game" virava kill do Spiritz).
Poucas linhas não dão para aprender o molde da live; então o molde é fixo e só vale onde a frase é
inconfundível: o momento da mensagem é quando pelo menos ``RARE_TILES`` telas têm, nascidas juntas
(``DT``), linhas com nota >= ``RARE_STRONG`` (o menor dos recortes da linha); nesse momento, em cada tela,
as linhas nascidas junto com nota acima do percentil 99 das linhas comuns da própria tela (as de fora dos
momentos) + ``RARE_GAP`` (e pelo menos ``RARE_FLOOR``) são a mensagem (a frase sai mais fraca em
algumas telas, mas ainda acima de tudo o que a tela mostra). "X joined the game" não tem molde: nenhuma
live de treino com recortes a mostra.

A largura da frase muda de tela para tela: quem joga com a imagem esticada tem a letra da mesma altura e até 30% mais larga, e o
molde de uma largura só perdia a saída (SSG 5/21 Labs round 3, "Hotancold.M80 has left the game": 0,70, 0,71 e 0,81 nas três telas, e
na largura certa 0,86, 0,88 e 0,88). Desde a 0.17.60 ela é procurada também em todas as larguras (``_left_at``), sem a sobra da tag
que o molde tem no começo; e, como numa largura qualquer as frases ficam parecidas ("has ... the ..."), só vale onde o molde dela ganha
dos das outras mensagens com folga.
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

MOLDS_FILE = Path(__file__).resolve().parent / "assets" / "killfeed_mensagens.npz"
RARE_FILE = Path(__file__).resolve().parent / "assets" / "killfeed_mensagens_raras.npz"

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
# o recurso do tipo com menos de MIN_CAND candidatos (0.17.45): "Friendly Fire turned off until Action Phase" nas
# lives de maio dá 0,55-0,69 no molde geral (FaZe 5/3: nenhum candidato; SSG 5/21 e Tryout 5/7: 17) e virava kill (a
# CONTA-F do FaZe 5/3 Chalet round 7 contava a frase de 4526,5 como kill do Kason, na fase de preparação)
FALLBACK_FLOOR = 0.55
FALLBACK_N = 120
DT = 1.5                # s: a mesma mensagem nasce no feed de todas as telas nesse intervalo
TILE_INIT = 80          # linhas da tela nascidas nos momentos das mensagens olhadas para o grupo semente
RARE_STRONG = 0.80      # mensagem rara: nota (o menor dos recortes da linha) que só a frase dá ... (0,85 até a 0.17.47: a
#                         saída do Hotancold.M80 no SSG 5/21 Labs round 3 dá 0,84 e 0,81 e virava "morte do GMZ"; nas 50
#                         lives de treino, a 2ª maior tela de tudo o que não é a frase dá no máximo 0,76)
RARE_TILES = 2          # ... em tantas telas, nascidas juntas (DT): o momento da mensagem
RARE_GAP = 0.03         # no momento, a linha da tela acima do percentil 99 da tela + isto ...
RARE_FLOOR = 0.60       # ... e pelo menos isto também é a mensagem
WIDTHS = tuple(round(0.88 + 0.06 * i, 2) for i in range(10))    # as larguras da frase, a partir da do molde (as vistas: 0,88 a 1,28)
WIDTHS_KEY = "larguras"
TAG_PX = 8              # as primeiras colunas do molde da saída são o fim da tag ("100T"), que muda de time para time
APART = 0.03            # nas larguras, a saída casa com o molde dela tanto a mais que com o de outra mensagem
PLACE = 24              # px: o mesmo lugar
WIDE_SURE = 0.87        # ... e uma das telas do momento tem que dar pelo menos isto: nas lives de treino (25/12), nas três vezes em
                        # que duas telas passaram de RARE_STRONG sem saída nenhuma (linha de kill no fundo branco, "has found the
                        # bombs" borrado), a melhor deu 0,82, 0,84 e 0,85
WIDE_FLOOR = 0.45       # na largura do molde a frase ainda dá mais que isto (0,55 a 0,93 nas vistas): só essas são medidas nas outras

_molds: dict | None = None
_rare_molds: dict | None = None
_wide_molds: tuple[list, list] | None = None


def molds() -> dict[str, np.ndarray]:
    global _molds
    if _molds is None:
        with np.load(MOLDS_FILE) as z:
            _molds = {k: z[k].astype(np.float32) for k in z.files}
    return _molds


def rare_molds() -> dict[str, np.ndarray]:
    global _rare_molds
    if _rare_molds is None:
        with np.load(RARE_FILE) as z:
            _rare_molds = {k: z[k].astype(np.float32) for k in z.files}
    return _rare_molds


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


def _wide(mold: np.ndarray) -> list[np.ndarray]:
    """O molde em cada uma das ``WIDTHS``."""
    return [cv2.resize(mold, (round(mold.shape[1] * w), mold.shape[0]), interpolation=cv2.INTER_AREA if w < 1 else cv2.INTER_LINEAR)
            for w in WIDTHS]


def _widest(top: np.ndarray, letters: np.ndarray, wide: list[np.ndarray]) -> tuple[float, int, int]:
    """(nota, coluna, largura) do molde que melhor casa, onde há textura de letra (como ``_best``, medida só onde a nota é a maior)."""
    out = (-1.0, 0, 0)
    for n, mold in enumerate(wide):
        r = cv2.matchTemplate(top, mold, cv2.TM_CCOEFF_NORMED)
        for _ in range(4):
            _, note, _, (x, y) = cv2.minMaxLoc(r)
            if note <= out[0]:
                break
            if letters[y:y + mold.shape[0], x:x + mold.shape[1]].std() >= MIN_STD:
                out = (float(note), x, n)
                break
            r[y, max(0, x - 6):x + 7] = -1
    return out


def _left_at(top: np.ndarray, letters: np.ndarray) -> tuple[float, int]:
    """(nota, coluna em que o molde inteiro começaria) de "has left the game" na largura em que casa melhor; -1 se outra mensagem casa
    tão bem quanto ela no mesmo lugar (o nick antes da frase também se parece com um pedaço delas)."""
    global _wide_molds
    if _wide_molds is None:
        _wide_molds = _wide(rare_molds()["left"][:, TAG_PX:]), [m for mold in molds().values() for m in _wide(mold)]
    note, x, n = _widest(top, letters, _wide_molds[0])
    if note < RARE_FLOOR:
        return -1.0, 0
    for mold in _wide_molds[1]:
        here = slice(max(0, x - PLACE), x + PLACE + mold.shape[1])
        if top[:, here].shape[1] >= mold.shape[1] and _widest(top[:, here], letters[:, here], [mold])[0] > note - APART:
            return -1.0, 0
    return note, max(0, x - round(TAG_PX * WIDTHS[n]))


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


def message_lines(crops: dict | None, which: dict | None = None) -> dict | None:
    """As linhas (índices em "linhas" do leituras.json.gz) que são mensagem do jogo, pelos recortes
    do kills_linhas.npz (``killfeed.line_crops``): {"linhas": [...], "tipos": {tipo: info}}. None
    sem recortes. ``which``: se dado, recebe as linhas de cada tipo ({"bombs": {...}, "ff": {...}})."""
    if crops is None or not len(crops.get("recortes", [])):
        return None
    tops, letters, line, tiles, born = _prepare(crops)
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
        else:
            # poucos candidatos: o molde geral não serve para o desenho desta live (as de maio: caixa escura atrás da
            # frase). Os FALLBACK_N de maior nota acima de FALLBACK_FLOOR, fora das linhas que já são outra
            # mensagem, procuram o grupo semente do mesmo jeito
            low = [int(i) for i in order if general[i] >= FALLBACK_FLOOR and line[i] not in found][:FALLBACK_N]
            info["recurso"] = len(low)
            if len(low) >= MIN_GROUP:
                info.update(_learn(low, list(range(len(tops))), loc, letters, ok, mold.shape, scores))
        hits = set(_hits(per_line, scores, info["corte"]))
        own_mold: list[set] = []        # as linhas que só o molde da própria tela achou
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
                own_mold.append(more)
            info["telas"] = per_tile
        info["linhas"] = len(hits) + sum(v["linhas"] for v in info.get("telas", {}).values())
        kinds[name] = info
        found.update(hits)
        if which is not None:
            which[name] = set(hits).union(*own_mold)
    for name, (hits, info) in _rare(tops, letters, line, tiles, born).items():
        kinds[name] = info
        found.update(hits)
        if which is not None:
            which[name] = set(hits)
    return {"linhas": sorted(found), "tipos": kinds}


def _prepare(crops: dict) -> tuple[list, list, list[int], list[int] | None, dict[int, float]]:
    """Dos recortes (``CROP_OBS``): o tophat e as letras de cada um, a linha e a tela de cada um e quando
    cada linha nasceu."""
    from .killfeed import CROP_OBS

    keep = [i for i, k in enumerate(crops["obs"]) if int(k) in CROP_OBS]
    line = [int(crops["linha"][i]) for i in keep]
    tiles = [int(crops["tela"][i]) for i in keep] if crops.get("tela") is not None else None
    born: dict[int, float] = {}
    if crops.get("t") is not None:
        for i in keep:
            j = int(crops["linha"][i])
            born[j] = min(born.get(j, np.inf), float(crops["t"][i]))
    tops = [_tophat(crops["recortes"][i]) for i in keep]
    letters = [_letters(t) for t in tops]
    return tops, letters, line, tiles, born


def _rare(tops: list, letters: list, line: list[int], tiles: list[int] | None,
          born: dict[int, float]) -> dict[str, tuple[set[int], dict]]:
    """As linhas de cada mensagem rara (``rare_molds``; ``RARE_*``): {tipo: (linhas, info)}."""
    out: dict[str, tuple[set[int], dict]] = {}
    if tiles is None or not born or not tops:
        return out
    tile_of = {j: k for j, k in zip(line, tiles)}
    for name, mold in rare_molds().items():
        general, _, _ = _general(tops, letters, mold)
        score: dict[int, float] = {}
        wide: dict[int, float] = {}                 # (a nota na largura em que a frase casa melhor)
        for i, j in enumerate(line):
            score[j] = min(score.get(j, np.inf), float(general[i]))
            if name == "left":
                there = _left_at(tops[i], letters[i])[0] if general[i] >= WIDE_FLOOR and wide.get(j, 1.0) >= RARE_STRONG else -1.0
                wide[j] = min(wide.get(j, np.inf), max(there, float(general[i])))
        strong = [j for j, sc in score.items() if max(sc, wide.get(j, sc)) >= RARE_STRONG]
        moments = []
        for t in sorted({born[j] for j in strong}):
            now = [m for m in strong if abs(born[m] - t) <= DT]
            if (len({tile_of[m] for m in now if score[m] >= RARE_STRONG}) >= RARE_TILES
                    or len({tile_of[m] for m in now}) >= RARE_TILES and max(wide.get(m, -1.0) for m in now) >= WIDE_SURE):
                moments.append(t)
        hits: set[int] = set()
        if moments:
            when = np.array(moments)
            near = {j for j in score if np.abs(when - born[j]).min() <= DT}
            by_tile: dict[int, list[float]] = {}
            for j, sc in score.items():
                if j not in near:           # as linhas comuns da tela (fora dos momentos)
                    by_tile.setdefault(tile_of[j], []).append(sc)
            cut = {k: max(RARE_FLOOR, float(np.percentile(v, 99)) + RARE_GAP) if v else RARE_STRONG
                   for k, v in by_tile.items()}
            hits = {j for j in near if score[j] >= min(RARE_STRONG, cut.get(tile_of[j], RARE_STRONG))
                    or wide.get(j, -1.0) >= RARE_STRONG}
        out[name] = (hits, {"momentos": len(moments), "linhas": len(hits)}
                     | ({"quais": sorted(hits), WIDTHS_KEY: len(WIDTHS)} if name == "left" else {}))
    return out


def rare_lines(crops: dict | None) -> dict | None:
    """Só as mensagens raras (``_rare``), no formato de ``message_lines``. None sem recortes."""
    if crops is None or not len(crops.get("recortes", [])):
        return None
    found: set[int] = set()
    kinds = {}
    for name, (hits, info) in _rare(*_prepare(crops)).items():
        kinds[name] = info
        found.update(hits)
    return {"linhas": sorted(found), "tipos": kinds}


def add_to_readings(data: dict, crops: dict | None) -> dict:
    """Leituras de antes da 0.17.27 (sem "mensagens"), de live em grade, com os recortes do
    kills_linhas.npz: marca as linhas que são mensagem do jogo, como a análise de agora faria (para
    refazer e conferir as lives já rodadas); nas da 0.17.27 à 0.17.32, só as mensagens raras
    (``rare_lines``), que ainda não eram procuradas; e as de antes da 0.17.45 com um tipo de mensagem
    com menos de ``MIN_CAND`` candidatos (sem o recurso, ``FALLBACK_N``) são refeitas. Devolve ``data``."""
    kills = data.get("kills")
    if not (kills and kills.get("linhas") and not kills.get("nota") and "ocr" not in kills and crops is not None):
        return data
    if "mensagens" not in kills or any(v.get("candidatos", MIN_CAND) < MIN_CAND and "recurso" not in v
                                       for v in kills["mensagens"].get("tipos", {}).values()):
        # (de antes da 0.17.45, com um tipo de mensagem sem candidatos bastantes: refeito com o recurso)
        messages = message_lines(crops)
        if messages is not None:
            kills["mensagens"] = messages
    elif not set(rare_molds()) <= set(kills["mensagens"].get("tipos", {})) \
            or WIDTHS_KEY not in kills["mensagens"]["tipos"]["left"]:
        # leituras da 0.17.27 à 0.17.32: as mensagens raras ainda não eram procuradas; as de antes da 0.17.48: sem quais linhas são
        # "X has left the game" (``feedalt.who_left``); e as de antes da 0.17.60: a frase procurada numa largura só
        rare = rare_lines(crops)
        if rare is not None:
            now, before = [(m.get("tipos", {}).get("left") or {}).get("quais") or [] for m in (rare, kills["mensagens"])]
            if now != before:
                kills.pop("saiu", None)             # (quem saiu, ``feedalt.who_left``, é lido de novo com as saídas de agora)
            kills["mensagens"]["linhas"] = sorted(set(kills["mensagens"]["linhas"]) | set(rare["linhas"]))
            kills["mensagens"].setdefault("tipos", {}).update(rare["tipos"])
    return data


def phrase_at(crop: np.ndarray) -> tuple[float, int]:
    """(nota, coluna do recorte em que ela começa) de "has left the game"."""
    top, mold = _tophat(crop), rare_molds()["left"]
    letters = _letters(top)
    note, (x, _) = _best(top, mold, _textured(letters, *mold.shape))
    note, x = max((note, x), _left_at(top, letters))
    return note, int(round((X0 + x) * crop.shape[1] / SHAPE[1]))


def left_crops(kills: dict, crops: dict | None) -> list[tuple[float, list[tuple[int, int]]]]:
    """Os momentos de "X has left the game" da live (``mensagens``, "quais"): [(hora, [(recorte, coluna em que a frase
    começa)])]. O nome de quem saiu está logo à esquerda da frase (``feedalt.who_left`` lê)."""
    which = set(((kills.get("mensagens") or {}).get("tipos") or {}).get("left", {}).get("quais") or [])
    if not which or crops is None or crops.get("t") is None:
        return []
    from .killfeed import CROP_OBS

    born: dict[int, float] = {}
    at: dict[int, list[tuple[int, int]]] = {}
    for i, (j, k) in enumerate(zip(crops["linha"], crops["obs"])):
        j = int(j)
        if j not in which or int(k) not in CROP_OBS:
            continue
        born[j] = min(born.get(j, np.inf), float(crops["t"][i]))
        at.setdefault(j, []).append((i, phrase_at(crops["recortes"][i])[1]))
    out: list[tuple[float, list[tuple[int, int]]]] = []
    tiles: set[int] = set()
    for j in sorted(born, key=born.get):
        tile = int(crops["tela"][at[j][0][0]])
        if out and born[j] - out[-1][0] <= DT and tile not in tiles:
            out[-1][1].extend(at[j])
        else:
            # (duas linhas na mesma tela são duas pessoas saindo, mesmo quase juntas)
            out.append((born[j], list(at[j])))
            tiles = set()
        tiles.add(tile)
    return out


def indices(messages: dict | list | None) -> list[int]:
    """Os índices das linhas que são mensagem do jogo (de ``message_lines`` ou já a lista), para o
    ``messages`` de ``killfeed.decide``."""
    if not messages:
        return []
    return [int(j) for j in (messages["linhas"] if isinstance(messages, dict) else messages)]


def summary(messages: dict | None) -> str:
    if not messages:
        return ""
    names = {"bombs": '"has found the bombs"', "ff": '"Friendly Fire turned off"', "left": '"has left the game"',
             "leader": '"is the new Squad Leader"'}
    parts = [f"{names.get(k, k)}: {v['linhas']}" for k, v in messages["tipos"].items() if v.get("linhas")]
    return (f"{len(messages['linhas'])} linha(s) do feed eram mensagem do jogo e ficaram de fora"
            + (f" ({', '.join(parts)})" if parts else ""))
