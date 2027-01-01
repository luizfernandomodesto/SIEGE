"""Relê o kill feed da GRADE linha por linha, com os dez nomes do vídeo, como quem confere a live olhando as imagens (0.17.63).

Pedido do analista (29/12): "os erros que você consegue pegar, o programa também tem que pegar". Quem confere a live abre os
recortes das linhas de cada round, escreve "MATADOR > VÍTIMA" em cada uma e compara com o que o programa gravou. Este módulo faz o
mesmo, sem usar nada do que decide as kills (os moldes e a rede do ``killfeed``): o ``nomegrade`` já aprendeu, só com este vídeo, a
letra de cada tela e os nicks dos adversários, e cada recorte é comparado com o desenho dos dez nomes (os 5 nossos e os deles), à
direita (o morto) e no meio da linha (quem matou). Vale também "YOU", que é o dono da tela na tela dele.

- ``of_video`` (só na análise: precisa dos recortes): a leitura de cada linha em cada tela, que fica gravada nas leituras (``KEY``).
- ``fill`` (na análise e na refação, igual): a transcrição de cada round, juntando as telas (``Row``), em ``RoundKills.reread``.
- ``correct`` (0.17.66): a kill que faltou e o 1º duelo trocado, só com a releitura firme; o que mudou fica em ``RoundKills.reread_fixes``.
- ``name_left`` (0.17.66): o adversário que ficou "?", por exclusão, só com a conta do round fechada.
- Quem compara o resto com o que o programa decidiu é a conferência (``conferencia_contas``, as regras "releitura_*").

Fora o que ``correct`` e ``name_left`` dizem (e a hora do lance que estava sem ela, ``momentos.reread_clocks``), só confere: não muda
kill, morte, nome nem hora de nada. A live de uma tela só (OCR) fica de fora, e a
leitura antiga, sem a chave, também: sem a transcrição nada é corrigido e as regras não acendem.
"""

from __future__ import annotations

import contextlib
import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from typing import NamedTuple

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
# until Action Phase", "X is the new Squad Leader", "Friendly Fire is now active", "Voice chat may be monitored per our
# Privacy Policy"
MESSAGES = ("bombs", "game", "Phase", "Leader", "active", "Policy")
# ... e a palavra das que acabam no nome do jogador, que parece o morto: "Reverse Friendly Fire has been activated for X" (só a mais
# comprida: "Friendly" borrado casa com os nomes dos nossos, e tirava kills de verdade de uma tela)
BEFORE = ("activated",)
MESSAGE_SEEN = .80                  # ... que casa pelo menos assim, e mais que qualquer nome


# ------------------------------------------------------------------------------------------------ a leitura de cada linha

class _Molds:
    """O desenho de cada nome em cada tela, já recortado: à direita (o morto) e em cada fração de px (o matador)."""

    def __init__(self, reader, names: list[str]):
        self.reader, self.names = reader, names
        self.tails, self.before = ([m for m in words if all(c in reader.font.index for c in m)] for words in (MESSAGES, BEFORE))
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

    def left(self, key, text: str, part: int) -> np.ndarray:
        if (key, text, part) not in self._left:
            rd, q = self.reader, (*key, part)
            top, bottom = self._rows(key)
            cols = np.where((rd.x[q] >= rd.left(text) - 6) & (rd.x[q] <= 5))[0]
            self._left[(key, text, part)] = np.ascontiguousarray(rd.draw(text, q)[top:bottom + 1, cols[0]:cols[-1] + 1], np.float32)
        return self._left[(key, text, part)]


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
        mold = molds.left(key, molds.names[n], part)
        likes[n], sizes[n] = max(likes[n], _best(y, mold)), mold.size

    for n in range(len(molds.names)):
        for part in COARSE:
            look(n, part)
    for n in np.argsort(-_weights(likes, sizes))[:FINE]:
        for part in range(BINS):
            if part not in COARSE:
                look(int(n), part)
    return likes, _weights(likes, sizes)


def _message(molds: _Molds, crop: np.ndarray, key, limit: int, like: float) -> bool:
    """Antes da coluna ``limit`` há uma palavra das mensagens que acabam no nome de um jogador (``BEFORE``), e ela casa mais que quem
    matou (``like``)."""
    (a, b), _ = molds.right(key)
    y = crop[a:b, :limit].astype(np.float32)
    return any(_best(y, molds.left(key, word, part)) >= max(MESSAGE_SEEN, like) for word in molds.before for part in COARSE)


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
    killer = _killer(molds, crop, key, limit)
    return None if _message(molds, crop, key, limit, killer[0].max()) else (dead, killer)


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


def of_video(maps, got, crops: dict, lines: list[dict], shown: dict[str, str], asked=frozenset(), names=None) -> dict:
    """O que vai para as leituras (``kills[KEY]``). ``got``: o que o ``nomegrade`` leu; ``shown``: como cada nome dele sai na
    planilha; ``names``: os adversários da partida, se não são os que ele achou (``nomegrade.closed``). Um erro aqui não tira os
    nomes: a releitura fica vazia, com o motivo."""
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
        names = got.names if names is None else names
        found = read(readers, names, got.ours, crops, [d["t"] for d in lines], asked, spans)
        # (cada nome uma vez só: dois adversários com o mesmo nome escrito seriam um)
        deles = [shown.get(n, nomegrade.written(n)) for n in names]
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
                began = action_start(ev.kills.moments)
                plays = [m.t for m in ev.kills.moments or () if m.t is not None]
                mine = [x for x in mine if x[2] >= began or any(abs(t - x[2]) <= SAME_LINE_S for t in plays)]
                rows = transcribe(mine, names, who, kills["linhas"], saved["nossos"])
                rows += _blind(kills, ev.kills.moments, saved, lo, hi + LATE_S)
                ev.kills.reread, ev.kills.reread_why = in_order(sorted(rows, key=lambda r: r.t), kills["linhas"]), ""
                name_teamkills(ev.kills, saved["nossos"])
                add_their_teamkills(ev.kills, saved["nossos"], saved["deles"])
    except Exception as exc:          # noqa: BLE001 (é só mais uma conferência)
        for ev in rounds:
            ev.kills.reread, ev.kills.reread_why = None, f"erro: {type(exc).__name__}"
        return
    with contextlib.suppress(Exception):       # (sem o conserto, a conferência avisa)
        if correct(rounds, saved["nossos"], saved["deles"]):
            from .killfeed import cap_kills

            cap_kills(maps)                    # (a trava das 5 é sempre o último passo das kills)
    with contextlib.suppress(Exception):       # (a hora do lance que ficou sem ela, pela linha relida dele: sem isto, ela só fica "?")
        from .momentos import reread_clocks

        reread_clocks(maps, kills)
    with contextlib.suppress(Exception):       # (por último, com as kills e as horas que ficaram; sem isto o nome só fica "?")
        name_left(maps, saved)


PROVEN = 3                          # lances da partida em que o programa e a releitura dão o mesmo nome a cada adversário (``name_left``)
BLANK = .08                         # ... e a parte dos lances da live que pode estar sem nome: a dúvida de um lance é rara, a de um jogador não
SHARP, SHARP_GAP = .92, 300.        # o nome que casa assim com o desenho numa tela, com esta folga, é ele, e não o de alguém parecido
AROUND = 2                          # ... e o que casa menos só vale se nenhum outro lance ficou "?" nos rounds até estes de distância


def name_left(maps, saved: dict) -> int:
    """(0.17.66) O adversário que ficou "?", por exclusão: o jogador nosso tem N lances contados no round, o feed relido tem as N linhas
    dele, e as que não são de um lance já com nome só podem ser as dos "?". Só preenche "?", e só se a conta fecha (``_left_out``): nome
    já dado, kill, morte e hora nunca mudam.

    O nick que a leitura aprendeu errado (um dos cinco não é ninguém, ou é outro duas vezes) manda as linhas de quem falta para o nome
    mais parecido, e o reserva que entrou num mapa só também. Por isso a partida só entra com os cinco nomes provados nela: ``PROVEN``
    lances ou mais em que o programa, que tem as próprias provas (a letra, o lobby, o TAB), deu a cada um deles o nome que a linha
    relida dá. E a live, ou a partida dela, só com poucos "?" (``BLANK``; uma partida cheia de "?" não tira os nomes das outras): sem um dos cinco, os lances dele ficam todos assim (nas 14 lives de treino, no
    máximo 5,5% dos lances; tirando de propósito um dos cinco delas, de 11% para cima; por partida, o que menos aparece tem 10,5% ou mais).

    O reserva que joga um pedaço da partida passa por essas duas: os cinco têm prova nos outros rounds, e os "?" dele são poucos na live.
    Mas a linha dele casa pior com o nome do titular mais parecido, e os "?" dele vêm juntos. Por isso o nome tem que casar com sobra
    (``SHARP`` e ``SHARP_GAP``), ou o "?" estar sozinho entre os rounds vizinhos (``AROUND``). Trocando de propósito o nick de um dos cinco num
    pedaço da partida, com os recortes de verdade de 10 lives, a folga dele foi até 248 onde casava ``SHARP``, e nenhum "?" ficou sozinho.
    ``saved``: a releitura gravada (``KEY``). Devolve quantos ganharam nome."""
    from .killfeed import ROUND_KILLS
    from .oponente import whole

    names = [*saved["nossos"], *map(whole, saved["deles"]), YOU]
    theirs = names[len(saved["nossos"]):-1]
    likes: dict = {}                    # (linha, metade, o nome, se é o do morto) -> quanto ele casou
    for line, part, _, _, killer, a, _, _, victim, b, *_ in saved["linhas"]:
        for key, like in ((line, part, names[killer], False), a), ((line, part, names[victim], True), b):
            likes[key] = max(likes.get(key, 0.), like)

    def sharp(row: Row, name: str) -> bool:
        dead = name == whole(row.victim)
        return row.gaps[dead] >= SHARP_GAP and max(likes.get((line, part, name, dead), 0.) for _, line, part in row.lines) >= SHARP
    games = [[ev.kills for ev in match.rounds if getattr(ev, "kills", None) is not None and ev.kills.reread and not ev.kills.not_read
              and ev.kills.abandoned is None and ev.kills.redone is None] for match in maps]
    plays = [m.opponent for game in games for rk in game for m in rk.moments or () if m.kind in KINDS]
    if len(set(theirs)) != ROUND_KILLS:
        return 0
    done = 0
    for match, game in zip(maps, games):
        same = Counter(name for rk in game for name in _agreed(rk, theirs))
        mine = [m.opponent for rk in game for m in rk.moments or () if m.kind in KINDS]
        if any(same[name] < PROVEN for name in theirs) or all(x.count(UNKNOWN) > BLANK * len(x) for x in (plays, mine)):
            continue
        blanks = [sum(m.kind in KINDS and m.opponent == UNKNOWN for m in ev.kills.moments or ()) if getattr(ev, "kills", None) else 0
                  for ev in match.rounds]
        for n, ev in enumerate(match.rounds):
            rk = ev.kills
            if not any(rk is x for x in game):
                continue
            alone = sum(blanks[max(0, n - AROUND):n + AROUND + 1]) == 1
            found = {}
            for who, kind in dict.fromkeys((m.who, m.kind) for m in rk.moments or () if m.opponent == UNKNOWN):
                left = _left_out(rk, who, kind, theirs)
                if alone or all(sharp(row, name) for name, row in left.values()):
                    found |= {i: name for i, (name, _) in left.items()}
            if found:
                rk.moments = [m._replace(opponent=found[i]) if i in found else m for i, m in enumerate(rk.moments)]
                done += len(found)
    return done


def _his_lines(rk, who: str, kind: str) -> dict[str, Row] | None:
    """{o adversário: a linha} dos lances de um dos nossos no feed relido, na ordem dele; None se uma delas não diz quem é. A linha que
    repete o nome de outra, lida por menos, é ela numa tela atrasada."""
    from .momentos import KILL
    from .oponente import whole

    out: dict[str, Row] = {}
    for x in rk.reread:
        me, other = (x.killer, x.victim) if kind == KILL else (x.victim, x.killer)
        if me != who:
            continue
        if other in (UNKNOWN, NONE, YOU) or x.either:
            return None
        other = whole(other)                   # (como ele sai no lance)
        was = out.get(other)
        if was is None or min(x.gaps) > min(was.gaps):
            out[other] = x
    return out


def _agreed(rk, theirs) -> list[str]:
    """Os nomes que o programa deu neste round e que a linha relida do lance também dá, com os dois nomes certos."""
    out = []
    for who, kind in dict.fromkeys((m.who, m.kind) for m in rk.moments or () if m.kind in KINDS):
        rows = _his_lines(rk, who, kind) or {}
        out += [m.opponent for m in rk.moments if (m.who, m.kind) == (who, kind) and m.opponent in rows and rows[m.opponent].sure
                and m.opponent in theirs and _near_in_time(m, rows[m.opponent])]
    return out


def _near_in_time(m, row: Row) -> bool:
    return m.t is not None and abs(m.t - row.t) <= AGAIN_S


def _left_out(rk, who: str, kind: str, theirs) -> dict[int, tuple[str, Row]]:
    """{índice do momento: (o adversário, a linha dele)} dos "?" de um dos nossos num round; {} se a conta não fecha."""
    from .momentos import KILL
    from .oponente import whole

    plays = [(i, m) for i, m in enumerate(rk.moments) if (m.who, m.kind) == (who, kind)]
    rows = _his_lines(rk, who, kind)
    if not rows or len(plays) != (rk.kills_of(who) if kind == KILL else int(who in rk.died)):
        return {}
    if any(min(x.gaps) < NEAR_GAP or other not in theirs for other, x in rows.items()):
        return {}
    named = [(m, rows.get(m.opponent)) for _, m in plays if m.opponent != UNKNOWN]
    blank = [(i, m) for i, m in plays if m.opponent == UNKNOWN]
    for _, m in plays:
        if m.opponent != UNKNOWN and (m.opponent not in rows or not _near_in_time(m, rows.pop(m.opponent))):
            return {}
    if len(rows) != len(blank):
        return {}
    # (cada adversário morre uma vez, e quem já morreu não mata mais)
    if kind == KILL:
        dead = {m.opponent for m in rk.moments if m.kind == KILL and m.who != who} | {
            whole(x.victim) for x in rk.reread if x.sure and x.killer != who}
        if dead & rows.keys():
            return {}
    elif any(x.sure and whole(x.victim) == other and x.t < row.t - ACTS_S for other, row in rows.items() for x in rk.reread):
        return {}
    # dois ou mais "?": o nome de cada um é o da linha na mesma ordem, se nem os lances nem as linhas nasceram juntos
    order = sorted(rows, key=lambda n: next(i for i, x in enumerate(rk.reread) if x is rows[n]))
    times, births = [m.t for _, m in blank], [rows[n].t for n in order]
    if None in times or any(b <= a for at in (times, births) for a, b in zip(at, at[1:])):
        return {}
    if not all(_near_in_time(m, rows[n]) for (_, m), n in zip(blank, order)):
        return {}
    # (os lances que já tinham nome e os de agora, na mesma ordem das linhas: senão um dos nomes de antes está trocado)
    together = [*named, *((m, rows[n]) for (_, m), n in zip(blank, order))]
    if any(a.t < b.t and x.t > y.t for a, x in together for b, y in together):
        return {}
    return {i: (n, rows[n]) for (i, _), n in zip(blank, order)}


TK_SCREENS = 2                      # telas com os dois nomes certos na linha do nosso fogo amigo (``name_teamkills``)


def name_teamkills(rk, ours) -> None:
    """(0.17.65) Quem matou na morte nossa que é fogo amigo nosso: "TK", como na live de uma tela só (``oponente``). Na grade quem dá o
    nome do matador só procura entre os adversários, e a linha "um dos nossos -> outro dos nossos" saía "?". A prova é a linha da
    transcrição com os dois nomes certos em TK_SCREENS telas ou mais e a morte contada dele nela. O nome certo só na soma das telas não
    basta: o adversário que não está entre os dez da partida sai com o nome do nosso mais parecido (nas 14 lives de treino com a
    transcrição, 16 linhas assim, 7 delas com folga de sobra, e nenhuma tela com os dois nomes certos; nos 3 fogos amigos, de 2 a 4 telas).
    Se o programa conta mais kills de quem matou naquela hora do que as linhas dele com um adversário morto, a do fogo amigo pode ser uma
    delas: fica como está, e a conferência avisa. Vale também contra o nome de adversário que o lance tiver: quem o deu só escolhia
    entre os 5 deles. Nenhuma kill nem morte muda."""
    from .momentos import DEATH, KILL
    from .oponente import TK

    moments, rows = list(rk.moments or ()), list(rk.reread or ())
    for row in rows:
        if not row.sure or row.tiles < TK_SCREENS or row.killer == row.victim or not {row.killer, row.victim} <= set(ours):
            continue

        def near(t) -> bool:
            return t is not None and abs(t - row.t) <= SAME_LINE_S
        kills = sum(m.kind == KILL and m.who == row.killer and near(m.t) for m in moments)
        if kills > sum(r.killer == row.killer and r.victim not in ours and near(r.t) for r in rows):
            continue
        at = [k for k, m in enumerate(moments) if m.kind == DEATH and m.who == row.victim and near(m.t)]
        if len(at) == 1:
            moments[at[0]] = moments[at[0]]._replace(opponent=TK)
    if rk.moments:
        rk.moments = moments


def add_their_teamkills(rk, ours, theirs) -> None:
    """(0.17.67) A morte deles sem kill nossa que só o feed relido mostrou: a linha "adversário -> outro adversário", com os dois nomes
    certos em TK_SCREENS telas ou mais. Entra em ``RoundKills.theirs``, como as que o ``feeddeles`` acha pelo desenho (que pede a linha
    nascida junto em 3 telas, na fileira de baixo): a conta do round fecha com ela, e a que abre o round ganha o aviso de sempre. Não
    entra se o morto morre também noutra linha, se passaria de 5 adversários mortos, ou se o programa contou ali uma kill que a releitura
    não mostra (a kill pode ser esta linha: quem avisa é a conferência). Nenhuma kill, morte nem 1º duelo muda."""
    from .killfeed import GROUP_GAP_S, ROUND_KILLS
    from .momentos import KILL

    if rk.not_read or rk.start_missing or rk.abandoned is not None:
        return
    rows = list(rk.reread or ())
    for row in rows:
        if (not row.sure or row.tiles < TK_SCREENS or row.either or row.killer == row.victim or not {row.killer, row.victim} <= set(theirs)
                or any(x is not row and x.victim == row.victim and x.dead for x in rows)
                or any(abs(t - row.t) <= AGAIN_S for t, _ in rk.theirs) or sum(rk.kills.values()) + len(rk.theirs) >= ROUND_KILLS):
            continue
        near = sum(m.kind == KILL and m.t is not None and abs(m.t - row.t) <= SAME_LINE_S for m in rk.moments or ())
        if near > sum(x.killer in ours and x.victim not in ours and abs(x.t - row.t) <= SAME_LINE_S for x in rows):
            continue
        rk.theirs = sorted([*rk.theirs, (row.t, "morte")])
        first = rk.first_event()
        if rk.their_teamkill is None and (first is None or row.t < first.t - GROUP_GAP_S):
            rk.their_teamkill = row.t


FIX_SCREENS = 2                     # telas da linha que corrige o programa (``correct``)


class Fix(NamedTuple):
    """O que a releitura mudou num round (``correct``)."""

    kind: str                       # "kill" ou "duelo"
    who: str                        # o jogador da linha
    was: str                        # o que o programa dizia: quantas kills, ou "OPD Fulano" ("" = nenhum)
    row: Row                        # a linha que provou


def correct(rounds, ours, theirs) -> bool:
    """(0.17.66, pedido do analista de 30/12: o programa olha as imagens de novo e conserta sozinho) Põe no round o que a releitura
    prova e o programa errou: a kill que ele não contou (``_missed_kill``) e o 1º duelo com as duas primeiras linhas trocadas
    (``_first_duel``). O que não passa nas provas fica como está, e a conferência avisa. Morte que falta, kill a mais e morte a mais
    nunca mudam aqui: não ver a linha não prova nada, e a morte não teve nenhum caso para medir. True se entrou alguma kill."""
    added = False
    for ev in rounds:
        rk = ev.kills
        if not rk.reread or rk.not_read or rk.abandoned is not None or rk.redone is not None:
            continue
        was = rk.opening
        if _missed_kill(rk, ours, theirs):
            added = True
            row = rk.reread_fixes[-1].row
            opens = not _before(rk.reread, row, ours)                          # (junto de outra linha: a ordem é a das telas)
            first = first_duel(rk, ours)
            if opens and first is not None and first[0] is row:
                rk.reread_opening = first[1]
            elif not opens and was is not None and rk.opening != was:          # (só por ter entrado na lista ela não muda o 1º duelo)
                rk.reread_opening = was
            if rk.opening != was:              # (a kill que faltava é a 1ª do round)
                rk.reread_fixes.append(Fix("duelo", rk.opening[0], _duel_text(was), row))
            if not opens:                      # (a lista de lances já tem a kill nova: não serve de segunda prova)
                continue
        _first_duel(rk, ours)
    return added


def _before(rows, row: Row, ours) -> bool:
    """Antes de ``row`` o feed relido tem uma linha que pode ser o 1º duelo? É a que tem um dos nossos, ou um nome que não deu para ler:
    a do morto certo, a que mais de uma tela mostra, ou o lance que só telas não lidas mostraram."""
    return any((x.dead or x.seen != 1) and {x.killer, x.victim} & {*ours, YOU, UNKNOWN} for x in rows[:rows.index(row)])


def _duel_text(duel) -> str:
    return " ".join(reversed(duel)) if duel else ""


def _missed_kill(rk, ours, theirs) -> bool:
    """A kill que falta: o feed relido tem uma linha certa a mais de um dos nossos, com os dois nomes certos em ``FIX_SCREENS`` telas ou
    mais, e o resto do round é igual (as kills dos outros quatro, nenhuma a menos, cada adversário morto uma vez e, com as mortes deles sem
    kill nossa, no máximo 5). Só com os cinco adversários lidos: com um nome a mais ou a menos, a mesma linha sai duas vezes."""
    from .killfeed import ROUND_KILLS, FeedEvent
    from .momentos import DOUBT, KILL, Moment

    if len(theirs) != ROUND_KILLS:
        return False
    mine = [x for x in rk.reread if x.sure and x.killer in ours and x.victim in theirs]
    count = Counter(x.killer for x in mine)
    more = [w for w in ours if count[w] != rk.kills_of(w)]
    if (len(more) != 1 or count[more[0]] != rk.kills_of(more[0]) + 1 or len({x.victim for x in mine}) != len(mine)
            or any(x.either for x in mine) or len(mine) + len(rk.theirs) > ROUND_KILLS):
        return False
    [who] = more
    left = [x for x in mine if x.killer == who]
    for t in [m.t for m in rk.moments or () if m.kind == KILL and m.who == who]:
        near = [x for x in left if t is not None and abs(x.t - t) <= AGAIN_S]
        if not near:                           # (uma kill dele que a releitura não vê: não se sabe qual é a que falta)
            return False
        left.remove(min(near, key=lambda x: abs(x.t - t)))
    if len(left) != 1 or left[0].tiles < FIX_SCREENS:
        return False
    [row] = left
    rk.reread_fixes.append(Fix("kill", who, str(rk.kills_of(who)), row))
    rk.kills[who] = rk.kills_of(who) + 1
    rk.events.append(FeedEvent(row.t, "kill", who, 1, row.tiles, clear=True))
    rk.events.sort(key=lambda e: (e.t, e.kind, e.who))
    if rk.moments is not None:                 # (a hora do relógio vem depois, em ``momentos.reread_clocks``)
        at = next((i for i, m in enumerate(rk.moments) if m.t is not None and m.t > row.t), len(rk.moments))
        rk.moments = [*rk.moments[:at], Moment(who, KILL, DOUBT, row.t, "", row.victim), *rk.moments[at:]]
    return True


def _play(row: Row, ours) -> tuple[str, str] | None:
    """(o jogador nosso, OPK ou OPD) da linha, se ela fosse o 1º duelo; None sem um dos nossos."""
    from .killfeed import OPD, OPK

    kill = row.killer in ours and row.victim not in ours
    who = row.killer if kill else row.victim
    return (who, OPK if kill else OPD) if who in ours else None


def first_duel(rk, ours) -> tuple | None:
    """(a 1ª linha do feed relido com um dos nossos, o 1º duelo que ela dá) do round em que ele não é o do programa; None se é, ou se
    a releitura não diz. A linha de antes dela em que a releitura não tem certeza dos dois nomes, com o do programa no lugar certo e
    em mais de uma tela, fica a favor dele (FearX 11/3 Chalet r4)."""
    from .killfeed import OPENING_NAMES

    rows = rk.reread
    duel = rk.opening if rows else None
    if duel is None or rk.fixed_opening is not None or rk.start_cut or rk.start_missing:
        return None
    x = next((x for x in rows if not x.seen or x.sure and {x.killer, x.victim} & {*ours, YOU}), None)
    if x is None or not x.seen or YOU in (x.killer, x.victim):          # (sem ``seen``: antes dele há um lance só em telas não lidas)
        return None

    def told(row: Row):
        play = _play(row, ours)
        return play and (OPENING_NAMES.get(play[0], play[0]), play[1])
    sides = [told(x), *(told(y) for y in rows[:rows.index(x)] if y.seen > 1)]
    return None if tuple(duel) in sides else (x, sides[0])


def _first_duel(rk, ours) -> None:
    """O 1º duelo: a 1ª linha do feed relido é a de outro lance, em ``FIX_SCREENS`` telas ou mais, e a lista de lances do próprio
    programa também começa por ele (a ordem das linhas na tela). Nas lives medidas quem errava era a barra de ícones, ou a kill que
    só entrou pela conta do round."""
    from .killfeed import OPK
    from .momentos import KILL

    got = first_duel(rk, ours)
    first = next((m for m in rk.moments or () if m.kind in KINDS), None)
    if got is None or first is None or got[0].seen < FIX_SCREENS:
        return
    row, duel = got
    who, kind = _play(row, ours)
    if first.who != who or (first.kind == KILL) != (kind == OPK) or first.t is None or abs(first.t - row.t) > AGAIN_S:
        return
    rk.reread_fixes.append(Fix("duelo", who, _duel_text(rk.opening), row))
    rk.reread_opening = duel


def action_start(moments) -> float:
    """A hora do vídeo em que a fase de ação do round começou (menos uma folga), pelo relógio dos lances dele: na preparação ninguém
    mata nem morre, e o que o feed mostra ali é treino contra bots ou mensagem do jogo. Sem dois lances que digam o mesmo, não se
    sabe (menos infinito)."""
    at = sorted(m.t - (ACTION_S - 60 * int(m.clock[0]) - int(m.clock[2:])) for m in moments or ()
                if m.t is not None and re.fullmatch(r"\d:\d\d", m.clock or ""))
    middle = at[len(at) // 2] if at else 0.
    agree = sum(abs(t - middle) <= SAME_CLOCK_S for t in at)
    return middle - EARLY_S if agree >= 2 and 2 * agree > len(at) else -np.inf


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
ONE_LINE_S = 2.                     # a linha que uma tela leu com outro morto (``_misread``) nasce no máximo a isto da mesma nas outras
ACTS_S = 5.                         # quem ainda mata ou morre isto depois não tinha morrido
SAME_LINE_S = 4.                    # a mesma linha em telas diferentes nasce no máximo a isto (cada transmissão tem o seu atraso)
AGAIN_S = 9.                        # ... e achada de novo na mesma tela, até isto depois
BLIND_S = 2.                        # ... e a linha de um lance que só se sabe a hora nasce a isto dela
LATE_S = 4.                         # a linha que nasce até isto depois do banner ainda é do round
ACTION_S = 180                      # a fase de ação começa em 3:00; o que nasceu antes disto dela não é kill (``action_start``) ...
EARLY_S, SAME_CLOCK_S = 5., 2.      # ... com esta folga, e com os lances concordando no começo dela até isto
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
    either: str = ""                # o outro morto que umas telas leram na mesma linha (``_misread``)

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
    """[(hora, tela, matador, morto, linha, metade)] das linhas em que dá para ler o morto, ou quem matou com folga."""
    told = [(x[2], x[3], _side(x, 4, names), _side(x, 8, names), x[0], x[1]) for x in items]
    return [x for x in told if x[3][2] or x[2][2] >= FIRM_GAP]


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


def transcribe(items: list[list], names: list[str], owner: dict[int, str], lines: list[dict], ours=()) -> list[Row]:
    """As linhas físicas de um trecho do vídeo, na ordem em que nasceram, a partir das leituras de cada tela (``read``). Primeiro
    entram as que têm os dois nomes certos: elas dizem que linhas existem, e as outras se juntam a uma delas. ``lines``: as das
    leituras (``kills["linhas"]``), com a fileira de cada linha em cada quadro; ``ours``: os nossos."""
    told = [(t, tile, *((owner.get(tile, YOU), *s[1:]) if s[0] == YOU else s for s in (killer, victim)), line, part)
            for t, tile, killer, victim, line, part in _told(items, names)]
    groups: list[dict] = []
    for t, tile, killer, victim, line, part in sorted(told, key=lambda x: (-_firm(x[2]) - _firm(x[3]), -_firm(x[3]), x[0], x[1])):
        near = [g for g in groups if (_same(victim[0], g["victim"][0]) or not victim[2] or not g["victim"][2])
                and (_same(killer[0], g["killer"][0]) or min(killer[2], g["killer"][2]) < FIRM_GAP)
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
    rows = _misread(sorted((_row(g["tiles"]) for g in groups), key=lambda r: r.t), ours)
    rows = [r for r in rows if r.killer or not _acts(rows, r.victim, r.t)]
    return _landed(_once(rows) if len(names) > TEN else rows)          # (sem um dos nomes deles, a linha dele sai com o de outro)


def _landed(rows: list[Row]) -> list[Row]:
    """Sem a linha pega entrando na tela: ela desliza da direita, e num quadro o nome de quem matou passa pelo lugar do morto, sem
    ninguém antes dele (CAG 10/12 Kafe r1). É a que uma tela só mostrou, colada na linha em que ele mata."""
    return [r for r in rows if r.killer or r.seen > 1
            or not any(x.sure and x.killer == r.victim and abs(x.t - r.t) <= SAME_LINE_S for x in rows)]


def _acts(rows: list[Row], name: str, t: float) -> bool:
    """Ele ainda mata ou morre numa linha certa bem depois de ``t``: a linha sem ninguém no lugar de quem matou não era a morte dele, era
    uma mensagem do jogo que acaba no nome ("Reverse Friendly Fire has been activated for Fulano")."""
    return name not in (UNKNOWN, YOU) and any(x.sure and x.killer and name in (x.killer, x.victim) and x.t > t + ACTS_S for x in rows)


def _misread(rows: list[Row], ours=()) -> list[Row]:
    """A mesma linha que telas diferentes leram com mortos diferentes: o mesmo matador no mesmo segundo, e nenhuma tela mostra as duas.
    Duas kills de verdade aparecem as duas nas telas que veem o feed. Fica o morto lido com mais folga, menos o que já tinha
    morrido ou ainda joga depois (os dois assim: "?", e a linha conta do mesmo jeito); o outro fica em ``either``. Os nossos nomes são
    certos: dois nossos mortos são duas mortes, menos o que uma tela só leu por pouco (``_blurred``)."""
    out: list[Row] = []
    for r in _blurred(rows, ours):
        was = next((x for x in reversed(out) if x.sure and r.sure and x.killer == r.killer != YOU and x.victim != r.victim
                    and not {x.victim, r.victim} & {*ours, YOU}
                    and abs(x.t - r.t) <= ONE_LINE_S and not {q[0] for q in x.lines} & {q[0] for q in r.lines}), None)
        if was is None:
            out.append(r)
            continue

        def lives(x: Row) -> bool:
            others = [y for y in rows if y is not was and y is not r]
            return _acts(others, x.victim, x.t) or any(y.sure and y.victim == x.victim and y.t < x.t for y in others)

        best, other = sorted((was, r), key=lambda x: (lives(x), -x.gaps[1]))
        out[out.index(was)] = Row(min(was.t, r.t), best.killer, UNKNOWN if lives(best) else best.victim, best.tiles, was.seen + r.seen,
                                  (round(was.gaps[0] + r.gaps[0], 1), best.gaps[1]), sorted(was.lines + r.lines), other.victim)
    return out


def _blurred(rows: list[Row], ours) -> list[Row]:
    """(0.17.67) Sem a morte nossa que é outra linha mal lida: uma tela só a mostrou, com o morto lido por pouco (``FIRM_GAP``), no mesmo
    segundo em que o mesmo matador mata outro dos nossos com os dois nomes certos em duas telas ou mais, e essa tela não mostra a outra
    linha (Outlast 1/9 Border round 7: 3 telas com o Atom morto, uma com "Kason" borrado, e o alerta dizia que ele morreu). Duas mortes
    de verdade aparecem as duas em cada tela que vê o feed. A tela conta para a linha que fica."""
    out = list(rows)
    for r in rows:
        if r.seen != 1 or r.victim not in ours or r.gaps[0] < FIRM_GAP or r.gaps[1] >= FIRM_GAP:
            continue
        was = next((x for x in out if x.sure and x.seen > 1 and x.killer == r.killer and x.victim in ours and x.victim != r.victim
                    and abs(x.t - r.t) <= ONE_LINE_S and not {q[0] for q in x.lines} & {q[0] for q in r.lines}), None)
        if was is not None:
            out[next(i for i, x in enumerate(out) if x is was)] = replace(
                was, t=min(was.t, r.t), seen=was.seen + 1, gaps=(round(was.gaps[0] + r.gaps[0], 1), was.gaps[1]), lines=sorted(was.lines + r.lines))
            out = [x for x in out if x is not r]
    return out


def _once(rows: list[Row]) -> list[Row]:
    """Ninguém morre duas vezes no round: a linha com o mesmo matador e o mesmo morto de uma anterior é ela, que uma tela mais atrasada
    mostrou ou que o rastreio achou de novo, e a que dá outro matador, lido por pouco, ao morto de uma lida com sobra
    (``CLEAR_GAP``) é ela mal lida."""
    out: list[Row] = []
    for r in rows:
        was = next((x for x in out if x.sure and r.sure and r.victim != UNKNOWN and (x.killer, x.victim) == (r.killer, r.victim)), None)
        if was is None:
            out.append(r)
        else:
            was.seen = len({tile for tile, *_ in was.lines} | {tile for tile, *_ in r.lines})
            was.tiles, was.gaps, was.lines = max(was.tiles, r.tiles), max(was.gaps, r.gaps, key=min), was.lines + r.lines
    clear = {r.victim for r in out if r.sure and r.gaps[0] >= CLEAR_GAP} - {UNKNOWN}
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
