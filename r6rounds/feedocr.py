"""Kill feed da live de uma tela só (tela cheia), lido por OCR.

Na tela cheia o feed sai 3x maior que numa tela da grade, e os moldes dos nomes
(``killfeed``) são do tamanho da grade. Aqui cada linha do feed, recortada em
resolução cheia (``killfeed.line_crops``), é lida pelo reconhecedor do RapidOCR
(só a faixa do texto, ``band``), e o texto diz quem matou e quem morreu:
"GMZ.100T [arma] Savage.M80" = o GMZ matou um adversário.

``read`` faz o OCR (precisa do vídeo); ``feed_lines`` monta, só com os textos
gravados no leituras.json.gz (``"ocr"``), as linhas que a decisão de sempre
(``killfeed.decide``) usa: nota 1 para o nome lido no texto, 0 para os outros.

No M80 10/12 (18 rounds com gabarito de kills): 61 de 62 kills e 61 de 66 mortes pelo feed
(mais uma pelo motivo do banner, em ``killfeed.decide``), nenhum kill nem morte a mais, primeiro
duelo certo em 17 de 18 rounds.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import cv2
import numpy as np

from .killfeed import CROP_PAD, FPS, NAMES, ROW_H, Line, Obs

# Faixa do texto da linha dentro do recorte, em linhas de pixels na escala da grade (o recorte
# tem ROW_H + 2 * CROP_PAD = 19): o recorte inteiro pega um pedaço das linhas de cima e de baixo,
# e o OCR junta tudo.
BAND = (5.5, 13.5)
# As linhas vizinhas, cortadas em cima e embaixo do recorte (1 = a de cima, mais velha; -1 = a de
# baixo, mais nova), da coluna NEIGHBOR_X (fração da largura) em diante: o rastreio às vezes não
# acha uma linha do feed (entrou junto com outra, ficou atrás do placar do fim do round, ou o
# rastreio emendou duas linhas do mesmo jogador), mas ela aparece inteira o bastante no recorte da
# vizinha. M80 10/12 Fortress round 10: "Atom.100T [arma] Gaveni.M80" só aparece embaixo do
# recorte da linha "Gaveni.M80 Hotancold.100T". Faixa com menos de NEIGHBOR_MIN_BRIGHT dos pixels
# claros não tem texto e não passa pelo OCR.
NEIGHBOR_BANDS = {1: (0.0, 4.5), -1: (14.5, 19.0)}
NEIGHBOR_X = 0.377
NEIGHBOR_MIN_BRIGHT = 0.005
# A linha só achada nas vizinhas vale lida em pelo menos 2 recortes, e só se nenhuma linha
# rastreada tem a mesma leitura a menos de DUP_S.
NEIGHBOR_MIN_READS = 2
# O adversário lido na faixa vizinha sai pior (as letras cortadas): com quem matou igual, até 3
# diferenças nas 5 primeiras letras ainda é o mesmo adversário de uma linha rastreada (JJ 11/12
# Border round 9: "SPM.EVX" na vizinha é o "Spiff.EVX" da linha de baixo).
NEIGHBOR_DUP_DIST = 3
# Na faixa vizinha a tag do nosso sai curta (".oo" em vez de ".1oot"), e ``TAG_DOT`` leva junto as
# primeiras letras do nick do adversário: "Atom.ooKyno.uz" dá o adversário "no.uz", e a linha
# rastreada da mesma kill, "kyno.dz-7" (DZ 10/12 Border round 12: o kill do Atom contava duas
# vezes). Com quem matou igual, o nick mais curto (isso de letras ou mais) no fim do mais comprido
# é o mesmo adversário.
NEIGHBOR_CLIP_MIN = 2

# Letras que o OCR troca nos nicks ("100T" sai "1ooT", "10oT", "iooT"): comparadas como iguais.
CONFUSIONS = str.maketrans({"0": "o", "1": "l", "i": "l", "|": "l", "!": "l"})
# Mensagens do feed que não são kill ("has found the bombs", "Friendly Fire turned off...").
# Comparadas depois de ``canon`` (no texto, "i" vira "l": "friendly" só bate escrito "frlendly").
NOT_KILL = ("found", "bomb", "defuser", "dropped", "picked", "plant", "squad", "invite", "friendly",
            "phase", "joined", "left", "disconn", "reconn", "kicked", "spotted", "active")
# As mesmas mensagens com letras trocadas pelo OCR (a mensagem aparece e some apagando): parecidas
# com a frase inteira, com até 1/4 das letras diferentes. DZ 10/12 Border round 7: "SpinTz.1ooThas
# taundthebambs" virava kill do Spiritz (e o primeiro duelo); JJ 11/12 Border round 5: "riendyFire
# lsnovaactive ... GMz.1" virava morte do GMZ.
NOT_KILL_FUZZY = ("hasfoundthebombs", "friendlyfire", "isnowactive")
NOT_KILL_FUZZY_SHARE = 0.25
# Depois do nick vem a tag: um ponto, ou algo com cara de "100T" mesmo sem o ponto. Sem isso, um
# pedaço de outra palavra passava por nick ("2F Aviator Room" tem "ator", parecido com "atom").
AFTER_NICK = re.compile(r"^[.,:;'`]|^.?[lt][o]{1,2}t|^o{2}t")
TAG_DOT = re.compile(r"^[.,:;'`]+[a-z0-9]{0,4}")
TAG_BARE = re.compile(r"^[a-z]?[lot]{1,4}[ty]*")
# Depois da tag, isso de letras = vem outro nick (o da vítima).
NICK_LETTERS = 3
# A mesma kill (o mesmo nosso matando o mesmo adversário) em duas linhas a menos disso: uma
# linha só que o rastreio perdeu e achou de novo (no M80 10/12 mapa 2 round 4, "GMZ.100T Ashn.M80"
# nasceu duas vezes com 1,5 s de diferença). No mesmo round, ninguém morre duas vezes.
DUP_S = 10.0
DUP_KEY, DUP_DIST = 5, 2      # o adversário: as 5 primeiras letras, com até 2 diferenças


def canon(text: str) -> str:
    return re.sub(r"\s+", "", text.lower()).translate(CONFUSIONS)


BASES = {w: canon(w) for w in NAMES}
_NOT_KILL = tuple(canon(w) for w in NOT_KILL)
_NOT_KILL_FUZZY = tuple(canon(w) for w in NOT_KILL_FUZZY)


def band(crop: np.ndarray) -> np.ndarray:
    full = ROW_H + 2 * CROP_PAD
    h = crop.shape[0]
    return crop[int(round(h * BAND[0] / full)):int(round(h * BAND[1] / full))]


def read(reader, crops: dict) -> list[list]:
    """OCR de cada recorte de ``killfeed.line_crops``: [linha, observação, texto, nota]."""
    out = []
    for i, crop in enumerate(crops["recortes"]):
        text, score = reader.recognize(cv2.cvtColor(band(crop), cv2.COLOR_GRAY2BGR))
        out.append([int(crops["linha"][i]), int(crops["obs"][i]), text, round(float(score), 3)])
    return out


def neighbor_band(crop: np.ndarray, side: int) -> np.ndarray | None:
    """A faixa da linha vizinha (``side``: 1 = a de cima, -1 = a de baixo) do recorte; None sem texto."""
    full = ROW_H + 2 * CROP_PAD
    h, w = crop.shape[:2]
    a, b = NEIGHBOR_BANDS[side]
    strip = crop[int(round(h * a / full)):int(round(h * b / full)), int(round(w * NEIGHBOR_X)):]
    if strip.size == 0 or (strip > 200).mean() < NEIGHBOR_MIN_BRIGHT:
        return None
    return np.ascontiguousarray(strip)


def read_neighbors(reader, crops: dict) -> list[list]:
    """OCR das linhas vizinhas de cada recorte: [linha, observação, lado, texto, nota]."""
    out = []
    for i, crop in enumerate(crops["recortes"]):
        for side in NEIGHBOR_BANDS:
            strip = neighbor_band(crop, side)
            if strip is None:
                continue
            text, score = reader.recognize(cv2.cvtColor(strip, cv2.COLOR_GRAY2BGR))
            out.append([int(crops["linha"][i]), int(crops["obs"][i]), side, text, round(float(score), 3)])
    return out


def _lev(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _find(text: str, base: str) -> tuple[int, int, int] | None:
    """(início, fim, diferenças) do pedaço de ``text`` mais parecido com o nick ``base``
    (até 0 diferença em nick de 3 letras, 1 até 5, 2 nos maiores); None se não há."""
    m = len(base)
    k = 0 if m <= 3 else 1 if m <= 5 else 2
    best = None
    for i in range(len(text)):
        for n in range(max(1, m - k), m + k + 1):
            if i + n > len(text):
                break
            d = _lev(text[i:i + n], base)
            if d <= k and (best is None or (d, i) < (best[2], best[0])):
                best = (i, i + n, d)
    return best


def _near(text: str, phrase: str) -> int:
    """Menor número de diferenças entre ``phrase`` e um pedaço qualquer de ``text``."""
    prev = [0] * (len(text) + 1)          # o pedaço pode começar em qualquer lugar do texto
    for i, cp in enumerate(phrase, 1):
        cur = [i]
        for j, ct in enumerate(text, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (cp != ct)))
        prev = cur
    return min(prev)


def not_kill(t: str) -> bool:
    """O texto (já em ``canon``) é de uma mensagem do feed que não é kill."""
    return (any(w in t for w in _NOT_KILL)
            or any(_near(t, p) <= int(len(p) * NOT_KILL_FUZZY_SHARE) for p in _NOT_KILL_FUZZY))


def _strip_tag(text: str) -> str:
    """O texto sem a tag do começo (".100T", "100T")."""
    m = TAG_DOT.match(text) or TAG_BARE.match(text)
    return text[m.end():] if m else text


def _letters(text: str) -> str:
    return re.sub(r"[^a-z]", "", text)


@dataclass(frozen=True)
class FeedText:
    """Uma linha do feed pelo texto: quem do nosso time matou e quem morreu (None = um adversário)."""
    killer: str | None
    victim: str | None
    enemy: str = ""            # o texto do adversário que morreu, quando quem matou é nosso


def parse(text: str) -> FeedText | None:
    """Quem do nosso time matou e quem morreu, pelo texto de uma linha do feed; None se a
    linha não é uma kill ou não tem nenhum nick nosso.

    A linha fica encostada na direita: "quem matou [arma] quem morreu". O que vem antes de quem
    matou é outro texto da tela (o nick de um jogador flutuando no mapa, o placar)."""
    t = canon(text)
    if not t or not_kill(t):
        return None
    hits = sorted((h[0], h[1], w) for w, b in BASES.items()
                  if (h := _find(t, b)) is not None and AFTER_NICK.match(t[h[1]:h[1] + 6]))
    keep: list[tuple[int, int, str]] = []
    for s, e, w in hits:
        if not keep or s >= keep[-1][1]:
            keep.append((s, e, w))
    if not keep:
        return None
    s, e, w = keep[-1]
    after = _strip_tag(t[e:])
    if len(_letters(after)) >= NICK_LETTERS:
        return FeedText(w, None, after)            # depois do nosso vem a vítima: o nosso matou
    if len(keep) >= 2 and len(_letters(_strip_tag(t[keep[-2][1]:s]))) < NICK_LETTERS:
        return FeedText(keep[-2][2], w)            # dois nossos encostados: um matou o outro
    return FeedText(None, w)


def _same_enemy(a: str, b: str) -> bool:
    return _lev(_letters(a)[:DUP_KEY], _letters(b)[:DUP_KEY]) <= DUP_DIST


def feed_lines(lines: list[Line], texts: list[list], neighbors: list[list] | None = None) -> list[Line]:
    """As linhas do feed com as notas tiradas dos textos (``read``): cada recorte lido vira uma
    observação, com nota 1 para quem o texto diz que matou ou morreu. Recorte sem kill nossa no
    texto não conta; linha sem nenhum fica de fora. Com os textos das linhas vizinhas
    (``read_neighbors``), a leitura da vizinha vale como observação da linha rastreada que está
    naquele lugar no mesmo quadro; sem nenhuma, vai para ``_neighbor_lines``."""
    by: dict[int, list[tuple[int, FeedText, bool]]] = {}      # (observação, leitura, lida na faixa vizinha)
    for j, k, text, _ in texts:
        p = parse(text)
        if p is not None and 0 <= j < len(lines) and 0 <= k < len(lines[j].obs):
            by.setdefault(j, []).append((k, p, False))
    center = [(lines[j].birth, p) for j, ps in by.items() for _, p, _ in ps]
    loose = []
    if neighbors:
        # (tela, quadro, posição) -> (linha, observação) das linhas rastreadas
        slot = {(ln.tile, round(o.t * FPS), o.pos): (j, k) for j, ln in enumerate(lines) for k, o in enumerate(ln.obs)}
        # linha rastreada com duas leituras diferentes no próprio texto (duas linhas do feed misturadas):
        # a vizinha não desempata
        mixed = {j for j, ps in by.items() if len({(p.killer, p.victim) for _, p, _ in ps}) > 1}
        for j, k, side, text, _ in neighbors:
            p = parse(text)
            if p is None or not (0 <= j < len(lines) and 0 <= k < len(lines[j].obs)):
                continue
            ln, o = lines[j], lines[j].obs[k]
            owner = slot.get((ln.tile, round(o.t * FPS), o.pos + side))
            if owner is not None:
                if owner[0] not in mixed:
                    by.setdefault(owner[0], []).append((owner[1], p, True))
            else:
                loose.append((o.t, min(o.t, ln.birth - 1.0 / FPS) if side > 0 else o.t, (j, k), ln.tile,
                              o.pos + side, p))
    out = []
    # (nascimento, leitura) das kills nossas já contadas: linha com todos os recortes concordando
    # (com dois textos diferentes, a linha é de duas linhas do feed misturadas e não conta)
    kills: list[tuple[float, FeedText]] = []
    for j in sorted(by, key=lambda j_: (lines[j_].birth, j_)):
        ln = lines[j]
        obs = []
        for k, p, neighbor in sorted(by[j], key=lambda x: x[0]):
            if p.victim is None and any(ln.birth - b <= DUP_S and _same_read(q, p, neighbor) for b, q in kills):
                continue
            o = ln.obs[k]
            obs.append(Obs(o.t, o.pos, _names(p), (0.0, False, 0.0, False)))
        reads = {(p.killer, p.victim) for _, p, _ in by[j]}
        if obs and len(reads) == 1 and by[j][0][1].victim is None:
            kills.append((ln.birth, by[j][0][1]))
        if obs:
            out.append(Line(ln.tile, ln.birth, ln.seen, obs))
    return out + _neighbor_lines(center, loose)


def _nick(enemy: str) -> str:
    """Só as letras do nick do adversário (sem a tag depois do ponto)."""
    return _letters(re.split(r"[.,:;'`]", enemy, maxsplit=1)[0])


def _same_read(a: FeedText, b: FeedText, neighbor: bool = False) -> bool:
    """A mesma leitura: quem matou, quem morreu e, numa kill, o mesmo adversário. Com uma das duas
    lida na faixa vizinha (``neighbor``), o adversário pode ter mais letras diferentes
    (NEIGHBOR_DUP_DIST) ou o começo do nick comido (NEIGHBOR_CLIP_MIN)."""
    if (a.killer, a.victim) != (b.killer, b.victim):
        return False
    if a.victim is not None:
        return True
    dist = NEIGHBOR_DUP_DIST if neighbor else DUP_DIST
    if _lev(_letters(a.enemy)[:DUP_KEY], _letters(b.enemy)[:DUP_KEY]) <= dist:
        return True
    short, long_ = sorted((_nick(a.enemy), _nick(b.enemy)), key=len)
    return neighbor and len(short) >= NEIGHBOR_CLIP_MIN and long_.endswith(short)


def _names(p: FeedText) -> list[tuple]:
    return [(1.0 if p.victim == w else 0.0, p.victim == w, 1.0 if p.killer == w else 0.0, p.killer == w) for w in NAMES]


def _neighbor_lines(center: list[tuple[float, FeedText]], loose: list[tuple]) -> list[Line]:
    """As linhas do feed que só aparecem nas faixas vizinhas dos recortes, num lugar sem linha
    rastreada: a mesma leitura (quem matou, quem morreu e, numa kill, o adversário) em
    NEIGHBOR_MIN_READS recortes ou mais, a menos de DUP_S um do outro, que nenhuma linha rastreada
    leu (a menos de DUP_S). A de cima é mais velha que a linha do recorte (nasce um quadro antes
    dela); a de baixo, mais nova (nasce no primeiro recorte em que aparece)."""
    groups: list[list] = []
    for r in sorted(loose, key=lambda r_: r_[0]):
        g = next((g for g in groups if g[0][3] == r[3] and r[0] - g[0][0] <= DUP_S and _same_read(g[0][5], r[5])), None)
        if g is None:
            groups.append([r])
        else:
            g.append(r)
    out = []
    for g in groups:
        p = g[0][5]
        if len({r[2] for r in g}) < NEIGHBOR_MIN_READS:
            continue
        if any(abs(b - g[0][0]) <= DUP_S and _same_read(q, p, True) for b, q in center):
            continue
        obs = [Obs(t, pos, _names(p), (0.0, False, 0.0, False)) for t, _, _, _, pos, _ in g]
        out.append(Line(g[0][3], min(r[1] for r in g), len(obs), obs))
    return out
