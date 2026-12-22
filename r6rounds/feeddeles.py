"""As linhas do kill feed em que um adversário morre sem kill nossa: fogo amigo deles ("Jv92.TLAW [arma] Mela.TLAW"),
queda ou o próprio explosivo ("[ícone] Surf.SR"), nas lives em grade.

O round ganho por eliminação com 4 kills nossas quase sempre tem a 5ª morte assim: das 16 dúvidas "falta 1" das lives de
treino (22/12), 6 eram uma linha dessas e 1 um adversário que saiu do jogo ("X has left the game", ``feedalt.who_left``).
Com a linha achada a conta fecha, e a dúvida vira um aviso com a hora dela (``killfeed.close_counts``).

O nick deles muda de live para live e a rede dos nomes só sabe dizer "outro", que ela também diz do cenário, dos avisos e
das mensagens. O que separa a linha de verdade:

1. o feed é o mesmo para todos: a linha nasce junto (``DT``) na fileira de baixo em ``TILES`` telas ou mais e o desenho
   das letras é o mesmo nelas (``SAME``: a semelhança de cada tela com a que mais parece com ela; vale a 3ª melhor); o
   cenário e o placar aberto são de uma tela só;
2. é uma linha de texto na altura da fileira: as letras param logo abaixo do meio do recorte (``UNDER``). O aviso grande
   "DROPPED THE DEFUSER" e o boneco da escolha de operador, iguais em todas as telas, passam da fileira. E dura o tempo de
   uma linha (``killfeed.REBORN_LIFE``): as certas, 10 ou 11 quadros; o quadro "BOMB SITES" da escolha de operador, 28;
3. nenhum nome nosso: a média da rede entre as telas abaixo de ``OURS`` em todos os nomes, e menos da metade das
   telas com rótulo nos moldes (M80 5/26: "GMZ.100T -> Hotancold.100T", borrada, que a rede não lê);
4. não é mensagem do jogo: as que o ``feedmsg`` já achou saem, e as outras ("Friendly Fire is now active", uma por
   round) se repetem na live com o mesmo desenho (``REPEAT``, na mesma tela, longe no tempo); a linha de uma morte é
   única. Mensagem que aparece uma vez só ("Voice chat may be monitored...") é uma frase: texto corrido mais comprido do
   que um nick (``PHRASE``). Das frases, a que parece "X has left the game" (``LEFT``) vai para quem lê o nome de quem
   saiu (``feedalt.who_left``): o ``feedmsg`` pede a frase nítida em mais telas (ZAKKILLA 7/16 Border round 3)."""
from __future__ import annotations

import cv2
import numpy as np

from . import killfeed as kf
from .feedmsg import OPEN_K, SHAPE

KEY = "deles"           # dentro de "saiu" (``feedalt.LEFT_KEY``): [[hora, telas, semelhança]]
DT = kf.LINE_GAP_S      # s: a mesma linha nas telas
SEEN = 5                # quadros da linha em cada tela
TILES = 3
SAME = 0.50             # as 17 linhas certas do treino dão 0,56 a 0,87
OURS = (0.50, 0.35)     # a rede (média das telas) num nome nosso: como quem matou (o lugar vazio da queda dá até 0,40) e como vítima
REPEAT = 0.62           # a mensagem repetida dá 0,70 a 0,98 com outra dela; a linha única, no máximo 0,50
FAR_S = 20.0            # outra linha com o mesmo desenho a mais que isso é outra vez a mesma mensagem ...
NEAR_S = 8.0            # ... e a até isto é a mesma linha achada de novo
X0 = 110                # o feed é alinhado à direita: a metade esquerda do recorte é cenário
EDGE = 8
ROWS = (3, 16)
GAP_PX = 4              # vão entre duas palavras de uma frase, no máximo
UNDER = 0.5             # as fileiras de pontos logo abaixo das letras (UNDER_ROWS) sobre as das letras (LETTER_ROWS), no máximo
LETTER_ROWS, UNDER_ROWS = (7, 10), (11, 14)
LEFT = 0.70             # o molde de "has left the game" numa frase (as duas certas: 0,76 e 0,78; as outras, até 0,67) ...
LEFT_WIDE = 110         # ... de até tantos px (o "Voice chat may be monitored per our Privacy Policy" tem 130)
PHRASE = 62             # px (na escala da grade de referência) de texto corrido: nenhum nick chega a isto


def _picture(crop: np.ndarray) -> np.ndarray:
    if crop.shape != SHAPE:
        crop = cv2.resize(crop, SHAPE[::-1], interpolation=cv2.INTER_AREA)
    c = crop.astype(np.float32)
    return c - cv2.morphologyEx(c, cv2.MORPH_OPEN, np.ones((OPEN_K, OPEN_K), np.uint8))


def _like(a: np.ndarray, b: np.ndarray) -> float:
    """A semelhança das letras de ``a`` com as de ``b``, com a folga das bordas."""
    t = a[ROWS[0]:ROWS[1], X0 + EDGE:SHAPE[1] - EDGE]
    if t.std() < 4:
        return -1.0
    return float(cv2.matchTemplate(b[:, X0:], t, cv2.TM_CCOEFF_NORMED).max())


def _shared(pics: list[np.ndarray]) -> float:
    """Quanto as telas mostram a mesma linha: a ``TILES``-ésima melhor das semelhanças de cada uma com a mais parecida."""
    best = [max(_like(a, b) for j, b in enumerate(pics) if j != i) for i, a in enumerate(pics)]
    return sorted(best, reverse=True)[TILES - 1]


def _phrase(pic: np.ndarray) -> int:
    """O texto corrido mais comprido (px) da linha: as colunas com letra, juntando os vãos de até ``GAP_PX``."""
    band = pic[ROWS[0]:ROWS[1], X0:]
    cols = np.flatnonzero(band.max(axis=0) >= max(30.0, 0.35 * float(np.percentile(band, 99.5))))
    if not len(cols):
        return 0
    best = start = cols[0]
    longest = 0
    for a, b in zip(cols, cols[1:]):
        if b - a > GAP_PX + 1:
            longest = max(longest, int(best - start) + 1)
            start = b
        best = b
    return max(longest, int(best - start) + 1)


def _phrase_at(crop: np.ndarray, mold: np.ndarray) -> tuple[float, int]:
    """(nota, coluna em que ela começa) da frase ``mold`` (``feedmsg.rare_molds``) no recorte."""
    from .feedmsg import X0 as LEFT_EDGE, _best, _letters, _textured, _tophat

    top = _tophat(crop)
    score, loc = _best(top, mold, _textured(_letters(top), *mold.shape))
    return float(score), int(round((LEFT_EDGE + loc[0]) * crop.shape[1] / SHAPE[1]))


def _under(pic: np.ndarray) -> float:
    rows = np.minimum(pic[:, X0:], 80).mean(axis=1)
    return float(rows[slice(*UNDER_ROWS)].mean() / max(1e-6, rows[slice(*LETTER_ROWS)].mean()))


def find(kills: dict, crops: dict | None, lines: list[kf.Line]) -> tuple[list[list], list[tuple]]:
    """([[hora, telas, semelhança], ...] das linhas de morte só do adversário, os momentos de "X has left the game" que o
    ``feedmsg`` não achou, como ``feedmsg.left_crops``). ``lines``: as linhas com a rede (``feedalt.attach``)."""
    if crops is None or crops.get("linha") is None or not lines:
        return [], []
    from . import feedmsg

    said = set(feedmsg.indices(kills.get("mensagens")))
    owners = kf.you_owners(lines)
    first: dict[int, int] = {}
    for i, (j, k) in enumerate(zip(crops["linha"], crops["obs"])):
        j = int(j)
        if j not in first or int(k) < int(crops["obs"][first[j]]):
            first[j] = i
    groups: list[dict] = []
    for j in sorted((j for j in first if j < len(lines) and lines[j].seen >= SEEN and lines[j].obs
                     and lines[j].obs[0].pos == 0), key=lambda j: (lines[j].birth, lines[j].tile)):
        ln = lines[j]
        g = next((g for g in reversed(groups[-8:]) if ln.birth - g["t"] <= DT and ln.tile not in g["tiles"]), None)
        if g is None:
            g = {"t": ln.birth, "tiles": {}}
            groups.append(g)
        g["tiles"][ln.tile] = j
    kept = []
    for g in groups:
        idx = list(g["tiles"].values())
        if len(idx) < TILES or any(j in said for j in idx) or np.median([lines[j].seen for j in idx]) > kf.REBORN_LIFE:
            continue
        nets = [lines[j].net_all for j in idx if getattr(lines[j], "net_all", None) is not None]
        if nets:
            mean, n = np.mean(nets, axis=0), len(kf.NAMES)
            if mean[:n].max() >= OURS[0] or mean[n:2 * n].max() >= OURS[1]:
                continue
        named = sum(kf.label(lines[j], owners.get(lines[j].tile))[:2] != (None, None) for j in idx)
        if 2 * named >= len(idx):
            continue
        pics = {tile: _picture(crops["recortes"][first[j]]) for tile, j in g["tiles"].items()}
        if np.median([_under(p) for p in pics.values()]) > UNDER:
            continue
        same = _shared(list(pics.values()))
        if same >= SAME:
            kept.append({"t": g["t"], "pics": pics, "same": same, "crops": [first[j] for j in idx]})
    out, gone = [], []
    mold = feedmsg.rare_molds()["left"]
    for g in kept:
        far = near = False
        for h in kept:
            dt = abs(h["t"] - g["t"])
            if h is g or NEAR_S < dt <= FAR_S or (dt <= NEAR_S and h["t"] > g["t"]):
                continue
            both = [t for t in g["pics"] if t in h["pics"]]
            if len(both) >= 2:
                like = float(np.median([_like(g["pics"][t], h["pics"][t]) for t in both]))
            elif dt > FAR_S:
                # (a grade trocou de telas: nenhuma em comum; a de cada tela com a mais parecida da outra vez)
                like = float(np.median([max(_like(p, q) for q in h["pics"].values()) for p in g["pics"].values()]))
            else:
                continue
            if like >= REPEAT:
                far, near = far or dt > FAR_S, near or dt <= NEAR_S
        if far or near:
            continue
        wide = float(np.median([_phrase(p) for p in g["pics"].values()]))
        if wide <= PHRASE:
            out.append([round(g["t"], 2), len(g["pics"]), round(g["same"], 2)])
        elif wide <= LEFT_WIDE:
            at = [(i, *_phrase_at(crops["recortes"][i], mold)) for i in g["crops"]]
            if np.median([score for _, score, _ in at]) >= LEFT:
                gone.append((g["t"], [(i, x) for i, _, x in at]))
    return out, gone
