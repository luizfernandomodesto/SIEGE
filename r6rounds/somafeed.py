"""A linha do kill feed lida pela soma das telas (0.17.67).

Cada tela da grade mostra a mesma linha do feed, e a rede (``feedalt.net_probs``) lê cada uma sozinha. Na grade em que as telas são
pequenas ou mudaram de tamanho no meio do mapa, nenhuma delas chega à nota que vale por si, mas as quatro apontam para o mesmo nome:
no Cyclops 4/11 Villa round 9 a linha da 1ª kill saía "Hotancold" com 0,40, 0,30, 0,75 e 0,84, e a do Kason, que uma tela só lia
direito, saía como do Spiritz. Aqui as probabilidades das telas são multiplicadas ("rede_todas" da segunda leitura, a rede em toda
tela com a régua), e o nome é o que ganha de todo o resto junto.

Isso só fala no round que não fecha a conta (ganho por eliminação com kill faltando, o aviso "faltam N" de
``killfeed.round_doubts``) e só quando a soma fecha a conta inteira sozinha: exatamente as 5 kills, cada uma numa linha de
``TILES`` telas ou mais com ``MARGIN`` de folga, com todas as mortes nossas já lidas, sem contradizer quem estava vivo nem uma kill lida
com certeza. Se não fecha, nada muda, e o round segue com o aviso de antes.

A mesma linha que uma tela perde no meio e acha de novo não conta duas vezes (``_back``, e ``plays`` pede metade das telas): sem isso,
no round com uma linha perdida de verdade, a repetida fecharia a conta no lugar dela.

Medido nas 4 lives de treino de 29/12: a soma fecha em 5 em 68 rounds ganhos por eliminação e dá as kills certas nos 68. Com só 2, 3 ou
4 das telas, fecha 1.451 vezes, todas certas; tirando de propósito uma linha de kill de cada round, nunca fecha com o nome errado."""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field, replace

from . import killfeed as kf

TILES = 2            # telas que leram a linha ...
MARGIN = 2.0         # ... e a folga do nome sobre o segundo, em logaritmo (7 vezes)
SPAN_S = 2.0         # a mesma linha nas telas adiantadas e atrasadas
MIN_SEEN = 4         # a linha vista menos que isto (2 s) é pedaço de outra coisa
FLOOR = 0.003        # nenhuma tela sozinha tira um nome da conta
CUT_S = 2.0          # a linha que saiu da tela até isto depois de nascer foi cortada (a inteira fica de 2,5 a 3 s) ...
BACK_S = 1.5         # ... e a que volta igual nela, até isto depois, é a mesma
SAME = 0.05          # a parte em que a linha da tela e a do grupo dizem a mesma coisa, para se juntarem
EVENT_S = 2.0        # a linha da soma e o lance já lido são o mesmo
OTHER = "?"


@dataclass
class Row:
    """Uma linha do feed, somada nas telas."""
    t: float
    lines: list = field(default_factory=list)
    killer: list = field(default_factory=lambda: [0.0] * (len(kf.NAMES) + 1))
    victim: list = field(default_factory=lambda: [0.0] * (len(kf.NAMES) + 1))

    def add(self, line, killer: list, victim: list) -> None:
        self.lines.append(line)
        self.killer = [a + math.log(p) for a, p in zip(self.killer, killer)]
        self.victim = [a + math.log(p) for a, p in zip(self.victim, victim)]

    def like(self, killer: list, victim: list) -> float:
        return (sum(a * b for a, b in zip(_probs(self.killer), killer))
                * sum(a * b for a, b in zip(_probs(self.victim), victim)))


def _probs(logs: list) -> list:
    top = max(logs)
    vals = [math.exp(x - top) for x in logs]
    return [v / sum(vals) for v in vals]


def _with_other(five) -> list:
    """As 5 notas da rede e o que sobra (outro nome)."""
    vals = [max(FLOOR, float(p)) for p in five]
    return vals + [max(FLOOR, 1.0 - sum(float(p) for p in five))]


def _said(logs: list) -> tuple[str, float]:
    """(nome, folga sobre o segundo)."""
    order = sorted(range(len(logs)), key=lambda i: -logs[i])
    return (*kf.NAMES, OTHER)[order[0]], logs[order[0]] - logs[order[1]]


def _back(ln, before: list) -> bool:
    """A linha ``ln`` é uma de ``before`` (as anteriores da mesma tela) que sumiu no meio e foi achada de novo, com os mesmos nomes? A kill
    seguinte empurra a linha para cima, e o rastreio às vezes a perde nessa hora (M80 27/8 Labs round 4 e Outlast 28/8 Labs round 4: a mesma
    kill sairia duas vezes)."""
    n = len(kf.NAMES)

    def same(a: list, b: list) -> float:
        return sum(p * q for p, q in zip(_probs([math.log(x) for x in _with_other(a)]), _probs([math.log(x) for x in _with_other(b)])))

    return any(x.obs[-1].t - x.birth <= CUT_S and 0 < ln.birth - x.obs[-1].t <= BACK_S
               and same(x.net_all[:n], ln.net_all[:n]) * same(x.net_all[n:2 * n], ln.net_all[n:2 * n]) > SAME for x in before)


def rows(lines: list, lo: float, hi: float, skip=()) -> list[Row]:
    """As linhas do feed nascidas de ``lo`` a ``hi``, cada uma somada nas telas que a leram (``Line.net_all``). ``skip``: os índices
    das mensagens do jogo."""
    skip = set(skip)
    mine = [ln for i, ln in enumerate(lines) if i not in skip and ln.obs and lo <= ln.birth <= hi and ln.seen >= MIN_SEEN
            and getattr(ln, "net_all", None) is not None]
    out: list[Row] = []
    n, seen = len(kf.NAMES), {}
    for ln in sorted(mine, key=lambda x: (x.birth, -x.obs[0].pos, x.tile)):
        before = seen.setdefault(ln.tile, [])
        again = _back(ln, before)
        before.append(ln)
        if again:
            continue
        killer, victim = _with_other(ln.net_all[:n]), _with_other(ln.net_all[n:2 * n])
        near = [(r.like(killer, victim), i) for i, r in enumerate(out)
                if ln.birth - r.t <= SPAN_S and all(x.tile != ln.tile for x in r.lines)]
        best = max(near, default=(0.0, 0))
        if best[0] <= SAME:
            out.append(Row(ln.birth))
            best = 1.0, len(out) - 1
        out[best[1]].add(ln, killer, victim)
    return out


def plays(found: list[Row]) -> tuple[list[tuple[str, Row]], list[tuple[str, Row]]]:
    """(as kills nossas, as nossas mortes) das linhas lidas em ``TILES`` telas ou mais com ``MARGIN`` de folga. A linha vista em menos
    da metade das telas da mais vista do round não conta: é a mesma linha que uma ou duas telas acharam de novo (Cyclops 4/11 Villa
    round 7: a kill do Kason em 5 telas, e outra vez em 2, como "Atom"), e ela fecharia a conta no lugar da kill que ninguém leu."""
    kills, deaths = [], []
    tiles = max([TILES, *(math.ceil(len(r.lines) / 2) for r in found)])
    for r in found:
        if len(r.lines) < tiles:
            continue
        (killer, by), (victim, over) = _said(r.killer), _said(r.victim)
        if victim != OTHER:
            if over >= MARGIN:
                deaths.append((victim, r))
        elif killer != OTHER and by >= MARGIN:
            kills.append((killer, r))
    return kills, deaths


def _closes(rk, kills: list, deaths: list) -> bool:
    """A soma conta o round inteiro, sem contradizer o que já se sabe dele?"""
    died = [w for w, _ in deaths]
    if len(kills) != kf.ROUND_KILLS or len(set(died)) != len(died) or not set(rk.died) <= set(died):
        return False
    when = {w: r.t for w, r in deaths}
    if any(w in when and r.t > when[w] + SPAN_S for w, r in kills):
        return False                      # (morto não mata)
    # (o nome que uma tela sozinha leu com nitidez continua no lugar dele; de quantas kills ele era, a soma diz)
    return all(any(w == e.who and abs(r.t - e.t) <= EVENT_S for w, r in kills) for e in rk.events
               if e.kind == "kill" and e.clear and not (e.filled or e.late or e.last))


def _event(rk_events: list, used: set, kind: str, who: str, r: Row):
    """O lance de ``rk_events`` que é a linha ``r`` (o do mesmo nome antes de outro), com o nome dela; sem ele, um novo."""
    near = [(e.who != who, abs(e.t - r.t), i) for i, e in enumerate(rk_events)
            if i not in used and e.kind == kind and abs(e.t - r.t) <= EVENT_S]
    if near:
        i = min(near)[2]
        used.add(i)
        if rk_events[i].who == who:
            return replace(rk_events[i], count=1)
    order = {ln.tile: (ln.birth, -ln.obs[0].pos) for ln in r.lines}
    return kf.FeedEvent(r.t, kind, who, 1, len(order), order, lines=tuple(r.lines))


def complete(maps, kills: dict) -> int:
    """Nos rounds ganhos por eliminação com kill faltando, as 5 kills da soma das telas, quando ela fecha a conta (``_closes``).
    Depois de ``killfeed.close_counts`` e antes da trava das 5 (``cap_kills``). Quantos rounds mudaram."""
    from . import feedalt
    from .feedmsg import indices

    if not (kills.get(feedalt.KEY) or {}).get("rede_todas"):
        return 0
    lines, skip, changed = None, indices(kills.get("mensagens")), 0
    for ev, lo, hi, quiet in kf._windows(maps):
        rk = ev.kills
        if rk is None or rk.not_read or rk.start_missing or rk.redone is not None or rk.abandoned is not None:
            continue
        result = getattr(ev, "fixed_from", None) or getattr(ev, "result", None)
        if result != kf.WIN or not kf._by_elimination(ev) or rk.theirs or sum(rk.kills.values()) >= kf.ROUND_KILLS:
            continue
        if lines is None:
            lines = feedalt.attach(kf.from_readings(kills), kills[feedalt.KEY])
        ours, deaths = plays(rows(lines, lo + quiet, hi, skip))
        if not _closes(rk, ours, deaths):
            continue
        used: set = set()
        # (primeiro as linhas que já têm o lance com o mesmo nome, para outra linha do mesmo segundo não o levar)
        todo = sorted((("kill", w, r) for w, r in ours),
                      key=lambda x: not any(e.kind == "kill" and e.who == x[1] and abs(e.t - x[2].t) <= EVENT_S for e in rk.events))
        events = [_event(rk.events, used, *x) for x in todo]
        events += [e for e in rk.events if e.kind == "morte"]
        for who, r in deaths:
            if who not in rk.died:
                events.append(_event(rk.events, used, "morte", who, r))
                rk.died.add(who)
        rk.events = sorted(events, key=lambda e: (e.t, e.kind, e.who))
        rk.kills = dict(Counter(w for w, _ in ours))
        rk.last_hint = None
        changed += 1
    return changed
