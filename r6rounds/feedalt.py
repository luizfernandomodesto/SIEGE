"""Segunda leitura dos nomes do kill feed (live em grade), que se adapta a cada vídeo.

Os moldes dos nomes de cada perfil (``killfeed.profiles``) foram montados com as lives de
junho a novembro e são cortados ("itz.100T", "Atom.100"). Em vídeos com outro jeito de feed
(as lives de maio: caixa escura atrás da linha, nicks "Hotancold.M80" e "Kason.SSG", texto mais
borrado; as de junho gravadas borradas; telas de outro tamanho), eles leem pouco: no FaZe 5/3, 2
leituras seguras numa tela em 250 linhas.

A segunda leitura usa os recortes das linhas em resolução cheia (``killfeed.line_crops``, o
kills_linhas.npz) e os moldes inteiros do perfil 2 ("Nome.100T"), na escala que a própria live
mostra:

1. em cada tela, a escala (``SCALES``) é a que dá mais **leituras seguras** nos recortes dela (um a
   cada ``len // SAMPLE``: de ``SAMPLE`` a ``2 * SAMPLE - 1`` fileiras, ou todas se são menos): o nome
   da frente com nota de pelo menos ``SURE_VICTIM`` como vítima, ou ``SURE_KILLER`` como quem matou, e
   ``SURE_MARGIN`` acima do segundo nome (empate: a maior folga do percentil 90, depois a maior escala);
2. a tela só ganha a segunda leitura se ela dá bem mais leituras seguras que os moldes do perfil
   da tela (``SWITCH_RATIO`` vezes mais ``SWITCH_PLUS``) e lê bem a tela (leituras seguras em pelo menos
   ``SWITCH_MIN_FRAC`` das fileiras olhadas). Na tela em que os moldes do perfil servem, a segunda
   leitura não entra (mas as regras das cópias em ``killfeed`` mudam toda live em grade: ver abaixo);
3. nas telas escolhidas, cada linha recortada ganha as notas dos 5 nomes nos recortes dela
   (``Line.alt``), e o rótulo da linha (``killfeed.label``) junta as duas leituras: uma leitura que
   não diz nada não conta; a segunda só vale com ``ALT_MARGIN`` de folga sobre o segundo nome (com
   2 recortes, a nota dela é mais otimista que a de ~6 observações); se as duas dizem coisas que
   não batem, vale a leitura inteira que passa mais da nota exigida para o papel do nome (vítima
   ``killfeed.VICTIM_MIN``, quem matou ``killfeed.KILLER_MIN``), nunca um pedaço de cada (no
   Shopify 6/4 Bank round 1, "vítima GMZ" de uma e "Spiritz matou" da outra viravam um TK que
   ninguém leu, e a kill do Spiritz sumia).

A 0.17.35 também mudou as cópias do kill feed (``killfeed.events`` e ``_continues``: a linha velha
achada de novo dentro do grupo de uma kill nova, a que continua uma contada ainda com a outra viva, e
a mais nova das que somem juntas). Elas valem em toda live em grade, com ou sem a segunda leitura:
nas leituras antigas e nas lives sem recortes o resultado também muda (nos 35 lotes sem a segunda
leitura, contra a 0.17.34: treino Kills +7 e rounds de kills +7, nenhuma célula de certa para errada; e
32 rounds de treino sem gabarito de kills com 1 kill a menos, vários deles 6 -> 5).

Nos 35 lotes conferidos contra a 0.17.34 (19/12, espelho do dia, com as regras de ``killfeed`` da
0.17.35: o 'YOU' fora da segunda leitura, a linha física lida com ela, as cópias e o rótulo fraco que
perde para as outras telas): treino Kills +39/-3, Died +16/-2, 1º duelo +60, de certa para errada só 5
células de uma live com o gabarito em dúvida (SSG 8/30 Chalet r4/r6); prova cega Kills +40/-3, Died +15,
1º duelo +13. A segunda leitura vai para o leituras.json.gz (``"segunda_leitura"``); as leituras antigas
a ganham pelos recortes (``add_to_readings``).
"""
from __future__ import annotations

import copy
import functools
from pathlib import Path

import cv2
import numpy as np

from . import killfeed as kf

# a leitura pela rede (0.17.46): a fileira inteira (NET_H x NET_W na escala 11/passo, alinhada no fim da fileira) dá as
# probabilidades de quem matou e da vítima (5 nomes + outro)
NET_FILE = Path(__file__).resolve().parent / "assets" / "leitor_linhas.onnx"
NET_TAG = "rede-c4"     # a rede que leu a KEY ("rede" da segunda leitura): a KEY sem ela é refeita (``add_to_readings``)
NET_H, NET_W = 17, 216
NET_SURE_V, NET_SURE_K, NET_MARGIN = 0.75, 0.70, 0.08
NET_LINE_SURE = 0.70   # a linha que a rede não lê com isto (quem matou e vítima, média dos recortes) fica com a leitura de moldes da tela
NET_NAMES = ("Atom", "GMZ", "Hotancold", "Kason", "Spiritz")   # as 5 primeiras saídas da rede (a 6ª é "outro")
LEFT_KEY = "saiu"      # quem saiu do jogo ("X has left the game", ``who_left``), desde a 0.17.48
LEFT_SHIFTS = (-9, -5, -2, 1)    # onde o fim do nome cai, em px a partir do fim da fileira
LEFT_MIN = 0.20        # nota mínima do nome de quem saiu, só entre os nossos ...
LEFT_APART = 2.0       # ... e quantas vezes a do segundo nome nosso
JOIN_KEY = "emendas_lidas"   # a segunda metade das linhas que duraram mais que uma vida (``joined_reading``), desde a 0.17.53
JOIN_SEEN = 0.30       # a nota de um nome nosso, numa das metades, para a linha ir para o leituras.json.gz
JOIN_TEXT = 110        # as colunas do fim da fileira (a vítima) comparadas entre as duas metades, no tamanho da rede
NET_THREADS = 2        # núcleos do ONNX Runtime (a saída é a mesma, bit a bit, com 1, 2, 4 ou todos)


@functools.lru_cache(maxsize=1)
def _net():
    """A sessão do ONNX Runtime com a rede; None sem o arquivo ou sem o ONNX Runtime (a leitura fica só com os
    moldes)."""
    try:
        import onnxruntime as ort

        options = ort.SessionOptions()
        options.intra_op_num_threads = NET_THREADS
        options.inter_op_num_threads = 1
        return ort.InferenceSession(str(NET_FILE), options, providers=["CPUExecutionProvider"])
    except Exception:
        return None


def _net_input(crop: np.ndarray, pitch: float) -> np.ndarray:
    """O recorte como a rede o lê: na escala 11/passo, NET_H x NET_W alinhado no fim da fileira (``_X0 + ROW_LEFT``),
    com a borda repetida onde o recorte acaba, normalizado (média 0, desvio 1)."""
    f = 11.0 / pitch if pitch else 1.0
    im = crop
    if abs(f - 1) > 0.02:
        im = cv2.resize(im, None, fx=f, fy=f, interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_LINEAR)
    cy = int(round((CROP_SHAPE[0] / 2) * f)); xr = int(round((_X0 + kf.ROW_LEFT) * f))
    pad = 40
    big = cv2.copyMakeBorder(im, pad, pad, pad, pad, cv2.BORDER_REPLICATE)
    y0, x0 = cy - 8 + pad, xr - (NET_W - 4) + pad
    x = big[y0:y0 + NET_H, x0:x0 + NET_W].astype(np.float32)
    return (x - x.mean()) / (x.std() + 1e-3)


def net_probs(crops: list, pitch: float) -> tuple[np.ndarray, np.ndarray] | None:
    """(quem matou, vítima): probabilidades (n, 6) da rede nos recortes; None sem a rede."""
    sess = _net()
    if sess is None or not crops:
        return None
    x = np.stack([_net_input(c, pitch) for c in crops])[:, None].astype(np.float32)
    ks, vs = [], []
    for a in range(0, len(x), 256):
        k, v = sess.run(None, {"x": x[a:a + 256]})
        ks.append(k); vs.append(v)
    def soft(z):
        z = np.concatenate(z); z = np.exp(z - z.max(axis=1, keepdims=True)); return z / z.sum(axis=1, keepdims=True)
    return soft(ks), soft(vs)


def net_sure(pk: np.ndarray, pv: np.ndarray) -> int:
    """Leituras seguras da rede: o nome da frente (sem o 'outro') com NET_SURE_* e NET_MARGIN acima de todo o resto."""
    def sure(p, need):
        top = p[:, :5].max(axis=1); arg = p[:, :5].argmax(axis=1)
        rest = p.copy(); rest[np.arange(len(p)), arg] = -1
        return (top >= need) & (top - rest.max(axis=1) >= NET_MARGIN)
    return int(sure(pv, NET_SURE_V).sum() + sure(pk, NET_SURE_K).sum())

KEY = "segunda_leitura"
# a leitura com os nicks aprendidos dos rótulos (``labeled_reading``), a partir da 0.17.43 (None: sem recortes ou
# sem tela com perfil)
LBL_KEY = "leitura_rotulada"
CANON = 2                       # o perfil com os moldes inteiros ("Nome.100T")
SCALES = tuple(float(s) for s in np.round(np.arange(0.70, 1.13, 0.02), 2))
SAMPLE = 250                    # recortes de cada tela olhados para a escala (passo len // SAMPLE: até 2 * SAMPLE - 1)
SURE_VICTIM, SURE_KILLER, SURE_MARGIN = 0.75, 0.70, 0.08
SWITCH_RATIO, SWITCH_PLUS = 1.2, 3
HEIR_PLUS = 1                   # ... na tela de régua herdada de uma tela que já usa a rede (0.17.60)
# e só na tela que ela lê bem: leituras seguras em pelo menos SWITCH_MIN_FRAC das fileiras olhadas. Numa tela
# que as duas leituras leem mal (FaZe 5/3 tela 1: 5 -> 11 seguras em 280), a troca é cara ou coroa: lá a
# segunda leitura lia a kill do Atom de novo, numa linha rastreada de novo quando a faixa "DROPPED THE
# DEFUSER" sumiu, e a kill contava duas vezes
SWITCH_MIN_FRAC = 0.045
ALT_MARGIN = 0.05
# o sufixo ".100T" dos moldes inteiros: as últimas TAG_W colunas são iguais nos 5 nomes. Nick com outra
# tag ("Kason.SSG", "Hotancold.M80") é lido pelo molde sem elas, nome por nome, quando o molde cortado
# lê o nome com segurança em pelo menos TAG_MIN linhas e, nelas, o inteiro fica (na mediana) TAG_DROP
# abaixo dele ("Kason.SSG" no FaZe 5/3: 0,28; "Spiritz.100T" borrado: 0,12)
TAG_W, TAG_MIN, TAG_DROP = 17, 5, 0.20
# o nick aprendido do vídeo casa melhor com tudo (é a média de recortes reais): a nota dele tem esse
# desconto, como vítima e como quem matou (Tryout 5/5 tela 2: Kason de verdade 0,86-0,98 como vítima,
# outro nome do time no máximo 0,78)
LEARNED_OFF = (0.10, 0.15)
# a vítima é a última palavra da linha: o nick aprendido (cortado no fim da fileira) só vale como
# vítima se acaba até LEARNED_END px antes do fim da fileira (na linha curta, quem matou cai na
# faixa da vítima: "Kason.SSG [pistola] Stompn.G2", Tryout 5/5 Consulate r9)
LEARNED_END = 3
# os nicks aprendidos dos rótulos (``labeled_names``): a linha da morte nascida de LBL_BEFORE s antes a LBL_AFTER s
# depois da hora dela; pelo menos LBL_MIN linhas do jogador na tela
LBL_BEFORE, LBL_AFTER, LBL_MIN = 1.0, 2.0, 4
# o vão antes de uma palavra: INK_RUN colunas com contraste abaixo de INK_LOW, depois de INK_TXT colunas de texto
INK_LOW, INK_RUN, INK_TXT = 70.0, 3, 8
# quem matou pelo nick aprendido acaba de KILLER_GAP[1] a KILLER_GAP[0] px antes do começo da vítima (``obs_scores``)
KILLER_GAP = (15, 60)
CROP_SHAPE = (kf.ROW_H + 2 * kf.CROP_PAD, kf.CROP_LEFT + kf.CROP_RIGHT + 2 * kf.CROP_PAD)
_Y0 = kf.CROP_PAD                                       # a fileira da leitura dentro do recorte
_X0 = kf.CROP_LEFT + kf.CROP_PAD - kf.ROW_LEFT
_W = kf.ROW_LEFT + kf.ROW_RIGHT


def scaled(p: kf.Profile, s: float) -> kf.Profile:
    """O perfil com os moldes (nomes e 'YOU') na escala ``s``."""
    q = copy.copy(p)
    mode = cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR

    def f(t):
        return cv2.resize(t, None, fx=s, fy=s, interpolation=mode)

    q.names = {w: f(t) for w, t in p.names.items()}
    q.you = f(p.you)
    return q


def untagged(p: kf.Profile, names) -> kf.Profile:
    """O perfil (já na escala) com os moldes de names sem o sufixo da tag."""
    q = copy.copy(p)
    q.names = dict(p.names)
    for w in names:
        t = p.names[w]
        cut = max(1, t.shape[1] - int(round(TAG_W * t.shape[0] / 11.0)))
        q.names[w] = t[:, :cut]
    return q


def _best_xy(img: np.ndarray, tpl: np.ndarray) -> tuple[float, int, int]:
    if img.shape[0] < tpl.shape[0] or img.shape[1] < tpl.shape[1]:
        return 0.0, 0, 0
    _, v, _, loc = cv2.minMaxLoc(cv2.matchTemplate(img, tpl, cv2.TM_CCOEFF_NORMED))
    return float(v), int(loc[0]), int(loc[1])


def learned_names(rows: list[np.ndarray], full: kf.Profile) -> dict[str, np.ndarray]:
    """Os nicks que, nesta tela, aparecem com outra tag, aprendidos do próprio vídeo: o molde sem a
    tag lê o nome com segurança como vítima (como em ``sure_reads``) em pelo menos ``TAG_MIN``
    linhas, e nelas o molde inteiro fica, na mediana, ``TAG_DROP`` abaixo do cortado. O nick
    (nome e a tag desta live, da largura do molde inteiro) é a média dessas vítimas.

    A fileira em que quem matou é lido com segurança como um dos nossos pelos moldes inteiros (nota de
    ``SURE_KILLER`` e folga de ``SURE_MARGIN``) não ensina: a vítima ali é adversário (ou fogo amigo), e um
    adversário de nick parecido com o nosso ("Atom.100T -> Kason<outra tag>") viraria o nosso na tela."""
    cut = untagged(full, kf.NAMES)
    names = list(kf.NAMES)
    hits = {w: [] for w in names}
    for r in rows:
        part = r[:, kf.VICTIM_X:]
        c = [_best_xy(part, cut.names[w]) for w in names]
        cs = sorted(x[0] for x in c)
        if cs[-1] < SURE_VICTIM or cs[-1] - cs[-2] < SURE_MARGIN:
            continue
        ks = sorted(kf._best(r[:, :kf.KILLER_X], full.names[w])[0] for w in names)
        if ks[-1] >= SURE_KILLER and round(ks[-1] - ks[-2], 6) >= SURE_MARGIN:
            continue
        i = int(np.argmax([x[0] for x in c]))
        w = names[i]
        h, wf = full.names[w].shape
        _, x, y = c[i]
        hits[w].append((cs[-1] - kf._best(part, full.names[w])[0], part[y:y + h, x:x + wf]))
    out = {}
    for w in names:
        hw = hits[w]
        if len(hw) < TAG_MIN or float(np.median([d for d, _ in hw])) < TAG_DROP:
            continue
        # a vítima é a última palavra da linha: o nick pode passar da fileira e ficar cortado
        width = int(np.median([q.shape[1] for _, q in hw]))
        keep = [q[:, :width] for _, q in hw if q.shape[1] >= width]
        if len(keep) >= TAG_MIN and width >= cut.names[w].shape[1] + (full.names[w].shape[1] - cut.names[w].shape[1]) // 2:
            out[w] = np.mean(keep, axis=0).astype(np.float32)
    return out


def with_learned(p: kf.Profile, learned: dict[str, np.ndarray]) -> kf.Profile:
    q = copy.copy(p)
    q.names = {**p.names, **learned}
    q.learned = frozenset(learned)
    return q


def obs_scores(r: np.ndarray, p: kf.Profile, gap: bool = False) -> tuple[list[tuple], tuple]:
    """``killfeed.obs_scores`` com o desconto dos nicks aprendidos. Com ``gap`` (a leitura com os nicks rotulados,
    ``second_reading`` com ``labels``), quem matou pelo nick aprendido só é procurado onde ele pode estar: acabando de
    ``KILLER_GAP[1]`` a ``KILLER_GAP[0]`` px antes do começo da vítima (``_victim_start``; a arma fica no meio). Sem o
    começo da vítima achado, o nick aprendido não é quem matou."""
    names, you = kf.obs_scores(r, p)
    lw = getattr(p, "learned", frozenset())
    xv0 = _victim_start(r) if gap and lw else None
    out = []
    for w, (v, vok, k, kok) in zip(kf.NAMES, names):
        if w in lw:
            tpl = p.names[w]
            xv = kf._best(r[:, kf.VICTIM_X:], tpl)[1]
            last = kf.VICTIM_X + xv + tpl.shape[1] >= r.shape[1] - LEARNED_END
            if gap:
                k, kok = 0.0, False
                if xv0 is not None:
                    tw = tpl.shape[1]
                    a0, a1 = max(0, xv0 - KILLER_GAP[1] - tw), max(0, xv0 - KILLER_GAP[0])
                    if a1 - a0 >= tw:
                        k, xk = kf._best(r[:, a0:a1], tpl)
                        prof = kf.whiteness(r)
                        kok = kf.gap_after(prof, a0 + xk + tw - 3, kf.threshold(prof))
            v, vok, k = v - LEARNED_OFF[0], vok and last, k - LEARNED_OFF[1]
        out.append((v, vok, k, kok))
    return out, you


def _victim_start(r: np.ndarray) -> int | None:
    """Onde começa a vítima (a última palavra da linha, alinhada à direita) na fileira: o vão de ``INK_RUN`` colunas
    de pouco contraste (< ``INK_LOW``) antes de pelo menos ``INK_TXT`` colunas de texto, procurado do fim da tinta
    para a esquerda até 20 px antes de ``killfeed.VICTIM_X``. None sem ele."""
    ink = r.max(axis=0) - r.min(axis=0)
    x1 = len(ink)
    while x1 > kf.VICTIM_X and ink[x1 - 1] < INK_LOW:
        x1 -= 1
    x, run, txt = x1 - 1, 0, 0
    while x >= kf.VICTIM_X - 20:
        if ink[x] < INK_LOW:
            run += 1
            if run >= INK_RUN and txt >= INK_TXT:
                return x + run
        else:
            run, txt = 0, txt + 1
        x -= 1
    return None


def _nick_template(rows: np.ndarray) -> np.ndarray | None:
    """O nick da vítima na mediana das fileiras rotuladas (``rows``): alinhado à direita, do fim da tinta até o vão de
    ``INK_RUN`` colunas antes dele (depois de ``INK_TXT`` colunas de texto); as 11 fileiras (a altura dos moldes) com
    mais tinta. None se o vão não aparece."""
    med = np.median(rows, axis=0)
    ink = med.max(axis=0) - med.min(axis=0)
    x1 = len(ink)
    while x1 > kf.VICTIM_X and ink[x1 - 1] < INK_LOW:
        x1 -= 1
    x, run, txt = x1 - 1, 0, 0
    while x >= kf.VICTIM_X:
        if ink[x] < INK_LOW:
            run += 1
            if run >= INK_RUN and txt >= INK_TXT:
                break
        else:
            run, txt = 0, txt + 1
        x -= 1
    if x < kf.VICTIM_X:
        return None
    x0 = x + run
    tpl = med[:, max(0, x0 - 1):min(len(ink), x1 + 1)]
    h = 11
    rink = tpl.max(axis=1) - tpl.min(axis=1)
    y = int(np.argmax([rink[i:i + h].sum() for i in range(tpl.shape[0] - h + 1)]))
    return tpl[y:y + h].astype(np.float32)


def labeled_names(kills: dict, labels: list, crops: dict) -> dict[int, dict[str, np.ndarray]]:
    """{tela: {jogador: molde}}: o nick de cada um dos nossos nesta live, aprendido das linhas da morte dele.

    ``labels``: [(jogador, hora)] das mortes nossas já decididas (``labels_of``: as do feed e as dos ícones da barra
    de cima). Em cada tela, a linha da morte é a única nascida de ``LBL_BEFORE`` s antes a ``LBL_AFTER`` s depois da
    hora (duas ou nenhuma: a tela não ensina); a linha que dois rótulos diferentes pegam não ensina. O molde do
    jogador numa tela é o nick da vítima na mediana dos recortes das linhas dele (``_nick_template``), com pelo menos
    ``LBL_MIN`` linhas e 12 px de largura."""
    lines = kills.get("linhas", [])
    by_tile: dict[int, list] = {}
    for i, ln in enumerate(lines):
        if ln.get("obs"):
            by_tile.setdefault(ln["tela"], []).append((ln["obs"][0][0], i))
    lab: dict[int, str | None] = {}
    for w, t in labels:
        for items in by_tile.values():
            near = [j for bj, j in items if t - LBL_BEFORE <= bj <= t + LBL_AFTER]
            if len(near) == 1:
                i = near[0]
                lab[i] = w if lab.get(i, w) == w else None
    rows: dict[tuple, list] = {}
    nlines: dict[tuple, set] = {}
    for j in range(len(crops["recortes"])):
        i = int(crops["linha"][j])
        w = lab.get(i)
        if w is None or i >= len(lines):
            continue
        key = (lines[i]["tela"], w)
        rows.setdefault(key, []).append(_row(crops["recortes"][j]))
        nlines.setdefault(key, set()).add(i)
    out: dict[int, dict[str, np.ndarray]] = {}
    for (t, w), rs in rows.items():
        if len(nlines[(t, w)]) < LBL_MIN:
            continue
        tpl = _nick_template(np.array(rs))
        if tpl is not None and tpl.shape[1] >= 12:
            out.setdefault(t, {})[w] = tpl
    return out


def _row(crop: np.ndarray) -> np.ndarray:
    """A fileira da leitura (``killfeed.obs_scores``) dentro do recorte da linha."""
    if crop.shape != CROP_SHAPE:
        crop = cv2.resize(crop, CROP_SHAPE[::-1], interpolation=cv2.INTER_AREA)
    return crop[_Y0:_Y0 + kf.ROW_H, _X0:_X0 + _W].astype(np.float32)


def sure_reads(rows: list[np.ndarray], p: kf.Profile) -> tuple[int, float]:
    """(leituras seguras, folga): quantas fileiras têm um nome seguro como vítima e como quem matou
    (cada uma conta uma vez), e a soma dos percentis 90 da folga do 1º nome sobre o 2º.

    O nick aprendido (``learned_names``) conta aqui com a nota cheia, sem o desconto ``LEARNED_OFF`` nem
    ``LEARNED_END`` de ``obs_scores``: medido nas 4 lives de treino com nick aprendido (19/12), com o desconto
    também na escolha da troca 3 das 5 telas deixavam de trocar e ficava pior (rounds de kills certos 17 -> 15
    de 60, 1º duelo 132 -> 127 de 168; o resto igual). O desconto vale só nas notas da linha."""
    tpls = list(p.names.values())
    v = np.array([[kf._best(r[:, kf.VICTIM_X:], t)[0] for t in tpls] for r in rows])
    k = np.array([[kf._best(r[:, :kf.KILLER_X], t)[0] for t in tpls] for r in rows])
    sv, sk = np.sort(v, axis=1), np.sort(k, axis=1)
    dv, dk = sv[:, -1] - sv[:, -2], sk[:, -1] - sk[:, -2]
    margin = float(np.percentile(dv, 90) + np.percentile(dk, 90))
    sure = int(np.sum((sv[:, -1] >= SURE_VICTIM) & (dv >= SURE_MARGIN))
               + np.sum((sk[:, -1] >= SURE_KILLER) & (dk >= SURE_MARGIN)))
    return sure, margin


def _flat(names: list[tuple], you: tuple, t: float, pos: int) -> list:
    """Uma observação como no leituras.json.gz (``Line.to_dict``)."""
    vals = [round(float(t), 2), int(pos)]
    for v, vok, k, kok in names:
        vals += [round(float(v), 3), int(vok), round(float(k), 3), int(kok)]
    v, vw, k, kw = you
    return vals + [round(float(v), 3), int(vw), round(float(k), 3), int(kw)]


def second_reading(kills: dict, crops: dict | None, labels: list | None = None, net: bool = False) -> dict | None:
    """A segunda leitura de uma live em grade: ``{"telas": {tela: {"perfil", "escala", "seguras":
    [do perfil, da segunda], "usa"}}, "linhas": {índice da linha: [observações]}}`` (só as linhas
    recortadas das telas que a usam). None sem recortes ou sem tela com perfil.

    Com ``labels`` (as mortes já decididas, ``labels_of``), a leitura com os nicks aprendidos de cada tela
    (``labeled_names``): na tela com nick rotulado, o perfil dela (o da segunda leitura, se ela já usa, senão os moldes
    inteiros na escala dela) ganha os nicks (``with_learned``) e a tela passa a usá-lo se ele dá bem mais leituras
    seguras que a melhor das duas leituras de antes (``SWITCH_RATIO`` vezes mais ``SWITCH_PLUS``, e
    ``SWITCH_MIN_FRAC`` das fileiras); a tela ganha "rotulados" e "seguras_rot". As linhas são lidas com ``gap`` em
    ``obs_scores``.

    Com ``net`` (a leitura de ``KEY`` desde a 0.17.46), a tela também pode passar a usar a rede (``net_probs``):
    com ``SWITCH_RATIO`` vezes mais ``SWITCH_PLUS`` leituras seguras dela (``net_sure``) que a melhor das leituras de
    moldes, e ``SWITCH_MIN_FRAC`` das fileiras (a tela ganha "seguras_rede" e "usa_rede"). (0.17.60) A tela que herdou a régua
    de outra ("regua_herdada") tem o feed do mesmo jogador, e a rede já se provou naquela: basta uma leitura segura (HEIR_PLUS).
    A tela em foco no Discord por 7 s mostra 1 ou 2 linhas, e não chegava às SWITCH_PLUS. Cada linha dessa tela fica
    com a rede no papel que ela lê com ``NET_LINE_SURE`` (média dos recortes) e sem nome no outro; com nenhum nome
    nosso lido com isso, ou com um dos papéis sem leitura, a linha fica com a leitura de moldes que a tela tinha (sem
    ela, a linha que a rede não lê em nenhum papel fica sem a segunda leitura). A saída ganha "rede" (``NET_TAG``),
    "linhas_rede" (as linhas lidas pela rede) e "rede_media" (as probabilidades médias de cada linha das telas com a
    rede: quem matou e vítima, na ordem de ``killfeed.NAMES``)."""
    if crops is None or not len(crops.get("recortes", ())):
        return None
    prof = {int(t["tela"]): int(t["perfil"]) for t in kills.get("telas", []) if t.get("perfil") is not None}
    tela, obs, linha, rec = crops["tela"], crops["obs"], crops["linha"], crops["recortes"]
    tiles = sorted({int(t) for t in tela} & set(prof))
    if not tiles:
        return None
    ps = kf.profiles()
    canon = ps[CANON]
    out_tiles: dict[str, dict] = {}
    use: dict[int, kf.Profile] = {}
    for t in tiles:
        idx = [j for j in range(len(rec)) if tela[j] == t and obs[j] == 1]
        if not idx:
            continue
        idx = idx[::max(1, len(idx) // SAMPLE)]
        rows = [_row(rec[j]) for j in idx]
        own = sure_reads(rows, ps[prof[t]])
        best = max((*sure_reads(rows, scaled(canon, s)), s) for s in SCALES)
        full = scaled(canon, best[2])
        learned = learned_names(rows, full)
        tagless = sorted(learned)
        p = with_learned(full, learned)
        sure = sure_reads(rows, p)[0] if tagless else best[0]
        on = sure >= SWITCH_RATIO * own[0] + SWITCH_PLUS and sure >= SWITCH_MIN_FRAC * len(rows)
        out_tiles[str(t)] = {"perfil": prof[t], "escala": best[2], "seguras": [own[0], sure], "usa": bool(on),
                             "sem_tag": tagless}
        if on:
            use[t] = p
    if labels is not None:
        lab = labeled_names(kills, labels, crops)
        for t in tiles:
            if t not in lab or str(t) not in out_tiles:
                continue
            info = out_tiles[str(t)]
            base = use.get(t) or scaled(canon, info["escala"])
            p = with_learned(base, lab[t])
            p.learned = frozenset(getattr(base, "learned", frozenset())) | frozenset(lab[t])
            idx = [j for j in range(len(rec)) if tela[j] == t and obs[j] == 1]
            idx = idx[::max(1, len(idx) // SAMPLE)]
            sure = sure_reads([_row(rec[j]) for j in idx], p)[0]
            info["rotulados"] = sorted(lab[t])
            info["seguras_rot"] = sure
            if sure >= SWITCH_RATIO * max(info["seguras"]) + SWITCH_PLUS and sure >= SWITCH_MIN_FRAC * len(idx):
                info["usa"] = info["usa_rot"] = True
                use[t] = p
    pitch = {int(t["tela"]): float(t["geometria"][2]) for t in kills.get("telas", []) if t.get("geometria")}
    netp: dict[int, tuple] = {}
    prev: dict[int, object] = {}       # a segunda leitura de moldes que a tela tinha antes da rede
    net_lines: list[int] = []
    if net and _net() is not None:
        heir = {int(t["tela"]): int(t["regua_herdada"][0]) for t in kills.get("telas", []) if t.get("regua_herdada")}
        for t in sorted(tiles, key=lambda t: t in heir):
            info = out_tiles.get(str(t))
            if info is None or t not in pitch:
                continue
            idx = [j for j in range(len(rec)) if tela[j] == t and obs[j] == 1]
            idx = idx[::max(1, len(idx) // SAMPLE)]
            pr = net_probs([rec[j] for j in idx], pitch[t])
            if pr is None:
                continue
            sure = net_sure(*pr)
            info["seguras_rede"] = sure
            before = max(info["seguras"] + [info.get("seguras_rot", 0)])
            plus = HEIR_PLUS if out_tiles.get(str(heir.get(t)), {}).get("usa_rede") else SWITCH_PLUS
            if sure >= SWITCH_RATIO * before + plus and sure >= SWITCH_MIN_FRAC * len(idx):
                info["usa"] = info["usa_rede"] = True
                prev[t] = use.get(t)
                use[t] = "rede"
        for t in [t for t, p in use.items() if p == "rede"]:
            js = [j for j in range(len(rec)) if tela[j] == t]
            pk, pv = net_probs([rec[j] for j in js], pitch[t])
            for n, j in enumerate(js):
                netp[j] = (pk[n], pv[n])
    by_line: dict[int, dict[int, int]] = {}
    for j in range(len(rec)):
        by_line.setdefault(int(linha[j]), {})[int(obs[j])] = j
    out_lines: dict[str, list] = {}
    net_mean: dict[str, list] = {}
    for i, ln in enumerate(kills.get("linhas", [])):
        p = use.get(ln.get("tela"))
        if p == "rede" and i in by_line:
            js = [j for k, j in sorted(by_line[i].items()) if k < len(ln.get("obs") or [])]
            if js:
                mk = np.mean([netp[j][0] for j in js], axis=0); mv = np.mean([netp[j][1] for j in js], axis=0)
                net_mean[str(i)] = [round(float(mk[NET_NAMES.index(n)]), 3) for n in kf.NAMES] + \
                                   [round(float(mv[NET_NAMES.index(n)]), 3) for n in kf.NAMES]
        if p is None or i not in by_line or not ln.get("obs"):
            continue
        mute = (False, False)
        if p == "rede":
            js = [j for k, j in sorted(by_line[i].items()) if k < len(ln["obs"])]
            ck = float(np.mean([netp[j][0].max() for j in js])) if js else 0.0
            cv = float(np.mean([netp[j][1].max() for j in js])) if js else 0.0
            # o papel que a rede não lê com certeza fica sem nome nosso (quem matou: a vítima de uma kill nossa é o
            # nick do adversário, que ela lê com menos certeza, e isso não tira a kill)
            mute = (ck < NET_LINE_SURE, cv < NET_LINE_SURE)
            # nome nosso que a rede lê na linha (média dos recortes, sem o "outro"): sem nenhum, a linha fica com a
            # leitura de moldes que a tela tinha (a rede só soma: SSG 5/4 Chalet round 3, "Hotancold.M80 -> ..." na
            # tela 5 lida pelos moldes e não pela rede)
            named = max(float(np.mean([netp[j][0][:5].max() for j in js])) if js else 0.0,
                        float(np.mean([netp[j][1][:5].max() for j in js])) if js else 0.0) >= NET_LINE_SURE
            if not named and prev.get(ln.get("tela")) is not None:
                mute = (True, True)
            # a rede só fala com certeza: a linha que ela não lê inteira fica com a leitura de moldes que a tela tinha;
            # sem ela, o papel que a rede não lê fica sem nome, e a linha que ela não lê em nenhum papel fica sem a
            # segunda leitura (a mensagem "Friendly Fire is now active" lida como "Hotancold" 0,61 na Tryout 5/5
            # Fortress round 12)
            if any(mute) and prev.get(ln.get("tela")) is not None:
                p = prev[ln.get("tela")]
            elif all(mute):
                continue
            else:
                net_lines.append(i)
        new = []
        for k, j in sorted(by_line[i].items()):
            if k >= len(ln["obs"]):
                continue
            o = ln["obs"][k]
            if p == "rede":
                pk, pv = netp[j]
                names = [(0.0 if mute[1] else float(pv[q]), True, 0.0 if mute[0] else float(pk[q]), True)
                         for q in (NET_NAMES.index(n) for n in kf.NAMES)]
                you = (0.0, False, 0.0, False)
            else:
                names, you = obs_scores(_row(rec[j]), p, gap=labels is not None)
            new.append(_flat(names, you, o[0], o[1]))
        if new:
            out_lines[str(i)] = new
    out = {"telas": out_tiles, "linhas": out_lines}
    if net and _net() is not None:
        out["rede"] = NET_TAG
    if net_lines:
        out["linhas_rede"] = net_lines
    if net_mean:
        out["rede_media"] = net_mean
    if net and _net() is not None:
        # a rede em todas as telas com a régua (0.17.48): uma leitura à parte, que só confirma (ÚLTIMA-C)
        every: dict[str, list] = {}
        for t in sorted({int(x) for x in tela}):
            if t not in pitch:
                continue
            js = [j for j in range(len(rec)) if tela[j] == t]
            if use.get(t) == "rede" and all(j in netp for j in js):
                pk, pv = np.array([netp[j][0] for j in js]), np.array([netp[j][1] for j in js])
            else:
                pr = net_probs([rec[j] for j in js], pitch[t])
                if pr is None:
                    continue
                pk, pv = pr
            of: dict[int, list[int]] = {}
            for n, j in enumerate(js):
                of.setdefault(int(linha[j]), []).append(n)
            for i, ns in of.items():
                mk, mv = pk[ns].mean(axis=0), pv[ns].mean(axis=0)
                every[str(i)] = [round(float(mk[NET_NAMES.index(n)]), 3) for n in kf.NAMES] +                                 [round(float(mv[NET_NAMES.index(n)]), 3) for n in kf.NAMES]
        if every:
            out["rede_todas"] = every
    return out


def labels_of(maps) -> list[tuple[str, float]]:
    """Os rótulos dos nicks aprendidos: (jogador, hora) das mortes nossas decididas pelo feed (sem as do LATE, cuja
    hora é a de quando a tela achou a linha de novo) e das vistas pelos ícones da barra (``RoundKills.icon_seen``)."""
    out = []
    for m in maps:
        for ev in m.rounds:
            rk = getattr(ev, "kills", None)
            if rk is None:
                continue
            out += [(e.who, e.t) for e in rk.events if e.kind == "morte" and not e.late]
            out += list(rk.icon_seen)
    return out


def extra_events(maps, labeled: dict | None) -> list[kf.FeedEvent]:
    """O que a leitura com os nicks aprendidos (``labeled``) decidiu nos mapas ``maps`` e pode completar a de sempre
    (``killfeed._add_extra``): as mortes (sem as da LATE) e as kills pelas linhas (sem as da LATE, da ÚLTIMA-F e da
    CONTA-F) em que quem matou foi lido pelo nick aprendido dele em pelo menos uma tela (``_learned_tiles``): a kill
    que um molde de sempre deu só porque o nick aprendido de outro perdeu a nota não vale (SSG 5/4 Bank round 5, a
    linha "Atom.100T -> Rival.SSG" lida "Kason" pelo molde inteiro em 2 telas, sem o Kason aprendido nelas)."""
    learned = _learned_tiles(labeled)
    out = []
    for m in maps:
        for ev in m.rounds:
            rk = getattr(ev, "kills", None)
            if rk is None:
                continue
            out += [e for e in rk.events
                    if (e.kind == "kill" and not (e.late or e.last or e.filled)
                        and any(ln.tile in learned.get(e.who, ()) for ln in e.lines))
                    or (e.kind == "morte" and not e.late)]
    return out


def rename_events(maps, labeled: dict | None) -> list:
    """Os eventos da decisão com a leitura ``labeled`` (sem LATE, ÚLTIMA-F, CONTA-F) que podem trocar o nome de um
    evento da decisão de sempre (``killfeed._rename``): [(evento, quantas telas dele leem o nome pelo nick aprendido,
    [(tipo, nome, hora) de todos os eventos do round])]. A kill só com o nick aprendido de quem matou em alguma tela."""
    learned = _learned_tiles(labeled)
    out = []
    for m in maps:
        for ev in m.rounds:
            rk = getattr(ev, "kills", None)
            if rk is None:
                continue
            every = [(x.kind, x.who, x.t) for x in rk.events if not (x.late and x.lines and x.t < min(ln.birth for ln in x.lines) - 0.01)]
            for e in rk.events:
                if e.late or e.last or e.filled:
                    continue
                n = sum(1 for ln in e.lines if ln.tile in learned.get(e.who, ()))
                if e.kind == "kill" and n < 1:
                    continue
                out.append((e, n, every))
    return out


def _learned_tiles(labeled: dict | None) -> dict[str, set[int]]:
    """Jogador -> as telas em que a leitura ``labeled`` o lê pelo nick aprendido: os rotulados da tela que passou a
    usá-los ("usa_rot") e os sem a tag (``learned_names``) da tela que usa a segunda leitura."""
    out: dict[str, set[int]] = {}
    for t, v in ((labeled or {}).get("telas") or {}).items():
        names = set(v.get("rotulados", ())) if v.get("usa_rot") else set()
        names |= set(v.get("sem_tag", ())) if v.get("usa") else set()
        for w in names:
            out.setdefault(w, set()).add(int(t))
    return out


def labeled_reading(kills: dict, crops: dict | None, decided) -> dict | None:
    """A leitura com os nicks aprendidos: ``second_reading`` com os rótulos de ``labels_of(decided)`` (os mapas já
    decididos com a leitura de sempre)."""
    return second_reading(kills, crops, labels=labels_of(decided))


def attach(lines: list[kf.Line], alt: dict | None) -> list[kf.Line]:
    """Põe a segunda leitura (``second_reading``) em cada linha que a tem (``Line.alt``)."""
    if alt:
        net = set(alt.get("linhas_rede") or ())
        for i, vals in (alt.get("rede_media") or {}).items():
            i = int(i)
            if 0 <= i < len(lines):
                lines[i].net_p = vals
        for i, vals in (alt.get("rede_todas") or {}).items():
            i = int(i)
            if 0 <= i < len(lines):
                lines[i].net_all = vals
        for i, vals in alt.get("linhas", {}).items():
            i = int(i)
            if 0 <= i < len(lines):
                lines[i].alt = kf.Line.from_dict({"tela": lines[i].tile, "t": lines[i].birth,
                                                  "n": lines[i].seen, "obs": vals}).obs
                lines[i].alt_net = i in net
    return lines


def who_left(kills: dict, crops: dict | None) -> dict | None:
    """Quem saiu do jogo em cada "X has left the game" (``feedmsg.left_crops``): {"rede": NET_TAG, "lista": [[hora,
    nome nosso ou None, nota]], "deles": as linhas em que um adversário morre sem kill nossa (``feeddeles.find``)}. None
    sem nenhuma das duas na live ou sem a rede. O recorte é deslocado para o nome cair no lugar
    da vítima (o fim da fileira), que a rede lê com qualquer tag; a nota é a média dos recortes e dos LEFT_SHIFTS.

    O recorte deslocado não é uma linha do feed, e a rede dá nele boa parte da nota a "outro" (de 0,20 a 0,64 nos nossos):
    só os 5 nomes nossos contam, e o melhor tem de ser LEFT_MIN e LEFT_APART vezes o segundo. Nas lives de treino (22/12,
    23 momentos vistos nos recortes), com a rede treinada sem a live: os nossos dão 0,29 a 0,77 no nome certo e no máximo
    0,04 no segundo; quem é do outro time, no máximo 0,13 num nome nosso, ou dois nomes empatados (0,46 e 0,43)."""
    from . import feeddeles, feedmsg

    if crops is None or _net() is None:
        return None
    # as linhas em que um adversário morre sem kill nossa e as saídas que o molde do feedmsg não achou (feeddeles)
    theirs, more = feeddeles.find(kills, crops, attach(kf.from_readings(kills), kills.get(KEY)))
    moments = feedmsg.left_crops(kills, crops)
    moments = sorted(moments + [m for m in more if not any(abs(m[0] - t) <= feedmsg.DT for t, _ in moments)],
                     key=lambda m: m[0])
    if not moments and not theirs:
        return None
    pitch = {int(t["tela"]): float(t["geometria"][2]) for t in kills.get("telas", []) if t.get("geometria")}
    out = []
    for t, found in moments:
        probs = []
        for i, x in found:
            crop, tile = crops["recortes"][i], int(crops["tela"][i])
            if tile not in pitch:
                continue
            f = crop.shape[1] / CROP_SHAPE[1]
            end, moved = int(round((_X0 + kf.ROW_LEFT) * f)), []
            for shift in LEFT_SHIFTS:
                to = int(round(end + shift * f))
                im = cv2.warpAffine(crop, np.float32([[1, 0, to - x], [0, 1, 0]]), crop.shape[::-1],
                                    borderMode=cv2.BORDER_REPLICATE)
                im[:, max(0, to):] = np.median(crop[:, max(0, x - 6):max(1, x)])
                moved.append(im)
            probs.append(net_probs(moved, pitch[tile])[1].mean(axis=0))
        if not probs:
            continue
        mean = np.mean(probs, axis=0)[:len(NET_NAMES)]
        second, best = np.argsort(mean)[-2:]
        who = NET_NAMES[best] if mean[best] >= max(LEFT_MIN, LEFT_APART * mean[second]) else None
        out.append([round(t, 2), who, round(float(mean[best]), 3)])
    return {"rede": NET_TAG, "lista": out, feeddeles.KEY: theirs}


def _same_text(a: np.ndarray, b: np.ndarray) -> float:
    """A semelhança (NCC) do fim de duas fileiras (a vítima), com folga de 2 px: perto de 1 é o mesmo nome."""
    a, b = a[:, -JOIN_TEXT:], b[:, -JOIN_TEXT:]
    big = cv2.copyMakeBorder(a, 1, 1, 2, 2, cv2.BORDER_REPLICATE)
    return float(cv2.matchTemplate(big, b, cv2.TM_CCOEFF_NORMED).max())


def joined_reading(kills: dict, crops: dict | None) -> dict | None:
    """A rede nas linhas que duraram mais que uma vida: {"rede": NET_TAG, "lista": [[linha, as 5 notas de quem
    matou e as 5 de vítima na segunda metade, as 10 da primeira, a semelhança da vítima entre as duas metades, os
    segundos de quadros perdidos até a segunda metade]]}. Só
    as linhas com um nome nosso (JOIN_SEEN) numa das metades; None sem recortes ou sem a rede.

    Duas kills seguidas na mesma fileira viram uma linha só no rastreio (``killfeed.CROP_OBS_AGAIN``): a 2ª só aparece na
    segunda metade, e ``killfeed._joined_kills`` a conta."""
    if crops is None or not len(crops.get("emendas", ())) or _net() is None:
        return None
    pitch = {int(t["tela"]): float(t["geometria"][2]) for t in kills.get("telas", []) if t.get("geometria")}
    raw = kills["linhas"]
    late: dict[int, list[int]] = {}
    for j, i in enumerate(crops["emenda_linha"]):
        if int(raw[i]["tela"]) in pitch:
            late.setdefault(int(i), []).append(j)
    early: dict[int, list[int]] = {i: [] for i in late}
    for j in np.nonzero(np.isin(crops["linha"], sorted(late)))[0]:
        early[int(crops["linha"][j])].append(int(j))
    out = []
    order = [NET_NAMES.index(n) for n in kf.NAMES]       # (as notas vão na ordem dos nomes do programa)
    for i in sorted(late):
        if not early[i]:
            continue
        p = pitch[int(raw[i]["tela"])]
        a, b = [crops["recortes"][j] for j in early[i]], [crops["emendas"][j] for j in late[i]]
        pk, pv = net_probs(a + b, p)
        first, second = (np.concatenate([pk[s].mean(axis=0)[order], pv[s].mean(axis=0)[order]])
                         for s in (slice(0, len(a)), slice(len(a), None)))
        if max(first.max(), second.max()) < JOIN_SEEN:
            continue
        same = max(_same_text(_net_input(x, p), _net_input(y, p)) for x in a[-2:] for y in b)
        lost = min(float(crops["emenda_t"][j]) - float(raw[i]["t"]) - int(crops["emenda_obs"][j]) * kf.JOIN_STEP_S for j in late[i])
        out.append([i, [round(float(x), 3) for x in second], [round(float(x), 3) for x in first], round(same, 3),
                    round(max(0.0, lost), 2)])
    return {"rede": NET_TAG, "lista": out}


def add_to_readings(data: dict, crops: dict | None) -> dict:
    """Leituras de antes da 0.17.35 (sem a segunda leitura), de live em grade, com os recortes do
    kills_linhas.npz: monta a segunda leitura como a análise de agora faria (para refazer e
    conferir as lives já rodadas); e as de antes da 0.17.43 ganham a leitura com os nicks aprendidos
    (``LBL_KEY``, ``labeled_reading``), com os rótulos da refação com a leitura de sempre (e a regra das cores,
    ``feedcor``, como a análise faz). As de antes da 0.17.46 (a segunda leitura sem a marca ``NET_TAG`` em "rede")
    ganham a leitura com a rede no lugar da segunda leitura, depois da leitura com os nicks aprendidos, que sai da
    leitura de moldes. Devolve ``data``."""
    from . import feeddeles

    kills = data.get("kills")
    if (kills and kills.get("linhas") and not kills.get("nota") and "ocr" not in kills
            and crops is not None):
        if KEY not in kills:
            alt = second_reading(kills, crops)
            if alt is not None:
                kills[KEY] = alt
        if LBL_KEY not in kills and "banners" in data:
            # (os rótulos saem dos rounds: só com o leituras.json.gz inteiro)
            from . import feedcor, readings

            first = copy.deepcopy(data)
            if (first["kills"].get(KEY) or {}).get("rede"):
                # (a leitura com os nicks aprendidos sai da leitura de moldes, sem a rede, como na análise)
                alt = second_reading(kills, crops)
                if alt is None:
                    first["kills"].pop(KEY, None)
                else:
                    first["kills"][KEY] = alt
            feedcor.add_to_readings(first, crops)
            lab = labeled_reading(kills, crops, readings.replay(first))
            kills[LBL_KEY] = lab
        if kills.get(KEY) is not None and kills[KEY].get("rede") != NET_TAG and _net() is not None:
            alt = second_reading(kills, crops, net=True)
            if alt is not None:
                kills[KEY] = alt
        if (kills.get(LEFT_KEY) or {}).get("rede") != NET_TAG or feeddeles.KEY not in kills[LEFT_KEY]:
            # (as da 0.17.48 não procuravam as mortes só do adversário, ``feeddeles``)
            left = who_left(kills, crops)
            if left is not None:
                kills[LEFT_KEY] = left
        if (kills.get(JOIN_KEY) or {}).get("rede") != NET_TAG:
            joined = joined_reading(kills, crops)
            if joined is not None:
                kills[JOIN_KEY] = joined
    return data


def summary(alt: dict | None) -> str:
    if not alt:
        return ""
    on = sorted((int(t), v) for t, v in alt["telas"].items() if v["usa"])
    if not on:
        return "segunda leitura dos nomes: nenhuma tela precisou (os moldes de sempre leem bem)"
    parts = [f"tela {t} (rede, {v['seguras_rede']} leituras seguras)" if v.get("usa_rede") else
             f"tela {t} (escala {v['escala']:.2f}, {v['seguras'][0]} -> {v['seguras'][1]} leituras seguras)"
             for t, v in on]
    return f"segunda leitura dos nomes em {len(on)} tela(s): {', '.join(parts)}; {len(alt['linhas'])} linha(s)"
