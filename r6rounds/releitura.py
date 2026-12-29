"""Relê o kill feed da GRADE linha por linha, com os dez nomes do vídeo, como quem confere a live olhando as imagens (0.17.63).

Pedido do analista (29/12): "os erros que você consegue pegar, o programa também tem que pegar". Quem confere a live abre os
recortes das linhas de cada round, escreve "MATADOR > VÍTIMA" em cada uma e compara com o que o programa gravou. Este módulo faz o
mesmo, sem usar nada do que decide as kills (os moldes e a rede do ``killfeed``): o ``nomegrade`` já aprendeu, só com este vídeo, a
letra de cada tela e os nicks dos adversários, e cada recorte é comparado com o desenho dos dez nomes (os 5 nossos e os deles), à
direita (o morto) e no meio da linha (quem matou). Vale também "YOU", que é o dono da tela na tela dele.

- ``of_video`` (só na análise: precisa dos recortes): a leitura de cada linha em cada tela, que fica gravada nas leituras (``KEY``).
- ``fill`` (na análise e na refação, igual): a transcrição de cada round, juntando as telas (``Row``), em ``RoundKills.reread``.
- Quem compara com o que o programa decidiu é a conferência (``conferencia_contas``, as regras "releitura_*").

Só confere: não muda kill, morte, nome nem hora de nada. A live de uma tela só (OCR) fica de fora, e a leitura antiga, sem a chave,
também: sem a transcrição as regras não acendem.
"""

from __future__ import annotations

import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import cv2
import numpy as np

from . import nomegrade
from .feedletras import Y0, Y1
from .oponente import KINDS

KEY = "releitura"                   # em ``leituras["kills"]``: o que ``of_video`` leu
READER = 1                          # muda quando a leitura muda
YOU, UNKNOWN, NONE = "YOU", "?", ""
FLAT = 4.                           # recorte com menos contraste que isto não mostra letra
SLIDE = 1                           # o nome pode estar tantas linhas do recorte acima ou abaixo (as fileiras de cima não têm régua)
COARSE = (0, 3)                     # as frações de px da borda olhadas primeiro (``feedleitor.BINS``) ...
FINE = 3                            # ... e em todas elas só tantos nomes
VICTIM_SEEN = .60                   # sem um morto que case isto não é linha de kill (o cenário e as mensagens dão até 0,57)
APART, APART_GAP = .65, 15.         # dois recortes da mesma linha que dizem, cada um pelo menos assim, nomes diferentes são duas linhas
# a última palavra das mensagens do jogo, no lugar do morto: "X has found the bombs", "X has left the game", "Friendly Fire turned off
# until Action Phase", "X is the new Squad Leader", "Friendly Fire is now active"
MESSAGES = ("bombs", "game", "Phase", "Leader", "active")
MESSAGE_SEEN = .80                  # ... que casa pelo menos assim, e mais que qualquer nome


# ------------------------------------------------------------------------------------------------ a leitura de cada linha

class _Molds:
    """O desenho de cada nome em cada tela, já recortado: à direita (o morto) e em cada fração de px (o matador)."""

    def __init__(self, reader, names: list[str]):
        self.reader, self.names = reader, names
        self.tails = [m for m in MESSAGES if all(c in reader.font.index for c in m)]
        self._right: dict = {}
        self._left: dict = {}

    def key(self, tile: int, pos: int):
        """A régua da tela para a fileira: só as duas de baixo têm a delas."""
        return next((q for q in ((tile, pos), (tile, 1), (tile, 0)) if q in self.reader.screens), None)

    def _rows(self, key) -> tuple[int, int]:
        at = np.where(self.reader.rows[key] > 0)[0]
        return int(at[0]), int(at[-1])

    def right(self, key):
        if key not in self._right:
            rd, x = self.reader, self.reader.x[key]
            top, bottom = self._rows(key)
            c0, wide = rd.window[key][0], len(x)
            out = []
            for name in (*self.names, *self.tails):
                cols = np.where((x >= rd.left(name) - 6) & (x <= 5))[0]
                mold = np.ascontiguousarray(rd.draw(name, key)[top:bottom + 1, cols[0]:cols[-1] + 1], np.float32)
                out.append((mold, c0 + max(0, int(cols[0]) - 1), c0 + min(wide, int(cols[-1]) + 2)))
            self._right[key] = (max(0, Y0 + top - SLIDE), Y0 + bottom + 1 + SLIDE), out
        return self._right[key]

    def left(self, key, n: int, part: int) -> np.ndarray:
        if (key, n, part) not in self._left:
            rd, q = self.reader, (*key, part)
            top, bottom = self._rows(key)
            cols = np.where((rd.x[q] >= rd.left(self.names[n]) - 6) & (rd.x[q] <= 5))[0]
            self._left[(key, n, part)] = np.ascontiguousarray(rd.draw(self.names[n], q)[top:bottom + 1, cols[0]:cols[-1] + 1], np.float32)
        return self._left[(key, n, part)]


def _weights(likes: np.ndarray, pixels: np.ndarray) -> np.ndarray:
    """O peso de cada semelhança (a log-verossimilhança dela, como em ``nomegrade``)."""
    return -pixels * np.log(1 - np.minimum(.999, np.maximum(likes, 0)) ** 2) / 2


def _best(y: np.ndarray, mold: np.ndarray) -> float:
    if mold.shape[0] > y.shape[0] or mold.shape[1] > y.shape[1]:
        return -1.
    return float(cv2.matchTemplate(y, mold, cv2.TM_CCOEFF_NORMED).max())


def _victim(molds: _Molds, crop: np.ndarray, key) -> tuple[np.ndarray, np.ndarray] | None:
    """(a semelhança, o peso) de cada nome na borda direita do recorte; None se quem está lá é o fim de uma mensagem do jogo."""
    (a, b), found = molds.right(key)
    y = crop[a:b].astype(np.float32)
    likes = np.array([_best(y[:, c0:c1], mold) for mold, c0, c1 in found])
    n = len(molds.names)
    if max(likes[n:], default=0.) >= max(MESSAGE_SEEN, likes[:n].max()):
        return None
    return likes[:n], _weights(likes[:n], np.array([m.size for m, _, _ in found[:n]]))


def _killer(molds: _Molds, crop: np.ndarray, key, limit: int) -> tuple[np.ndarray, np.ndarray]:
    """O mesmo no meio da linha, antes da coluna ``limit``."""
    from .feedleitor import BINS

    (a, b), _ = molds.right(key)
    y = crop[a:b, :limit].astype(np.float32)
    likes, sizes = np.full(len(molds.names), -1.), np.zeros(len(molds.names))

    def look(n: int, part: int) -> None:
        mold = molds.left(key, n, part)
        likes[n], sizes[n] = max(likes[n], _best(y, mold)), mold.size

    for n in range(len(molds.names)):
        for part in COARSE:
            look(n, part)
    for n in np.argsort(-_weights(likes, sizes))[:FINE]:
        for part in range(BINS):
            if part not in COARSE:
                look(int(n), part)
    return likes, _weights(likes, sizes)


def _look(molds: _Molds, crop: np.ndarray, key, asked: bool):
    """((semelhança, peso) de cada nome como morto, o mesmo como matador) de um recorte; None sem linha de kill nele."""
    if crop[Y0:Y1].std() < FLAT:
        return None
    reader = molds.reader
    dead = _victim(molds, crop, key)
    if dead is None:
        return None
    n = int(dead[1].argmax())
    if dead[0][n] < VICTIM_SEEN and not asked:
        return None
    right, qx = reader.screens[key]["p"][:2]
    limit = max(40, int(right + (reader.left(molds.names[n]) if dead[0][n] >= VICTIM_SEEN else 0) / qx - 10))
    return dead, _killer(molds, crop, key, limit)


def _top(likes: np.ndarray, weights: np.ndarray) -> tuple[int, float, float, int]:
    """(o nome, a semelhança, a folga para o 2º, o 2º)."""
    order = np.argsort(-weights, kind="stable")
    return int(order[0]), float(likes[order[0]]), float(weights[order[0]] - weights[order[1]]), int(order[1])


def _apart(a, b) -> bool:
    """Dois recortes que dizem nomes diferentes: são duas linhas (o rastreio seguiu a nova no lugar da velha)."""
    return any(p[0] != q[0] and min(p[1], q[1]) >= APART and min(p[2], q[2]) >= APART_GAP
               for p, q in ((_top(*a[0]), _top(*b[0])), (_top(*a[1]), _top(*b[1]))))


def read(readers: list, names: list[str], ours: dict[str, str], crops: dict, born, asked=frozenset(), spans=None, tell=None) -> list[list]:
    """A leitura de cada linha do feed. ``readers``: os leitores do ``nomegrade`` já treinados (o das telas que duram e o das que a grade
    mostrou num round só), e cada tela é lida pelo primeiro que tem a régua dela; ``names``: os nomes dos adversários como
    ele os lê; ``ours``: os nossos; ``crops``: os do kills_linhas.npz; ``born``: a hora de cada linha; ``asked``: as linhas das kills
    e das mortes que o programa contou (lidas mesmo sem o morto à vista); ``spans``: só as linhas destes trechos.

    Cada item: [linha, metade (0 = o começo da linha, 1 = a segunda metade da que durou mais que uma vida), hora, tela, matador,
    semelhança, folga, 2º, morto, semelhança, folga, 2º], com os nomes pelo lugar deles em [os nossos, os deles, "YOU"]."""
    all_names = [*ours.values(), *names, YOU]
    crops = {k: np.asarray(crops[k]) for k in ("recortes", "linha", "t", "tela", "pos", "emendas", "emenda_linha", "emenda_t")
             if k in crops}
    readers = [_Molds(r, all_names) for r in readers]
    born = np.asarray(born, float)
    if spans is None:
        inside = np.ones(len(born), bool)
    else:
        inside = np.zeros(len(born), bool)
        for a, b in spans:
            inside |= (born >= a) & (born <= b)
    parts = defaultdict(list)            # (linha, metade) -> [(hora, tela, fileira, recorte)]
    tile_at: dict[int, int] = {}
    for i, line in enumerate(crops["linha"]):
        line = int(line)
        tile_at[line] = int(crops["tela"][i])
        if inside[line]:
            parts[(line, 0)].append((float(crops["t"][i]), int(crops["tela"][i]), int(crops["pos"][i]), crops["recortes"][i]))
    for i, line in enumerate(crops.get("emenda_linha", ())):
        line = int(line)
        if inside[line] and line in tile_at:     # (a fileira dele não foi guardada: a de baixo ou a de cima, a que casar)
            parts[(line, 1)].append((float(crops["emenda_t"][i]), tile_at[line], 0, crops["emendas"][i]))
    out = []
    for done, ((line, part), items) in enumerate(sorted(parts.items())):
        if tell is not None and done % 100 == 0:
            tell(done / len(parts))
        groups: list[list] = []          # os recortes que dizem a mesma coisa
        for t, tile, pos, crop in sorted(items, key=lambda x: x[0]):
            molds = next((m for m in readers if m.key(tile, pos) is not None), None)
            seen = None if molds is None else _look(molds, crop, molds.key(tile, pos), line in asked)
            if seen is None:
                continue
            group = next((g for g in groups if not any(_apart(x[1], seen) for x in g)), None)
            if group is None:
                groups.append([(t, seen)])
            else:
                group.append((t, seen))
        for n, group in enumerate(groups):
            sides = []
            for side in (1, 0):
                likes = np.max([x[1][side][0] for x in group], 0)
                weights = np.sum([x[1][side][1] for x in group], 0)
                k, like, gap, second = _top(likes, weights)
                sides += [k, round(like, 3), round(gap, 1), second]
            at = float(born[line]) if part == 0 and n == 0 else max(float(born[line]), group[0][0] - 1.)
            out.append([line, part, round(at, 2), tile_at[line], *sides])
    return out


def nothing(why: str) -> dict:
    """O que vai para as leituras quando nada foi relido: o motivo (``fill`` o põe nos rounds, e a conferência avisa)."""
    return {"leitor": READER, "nossos": [], "deles": [], "telas": [], "trechos": [], "linhas": [], "motivo": why, "tempo": 0.}


def of_video(maps, got, crops: dict, lines: list[dict], shown: dict[str, str], asked=frozenset()) -> dict:
    """O que vai para as leituras (``kills[KEY]``). ``got``: o que o ``nomegrade`` leu; ``shown``: como cada nome dele sai na
    planilha. Um erro aqui não tira os nomes: a releitura fica vazia, com o motivo."""
    t0, out = time.time(), nothing("")
    try:
        if got.reader is None or not got.names:
            return out | {"motivo": got.why or "sem os nomes dos adversários"}
        from .killfeed import reading_windows

        # sem o nick de um dos nossos, as linhas dele saem com o nome de outro: melhor não dizer nada desta live
        feed = nomegrade.Feed(*(np.asarray(crops[k]) for k in ("recortes", "linha", "tela", "pos")), np.array([d["t"] for d in lines], float))
        lost = sorted(n for n, like in nomegrade.own_likes(got.reader, feed, got.events, got.ours).items() if like < FIRM)
        if lost:
            return out | {"motivo": f"não li o nick de {', '.join(lost)}", "tempo": round(time.time() - t0, 1)}
        spans: list[list[float]] = []          # (os trechos dos rounds, juntos os que se tocam)
        for a, b in sorted((lo, hi + LATE_S) for _, lo, hi in reading_windows(maps)):
            if spans and a <= spans[-1][1]:
                spans[-1][1] = max(spans[-1][1], b)
            else:
                spans.append([a, b])
        readers = [got.reader, *got.few]
        found = read(readers, got.names, got.ours, crops, [d["t"] for d in lines], asked, spans)
        # (cada nome uma vez só: dois adversários com o mesmo nome escrito seriam um)
        deles = [shown.get(n, n) for n in got.names]
        deles = [n if deles.count(n) == 1 else f"{n} ({i})" for i, n in enumerate(deles, 1)]
        out |= {"nossos": list(got.ours), "deles": deles, "telas": sorted({int(q[0]) for r in readers for q in r.screens}),
                "trechos": [[round(a, 2), round(b, 2)] for a, b in spans], "linhas": found}
    except Exception as exc:          # noqa: BLE001 (é só mais uma conferência)
        out |= {"motivo": f"erro: {type(exc).__name__}: {exc}"}
    return out | {"tempo": round(time.time() - t0, 1)}


def _spans(maps):
    """(round, início, fim) de cada round: do fim das linhas do round de antes até logo depois do banner. No round com
    as kills do que o refez no jogo recriado (``RoundKills.redone``), o trecho é o do refeito (5F 5/25 Fortress r7). O round de banner
    não visto e o seguinte (``killfeed._holes``) se separam na pausa entre a última linha de um e a 1ª do outro."""
    from .killfeed import QUIET_S, _holes, _windows, redone_start

    done = set()
    again = {(n, new.t_start): new for n, match in enumerate(maps) for new in getattr(match, "discarded", [])}
    where = {id(ev): (n, match) for n, match in enumerate(maps) for ev in match.rounds}
    for ev, lo, hi, quiet in _windows(maps):         # (``quiet``: o feed ainda mostra as linhas do round de antes)
        if ev.kills is None:
            continue
        n, match = where[id(ev)]
        new = again.get((n, ev.kills.redone)) if ev.kills.redone is not None else None
        done.add(id(ev))
        if ev.kills.redone is None:
            yield ev, lo + quiet, hi
        elif new is not None:
            yield ev, redone_start(match, ev, new) + QUIET_S, new.t_start + hi - ev.t_start
    for ev, after, lo, hi in _holes(maps):
        ends = [[m.t for m in r.kills.moments or () if m.kind in KINDS and m.t is not None] if r.kills is not None else [] for r in (ev, after)]
        if not all(ends) or max(ends[0]) >= min(ends[1]):
            continue
        cut = (max(ends[0]) + min(ends[1])) / 2
        for r, a, b in (ev, lo + QUIET_S, cut), (after, cut, hi):
            if id(r) not in done and r.kills.redone is None:
                yield r, a, b


def fill(maps, kills: dict) -> None:
    """Põe em cada round a transcrição dele (``RoundKills.reread``). Sem ``KEY`` (a leitura de antes dela, a live de uma tela só) os
    rounds ficam sem ela e nenhuma regra acende. Com ``KEY`` e sem a transcrição (nada foi relido, um erro, o round que a refação pôs
    fora dos ``trechos`` lidos), o porquê fica em ``RoundKills.reread_why``: a conferência diz que ali ninguém conferiu."""
    saved = kills.get(KEY)
    if not saved:
        return
    rounds = [ev for match in maps for ev in match.rounds if getattr(ev, "kills", None) is not None]
    for ev in rounds:
        ev.kills.reread, ev.kills.reread_why = None, "o trecho dele não foi relido"
    if not saved.get("linhas"):
        for ev in rounds:
            ev.kills.reread_why = saved.get("motivo") or "não li nenhuma linha"
        return
    try:
        items, names = saved["linhas"], [*saved["nossos"], *saved["deles"], YOU]
        who = owners(items, names, saved["nossos"])
        for ev, lo, hi in _spans(maps):
            if any(a <= lo + .1 and hi <= b for a, b in saved["trechos"]):
                mine = [x for x in items if lo <= x[2] <= hi + LATE_S]
                rows = transcribe(mine, names, who, kills["linhas"]) + _blind(kills, ev.kills.moments, saved, lo, hi + LATE_S)
                ev.kills.reread, ev.kills.reread_why = in_order(sorted(rows, key=lambda r: r.t), kills["linhas"]), ""
    except Exception as exc:          # noqa: BLE001 (é só mais uma conferência)
        for ev in rounds:
            ev.kills.reread, ev.kills.reread_why = None, f"erro: {type(exc).__name__}"


def summary(saved: dict) -> str:
    if saved["motivo"]:
        return f"não deu ({saved['motivo']})"
    return f"{len(saved['linhas'])} leituras de {len({x[3] for x in saved['linhas']})} telas ({saved['tempo']:.0f} s)"


# ------------------------------------------------------------------------------------------------ a transcrição de cada round

FIRM, FIRM_GAP = .75, 40.           # um nome certo: casa pelo menos assim numa tela, e a folga dele (somadas as telas) é pelo menos esta
WEAK, WEAK_GAP = .62, 15.           # ... e o que sozinho não diz nada, só acompanha as outras telas
NEAR_GAP, CLEAR_GAP = 25., 100.     # o morto de uma linha em que quem matou tem a folga ``CLEAR_GAP`` basta ter a ``NEAR_GAP``: as linhas de
                                    # treino em que o morto saía errado com 25 ou mais tinham quem matou com 54 no máximo
NOBODY = .60                        # nenhum nome no lugar de quem matou: queda, explosivo próprio, ou alguém que não está nos dez
SAME_LINE_S = 4.                    # a mesma linha em telas diferentes nasce no máximo a isto (cada transmissão tem o seu atraso)
AGAIN_S = 9.                        # ... e achada de novo na mesma tela, até isto depois
BLIND_S = 2.                        # ... e a linha de um lance que só se sabe a hora nasce a isto dela
LATE_S = 4.                         # a linha que nasce até isto depois do banner ainda é do round
TEN = 10                            # os nomes de uma partida (mais o "YOU")
OWNER_VOTES, OWNER_SHARE = 3, .8    # o dono de uma tela ("YOU"): tantas linhas que as outras telas dão ao mesmo jogador nosso


@dataclass
class Row:
    """Uma linha física do feed, como as telas a mostraram."""

    t: float
    killer: str                     # um dos dez nomes; "?" se não dá para dizer; "" sem ninguém no lugar dele
    victim: str                     # um dos dez nomes, ou "?"
    tiles: int                      # em quantas telas os dois nomes estão certos
    seen: int                       # ... e em quantas a linha aparece (0: só nas que o leitor não lê, ``_blind``)
    gaps: tuple[float, float]       # a folga do nome de quem matou e a do morto, somadas as telas
    lines: list = field(default_factory=list)       # [(tela, linha, metade)]

    @property
    def sure(self) -> bool:
        """Os dois nomes são certos."""
        return min(self.gaps) >= FIRM_GAP

    @property
    def dead(self) -> bool:
        """O morto é certo (quem matou pode não ser). Com quem matou lido com sobra a linha é mesmo de kill, e o morto só tem de ser um
        dos dez."""
        return self.gaps[1] >= (NEAR_GAP if self.gaps[0] >= CLEAR_GAP else FIRM_GAP)


def _side(item: list, at: int, names: list[str]) -> tuple[str, float, float]:
    """(o nome, a semelhança, a folga) de um lado de uma linha lida; "?" ou "" com folga 0 se não dá para dizer."""
    n, like, gap, _ = item[at:at + 4]
    if like >= WEAK and gap >= WEAK_GAP:
        return names[n], like, gap
    return (NONE if like < NOBODY else UNKNOWN), like, 0.


def _firm(side) -> bool:
    return side[1] >= FIRM and side[2] >= FIRM_GAP


def _same(a: str, b: str) -> bool:
    return a == b or YOU in (a, b)


def _told(items: list[list], names: list[str]) -> list[tuple]:
    """[(hora, tela, matador, morto, linha, metade)] das linhas em que dá para ler o morto, ou quem matou com certeza."""
    told = [(x[2], x[3], _side(x, 4, names), _side(x, 8, names), x[0], x[1]) for x in items]
    return [x for x in told if x[3][2] or _firm(x[2])]


def owners(items: list[list], names: list[str], ours) -> dict[int, str]:
    """{tela: o jogador nosso que é o dono dela}: na tela dele o nick dele é "YOU", e as outras telas dizem quem é. Sem outra tela que
    diga, é o único dos cinco que nunca aparece com o nome nela."""
    told = _told(items, names)
    votes: dict[int, Counter] = defaultdict(Counter)
    for t, tile, killer, victim, *_ in told:
        for you, other, at in ((killer, victim, 0), (victim, killer, 1)):
            if you[0] != YOU or not _firm(you) or not _firm(other):
                continue
            near = {o[2 + at][0] for o in told if o[1] != tile and abs(o[0] - t) <= SAME_LINE_S
                    and o[3 - at][0] == other[0] and _firm(o[2 + at]) and o[2 + at][0] in ours}
            if len(near) == 1:
                votes[tile][near.pop()] += 1
    out = {}
    for tile, found in votes.items():
        who, n = found.most_common(1)[0]
        if n >= OWNER_VOTES and n >= OWNER_SHARE * found.total():
            out[tile] = who
    there: dict[int, set] = defaultdict(set)
    for _, tile, *sides, _, _ in told:
        there[tile] |= {s[0] for s in sides if _firm(s)}
    for tile, seen in there.items():
        left = set(ours) - seen
        if YOU in seen and tile not in votes and len(left) == 1:
            out[tile] = left.pop()
    return out


def _blind(kills: dict, moments, saved: dict, lo: float, hi: float) -> list[Row]:
    """Os lances de um trecho que o programa leu só em telas que o leitor não lê (fora de ``saved["telas"]``): a grade muda quando
    alguém cai, e a que dura um round só pode não dar os recortes que medem a letra dela (o SR 14/7 Consulate r4 inteiro). Sem eles, o
    que o programa contou ali pareceria não estar no feed. O lance que veio sem as linhas dele (``moments``) é um desses se na hora
    dele nasceu linha numa dessas telas e em nenhuma das outras (FaZe 5/3 Chalet r2, a kill e a morte do Kason)."""
    from .momentos import KILL
    from .oponente import KEY as NAMED

    lines, told = kills["linhas"], set(saved["telas"])
    out = []
    for _, _, kind, who, at, _ in (kills.get(NAMED) or {}).get("lances") or ():
        if at and not any(lines[i]["tela"] in told for i in at):
            out.append((min(lines[i]["t"] for i in at), kind, who, [(lines[i]["tela"], i, 0) for i in at]))
    seen = [x[2] for x in saved["linhas"]]
    for m in moments or ():
        if m.kind in KINDS and m.t is not None and lo <= m.t <= hi and not any(abs(t - m.t) <= BLIND_S for t in seen) and not any(
                (kind, who) == (KINDS[m.kind], m.who) and abs(t - m.t) <= SAME_LINE_S for t, kind, who, _ in out):
            at = [(d["tela"], i, 0) for i, d in enumerate(lines) if d["tela"] not in told and abs(d["t"] - m.t) <= BLIND_S]
            if at:
                out.append((m.t, KINDS[m.kind], m.who, at))
    return [Row(t, *((who, UNKNOWN) if kind == KINDS[KILL] else (UNKNOWN, who)), 0, 0, (0., 0.), at)
            for t, kind, who, at in out if lo <= t <= hi]


def _together(a: dict, b: dict) -> bool:
    """Duas linhas da mesma tela à vista no mesmo quadro, em fileiras diferentes: não são a mesma, digam o que disserem os nomes."""
    at = {o[0]: o[1] for o in a["obs"]}
    return any(at.get(o[0], o[1]) != o[1] for o in b["obs"])


def transcribe(items: list[list], names: list[str], owner: dict[int, str], lines: list[dict]) -> list[Row]:
    """As linhas físicas de um trecho do vídeo, na ordem em que nasceram, a partir das leituras de cada tela (``read``). Primeiro
    entram as que têm os dois nomes certos: elas dizem que linhas existem, e as outras se juntam a uma delas. ``lines``: as das
    leituras (``kills["linhas"]``), com a fileira de cada linha em cada quadro."""
    told = [(t, tile, *((owner.get(tile, YOU), *s[1:]) if s[0] == YOU else s for s in (killer, victim)), line, part)
            for t, tile, killer, victim, line, part in _told(items, names)]
    groups: list[dict] = []
    for t, tile, killer, victim, line, part in sorted(told, key=lambda x: (-_firm(x[2]) - _firm(x[3]), -_firm(x[3]), x[0], x[1])):
        near = [g for g in groups if (_same(victim[0], g["victim"][0]) or not victim[2] or not g["victim"][2])
                and (_same(killer[0], g["killer"][0]) or not _firm(killer) or not _firm(g["killer"]))
                and abs(t - g["t"]) <= (AGAIN_S if part or tile in g["tiles"] else SAME_LINE_S)
                and not any(_together(lines[line], lines[x[3]]) for x in g["tiles"].get(tile, ()))]
        if near:
            found = min(near, key=lambda g: abs(t - g["t"]))
        else:
            found = {"t": t, "killer": killer, "victim": victim, "tiles": defaultdict(list)}
            groups.append(found)
        found["tiles"][tile].append((t, killer, victim, line, part))
        for side, now in (("killer", killer), ("victim", victim)):
            was = found[side]
            if (now[2] > 0, now[0] != YOU, now[2]) > (was[2] > 0, was[0] != YOU, was[2]):
                found[side] = now
    rows = sorted((_row(g["tiles"]) for g in groups), key=lambda r: r.t)
    return _landed(_once(rows) if len(names) > TEN else rows)          # (sem um dos nomes deles, a linha dele sai com o de outro)


def _landed(rows: list[Row]) -> list[Row]:
    """Sem a linha pega entrando na tela: ela desliza da direita, e num quadro o nome de quem matou passa pelo lugar do morto, sem
    ninguém antes dele (CAG 10/12 Kafe r1). É a que uma tela só mostrou, colada na linha em que ele mata."""
    return [r for r in rows if r.killer or r.seen > 1
            or not any(x.sure and x.killer == r.victim and abs(x.t - r.t) <= SAME_LINE_S for x in rows)]


def _once(rows: list[Row]) -> list[Row]:
    """Ninguém morre duas vezes no round: a linha com o mesmo matador e o mesmo morto de uma anterior é ela, que uma tela mais atrasada
    mostrou ou que o rastreio achou de novo, e a que dá outro matador, lido por pouco, ao morto de uma lida com sobra
    (``CLEAR_GAP``) é ela mal lida."""
    out: list[Row] = []
    for r in rows:
        was = next((x for x in out if x.sure and r.sure and (x.killer, x.victim) == (r.killer, r.victim)), None)
        if was is None:
            out.append(r)
        else:
            was.seen = len({tile for tile, *_ in was.lines} | {tile for tile, *_ in r.lines})
            was.tiles, was.gaps, was.lines = max(was.tiles, r.tiles), max(was.gaps, r.gaps, key=min), was.lines + r.lines
    clear = {r.victim for r in out if r.sure and r.gaps[0] >= CLEAR_GAP}
    return [r for r in out if not r.sure or r.gaps[0] >= CLEAR_GAP or r.victim not in clear]


def _row(tiles: dict[int, list]) -> Row:
    """A linha física, com o que cada tela leu dela: de cada tela vale a melhor leitura, e a folga dos nomes se soma."""
    sides, firm = [], []
    for at in (1, 2):
        weight: Counter = Counter()
        like: dict[str, float] = {}
        nobody = 0
        for reads in tiles.values():
            name, sees, gap = max((x[at] for x in reads), key=lambda s: s[2])
            nobody += name == NONE
            weight[name] += gap
            like[name] = max(like.get(name, 0.), sees)
        named = [n for n in weight if weight[n] and n != YOU] or [n for n in weight if weight[n]]
        if not named:                           # (nenhum nome: "" se a maioria das telas não vê ninguém ali)
            sides.append((NONE if 2 * nobody > len(tiles) else UNKNOWN, 0.))
            continue
        best = max(named, key=weight.get)
        gap = weight[best] + (weight[YOU] if best != YOU else 0.) - max((weight[n] for n in weight if n not in (best, YOU)), default=0.)
        sides.append((best, gap if like[best] >= FIRM or like.get(YOU, 0.) >= FIRM else min(gap, FIRM_GAP - 1)))
    (killer, a), (victim, b) = sides
    for reads in tiles.values():
        firm.append(any(_firm(k) and _firm(v) and _same(k[0], killer) and _same(v[0], victim) for _, k, v, *_ in reads))
    births = sorted(min(x[0] for x in reads) for reads in tiles.values())
    return Row(births[(len(births) - 1) // 2], killer, victim, sum(firm), len(tiles), (round(max(0., a), 1), round(max(0., b), 1)),
               [(tile, line, part) for tile, reads in sorted(tiles.items()) for *_, line, part in reads])


def in_order(rows: list[Row], lines: list[dict]) -> list[Row]:
    """As linhas na ordem em que entraram no feed. A hora de duas telas não se compara (cada transmissão tem o seu atraso): quem
    decide entre duas linhas quase juntas são as telas que mostram as duas. Com as duas à vista, a de cima é a mais velha; senão,
    a que nasceu antes. ``lines``: as das leituras (``kills["linhas"]``), com a fileira de cada linha em cada quadro."""
    first = [{tile: line for tile, line, part in reversed(r.lines) if part == 0} for r in rows]

    def older(a: int, b: int) -> int:
        votes = 0
        for tile in first[a].keys() & first[b].keys():
            x, y = lines[first[a][tile]], lines[first[b][tile]]
            if x is y:
                continue
            at = {o[0]: o[1] for o in x["obs"]}
            above = sum((at[o[0]] > o[1]) - (at[o[0]] < o[1]) for o in y["obs"] if o[0] in at)
            votes += (above > 0) - (above < 0) if above else (x["t"] < y["t"]) - (x["t"] > y["t"])
        return votes

    order = list(range(len(rows)))
    for _ in order:
        swapped = False
        for i in range(len(order) - 1):
            a, b = order[i], order[i + 1]
            if rows[b].t - rows[a].t <= SAME_LINE_S and older(a, b) < 0:
                order[i], order[i + 1], swapped = b, a, True
        if not swapped:
            break
    return [rows[i] for i in order]
