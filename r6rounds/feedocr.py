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

import functools
import re
from dataclasses import dataclass, field

import cv2
import numpy as np

from .killfeed import ANOTHER_LIFE, CROP_OBS, CROP_OBS_LATE, CROP_PAD, FPS, MIN_OBS, NAMES, REBORN_LIFE, ROW_H, Line, Obs

CROP_FIELDS = ("recortes", "linha", "obs", "t", "tela", "pos", "cores")    # um valor por recorte (``killfeed.line_crops``)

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
NEIGHBOR_MIN_READS_DEATH = 1
# ... ou em 1 só (0.17.49), quando o rastreio prova que ali entrou outra linha: a linha rastreada do lugar viveu mais que
# uma vida (REBORN_LIFE) e a de cima, a do recorte, é ela mesma um lugar acima (a mesma leitura, nascida com a outra
# viva): o rastreio ficou no lugar e emendou a kill nova na velha (``_took_place``). DZ 12/14 STATS Chalet round 7: "J9O.DZ
# Hotancold.100T" vista 19 vezes, e aos 4 s ela sobe um lugar; a que entrou embaixo, "Kason.100T Nuers.DZ", só aparece num
# recorte, e o Kason ficava sem a kill. A faixa cortada sai com letras trocadas (uma mensagem do feed pode passar por kill):
# com uma leitura só, a vítima tem que ser um nick do elenco (``roster_nick``).
# O 1º recorte da linha já mostrava a linha do feed se as últimas BORN_TAIL letras do texto dele
# aparecem (com até BORN_TAIL_DIST diferenças) no texto do recorte que deu a kill (``_born_below``).
BORN_TAIL, BORN_TAIL_DIST = 6, 2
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
            "phase", "joined", "left", "disconn", "reconn", "kicked", "spotted", "active",
            # o aviso "UBISOFT CONNECT" do fim da partida, por cima da linha "GMZ.100T has left the
            # game" (JJ 9/12 Villa round 12: "GMZ.1OOThRISOFTCONNECT" virava kill do GMZ)
            "connect")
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
# Uma morte tem o nick de quem matou antes do nosso. Sem isso de letras antes (``FeedText.bare``),
# o texto pode ser o marcador do jogador no mapa ou o cartão do jogador assistido ("SpiriTz.100T"
# sozinho), que não são linhas do feed: JJ 9/12 Villa round 8 ("Hotaneold.oor" virava o primeiro
# duelo), Bank rounds 1 e 11, DZ 10/12 Fortress round 2. Mas também pode ser o nosso que morreu
# sozinho (JJ 9/12 Clubhouse round 1: "[ícones] Kason.100T", o primeiro duelo do gabarito): quem
# decide é ``killfeed.decide``.
KILLER_LETTERS = 3
# Antes do nosso nick um adversário com tag ("dfuzr.M80") e depois da tag do nosso só um resto
# curto, sem ponto: é a morte do nosso, e o resto é o ícone do fim da linha lido como letras
# (M80 10/12 Villa round 10: "dfuzr.M80GMz.100THli" virava "GMZ matou hli").
ENEMY_BEFORE = re.compile(r"[a-z0-9]{3,}[.,][a-z0-9]{2,3}$")
JUNK_AFTER = 4
# A mesma kill (o mesmo nosso matando o mesmo adversário) em duas linhas a menos disso: uma
# linha só que o rastreio perdeu e achou de novo (no M80 10/12 mapa 2 round 4, "GMZ.100T Ashn.M80"
# nasceu duas vezes com 1,5 s de diferença). No mesmo round, ninguém morre duas vezes.
DUP_S = 10.0
DUP_KEY, DUP_DIST = 5, 2      # o adversário: as 5 primeiras letras, com até 2 diferenças
# ... ou, com uma letra a mais ou a menos no começo, até 1 diferença: a tag do nosso lida curta
# (".1OT") leva junto a 1ª letra do adversário, e o ícone da arma às vezes vira uma letra antes do
# nick. JJ 9/12 Clubhouse round 5: "SpiriTz.1OTSpiff.EVX" dava "piff.evx" e a mesma linha lida de
# novo, "spiftevx": 3 diferenças, e o kill do Spiritz contava duas vezes.
DUP_SHIFT_DIST = 1
# ... ou só o nick (sem a tag), com isso de letras ou mais e até DUP_DIST diferenças: com letras
# do nick trocadas, as 5 primeiras letras passam a pegar a tag e contam diferença a mais (DZ 10/12
# Fortress round 4: "Fultz.DZ" renascida depois do banner, lida "FuHz.DZ", contava de novo).
DUP_NICK_MIN = 4
# O elenco adversário do vídeo: o texto do adversário (só as letras) lido igual isso de vezes ou
# mais é um nick do elenco (``roster``). Cada adversário só morre uma vez por round: o mesmo nosso
# matando o mesmo nick do elenco em duas linhas a menos de ROSTER_S é uma kill só, mesmo com letras
# de lixo coladas no começo do nick (o ícone da arma, o painel do fim do round). CAG 12/4 Villa
# round 1: "SpiriTz.100T REC.SCARZ" lida antes de o TAB abrir e, 1,5 s depois, "...ED REC.SCARZ"
# ("edrec.scarz": 3 diferenças nas 5 primeiras letras), e o Spiritz saía com 2 kills (6 no round).
# Entre a última morte de um round e a primeira do seguinte passam bem mais que ROSTER_S (a
# escolha de operador e a preparação).
ROSTER_MIN = 3
ROSTER_S = 30.0
# Nick do elenco: com menos de ROSTER_FUZZY caracteres só vale escrito igual; daí até ROSTER_FUZZY2,
# com 1 diferença; maior, com 2. A sigla do time é a mesma em todos, então sobra pouco para
# separar dois nicks curtos (DZ 12/10: "Kyno.DZ" e "J9O.DZ" viravam o mesmo adversário e 5 rounds
# perdiam uma kill). ROSTER_JUNK: quantos caracteres de lixo um nick aceito pode ter a mais que
# outra leitura dele para a mais curta ficar no lugar.
ROSTER_FUZZY = 6
ROSTER_FUZZY2 = 9
ROSTER_JUNK = 2
# Duas chaves lidas ROSTER_MIN vezes cada só são o mesmo nick, por diferença de letras, se a
# diferença está nos ROSTER_TAG últimos caracteres: a sigla do time lida de outro jeito
# ("centlr.c9" e "centlr.cg", "savage.m8o" e "savage.mbo": todas as junções das lives de dezembro).
# Diferença no meio do nick pode ser outro jogador ("Nina.SCARZ" e "Nino.SCARZ"), e juntar os dois
# tirava uma kill de quem matou um e outro em menos de ROSTER_S.
ROSTER_TAG = 2
# Duas linhas do mesmo jogador nosso com dois nicks do elenco diferentes (mais de DUP_DIST trocas entre os dois, com os
# algarismos) são duas kills, mesmo com as letras parecidas (0.17.49): "J90.Dz" vira "jodz" e "njr.Dz", "njrdz", duas trocas,
# e a 3ª kill do Atom no DZ 12/14 STATS Villa round 7 saía como repetição da de 10 s antes (``_other_enemy``). O elenco pode ter
# o mesmo jogador com e sem a tag ("splffevx" e "splff"): um dentro do outro, ou com o mesmo começo, é o mesmo.
# Fogo amigo nosso ("K [arma] V", os dois do nosso time) lido cortado em outro recorte da mesma linha,
# antes do fim do nick da vítima ("Kason.100T Hota"), parece uma kill de K: o "adversário" com o começo
# do nick de V, depois de até TEAMKILL_JUNK caracteres de lixo (o ícone da arma lido como letra), com
# até 1 diferença, é a mesma linha (``_cut_teamkill``).
TEAMKILL_JUNK = 2
# Morte "só o nick" (``FeedText.bare``) lida num recorte só, numa linha que nunca esteve embaixo do
# feed (posição 0): é o marcador do jogador no mapa ("GMZ.100T" flutuando ao lado do feed), não uma
# linha do feed (0.17.33, DZ 12/14 STATS Chalet round 7: "GMZOOT" lido em 1 de 2 recortes, junto da
# mensagem do fogo amigo; virava a morte do GMZ e o primeiro duelo dele). As mortes "só o nick" de
# verdade das lives de dezembro (quem morreu sozinho, fogo amigo) foram lidas em 2 recortes ou mais.
BARE_MIN_READS = 2
# Fogo amigo deles (um adversário matando outro, ``their_teamkills``): o "nick.tag" de quem matou
# um dos nossos, logo antes do nosso nick no texto da morte, também entra no elenco adversário...
THEIR_KILLER = re.compile(r"([a-z0-9]{2,}[.,:;'`][a-z0-9]{2,4})[a-z]?$")
# ... e o texto é "adversário [arma] adversário" com dois nicks diferentes do elenco, em ordem, e o
# 2º encostado no fim (até isso de caracteres depois dele: a linha fica encostada na direita).
THEIR_TAIL = 2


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
    """OCR de cada recorte de ``killfeed.line_crops``: [linha, observação, texto, nota]. Os recortes
    tardios (``killfeed.CROP_OBS_LATE``) só são lidos na linha cujos recortes anteriores não deram
    kill nem morte (um depois do outro, até o primeiro que der): é o único caso em que
    ``feed_lines`` os usa, e assim a leitura quase não fica mais lenta."""
    out = []
    late, done = [], set()
    for i, crop in enumerate(crops["recortes"]):
        j, k = int(crops["linha"][i]), int(crops["obs"][i])
        if k in CROP_OBS_LATE:
            late.append(i)
            continue
        text, score = reader.recognize(cv2.cvtColor(band(crop), cv2.COLOR_GRAY2BGR))
        out.append([j, k, text, round(float(score), 3)])
        if parse(text) is not None:
            done.add(j)
    for i in sorted(late, key=lambda i_: int(crops["obs"][i_])):
        j = int(crops["linha"][i])
        if j not in done:
            text, score = reader.recognize(cv2.cvtColor(band(crops["recortes"][i]), cv2.COLOR_GRAY2BGR))
            out.append([j, int(crops["obs"][i]), text, round(float(score), 3)])
            if _late_kill(parse(text)):
                done.add(j)
    return out


def _late_kill(p: FeedText | None) -> bool:
    """A leitura de um recorte tardio vale: só kill do nosso. O painel do TAB cobre a ponta
    esquerda da linha (quem matou); a vítima, na direita, já aparece nos primeiros recortes. Uma
    "morte" só no tardio é outra coisa entrando no lugar (M80 10/12 Villa round 3: o aviso "DROPPED
    THE DEFUSER" e, aos 3,5 s, a linha seguinte entrando com "Atom.100T" na ponta virava morte do
    Atom, que fez as 5 kills do round)."""
    return p is not None and p.victim is None


def _system_nicks(text: str) -> set[str]:
    """Os nicks nossos de uma mensagem do feed que não é kill ("GMZ.100T has left the game",
    "Kason.100T has found the bombs"); vazio se o texto não é uma delas."""
    t = canon(text)
    if not t or not not_kill(t):
        return set()
    return {w for w, b in BASES.items() if (h := _find(t, b)) is not None and AFTER_NICK.match(t[h[1]:h[1] + 6])}


def keep_read(crops: dict, texts: list[list]) -> dict:
    """Os recortes sem os tardios que ``read`` não leu (não servem para nada no kills_linhas.npz)."""
    was = {(j, k) for j, k, _, _ in texts}
    keep = np.array([int(k) not in CROP_OBS_LATE or (int(j), int(k)) in was
                     for j, k in zip(crops["linha"], crops["obs"])], bool)
    if keep.all():
        return crops
    return {name: (v[keep] if name in CROP_FIELDS else v) for name, v in crops.items()}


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
    """OCR das linhas vizinhas de cada recorte: [linha, observação, lado, texto, nota]. As do
    recorte tardio não são lidas (``feed_lines`` não as usa)."""
    out = []
    for i, crop in enumerate(crops["recortes"]):
        if int(crops["obs"][i]) in CROP_OBS_LATE:
            continue
        for side in NEIGHBOR_BANDS:
            strip = neighbor_band(crop, side)
            if strip is None:
                continue
            text, score = reader.recognize(cv2.cvtColor(strip, cv2.COLOR_GRAY2BGR))
            out.append([int(crops["linha"][i]), int(crops["obs"][i]), side, text, round(float(score), 3)])
    return out


def read_joined(reader, crops: dict) -> list[list]:
    """OCR dos recortes da segunda metade das linhas emendadas (``killfeed.CROP_OBS_AGAIN``): [linha, observação, t,
    texto, nota]. Vazia sem nenhum (a live gravada antes da 0.17.48 não tem esses recortes)."""
    out = []
    for j, k, t, crop in zip(*(crops.get(f, ()) for f in ("emenda_linha", "emenda_obs", "emenda_t", "emendas"))):
        text, score = reader.recognize(cv2.cvtColor(band(crop), cv2.COLOR_GRAY2BGR))
        out.append([int(j), int(k), round(float(t), 2), text, round(float(score), 3)])
    return out


def _lev(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


@functools.lru_cache(maxsize=1 << 16)
def _find(text: str, base: str) -> tuple[int, int, int] | None:
    """(início, fim, diferenças) do pedaço de ``text`` mais parecido com o nick ``base``
    (até 0 diferença em nick de 3 letras, 1 até 5, 2 nos maiores); None se não há.

    Mesmo resultado que comparar cada pedaço text[i:i + n] com ``base`` (``_lev``): uma tabela só
    por começo i dá a distância de todos os tamanhos n (a linha n da tabela), e a tabela para
    quando nenhuma célula da linha pode mais dar <= k (o mínimo da linha nunca diminui)."""
    m = len(base)
    k = 0 if m <= 3 else 1 if m <= 5 else 2
    lo_n = max(1, m - k)
    size = len(text)
    best = None
    for i in range(size):
        limit = k if best is None else best[2] - 1     # depois de achar d, só d menor ganha
        if limit < 0:
            break
        prev = list(range(m + 1))
        for r in range(1, min(m + k, size - i) + 1):
            ca = text[i + r - 1]
            cur = [r]
            for j, cb in enumerate(base, 1):
                cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
            prev = cur
            if r >= lo_n:
                d = cur[m]
                if d <= limit:
                    best = (i, i + r, d)
                    limit = d - 1
            if min(cur) > limit:
                break
    return best


@functools.lru_cache(maxsize=1 << 16)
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


def found_the_bombs(text: str) -> bool:
    """O texto é "X has found the bombs", com até 1/4 das letras trocadas (``bombsite.message_times``)."""
    phrase = canon(NOT_KILL_FUZZY[0])
    return _near(canon(text), phrase) <= int(len(phrase) * NOT_KILL_FUZZY_SHARE)


SIDE_ROUNDS = 3               # rounds do mapa em que a mensagem diz quem atacava, para ela dar o lado (``sides_by_message``)
FINDER_LETTERS = 3            # ... e as letras escritas antes de "has found the bombs" para o autor ser um adversário


def sides_by_message(maps, kills: dict) -> list:
    """(0.17.65) O nosso lado nos rounds do mapa em que o placar não o deu (nenhum rótulo lido, ou um placar só, que não decide,
    ``cause.for_decision``), por quem achou a bomb: "X has found the bombs" sai no feed quando o drone de quem ATACA a vê, e na live de uma
    tela só o texto diz se o X é nosso (``_system_nicks``). Cada round com a mensagem vota no lado em que começamos (a troca é depois do
    round 6, como no placar), e só vale com SIDE_ROUNDS rounds ou mais, todos de acordo, e com o nick de um dos nossos lido em pelo
    menos um (um nick nosso ilegível passaria por um deles). O autor que não é um dos nossos precisa ter o nome escrito. Devolve os
    mapas que mudaram; ``kills`` é o "kills" do leituras.json.gz.

    Na 1ª live em que o único placar que deu o lado o leu trocado, os 12 rounds do mapa tinham a mensagem: deles do 1 ao 6 e nossa do 7
    ao 12. Com o lado trocado, o plant nosso saía como dos adversários. Nos 27 mapas das lives de tela única de treino com o lado firme no
    placar, a mensagem dá o mesmo lado nos 27."""
    from .bombsite import _spans
    from .cause import ATK, DEF, other_side

    lines, changed = kills.get("linhas") or [], []
    seen: dict[int, tuple[bool, bool]] = {}         # (os recortes da mesma linha: num deles o nick pode ter saído pela metade)
    for row in kills.get("ocr") or []:
        if row[0] < len(lines) and found_the_bombs(row[2]):
            ours, named = seen.get(row[0], (False, False))
            seen[row[0]] = ours or bool(_system_nicks(row[2])), named or len(_finder(row[2])) >= FINDER_LETTERS
    found = sorted((lines[j]["t"], ours) for j, (ours, named) in seen.items() if ours or named)
    if not found:
        return changed
    spans = {id(ev): (lo, hi) for ev, _, lo, hi in _spans(maps)}
    for match in maps:
        half = 6
        votes, named = [], False
        for n, ev in enumerate(match.rounds[:2 * half]):
            lo, hi = spans.get(id(ev), (0.0, 0.0))
            who = {ours for t, ours in found if lo <= t < hi}
            if len(who) == 1:
                side = ATK if who == {True} else DEF
                votes.append(side if n < half else other_side(side))
                named |= who == {True}
        firm = any(ev.side and not ev.side_weak for ev in match.rounds)
        if firm or not named or len(votes) < SIDE_ROUNDS or len(set(votes)) > 1:
            continue
        for n, ev in enumerate(match.rounds[:2 * half]):
            ev.side, ev.side_weak = votes[0] if n < half else other_side(votes[0]), False
        changed.append(match)
    return changed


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
    # morte sem ninguém antes do nick (KILLER_LETTERS): ou o nosso morreu sozinho (a linha do feed
    # só tem ícones antes do nick), ou é o marcador do jogador no mapa ou o cartão do jogador
    # assistido, que não são linhas do feed (``killfeed.decide`` separa)
    bare: bool = False
    # numa morte nossa, o texto antes do nosso nick: quem matou ("Opponent", ``oponente``); não entra nas decisões
    other: str = field(default="", compare=False)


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
    junk = (len(_letters(after)) < JUNK_AFTER and not re.search(r"[.,]", after)
            and ENEMY_BEFORE.search(t[:s]) is not None)
    if len(_letters(after)) >= NICK_LETTERS and not junk:
        return FeedText(w, None, after)            # depois do nosso vem a vítima: o nosso matou
    if len(keep) >= 2 and len(_letters(_strip_tag(t[keep[-2][1]:s]))) < NICK_LETTERS:
        # dois nossos encostados: um matou o outro... ou são os marcadores de dois jogadores no
        # mapa, lado a lado (CAG 12/4 Villa round 6: "Kason.100T" e "Atom.100T" flutuando viravam a
        # morte do Atom, 2 min antes do primeiro kill): ``bare``, como a morte sem ninguém antes
        return FeedText(keep[-2][2], w, bare=True)
    return FeedText(None, w, bare=len(_letters(t[:s])) < KILLER_LETTERS, other=t[:s])


def _same_enemy(a: str, b: str) -> bool:
    return _lev(_letters(a)[:DUP_KEY], _letters(b)[:DUP_KEY]) <= DUP_DIST


def _key(enemy: str) -> str:
    """O texto do adversário só com letras e algarismos: a chave do nick no elenco (o "9" de
    "J9O.DZ" é o que separa esse nick de "Kyno.DZ": só pelas letras, "jodz" cabe em "kynodz" com
    uma troca)."""
    return re.sub(r"[^a-z0-9]", "", enemy)


def _roster_tol(nick: str) -> int:
    """Diferenças aceitas entre um texto e um nick do elenco: nenhuma nos nicks curtos (menos de
    ROSTER_FUZZY caracteres), 1 nos médios, 2 nos de ROSTER_FUZZY2 ou mais."""
    return 0 if len(nick) < ROSTER_FUZZY else 1 if len(nick) < ROSTER_FUZZY2 else 2


def _tag_only(k: str, r: str) -> bool:
    """As duas chaves só diferem no fim (a sigla do time), com até ROSTER_JUNK caracteres de lixo
    antes de uma delas: iguais até sobrarem ROSTER_TAG caracteres, ou menos, de cada uma."""
    for a, b in ((k, r), (r, k)):
        for junk in range(ROSTER_JUNK + 1):
            x = a[junk:]
            same = next((i for i, (c, d) in enumerate(zip(x, b)) if c != d), min(len(x), len(b)))
            if same >= NICK_LETTERS and max(len(x), len(b)) - same <= ROSTER_TAG:
                return True
    return False


def roster(enemies: list[str]) -> list[str]:
    """O elenco adversário, pelos textos de adversário das kills nossas (``FeedText.enemy``): cada
    chave (``_key``) lida ROSTER_MIN vezes ou mais, da mais lida para a menos. A chave que é um
    nick já aceito com lixo em volta (ou o contrário: o aceito é que tinha o lixo, e fica a mais
    curta, se ela não couber também em outro nick aceito), ou com ``_roster_tol`` trocas no fim
    (``_tag_only``), é o mesmo nick."""
    count: dict[str, int] = {}
    for e in enemies:
        k = _key(e)
        if len(k) >= NICK_LETTERS:
            count[k] = count.get(k, 0) + 1
    out: list[str] = []
    for k, n in sorted(count.items(), key=lambda kv: (-kv[1], kv[0])):
        if n < ROSTER_MIN:
            break
        for i, r in enumerate(out):
            if k in r and len(r) - len(k) <= ROSTER_JUNK:
                # (pedaço que cabe em dois nicks aceitos, "odz" de "j9odz" e de "kynodz", não é de nenhum)
                if not any(k in o for o in out if o is not r):
                    out[i] = k
                break
            if r in k or (_lev(k, r) <= _roster_tol(min(k, r, key=len)) and _tag_only(k, r)):
                break
        else:
            out.append(k)
    return out


def roster_nick(enemy: str, nicks: list[str]) -> str | None:
    """O nick do elenco que aparece no texto do adversário: inteiro lá dentro (com lixo em volta;
    o mais comprido, se houver mais de um) ou, se nenhum, com até ``_roster_tol`` diferenças.
    None se nenhum, ou se dois servem igualmente bem."""
    k = _key(enemy)
    whole = sorted((r for r in nicks if r in k), key=len, reverse=True)
    if whole:
        return whole[0] if len(whole) == 1 or len(whole[1]) < len(whole[0]) else None
    best = sorted((_near(k, r), r) for r in nicks)
    best = [(d, r) for d, r in best if d <= _roster_tol(r)]
    if not best or (len(best) > 1 and best[1][0] == best[0][0]):
        return None
    return best[0][1]


# A mensagem que o jogo põe no feed quando o jogador entra na partida (``entries``). Nas lives de
# tela única de treino, os textos dela ficam a até 0,12 de diferença (por letra) da frase, mesmo
# cortados ("oo>bemonitoredperourPrivacyPolicy", a linha aparecendo); todo o resto, a 0,50 ou mais.
ENTRY_PHRASE = "Voice chat may be monitored per our Privacy Policy"
ENTRY_SHARE = 0.25
ENTRY_MIN_LETTERS = 16
_ENTRY = canon(ENTRY_PHRASE)


def entry_text(text: str) -> bool:
    """O texto lido de uma linha do feed é a mensagem de entrada na partida (``ENTRY_PHRASE``),
    inteira ou cortada (com pelo menos ``ENTRY_MIN_LETTERS`` caracteres)."""
    t = canon(text or "")
    if len(t) < ENTRY_MIN_LETTERS:
        return False
    if len(t) >= len(_ENTRY):
        return _near(t, _ENTRY) <= int(len(_ENTRY) * ENTRY_SHARE)
    return _near(_ENTRY, t) <= int(len(t) * ENTRY_SHARE)


def entries(lines: list[Line], texts: list[list]) -> list[float]:
    """Os momentos (nascimento da linha) em que o jogador da tela entrou na partida: as linhas do
    feed com a mensagem "Voice chat may be monitored per our Privacy Policy" (``entry_text``) em
    algum recorte. Ela aparece quando a partida carrega para o jogador: em todas as partidas das
    lives de tela única de treino, uns 250-300 s antes da tela "ROUND 2" (antes dos bans do round
    1); no SR 12/16 STATS, 5 s antes da tela "ROUND 2": o jogador entrou depois do round 1
    (``rounds.match_entries``)."""
    found = {j for j, _, text, _ in texts if 0 <= j < len(lines) and lines[j].obs and entry_text(text)}
    return sorted(lines[j].birth for j in found)


def split_joined(lines: list[Line], texts: list[list], joined: list[list]) -> tuple[list[Line], list[list]]:
    """As linhas e os textos com a segunda metade de cada linha emendada como uma linha a mais (0.17.49). Uma linha do feed
    vive uns 5 s; quando a kill seguinte entra no lugar da que saiu com um desenho parecido (o mesmo matador e a mesma
    arma), o rastreio segue como se fosse a mesma e a 2ª kill não conta: JJ 11/12 Border round 12, "SpiriTz.100T
    JJBlaztful.5F" vista 22 vezes e, na segunda metade, "SpiriTz.100T ATKRival.5F" (a 5ª kill do round). A linha nova só
    entra se um recorte da segunda metade tem uma kill de outro adversário (``_another_kill``) ou uma morte nossa que os do
    começo não têm; a morte, só se todos os recortes da segunda metade dizem a mesma (um só pode ser a linha entrando,
    cortada antes da vítima, ``_late_kill``). Nasce uma vida antes do fim da emendada, depois do último recorte do começo.
    Repetida noutra linha rastreada, ela cai como qualquer repetição (``feed_lines``)."""
    first: dict[int, list[tuple[int, FeedText]]] = {}
    for j, k, text, _ in texts:
        if (p := parse(text)) is not None:
            first.setdefault(j, []).append((k, p))
    nicks = roster([p.enemy for ps in first.values() for _, p in ps if p.victim is None])
    late: dict[int, list[tuple[int, float, str, float]]] = {}
    said: dict[int, list[FeedText | None]] = {}
    for j, _, _, text, _ in joined:
        said.setdefault(j, []).append(parse(text))
    for j, k, t, text, score in joined:
        p = parse(text)
        if p is None or p.bare or not 0 <= j < len(lines) or lines[j].seen <= REBORN_LIFE:
            continue
        old = [q for _, q in first.get(j, [])]
        if p.victim is None:
            new = _another_kill(old, p, nicks)
        else:
            new = (len(said[j]) > 1 and all(q is not None and (q.killer, q.victim) == (p.killer, p.victim) for q in said[j])
                   and not any(_same_read(q, p) for q in old))
        if new:
            late.setdefault(j, []).append((k, t, text, score))
    if not late:
        return lines, texts
    lines, texts = list(lines), list(texts)
    for j, reads in sorted(late.items()):
        ln, (k, t, _, _) = lines[j], reads[0]
        end = t + (ln.seen - 1 - k) / FPS
        known = [ln.obs[k_].t for k_, _ in first.get(j, []) if k_ < len(ln.obs)]
        birth = min(t, max(end - ANOTHER_LIFE / FPS, max(known, default=ln.birth) + 1.0 / FPS))
        pos = ln.obs[-1].pos
        texts += [[len(lines), n, text, score] for n, (_, _, text, score) in enumerate(reads)]
        lines.append(Line(ln.tile, birth, int(round((end - birth) * FPS)) + 1,
                          [Obs(t_, pos, [(0.0, False, 0.0, False)] * len(NAMES), (0.0, False, 0.0, False))
                           for _, t_, _, _ in reads]))
    return lines, texts


def _another_kill(old: list[FeedText], p: FeedText, nicks: list[str]) -> bool:
    """A kill ``p``, lida na segunda metade de uma linha emendada, é outra que não a das leituras do começo dela (``old``)? A
    linha pode ser uma só, e o OCR trocar as letras na segunda metade: entre dois recortes da mesma linha (910 pares das 10
    telas únicas de treino), 7 saem com um nick ilegível ("Fukz.DZ" por "Fultz.DZ", "TBIful5F" por "JJBlaztful.5F"). Então a
    vítima tem que ser um nick do elenco e, com o mesmo nosso matando no começo, o começo tem que dar outro nick
    (``_other_enemy``)."""
    nick = roster_nick(p.enemy, nicks)
    mine = [q for q in old if q.killer == p.killer and q.victim is None]
    was = {n for q in mine if (n := roster_nick(q.enemy, nicks)) is not None}
    return nick is not None and (not mine or bool(was) and all(_other_enemy(n, nick) for n in was))


def feed_lines(lines: list[Line], texts: list[list], neighbors: list[list] | None = None,
               joined: list[list] | None = None) -> list[Line]:
    """As linhas do feed com as notas tiradas dos textos (``read``): cada recorte lido vira uma
    observação, com nota 1 para quem o texto diz que matou ou morreu. Recorte sem kill nossa no
    texto não conta; linha sem nenhum fica de fora. Com os textos das linhas vizinhas
    (``read_neighbors``), a leitura da vizinha vale como observação da linha rastreada que está
    naquele lugar no mesmo quadro; sem nenhuma, vai para ``_neighbor_lines``. Com os da segunda metade das linhas
    emendadas (``read_joined``), ela entra como uma linha a mais (``split_joined``)."""
    if joined:
        lines, texts = split_joined(lines, texts, joined)
    by: dict[int, list[tuple[int, FeedText, bool]]] = {}      # (observação, leitura, lida na faixa vizinha)
    said: dict[int, list[FeedText]] = {}                      # linha -> tudo o que foi lido dela (``Line.reads``)
    unread: dict[tuple[int, int], str] = {}                   # (linha, observação) -> texto sem kill nossa
    first: dict[int, tuple[int, str]] = {}                    # linha -> (observação, texto) da 1ª leitura com kill
    spare: dict[int, list[tuple[int, FeedText, str]]] = {}    # linha -> leituras do recorte tardio
    # linha -> nicks nossos de uma mensagem que não é kill lida nela: a mensagem apagando sai com
    # letras trocadas e passa por kill do mesmo nick (DZ 10/12 Kafe round 12: "GMZ.100T has left the
    # game" lida certa em dois recortes e "GMztooThaseteame" no terceiro, kill do GMZ)
    system: dict[int, set[str]] = {}
    for j, _, text, _ in texts:
        if names := _system_nicks(text):
            system.setdefault(j, set()).update(names)

    def message(j_: int, p_: FeedText) -> bool:
        return bool(system.get(j_)) and bool({p_.killer, p_.victim} & system[j_])

    for j, k, text, _ in texts:
        p = parse(text)
        if p is not None and message(j, p):
            p = None                    # (é a mensagem: conta como recorte sem kill nossa)
        if p is not None:
            said.setdefault(j, []).append(p)
        if k in CROP_OBS_LATE:
            # (o tardio pode passar das observações guardadas da linha: vale a última delas)
            if _late_kill(p) and 0 <= j < len(lines) and lines[j].obs:
                spare.setdefault(j, []).append((min(k, len(lines[j].obs) - 1), p, text))
            continue
        if p is not None and 0 <= j < len(lines) and 0 <= k < len(lines[j].obs):
            by.setdefault(j, []).append((k, p, False))
            first[j] = min(first.get(j, (k, text)), (k, text))
        elif p is None:
            unread[(j, k)] = text
    # os recortes tardios (CROP_OBS_LATE) só valem para a linha cujos primeiros recortes não deram
    # kill nem morte (o painel do TAB por cima do nick de quem matou)
    only_late = {j for j in spare if j not in by}
    for j in only_late:
        for k, p, text in spare[j]:
            by.setdefault(j, []).append((k, p, False))
            first[j] = min(first.get(j, (k, text)), (k, text))
    # fogo amigo nosso lido inteiro num recorte e cortado em outro da mesma linha: o cortado não é kill
    for j, ps in by.items():
        tks = [p for _, p, _ in ps if p.killer is not None and p.victim is not None]
        if tks:
            by[j] = [x for x in ps if not any(_cut_teamkill(x[1], q) for q in tks)]
    for j in by:
        by[j] = _drop_cut_deaths(by[j])
    center = [(lines[j].birth, p) for j, ps in by.items() for _, p, _ in ps]
    loose = []
    if neighbors:
        # (tela, quadro, posição) -> (linha, observação) das linhas rastreadas
        # (de trás para a frente: a linha a mais de ``split_joined``, no fim da lista, não toma o lugar de uma rastreada)
        slot = {(ln.tile, round(o.t * FPS), o.pos): (j, k) for j, ln in reversed(list(enumerate(lines)))
                for k, o in enumerate(ln.obs)}
        # linha rastreada com duas leituras diferentes no próprio texto (duas linhas do feed misturadas):
        # a vizinha não desempata
        mixed = {j for j, ps in by.items() if len({(p.killer, p.victim) for _, p, _ in ps}) > 1}
        own = {j: {(p.killer, p.victim) for _, p, _ in ps} for j, ps in by.items()}     # as leituras do próprio texto
        for j, k, side, text, _ in neighbors:
            p = parse(text)
            if p is None or k in CROP_OBS_LATE or not (0 <= j < len(lines) and 0 <= k < len(lines[j].obs)):
                continue
            ln, o = lines[j], lines[j].obs[k]
            owner = slot.get((ln.tile, round(o.t * FPS), o.pos + side))
            if owner is not None and (owner[0] in mixed or message(owner[0], p)):
                continue
            if owner is not None and own.get(owner[0], set()) == {(None, p.killer)} and p.victim is None and all(
                    lines[owner[0]].obs[k_].t < o.t for k_, _, nb in by[owner[0]] if not nb):
                # o texto da linha dizia "morreu X" e, depois, a vizinha lê no mesmo lugar "X matou":
                # era a linha entrando, cortada antes do nick da vítima (DZ 10/12 Kafe round 9)
                by[owner[0]] = [x for x in by[owner[0]] if x[2]]
                own[owner[0]] = set()
            if owner is not None and (not own.get(owner[0]) or (p.killer, p.victim) in own[owner[0]]):
                by.setdefault(owner[0], []).append((owner[1], p, True))
                said.setdefault(owner[0], []).append(p)
                first[owner[0]] = min(first.get(owner[0], (owner[1], text)), (owner[1], text))
            else:
                # sem linha rastreada naquele lugar, ou a linha rastreada dali tem outra leitura no
                # próprio texto (o rastreio ficou preso a um aviso grande do meio da tela e outra
                # linha do feed passou pelo lugar dela: DZ 10/12 Fortress round 2)
                took = side < 0 and p.victim is None and any(_took_place(lines, own, i, j) for i in own)
                loose.append((o.t, min(o.t, ln.birth - 1.0 / FPS) if side > 0 else ln.birth if took else o.t, (j, k),
                              ln.tile, o.pos + side, p, took))
    out = []
    late: list[tuple[int, Line]] = []
    # (nascimento, leitura) das kills nossas já contadas: linha com todos os recortes concordando
    # (com dois textos diferentes, a linha é de duas linhas do feed misturadas e não conta)
    kills: list[tuple[float, FeedText]] = []
    source: list[int] = []          # a linha rastreada de cada uma de ``kills``
    turned = _turned(lines, by)
    nicks = roster([p.enemy for ps in by.values() for _, p, _ in ps if p.victim is None])
    known: dict[str, str | None] = {}
    victims = {j: _victim_nick([p for _, p, neighbor in ps if not neighbor], nicks) for j, ps in by.items()}

    def same(q: FeedText, p: FeedText, neighbor: bool, dt: float) -> bool:
        """A kill ``p`` é a ``q`` já contada, nascida ``dt`` antes (ou depois)?"""
        if dt <= DUP_S and _same_read(q, p, neighbor):
            return True
        if dt > ROSTER_S or q.killer != p.killer or q.victim is not None or p.victim is not None:
            return False
        for e in (q.enemy, p.enemy):
            if e not in known:
                known[e] = roster_nick(e, nicks)
        return known[q.enemy] is not None and known[q.enemy] == known[p.enemy]

    # as linhas só lidas no recorte tardio ficam para o fim: se outra linha já deu a mesma kill, vale a outra
    for j in sorted(by, key=lambda j_: (j_ in only_late, lines[j_].birth, j_)):
        ln = lines[j]
        obs = []
        reads = {(p.killer, p.victim) for _, p, _ in by[j]}
        again = [p.victim is None and any(same(q, p, neighbor, abs(ln.birth - b)) and not _pushed_down(lines, turned, i, j, q)
                                          and not _other_enemy(victims[i], victims[j])
                                          for (b, q), i in zip(kills, source))
                 for _, p, neighbor in by[j]]
        if len(reads) == 1 and any(a and not x[2] for a, x in zip(again, by[j])):
            # um recorte da própria linha é a kill de uma linha já contada: a linha inteira é ela,
            # mesmo que o outro recorte tenha saído com mais letras trocadas (DZ 10/12 Fortress
            # round 11: "GMZ ... Tnjr.DZ" renascida depois do banner, lida "tnjr" e "ttnjr")
            continue
        for (k, p, neighbor), a in sorted(zip(by[j], again), key=lambda x: x[0][0]):
            if a:
                continue
            o = ln.obs[k]
            obs.append(Obs(o.t, o.pos, _names(p), (0.0, False, 0.0, False)))
        if obs and len(reads) == 1 and by[j][0][1].victim is None:
            kills.append((ln.birth, by[j][0][1]))
            source.append(j)
        if obs:
            line = Line(ln.tile, ln.birth, ln.seen, obs)
            line.reads = tuple(said.get(j, ()))
            line.bare = all(p.bare for _, p, _ in by[j])
            if line.bare and len(by[j]) < BARE_MIN_READS and all(o.pos >= 1 for o in ln.obs):
                continue                # o marcador do jogador no mapa (BARE_MIN_READS)
            out.append(line)
            late.append((j, line))
    _born_below(lines, late, unread, first)
    return out + _neighbor_lines(center, loose, nicks)


def _victim_nick(reads: list[FeedText], nicks: list[str]) -> str | None:
    """O nick do elenco adversário que os recortes da linha dão como a vítima do nosso; None se nenhum dá um, ou se dois
    recortes dão nicks diferentes."""
    found = {n for p in reads if p.killer is not None and p.victim is None and (n := roster_nick(p.enemy, nicks)) is not None}
    return found.pop() if len(found) == 1 else None


def _other_enemy(a: str | None, b: str | None) -> bool:
    """Dois nicks do elenco que não são o mesmo jogador escrito de dois jeitos: mais de DUP_DIST trocas entre eles, também só
    no começo, do tamanho do mais curto (a tag que o OCR não leu: "splff" e "splffevx"; num de 3 letras, "ald", mais de 1 já
    são dois), e um não está dentro do outro."""
    if a is None or b is None or a in b or b in a:
        return False
    n = min(len(a), len(b))
    return _lev(a, b) > DUP_DIST and _lev(a[:n], b[:n]) > min(DUP_DIST, n // 2)


def _drop_cut_deaths(reads: list[tuple[int, FeedText, bool]]) -> list[tuple[int, FeedText, bool]]:
    """Leitura mista nos recortes da própria linha (0.17.33): "morte de X" num recorte e "X matou"
    em outro. A morte sai quando (a) todos os recortes que a leram vêm antes do 1º que leu a kill: a
    linha entrando, cortada antes do nick da vítima (a ideia da vizinha do DZ 10/12 Kafe round 9,
    agora nos recortes da própria linha); ou (b) ela é "só o nick" (``FeedText.bare``): o recorte
    perdeu o adversário. Sem isso a linha mista não contava (DZ 12/14 STATS Clubhouse: "GMZ.100T.DZ7"
    antes de "GMZ10OTnjr.DZ7" no round 8, "Kason.100TJ90.DzR" e depois "oKasan.tooTnz" no 10). A
    morte lida depois da kill, com alguém antes do nick, continua valendo (JJ 12/9 Bank round 5)."""
    out = reads
    for x in sorted({p.killer for _, p, _ in reads if p.killer is not None and p.victim is None}):
        dead = [(k, p) for k, p, _ in out if p.killer is None and p.victim == x]
        if not dead:
            continue
        first_kill = min(k for k, p, _ in out if p.killer == x and p.victim is None)
        if max(k for k, _ in dead) < first_kill or all(p.bare for _, p in dead):
            out = [r for r in out if not (r[1].killer is None and r[1].victim == x)]
    return out


def _turned(lines: list[Line], by: dict[int, list[tuple[int, FeedText, bool]]]) -> dict[int, tuple[float, float, FeedText]]:
    """As linhas rastreadas cujo texto (os recortes da própria linha) troca de adversário uma vez,
    com o mesmo matador nosso: {linha: (hora do último recorte com o 1º adversário, hora do 1º com o
    outro, a 1ª leitura)}. Pode ser letra trocada pelo OCR ("Fultz"/"Fukz") ou a linha do feed que o
    rastreio seguia descendo uma posição e outra kill do mesmo jogador entrando no lugar dela
    (``_pushed_down`` separa)."""
    out = {}
    for j, ps in by.items():
        own = sorted((k, p) for k, p, neighbor in ps if not neighbor)
        if not own or own[0][1].victim is not None or len({(p.killer, p.victim) for _, p in own}) != 1:
            continue
        first = own[0][1]
        cut = next((i for i, (_, p) in enumerate(own) if not _same_read(first, p)), None)
        if cut is None or any(_same_read(first, p) for _, p in own[cut:]):
            continue
        out[j] = (lines[j].obs[own[cut - 1][0]].t, lines[j].obs[own[cut][0]].t, first)
    return out


def _pushed_down(lines: list[Line], turned: dict[int, tuple[float, float, FeedText]], i: int, j: int,
                 q: FeedText) -> bool:
    """A linha ``j`` repete a kill ``q`` já contada pela linha ``i`` porque é a linha do feed de
    ``i`` que desceu uma posição: ``j`` nasce logo abaixo de ``i`` entre o último recorte de ``i``
    com esse adversário e o primeiro com outro (``_turned``), e a kill nova entrou no lugar de cima.
    Aí ``j`` não é repetição: são duas kills do mesmo jogador (C9 5/12 Clubhouse round 11: o
    Spiritz mata "Centir" e "Rexen" em 1 s, e a 2ª sumia como repetição da 1ª)."""
    if i not in turned or i == j:
        return False
    last, change, first = turned[i]
    up, low = lines[i], lines[j]
    if low.tile != up.tile or not (last < low.birth <= change) or not low.obs or not _same_read(first, q):
        return False
    above = [o.pos for o in up.obs if abs(o.t - low.birth) < 0.5 / FPS]
    return bool(above) and low.obs[0].pos == above[0] + 1


def _took_place(lines: list[Line], own: dict[int, set], i: int, j: int) -> bool:
    """A linha ``j`` é a linha do feed que o rastreio ``i`` seguia, um lugar acima, e no lugar de ``i`` entrou uma linha
    nova: ``i`` durou mais que uma vida (duas linhas emendadas), e ``j``, com a mesma leitura, nasce logo acima do lugar de
    ``i`` antes de a primeira vida dela acabar."""
    up, low = lines[j], lines[i]
    return (low.seen > REBORN_LIFE and up.tile == low.tile and bool(own[i]) and own[i] == own.get(j)
            and low.birth < up.birth <= low.birth + ANOTHER_LIFE / FPS
            and up.obs[0].pos == 1 + max((o for o in low.obs if o.t <= up.birth), key=lambda o: o.t).pos)


def _born_below(lines: list[Line], out: list[tuple[int, Line]], unread: dict[tuple[int, int], str],
                first: dict[int, tuple[int, str]]) -> None:
    """No mesmo quadro, a linha de cima é a mais velha. Uma linha rastreada cujo 1º recorte ainda
    não mostrava a linha do feed (texto sem kill nossa e com outro fim: ``BORN_TAIL``) e que
    aparece embaixo de outra que "nasceu" depois dela nasceu em outra coisa (um aviso grande do
    meio da tela), e a linha do feed entrou depois no lugar: passa a nascer junto com a de cima (a
    ordem das duas fica a da posição). JJ 9/12 Villa round 7: a morte do Kason ganhava o nascimento
    do aviso "DROPPED THE DEFUSER" e passava na frente da do Hotancold, que estava em cima dela.
    Com o mesmo fim no 1º recorte, a linha já estava lá (o painel do fim do round por cima do nick
    de quem matou: "DEFATKSololicious.DZ") e o nascimento dela vale."""
    where = {j: {round(o.t * FPS): o.pos for o in lines[j].obs} for j, _ in out}
    for j, low in out:
        early = unread.get((j, CROP_OBS[0]))
        if early is None or j not in first or first[j][0] <= CROP_OBS[0]:
            continue
        tail = _letters(canon(early))[-BORN_TAIL:]
        if len(tail) == BORN_TAIL and _near(_letters(canon(first[j][1])), tail) <= BORN_TAIL_DIST:
            continue
        for i, up in out:
            if i != j and up.tile == low.tile and up.birth > low.birth and any(
                    f in where[j] and pos > where[j][f] for f, pos in where[i].items()):
                low.birth = max(low.birth, up.birth)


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
    la, lb = _letters(a.enemy), _letters(b.enemy)
    if _lev(la[:DUP_KEY], lb[:DUP_KEY]) <= dist:
        return True
    if min(_lev(la[1:DUP_KEY + 1], lb[:DUP_KEY]), _lev(la[:DUP_KEY], lb[1:DUP_KEY + 1])) <= DUP_SHIFT_DIST:
        return True
    na, nb = _nick(a.enemy), _nick(b.enemy)
    if min(len(na), len(nb)) >= DUP_NICK_MIN and _lev(na, nb) <= DUP_DIST:
        return True
    short, long_ = sorted((_nick(a.enemy), _nick(b.enemy)), key=len)
    return neighbor and len(short) >= NEIGHBOR_CLIP_MIN and long_.endswith(short)


def _cut_teamkill(p: FeedText, tk: FeedText) -> bool:
    """A leitura ``p`` ("K matou um adversário") é a linha de fogo amigo nosso ``tk`` ("K [arma] V",
    os dois do nosso time) cortada antes do fim do nick da vítima: o mesmo K, e o texto do
    "adversário" é o começo do nick de V ("Kason.100T Hota" de "Kason.100T Hotancold.100T"), depois
    de até TEAMKILL_JUNK caracteres de lixo e com até 1 diferença. Linha nosso→nosso nunca é kill."""
    if p.victim is not None or p.killer is None or tk.victim is None or p.killer != tk.killer:
        return False
    enemy, base = _letters(p.enemy), BASES[tk.victim]
    for junk in range(TEAMKILL_JUNK + 1):
        x = enemy[junk:]
        n = min(len(x), len(base))
        if n >= NICK_LETTERS and _lev(x[:n], base[:n]) <= 1:
            return True
    return False


def _their_roster(texts: list[list], parsed: dict[str, FeedText | None]) -> list[str]:
    """O elenco adversário para achar o fogo amigo deles (``their_teamkills``): ``roster`` dos
    adversários que morreram para os nossos (``FeedText.enemy``) e dos que mataram os nossos (o
    "nick.tag" logo antes do nosso nick numa morte com quem matou, THEIR_KILLER). ``parsed``: o
    ``parse`` de cada texto."""
    names = []
    for _, _, text, _ in texts:
        p = parsed[text]
        if p is None:
            continue
        if p.killer is not None and p.victim is None:
            names.append(p.enemy)
        elif p.victim is not None and p.killer is None and not p.bare:
            t = canon(text)
            ours = sorted(h[0] for w, b in BASES.items()
                          if (h := _find(t, b)) is not None and AFTER_NICK.match(t[h[1]:h[1] + 6]))
            m = THEIR_KILLER.search(t[:ours[-1]]) if ours else None
            if m:
                names.append(m.group(1))
    return roster(names)


def _roster_hits(key: str, nicks: list[str]) -> list[tuple[int, int, str]]:
    """(início, fim, nick) dos pedaços de ``key`` parecidos com os nicks do elenco (até
    ``_roster_tol`` diferenças), sem dois pedaços no mesmo lugar (fica o mais comprido), em ordem."""
    hits = []
    for r in nicks:
        tol, m = _roster_tol(r), len(r)
        found = []
        for i in range(len(key)):
            best = None
            for n in range(max(1, m - tol), m + tol + 1):
                if i + n > len(key):
                    break
                d = _lev(key[i:i + n], r)
                if d <= tol and (best is None or d < best[2]):
                    best = (i, i + n, d)
            if best:
                found.append(best)
        keep: list[tuple[int, int, int]] = []
        for x in sorted(found, key=lambda x_: (x_[2], x_[0])):
            if all(x[1] <= y[0] or x[0] >= y[1] for y in keep):
                keep.append(x)
        hits += [(a, b, r) for a, b, _ in keep]
    out: list[tuple[int, int, str]] = []
    for a, b, r in sorted(hits, key=lambda x: -(x[1] - x[0])):
        if all(b <= c or a >= d for c, d, _ in out):
            out.append((a, b, r))
    return sorted(out)


def their_line(text: str, nicks: list[str]) -> bool:
    """O texto é de uma linha de fogo amigo deles: nenhum nick nosso, não é mensagem do feed, e
    dois nicks diferentes do elenco adversário (``_their_roster``), em ordem, o 2º encostado no fim
    (até THEIR_TAIL caracteres depois dele). A sigla do time não decide nada: ela só é parte do
    texto do nick lido na própria live."""
    return parse(text) is None and _their_text(canon(text), nicks)


def _their_text(t: str, nicks: list[str]) -> bool:
    """``their_line`` para o texto ``t`` (em ``canon``) que ``parse`` já disse não ter nick nosso."""
    if not t or not_kill(t):
        return False
    key = _key(t)
    hits = _roster_hits(key, nicks)
    return len(hits) >= 2 and hits[-1][2] != hits[-2][2] and len(key) - hits[-1][1] <= THEIR_TAIL


def _finder(text: str) -> str:
    """O que está escrito antes de "has found the bombs": o nick de quem achou; "" se o texto começa na frase."""
    t = canon(text)
    size = len(canon("found the bombs"))
    at = min(range(max(1, len(t) - size + 1)), key=lambda i: _near(t[i:i + size], canon("found the bombs")))
    return re.sub(r"(has|have)$", "", re.sub(r"[^a-z0-9]", "", t[:at]))


def their_teamkills(lines: list[Line], texts: list[list]) -> list[tuple[float, int]]:
    """(nascimento, posição) das linhas rastreadas do feed com fogo amigo deles (um adversário
    matando outro: ``their_line`` em algum recorte, e nenhum recorte com um nick nosso), para o
    aviso do primeiro duelo (``killfeed.decide``). A posição é a do recorte que leu o fogo amigo.

    A regra do analista: o TK como 1ª linha do round fica "meio em aberto" (normalmente o OPK do
    próximo dos nossos que matou), então o primeiro duelo continua a 1ª linha com um dos nossos e
    o round ganha o aviso. Nas 7 lives de treino de tela única (4091 linhas do feed) o critério não
    achou nenhuma linha, nem falsa."""
    parsed: dict[str, FeedText | None] = {}
    for _, _, text, _ in texts:
        if text not in parsed:
            parsed[text] = parse(text)
    nicks = _their_roster(texts, parsed)
    if len(nicks) < 2:
        return []
    ours: set[int] = set()
    found: dict[int, int] = {}
    for j, k, text, _ in texts:
        if not 0 <= j < len(lines) or not lines[j].obs:
            continue
        if parsed[text] is not None:
            ours.add(j)
        elif j not in found and _their_text(canon(text), nicks):
            found[j] = k
    out = [(lines[j].birth, lines[j].obs[min(k, len(lines[j].obs) - 1)].pos) for j, k in found.items() if j not in ours]
    return sorted(out)


def _names(p: FeedText) -> list[tuple]:
    return [(1.0 if p.victim == w else 0.0, p.victim == w, 1.0 if p.killer == w else 0.0, p.killer == w) for w in NAMES]


def _neighbor_lines(center: list[tuple[float, FeedText]], loose: list[tuple], nicks: list[str]) -> list[Line]:
    """As linhas do feed que só aparecem nas faixas vizinhas dos recortes, num lugar sem linha
    rastreada: a mesma leitura (quem matou, quem morreu e, numa kill, o adversário) em
    NEIGHBOR_MIN_READS recortes ou mais, a menos de DUP_S um do outro, que nenhuma linha rastreada leu (a menos de
    DUP_S). Uma leitura só vale se o rastreio prova que ali entrou outra linha (``_took_place``) e a vítima é um nick do
    elenco adversário (``nicks``) que esse nosso não matou noutra linha rastreada (a menos de ROSTER_S). A de cima é mais
    velha que a linha do recorte (nasce um quadro antes dela); a de baixo, mais nova (nasce no primeiro recorte em que
    aparece)."""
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
        if len({r[2] for r in g}) < (NEIGHBOR_MIN_READS_DEATH if p.victim is not None and not p.bare else NEIGHBOR_MIN_READS):
            nick = roster_nick(p.enemy, nicks) if any(r[6] for r in g) else None
            if nick is None or any(abs(b - g[0][0]) <= ROSTER_S and q.killer == p.killer and q.victim is None
                                   and roster_nick(q.enemy, nicks) == nick for b, q in center):
                continue
        if any(abs(b - g[0][0]) <= DUP_S and _same_read(q, p, True) for b, q in center):
            continue
        if p.bare and any(abs(b - g[0][0]) <= DUP_S and q.killer == p.victim for b, q in center):
            # "morreu X" sem ninguém antes do nick, junto de uma linha rastreada "X matou": é essa
            # linha lida cortada na faixa vizinha ("Atom.or.z" por "Atom.100T Tnjr.DZ": DZ 7/12
            # Bank round 3)
            continue
        if any(abs(b - g[0][0]) <= DUP_S and _cut_teamkill(p, q) for b, q in center):
            # "K matou Hota", junto de uma linha rastreada "K [arma] Hotancold" (os dois nossos): é
            # essa linha de fogo amigo lida cortada na faixa vizinha, não uma kill de K
            continue
        obs = [Obs(r[0], r[4], _names(p), (0.0, False, 0.0, False)) for r in g]
        out.append(Line(g[0][3], min(r[1] for r in g), max(len(obs), MIN_OBS), obs))
        out[-1].bare = all(r[5].bare for r in g)
        out[-1].reads = tuple(r[5] for r in g)
    return out
