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

from .killfeed import CROP_PAD, NAMES, ROW_H, Line, Obs

# Faixa do texto da linha dentro do recorte, em linhas de pixels na escala da grade (o recorte
# tem ROW_H + 2 * CROP_PAD = 19): o recorte inteiro pega um pedaço das linhas de cima e de baixo,
# e o OCR junta tudo.
BAND = (5.5, 13.5)

# Letras que o OCR troca nos nicks ("100T" sai "1ooT", "10oT", "iooT"): comparadas como iguais.
CONFUSIONS = str.maketrans({"0": "o", "1": "l", "i": "l", "|": "l", "!": "l"})
# Mensagens do feed que não são kill ("has found the bombs", "Friendly Fire turned off...").
NOT_KILL = ("found", "bomb", "defuser", "dropped", "picked", "plant", "squad", "invite", "friendly",
            "phase", "joined", "left", "disconn", "reconn", "kicked", "spotted")
# Depois do nick vem a tag: um ponto, ou algo com cara de "100T" mesmo sem o ponto. Sem isso, um
# pedaço de outra palavra passava por nick ("2F Aviator Room" tem "ator", parecido com "atom").
AFTER_NICK = re.compile(r"^[.,:;'`]|^.?[lt][o]{1,2}t")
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
    if not t or any(w in t for w in NOT_KILL):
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


def feed_lines(lines: list[Line], texts: list[list]) -> list[Line]:
    """As linhas do feed com as notas tiradas dos textos (``read``): cada recorte lido vira uma
    observação, com nota 1 para quem o texto diz que matou ou morreu. Recorte sem kill nossa no
    texto não conta; linha sem nenhum fica de fora."""
    by: dict[int, list[tuple[int, FeedText]]] = {}
    for j, k, text, _ in texts:
        p = parse(text)
        if p is not None and 0 <= j < len(lines) and 0 <= k < len(lines[j].obs):
            by.setdefault(j, []).append((k, p))
    out = []
    # (nascimento, leitura) das kills nossas já contadas: linha com todos os recortes concordando
    # (com dois textos diferentes, a linha é de duas linhas do feed misturadas e não conta)
    kills: list[tuple[float, FeedText]] = []
    for j in sorted(by, key=lambda j_: (lines[j_].birth, j_)):
        ln = lines[j]
        obs = []
        for k, p in sorted(by[j], key=lambda x: x[0]):
            if p.victim is None and any(ln.birth - b <= DUP_S and q.killer == p.killer and _same_enemy(q.enemy, p.enemy)
                                        for b, q in kills):
                continue
            names = [(1.0 if p.victim == w else 0.0, p.victim == w, 1.0 if p.killer == w else 0.0, p.killer == w)
                     for w in NAMES]
            o = ln.obs[k]
            obs.append(Obs(o.t, o.pos, names, (0.0, False, 0.0, False)))
        reads = {(p.killer, p.victim) for _, p in by[j]}
        if obs and len(reads) == 1 and by[j][0][1].victim is None:
            kills.append((ln.birth, by[j][0][1]))
        if obs:
            out.append(Line(ln.tile, ln.birth, ln.seen, obs))
    return out
