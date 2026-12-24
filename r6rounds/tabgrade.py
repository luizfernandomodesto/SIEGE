"""TAB na grade: os 5 nicks do adversário, lidos do placar que cada jogador abre na tela dele.

O ``tabkd`` lê o TAB só em tela cheia. Na grade cada tela tem uns 626x352 px e o nick fica com 4 px
de altura; num quadro só o OCR erra letra, mas o mesmo nick aparece dezenas de vezes na partida.

1. Captura (``GridTabWatcher``, nos quadros que a passada do kill feed já lê). O TAB é o desenho da
   tela cheia encolhido e preso no CENTRO da tela, então um número só (``k``, o tamanho do HUD do
   jogador) diz onde está cada linha. ``quick`` (~0,2 ms) procura as linhas das 10 caixas de nick numa
   faixa sem texto; ``locate`` confere com o molde do desenho (``assets/tab_grade.npz``) e acerta
   ``k`` e a posição. Os quadros da mesma abertura são somados, e fica a média do pedaço dos nicks e dos números
   (eliminações e mortes, só guardados).
2. Os recortes vão para o ``tab_grade.npz`` e o lugar de cada um para as leituras (``to_dict``, ``arrays``; ``load``
   lê de volta), e os nicks saem deles, sem o vídeo (``tabnomes``).

Nada daqui muda kill, morte, W/L ou objetivo, e um erro só desliga esta leitura.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

TEMPLATE_FILE = Path(__file__).resolve().parent / "assets" / "tab_grade.npz"

# --- Geometria, em px da tela de 1080 linhas a partir do CENTRO dela (medida nos TABs de tela única
# CAG 12/4 e DZ 12/10; nas telas da grade o mesmo desenho, vezes ``s`` = altura / 1080 * k)
PITCH = 37.0
OURS_Y, THEIRS_Y = -142.0, 63.0             # centro da 1ª linha de cada bloco
ROWS = 5
ROWS_Y = tuple(OURS_Y + PITCH * i for i in range(ROWS)) + tuple(THEIRS_Y + PITCH * i for i in range(ROWS))
EDGES = (-16.3, 17.7)                       # as duas linhas da caixa do nick, a partir do centro da linha
NICK_X = (-324.0, -90.0)                    # o nick, depois do logo (a caixa acaba em -29)
KILLS_X, DEATHS_X = 245.0, 306.0            # centro das colunas de eliminações e mortes
NUMBERS_X = (218.0, 333.0)
CROP_X = (-362.0, -90.0)                    # o que é guardado: do logo ao fim do nick
CROP_Y = (OURS_Y - 19.0, THEIRS_Y + 4 * PITCH + 19.0)
K_RANGE = (0.80, 1.20)                      # tamanho do HUD (medido: 0,886 a 1,075)

# --- Triagem e conferência
QUIET_X = (-140.0, -35.0)                   # dentro da caixa, depois do nick: só as linhas das caixas
MIN_TILE_H = 200
QUICK_MIN = 0.45
MATCH_MIN = 0.30                            # TAB de verdade: 0,39 a 0,58; outra tela, até 0,22
SLACK = 5                                   # px que o centro da tela pode estar fora do lugar
# A caixa-preta (``from_box``) só tem o lado esquerdo das telas vermelhas: até o fim do nick, sem os números
BOX_QUIET, BOX_QUICK_MIN, BOX_RIGHT = (-140.0, -100.0), 0.40, -100.0
OFF_PRICE = 0.06                            # por px que o centro do TAB fica fora do centro da tela, nesse caso
# --- O que é guardado
STORE_S = 0.50                              # escala máxima do recorte guardado (tela grande é encolhida)
GAP_S = 1.6                                 # quadros mais longe que isso: outra abertura
SAME_ROWS = 0.70                            # semelhança de cada linha com a média para ser a mesma abertura
MAX_FRAMES = 40                             # quadros por média
MAX_PIXELS = 6_000_000                      # de recortes por vídeo (~1 byte cada, antes de comprimir)


@dataclass
class Spot:
    """Onde o TAB está numa tela: escala ``s`` (px da tela por px de 1080) e centro (x, y)."""
    s: float
    cx: float
    cy: float
    score: float = 0.0

    def x(self, v: float) -> float:
        return self.cx + v * self.s

    def y(self, v: float) -> float:
        return self.cy + v * self.s


_banks: dict[int, tuple] = {}
_template: tuple | None = None


def _bank(h: int) -> tuple:
    """Os perfis de linhas de caixa para uma tela de altura ``h``: (y0, y1, janela, matriz, (k, dy) de cada)."""
    got = _banks.get(h)
    if got is not None:
        return got
    s0, up = h / 1080.0, 8
    top, bottom = CROP_Y[0] * K_RANGE[1] * s0 - 4, CROP_Y[1] * K_RANGE[1] * s0 + 5
    y0, y1 = max(0, int(h / 2 + top)), min(h, int(h / 2 + bottom))
    n = y1 - y0
    profiles, index = [], []
    span = SLACK * max(1.0, s0 / 0.33) * 0.6
    for k in np.arange(K_RANGE[0], K_RANGE[1] + 1e-6, 0.01):
        for dy in np.arange(-span, span + 1e-6, 0.5 * max(1.0, s0 / 0.33)):
            v = np.zeros(n * up, np.float32)
            for c in ROWS_Y:
                for e in EDGES:
                    mid, half = (h / 2 + dy + (c + e) * s0 * k - y0) * up, s0 * k * up
                    a, b = int(round(mid - half)), int(round(mid + half))
                    if b >= 0 and a < len(v):
                        v[max(0, a):b + 1] = 1
            v = cv2.GaussianBlur(v.reshape(1, -1), (0, 0), 0.5 * up).reshape(n, up).mean(axis=1)
            profiles.append(v)
            index.append((float(k), float(dy)))
    m = max(3, int(round(PITCH * s0)) | 1)
    q = np.stack([_detrend(p, m) for p in profiles])
    q /= np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-6)
    _banks[h] = (y0, y1, m, q.astype(np.float32), index)
    return _banks[h]


def _detrend(p: np.ndarray, m: int) -> np.ndarray:
    q = p - cv2.blur(p.reshape(-1, 1).astype(np.float32), (1, m), borderType=cv2.BORDER_REPLICATE).reshape(-1)
    return q - q.mean()


def quick(tile: np.ndarray, quiet: tuple = QUIET_X) -> tuple[float, float, float]:
    """(nota, k, dy) das linhas das 10 caixas de nick numa faixa estreita, sem texto, no meio da tela."""
    h, w = tile.shape[:2]
    s0 = h / 1080.0
    y0, y1, m, q, index = _bank(h)
    x0, x1 = int(w / 2 + quiet[0] * s0), int(w / 2 + quiet[1] * s0)
    strip = tile[y0:y1, x0:x1]
    strip = cv2.min(cv2.min(strip[:, :, 0], strip[:, :, 1]), strip[:, :, 2])
    p = _detrend(cv2.reduce(strip, 1, cv2.REDUCE_AVG, dtype=cv2.CV_32F).reshape(-1), m)
    limit = 3 * float(p.std())
    p = np.clip(p, -limit, limit)
    norm = max(float(np.linalg.norm(p)), 1.5 * len(p) ** 0.5)      # (tela lisa não vale)
    r = q @ (p / norm)
    i = int(r.argmax())
    return float(r[i]), index[i][0], index[i][1]


def template() -> tuple:
    """(desenho fixo do TAB em meia escala, x e y do canto dele a partir do centro, px de 1080 por px)."""
    global _template
    if _template is None:
        with np.load(TEMPLATE_FILE) as z:
            _template = (z["desenho"].astype(np.float32), float(z["x"]), float(z["y"]), float(z["passo"]))
    return _template


def _ink(bgr: np.ndarray, s: float) -> np.ndarray:
    """O texto e as linhas claras: a brancura (o menor canal) acima da vizinhança."""
    m = cv2.min(cv2.min(bgr[:, :, 0], bgr[:, :, 1]), bgr[:, :, 2]).astype(np.float32)
    return np.clip(m - cv2.GaussianBlur(m, (0, 0), max(0.8, 6 * s)), 0, 90)


def _render(img: np.ndarray, step: float, s: float, fx: float, fy: float, size: tuple[int, int]) -> np.ndarray:
    """O desenho na escala ``s``, com o canto em (fx, fy) (fração de px) num quadro ``size`` (w, h)."""
    r = s * step
    if r < 1:
        img = cv2.GaussianBlur(img, (0, 0), 0.45 / r)
    m = np.float32([[r, 0, fx + 0.5 * r - 0.5], [0, r, fy + 0.5 * r - 0.5]])
    return cv2.warpAffine(img, m, size, flags=cv2.INTER_LINEAR)


def locate(tile: np.ndarray, k: float, right: float | None = None) -> Spot | None:
    """O lugar exato do TAB (``Spot``), a partir do ``quick``; None se o desenho não está lá. ``right``: até onde
    (px de 1080, do centro) a imagem existe, se ela é só o lado esquerdo da tela."""
    h, w = tile.shape[:2]
    img, tx, ty, step = template()
    if right is not None:
        img = img[:, :max(8, int((right - tx) / step))]
    s0 = h / 1080.0
    slack = int(round(SLACK * max(1.0, s0 / 0.33)))
    kmax = k + 0.03
    x0, x1 = int(w / 2 + tx * s0 * kmax) - slack - 2, int(w / 2 + (tx + img.shape[1] * step) * s0 * kmax) + slack + 2
    y0, y1 = int(h / 2 + ty * s0 * kmax) - slack - 2, int(h / 2 + (ty + img.shape[0] * step) * s0 * kmax) + slack + 2
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
    ink = _ink(tile[y0:y1, x0:x1], s0)

    def at(kk: float) -> tuple[float, Spot] | None:
        s = s0 * kk
        size = (int(np.ceil(img.shape[1] * step * s)), int(np.ceil(img.shape[0] * step * s)))
        ox, oy = w / 2 + tx * s - x0, h / 2 + ty * s - y0        # canto esperado
        lx, ly = max(0, int(ox) - slack), max(0, int(oy) - slack)
        area = ink[ly:int(oy) + slack + size[1] + 1, lx:int(ox) + slack + size[0] + 1]
        if area.shape[0] <= size[1] or area.shape[1] <= size[0]:
            return None
        t = _render(img, step, s, 0.0, 0.0, size)
        if float(area.std()) < 1.0:
            return None
        r = cv2.matchTemplate(area, t, cv2.TM_CCOEFF_NORMED)
        _, v, _, (px, py) = cv2.minMaxLoc(r)
        if not np.isfinite(v) or v > 0.995:
            return None
        fx, fy = _peak(r, px, py)
        spot = Spot(s, lx + fx + x0 - tx * s, ly + fy + y0 - ty * s, float(v))
        if right is not None:                       # só o lado esquerdo não separa um HUD maior de um TAB mais à direita
            v -= OFF_PRICE * max(0.0, abs(spot.cx - w / 2) / max(1.0, s0 / 0.33) - 0.7)
        return float(v), spot

    best = None
    for spread in ((-0.02, -0.01, 0.0, 0.01, 0.02), (-0.006, -0.003, 0.003, 0.006)):
        mid = k if best is None else best[1].s / s0
        for d in spread:
            got = at(mid + d)
            if got is not None and (best is None or got[0] > best[0]):
                best = got
        if best is None or best[0] < MATCH_MIN:
            return None
    return best[1]


def _peak(r: np.ndarray, px: int, py: int) -> tuple[float, float]:
    """O pico da correlação com fração de px (parábola nos vizinhos)."""
    def sub(a, b, c):
        den = a - 2 * b + c
        return 0.0 if abs(den) < 1e-9 else float(np.clip(0.5 * (a - c) / den, -0.5, 0.5))

    fx = sub(r[py, px - 1], r[py, px], r[py, px + 1]) if 0 < px < r.shape[1] - 1 else 0.0
    fy = sub(r[py - 1, px], r[py, px], r[py + 1, px]) if 0 < py < r.shape[0] - 1 else 0.0
    return px + fx, py + fy


# --- Recortes -----------------------------------------------------------------------------------

def _gray(bgr: np.ndarray) -> np.ndarray:
    """A brancura: o menor canal (o fundo vermelho da linha marcada e o azul/laranja somem)."""
    return cv2.min(cv2.min(bgr[:, :, 0], bgr[:, :, 1]), bgr[:, :, 2])


@dataclass
class Crop:
    """O pedaço dos nicks (e o dos números, ao lado) de uma abertura do TAB: a média dos quadros."""
    t: float
    tile: int
    spot: Spot              # no recorte guardado: escala e centro do TAB em px dele
    nicks: np.ndarray       # float32
    numbers: np.ndarray
    nx: float               # px do recorte dos nicks até o dos números (para o centro do segundo)
    n: int = 1
    last: float = 0.0
    k: float = 0.0
    source: Spot | None = None      # na tela, antes de recortar e encolher


def cut(tile: np.ndarray, spot: Spot) -> tuple[np.ndarray, np.ndarray, Spot, float]:
    """(nicks, números, lugar no recorte, x do recorte dos números) de um TAB achado."""
    h, w = tile.shape[:2]
    x0, x1 = max(0, int(spot.x(CROP_X[0]))), min(w, int(np.ceil(spot.x(CROP_X[1]))))
    y0, y1 = max(0, int(spot.y(CROP_Y[0]))), min(h, int(np.ceil(spot.y(CROP_Y[1]))))
    u0, u1 = max(0, int(spot.x(NUMBERS_X[0]))), min(w, int(np.ceil(spot.x(NUMBERS_X[1]))))
    nicks, numbers = _gray(tile[y0:y1, x0:x1]), _gray(tile[y0:y1, u0:u1])
    s, cx, cy, nx = spot.s, spot.cx - x0, spot.cy - y0, float(u0 - x0)
    if s > STORE_S:
        r = STORE_S / s
        size = lambda a: (max(1, int(round(a.shape[1] * r))), max(1, int(round(a.shape[0] * r))))   # noqa: E731
        nicks, numbers = (cv2.resize(a, size(a), interpolation=cv2.INTER_AREA) for a in (nicks, numbers))
        s, cx, cy, nx = s * r, (cx + 0.5) * r - 0.5, (cy + 0.5) * r - 0.5, nx * r
    return nicks.astype(np.float32), numbers.astype(np.float32), Spot(s, cx, cy, spot.score), nx


def _row_band(a: np.ndarray, spot: Spot, i: int, half: float = 13.0) -> np.ndarray:
    y = spot.y(ROWS_Y[i])
    x0, x1 = max(0, int(spot.x(NICK_X[0]))), int(spot.x(-120.0))
    return a[max(0, int(round(y - half * spot.s))):int(round(y + half * spot.s)) + 1, x0:x1]


def _ncc(a: np.ndarray, b: np.ndarray) -> float:
    a, b = a - a.mean(), b - b.mean()
    den = float(np.sqrt((a * a).sum() * (b * b).sum()))
    return float((a * b).sum() / den) if den > 1e-6 else 0.0


def same_rows(a: np.ndarray, b: np.ndarray, spot: Spot) -> float:
    """A menor semelhança entre as 5 linhas do adversário de dois recortes da mesma tela."""
    return min(_ncc(_row_band(a, spot, i), _row_band(b, spot, i)) for i in range(ROWS, 2 * ROWS))


class GridTabWatcher:
    """Olha cada tela de cada quadro da passada do kill feed (``look``) e guarda a média de cada
    abertura do TAB (``crops``). Um erro aqui nunca derruba a leitura (``errors``). ``half``: a tela só tem o lado
    esquerdo (``from_box``)."""

    def __init__(self, half: bool = False):
        self.quiet, self.least, self.right = (BOX_QUIET, BOX_QUICK_MIN, BOX_RIGHT) if half else (QUIET_X, QUICK_MIN, None)
        self.crops: list[Crop] = []
        self.open: dict[int, Crop] = {}         # a última abertura de cada tela
        self.frames = self.passed = self.found = self.errors = 0
        self.error = ""
        self.seconds = 0.0
        self.pixels = 0

    def look(self, t: float, tile: np.ndarray, index: int = 0) -> Crop | None:
        """A abertura do TAB a que este quadro pertence, ou None se ele não está aberto."""
        if tile.shape[0] < MIN_TILE_H or tile.shape[1] < 1.5 * tile.shape[0]:
            return None
        t0 = time.perf_counter()
        try:
            self.frames += 1
            return self._look(float(t), tile, int(index))
        except Exception as exc:        # noqa: BLE001 (é só o nome do adversário: o kill feed segue)
            self.errors += 1
            self.error = f"{type(exc).__name__}: {exc}"
            return None
        finally:
            self.seconds += time.perf_counter() - t0

    def _look(self, t: float, tile: np.ndarray, index: int) -> Crop | None:
        note, k, _ = quick(tile, self.quiet)
        if note < self.least:
            return None
        self.passed += 1
        spot = locate(tile, k, self.right)
        if spot is None:
            return None
        self.found += 1
        last = self.open.get(index)
        if last is not None and t - last.last <= GAP_S and last.n < MAX_FRAMES:
            near = last.source
            if abs(near.s - spot.s) * 1080 < 12 and abs(near.cx - spot.cx) < 1 and abs(near.cy - spot.cy) < 1:
                # o mesmo lugar da abertura: o recorte cai nos mesmos pixels
                nicks, numbers, _, _ = cut(tile, near)
                if nicks.shape == last.nicks.shape and same_rows(nicks, last.nicks, last.spot) >= SAME_ROWS:
                    last.nicks += (nicks - last.nicks) / (last.n + 1)
                    last.numbers += (numbers - last.numbers) / (last.n + 1)
                    last.n, last.last = last.n + 1, t
                    return last
        nicks, numbers, place, nx = cut(tile, spot)
        crop = Crop(t, index, place, nicks, numbers, nx, 1, t, spot.s * 1080.0 / tile.shape[0], spot)
        self.open[index] = crop
        if self.pixels + nicks.size + numbers.size <= MAX_PIXELS:
            self.pixels += nicks.size + numbers.size
            self.crops.append(crop)
        return crop

    def to_dict(self) -> dict:
        """O que vai para as leituras: uma linha por abertura, na ordem dos recortes de ``arrays`` (``ROW``)."""
        rows = [[round(c.t, 2), round(c.last, 2), c.tile, c.n, round(c.k, 4), round(c.nx, 1),
                 *(round(float(v), 4) for v in (c.source.s, c.source.cx, c.source.cy, c.source.score)),
                 *(round(float(v), 4) for v in (c.spot.s, c.spot.cx, c.spot.cy))] for c in self.crops]
        out = {"formato": 1, "quadros": self.frames, "triagem": self.passed, "achados": self.found,
               "tempo": round(self.seconds, 1), "aberturas": rows}
        if self.errors:
            out["erros"], out["erro"] = self.errors, self.error
        return out

    def arrays(self) -> dict | None:
        """Os recortes de cada abertura (nicks e números), um atrás do outro, com o tamanho de cada um."""
        if not self.crops:
            return None
        flat = lambda ims: np.concatenate([np.clip(np.rint(a), 0, 255).astype(np.uint8).ravel() for a in ims])  # noqa: E731
        return {"nicks": flat([c.nicks for c in self.crops]), "numeros": flat([c.numbers for c in self.crops]),
                "tamanhos": np.array([[*c.nicks.shape, *c.numbers.shape] for c in self.crops], np.int32)}


def load(data: dict, arrays: dict) -> list[Crop]:
    """As aberturas gravadas (``GridTabWatcher.to_dict`` e ``arrays``), para ler os nicks de novo sem o vídeo."""
    out, a, b = [], 0, 0
    for row, (h, w, g, v) in zip(data["aberturas"], np.asarray(arrays["tamanhos"]).tolist()):
        t, last, tile, n, k, nx, s, cx, cy, score, rs, rx, ry = row
        nicks = np.asarray(arrays["nicks"][a:a + h * w]).reshape(h, w).astype(np.float32)
        numbers = np.asarray(arrays["numeros"][b:b + g * v]).reshape(g, v).astype(np.float32)
        a, b = a + h * w, b + g * v
        out.append(Crop(float(t), int(tile), Spot(rs, rx, ry, score), nicks, numbers, nx, int(n), float(last), k,
                        Spot(s, cx, cy, score)))
    return out


def from_box(box) -> GridTabWatcher:
    """Os TABs de uma live já rodada, da caixa-preta dela (``caixapreta.load``): o lado esquerdo das telas vermelhas
    (o card da morte) está lá em resolução cheia, e quem morre costuma abrir o TAB. O recorte dos números sai preto."""
    from .caixapreta import CARD

    watcher = GridTabWatcher(half=True)
    info = box.videos.get("feed")
    if not info or not any(info.get("cards") or ()):
        return watcher
    for i, t, image in box.frames("feed"):
        if not info["cards"][i]:
            continue
        rects = {r[0]: r[1:5] for r in box.tiles(i)}
        for tile, part in box.cards(i, image).items():
            if tile not in rects:
                continue
            _, _, w, h = rects[tile]
            x0, x1, y0, y1 = (int(round(v)) for v in (CARD[0] * w, CARD[1] * w, CARD[2] * h, CARD[3] * h))
            if abs(part.shape[1] - (x1 - x0)) > 3 or abs(part.shape[0] - (y1 - y0)) > 3:      # (gravada encolhida)
                part = cv2.resize(part, (x1 - x0, y1 - y0))
            whole = np.zeros((h, w, 3), np.uint8)
            part = part[:h - y0, :w - x0]
            whole[y0:y0 + part.shape[0], x0:x0 + part.shape[1]] = part
            watcher.look(t, whole, tile)
    return watcher
