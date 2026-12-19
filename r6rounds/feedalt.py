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

import cv2
import numpy as np

from . import killfeed as kf

KEY = "segunda_leitura"
CANON = 2                       # o perfil com os moldes inteiros ("Nome.100T")
SCALES = tuple(float(s) for s in np.round(np.arange(0.70, 1.13, 0.02), 2))
SAMPLE = 250                    # recortes de cada tela olhados para a escala (passo len // SAMPLE: até 2 * SAMPLE - 1)
SURE_VICTIM, SURE_KILLER, SURE_MARGIN = 0.75, 0.70, 0.08
SWITCH_RATIO, SWITCH_PLUS = 1.2, 3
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


def obs_scores(r: np.ndarray, p: kf.Profile) -> tuple[list[tuple], tuple]:
    """``killfeed.obs_scores`` com o desconto dos nicks aprendidos."""
    names, you = kf.obs_scores(r, p)
    lw = getattr(p, "learned", frozenset())
    out = []
    for w, (v, vok, k, kok) in zip(kf.NAMES, names):
        if w in lw:
            tpl = p.names[w]
            xv = kf._best(r[:, kf.VICTIM_X:], tpl)[1]
            last = kf.VICTIM_X + xv + tpl.shape[1] >= r.shape[1] - LEARNED_END
            v, vok, k = v - LEARNED_OFF[0], vok and last, k - LEARNED_OFF[1]
        out.append((v, vok, k, kok))
    return out, you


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


def second_reading(kills: dict, crops: dict | None) -> dict | None:
    """A segunda leitura de uma live em grade: ``{"telas": {tela: {"perfil", "escala", "seguras":
    [do perfil, da segunda], "usa"}}, "linhas": {índice da linha: [observações]}}`` (só as linhas
    recortadas das telas que a usam). None sem recortes ou sem tela com perfil."""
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
    by_line: dict[int, dict[int, int]] = {}
    for j in range(len(rec)):
        by_line.setdefault(int(linha[j]), {})[int(obs[j])] = j
    out_lines: dict[str, list] = {}
    for i, ln in enumerate(kills.get("linhas", [])):
        p = use.get(ln.get("tela"))
        if p is None or i not in by_line or not ln.get("obs"):
            continue
        new = []
        for k, j in sorted(by_line[i].items()):
            if k >= len(ln["obs"]):
                continue
            o = ln["obs"][k]
            names, you = obs_scores(_row(rec[j]), p)
            new.append(_flat(names, you, o[0], o[1]))
        if new:
            out_lines[str(i)] = new
    return {"telas": out_tiles, "linhas": out_lines}


def attach(lines: list[kf.Line], alt: dict | None) -> list[kf.Line]:
    """Põe a segunda leitura (``second_reading``) em cada linha que a tem (``Line.alt``)."""
    if alt:
        for i, vals in alt.get("linhas", {}).items():
            i = int(i)
            if 0 <= i < len(lines):
                lines[i].alt = kf.Line.from_dict({"tela": lines[i].tile, "t": lines[i].birth,
                                                  "n": lines[i].seen, "obs": vals}).obs
    return lines


def add_to_readings(data: dict, crops: dict | None) -> dict:
    """Leituras de antes da 0.17.35 (sem a segunda leitura), de live em grade, com os recortes do
    kills_linhas.npz: monta a segunda leitura como a análise de agora faria (para refazer e
    conferir as lives já rodadas). Devolve ``data``."""
    kills = data.get("kills")
    if (kills and kills.get("linhas") and not kills.get("nota") and "ocr" not in kills
            and KEY not in kills and crops is not None):
        alt = second_reading(kills, crops)
        if alt is not None:
            kills[KEY] = alt
    return data


def summary(alt: dict | None) -> str:
    if not alt:
        return ""
    on = sorted((int(t), v) for t, v in alt["telas"].items() if v["usa"])
    if not on:
        return "segunda leitura dos nomes: nenhuma tela precisou (os moldes de sempre leem bem)"
    parts = [f"tela {t} (escala {v['escala']:.2f}, {v['seguras'][0]} -> {v['seguras'][1]} leituras seguras)"
             for t, v in on]
    return f"segunda leitura dos nomes em {len(on)} tela(s): {', '.join(parts)}; {len(alt['linhas'])} linha(s)"
