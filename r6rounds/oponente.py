"""O nick do adversário em cada kill e em cada morte nossa (a coluna "Opponent", pedido do analista, 24/12).

Na kill é quem o nosso jogador matou; na morte, quem matou o nosso. É só um campo de saída (``momentos.Moment.opponent``),
posto depois de tudo decidido: não muda kill, morte, primeiro duelo, objetivo, resultado nem ban. **Na dúvida sai "?".**

Só na live de uma tela só, onde cada linha do feed é lida por OCR (``feedocr``):

- Os 5 adversários de cada mapa são os do TAB (``kills.tab``) que não são dos nossos. O texto de cada linha tem que dar um
  deles (``feedocr.roster_nick``): o nome que sai é o do elenco, sem a sigla do time, e nunca o texto cru do OCR. Sem os 5
  no TAB (ou com um 6º quase tão visto quanto o 5º), só vale o nick lido inteiro.
- Os recortes de uma linha votam: o nome só sai se é o único, ou tem ``CLEAR`` vezes os votos do segundo.
- O mesmo adversário não morre duas vezes no round: duas kills com o mesmo nome ficam as duas "?".
- Fogo amigo nosso (matando ou morrendo): "TK".

Na grade o programa não lê o nick deles (a linha do feed tem poucos pixels de altura, e o OCR não serve): sai "?".
"""

from __future__ import annotations

import re
from collections import Counter

from . import feedocr
from .killfeed import NAMES

TK = "TK"
DOUBT = "?"
CLEAR = 3                  # o nome mais lido vale com tantas vezes os votos do segundo
SAME_LINE_S = 1.0          # kill dupla: linhas nascidas a menos disso em telas diferentes são a mesma
TAB_AFTER_S = 45.0         # o TAB aberto até tanto tempo depois do último round ainda é o do mapa
TEAM = 5
SUB_SHARE = 1 / 3          # um 6º nick visto ao menos isto do 5º: não se sabe qual é o quinto
NAME_MAX = 40
_TAG = re.compile(r"\s*\.\s*[A-Za-z0-9]{1,6}$")
_OURS = tuple(feedocr._key(feedocr.canon(n)) for n in NAMES)


def key(nick: str) -> str:
    """O nick como o texto do feed é comparado (``feedocr.canon``, só letras e algarismos)."""
    return feedocr._key(feedocr.canon(nick))


def shown(nick: str) -> str:
    """O nick como vai para a planilha: sem a sigla do time, e sem nada que o Google leria como fórmula."""
    text = re.sub(r"[\s.]+$", "", nick.strip())
    cut = _TAG.sub("", text).rstrip(" .")
    text = cut if len(cut) >= 2 else text
    return re.sub(r"^[=+\-@'\s]+", "", text)[:NAME_MAX].strip()


def _ours(k: str) -> bool:
    return any(o in k or feedocr._lev(k[:len(o)], o) <= (1 if len(o) < 6 else 2) for o in _OURS)


def _enemies(record: dict) -> list[str]:
    """Os nicks do outro time numa leitura do TAB: o bloco de 5 linhas que não é o nosso; sem saber qual é o nosso (menos de
    3 dos nossos nele), os das 10 que não se parecem com os nossos."""
    rows = [str(row[0]).strip() if row else "" for row in record.get("linhas") or []]
    blocks = [rows[:TEAM], rows[TEAM:2 * TEAM]]
    mine = [sum(_ours(key(n)) for n in b if n) for b in blocks]
    if max(mine) >= 3 and min(mine) == 0:
        rows = blocks[1] if mine[0] >= 3 else blocks[0]
    return [n for n in rows if len(key(n)) >= feedocr.NICK_LETTERS and not _ours(key(n))]


def _near(a: str, b: str) -> bool:
    """Duas grafias do mesmo nick? (o OCR do TAB troca uma letra: "njr.Dz" e "nir.Dz")"""
    return feedocr._lev(a, b) <= (1 if min(len(a), len(b)) < 8 else 2)


class Roster:
    """Os adversários de um mapa: a chave de cada um (``key``) e o nome que sai na planilha."""

    def __init__(self, names: dict[str, str] | None = None, strict: bool = True):
        self.names = names or {}
        self.strict = strict                  # só vale o nick lido inteiro

    def name(self, text: str) -> str | None:
        """O adversário do elenco que o texto do feed diz; None se nenhum, ou se dois servem igualmente."""
        if not self.names:
            return None
        keys = list(self.names)
        seen = feedocr._key(text)
        found = sorted((k for k in keys if k in seen), key=len, reverse=True)
        if any(k not in found[0] for k in found[1:]):
            return None       # dois nicks do outro time no mesmo texto (duas linhas num recorte, um aviso por cima): qual?
        if found:
            nick = found[0]
        else:
            nick = None if self.strict else feedocr.roster_nick(text, keys)
        return self.names[nick] if nick else None


class Tab:
    """Os nicks que o TAB mostrou no vídeo, com o nome de cada um como ele foi lido mais vezes."""

    def __init__(self, tab: dict | None):
        self.records = [(float(r.get("t", 0.0)), _enemies(r)) for r in (tab or {}).get("leituras", [])]
        count: Counter = Counter(n for _, nicks in self.records for n in nicks)
        together = [{key(n) for n in nicks} for _, nicks in self.records]
        self.group: dict[str, int] = {}           # chave -> o jogador
        self.spelling: list[Counter] = []         # jogador -> as grafias dele
        heads: list[set[str]] = []                # jogador -> as chaves dele
        for nick, n in sorted(count.items(), key=lambda kv: (-kv[1], kv[0])):
            k = key(nick)
            found = self.group.get(k)
            if found is None:
                # (dois nicks na mesma tela do TAB são dois jogadores, por mais parecidos que sejam)
                found = next((i for i, keys in enumerate(heads)
                              if _near(max(self.spelling[i], key=self.spelling[i].get).lower(), nick.lower())
                              and not any(k in seen and keys & seen for seen in together)), None)
            if found is None:
                found = len(self.spelling)
                self.spelling.append(Counter())
                heads.append(set())
            self.group[k] = found
            heads[found].add(k)
            self.spelling[found][nick] += n

    def roster(self, lo: float, hi: float) -> Roster:
        """Os 5 adversários do TAB aberto entre ``lo`` e ``hi``."""
        seen: Counter = Counter()
        for t, nicks in self.records:
            if lo <= t <= hi:
                for found in {self.group[key(n)] for n in nicks}:
                    seen[found] += 1
        ranked = sorted(seen, key=lambda i: (-seen[i], i))
        names = {}
        for i in ranked[:TEAM]:
            spelling = max(self.spelling[i].items(), key=lambda kv: (kv[1], kv[0]))[0]
            names[key(spelling)] = shown(spelling)
        short = len(ranked) < TEAM
        sixth = len(ranked) > TEAM and seen[ranked[TEAM]] >= SUB_SHARE * seen[ranked[TEAM - 1]]
        return Roster(names, strict=short or sixth)


def _lines(event, k: int) -> list:
    """As linhas do feed da ``k``-ésima kill do evento; [] se não dá para saber quais são dela."""
    lines = sorted(event.lines, key=lambda ln: (ln.birth, -ln.obs[0].pos if ln.obs else 0))
    if event.count <= 1:
        return lines
    groups: list[list] = []
    for ln in lines:
        for group in groups:
            if ln.birth - group[0].birth <= SAME_LINE_S and all(x.tile != ln.tile for x in group):
                group.append(ln)
                break
        else:
            groups.append([ln])
    return groups[k] if len(groups) == event.count else []


def _vote(lines: list, who: str, kill: bool, roster: Roster) -> str:
    """O adversário que os recortes das linhas dizem; "?" sem um nome claro."""
    votes: Counter = Counter()
    for line in lines:
        for read in line.reads:
            if (read.killer if kill else read.victim) != who:
                continue
            if (read.victim if kill else read.killer) is not None:
                votes[TK] += 1                                    # (os dois são dos nossos)
                continue
            name = roster.name(read.enemy if kill else read.other)
            if name:
                votes[name] += 1
    best = votes.most_common(2)
    if not best or (len(best) > 1 and best[0][1] < CLEAR * best[1][1]):
        return DOUBT
    return best[0][0]


class Match:
    """Os adversários de uma partida: o nome de cada kill e de cada morte dos rounds dela."""

    def __init__(self, roster: Roster):
        self.roster = roster

    def kill(self, event, k: int) -> str:
        """O adversário da ``k``-ésima kill do evento (``FeedEvent``)."""
        return _vote(_lines(event, k), event.who, True, self.roster)

    def death(self, who: str, events: list) -> str:
        """Quem matou o nosso jogador, pelas linhas das mortes dele no round."""
        return _vote([ln for e in events for ln in e.lines], who, False, self.roster)


def once(names: list[str]) -> list[str]:
    """Os adversários das kills de um round: cada um só morre uma vez (o mesmo nome em duas: "?" nas duas)."""
    seen = Counter(n for n in names if n not in (DOUBT, TK, ""))
    return [DOUBT if seen[n] > 1 else n for n in names]


class Video:
    """Os adversários de um vídeo, pelas leituras do kill feed (``"kills"`` do leituras.json.gz)."""

    def __init__(self, kills: dict | None):
        self.tab = Tab((kills or {}).get("tab")) if kills and "ocr" in kills else None

    def matches(self, maps) -> list[Match | None]:
        """Um para cada partida de ``maps``, na ordem delas; None na live em grade, que não tem o texto do feed."""
        if self.tab is None:
            return [None] * len(maps)
        out, before = [], float("-inf")
        for match in maps:
            times = [ev.t_start for ev in match.rounds if not ev.placeholder]
            after = max(times, default=before - TAB_AFTER_S) + TAB_AFTER_S
            out.append(Match(self.tab.roster(before, after)))
            before = max(before, after)
        return out
