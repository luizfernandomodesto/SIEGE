"""Operadores banidos de cada mapa, pelos ícones do HUD na escolha de operadores.

Na escolha de operador (começo de cada round), embaixo do placar, o HUD mostra
os bans do lado que está sendo jogado::

    [nosso 1][nosso 2]   . . . . . .   [nosso 3]
    [deles 1][deles 2]   . . . . . .   [deles 3]

O bloco 2x2 tem os bans do round 1 (ou do 7, depois da troca de lado: 2 de cada
time, na ordem em que foram feitos) e a coluna da direita o ban do round 4 (ou
do 10). A fileira de cima é sempre o nosso time, a de baixo o adversário. Quem
defende bane atacantes: a fileira de cima é toda de um lado (ataque ou defesa) e
a de baixo toda do outro, e na troca de lado os dois se invertem. Quem não bane
ninguém aparece como uma torre (defesa) ou espadas (ataque): "-" na planilha.

Os ícones são pequenos (8 px numa grade de 5 telas em 720p). Cada tela é lida
em vários quadros e em várias escolhas de operador, e o resultado é a votação.
Telas maiores que a de referência (lives em 1080p) são reduzidas para a largura
dela antes de procurar o HUD: os ícones ficam do mesmo tamanho das lives em
720p, em que tudo foi medido. O bloco de bans aparece em dois tamanhos (``LAYOUTS``:
o das lives de novembro e um maior, com as colunas mais afastadas, o das lives de
junho); cada tela é lida nos dois e vale o que tiver a melhor nota.
Só entram telas com o HUD no tamanho normal: quem diminui a área do HUD nas
configurações do jogo fica com ícones ainda menores e fora de proporção, que
não dá para ler direito numa tela da grade. Numa live de uma tela só (o jogo na
tela toda, ícones grandes), a área reduzida (``HUD_AREAS``) é recortada e esticada
de volta, e o HUD fica do tamanho normal.

Quando a tela de revelação do ban aparece (o nome do operador em letras
grandes, ``reveal.py``), ela manda: na vaga, o nome revelado ganha de qualquer
quantidade de leituras dos ícones (no TL 11/1, Kafe, o PULSE revelado 11 vezes
perdia para 146 leituras erradas de ROOK no HUD). Os ícones só põem na ordem os
2 nomes revelados dos rounds 1 e 7, em que cada leitura da revelação vale
``REVEAL_WEIGHT`` leituras do HUD.

Com a sala recriada no meio do mapa, os bans podem voltar em outra ordem. Com os mesmos
operadores vale a ordem da sala inicial; com outros, a sala nova (``_first_order``).
A sala também pode ser refeita sem aparecer no vídeo: se os ícones mostram os 2 bans do
round 1 (ou do 7) trocados em relação à tela de revelação, vale a ordem da revelação, que
é a dos bans sendo feitos (``_reveal_order``).

Esta passada vem depois da montagem dos rounds e não muda nada nela.
"""

from __future__ import annotations

import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import cached_property
from itertools import permutations
from pathlib import Path
from statistics import median

import cv2
import numpy as np

from .reveal import MIN_READS as REVEAL_MIN_READS
from .reveal import REVEAL_WEIGHT

ASSETS = Path(__file__).resolve().parent / "assets"
ICONS_DIR = ASSETS / "operadores"
# Referências do HUD (placar + bloco de bans, na escolha de operador): a de
# novembro (LOS 11/01) e a de junho (média de 59 telas do C9 6/29, M80 6/30 e
# SR 6/30), em que o bloco de bans é maior e o placar de novembro só dava 0,5-0,6.
HUD_FILES = (ASSETS / "hud_bans.png", ASSETS / "hud_bans_junho.png")
# As outras referências são procuradas até tantos pixels da posição achada pela primeira.
OTHER_REF_TOL = 2

NO_BAN = "-"
UNKNOWN = "?"
ATK, DEF = "atk", "def"

# Referência do HUD (barra do placar + bloco de bans), tirada de uma tela de
# REF_W pixels de largura. Vagas: canto superior esquerdo de cada ícone, em
# pixels da referência; REF_ICON é o lado do ícone.
REF_W = 416
REF_CELLS = {(0, 0): (61.0, 29.0), (0, 1): (73.4, 29.0), (0, 2): (99.3, 29.0),
             (1, 0): (61.0, 41.5), (1, 1): (73.4, 41.5), (1, 2): (99.3, 41.5)}
CELLS = sorted(REF_CELLS)            # (fileira, coluna), fileira 0 = nosso time
REF_ICON = 7.67
# Telas mais largas que isso são reduzidas para REF_W pixels de largura antes de
# tudo (as de 416-418 px das lives em 720p ficam como estão).
SHRINK_ABOVE = 1.1 * REF_W
# Área do HUD (largura, altura, em fração da tela), centrada: a primeira é a normal
# (o HUD na tela toda). Com a área do HUD reduzida nas configurações do jogo, o HUD
# encolhe junto com ela, cada direção na sua proporção: nas lives de uma tela só de
# dezembro sem o Discord em volta (C9 12/5, CAG 12/4, DZ 12/7 e 12/10, JJ 12/9 e 12/11,
# M80 12/10), em ~90% da largura e 75% da altura (placar 140 px mais para baixo, ícones
# mais largos que altos). Na tela toda a referência dava só 0,50-0,59 e nenhuma
# leitura; recortada essa área e esticada de volta para o tamanho da tela, o HUD fica
# do tamanho normal (escala 1,00, como o da 5F 12/3 pelo Discord). A largura do recorte
# é a que dá a melhor nota média de leitura nas 142 fotos das 7 lives (sem gabarito):
# 0,915 (nota 0,819, 95 lidas) contra 0,90 (nota 0,765, 84 lidas).
HUD_AREAS = ((1.0, 1.0), (0.915, 0.75))
# A outra área só é procurada numa tela que ocupa quase o quadro inteiro (uma tela
# só: em 1080p ela já tem os ícones grandes), quando a área atual não deu leitura.
SINGLE_SCREEN_W = 0.9


@dataclass(frozen=True)
class Layout:
    """Onde ficam as 6 vagas de bans em relação ao placar: canto superior esquerdo
    de cada ícone (em pixels da referência) e o lado do ícone."""

    name: str
    cells: dict
    icon: float


def _layout(name: str, x: float, col2: float, col3: float, top: float, bottom: float, icon: float) -> Layout:
    cols = (x, x + col2, x + col3)
    return Layout(name, {(row, col): (cols[col], y) for row, y in enumerate((top, bottom)) for col in range(3)}, icon)


# Os dois tamanhos do bloco de bans. Medidos nas fotos das escolhas de operador:
# "novembro" na LOS 11/01 (720p) e no Falcons 11/05 (1080p); "junho" no C9 6/29,
# M80 6/30 e SR 6/30 (1080p), com os ícones maiores e as colunas mais afastadas.
LAYOUTS = (Layout("novembro", REF_CELLS, REF_ICON),
           _layout("junho", 62.5, 14.6, 43.4, 27.2, 42.0, 8.5))
# Altura do ícone na área reduzida do HUD (tela única, ``HUD_AREAS[1]``): além do quadrado (lado
# ``Hud.icon_size``), cada vaga também é comparada com o ícone estes pixels mais alto, e vale a
# melhor nota de cada molde (como já vale a melhor das 9 posições). O ícone mais alto só é
# procurado nas linhas que o quadrado já usa (``read_cells``): os mesmos pixels, que o recorte
# gravado (bans_icones.npz) de qualquer versão tem. A nota do bloco, que decide se a tela é a
# escolha de operador e qual tamanho do bloco vale, continua sendo a do quadrado (0.17.33). A
# melhor nota de cada vaga entra também no filtro de qualidade dos votos e na evidência de lado;
# nas 12 lives de tela única com a área reduzida nenhum lado mudou.
# Na área reduzida o HUD encolhe mais na altura (75%) que na largura (~91%), e o recorte esticado
# de volta não volta sempre na mesma proporção (o jogador escolhe a área): o ícone de 7,7 a 9 px
# perde até meio pixel de altura. SR 16/12 STATS, Kafe, "Deles ATK 2" (sem tela de revelação no
# vídeo): o emblema do BB dava 0,58 no quadrado 8x8 e perdia para os moldes borrados do THE e do
# BLI (0,69: THE em 34 de 41 leituras); em 8x9 dá 0,80. Nas leituras gravadas das 12 lives de
# tela única com a área reduzida, só essa vaga mudou (de errada para certa). Na área normal (a
# grade) fica só o quadrado: lá o ícone mais alto trocava vagas certas (SSG 5/21 Border, Nosso
# ATK 1 e 2, YIN/GLA).
ICON_TALLER = (1,)
# Procura do HUD: metade de cima da tela, centrado na horizontal, nestas escalas
# (em relação ao tamanho normal para a largura da tela).
SEARCH_TOP = 0.5
SCALES = np.arange(0.86, 1.145, 0.02)
FULL_SCALE = 0.9
CENTER_TOL = 0.02
# Nota mínima do HUD (correlação das bordas com a referência), por referência.
# Novembro: na escolha de operador fica entre 0,6 e 1; no resto do round, com o
# bloco de bans vazio, até ~0,59. Junho: com nota de 0,60 a 0,65 só 61% das vagas
# eram lidas certo nas fotos (telas meio apagadas, em transição); de 0,65 para
# cima, 88-92%.
HUD_MINS = (0.6, 0.65)
HUD_MIN = HUD_MINS[0]
# Nota mínima das 4 vagas do bloco 2x2 com a regra dos lados (média da melhor
# correlação de cada vaga). Escolha de operador: 0,73-0,81; fase de ação: até ~0,65.
QUALITY_MIN = 0.7
# Telas mais estreitas que isso têm ícones de menos de ~6 px.
MIN_TILE_W = 320
# Procura completa do HUD numa tela no máximo a cada tantos segundos de vídeo.
FIND_EVERY_S = 2.0
# Escolha de operador do round N: entre tanto depois do banner do round N-1
# (fim do round, placar, fase de ban nos rounds 4, 7 e 10)...
WINDOW_FROM_S = 10.0
WINDOW_TO_S = 75.0
# ... e, na sala recriada no meio do mapa (``_new_games``), a do round em que ela entrou: vem depois do
# lobby, da carga e do placar posto à mão, longe do banner anterior, e antes do banner do próprio
# round, que acaba no máximo ~5 min depois dela (45 s de preparação, 3 min de ação e a bomba) e no
# mínimo os 45 s da preparação. Sem ela, o jogo novo que entra no último round do tempo (o 6 ou o 12)
# não tinha escolha de operador nenhuma lida (WC 5/22, Clubhouse: os bans mudam de ordem no round 6).
NEW_GAME_FROM_S = 330.0
NEW_GAME_TO_S = 50.0
# Quantas leituras (quadro x tela) concordando bastam para uma vaga; com todas
# as vagas de um tempo assim, as outras escolhas de operador dele não são lidas.
SETTLED_VOTES = 8
SETTLED_SHARE = 0.75
# Um ban só sai com pelo menos tantas leituras (quadro x tela) em que ele foi o
# melhor; com menos, fica "?". Os ícones parecidos se confundem numa leitura só
# (YIN/ZOF, MIR/LES, AZA/ROO): na LOS 11/01 cada ban teve 16 a 29 leituras, e no
# Falcons 11/05 uma leitura solta errou 4 de 6.
MIN_VOTES = 3
# (0.17.74) A vaga que pode ser de um operador que o programa não conhece: a tela de revelação não confirma o nome, e o ícone casa mal
# (a média das leituras) ou quase empata com o 2º. Só avisa (``MapBans.strange``): o ban continua o mesmo. Em 720p e na tela única
# todos os ícones casam pior, e o aviso sairia à toa: ele só vale no mapa em que a nota do meio das vagas chega a ``STRANGE_MAP``.
STRANGE_NOTE, STRANGE_GAP, STRANGE_MAP = 0.80, 0.03, 0.87
# Escolhas de operador seguidas sem nenhuma tela com o HUD legível: o tempo é
# abandonado (o HUD desta live não dá para ler; não vale decodificar as outras).
EMPTY_STOP = 3
TOP = 3                               # leituras guardadas por vaga e por lado
# Vantagem, na comparação das siglas de uma vaga, do operador sem molde real que ganharia só pelos
# emblemas (``Icons.ranked``). O molde real bate mais que o emblema até num ícone que não é o dele, e
# quem não tem um (os 27 operadores que ninguém baniu nas lives de treino: ASH, BUC, JAG, ROO...) perdia
# para o vizinho que tem. Medido nas 70 lives de treino com os moldes tirados só das outras: sem os moldes
# reais do próprio operador, 288 das 2.274 vagas saíam erradas onde os emblemas sozinhos acertavam; com
# a vantagem, 15. Com os moldes de todos, as leituras certas ficam em 98,4%.
NO_REAL_BONUS = 0.07
# Fotos (pasta bans dos resultados) das primeiras SHOTS_PER_HALF escolhas de
# operador lidas em cada tempo: o quadro em que o HUD ficou mais parecido com o
# de referência e um quadro fixo, PHOTO_AT_S depois do começo da janela. Com
# elas dá para ver o que o programa viu quando os bans de uma live falham.
SHOTS_PER_HALF = 2
PHOTO_AT_S = 15.0

# Ordem de leitura das escolhas de operador de cada tempo: as que mostram os 3
# bans primeiro (rounds 4-6 / 10-12).
PRIORITY = {1: (4, 5, 6, 2, 3), 2: (10, 11, 12, 7, 8, 9)}
FULL_ROUNDS = {1: (4, 5, 6), 2: (10, 11, 12)}


def half_of(round_no: int) -> int:
    return 1 if round_no <= 6 else 2


# --------------------------------------------------------------------------
# Ícones
# --------------------------------------------------------------------------

def _badge_luminance(image: np.ndarray) -> np.ndarray:
    """Emblema colorido (com transparência) -> luminância, recortada no desenho."""
    if image.ndim == 2:
        return image.astype(np.float32)
    if image.shape[2] == 3:
        image = cv2.cvtColor(image, cv2.COLOR_BGR2BGRA)
    alpha = image[:, :, 3].astype(np.float32) / 255
    bgr = image[:, :, :3].astype(np.float32)
    lum = (0.114 * bgr[:, :, 0] + 0.587 * bgr[:, :, 1] + 0.299 * bgr[:, :, 2]) * alpha
    ys, xs = np.nonzero(alpha > 0.5)
    return lum[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


class Icons:
    """Moldes dos ícones: o emblema de cada operador (``atk_SIGLA.png`` /
    ``def_SIGLA.png``), o "sem ban" de cada lado (``sem_ban_atk.png``: espadas,
    ``sem_ban_def.png``: torre, recortados da barra do placar) e, quando o emblema
    não parece com o ícone do HUD, um molde tirado do próprio HUD
    (``hud_def_NOO.png``: média das vagas de uma live, só o ícone; ``hud_atk_ACE.png``,
    ``hud_def_ECH.png`` etc.: média das vagas das fotos das lives C9 6/29, M80 6/30,
    SR 6/30 e Falcons 11/05, em que o emblema era confundido com outro: ACE com SLE,
    THE com BLI, ECH com ROO, CAS com LES, VAL com ORY, CLA/THO/SOL com JAG, BLI com THE,
    DOK com YIN, THA com YIN...). Um molde do HUD com o nome
    de um tamanho do bloco no fim (``hud_atk_BB_junho.png``) foi feito só com telas
    desse tamanho e só vale nele: fora dele puxava ícones de outros operadores (o de
    BB lia o GRIM do Falcons como BB; o de GLA, o MON da LOS como GLA).

    Emblema que o jogo trocou: o antigo fica, para os vídeos de antes, e o novo entra ao lado dele, como mais um
    molde do operador, só no tamanho de bloco das lives em que ele existe. O do Doc mudou nas lives de dezembro
    (``def_DOC.png`` é o antigo e ``hud_def_DOC_novembro.png`` o oficial novo): só com o antigo, o Doc banido sem
    a tela de revelação sairia ELA, LES, ECH... Ele só ganha a vaga quando é o que bate melhor (``settle``). No bloco
    "junho", em que nenhuma live com o ícone novo apareceu, o Doc novo só sai pela tela de revelação.

    Os moldes reais (``real_atk_MON_1.png``, ``_2``...; ``sem``: o "sem ban") são médias das vagas de
    cada operador nos recortes gravados (bans_icones.npz) das lives de treino: em cada tamanho do
    bloco, até 3 por operador, juntando as lives em que ele sai parecido. Nos ~8 px do HUD o emblema
    encolhido não é o que se vê na tela (o contorno some, o fundo entra): o MON saía GLA em 1 de cada
    3 leituras; CLA, CAS e SOL saíam JAG; MUT, CAS ou SOL; AZA, ROO. Um molde real sozinho puxa os
    vizinhos dele (o de BB e o de GLA, acima); com os de todos os operadores vistos ninguém fica em
    desvantagem, e aí cada um vale nos dois tamanhos do bloco. Medido nas 70 lives de treino com
    recortes, cada uma com os moldes tirados só das outras: 98,4% das leituras certas contra 90,5%, e
    7 vagas de 2.274 erradas pelos ícones sozinhos contra 128. Eles só dizem qual é o operador: se a
    tela é a escolha de operador, e em que tamanho está o bloco, decidem os outros (``read_tile``).
    Um operador pode ter mais de um molde: vale o que bater melhor."""

    def __init__(self, folder: Path = ICONS_DIR):
        names, sides, images, layouts, real = [], [], [], [], []
        for path in sorted(folder.glob("*.png")):
            stem = path.stem
            image = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_UNCHANGED)
            if image is None:
                continue
            only = None
            if stem.startswith("sem_ban_"):
                side, name = stem[len("sem_ban_"):], NO_BAN
            elif stem.startswith("hud_"):
                side, (name, _, only) = stem[4:7], stem[8:].partition("_")
                only = only or None
            elif stem.startswith("real_"):
                side, name = stem[5:8], stem[9:].partition("_")[0]
                name = NO_BAN if name == "sem" else name
            elif stem[:4] in (ATK + "_", DEF + "_"):
                side, name = stem[:3], stem[4:]
            else:
                continue
            if side not in (ATK, DEF):
                continue
            names.append(name)
            sides.append(side)
            images.append(_badge_luminance(image))
            layouts.append(only)
            real.append(stem.startswith("real_"))
        self.names = names
        self.sides = np.array(sides)
        self.images = images
        self.layouts = layouts            # tamanho do bloco em que o molde vale (None: todos)
        self.real = np.array(real, bool)  # moldes reais: não decidem a nota do bloco (read_tile)
        self._by_size: dict[tuple[int, int], np.ndarray] = {}
        # sigla de cada lado -> índices dos moldes dela
        self.groups: dict[str, dict[str, list[int]]] = {ATK: {}, DEF: {}}
        for i, (name, side) in enumerate(zip(names, sides)):
            self.groups[side].setdefault(name, []).append(i)

    @cached_property
    def without_real(self) -> dict[str, tuple[dict[str, list[int]], set[str]]]:
        """Lado -> (sigla -> os moldes dela sem os reais, siglas sem nenhum molde real); num banco sem
        moldes reais, nenhuma. O emblema novo (``new_badges``) não entra."""
        out = {}
        for side, group in self.groups.items():
            lacking = {name for name, idx in group.items() if not any(self.real[i] for i in idx)}
            lacking = lacking if len(lacking) < len(group) else set()
            drawn = {name: kept for name, idx in group.items() if (kept := [
                i for i in idx if not self.real[i] and not (name in lacking and self.layouts[i])])}
            out[side] = drawn, lacking
        return out

    @cached_property
    def new_badges(self) -> dict[str, list[int]]:
        """Lado -> moldes do emblema novo (o do Doc), se tem um: o molde de um tamanho de bloco só, de operador sem
        molde real."""
        return {side: new for side, group in self.groups.items()
                if (new := [i for name in self.without_real[side][1] for i in group[name] if self.layouts[i]])}

    def settle(self, scores: np.ndarray) -> np.ndarray:
        """As notas (os moldes na última dimensão) com o emblema novo só nas vagas em que ele é a maior nota de todas,
        com os moldes reais e os do outro lado na conta; nas outras ele fica com -1, e tudo sai como sem ele."""
        new = [i for idx in self.new_badges.values() for i in idx]
        if not new:
            return scores
        rest = np.delete(scores, new, axis=-1).max(axis=-1, keepdims=True)
        out = scores.copy()
        out[..., new] = np.where(scores[..., new] > rest, scores[..., new], -1.0)
        return out

    def __len__(self) -> int:
        return len(self.names)

    def allowed(self, layout: str) -> np.ndarray:
        """Moldes que valem no tamanho de bloco ``layout``."""
        return np.array([only is None or only == layout for only in self.layouts])

    def ranked(self, scores: np.ndarray, side: str, top: int = TOP) -> list[tuple[str, float]]:
        """As ``top`` melhores siglas do lado (cada sigla com o melhor dos seus moldes). A que ganharia
        sem os moldes reais e não tem um só perde para outra que passe dela por mais de ``NO_REAL_BONUS``.

        O emblema novo do Doc não leva essa vantagem: com ela, tirava votos de vagas de MAE, GOY, ELA e ECH em lives
        de treino. Ele ganha quando a nota dele é a maior de todas (97% das vagas com o Doc novo posto nos recortes
        gravados); fora disso, tudo sai como sem ele (``settle``)."""
        scores = self.settle(scores)
        best = [(name, float(scores[idx].max())) for name, idx in self.groups[side].items()]
        best.sort(key=lambda x: (-x[1], x[0]))
        drawn, lacking = self.without_real[side]
        if lacking and not any(scores[i] > -1.0 for i in self.new_badges.get(side, ())):
            first = min(drawn, key=lambda name: (-float(scores[drawn[name]].max()), name))
            if first in lacking:
                best.sort(key=lambda x: (-x[1] - (NO_REAL_BONUS if x[0] == first else 0.0), x[0]))
        return [(name, round(s, 3)) for name, s in best[:top]]

    def matrix(self, size: int, height: int | None = None) -> np.ndarray:
        """Moldes com ``size`` de largura e ``height`` de altura (sem ela, quadrados), achatados e
        normalizados (média 0, norma 1)."""
        key = (size, size if height is None else height)
        if key not in self._by_size:
            rows = [_unit(cv2.resize(img, key, interpolation=cv2.INTER_AREA).ravel())
                    for img in self.images]
            self._by_size[key] = np.stack(rows)
        return self._by_size[key]


def operator_sides(folder: Path = ICONS_DIR) -> dict[str, set[str]]:
    """Sigla -> lados em que o operador existe ("atk"/"def"), pelos arquivos de ícone (sem abrir as imagens)."""
    sides: dict[str, set[str]] = defaultdict(set)
    for path in folder.glob("*.png"):
        side, _, name = path.stem.partition("_")
        if side in (ATK, DEF) and name:
            sides[name].add(side)
    return dict(sides)


def _unit(v: np.ndarray) -> np.ndarray:
    v = v.astype(np.float32) - v.mean()
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-6 else np.zeros_like(v)


_ICONS: Icons | None = None


def icons() -> Icons:
    global _ICONS
    if _ICONS is None:
        _ICONS = Icons()
    return _ICONS


# --------------------------------------------------------------------------
# HUD
# --------------------------------------------------------------------------

def _grad(gray: np.ndarray) -> np.ndarray:
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1)
    return cv2.magnitude(gx, gy)


_REFS: list[np.ndarray] = []
_REF_GRAD: dict[tuple[int, int, int], np.ndarray] = {}


def _refs() -> list[np.ndarray]:
    """As referências do HUD (``HUD_FILES``), em cinza."""
    if not _REFS:
        for path in HUD_FILES:
            _REFS.append(cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_GRAYSCALE).astype(np.float32))
    return _REFS


def _ref() -> np.ndarray:
    return _refs()[0]


def _ref_grad(k: float, which: int = 0) -> np.ndarray:
    ref = _refs()[which]
    size = (int(round(ref.shape[1] * k)), int(round(ref.shape[0] * k)))
    if (which, *size) not in _REF_GRAD:
        _REF_GRAD[(which, *size)] = _grad(cv2.resize(ref, size, interpolation=cv2.INTER_AREA))
    return _REF_GRAD[(which, *size)]


@dataclass
class Hud:
    """Onde está o HUD numa tela: canto (x, y) da referência, a escala ``k`` e qual
    referência (``HUD_FILES``) deu a nota."""

    score: float
    k: float
    x: int
    y: int
    ref: int = 0

    def need(self) -> float:
        """Nota mínima da referência que deu a nota."""
        return HUD_MINS[self.ref]

    def margin(self) -> float:
        return self.score - self.need()

    def legible(self) -> bool:
        return self.score >= self.need()

    def icon_size(self, layout: Layout = LAYOUTS[0]) -> int:
        return max(4, int(round(layout.icon * self.k)))

    def cell(self, row: int, col: int, layout: Layout = LAYOUTS[0]) -> tuple[int, int]:
        cx, cy = layout.cells[(row, col)]
        return int(round(self.x + self.k * cx)), int(round(self.y + self.k * cy))

    def full_scale(self, tile_w: int) -> bool:
        return self.k >= FULL_SCALE * tile_w / REF_W


def _match(gray: np.ndarray, k: float, x0: int, y0: int, x1: int, y1: int, which: int) -> tuple[float, int, int]:
    """Melhor correlação das bordas da referência ``which`` (na escala ``k``) dentro do
    retângulo (x0, y0)-(x1, y1) da tela: (nota, x, y); nota -1 se não cabe."""
    ref = _ref_grad(k, which)
    rh, rw = ref.shape
    h, w = gray.shape[:2]
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
    if x1 - x0 < rw or y1 - y0 < rh:
        return -1.0, x0, y0
    m = cv2.matchTemplate(_grad(gray[y0:y1, x0:x1]), ref, cv2.TM_CCOEFF_NORMED)
    y, x = np.unravel_index(int(m.argmax()), m.shape)
    return float(m[y, x]), int(x + x0), int(y + y0)


def _other_refs(gray: np.ndarray, hud: Hud) -> Hud:
    """A nota do HUD é a da referência que mais passa da sua nota mínima; a posição e a escala são sempre as
    da primeira (uma tela só, nítida). As outras são médias de várias telas: dizem bem
    se o HUD está ali, mas a posição delas varia 1-2 px e os ícones ficam fora do lugar."""
    rh, rw = _ref_grad(hud.k).shape
    for which in range(1, len(_refs())):
        tol = OTHER_REF_TOL
        score, _, _ = _match(gray, hud.k, hud.x - tol, hud.y - tol, hud.x + rw + tol, hud.y + rh + tol, which)
        other = Hud(score, hud.k, hud.x, hud.y, which)
        if other.margin() > hud.margin():
            hud = other
    return hud


def find_hud(gray: np.ndarray) -> Hud | None:
    """Melhor posição do HUD na metade de cima da tela (centrado na horizontal)."""
    h, w = gray.shape[:2]
    region = _grad(gray[: int(SEARCH_TOP * h)])
    tol = max(3, int(round(CENTER_TOL * w)))
    best: Hud | None = None
    for s in SCALES:
        k = float(s) * w / REF_W
        ref = _ref_grad(k)
        rh, rw = ref.shape
        x_mid = int(round(w / 2 - rw / 2))
        x0, x1 = max(0, x_mid - tol), min(w, x_mid + tol + rw)
        if rh >= region.shape[0] or x1 - x0 < rw:
            continue
        m = cv2.matchTemplate(region[:, x0:x1], ref, cv2.TM_CCOEFF_NORMED)
        y, x = np.unravel_index(int(m.argmax()), m.shape)
        score = float(m[y, x])
        if best is None or score > best.score:
            best = Hud(score, k, int(x + x0), int(y))
    return None if best is None else _other_refs(gray, best)


def hud_near(gray: np.ndarray, hud: Hud, tol: int = 3) -> Hud:
    """O HUD na mesma escala, perto de onde já foi visto nesta tela (bem mais rápido que procurar)."""
    rh, rw = _ref_grad(hud.k).shape
    score, x, y = _match(gray, hud.k, hud.x - tol, hud.y - tol, hud.x + rw + tol, hud.y + rh + tol, 0)
    if score < 0:
        return Hud(-1.0, hud.k, hud.x, hud.y)
    return _other_refs(gray, Hud(score, hud.k, x, y))


def tile_gray(image: np.ndarray, area: tuple[float, float] = HUD_AREAS[0]) -> np.ndarray:
    """Tela colorida -> cinza, reduzida para REF_W de largura se for bem maior.

    ``area``: a área do HUD (``HUD_AREAS``); fora da normal, só o centro dessa largura e
    altura da tela, esticado para o tamanho que a tela inteira teria (o HUD volta à
    proporção normal)."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(np.float32)
    h, w = gray.shape[:2]
    size = (REF_W, max(1, int(round(h * REF_W / w)))) if w > SHRINK_ABOVE else (w, h)
    if tuple(area) != HUD_AREAS[0]:
        cw, ch = int(round(w * area[0])), int(round(h * area[1]))
        x0, y0 = (w - cw) // 2, (h - ch) // 2
        return cv2.resize(gray[y0:y0 + ch, x0:x0 + cw], size, interpolation=cv2.INTER_AREA)
    if w > SHRINK_ABOVE:
        gray = cv2.resize(gray, size, interpolation=cv2.INTER_AREA)
    return gray


def read_cells(gray: np.ndarray, hud: Hud, bank: Icons | None = None, layout: Layout = LAYOUTS[0],
               taller: int = 0) -> np.ndarray:
    """Correlação de cada vaga (ordem de CELLS) com cada ícone: matriz (6, n_ícones).

    Cada vaga é comparada em 9 posições (1 px para cada lado) e vale a melhor. ``taller``: pixels
    a mais na altura do ícone (``ICON_TALLER``); o ícone mais alto só é procurado nas linhas que o
    quadrado já usa (da linha de cima da vaga - 1 até a de baixo + 1): 6 posições com 1 px a mais,
    os mesmos pixels do recorte gravado (``icon_block``) de qualquer versão."""
    bank = bank or icons()
    size = hud.icon_size(layout)
    height = size + taller
    mat = bank.matrix(size, height)
    h, w = gray.shape[:2]
    out = np.full((len(CELLS), len(bank)), -1.0, np.float32)
    for i, (row, col) in enumerate(CELLS):
        x, y = hud.cell(row, col, layout)
        patches = []
        for dy in (-1, 0, 1):
            if dy + taller > 1:
                continue
            for dx in (-1, 0, 1):
                yy, xx = y + dy, x + dx
                if 0 <= yy and yy + height <= h and 0 <= xx and xx + size <= w:
                    patches.append(_unit(gray[yy:yy + height, xx:xx + size].ravel()))
        if patches:
            out[i] = (np.stack(patches) @ mat.T).max(axis=0)
    out[:, ~bank.allowed(layout.name)] = -1.0
    return out


# --------------------------------------------------------------------------
# Leituras
# --------------------------------------------------------------------------

@dataclass
class BanObs:
    """Uma tela num quadro: as melhores leituras de cada vaga, para cada lado."""

    t: float
    tile: int
    # lado ("atk"/"def") -> 6 vagas (ordem de CELLS) -> [(sigla, nota), ...] da melhor para a pior
    picks: dict[str, list[list[tuple[str, float]]]]

    @classmethod
    def from_cells(cls, t: float, tile: int, cells: np.ndarray, bank: Icons | None = None) -> BanObs:
        bank = bank or icons()
        picks = {side: [bank.ranked(scores, side) for scores in cells] for side in (ATK, DEF)}
        return cls(round(t, 3), tile, picks)

    def side_of(self, row: int, top_atk: bool) -> str:
        return ATK if (row == 0) == top_atk else DEF

    def best(self, cell: int, side: str) -> tuple[str, float]:
        return self.picks[side][cell][0]

    def quality(self, top_atk: bool) -> float:
        """Média da melhor nota das 4 vagas do bloco 2x2, com a fileira de cima em
        ``top_atk`` (ataque) e a de baixo do outro lado."""
        vals = [self.best(i, self.side_of(row, top_atk))[1] for i, (row, col) in enumerate(CELLS) if col < 2]
        return float(np.mean(vals))

    def to_dict(self) -> dict:
        return {"t": self.t, "tile": self.tile,
                **{side: [[[n, s] for n, s in cell] for cell in self.picks[side]] for side in (ATK, DEF)}}

    @classmethod
    def from_dict(cls, d: dict) -> BanObs:
        return cls(d["t"], d["tile"], {side: [[(n, s) for n, s in cell] for cell in d[side]] for side in (ATK, DEF)})


def read_tile(t: float, tile_id: int, gray: np.ndarray, hud: Hud, bank: Icons | None = None,
              area: tuple[float, float] = HUD_AREAS[0]) -> BanObs | None:
    """Leitura de uma tela com o HUD já achado (nos dois tamanhos do bloco de bans,
    vale o de melhor nota); None se não é a escolha de operador. ``bank``: outros
    moldes (para testar moldes novos nos recortes gravados, ``reread``). ``area``: a área do
    HUD em que a tela foi lida (``tile_gray``); na reduzida, no tamanho que valeu, cada vaga
    também é comparada com o ícone mais alto (``ICON_TALLER``). A nota do bloco (é a escolha de
    operador? em que tamanho?) é a dos moldes sem os reais: com mais moldes qualquer borrão
    acha um parecido, e ``QUALITY_MIN`` foi medida sem eles. O emblema novo do Doc só conta nela nas
    vagas que ele ganha (``Icons.settle``): contando em todas, a nota de telas dos vídeos de antes dele
    subia, e as que são recusadas por pouco passavam a ser lidas."""
    bank = bank or icons()
    best_q, best_layout, best_cells = -1.0, None, None
    for layout in LAYOUTS:
        cells = read_cells(gray, hud, bank, layout=layout)
        obs = BanObs.from_cells(t, tile_id, np.where(bank.real, -1.0, bank.settle(cells)), bank)
        q = max(obs.quality(True), obs.quality(False))
        if q > best_q:
            best_q, best_layout, best_cells = q, layout, cells
    if best_q < QUALITY_MIN:
        return None
    for taller in (ICON_TALLER if tuple(area) != HUD_AREAS[0] else ()):
        best_cells = np.maximum(best_cells, read_cells(gray, hud, bank, layout=best_layout, taller=taller))
    return BanObs.from_cells(t, tile_id, best_cells, bank)


# --------------------------------------------------------------------------
# Recorte dos ícones (bans_icones.npz)
# --------------------------------------------------------------------------

# Com cada leitura vai o recorte do bloco de bans da tela (em cinza, na escala em que
# foi lido, em float16): as 6 vagas dos dois tamanhos do bloco, com folga para as 9
# posições de cada vaga; o resto do recorte fica preto (comprime quase a zero). Em
# inteiro (uint8) o arredondamento trocava 39 de 8.600 vagas empatadas nas fotos de
# junho; em float16, 1 (empate na 3ª casa), com ~1,5 KB por leitura. Com ele dá para
# refazer a leitura com outros moldes, sem o vídeo, e só trocar um molde se ele não
# piorar nenhuma live (``reread``).
BLOCK_REF = (58.0, 24.0)              # canto do recorte, em pixels da referência
BLOCK_H, BLOCK_W = 40, 76             # cabe o bloco até a escala 1,26 (tela de 457 px sem reduzir)


def icon_block(gray: np.ndarray, hud: Hud) -> tuple[np.ndarray, tuple]:
    """(recorte float16 BLOCK_H x BLOCK_W, meta): ``meta`` = (k, x, y, ref) do HUD, canto
    (x0, y0) do recorte e (altura, largura) da tela, tudo em pixels da tela lida."""
    x0 = max(0, int(np.floor(hud.x + hud.k * BLOCK_REF[0])))
    y0 = max(0, int(np.floor(hud.y + hud.k * BLOCK_REF[1])))
    h, w = gray.shape[:2]
    keep = np.zeros((BLOCK_H, BLOCK_W), bool)
    for layout in LAYOUTS:
        size = hud.icon_size(layout)
        for row, col in CELLS:
            x, y = hud.cell(row, col, layout)
            keep[max(0, y - 1 - y0):max(0, y + size + 1 - y0), max(0, x - 1 - x0):max(0, x + size + 1 - x0)] = True
    block = np.zeros((BLOCK_H, BLOCK_W), np.float16)
    ye, xe = min(h, y0 + BLOCK_H), min(w, x0 + BLOCK_W)
    if ye > y0 and xe > x0:
        block[:ye - y0, :xe - x0] = gray[y0:ye, x0:xe]
    block[~keep] = 0
    return block, (float(hud.k), int(hud.x), int(hud.y), int(hud.ref), x0, y0, h, w)


def reread(block: np.ndarray, meta, t: float = 0.0, tile_id: int = 0, bank: Icons | None = None,
           area: tuple[float, float] = HUD_AREAS[0]) -> BanObs | None:
    """A leitura de uma tela refeita do recorte gravado (``icon_block``), com os moldes
    ``bank``: o recorte volta para o lugar dele numa tela preta do tamanho da original,
    e as vagas são lidas exatamente nos mesmos pixels. ``area``: a área do HUD em que a tela
    foi lida (o recorte não a guarda; na tela única é a reduzida, ``BanSearch.areas``)."""
    k, x, y, ref, x0, y0, h, w = meta
    x0, y0, h, w = int(x0), int(y0), int(h), int(w)
    gray = np.zeros((h, w), np.float32)
    part = block[:max(0, min(BLOCK_H, h - y0)), :max(0, min(BLOCK_W, w - x0))]
    gray[y0:y0 + part.shape[0], x0:x0 + part.shape[1]] = part
    return read_tile(t, tile_id, gray, Hud(1.0, float(k), int(x), int(y), int(ref)), bank, area=area)


# --------------------------------------------------------------------------
# Decisão
# --------------------------------------------------------------------------

# As 12 colunas de bans das planilhas, na ordem da planilha de gabarito dos bans
# do analista, seja qual for o lado em que começamos: os defensores que nós
# banimos, os atacantes que eles baniram, os atacantes que nós banimos e os
# defensores que eles baniram (cada grupo na ordem em que os bans foram feitos).
SHEET_GROUPS = (("nosso_def", "Nosso DEF"), ("deles_atk", "Deles ATK"),
                ("nosso_atk", "Nosso ATK"), ("deles_def", "Deles DEF"))
SHEET_TITLES = tuple(f"{label} {n}" for _, label in SHEET_GROUPS for n in (1, 2, 3))


def _group_label(half: int, row: int, we_defended_first: bool) -> str:
    """Grupo da planilha ("Nosso ATK", "Deles DEF"...) da fileira ``row`` do HUD num tempo."""
    top_bans_atk = we_defended_first if half == 1 else not we_defended_first
    side = "ATK" if (row == 0) == top_bans_atk else "DEF"
    return f"{'Nosso' if row == 0 else 'Deles'} {side}"


@dataclass
class MapBans:
    """Os 12 bans de um mapa na ordem em que acontecem: ``values`` = bans 1-3
    nossos, 1-3 deles (1º tempo), 4-6 nossos, 4-6 deles (2º tempo). Nas planilhas
    vão na ordem por lado (``sheet_values``). "?" = não deu para ver; "-" = não baniu."""

    values: list[str]
    we_defended_first: bool | None = None
    votes: list[int] = field(default_factory=lambda: [0] * 12)
    notes: list[str] = field(default_factory=list)
    strange: list[bool] = field(default_factory=lambda: [False] * 12)      # pode ser um operador novo (``STRANGE_NOTE``)

    @property
    def found(self) -> bool:
        return any(v != UNKNOWN for v in self.values)

    def half(self, half: int) -> tuple[list[str], list[str]]:
        """(nossos, deles) de um tempo."""
        base = 0 if half == 1 else 6
        return self.values[base:base + 3], self.values[base + 3:base + 6]

    def _sheet_order(self) -> list[int]:
        """Para cada coluna de bans da planilha, o índice dela em ``values``."""
        first = self.we_defended_first
        # quem defende bane atacantes: no tempo em que defendemos, os nossos bans são atacantes
        start = {"nosso_atk": 0 if first else 6, "deles_def": 3 if first else 9,
                 "nosso_def": 6 if first else 0, "deles_atk": 9 if first else 3}
        return [start[group] + i for group, _ in SHEET_GROUPS for i in range(3)]

    def sheet_values(self) -> list[str]:
        """Os 12 bans na ordem das colunas da planilha (SHEET_TITLES)."""
        if self.we_defended_first is None:
            return [UNKNOWN] * 12
        return [self.values[i] for i in self._sheet_order()]

    def sheet_votes(self) -> list[int]:
        if self.we_defended_first is None:
            return [0] * 12
        return [self.votes[i] for i in self._sheet_order()]

    def sheet_strange(self) -> list[bool]:
        if self.we_defended_first is None:
            return [False] * 12
        return [self.strange[i] for i in self._sheet_order()]

    def give(self, title: str, op: str) -> str:
        """Põe a sigla na vaga (``title``, de ``SHEET_TITLES``) e devolve a vaga em que ela ficou: a dada ou, se o operador já
        está em outra do mesmo grupo, essa mesma. Só com o lado sabido (``we_defended_first``)."""
        k = SHEET_TITLES.index(title)
        group, order = range(k - k % 3, k - k % 3 + 3), self._sheet_order()
        there = next((j for j in group if self.values[order[j]] == op), None)
        if there is None:
            self.values[order[k]], there = op, k
        self.strange[order[there]] = False
        return SHEET_TITLES[there]

    def by_side(self) -> dict[str, list[str]] | None:
        """Os bans pelo lado do operador: nossos de defesa, deles de ataque, nossos de ataque, deles de defesa."""
        if self.we_defended_first is None:
            return None
        values = self.sheet_values()
        return {group: values[3 * k:3 * k + 3] for k, (group, _) in enumerate(SHEET_GROUPS)}

    def text(self) -> str:
        if not self.found:
            return "Bans: não foram lidos (HUD dos bans não achado ou ilegível)"
        values = self.sheet_values()
        parts = [f"{label} {' '.join(values[3 * k:3 * k + 3])}" for k, (_, label) in enumerate(SHEET_GROUPS)]
        side = {True: " (começamos defendendo)", False: " (começamos atacando)"}.get(self.we_defended_first, "")
        return "Bans" + side + ": " + " | ".join(parts)


def empty_bans() -> MapBans:
    return MapBans([UNKNOWN] * 12)


def op_select_windows(match) -> list[tuple[int, float, float]]:
    """(round, início, fim) da escolha de operador dos rounds 2 a 12 deste mapa,
    contada do banner do round anterior; no fim, as das salas recriadas (``NEW_GAME_FROM_S``)."""
    out = []
    rounds = match.rounds
    for i, ev in enumerate(rounds):
        if ev.placeholder or ev.before_recording or ev.round_no is None:
            continue
        nxt = ev.round_no + 1
        if not 2 <= nxt <= 12:
            continue
        lo, hi = ev.t_start + WINDOW_FROM_S, ev.t_start + WINDOW_TO_S
        later = [e.t_start for e in rounds[i + 1:] if not e.placeholder and e.t_start > ev.t_start]
        if later:
            hi = min(hi, later[0])
        if hi > lo:
            out.append((nxt, lo, hi))
    banners = [t for t, _ in _banners(match)]
    for game in _new_games(match):
        if game.since < game.banner:                # só com o lobby no vídeo: antes dele a tela é do jogo de antes
            before = max(t for t in banners if t < game.banner)
            lo = max(before + WINDOW_TO_S, game.since, game.banner - NEW_GAME_FROM_S)
            if game.banner - NEW_GAME_TO_S > lo:
                out.append((game.round_no, lo, game.banner - NEW_GAME_TO_S))
    return out


def reading_order(match) -> dict[int, list[tuple[int, float, float]]]:
    """Tempo -> as escolhas de operador na ordem de leitura (``PRIORITY``); com a sala recriada no meio do
    tempo, primeiro as do jogo novo, que são as que dizem quem foi banido (``_assign``). As de antes, que
    dizem a ordem (``_first_order``), vêm depois; cada sala é lida até ter leituras de sobra (``settled``)."""
    windows = op_select_windows(match)
    out = {}
    for half in (1, 2):
        out[half] = [w for r in PRIORITY[half] for w in windows if w[0] == r]
        since = max((g.since for g in _new_games(match) if g.half == half), default=-1e18)
        out[half].sort(key=lambda w: w[1] < since)
    return out


def _assign(match, observations: list[BanObs]) -> dict[int, list[tuple[int, BanObs]]]:
    """Leituras de cada tempo do mapa: (round da escolha de operador, leitura).

    No tempo em que a partida foi recriada com outra numeração (``remake_half``), o
    jogo novo fez os bans dele de novo, e o gabarito anota os dele: valem só as
    escolhas de operador depois do banner do 1º round que conta do jogo novo, se elas
    têm leituras (M80 6/15, Fortress: antes do remake deles BAN e KAI, no jogo novo
    KAI e BAN).

    Recriada seguindo a numeração (sala nova com o placar de antes), os bans são postos na sala
    à mão: os mesmos operadores, mas nem sempre na mesma ordem, e o HUD mostra a do jogo novo.
    Do último jogo novo de cada tempo em diante (``_new_games``) valem só as leituras dele, se são
    bastantes (``SETTLED_VOTES``): elas dizem quem foi banido. A ordem, com os mesmos operadores, é a
    da sala inicial (``_first_order``)."""
    by_half: dict[int, list[tuple[int, BanObs]]] = {1: [], 2: []}
    for round_no, lo, hi in op_select_windows(match):
        for obs in observations:
            if lo <= obs.t <= hi:
                by_half[half_of(round_no)].append((round_no, obs))
    remade = remake_half(match)
    if remade is not None:
        new_game = min(ev.t_start for ev in _remakes(match) if _renumbered(ev) and half_of(ev.round_no) == remade)
        after = [(r, obs) for r, obs in by_half[remade] if obs.t >= new_game]
        if after:
            by_half[remade] = after
    for game in _new_games(match):
        after = [(r, obs) for r, obs in by_half[game.half] if obs.t >= game.since]
        if len(after) >= SETTLED_VOTES:
            by_half[game.half] = after          # na ordem do vídeo: fica o último jogo novo
    return by_half


def _side_evidence(items: list[tuple[int, BanObs]]) -> dict[bool, float]:
    ev = {True: 0.0, False: 0.0}
    for _, obs in items:
        a, d = obs.quality(True), obs.quality(False)
        ev[a > d] += abs(a - d)
    return ev


@dataclass
class _Votes:
    count: Counter = field(default_factory=Counter)      # sigla -> leituras em que foi a melhor
    score: Counter = field(default_factory=Counter)      # sigla -> soma das notas (desempate)
    reveal: Counter = field(default_factory=Counter)     # sigla -> leituras da tela de revelação
    gap: float = 0.0                                     # soma da folga da melhor sigla para a 2ª em cada leitura

    def weight(self, name: str) -> float:
        w = self.count[name] + REVEAL_WEIGHT * self.reveal[name]
        # nome revelado vem antes de qualquer quantidade de ícones; entre os revelados,
        # vale a conta acima (é o que põe na ordem os 2 bans dos rounds 1 e 7)
        return w + REVEAL_FIRST if self.reveal[name] else w

    def ranking(self) -> list[tuple[str, float]]:
        """(sigla, peso), do maior para o menor; sem tela de revelação, o peso são as leituras."""
        names = sorted(set(self.count) | set(self.reveal), key=lambda n: (-self.weight(n), -self.score[n], n))
        return [(n, self.weight(n)) for n in names]

    def reads(self, name: str) -> int:
        """Leituras (do HUD e da tela de revelação) de uma sigla."""
        return self.count[name] + round(self.reveal[name])

    def hud_top(self) -> str | None:
        names = sorted(self.count, key=lambda n: (-self.count[n], -self.score[n], n))
        return names[0] if names else None

    @property
    def total(self) -> int:
        return sum(self.count.values()) + round(sum(self.reveal.values()))

    def strange(self, name: str) -> bool:
        """O ícone de ``name`` pode ser o de um operador que o programa não conhece (``STRANGE_NOTE``)?"""
        return bool(self.count) and name != UNKNOWN and not self.reveal[name] and (
            self.note < STRANGE_NOTE or self.gap / sum(self.count.values()) < STRANGE_GAP)

    @property
    def note(self) -> float:
        """A nota média do melhor ícone em cada leitura."""
        return sum(self.score.values()) / max(1, sum(self.count.values()))


def _cell_votes(items: list[tuple[int, BanObs]], half: int, top_atk: bool,
                revealed: dict | None = None) -> dict[int, _Votes]:
    """Votos de cada vaga (índice em CELLS). ``revealed``: (fileira, coluna) ->
    {(sigla, lado): leituras} da tela de revelação neste tempo."""
    votes: dict[int, _Votes] = defaultdict(_Votes)
    for round_no, obs in items:
        if obs.quality(top_atk) < QUALITY_MIN:
            continue                      # esta leitura não bate com os lados do tempo
        for i, (row, col) in enumerate(CELLS):
            if col == 2 and round_no not in FULL_ROUNDS[half]:
                continue                  # 3º ban ainda não feito nessa escolha de operador
            first, *others = obs.picks[obs.side_of(row, top_atk)][i]
            name, score = first
            votes[i].count[name] += 1
            votes[i].score[name] += score
            votes[i].gap += score - (others[0][1] if others else 0.0)
    for (row, col), names in (revealed or {}).items():
        side = ATK if (row == 0) == top_atk else DEF
        for (name, name_side), reads in names.items():
            if name_side in (None, side):         # nome do lado que essa fileira bane neste tempo
                votes[CELLS.index((row, col))].reveal[name] += reads
    return votes


# --------------------------------------------------------------------------
# Tela de revelação (reveal.py)
# --------------------------------------------------------------------------

BAN_PHASES = (1, 4, 7, 10)
# Vagas de cada fase: no round 1 (e no 7) os 2 primeiros bans de cada time; no 4 (e no 10), o 3º.
PHASE_COLS = {1: (0, 1), 4: (2,), 7: (0, 1), 10: (2,)}
# A revelação da fase N vem logo depois do banner do round N-1 (fim do round,
# placar, fase de ban): até tanto depois dele. A do round 1, até tanto antes do
# banner do round 1 (escolha de operador, preparação e o round inteiro).
REVEAL_AFTER_BANNER_S = 150.0
REVEAL_BEFORE_ROUND1_S = 600.0
# Depois de uma pausa entre os rounds, a revelação passa dos 150 s; ela ainda vale
# se vier até tanto antes do banner do round da fase (escolha, preparação e o round
# inteiro). CAG 9/28, Villa: CASTLE | MONTAGNE 2:39 depois do round 3 e 3:58 antes do
# fim do round 4; VP 11/2, Border: NOKK | BLITZ 4:42 depois e 2:46 antes.
REVEAL_BEFORE_BANNER_S = 330.0
# Na decisão dos lados (quem bane atacantes em cada tempo), cada leitura da tela de
# revelação vale isso (as do HUD valem a diferença de nota, ~0,1-0,3 cada).
REVEAL_SIDE_WEIGHT = 5.0
# Fases de 2 bans: desempate pela ordem das revelações (em leituras; uma leitura do
# HUD a mais numa das vagas já decide a ordem, menos quando o HUD mostra os 2 revelados
# trocados: aí vale a revelação, ver ``decide``).
REVEAL_ORDER_BONUS = 0.05
# Somado ao peso de um nome revelado: mais que qualquer quantidade de leituras do HUD.
REVEAL_FIRST = 1_000_000.0
# Tela parada: a revelação fica uns 10 s na tela (no máximo 10 s nas lives de junho a
# novembro, as 5 telas juntas). A mesma revelação por mais que isso numa tela, na mesma
# fase, é o vídeo de um jogador parado numa revelação antiga (WC 7/1, Fortress: HIBANA |
# WARDEN do round 7 do Bank, travada por mais de 20 min) ou outra partida aberta (CAG
# 7/5, Border: KAID | SOLID SNAKE por 4 min, 83 leituras contra 10 da revelação de
# verdade, e o mapa inteiro saía com os lados trocados): nessa fase, ela não conta.
REVEAL_STUCK_S = 20.0


def _banners(match) -> list[tuple[float, int]]:
    return sorted((ev.t_start, ev.round_no) for ev in match.rounds
                  if not ev.placeholder and not ev.before_recording and ev.round_no is not None)


def reveal_phase(match, t: float, not_before: float = -1e18) -> int | None:
    """Fase de ban (round 1, 4, 7 ou 10) de uma tela de revelação vista no
    segundo ``t``, se ela é deste mapa; ``not_before``: o fim do mapa anterior."""
    banners = _banners(match)
    if not banners or t <= not_before:
        return None
    before = [(bt, n) for bt, n in banners if bt <= t]
    after = [(bt, n) for bt, n in banners if bt > t]
    if before:
        prev_t, prev_n = before[-1]
        if t - prev_t > REVEAL_AFTER_BANNER_S and not (after and after[0][0] - t <= REVEAL_BEFORE_BANNER_S):
            return None
    else:
        prev_n = 0
        if after[0][0] - t > REVEAL_BEFORE_ROUND1_S:
            return None
    next_n = after[0][1] if after else 12
    phases = [n for n in BAN_PHASES if prev_n < n <= next_n]
    return phases[0] if len(phases) == 1 else None


_GAME_ROUND = re.compile(r"depois do remake \(no jogo(?: novo)?: round (\d+)\)")
_IN_NEW_GAME = re.compile(r"\(no jogo(?: novo)?: round (\d+)\)")


def _remakes(match) -> list:
    return [ev for ev in list(match.rounds) + list(match.discarded)
            if ev.round_no and any(note.startswith("REMAKE") for note in ev.notes)]


def _renumbered(ev) -> bool:
    """No jogo recriado, este round tem outro número que na partida."""
    for note in ev.notes:
        m = _GAME_ROUND.search(note)
        if m and int(m.group(1)) != ev.round_no:
            return True
    return False


def remake_half(match) -> int | None:
    """Tempo (1 ou 2) em que a partida deste mapa foi recriada com outra numeração
    dos rounds; None se não foi. O jogo recriado faz as fases de ban dele de novo, com
    a numeração dele (SSG 8/30, Villa: o jogo novo refez só a 2ª metade, e a revelação
    do "round 1" dele trouxe outros bans deles que a do round 7 de antes): daquele
    tempo em diante, a tela de revelação não conta e valem os ícones do HUD.

    Recriada com o placar (o jogo novo segue a numeração da partida), as revelações
    dos rounds 4, 7 e 10 do jogo novo são as da partida e valem (OL 9/29, Villa:
    recriada 1-0 no round 2); ver ``_remake_gaps``."""
    halves = [half_of(ev.round_no) for ev in _remakes(match) if _renumbered(ev)]
    return min(halves) if halves else None


def _remake_gaps(match) -> list[tuple[float, float]]:
    """Trechos em que a revelação não conta num remake que segue a numeração da
    partida: do lobby (sem ele, do banner anterior) ao banner do round refeito (a fase de
    ban do começo do jogo novo, que não dá para pôr numa fase da partida). A que vem antes
    do lobby ainda é do jogo de antes e conta (Packer 5/24, Labs: ACE | CLASH 32 s depois do
    round 3, e o lobby 1:40 depois dele). O round refeito sem banner lido leva a hora do banner do
    seguinte: ele acaba na tela de abertura do seguinte, e a revelação de depois dela conta."""
    banners = _banners(match)
    gaps = []
    for ev in _remakes(match):
        if _renumbered(ev):
            continue
        before = [bt for bt, _ in banners if bt < ev.t_start]
        end = ev.t_start if not ev.placeholder else min(ev.t_start, match.intro_times.get(ev.round_no + 1, ev.t_start))
        gaps.append((_old_game_end(match, ev, before[-1] if before else -1e18), end))
    return gaps


@dataclass(frozen=True)
class NewGame:
    """A sala recriada no meio do mapa: o tempo (1 ou 2) e o round em que o jogo novo entrou, o banner
    desse round, desde que segundo as telas são dele (o lobby; sem ele no vídeo, o banner) e se ela
    recomeçou do round 1 (``fresh``: a fase de ban de novo na tela) ou abriu com o placar de antes."""

    half: int
    round_no: int
    banner: float
    since: float
    fresh: bool


def _old_game_end(match, ev, lo: float) -> float:
    """Até quando as telas depois do banner em ``lo`` ainda são do jogo de antes do remake ``ev``: a 1ª
    vez que o lobby aparece entre os dois banners (sem ele no vídeo, ``lo``).

    Só na sala que abre com o placar de antes. A que recomeça do round 1 dela (ou no 7 da partida)
    refaz a fase de ban na tela, e a de antes já não diz nada dos bans dela (DZ ACAD 7/13, Fortress:
    TACHANKA revelado antes do lobby do round 7, WARDEN no jogo novo)."""
    if lo < 0 or ev.round_no in (1, 7) or _first_game_round(match, ev, lo) == 1:
        return lo
    return min((t for t in match.lobbies or [] if lo < t < ev.t_start), default=lo)


def _first_game_round(match, ev, lo: float) -> int:
    """Número, no jogo novo, do 1º round jogado nele depois de ``lo`` (o do remake ``ev`` ou um refeito antes)."""
    numbers = [int(m.group(1)) for e in [ev, *match.discarded] if lo < e.t_start <= ev.t_start
               for m in map(_IN_NEW_GAME.search, e.notes) if m]
    return min(numbers, default=ev.round_no)


def _new_games(match) -> list[NewGame]:
    """Cada vez que a sala foi recriada no meio do mapa, na ordem do vídeo.

    Pelo aviso de remake do round (o round que recomeçou, ou a numeração que voltou) ou só pelo
    lobby entre os banners de dois rounds seguidos: a queda logo depois de um round não refaz
    round nenhum, e a montagem não tem o que avisar (WC 5/22, Clubhouse: lobby 1:56 depois do
    round 5, e o jogo novo abre em 2-3)."""
    banners = _banners(match)
    remade = {(ev.t_start, ev.round_no): ev for ev in _remakes(match) if not ev.placeholder}
    out = []
    for (prev, _), (t, n) in zip(banners, banners[1:]):
        lobby = min((x for x in match.lobbies or [] if prev < x < t), default=None)
        ev = remade.get((t, n))
        if lobby is not None or ev is not None:
            fresh = n in (1, 7) or (ev is not None and _first_game_round(match, ev, prev) == 1)
            out.append(NewGame(half_of(n), n, t, t if lobby is None else lobby, fresh))
    return out


_NEW_GAME_ROUND = re.compile(r"\(no jogo novo: round \d+\)")


def _new_game_start(match, ev, lo: float) -> float:
    """1º banner do jogo novo depois de ``lo``: o do round ``ev`` do remake ou, antes
    dele, o de um round que o jogo novo refez (descartado, vale o resultado de antes).
    DZ ACAD 7/13, Chalet: o round 9 foi jogado antes do remake e refeito como "ROUND 3"
    do jogo novo; o 1º round que conta é o 10, e a revelação do round 4 do jogo novo
    (a fase 10 da partida), entre os dois, não é a da fase de ban do começo dele."""
    starts = [e.t_start for e in list(match.rounds) + list(match.discarded)
              if not e.placeholder and lo < e.t_start < ev.t_start
              and any(_NEW_GAME_ROUND.search(note) for note in e.notes)]
    return min(starts, default=ev.t_start)


def _new_game_phases(match, reveals: list) -> list[tuple[int, float, float, bool]]:
    """Remakes com outra numeração: (tempo recriado, fim do jogo de antes, 1º banner do
    jogo novo, a fase de ban do jogo novo apareceu na tela?). O jogo de antes acaba no lobby;
    sem ele no vídeo, no banner antes do remake. A revelação entre esse banner e o lobby é
    dele, não do jogo novo (SSG 5/26, Lair: SOLID SNAKE | MIRA, do round 10, 45 s depois do
    round 9, e o lobby 3:26 depois)."""
    banners = _banners(match)
    out = []
    for ev in _remakes(match):
        if not _renumbered(ev):
            continue
        before = [bt for bt, _ in banners if bt < ev.t_start]
        lo = before[-1] if before else -1e18
        start = _new_game_start(match, ev, lo)
        lo = _old_game_end(match, ev, lo)
        items = [r for r in reveals if lo < r.t < start]
        stuck = stuck_reveals(items)
        reads = Counter((r.ours, r.theirs) for r in items if (r.ours, r.theirs) not in stuck)
        seen = any(n >= REVEAL_MIN_READS for n in reads.values())
        out.append((half_of(ev.round_no), lo, start, seen))
    return out


def _reveal_counts(match, t: float, phase: int, new_games: list | None = None) -> bool:
    """A revelação vista em ``t`` (fase ``phase``) vale, com os remakes deste mapa?

    Recriada com outra numeração (``remake_half``), naquele tempo: a fase de ban do
    começo do jogo novo (entre o banner de antes do remake e o 1º do jogo novo) não dá
    para pôr numa fase da partida e não conta; as de antes do remake só contam se a do
    jogo novo não apareceu (o jogo novo pode banir outros: SSG 8/30, Villa, ACE virou
    HIB; se ela não foi vista, valem as de antes: DZ ACAD 7/13, Chalet, MONTAGNE, e WC
    7/30, Kafe, VALKYRIE, que os ícones liam GLA e ORY); as do jogo novo depois disso
    caem nas fases da partida (o round 4 dele é o 10 da partida) e contam."""
    for half, lo, start, seen in new_games or []:
        if half_of(phase) >= half and (lo < t < start or (t <= lo and seen)):
            return False
    return not any(a < t <= b for a, b in _remake_gaps(match))


def _map_starts(maps) -> list[float]:
    """Para cada mapa, o último banner do mapa anterior (revelações antes disso são de outro mapa)."""
    out, last = [], -1e18
    for match in maps:
        out.append(last)
        banners = _banners(match)
        if banners:
            last = banners[-1][0]
    return out


def stuck_reveals(items: list) -> set[tuple[str, str]]:
    """Revelações (nosso, deles) que ficaram mais de ``REVEAL_STUCK_S`` na mesma tela
    entre estas leituras (as de uma fase de ban): tela parada, em todas as telas."""
    span: dict[tuple, tuple[float, float]] = {}
    for r in items:
        key = (r.tile, r.ours, r.theirs)
        lo, hi = span.get(key, (r.t, r.t))
        span[key] = (min(lo, r.t), max(hi, r.t))
    return {(ours, theirs) for (_, ours, theirs), (lo, hi) in span.items() if hi - lo > REVEAL_STUCK_S}


def _phase_reveals(match, reveals: list, not_before: float) -> dict[int, list]:
    """As leituras da tela de revelação de cada fase deste mapa (sem as de tela parada)."""
    by_phase: dict[int, list] = defaultdict(list)
    for r in reveals:
        phase = reveal_phase(match, r.t, not_before)
        if phase is not None:
            by_phase[phase].append(r)
    for phase, items in by_phase.items():
        stuck = stuck_reveals(items)
        by_phase[phase] = [r for r in items if (r.ours, r.theirs) not in stuck]
    return {phase: items for phase, items in by_phase.items() if items}


def _phase_names(items: list, row: int, phase: int) -> list[tuple[tuple, int]]:
    """[((sigla, lado), leituras), ...] revelados numa fase para uma fileira, na ordem do vídeo: um por
    vaga da fase, os mais lidos, com pelo menos ``reveal.MIN_READS`` leituras."""
    reads: Counter = Counter()
    first: dict = {}
    for r in sorted(items, key=lambda r: r.t):
        key = (r.ours, r.ours_side) if row == 0 else (r.theirs, r.theirs_side)
        reads[key] += 1
        first.setdefault(key, r.t)
    names = [k for k, n in reads.most_common(len(PHASE_COLS[phase])) if n >= REVEAL_MIN_READS]
    return [(k, reads[k]) for k in sorted(names, key=lambda k: first[k])]


def _counted_phases(match, reveals: list, not_before: float) -> dict[int, list]:
    """As leituras da revelação de cada fase que contam, com os remakes deste mapa."""
    new_games = _new_game_phases(match, reveals)
    return {phase: [r for r in items if _reveal_counts(match, r.t, phase, new_games)]
            for phase, items in _phase_reveals(match, reveals, not_before).items()}


def _typed_bans(match, reveals: list, not_before: float,
                by_half: dict[int, list[tuple[int, BanObs]]]) -> dict[int, tuple[NewGame, dict[int, list]]]:
    """Tempo -> (jogo novo, fase -> leituras da revelação de antes dele), nos tempos em que os bans
    foram postos à mão na sala nova.

    Recriada a sala no meio do tempo, o jogo novo ou refaz a fase de ban (e a revelação dela
    aparece entre o lobby e o 1º banner dele) ou já começa com os bans que a sala pôs à mão: os
    mesmos operadores que o jogo de antes revelou, em qualquer ordem, até de uma fase para outra
    (SSG 5/26, Lair: round 7 DEIMOS e CAPITAO, round 10 SNAKE; no jogo novo DEI, SNA, CAP). Nesse
    caso a revelação diz quais são e o HUD do jogo novo diz a vaga de cada um (``_place_typed``).

    Só com o HUD do jogo novo lido: a sala que vale é a última de que são todas as leituras que ficaram
    (``by_half``, de ``_assign``); recriada outra vez sem leitura depois, os bans são os da de antes."""
    out = {}
    banners = [t for t, _ in _banners(match)]
    for game in _new_games(match):                  # fica o último jogo novo de cada tempo
        kept_obs = by_half[game.half]
        if not kept_obs or any(obs.t < game.since for _, obs in kept_obs):
            continue
        out.pop(game.half, None)
        if game.fresh:
            continue
        before = max((t for t in banners if t < game.banner), default=-1e18)
        lo = game.since if game.since < game.banner else before
        items = [r for r in reveals if lo < r.t < game.banner]
        stuck = stuck_reveals(items)
        reads = Counter((r.ours, r.theirs) for r in items if (r.ours, r.theirs) not in stuck)
        if any(n >= REVEAL_MIN_READS for n in reads.values()):
            continue                                # a fase de ban do jogo novo apareceu
        phases = {phase: [r for r in kept if r.t < game.since]
                  for phase, kept in _counted_phases(match, reveals, not_before).items()
                  if half_of(phase) == game.half}
        phases = {phase: kept for phase, kept in phases.items() if kept}
        if phases:
            out[game.half] = (game, phases)
    return out


def _place_typed(votes: list[_Votes], names: list[tuple[str, int, int]], free: list[int]) -> dict[int, tuple[str, int]]:
    """Coluna -> (sigla, leituras) dos bans postos à mão numa fileira (``votes``: as 3 vagas dela).

    ``names``: (sigla, leituras da revelação, coluna no jogo de antes); ``free``: as vagas em que
    elas podem estar. Vale a arrumação que explica mais leituras do HUD: as da sigla revelada na
    vaga em que ela fica e, nas outras vagas, as da sigla mais lida (que não seja uma das
    reveladas). Empatada, a do jogo de antes."""
    names = names[:len(free)]
    known = {name for name, _, _ in names}
    other = [max((n for name, n in v.count.items() if name not in known), default=0) for v in votes]

    def value(cols):
        return (sum(votes[c].count[name] for c, (name, _, _) in zip(cols, names))
                + sum(n for c, n in enumerate(other) if c not in cols),
                sum(c == col for c, (_, _, col) in zip(cols, names)),
                sum(votes[c].score[name] for c, (name, _, _) in zip(cols, names)))

    best = max(permutations(free, len(names)), key=value)
    return {c: (name, reads) for c, (name, reads, _) in zip(best, names)}


def _revealed(match, reveals: list, not_before: float, typed: dict | None = None) -> tuple[dict, dict, dict]:
    """Da tela de revelação, para um mapa: (tempo -> (fileira, coluna) -> {(sigla, lado):
    leituras}, tempo -> {fileira de cima bane atacantes?: peso}, fase -> leituras).
    ``typed``: os tempos com bans postos à mão (``_typed_bans``), em que a fase de antes do jogo
    novo não diz a vaga (só os lados).

    Só valem nomes lidos pelo menos ``reveal.MIN_READS`` vezes, e não as telas paradas
    (``stuck_reveals``). Nas fases de 2 bans
    (rounds 1 e 7) os dois nomes revelados valem nas duas vagas: a ordem é a dos
    ícones e, se eles não mostram, a das revelações (o 1º revelado na 1ª vaga). Os ícones
    com os mesmos 2 nomes trocados não mandam: ``decide`` volta à ordem das revelações
    (``_reveal_order``)."""
    by_phase = _counted_phases(match, reveals, not_before)
    cells, sides = _revealed_cells(by_phase, typed)
    return cells, sides, {phase: len(items) for phase, items in by_phase.items()}


def _revealed_cells(by_phase: dict[int, list], typed: dict | None = None, in_order: bool = False) -> tuple[dict, dict]:
    """Os votos das vagas e dos lados (as duas primeiras partes de ``_revealed``) das leituras de cada fase.
    ``in_order``: com os 2 bans da fase revelados, cada um só vale na vaga em que foi feito, e o HUD não os troca."""
    cells: dict[int, dict] = {1: defaultdict(Counter), 2: defaultdict(Counter)}
    sides: dict[int, dict] = {1: {True: 0.0, False: 0.0}, 2: {True: 0.0, False: 0.0}}
    for phase, items in by_phase.items():
        half = half_of(phase)
        cols = PHASE_COLS[phase]
        for row in (0, 1):
            names = _phase_names(items, row, phase)
            for k, (key, reads) in enumerate(names):
                if phase not in (typed or {}).get(half, (None, {}))[1]:
                    for c, col in enumerate(cols):
                        if in_order and len(names) == len(cols) and c != k:
                            continue
                        cells[half][(row, col)][key] += reads + (REVEAL_ORDER_BONUS if c == k else 0.0)
                name, side = key
                if side is not None:
                    # nossa fileira (0) com um atacante = fileira de cima bane atacantes
                    sides[half][(side == ATK) == (row == 0)] += REVEAL_SIDE_WEIGHT * reads
    return cells, sides


def _pick_row(rankings: list[list[tuple[str, int]]]) -> list[tuple[str, int]]:
    """Uma sigla por vaga da fileira, sem repetir operador (o mesmo time não bane
    o mesmo operador duas vezes); "sem ban" pode repetir."""
    chosen: list[tuple[str, int] | None] = [None] * len(rankings)
    taken: set[str] = set()
    # a vaga com mais votos escolhe primeiro
    order = sorted(range(len(rankings)), key=lambda i: -(rankings[i][0][1] if rankings[i] else 0))
    for i in order:
        for name, n in rankings[i]:
            if name == NO_BAN or name not in taken:
                chosen[i] = (name, n)
                if name != NO_BAN:
                    taken.add(name)
                break
    return [c if c is not None else (UNKNOWN, 0) for c in chosen]


# --------------------------------------------------------------------------
# Sala recriada: vale a ordem dos bans da sala inicial
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class EarlyRoom:
    """Uma sala do tempo que não é a última: de quando a quando as telas são dela, de quando a quando as
    revelações contam para ela e se, depois dela, os bans foram sempre postos à mão (nenhum jogo novo refez a
    fase de ban)."""

    since: float
    until: float
    banner: float
    shown: float
    by_hand: bool


def _early_rooms(match, half: int) -> list[EarlyRoom]:
    """As salas de um tempo do mapa que vieram antes da última, na ordem do vídeo (vazia, se a sala não foi
    recriada nele). Sem o lobby no vídeo, a revelação entre os dois banners pode ser do jogo novo: as da
    sala vão só até o banner anterior. Na sala que já é recriada elas contam do 1º banner dela em diante: a fase
    de ban do começo do jogo novo não dá para pôr numa fase da partida (``_reveal_counts``)."""
    banners = [t for t, _ in _banners(match)]
    games = [g for g in _new_games(match) if g.half == half]
    out, since, banner = [], -1e18, -1e18
    for i, game in enumerate(games):
        shown = game.since if game.since < game.banner else max(t for t in banners if t < game.banner)
        out.append(EarlyRoom(since, game.since, banner, shown, not any(g.fresh for g in games[i:])))
        since, banner = game.since, game.banner
    return out


def _room_items(match, observations: list[BanObs], half: int, room: EarlyRoom) -> list[tuple[int, BanObs]]:
    """As leituras do HUD de uma sala: (round da escolha de operador, leitura)."""
    return [(r, obs) for r, lo, hi in op_select_windows(match) if half_of(r) == half
            for obs in observations if lo <= obs.t <= hi and room.since <= obs.t < room.until]


def _room_order(match, observations: list[BanObs], reveals: list, not_before: float, half: int, top_atk: bool,
                room: EarlyRoom) -> list[list[str]]:
    """Os 3 bans de cada fileira na ordem de uma sala, só com o que foi visto nela (HUD e tela de
    revelação); "?" na vaga que não foi lida, ou com menos de ``MIN_VOTES`` leituras do HUD e sem revelação.

    A revelação é o próprio ban sendo feito, antes de qualquer HUD. Se os 2 da fase apareceram, a ordem é a dela:
    o HUD ao contrário é de uma sala refeita depois, com os bans postos à mão, sem o lobby no vídeo (SSG 5/26,
    Chalet: GRIM e SNA revelados no round 1, SNA e GRIM no HUD dos rounds 2 a 5, GRIM e SNA de novo na sala
    recriada no round 5). Nas lives de treino as duas ordens batem em 777 de 779 fileiras.

    Um nome sozinho numa fase de 2 bans tanto pode ser o 1º como o 2º (nas lives de treino, o 2º em 44 das 56
    fileiras em que só um apareceu): fica votando nas duas vagas, e a vaga dele só sai do HUD."""
    phases = _phase_reveals(match, [r for r in reveals if room.banner <= r.t < room.shown], not_before)
    votes = _cell_votes(_room_items(match, observations, half, room), half, top_atk,
                        _revealed_cells(phases, in_order=True)[0][half])
    out = []
    for row in (0, 1):
        cells = [votes[CELLS.index((row, col))] for col in range(3)]
        alone = cells[0].reveal.keys() & cells[1].reveal.keys()
        out.append([name if cell.count[name] >= MIN_VOTES or cell.reveal[name] and name not in alone else UNKNOWN
                    for (name, _), cell in zip(_pick_row([c.ranking() for c in cells]), cells)])
    return out


def _first_order(names: list[str], rooms: list[tuple[list[str], bool]]) -> list[str]:
    """Os bans de uma fileira na ordem que vale. Decisão do analista (23/12): "se a ordem dos bans mudou, mas os
    operadores se mantiveram iguais", vale a da sala inicial, a 1ª em que a ordem foi lida.

    ``names``: a fileira na última sala; ``rooms``: a de cada sala de antes (``_room_order``) e se os bans
    foram postos à mão depois dela. Com outros operadores, ou sem a ordem lida, fica a da última.

    Lida só em parte: a sala posta à mão repete os operadores (nas lives de treino, em todas), e com 2 vagas
    sabidas a outra é a do que sobra (5F 8/26, Villa: revelação do round 7 WAM e AZA, na sala nova MIR, AZA,
    WAM: a inicial é WAM, AZA, MIR). A que recomeçou do round 1 refez os bans: os 2 primeiros só trocam de
    ordem entre eles (SSG 8/30, Villa: SNA e ACE antes, SNA e HIB no jogo novo, e ACE só no 3º: outros
    operadores, vale a nova)."""
    for order, by_hand in rooms:
        n = 3 if by_hand or order[2] != UNKNOWN else 2          # as vagas que dá para comparar
        known = [name for name in order[:n] if name != UNKNOWN]
        left = list((Counter(names[:n]) - Counter(known)).elements())
        if len(known) >= 2 and len(left) == n - len(known) and (by_hand or not left):      # os mesmos operadores
            return [name if name != UNKNOWN else left.pop() for name in order[:n]] + names[n:]
    return names


def _reveal_order(items: list, row: int, phase: int, side: str) -> list[str] | None:
    """Os 2 bans de uma fileira na ordem em que a tela de revelação os mostrou numa fase de 2 bans (rounds 1 e 7:
    um ban de cada time por tela, uma tela depois da outra). ``items``: as leituras da fase que contam
    (``_counted_phases``); ``side``: o lado que a fileira bane no tempo.

    None se a revelação não diz a ordem: só um nome lido o bastante (``_phase_names``; a vaga de um nome sozinho
    não se sabe), um nome do outro lado, ou os dois sem um sair da tela antes de o outro entrar (nas lives de
    treino o 2º entra pelo menos 9 s depois de o 1º sair, em 805 fileiras de 805).

    Resposta do analista (23/12) sobre o 5F 8/26, Kafe: a revelação do round 1 mostrou GRIM e depois SNAKE; o HUD
    do jogo, SNA e GRIM, sem nenhum lobby no vídeo entre os dois. "O certo é grim primeiro e depois snake": a
    revelação é o próprio ban sendo feito, e o HUD com os mesmos operadores em outra ordem é de uma sala refeita,
    apareça ela no vídeo ou não. Nas lives de treino a ordem da revelação é a da planilha em todas as fileiras em
    que os 2 nomes apareceram."""
    names = [key for key, _ in _phase_names(items, row, phase)]
    if len(names) != 2 or any(name_side not in (None, side) for _, name_side in names):
        return None
    first, second = ([r.t for r in items if ((r.ours, r.ours_side) if row == 0 else (r.theirs, r.theirs_side)) == key]
                     for key in names)
    return [name for name, _ in names] if max(first) < min(second) else None


def decide(match, observations: list[BanObs], reveals: list | None = None,
           not_before: float = -1e18) -> MapBans:
    """Os 12 bans de um mapa a partir das leituras (mesma conta ao vivo e ao refazer das
    leituras gravadas). ``reveals``: telas de revelação lidas (``reveal.Reveal``), que
    pesam muito mais que os ícones; ``not_before``: o fim do mapa anterior.

    No tempo em que a sala foi recriada, a última diz quem foi banido e, se os operadores são os
    mesmos, a sala inicial diz a ordem (``_first_order``). Sem sala recriada à vista, a sala inicial é a da
    tela de revelação: se o HUD mostra os 2 bans do round 1 (ou do 7) trocados, vale a ordem dela
    (``_reveal_order``)."""
    by_half = _assign(match, observations)
    typed = _typed_bans(match, reveals or [], not_before, by_half)
    revealed, reveal_sides, _ = _revealed(match, reveals or [], not_before, typed)
    shown = _counted_phases(match, reveals or [], not_before)
    ev1, ev2 = _side_evidence(by_half[1]), _side_evidence(by_half[2])
    # fileira de cima com atacantes no 1º tempo = nós defendemos (e banimos atacantes)
    score_def_first = ev1[True] + ev2[False] + reveal_sides[1][True] + reveal_sides[2][False]
    score_atk_first = ev1[False] + ev2[True] + reveal_sides[1][False] + reveal_sides[2][True]
    if score_def_first == score_atk_first:
        return empty_bans()
    we_defended_first = score_def_first > score_atk_first
    values, votes, notes, strange, icons = [], [], [], [], []
    for half in (1, 2):
        top_atk = we_defended_first if half == 1 else not we_defended_first
        cell_votes = _cell_votes(by_half[half], half, top_atk, revealed[half])
        early = [(_room_order(match, observations, reveals or [], not_before, half, top_atk, room), room.by_hand)
                 for room in _early_rooms(match, half)]
        for row in (0, 1):
            idx = [CELLS.index((row, col)) for col in range(3)]
            if half in typed:
                game, phases = typed[half]
                side = ATK if (row == 0) == top_atk else DEF
                known = [(name, reads, PHASE_COLS[phase][k], name_side) for phase, items in sorted(phases.items())
                         for k, ((name, name_side), reads) in enumerate(_phase_names(items, row, phase))]
                cols = range(3 if game.round_no >= FULL_ROUNDS[half][0] else 2)      # o 3º ban já tinha sido feito?
                free = [c for c in cols if not cell_votes[idx[c]].reveal]
                placed = _place_typed([cell_votes[i] for i in idx], [n[:3] for n in known if n[3] == side], free)
                no_ban = max((reads for name, reads, _, _ in known if name == NO_BAN), default=0)
                for c in free:
                    name, reads = placed.get(c, (NO_BAN, no_ban))
                    if reads:
                        cell_votes[idx[c]].reveal[name] += reads
            picks = _pick_row([cell_votes[i].ranking() for i in idx])
            row_bans = []                   # (sigla, leituras, aviso, pode ser operador novo) de cada vaga
            for (name, _), i in zip(picks, idx):
                cell = cell_votes[i]
                n, total = cell.reads(name) if name != UNKNOWN else 0, cell.total
                note = None
                if name != UNKNOWN and cell.reveal[name]:
                    hud = cell.hud_top()
                    if hud is None:
                        note = f"{name} pela tela de revelação"
                    elif hud != name:
                        note = f"{name} pela tela de revelação (os ícones davam {hud})"
                elif n and n < MIN_VOTES:
                    note = f"só {n} leitura(s) ({name}), fica ?"
                    name = UNKNOWN
                elif n and n / total < 0.5:
                    note = f"{name} em só {n} de {total} leituras"
                row_bans.append((name, n, note, cell.strange(name)))
                icons += [cell.note] if cell.count else []
            label = _group_label(half, row, we_defended_first)
            last = [b[0] for b in row_bans]
            order = _first_order(last, [(rows[row], by_hand) for rows, by_hand in early])
            why = "a sala foi recriada com os mesmos bans em outra ordem ({}); vale a da sala inicial"
            if not early:
                # nenhuma sala recriada à vista: a inicial é a da revelação, e o HUD com os mesmos 2 operadores
                # trocados é de uma sala refeita sem aparecer no vídeo (com outro operador, fica como está)
                phase = 1 if half == 1 else 7
                first = _reveal_order(shown.get(phase, []), row, phase, ATK if (row == 0) == top_atk else DEF)
                if first and [cell_votes[i].hud_top() for i in idx[:2]] == first[::-1]:
                    order = _first_order(last, [(first + [UNKNOWN], False)])
                    why = ("os ícones mostram os mesmos bans da tela de revelação em outra ordem ({}), e não se viu a "
                           "sala ser recriada neste tempo; vale a ordem da revelação")
            if order != last:
                notes.append(f"{label}: " + why.format(" ".join(last)))
                row_bans = [row_bans.pop([b[0] for b in row_bans].index(name)) for name in order]
            for col, (name, n, note, new) in enumerate(row_bans):
                values.append(name)
                votes.append(n)
                strange.append(new)
                if note:
                    notes.append(f"{label} {col + 1}: {note}")
    if not icons or median(icons) < STRANGE_MAP:
        strange = [False] * 12
    return MapBans(values, we_defended_first, votes, notes, strange)


def settled(match, observations: list[BanObs], half: int, room: EarlyRoom | None = None) -> bool:
    """Todas as vagas do tempo já têm leituras de sobra concordando? ``room``: só com as leituras dessa sala
    (``_early_rooms``); a que acabou antes do 3º ban só tem as vagas dos 2 primeiros."""
    cells = range(len(CELLS))
    if room is None:
        items = _assign(match, observations)[half]
    else:
        items = _room_items(match, observations, half, room)
        if not any(r in FULL_ROUNDS[half] and room.since <= lo < room.until for r, lo, _ in op_select_windows(match)):
            cells = [i for i in cells if CELLS[i][1] < 2]
    if not items:
        return False
    ev = _side_evidence(items)
    top_atk = ev[True] > ev[False]
    votes = _cell_votes(items, half, top_atk)
    for i in cells:
        ranking = votes[i].ranking()
        if not ranking or ranking[0][1] < SETTLED_VOTES or ranking[0][1] < SETTLED_SHARE * votes[i].total:
            return False
    return True


# --------------------------------------------------------------------------
# Passada no vídeo
# --------------------------------------------------------------------------

class BanSearch:
    """Lê os bans nas escolhas de operador de cada mapa (depois da montagem dos rounds)."""

    def __init__(self, path, *, fps: float, max_height: int, keyframes_only: bool, make_tracker,
                 log=print, on_progress=None):
        self.path, self.fps, self.max_height = path, fps, max_height
        self.keyframes_only = keyframes_only
        self.make_tracker = make_tracker
        self.log, self.on_progress = log, on_progress
        self.observations: list[BanObs] = []
        # recorte do bloco de bans de cada leitura (mesma ordem de observations)
        self.blocks: list[np.ndarray] = []
        self.block_meta: list[tuple] = []
        # geometria do HUD por posição de tela (a mesma tela costuma ser o mesmo jogador a live toda)
        self.geometry: dict[tuple[int, int, int, int], Hud] = {}
        # área do HUD (HUD_AREAS) em que a geometria foi achada
        self.areas: dict[tuple[int, int, int, int], tuple[float, float]] = {}
        self.windows_read = 0
        self.seconds = 0.0

    def run(self, maps) -> list[BanObs]:
        t0 = time.time()
        try:
            for match in maps:
                self._map(match)
        finally:
            self.seconds += time.time() - t0
        return self.observations

    def _map(self, match) -> None:
        for half, windows in reading_order(match).items():
            empty = looked = 0
            # a janela a mais de cada sala recriada (o round dela aparece duas vezes) não conta para desistir
            give_up = EMPTY_STOP + len(windows) - len({r for r, _, _ in windows})
            rooms = _early_rooms(match, half)
            for r, lo, hi in windows:
                # com a sala recriada, as escolhas das duas: a última diz quem foi banido, a inicial, a ordem
                room = next((room for room in rooms if room.since <= lo < room.until), None)
                if settled(match, self.observations, half, room):
                    continue
                before = len(self.observations)
                look = self._window(lo, hi, photo=looked < SHOTS_PER_HALF)
                looked += 1
                look.reads = len(self.observations) - before
                match.ban_log.append(look.text(match.number, r, lo, hi))
                match.ban_shots += look.photos(match.number, r)
                empty = empty + 1 if look.reads == 0 else 0
                if empty >= give_up:
                    break

    def _window(self, lo: float, hi: float, *, photo: bool = False) -> _Look:
        from .video import iter_frames

        self.windows_read += 1
        look = _Look(photo=photo, photo_at=lo + PHOTO_AT_S)
        tracker = None
        last_find: dict[tuple, float] = {}
        for t, frame in iter_frames(self.path, self.fps, start=lo, end=hi, max_height=self.max_height,
                                    keyframes_only=self.keyframes_only):
            if tracker is None:
                tracker = self.make_tracker(frame)
            look.frame(t, frame)
            for tile in tracker.update(frame):
                look.tiles[(tile.w, tile.h)] += 1
                if tile.w < MIN_TILE_W:
                    continue
                key = (tile.x // 8, tile.y // 8, tile.w // 8, tile.h // 8)
                crop = tile.crop(frame)
                area = self.areas.get(key, HUD_AREAS[0])
                gray = tile_gray(crop, area)
                gray_w = gray.shape[1]
                hud = None
                searched = False
                if key in self.geometry:
                    hud = hud_near(gray, self.geometry[key])
                    look.hud(hud, t, tile.w, tile.h, frame, gray_w, area)
                    if not hud.legible():
                        hud = None
                if hud is None and t - last_find.get(key, -1e9) >= FIND_EVERY_S:
                    last_find[key] = t
                    searched = True
                    hud = find_hud(gray)
                    look.hud(hud, t, tile.w, tile.h, frame, gray_w, area)
                    if hud is not None and (not hud.legible() or not hud.full_scale(gray_w)):
                        hud = None
                obs = None if hud is None else read_tile(t, tile.id, gray, hud, area=area)
                if obs is None and searched and tile.w >= SINGLE_SCREEN_W * frame.shape[1]:
                    # uma tela só sem leitura na área atual: o HUD pode estar na outra área
                    for other in HUD_AREAS:
                        if other == area:
                            continue
                        other_gray = tile_gray(crop, other)
                        other_hud = find_hud(other_gray)
                        look.hud(other_hud, t, tile.w, tile.h, frame, other_gray.shape[1], other)
                        if (other_hud is None or not other_hud.legible()
                                or not other_hud.full_scale(other_gray.shape[1])):
                            continue
                        obs = read_tile(t, tile.id, other_gray, other_hud, area=other)
                        if obs is not None:
                            gray, hud, area = other_gray, other_hud, other
                            break
                if obs is not None:
                    self.geometry[key] = hud
                    self.areas[key] = area
                    self.observations.append(obs)
                    block, meta = icon_block(gray, hud)
                    self.blocks.append(block)
                    self.block_meta.append(meta)
            if self.on_progress is not None:
                self.on_progress(min(100.0, 100 * (t - lo) / max(1e-6, hi - lo)), "bans")
        return look


def _clock(seconds: float) -> str:
    from .video import format_time

    return format_time(seconds)


@dataclass
class _Look:
    """O que foi visto numa escolha de operador: para o bans/leitura.txt e as fotos.
    Só observa; não muda nenhuma leitura."""

    photo: bool = False
    photo_at: float = 0.0
    frames: int = 0
    reads: int = 0
    tiles: Counter = field(default_factory=Counter)       # (largura, altura) -> telas vistas
    best: tuple | None = None          # (nota do HUD, segundo, largura, altura, escala relativa, nota mínima, área do HUD)
    best_frame: np.ndarray | None = None
    fixed: tuple | None = None         # (segundo, quadro) mais perto de photo_at

    def frame(self, t: float, frame: np.ndarray) -> None:
        self.frames += 1
        if self.photo and (self.fixed is None or abs(t - self.photo_at) < abs(self.fixed[0] - self.photo_at)):
            self.fixed = (t, frame.copy())

    def hud(self, hud: Hud | None, t: float, w: int, h: int, frame: np.ndarray, gray_w: int | None = None,
            area: tuple[float, float] = HUD_AREAS[0]) -> None:
        """``w`` x ``h``: a tela no vídeo; ``gray_w``: a largura em que foi lida (reduzida ou não);
        ``area``: a área do HUD em que foi procurado (``HUD_AREAS``)."""
        if hud is None or (self.best is not None and hud.margin() <= self.best[0] - self.best[5]):
            return
        self.best = (hud.score, t, w, h, hud.k * REF_W / (gray_w or w), hud.need(), tuple(area))
        if self.photo:
            self.best_frame = frame.copy()

    def sizes(self) -> str:
        """Telas por tamanho, por quadro: "5x 416x232, 2x 212x118 (pequena demais)". O tamanho
        varia 1-2 px de um quadro para outro: tamanhos a menos de ~8 px contam juntos."""
        groups: dict[tuple[int, int], Counter] = defaultdict(Counter)
        for (w, h), n in self.tiles.items():
            groups[(round(w / 8), round(h / 8))][(w, h)] += n
        parts = []
        for sizes in sorted(groups.values(), key=lambda c: -max(w for w, _ in c)):
            (w, h), _ = sizes.most_common(1)[0]
            per_frame = sum(sizes.values()) / max(1, self.frames)
            count = f"{per_frame:.0f}x" if per_frame >= 0.5 else "às vezes"
            parts.append(f"{count} {w}x{h}" + (" (pequena demais)" if w < MIN_TILE_W else ""))
        return ", ".join(parts) or "nenhuma"

    def text(self, number: int, round_no: int, lo: float, hi: float) -> str:
        def num(x: float) -> str:
            return f"{x:.2f}".replace(".", ",")

        line = (f"Mapa {number}, escolha do round {round_no} ({_clock(lo)} a {_clock(hi)}): "
                f"{self.frames} quadros; telas: {self.sizes()}; ")
        if self.best is None:
            line += "HUD não procurado (nenhuma tela grande o bastante)"
        else:
            score, t, w, h, rel, need, area = self.best
            size = "" if rel >= FULL_SCALE else ": reduzido, não é lido"
            if area != HUD_AREAS[0]:
                size += f" (área do HUD reduzida: {100 * area[0]:.0f}% x {100 * area[1]:.0f}% da tela)"
            line += (f"melhor HUD {num(score)} (precisa de {num(need)}) em {_clock(t)}, tela {w}x{h}, "
                     f"HUD em {100 * rel:.0f}% do tamanho normal{size}")
        return line + f"; {self.reads} leitura(s)"

    def photos(self, number: int, round_no: int) -> list[tuple[str, np.ndarray]]:
        base = f"escolha_mapa{number}_round{round_no:02d}"
        out = []
        same = self.best_frame is not None and self.fixed is not None and self.best[1] == self.fixed[0]
        if self.fixed is not None and not same:
            out.append((f"{base}_{int(self.fixed[0]):05d}s.jpg", self.fixed[1]))
        if self.best_frame is not None:
            # nome com a nota do HUD nesse quadro (0-100)
            hud = max(0, round(100 * self.best[0]))
            out.append((f"{base}_{int(self.best[1]):05d}s_hud{hud:02d}.jpg", self.best_frame))
        return out


def decide_all(maps, observations: list[BanObs], reveals: list | None = None) -> None:
    """Põe em cada mapa os bans decididos pelas leituras (``match.bans``)."""
    for match, not_before in zip(maps, _map_starts(maps)):
        match.bans = decide(match, observations, reveals, not_before)
        match.reveals = list(reveals or [])     # para o link do começo do round 1 (inicio_round)


def attach_reveal_photos(maps, reveals: list, photos: list) -> None:
    """Fotos e linhas do bans/leitura.txt das telas de revelação, em cada mapa."""
    starts = _map_starts(maps)
    for match, not_before in zip(maps, starts):
        new_games = _new_game_phases(match, reveals)
        by_phase: dict[int, list] = defaultdict(list)
        for r in reveals:
            phase = reveal_phase(match, r.t, not_before)
            if phase is not None:
                by_phase[phase].append(r)
        for phase in sorted(by_phase):
            stuck = stuck_reveals(by_phase[phase])
            parked = [r for r in by_phase[phase] if (r.ours, r.theirs) in stuck]
            items = [r for r in by_phase[phase] if (r.ours, r.theirs) not in stuck]
            fmt = lambda c: ", ".join(f"{n} ({k}x)" for n, k in c)  # noqa: E731
            pairs = fmt(Counter(f"{r.ours} | {r.theirs}" for r in parked).most_common())
            parked_text = f"; tela parada, não conta: {pairs}" if parked else ""
            if not items:
                match.ban_log.append(f"Mapa {match.number}, tela de revelação do round {phase} "
                                     f"({_clock(parked[0].t)}): só tela parada, não conta: {pairs}")
                continue
            ours = Counter(r.ours for r in items).most_common(2)
            theirs = Counter(r.theirs for r in items).most_common(2)
            if not all(_reveal_counts(match, r.t, phase, new_games) for r in items):
                weak = " (a partida foi recriada neste tempo: não conta, valem os ícones)"
            elif max(k for _, k in ours) < REVEAL_MIN_READS:
                weak = " (poucas leituras: não conta)"
            else:
                weak = ""
            match.ban_log.append(f"Mapa {match.number}, tela de revelação do round {phase} "
                                 f"({_clock(items[0].t)}): nosso {fmt(ours)}; deles {fmt(theirs)}{weak}"
                                 f"{parked_text}")
    for t, kind, img in photos:
        found = next(((m, reveal_phase(m, t, nb)) for m, nb in zip(maps, starts)
                      if reveal_phase(m, t, nb) is not None), None)
        if kind == "lida" and found is not None:
            match, phase = found
            match.ban_shots.append((f"revelacao_mapa{match.number}_round{phase:02d}_{int(t):05d}s.jpg", img))
        elif maps:
            match = next((m for m in maps if _banners(m) and _banners(m)[-1][0] >= t), maps[-1])
            match.ban_shots.append((f"revelacao_{kind}_{int(t):05d}s.jpg", img))
