"""Regra das cores do kill feed (live em grade; ideia do analista, 18/12).

No kill feed, o texto dos nicks é branco e cada nome tem atrás uma caixinha na cor do time. Cada tela da grade é a
de um jogador, com as cores que ele escolheu: numa tela o nosso time é azul-claro e o adversário vermelho, noutra o
nosso é roxo e o adversário verde-amarelo, e o jogador as mantém de live para live. Numa tela, os dois times nunca se
misturam. Logo, um nome nosso lido numa caixinha da cor do adversário é impossível: é um nick do adversário parecido
com o nosso (FaZe 5/3 Chalet r8: "lds.FaZe" lido como "Atom" a 0,66) ou o molde casando com outra coisa.

Desde a 0.17.30, cada recorte das linhas do feed vai também em cores (``killfeed.COLOR_SCALE``, o campo "cores" do
kills_linhas.npz). A caixinha é semitransparente: com uma parede verde atrás, a caixinha roxa do nosso time fica puxada
para o verde-amarelo do adversário (DZ 12/10 Kafe r3, tela 4), e a cor sozinha erra. As duas caixinhas da mesma linha
(quem matou e quem morreu) estão sobre o mesmo fundo: a diferença entre elas é a diferença entre as cores dos times.
Para cada tela:

1. a cor de cada caixinha é o (a*, b*) do espaço Lab dos pixels mais coloridos da região do molde do nome
   (``box_color``: o texto branco não tem cor e entra na metade de baixo), nas fileiras em que o molde casou;
2. a direção do nosso time é a mediana de (caixinha nossa - caixinha do outro lado) nas leituras seguras da tela (o
   melhor nome de um papel com a nota e a folga das leituras seguras da segunda leitura, ``feedalt.SURE_*``, e o do
   outro papel sem leitura segura; a caixinha do outro lado é a do molde que mais casa nele);
3. a tela só usa a regra com a direção medida em ``MIN_SAMPLES`` linhas e de tamanho ``SEP_MIN`` ou mais;
4. numa linha, o nome nosso (cada um dos 5, como vítima e como quem matou) achado pelo molde com pelo menos
   ``READ_MIN`` num recorte tem (caixinha dele - caixinha do outro lado) projetada na direção da tela: ``P_CUT`` ou
   menos (o contrário da direção) diz que a caixinha é do adversário, e ``P_CUT`` ou mais, que é nossa. O nome perde a
   nota nesse papel em toda a linha (as observações de sempre e as da segunda leitura) quando algum recorte diz
   "adversário" e nenhum diz "nosso". O dono da tela (``killfeed.you_owners``) fica de fora: o jogo mostra o próprio
   nome de outro jeito;
5. só contam os recortes da linha na fileira de baixo do feed: o de uma fileira acima é pego com o feed rolando e
   mostra metade de cada linha;
6. na linha lida com dois nomes nossos, vetar a vítima não destrava o nome de quem matou quando outra tela lê outro
   nome nosso na mesma linha física (``attach``).

A regra só existe nas lives com os recortes em cores: nas outras, nada muda.
"""
from __future__ import annotations

import bisect
import math

import cv2
import numpy as np

from . import feedalt as fa
from . import killfeed as kf

KEY = "cores_dos_nomes"
APART = "lados_separados"   # o lado só dos recortes com as caixinhas em nomes separados (``_apart``)
READ_MIN = 0.45             # nota do molde a partir da qual a caixinha dele é olhada (abaixo, o nome não foi lido ali)
P_CUT = 0.5                 # projeção na direção da tela: -P_CUT ou menos = caixinha do adversário; P_CUT ou mais = nossa
SEP_MIN = 12.0              # tamanho mínimo (a*, b*) da direção do nosso time para a tela usar a regra
MIN_SAMPLES = 8             # linhas seguras que medem a direção, no mínimo
SIDES = ("v", "k")          # vítima, quem matou


def box_color(color: np.ndarray, x0: float, x1: float, y0: float, y1: float) -> tuple[float, float] | None:
    """O (a*, b*) da caixinha entre as colunas ``x0`` e ``x1`` e as fileiras ``y0`` e ``y1`` do recorte em cinza
    (``feedalt.CROP_SHAPE``: onde o molde do nome casou), no recorte em cores ``color`` (do mesmo pedaço da tela,
    menor): só as fileiras em cores com o meio dentro do nome (quando o feed rola, o recorte pega meia linha de cada,
    DZ 12/10 Kafe r3: "Spiritz.100T -> JGO.DZ" em cima e a caixinha do adversário da linha de baixo), e a média dos
    pixels com mais cor que a mediana deles (o texto branco não tem cor). None se a região some ou não tem cor."""
    h, w = color.shape[:2]
    k, ky = w / fa.CROP_SHAPE[1], h / fa.CROP_SHAPE[0]
    c0, c1 = int(math.ceil(x0 * k)), int(math.floor(x1 * k))
    rows = [r for r in range(h) if y0 <= (r + 0.5) / ky <= y1]
    if c1 - c0 < 2 or not rows:
        return None
    reg = np.ascontiguousarray(color[rows[0]:rows[-1] + 1, c0:c1]).reshape(-1, 1, 3)
    if not reg.any():
        return None
    lab = cv2.cvtColor(reg, cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(np.float64)
    a, b = lab[:, 1] - 128.0, lab[:, 2] - 128.0
    ch = np.hypot(a, b)
    sel = ch >= np.percentile(ch, 50)
    return round(float(a[sel].mean()), 3), round(float(b[sel].mean()), 3)


def _templates(kills: dict, crops: dict) -> dict[int, list[kf.Profile]]:
    """Os moldes com que cada tela é lida: os do perfil dela e os inteiros na escala da segunda leitura (com os
    nicks aprendidos), como em ``feedalt.second_reading``."""
    prof = {int(t["tela"]): int(t["perfil"]) for t in kills.get("telas", []) if t.get("perfil") is not None}
    alt = (kills.get(fa.KEY) or {}).get("telas", {})
    ps = kf.profiles()
    tela, obs, rec = crops["tela"], crops["obs"], crops["recortes"]
    out = {}
    for t in sorted({int(x) for x in tela} & set(prof)):
        cands = [ps[prof[t]]]
        a = alt.get(str(t))
        if a is not None:
            idx = [j for j in range(len(rec)) if tela[j] == t and obs[j] == 1]
            idx = idx[::max(1, len(idx) // fa.SAMPLE)]
            full = fa.scaled(ps[fa.CANON], a["escala"])
            cands.append(fa.with_learned(full, fa.learned_names([fa._row(rec[j]) for j in idx], full)))
        out[t] = cands
    return out


def _scan(row: np.ndarray, cands: list[kf.Profile]) -> dict[tuple[str, str], tuple]:
    """Para cada nome nosso e papel: (nota, x0, x1, y0, y1, folga sobre o 2º nome) do molde que mais casa, com x0,
    x1, y0 e y1 no recorte em cinza."""
    out = {}
    for side in SIDES:
        part = row[:, kf.VICTIM_X:] if side == "v" else row[:, :kf.KILLER_X]
        off = fa._X0 + (kf.VICTIM_X if side == "v" else 0)
        got = {}
        for w in kf.NAMES:
            best = None
            for p in cands:
                tpl = p.names[w]
                s, x, y = fa._best_xy(part, tpl)
                if best is None or s > best[0]:
                    best = (s, off + x, off + x + tpl.shape[1], fa._Y0 + y, fa._Y0 + y + tpl.shape[0])
            got[w] = best
        sc = sorted(g[0] for g in got.values())
        for w, g in got.items():
            out[(w, side)] = (*g, g[0] - (sc[-2] if g[0] == sc[-1] else sc[-1]))
    return out


def _best(sc: dict, side: str) -> tuple:
    return max((v for (w, sd), v in sc.items() if sd == side), key=lambda v: v[0])


def _diff(color: np.ndarray, own: tuple, other: tuple) -> np.ndarray | None:
    """(caixinha de ``own`` - caixinha de ``other``) no recorte em cores; None se uma das duas não tem cor."""
    a, b = box_color(color, *own[1:5]), box_color(color, *other[1:5])
    return None if a is None or b is None else np.subtract(a, b)


def _verdict(d: np.ndarray, direction: np.ndarray) -> str:
    p = float(d @ direction / (direction @ direction))
    if p <= -P_CUT:
        return "eles"
    if p >= P_CUT:
        return "nos"
    return "?"


def color_vetoes(kills: dict, crops: dict | None) -> dict | None:
    """A direção do nosso time em cada tela e os vetos de cada linha: ``{"telas": {tela: {"direcao": [a, b],
    "tamanho", "amostras", "usa"}}, "linhas": {índice da linha: [[nome, papel], ...]}}``. None sem recortes em cores
    (leitura de antes da 0.17.30) ou sem tela com perfil. Desde a 0.17.44, também "lados": {índice da linha: lado pela
    cor} (``_sides``)."""
    if crops is None or "cores" not in crops or not len(crops.get("recortes", ())):
        return None
    cands = _templates(kills, crops)
    if not cands:
        return None
    rec, col, tela, linha = crops["recortes"], crops["cores"], crops["tela"], crops["linha"]
    sure = {"v": fa.SURE_VICTIM, "k": fa.SURE_KILLER}
    scans: dict[int, dict] = {}
    diffs: dict[int, list] = {t: [] for t in cands}
    pos = crops.get("pos")
    for j in range(len(rec)):
        t = int(tela[j])
        # só os recortes da fileira de baixo do feed: o de uma fileira acima é pego quando outra linha entra, com o
        # feed rolando, e mostra metade de cada linha (SSG 5/21 Labs r10, tela 5: em cima "Rival.SSG -> Spiritz",
        # embaixo "Atom.100T", lido como kill do Atom; a cor, certa para a linha de cima, tirava o voto da kill)
        if t not in cands or (pos is not None and int(pos[j]) != 0):
            continue
        sc = _scan(fa._row(rec[j]), cands[t])
        scans[j] = sc
        best = {side: _best(sc, side) for side in SIDES}
        ok = {side: best[side][0] >= sure[side] and best[side][5] >= fa.SURE_MARGIN for side in SIDES}
        for side, other in (("v", "k"), ("k", "v")):
            if ok[side] and not ok[other]:
                d = _diff(col[j], best[side], best[other])
                if d is not None:
                    diffs[t].append(d)
    tiles: dict[str, dict] = {}
    direction: dict[int, np.ndarray] = {}
    for t, ds in diffs.items():
        if len(ds) < MIN_SAMPLES:
            continue
        dt = np.median(np.array(ds), axis=0)
        size = float(np.linalg.norm(dt))
        use = size >= SEP_MIN
        tiles[str(t)] = {"direcao": [round(float(x), 2) for x in dt], "tamanho": round(size, 2), "amostras": len(ds),
                         "usa": use}
        if use:
            direction[t] = dt
    owners = kf.you_owners(kf.from_readings(kills))
    says: dict[int, dict[tuple[str, str], set]] = {}
    for j, sc in scans.items():
        t = int(tela[j])
        if t not in direction:
            continue
        other = {side: _best(sc, side) for side in SIDES}
        for (w, side), s_ in sc.items():
            if s_[0] < READ_MIN or owners.get(t) == w:
                continue
            d = _diff(col[j], s_, other["k" if side == "v" else "v"])
            if d is not None:
                says.setdefault(int(linha[j]), {}).setdefault((w, side), set()).add(_verdict(d, direction[t]))
    lines_out = {}
    for i, d in sorted(says.items()):
        bad = sorted([w, side] for (w, side), v in d.items() if "eles" in v and "nos" not in v)
        if bad:
            lines_out[str(i)] = bad
    return {"telas": tiles, "linhas": lines_out, "lados": _sides(scans, col, tela, linha, direction),
            APART: _sides(scans, col, tela, linha, direction, apart=True)}


def _apart(k: tuple, v: tuple) -> bool:
    """As caixinhas de quem matou e da vítima em nomes separados, os dois moldes lidos (READ_MIN): na vítima de nome
    curto o molde da vítima casa em cima do nome de quem matou (Tryout 5/7 Fortress round 1, "Spiritz.100T ->
    PD.5F": as duas caixinhas no "Spiritz", o lado 0)."""
    return k[0] >= READ_MIN and v[0] >= READ_MIN and (k[2] <= v[1] or v[2] <= k[1])


def _sides(scans: dict, col, tela, linha, direction: dict, apart: bool = False) -> dict[str, float]:
    """O lado de cada linha pela cor (``killfeed.Line.side``, desde a 0.17.44): a mediana, nos recortes da fileira de
    baixo das telas com a direção do time medida, da projeção de (caixinha de quem matou - caixinha da vítima) nessa
    direção. Perto de +1: quem matou é nosso e a vítima é deles; de -1: o contrário; de 0: os dois do mesmo time."""
    got: dict[int, list] = {}
    for j, sc in scans.items():
        t = int(tela[j])
        if t not in direction:
            continue
        kb, vb = _best(sc, "k"), _best(sc, "v")
        if apart and not _apart(kb, vb):
            continue
        d = _diff(col[j], kb, vb)
        if d is not None:
            dt = direction[t]
            got.setdefault(int(linha[j]), []).append(float(d @ dt / (dt @ dt)))
    return {str(i): round(float(np.median(v)), 3) for i, v in sorted(got.items())}


def _apply(ln: kf.Line, bad: list) -> None:
    for obs in (ln.obs, ln.alt or []):
        for o in obs:
            names = list(o.names)
            for w, side in bad:
                k = kf.NAMES.index(w)
                v, vok, kk, kok = names[k]
                names[k] = (0.0, False, kk, kok) if side == "v" else (v, vok, 0.0, False)
            o.names = names


def attach(lines: list[kf.Line], cv: dict | None) -> list[kf.Line]:
    """Põe o lado pela cor em cada linha (``Line.side``, de "lados") e tira a nota dos nomes vetados (``color_vetoes``)
    no papel vetado, em todas as observações da linha (as de sempre e as da segunda leitura, ``Line.alt``).

    A linha lida com dois nomes nossos (``killfeed.label``: vítima e quem matou) em que a vítima é vetada: tirar só a
    vítima faria do nome de quem matou uma kill que a linha não dava (antes ela era a morte da vítima). O molde que
    casou com o nick do adversário na caixinha da vítima lê mal essa linha; quem matou fica só se nenhuma outra
    tela, na mesma linha física do feed (mesma fileira, nascida a até ``killfeed.LINE_GAP_S``), lê outro nome nosso
    como quem matou. Senão a linha fica sem nome nosso (JJ 12/9 Villa r11, tela 4 do Kason: "Spiritz matou Spiritz",
    com as telas 1 e 2 lendo a kill do Kason; CAG 12/4 Kafe r3, tela 8: "Spiritz matou Spiritz", com a tela 6 lendo
    Atom: o Spiritz não matou nesses rounds)."""
    for i, p in ((cv or {}).get("lados") or {}).items():
        if 0 <= int(i) < len(lines):
            lines[int(i)].side = p
    for i, p in ((cv or {}).get(APART) or {}).items():
        if 0 <= int(i) < len(lines):
            lines[int(i)].side_apart = p
    if not cv or not cv.get("linhas"):
        return lines
    owners = kf.you_owners(lines)
    both: list[tuple[kf.Line, list, str]] = []
    had: list[kf.Line] = []
    for i, bad in cv["linhas"].items():
        i = int(i)
        if not 0 <= i < len(lines):
            continue
        ln = lines[i]
        lv, lk = kf.label(ln, owners.get(ln.tile))[:2]
        if lv is not None or lk is not None:
            had.append(ln)
        if lv is not None and lk is not None and [lv, "v"] in bad:
            both.append((ln, bad, lk))
            continue
        _apply(ln, bad)
    if both:
        order = sorted(range(len(lines)), key=lambda n: lines[n].birth)
        births = [lines[n].birth for n in order]
        for ln, bad, lk in both:
            pos = ln.obs[0].pos if ln.obs else None
            others = set()
            a = bisect.bisect_left(births, ln.birth - kf.LINE_GAP_S)
            b = bisect.bisect_right(births, ln.birth + kf.LINE_GAP_S)
            for n in order[a:b]:
                o = lines[n]
                if o.tile != ln.tile and o.obs and o.obs[0].pos == pos and o.seen >= kf.MIN_OBS:
                    ov, ok_ = kf.label(o, owners.get(o.tile))[:2]
                    if ov is None and ok_ is not None:
                        others.add(ok_)
            _apply(ln, bad if others <= {lk} else [[w, side] for w in kf.NAMES for side in SIDES])
    # a linha que perdeu o rótulo: o voto fraco dela no consenso das telas não desempata (``killfeed._by_consensus``)
    for ln in had:
        if kf.label(ln, owners.get(ln.tile))[:2] == (None, None):
            ln.color_off = True
    return lines


def add_to_readings(data: dict, crops: dict | None) -> dict:
    """Leituras de antes da regra das cores, de live em grade, com os recortes em cores do kills_linhas.npz: monta os
    vetos como a análise de agora faria (depois da segunda leitura, ``feedalt.add_to_readings``). Devolve ``data``."""
    kills = data.get("kills")
    if (kills and kills.get("linhas") and not kills.get("nota") and "ocr" not in kills
            and crops is not None):
        if KEY not in kills:
            cv = color_vetoes(kills, crops)
            if cv is not None:
                kills[KEY] = cv
        elif "lados" not in kills[KEY] or APART not in kills[KEY]:
            # (leitura da 0.17.36 à 0.17.43: os vetos já estão nela; falta o lado de cada linha; até a 0.17.46, falta
            # o lado das caixinhas separadas)
            cv = color_vetoes(kills, crops)
            if cv is not None:
                kills[KEY].setdefault("lados", cv["lados"])
                kills[KEY][APART] = cv[APART]
    return data


def summary(cv: dict | None) -> str:
    if not cv:
        return ""
    on = sorted(int(t) for t, v in cv["telas"].items() if v["usa"])
    if not on:
        return "regra das cores: nenhuma tela com as cores dos dois times separadas"
    return (f"regra das cores em {len(on)} tela(s) ({', '.join(str(t) for t in on)}): "
            f"{len(cv['linhas'])} linha(s) com nome nosso na cor do adversário")
