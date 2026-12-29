"""O nick do adversário em cada kill e em cada morte nossa (a coluna "Opponent", pedido do analista, 24/12), com a sigla do
time, como o kill feed mostra: "Spiritz matou Kyno.DZ".

Na kill é quem o nosso jogador matou; na morte, quem matou o nosso. É só um campo de saída (``momentos.Moment.opponent``),
posto depois de tudo decidido: não muda kill, morte, primeiro duelo, objetivo, resultado nem ban. **Na dúvida sai "?".**
Nenhum nome vem pronto: cada vídeo descobre os adversários dele (o mesmo jogador pode trocar de nick de um para outro).

Na live de uma tela só, onde cada linha do feed é lida por OCR (``feedocr``):

- Os 5 adversários de cada mapa são os do TAB (``kills.tab``) que não são dos nossos. O texto de cada linha tem que dar um
  deles (``feedocr.roster_nick``): o nome que sai é o do elenco, e nunca o texto cru do OCR. Sem os 5 no TAB (ou com um 6º quase
  tão visto quanto o 5º), só vale o nick lido inteiro.
- A sigla do time vem depois, da imagem (``nomeunica``): o OCR não separa "DZ" de "Dz".
- Os recortes de uma linha votam: o nome só sai se é o único, ou tem ``CLEAR`` vezes os votos do segundo.
- O mesmo adversário não morre duas vezes no round: duas kills com o mesmo nome ficam as duas "?".
- Fogo amigo nosso (matando ou morrendo): "TK".

Na grade a linha do feed tem poucos pixels de altura, e o OCR não serve: quem lê os nomes é o ``nomegrade``, que precisa de todas
as kills já decididas. Então ``momentos.decide`` deixa em cada kill e em cada morte um pedido (``Ask``) com as linhas do feed
dela. O ``nomefeed`` lê o vídeo inteiro de uma vez e guarda o que leu nas leituras (``KEY``), e ``fill`` põe os nomes. A refação
pelas leituras (``readings.replay``) só faz o ``fill``: dá sempre os mesmos nomes da análise.
"""

from __future__ import annotations

import re
from collections import Counter

from . import feedocr
from .killfeed import NAMES

TK = "TK"
DOUBT = "?"
KEY = "nomes_grade"        # em ``leituras["kills"]``: o que o ``nomefeed`` leu
KINDS = {"kill": "kill", "morreu": "morte"}                          # o momento -> como o lance é guardado
BIRTH_S = 0.6              # a linha de um evento é a das leituras que nasceu até tão perto dela, na mesma tela
CLEAR = 3                  # o nome mais lido vale com tantas vezes os votos do segundo
SAME_LINE_S = 1.0          # kill dupla: linhas nascidas a menos disso em telas diferentes são a mesma
TAB_AFTER_S = 45.0         # o TAB aberto até tanto tempo depois do último round ainda é o do mapa
TEAM = 5
SUB_SHARE = 1 / 3          # um 6º nick visto ao menos isto do 5º: não se sabe qual é o quinto
NAME_MAX = 40
SAME_SHARE, SAME_PLAYS = .8, 2   # dois jeitos de escrever são o mesmo jogador: em tantos dos lances dele, e em quantos se mudam muito
_TAG = re.compile(r"\s*\.\s*[A-Za-z0-9?]{1,6}$")
_OURS = tuple(feedocr._key(feedocr.canon(n)) for n in NAMES)


def key(nick: str) -> str:
    """O nick como o texto do feed é comparado (``feedocr.canon``, só letras e algarismos)."""
    return feedocr._key(feedocr.canon(nick))


def shown(nick: str) -> str:
    """O nick sem a sigla do time, e sem nada que o Google leria como fórmula ("Kyno.DZ" -> "Kyno")."""
    text = re.sub(r"[\s.]+$", "", nick.strip())
    cut = _TAG.sub("", text).rstrip(" .")
    text = cut if len(cut) >= 2 else text
    return re.sub(r"^[=+\-@'\s]+", "", text)[:NAME_MAX].strip()


def whole(nick: str) -> str:
    """O nick como vai para a planilha: com a sigla do time, como o kill feed mostra."""
    return re.sub(r"^[=+\-@'\s]+", "", nick)[:NAME_MAX].strip()


def same_nick(a: str, b: str) -> bool:
    """O mesmo jogador, escrito de outro jeito? Com ou sem a sigla, maiúsculas, o "i" lido como "l"; o "?" no meio de um nome é
    uma letra que o programa não teve certeza (uma ou duas: "Sha?iko.G2" é o "Shaiiko.G2")."""
    x, y = shown(a), shown(b)
    if not (key(x) or key(y)):
        return a.strip() == b.strip()
    if key(x) == key(y) and DOUBT not in x + y:
        return True
    return any(DOUBT in p and re.fullmatch("".join(".{1,2}" if c == DOUBT else re.escape(key(c)) for c in p), t) is not None
               for p, t in ((x, re.sub(r"[^a-z0-9?]", "", feedocr.canon(y))), (y, re.sub(r"[^a-z0-9?]", "", feedocr.canon(x)))))


def better(was: str, now: str) -> str:
    """Dos dois jeitos de escrever o mesmo jogador (``same_nick``), o que fica: o de antes, a não ser que o de agora tenha a sigla
    que falta nele, ou a letra que era "?"."""
    if DOUBT in now and DOUBT not in was:
        return was
    return now if DOUBT in was and DOUBT not in now or shown(was) == whole(was) and shown(now) != whole(now) else was


def known(name: str) -> bool:
    """É o nome de um adversário (e não vazio, "?" ou "TK")?"""
    return name not in ("", DOUBT, TK)


def died_together(rounds) -> set[frozenset]:
    """Os pares de nomes que nós matamos no mesmo round (``rounds``: os mortos de cada um): são dois jogadores, por mais parecidos que
    sejam ("Edzy", que é o "Eddy" com uma letra errada, e "Ewzy")."""
    return {frozenset((a, b)) for dead in rounds for a in dead for b in dead if known(a) and known(b) and not same_nick(a, b)}


def one_name(there: Counter, now, pairs: Counter, apart=frozenset()) -> dict[str, str]:
    """{cada jeito de escrever um jogador: o que fica}: numa partida ele tem um nome só, mesmo que com uma letra errada (pedido do
    analista, 24/12: "não quero que tenha DOMan e DDMan na mesma partida").

    ``there``: os nomes que já estão escritos, e quantas vezes; ``now``: os que o programa dá, um por jogador; ``pairs``: {(o de lá,
    o do programa): em quantos lances os dois são o mesmo}. Fica o de lá que não é o do programa, mesmo que numa linha só (é ele
    corrigindo, e vale na partida toda), com a sigla que o outro tem a mais (``better``). O nome que não se parece com nenhum fica
    como está. ``apart``: os pares que são dois jogadores (``died_together``)."""
    players = [n for n in dict.fromkeys(now) if known(n)]
    forms: dict[str, list[str]] = {n: [] for n in players}
    alone = []                                            # os de lá que o programa não tem
    for name in sorted((n for n in there if known(n)), key=lambda n: (-there[n], n)):
        same = [n for n in forms if any(same_nick(name, x) for x in (n, *forms[n]))]
        if len(same) > 1:
            continue
        # (quem morreu num round em que o jogador também morreu, com qualquer nome dele, é outro)
        others = [n for n in forms if not any(frozenset((name, x)) in apart for x in (*forms[n], *(x for x in there if same_nick(x, n))))]
        found = same[0] if same else _respelled(name, there, others, pairs)
        if found is None:
            alone.append(name)
        forms.setdefault(found or name, []).append(name)
    while len(forms) > TEAM:                              # (o time só tem 5: dois destes são o mesmo)
        free = [n for n in players if n in forms and not forms[n]]
        far = sorted(((not pairs[a, b], _apart(a, b)), a, b) for a in alone for b in free
                     if frozenset((a, b)) not in apart and _half_alike(a, b) and not any(pairs[a, n] for n in players if n != b))
        # (na dúvida, nada: um deles também parece com um terceiro, ou há mais pares iguais do que nomes sobrando)
        sure = [x for x in far if not any(y != x and y[0] <= x[0] and (y[1] == x[1] or y[2] == x[2]) for y in far)]
        if not sure or sum(x[0] == sure[0][0] for x in sure) > len(forms) - TEAM:
            break
        _, name, found = sure[0]
        forms[found] = forms.pop(name)
        alone.remove(name)
    out = {}
    for name, others in forms.items():
        most = Counter()
        for other in others:
            most[None if same_nick(other, name) else other] += there[other]
        if not most:
            continue
        final = max(most, key=lambda x: (x is not None, most[x]))
        if final is None:
            final = next(x for x in others if same_nick(x, name))
            for other in (*(x for x in others if same_nick(x, name)), name):
                final = better(final, other)
        if shown(final) == whole(final):                  # (a sigla é a mesma, em qualquer grafia)
            tags = Counter({whole(x)[len(shown(x)):]: there[x] for x in (name, *others) if shown(x) != whole(x)})
            final += max(tags, key=tags.get) if tags else ""
        out |= {x: final for x in (*others, name)}
    return out


def _apart(a: str, b: str) -> float:
    """Quantas letras mudam entre dois nicks, sem a sigla, em proporção ao tamanho do maior ("Revps" e "ueaps" se parecem mais que "Ewzy"
    e "Eddy")."""
    x, y = key(shown(a)), key(shown(b))
    return feedocr._lev(x, y) / max(len(x), len(y), 1)


def _half_alike(a: str, b: str) -> bool:
    return _apart(a, b) <= .5


def _respelled(name: str, there, players: list[str], pairs: Counter) -> str | None:
    """Qual dos ``players`` é ``name``, escrito com outras letras (``there``: tudo o que está escrito lá); None se não dá para dizer.
    Uma letra de diferença (duas, num nome comprido) chega, se vários lances não dizem que é outro; mais que isso, só com vários lances
    em que os dois são o mesmo, e nenhum em que o de lá já é aquele jogador ("Eddy" e "Ewzy" são dois)."""
    mine = key(shown(name))

    def like(other: str) -> bool:                         # ("JJ" e "NJ" também têm uma letra de diferença)
        return min(len(mine), len(key(shown(other)))) > feedocr.NICK_LETTERS and _near(mine, key(shown(other)))

    votes = Counter({n: pairs[name, n] for n in players if pairs[name, n]})
    near = sorted((n for n in players if like(n)), key=lambda n: -votes[n])
    if near and (len(near) == 1 or votes[near[0]] > votes[near[1]]):
        others = votes.total() - votes[near[0]]
        return near[0] if others <= max(1, votes[near[0]]) else None
    best = max(votes, key=votes.get, default=None)
    far = best is not None and votes[best] >= max(SAME_PLAYS, SAME_SHARE * votes.total()) and _half_alike(name, best)
    return best if far and not any(same_nick(x, best) for x in there) else None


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
        return [*lines, *event.ends]
    groups: list[list] = []
    for ln in lines:
        for group in groups:
            if ln.birth - group[0].birth <= SAME_LINE_S and all(x.tile != ln.tile for x in group):
                group.append(ln)
                break
        else:
            groups.append([ln])
    if len(groups) != event.count:
        return []
    for older, newer in zip(groups, groups[1:]):
        # a achada em cima de uma linha de antes, na mesma tela e na mesma hora, é a mais velha das duas: a nova entra embaixo, e o
        # rastreio seguiu com ela. Se a kill só tem dessas, nenhuma tela mostrou a linha dela sozinha: o nome é o da kill de antes
        # (C9 6/12 Clubhouse round 6: a última kill saía com quem morreu na penúltima)
        if all(any(x.tile == ln.tile and _under(x, ln) for x in older) for ln in newer):
            older += newer
            newer.clear()
    return groups[k]


def _under(before, line) -> bool:
    """A linha ``before``, que nasceu antes, está embaixo de ``line`` quando esta foi achada?"""
    if not line.obs:
        return False
    at = [o.pos for o in before.obs if abs(o.t - line.obs[0].t) < .1]
    return bool(at) and at[0] < line.obs[0].pos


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


class Ask(str):
    """O adversário de um lance da grade que ainda não foi lido: vale "", como o campo vazio, até ``fill``. ``lines``: as linhas do
    feed do lance."""

    lines: tuple

    def __new__(cls, lines=()):
        self = super().__new__(cls, "")
        self.lines = tuple(lines)
        return self


class Grid:
    """Uma partida da grade: cada lance fica com um pedido (``Ask``)."""

    def kill(self, event, k: int) -> str:
        return Ask(_lines(event, k))

    def death(self, who: str, events: list) -> str:
        return Ask(ln for e in events for ln in e.lines)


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
        self.grid = Grid() if kills and "ocr" not in kills and kills.get("linhas") else None

    def matches(self, maps) -> list[Match | Grid | None]:
        """Um para cada partida de ``maps``, na ordem delas; None no vídeo sem linha nenhuma do kill feed."""
        if self.tab is None:
            return [self.grid] * len(maps)
        out, before = [], float("-inf")
        for match in maps:
            times = [ev.t_start for ev in match.rounds if not ev.placeholder]
            after = max(times, default=before - TAB_AFTER_S) + TAB_AFTER_S
            out.append(Match(self.tab.roster(before, after)))
            before = max(before, after)
        return out


# ------------------------------------------------------------------------------------------------ a grade

def asked(maps) -> list[tuple[int, object, int]]:
    """Os lances da grade que esperam o nome: [(a partida, o round, o índice do momento)], na ordem do vídeo."""
    return [(n, ev, i) for n, match in enumerate(maps) for ev in match.rounds if getattr(ev, "kills", None) is not None
            for i, m in enumerate(ev.kills.moments or ()) if isinstance(m.opponent, Ask)]


class Lines:
    """Acha nas leituras (``kills["linhas"]``) cada linha de um evento."""

    def __init__(self, kills: dict):
        self.raw = kills.get("linhas") or []
        self.at: dict[tuple, list[int]] = {}
        self.tiles: dict[int, list[int]] = {}
        for i, d in enumerate(self.raw):
            self.at.setdefault((d["tela"], round(d["t"], 2)), []).append(i)
            self.tiles.setdefault(d["tela"], []).append(i)

    def find(self, line) -> int | None:
        """O índice da linha; None se ela não está nas leituras."""
        found = self.at.get((line.tile, round(line.birth, 2)), [])
        pos = line.obs[0].pos if line.obs else -1
        found = [i for i in found if self.raw[i]["obs"] and self.raw[i]["obs"][0][1] == pos] or found
        if not found:                                    # (a linha cujo começo foi acertado depois)
            near = sorted((abs(self.raw[i]["t"] - line.birth), i) for i in self.tiles.get(line.tile, ())
                          if abs(self.raw[i]["t"] - line.birth) <= BIRTH_S)
            found = [i for _, i in near]
        return found[0] if found else None

    def of(self, ask: Ask) -> list[tuple[int, int]]:
        """[(tela, índice)] das linhas de um pedido."""
        return [(ln.tile, i) for ln in ask.lines for i in [self.find(ln)] if i is not None]


def fill(maps, kills: dict) -> None:
    """Põe em cada lance o nome lido (``kills[KEY]``): na grade, "?" no que não tem; na tela única, o mesmo nome com a sigla. Sem
    ``KEY``, tudo fica como está."""
    read = kills.get(KEY)
    if read is None:
        return
    if "grafias" in read:
        for ev in (ev for match in maps for ev in match.rounds if ev.kills is not None and ev.kills.moments):
            ev.kills.moments = [m._replace(opponent=whole(read["grafias"].get(m.opponent, m.opponent))) for m in ev.kills.moments]
        return
    lines, by_line, by_round = Lines(kills), {}, {}
    plays, asks, used = list(read.get("lances") or ()), asked(maps), []
    for k, (game, round_no, kind, who, at, _) in enumerate(plays):
        by_round.setdefault((game, round_no, kind, who), []).append(k)
        for i in at:
            by_line.setdefault((kind, who, i), set()).add(k)
    for game, ev, i in asks:
        m = ev.kills.moments[i]
        at = {n for _, n in lines.of(m.opponent)}
        mine = set().union(*(by_line.get((KINDS[m.kind], m.who, n), ()) for n in at)) if at else set()
        if not mine:                                     # (a morte sem linha: a única dele no round)
            same = by_round.get((game, ev.round_no, KINDS[m.kind], m.who), [])
            mine = {k for k in same if not plays[k][4] or not at} if len(same) == 1 else set()
        used.append({k: len(at.intersection(plays[k][4])) for k in mine})
    owner: dict[int, tuple[int, int]] = {}               # o lance gravado -> (linhas em comum, o lance de hoje que tem mais delas)
    for n, mine in enumerate(used):
        for k, common in mine.items():
            owner[k] = max(owner.get(k, (-1, 0)), (common, -n))
    for n, ((_, ev, i), mine) in enumerate(zip(asks, used)):
        found = {plays[k][5] for k in mine}
        if len(found) > 1:                               # (0.17.58: dois lances gravados que hoje são um só: vale o que foi lido)
            found.discard(DOUBT)
        # (0.17.63: um lance gravado que hoje são dois, a kill que se achou depois da leitura: o nome é da que tem mais linhas dele)
        if len(mine) == 1 and owner[next(iter(mine))][1] != -n:
            found.clear()
        ev.kills.moments[i] = ev.kills.moments[i]._replace(opponent=whole(found.pop()) if len(found) == 1 else DOUBT)
