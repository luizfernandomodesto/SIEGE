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
4. As telas novas (``newcomers``): a grade mudou de lugar por um ou dois rounds, e o kill feed não chegou a dar o dono delas. A ordem
   que cada jogador vê é a mesma nos rounds de antes e de depois: só uma distribuição dos donos pelas telas faz todas dizerem os
   mesmos cinco personagens (CAG 11/4 Villa rounds 9 e 10).
   (0.17.67) No primeiro round do mapa não há antes: valem os dois rounds seguintes, iguais (``_views_after``), e só com a cor de
   ``COLORS_SEEN`` donos confirmando a distribuição (``_his_color``). CAG 11/4 Bank round 1, jogado com a grade em outro lugar.
5. Sem isso, só o que é prova de um jogador: a faixa embaixo dos ícones tem a cor que ele pôs na conta
   (``tints``), igual na live inteira, e diz qual tela é a dele (``by_color``); e o ícone que apaga na morte sozinha dele é o dele, com
   o mesmo personagem em ``FALLEN_TILES`` telas, se o feed tem o nome de todas as mortes do round (``fallen``).

Medido nas lives de treino da rodada49_1, com a ordem feita sem as mortes e conferida com elas: ver ``tests/test_donos_barra.py``.
"""

from __future__ import annotations

import base64
import itertools
from collections import Counter

import cv2
import numpy as np

from .donocard import NAMES as PLAYERS
from .icones import OWNER_SLOT, THUMB
from .na_acao import GAPS

ALONE_S = 3.0             # a morte sozinha: nenhuma outra nossa a até isso dela (duas quase juntas trocam de nome)
OWNER_VOTES = 2           # mortes no 5º ícone para as do mapa darem o dono da tela, contra as da live toda...
OWNER_TIMES = 3           # ... e quantas vezes as do 2º nome
CHANGE = 0.35             # quanto a ordem de um round tem que ser melhor que a do vizinho para ter mudado entre eles (a soma das
                          # notas dos quatro lugares; certa contra errada, a diferença típica é de 0,5 a 0,9)
DEATH = 0.25              # quanto vale uma morte sozinha no lugar dela
SURE = 0.10               # folga da ordem para os quatro lugares valerem; sem ela, só o do dono
MIN_TILES = 2             # telas do round para ele valer: uma só não tem com o que ser conferida (OL 8/28 Chalet round 12, com o
                          # placar achado no lugar errado)
# As telas novas: escondendo os donos de todos os grupos de 2 a 4 telas de cada round de treino (15.800), a ordem igual antes e depois dele
# não deu nenhum personagem errado. Só de um lado, em 2% das vezes ela já era outra, e as telas concordavam entre si com os nomes de dois
# trocados: não vale.
NEW_GAP = 0.015           # quanto a distribuição tem que ser melhor que a melhor com outros personagens (a nota média dos cinco;
                          # com duas telas, uma errada chega a .008; nas de verdade, .026 e .034)
COLORS_SEEN = 2           # sem a ordem de antes, em quantas telas a cor, que é só de um jogador, tem de ser a do dono achado: a troca de lugar que
                          # mexe em um deles aparece. Escondendo os donos de todos os grupos de 2 a 5 telas de cada round de treino, com a
                          # ordem só dos dois seguintes (2.602): 289 respondidos, 1.443 personagens certos, 2 "?", nenhum errado
TINT = 20.0               # a mesma cor (a e b do Lab): de um round para o outro a de cada um muda até 21, quase sempre até 8; as que não
                          # são a do jogo ficam a 40 ou mais das outras
COLOR_NOTE = 75           # a nota (centésimos) do ícone do dono na tela da cor dele (``by_color``: 1.331 certos, nenhum errado)
FALLEN_TILES = 3          # telas em que o ícone que apagou na morte de um jogador tem de ser do mesmo personagem (com 3, as 944 mortes de
                          # 20 lives de treino deram o personagem certo, com qualquer grupo das telas; com 2, uma em 1.001 deu o de outro)
FALLEN_NOTE, FALLEN_GAP = 60, 3       # a nota do ícone (centésimos) e a folga para o 2º personagem, para a tela contar...
FALLEN_SUM = 95           # ... e a média da nota mais ``GAPS`` folgas: segura o personagem novo no jogo, sem molde (de 10% para 3%)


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


def tints(thumbs: list, lo: float, hi: float) -> dict[int, np.ndarray]:
    """Tela -> a cor da faixa embaixo dos nossos ícones (a e b do Lab) nas miniaturas (``icones.IconWatcher.thumbs``) de [lo, hi)."""
    seen: dict[int, list] = {}
    for t, tile, data in thumbs:
        if lo <= t < hi:
            strip = np.frombuffer(base64.b64decode(data), np.uint8).reshape(-1, THUMB, THUMB, 3)[:, -2:].reshape(1, -1, 3)
            lab = cv2.cvtColor(strip.astype(np.float32) / 255, cv2.COLOR_BGR2LAB)
            seen.setdefault(int(tile), []).append(np.median(lab[0, :, 1:], axis=0))
    return {tile: np.median(some, axis=0) for tile, some in seen.items()}


def newcomers(rounds: list[dict[int, list]], owners: dict[int, str], deaths: list[list[tuple[str, dict[int, int]]]],
              playing: set[str], i: int, colors: list[dict[int, np.ndarray]] = ()) -> list[tuple[dict[int, str], list[list]]]:
    """O mesmo que ``seated`` dá para o round ``i``, com as telas dele que não têm dono conhecido; [] se não dá para saber.
    ``colors``: ``tints`` de cada round."""
    tiles = rounds[i]
    if len(tiles) < MIN_TILES or all(tile in owners for tile in tiles):
        return []
    placed = orders([one if k != i else {} for k, one in enumerate(rounds)], owners, deaths)
    first = not any(placed[:i])
    views = _views_after(placed, i) if first else _views(placed, i)
    if len(views) < len(PLAYERS):
        return []
    tint = colors[i] if colors else {}
    whose, own = _colors_of(owners, colors, i)
    known = {tile: owners[tile] for tile in tiles if tile in owners}
    found = _spread(tiles, known, views, _same_dark(tiles, deaths[i]), tint, whose)
    if found is None or first and _his_color(found, tint, whose, own) < COLORS_SEEN:
        return []
    return [({slot: who for slot, who in views[owner].items() if who in playing}, tiles[tile]) for tile, owner in found.items()]


def by_color(tiles: dict[int, list], owners: dict[int, str], colors: list[dict[int, np.ndarray]], i: int) -> dict[str, str]:
    """Jogador -> sigla, no round ``i``, de quem tem uma cor só dele no mapa: o ícone do dono na tela dessa cor que não tem dono
    conhecido, com o mesmo personagem nas outras telas."""
    if len(tiles) < MIN_TILES or not colors:
        return {}
    whose, own = _colors_of(owners, colors, i)
    out = {}
    for who in own:
        his = [tile for tile in tiles if tile not in owners and tile in colors[i] and not _far(colors[i][tile], whose[who])]
        if len(his) == 1:
            (code, note), (_, second), *_ = tiles[his[0]][OWNER_SLOT]
            others = [icons for tile, icons in tiles.items() if tile != his[0]]
            if note >= COLOR_NOTE and note - second >= FALLEN_GAP and all(any(icon[0][0] == code for icon in icons) for icons in others):
                out[who] = code
    return out


def _colors_of(owners: dict[int, str], colors: list[dict[int, np.ndarray]], i: int) -> tuple[dict[str, np.ndarray], list[str]]:
    """(jogador -> a cor das telas dele nos outros rounds; os que têm uma cor diferente da de todos os outros quatro)."""
    whose = {}
    for who in PLAYERS:
        some = [one[tile] for k, one in enumerate(colors) if k != i for tile in one if owners.get(tile) == who]
        if some:
            whose[who] = np.median(some, axis=0)
    if len(whose) < len(PLAYERS):
        return whose, []
    return whose, [who for who in PLAYERS if all(_far(whose[who], whose[other]) for other in PLAYERS if other != who)]


def _far(a: np.ndarray, b: np.ndarray) -> bool:
    return float(np.linalg.norm(a - b)) > TINT


def _same_dark(tiles: dict[int, list], deaths: list[tuple[str, dict[int, int]]]) -> list[tuple[str, dict[int, int]]]:
    """As mortes (``alone``) com o mesmo personagem no ícone que apagou em cada tela, sem a tela que não concorda, se ela é uma em
    quatro ou menos (o placar dela achado no lugar errado). Com mais, a barra juntou duas mortes numa (M80 6/23 Border round 9)."""
    out = []
    for who, slots in deaths:
        ops = {tile: tiles[tile][slot][0][0] for tile, slot in slots.items() if tile in tiles}
        for op, n in Counter(ops.values()).most_common(1):
            if 4 * (len(ops) - n) <= len(ops):
                out.append((who, {tile: slots[tile] for tile in ops if ops[tile] == op}))
    return out


def _views(placed: list[dict[int, tuple[dict[int, str], float]]], i: int) -> dict[str, dict[int, str]]:
    """Jogador -> (lugar -> jogador na tela dele), se é a mesma ordem nos rounds mais perto antes e depois do ``i``."""
    out = {}
    for who in PLAYERS:
        before, after = (next((people for one in side for people, gap in one.values() if people[OWNER_SLOT] == who and gap >= SURE), None)
                         for side in (reversed(placed[:i]), placed[i + 1:]))
        if before is not None and before == after:
            out[who] = before
    return out


def _views_after(placed: list[dict[int, tuple[dict[int, str], float]]], i: int) -> dict[str, dict[int, str]]:
    """``_views`` do primeiro round do mapa: a mesma ordem nos dois rounds mais perto depois do ``i``."""
    out = {}
    for who in PLAYERS:
        after = [people for one in placed[i + 1:] for people, gap in one.values() if people[OWNER_SLOT] == who and gap >= SURE][:2]
        if len(after) == 2 and after[0] == after[1]:
            out[who] = after[0]
    return out


def _his_color(found: dict[int, str], tint: dict[int, np.ndarray], whose: dict[str, np.ndarray], own: list[str]) -> int:
    """Em quantas telas o dono achado é confirmado pela cor, que é só dele (``own``, ``_colors_of``)."""
    return sum(who in own and tile in tint and not _far(tint[tile], whose[who]) for tile, who in found.items())


def _spread(tiles: dict[int, list], known: dict[int, str], views: dict[str, dict[int, str]], deaths: list[tuple[str, dict[int, int]]],
            tint: dict[int, np.ndarray], whose: dict[str, np.ndarray]) -> dict[int, str] | None:
    """Tela -> dono: a distribuição em que as telas mais concordam sobre o personagem de cada jogador, só pelos ícones; None se outra,
    com outros personagens, chega perto dela, ou se ela é desmentida: a morte de um jogador (``deaths``, sozinhas) apaga o ícone de
    outro, ou a cor da tela (``tint``) não é a do dono (``whose``). A morte e a cor nunca escolhem a segunda: uma morte com o nome ou o
    lugar errado numa tela só riscava a certa, e duas telas concordavam com dois nomes trocados (M80 8/27 Labs round 8)."""
    codes = sorted({code for icons in tiles.values() for icon in icons for code, _ in icon})
    notes = {}
    for tile, icons in tiles.items():
        rows = [dict(icon) for icon in icons]
        notes[tile] = np.array([[row.get(code, min(row.values())) for code in codes] for row in rows]) / 100
    slots = {owner: [next(k for k, who in people.items() if who == one) for one in PLAYERS] for owner, people in views.items()}
    new = [tile for tile in tiles if tile not in known]
    ranked = []
    for way in itertools.permutations([who for who in PLAYERS if who not in known.values()], len(new)):
        owner = {**known, **dict(zip(new, way))}
        mean = np.mean([notes[tile][slots[who]] for tile, who in owner.items()], axis=0)
        ranked.append((float(mean.max(axis=1).mean()), tuple(mean.argmax(axis=1)), owner))
    if not ranked:                                          # (mais telas que jogadores: alguém está em duas)
        return None
    ranked.sort(key=lambda one: -one[0])
    note, picks, owner = ranked[0]
    second = next((other for other, others, _ in ranked if others != picks), 0.0)
    denied = (any(views[owner[tile]][slot] != who for who, dark in deaths for tile, slot in dark.items())
              or any(tile in tint and owner[tile] in whose and _far(tint[tile], whose[owner[tile]]) for tile in new))
    return owner if note - second >= NEW_GAP and not denied else None


def _same_icon(a: list, b: list) -> bool:
    return a[OWNER_SLOT][0][0] == b[OWNER_SLOT][0][0]


def fallen(tiles: dict[int, list], bar: list[tuple]) -> dict[str, str]:
    """Jogador -> sigla, pelo ícone que apagou na morte sozinha dele, sem precisar do dono de nenhuma tela. ``tiles``: os cinco ícones
    de cada tela no round, lidos no começo da ação, com todos vivos; ``bar``: as mortes do round que a barra mostra (``alone``). O round
    em que um ícone apagou sem nenhuma morte no feed perto fica de fora: o feed perdeu ou trocou o nome de alguém, e as telas concordam
    com o nome errado (Packer 5/24 Bank round 8: na hora da morte dada ao GMZ quem apagou foi a Ela do Kason)."""
    out = {}
    for who, slots in alone(bar) if all(near for *_, near in bar) else ():
        icons = [tiles[tile][slot] for tile, slot in slots.items() if tile in tiles]
        good = [(code, note, note - second) for (code, note), (_, second), *_ in icons
                if note >= FALLEN_NOTE and note - second >= FALLEN_GAP]
        if who in PLAYERS and len(good) >= FALLEN_TILES and len({code for code, *_ in good}) == 1:
            if np.mean([note + GAPS * gap for _, note, gap in good]) >= FALLEN_SUM:
                out[who] = good[0][0]
    return out
