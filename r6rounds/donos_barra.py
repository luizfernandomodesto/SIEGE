"""De quem é cada um dos cinco ícones nossos na barra de cima, pelo dono de cada tela (sem os nicks da escolha).

O 5º ícone de cada tela é o do dono dela, e o dono já é conhecido pelo kill feed (``objective.owners_by_death``: o ícone dele apaga
quando ele morre). Então o personagem de cada jogador está escrito na tela dele, e os outros quatro lugares de cada tela saem
comparando os ícones dela com os das telas dos donos. Serve para as lives já rodadas, em que os nicks da escolha não foram lidos (a
caixa-preta tem a barra de cima, ``personagens_lives``), e para completar e conferir as outras (``personagens.by_owner``).

1. O dono (``owners_here``): o das decisões do kill feed, conferido com as mortes do mapa: a tela em que o 5º ícone apaga na morte
   de outro não é de quem se pensava.
2. A ordem (``orders``): em cada round, a melhor distribuição dos quatro companheiros pelos quatro lugares da tela. Ela quase nunca
   muda no mapa, e então os rounds se ajudam (``CHANGE``: quanto custa mudar de um round para o seguinte), mas pode mudar no meio
   dele em todas as telas de uma vez (5F 8/26 Villa, do round 11 em diante; C9 5/29 Fortress round 12).
3. As mortes do round (o ícone que apaga na hora da morte de um só dos nossos no feed) também dizem de quem é o lugar: é o que
   separa os companheiros sem tela na grade.

Medido nas lives de treino da rodada49_1, com a ordem feita sem as mortes e conferida com elas: ver ``tests/test_donos_barra.py``.
"""

from __future__ import annotations

import itertools
from collections import Counter

import numpy as np

from .donocard import NAMES as PLAYERS
from .icones import OWNER_SLOT

ALONE_S = 3.0             # a morte sozinha: nenhuma outra nossa a até isso dela (duas quase juntas trocam de nome)
OWNER_VOTES = 2           # mortes no 5º ícone para as do mapa darem o dono da tela, contra as da live toda...
OWNER_TIMES = 3           # ... e quantas vezes as do 2º nome
CHANGE = 0.35             # quanto a ordem de um round tem que ser melhor que a do vizinho para ter mudado entre eles (a soma das
                          # notas dos quatro lugares; certa contra errada, a diferença típica é de 0,5 a 0,9)
DEATH = 0.25              # quanto vale uma morte sozinha no lugar dela
SURE = 0.10               # folga da ordem para os quatro lugares valerem; sem ela, só o do dono
MIN_TILES = 2             # telas do round para ele valer: uma só não tem com o que ser conferida (OL 8/28 Chalet round 12, com o
                          # placar achado no lugar errado)


def alone(deaths: list[tuple]) -> list[tuple[str, dict[int, int]]]:
    """As mortes de um round que dão o nome de um lugar: [(quem, {tela: lugar que apagou})]. ``deaths``: [(hora, {tela: lugar},
    os nomes das mortes do feed perto dela)]."""
    return [(near[0], slots) for t, slots, near in deaths
            if len(near) == 1 and sum(abs(t - other) <= ALONE_S for other, *_ in deaths) == 1]


def owners_here(owners: dict[int, str], deaths: list[list[tuple[str, dict[int, int]]]]) -> dict[int, str]:
    """O dono de cada tela num mapa: ``owners`` (o da live), menos os que as mortes do mapa (``alone`` de cada round) desmentem, mais
    os que só elas dão."""
    votes: dict[int, Counter] = {}
    for one in deaths:
        for who, slots in one:
            for tile, slot in slots.items():
                if slot == OWNER_SLOT:
                    votes.setdefault(tile, Counter())[who] += 1
    out = dict(owners)
    for tile, count in votes.items():
        ranked = count.most_common(2)
        (who, n), second = ranked[0], ranked[1][1] if len(ranked) > 1 else 0
        if n >= OWNER_VOTES and n >= OWNER_TIMES * second:
            out[tile] = who
        elif tile in out and n > count[out[tile]] and n >= OWNER_VOTES:
            del out[tile]
    return {tile: who for tile, who in out.items() if who in PLAYERS}


def _alike(a: list[list], b: list[list]) -> float:
    """Quanto dois ícones são do mesmo personagem: a maior média das notas dos dois (``na_acao.KEEP_OPS`` de cada)."""
    one, two = dict(a), dict(b)
    low = min(one.values()), min(two.values())
    return max(one.get(code, low[0]) + two.get(code, low[1]) for code in one.keys() | two.keys()) / 200


def _places(tile: int, tiles: dict[int, list], owners: dict[int, str], deaths: list[tuple[str, dict[int, int]]]) -> np.ndarray:
    """A nota de cada jogador em cada um dos cinco lugares da tela num round: a média com o ícone dele nas telas dele."""
    table = np.zeros((len(PLAYERS), len(PLAYERS)))
    for k, who in enumerate(PLAYERS):
        his = [icons[OWNER_SLOT] for other, icons in tiles.items() if other != tile and owners.get(other) == who]
        for slot in range(OWNER_SLOT) if his else ():
            table[slot, k] = np.mean([_alike(tiles[tile][slot], icon) for icon in his])
    for who, slots in deaths:
        if slots.get(tile, OWNER_SLOT) != OWNER_SLOT and who != owners.get(tile) and who in PLAYERS:
            table[slots[tile], PLAYERS.index(who)] += DEATH
    return table


def orders(rounds: list[dict[int, list]], owners: dict[int, str],
           deaths: list[list[tuple[str, dict[int, int]]]]) -> list[dict[int, tuple[dict[int, str], float]]]:
    """Em cada round de um mapa, {tela: (lugar -> jogador, a folga)}. ``rounds``: {tela: os cinco ícones (``ActionWatcher``)} de
    cada um, na ordem do jogo; ``owners``: o dono de cada tela; ``deaths``: ``alone`` de cada round."""
    out: list[dict] = [{} for _ in rounds]
    for tile in sorted({tile for tiles in rounds for tile in tiles if tile in owners}):
        mates = [k for k, who in enumerate(PLAYERS) if who != owners[tile]]
        ways = list(itertools.permutations(mates))
        notes = np.zeros((len(rounds), len(ways)))
        for i, tiles in enumerate(rounds):
            if tile in tiles:
                table = _places(tile, tiles, owners, deaths[i])
                notes[i] = [sum(table[slot, k] for slot, k in enumerate(way)) for way in ways]
        # a melhor sequência de ordens, com o custo de mudar; a folga é contra a melhor sequência com outra ordem neste round
        ahead, behind = notes.copy(), np.zeros_like(notes)
        for i in range(1, len(rounds)):
            ahead[i] += np.maximum(ahead[i - 1], ahead[i - 1].max() - CHANGE)
        for i in reversed(range(len(rounds) - 1)):
            after = behind[i + 1] + notes[i + 1]
            behind[i] = np.maximum(after, after.max() - CHANGE)
        for i, tiles in enumerate(rounds):
            if tile in tiles:
                total = ahead[i] + behind[i]
                best, second = np.argsort(-total, kind="stable")[:2]
                people = {slot: PLAYERS[k] for slot, k in enumerate(ways[best])}
                out[i][tile] = {**people, OWNER_SLOT: owners[tile]}, float(total[best] - total[second])
    return out


def seated(rounds: list[dict[int, list]], owners: dict[int, str],
           deaths: list[list[tuple[str, dict[int, int]]]], playing: set[str]) -> list[list[tuple[dict[int, str], list[list]]]]:
    """Em cada round de um mapa, [(lugar -> jogador, os cinco ícones)] de cada tela, para o ``na_acao.choices``. A tela sem folga
    na ordem dá só o ícone do dono. Só entra quem o kill feed mostra jogando no mapa (``playing``): a tela de quem saiu, e o lugar que
    sobra de quem não tem tela na grade, podem ser de um reserva."""
    out = []
    for tiles, order in zip(rounds, orders(rounds, owners, deaths)):
        # a mesma pessoa em duas telas do round, com ícones diferentes: uma das duas não é dela
        double = {tile for tile in order for other in order
                  if tile != other and owners[tile] == owners[other] and not _same_icon(tiles[tile], tiles[other])}
        one = []
        for tile, (people, gap) in order.items():
            if tile in double:
                continue
            one.append(({slot: who for slot, who in people.items() if who in playing and (slot == OWNER_SLOT or gap >= SURE)},
                        tiles[tile]))
        out.append(one if len(one) >= MIN_TILES else [])
    return out


def _same_icon(a: list, b: list) -> bool:
    return a[OWNER_SLOT][0][0] == b[OWNER_SLOT][0][0]
