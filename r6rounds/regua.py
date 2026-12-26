"""Régua herdada: a tela da grade que nunca foi medida usa a régua do mesmo jogador, medida noutra tela da live.

A régua do kill feed de uma tela (``killfeed._TileFeed.geo``: a borda direita do texto, a linha de baixo e o passo entre
as linhas) só sai com 30 linhas vistas nela. Quando alguém cai ou fecha a tela, o Discord rearruma a grade em outro
tamanho por um ou dois minutos: passam poucas kills, a tela nova nunca se mede, e nada do que passou nela é lido (SR 8/31
Bank round 4: a morte do GMZ, o primeiro duelo do round, visível nas 3 telas de 836 px). Em 47 lives de treino, 180 telas
de grade ficaram assim, 503 minutos somados.

Na escala em que as telas são lidas (``killfeed.REF_W``) a régua é do JOGADOR (do HUD dele), e não do tamanho da tela: no
CAG 11/4 as telas de 836, 626 e 504 px do mesmo jogador dão 601, 601 e 600 de borda. Só a linha de baixo muda, quando a
caixa da tela perde o topo escuro: sobe a altura que falta para 16:9 (nas 37 telas de outro tamanho que se mediram
sozinhas com a borda da principal, a conta erra no máximo 1,2 px em 34).

De quem é cada tela da grade nova (``choose``): as telas ficam na mesma ordem (fileira, coluna) da grade principal, e quem
caiu só abre um buraco. São todas as correspondências que mantêm a ordem, menos as que alguma prova desmente:

- o nick do card na escolha de operador (``donocard``) é o de outra tela da principal;
- a tela já tem régua (se mediu sozinha ou emprestou pela imagem), e ela é de outra tela da principal;
- as poucas linhas achadas na tela caem na régua de outra tela (``read_lines``).

A tela só ganha a régua se todas as correspondências que sobram dão a mesma régua, e se uma prova dela mesma confirma: o card,
ou uma linha achada nela que cai na régua. Só pela ordem ela fica sem: quem cai e volta no fim da grade, ou uma tela de fora no
lugar de quem saiu, muda a ordem, e a régua de outro jogador inventa leitura (SR 8/31: a tela do GMZ com a régua do Atom deu
"Atom matou GMZ"). Pelo mesmo motivo, se as linhas da grade toda, somadas, não caem nas réguas da ordem, nenhuma tela dela
ganha. A tela que se mediu sozinha nunca troca de régua.

As provas valem só no episódio da grade em que apareceram (``_episodes``): a mesma posição da grade de 4 é do Kason num trecho
da live e do Hotancold no outro, quando quem saiu é outro. Só os episódios provados são lidos (``Ruler.spans``).

De quem é a tela (o dono, o "YOU" do feed dela) pede mais que a régua: o Hotancold e o Kason têm a mesma, a 1 px. Vale o card,
ou LINE_MIN linhas numa régua que só um jogador tem; sem isso, a tela é lida e o "YOU" dela fica sem nome.

A linha que estava no ar na hora da troca aparece nas duas grades, e a kill contaria duas vezes: a da tela herdada sai
(``repeated``), e vale a da tela que se mediu sozinha."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import combinations
from statistics import median

REF_W = 626                    # (``killfeed.REF_W``)
SIZE_TOL = 0.08                # telas da mesma grade: larguras a até isso (a caixa de quem joga em 16:10 sai mais estreita)
MIN_GRID_S = 5.0               # o episódio de grade mais curto que isso não escolhe régua (uma troca no meio) ...
MIN_REF_S = 60.0               # ... e a principal, a que diz de quem é cada régua, foi vista pelo menos isso
MIN_REF = 3                    # telas medidas na grade principal
SAME_X, SAME_Y = 3, 2.0        # duas réguas são a mesma (px na escala de leitura), com o mesmo passo
NEAR_X, NEAR_Y = 14, 4.0       # a régua que a própria tela tirou de poucas linhas pode sair até 13 px para dentro
CUT_MAX = 20.0                 # a caixa que perdeu mais topo que isso (px na escala de leitura) não herda ...
TALL_MAX = 3.0                 # ... nem a mais alta que 16:9 ou de largura diferente das outras (a escala é outra);
WIDE_TOL = 0.02                # nenhuma dessas dá a dela
BOX_TOL = 2.5                  # a caixa 16:9 (altura a até isso, em px na escala de leitura) é a tela inteira
LINE_X, LINE_Y = 2, 3.0        # a linha achada na tela cai na régua: borda direita e altura (a conta do topo erra até 2 px)
LINE_ICON = 1.17               # ... ou a borda antes do ícone de operador (tantos passos), que some na tela reduzida
LINE_MIN = 3                   # linhas (com a que ficou parada contando até LINE_CAP) para elas provarem a régua ...
LINE_CAP = 12
LINE_LEAD = 2.0                # ... e pelo menos o dobro das que caem em outra
LINE_SHARE = 0.6               # ... e esta parte das que acabam na direita da tela
LINE_AGAINST = 3               # com tantas linhas na direita da tela e menos de um quarto na régua dada, ela não vale
LINE_AGAINST_SHARE = 0.25
# ... nem a de nenhuma tela da grade, se das linhas dela toda menos que isto cai nas réguas da ordem. Nas telas medidas de 3
# vídeos de treino (113 janelas de 1 min), 1720 das 1994 linhas caem na régua da própria tela; a de outro jogador, sem contar a
# de medida igual, tem alguma linha em 14 de 361
GRID_SHARE = 0.5
STRETCH_S = 60.0               # a grade que volta depois de mais que isso, ou com outra grade no meio por mais de OTHER_S, é
OTHER_S = 1.0                  # outro episódio: quem saiu pode ser outro
JOINT_S = 1.0                  # trechos lidos a menos que isso um do outro são um só
EDGE_S = 1.0                   # a linha achada até isto depois de a tela aparecer, ou vista até isto antes de ela sumir ...
LIFE_S = 8.0                   # ... é a mesma das outras telas, se as duas pontas cabem na vida de uma linha (com folga) ...
WHOLE_S = 5.0                  # ... e do nascimento à última vez vista passa isto (11 quadros) quando ninguém corta a linha
# a caixa da grade velha fica em uso por mais 1,5 a 5 s depois da troca numa em cada três trocas com linha no ar (54 lives de
# treino), e nela a linha some antes do fim da tela: a que ainda estaria no ar também é a mesma, com a folga de um quadro
STUCK_S = 5.5
# (0.17.60) a linha que a tela herdada viu a vida inteira (10 quadros) não estava em mais nenhuma grade: fora dela só cabe um
# pedaço de 2 quadros, e é ele que sai. Com a tela de um jogador em foco no Discord por 7 s, a kill inteira saía por causa dele
FULL_S, PIECE_S = 4.5, 0.5
JOIN_S = 1.5                   # a linha nascida a até isto noutra tela é a mesma kill para o consenso (``killfeed.GROUP_GAP_S``)


@dataclass
class Tile:
    """Uma tela da live: a caixa, a régua (borda direita, linha de baixo, passo) e o perfil dos moldes (None sem medir), as
    linhas achadas nela enquanto não tinha régua (y do centro, x esquerdo, x direito e a hora; a sem hora vale em toda a live)
    e os nicks do card."""
    index: int
    rect: tuple[int, int, int, int]
    geo: tuple[float, float, float] | None = None
    profile: int | None = None
    lines: list[tuple] = field(default_factory=list)
    reads: list[tuple[float, str]] = field(default_factory=list)       # (hora, nick) dos cards
    wide: float = 0.0          # a largura comum das telas da grade dela (``_measure_box``); 0: a dela
    top: float = 0.0           # o topo que falta na caixa, em px da tela
    when: list[float] = field(default_factory=list)     # as horas das linhas que mediram a régua dela (vazio: não se sabe)

    @property
    def cut(self) -> float:
        """O topo que falta na caixa, na escala de leitura."""
        return self.top * REF_W / self.rect[2]

    @property
    def fits(self) -> bool:
        """A caixa é a tela inteira, a não ser pelo topo escuro: da largura das outras da grade, e nem mais alta que 16:9 nem
        muito mais baixa."""
        w, h = self.rect[2:]
        wide = self.wide or w
        return (abs(w - wide) <= WIDE_TOL * w and h - wide * 9 / 16 <= TALL_MAX * w / REF_W and self.cut <= CUT_MAX)


@dataclass
class Ruler:
    """A régua dada a uma tela: de que tela ela é, a régua na tela nova, e por quê."""
    source: int
    xr: int
    yb: float
    profile: int
    why: str
    hits: int = 0              # linhas achadas na tela que caem nela ...
    seen: int = 0              # ... das que acabam na direita da tela
    # os perfis das telas que ela pode ser (a régua de dois jogadores pode ser a mesma, com moldes diferentes)
    profiles: tuple[int, ...] = ()
    owner: bool = False        # a tela é do jogador de ``source``, com prova (e não só a régua)
    spans: list[tuple[float, float]] = field(default_factory=list)      # os trechos da live em que a prova vale


def moved(source: Tile, tile: Tile) -> tuple[float, float, float]:
    """A régua de ``source`` na tela ``tile``: só a linha de baixo muda, com o topo que falta em cada caixa."""
    xr, yb, pitch = source.geo
    return xr, yb + source.cut - tile.cut, pitch


def same(a, b, dx: float = SAME_X, dy: float = SAME_Y) -> bool:
    return abs(a[0] - b[0]) <= dx and abs(a[1] - b[1]) <= dy and abs(a[2] - b[2]) < 0.05


def _off(line, geo) -> float | None:
    """A que altura da régua a linha está (px até a linha do feed mais perto); None se ela não é uma das 4 do feed com a
    borda na da régua. O centro da linha de baixo fica entre ``yb`` - 1,75 e ``yb`` - 0,75 (``killfeed.measure``)."""
    cy, _, x1 = line
    xr, yb, pitch = geo
    if min(abs(x1 - 2 - xr), abs(x1 - 2 - xr + LINE_ICON * pitch)) > LINE_X:
        return None
    k = round((yb - 1.25 - cy) / pitch)
    off = cy - (yb - 1.25 - k * pitch)
    return off if 0 <= k <= 3 and abs(off) <= LINE_Y else None


def right_lines(lines) -> Counter:
    """As linhas que acabam na direita da tela, com quantas vezes cada uma conta (a linha parada, até LINE_CAP)."""
    seen = Counter((int(cy), int(x0), int(x1)) for cy, x0, x1, *_ in lines if x1 >= 0.8 * REF_W)
    spots = Counter()
    for (cy, x0, x1), n in seen.items():
        spots[cy, x1] += n
    return Counter({(cy, 0, x1): min(LINE_CAP, n) for (cy, x1), n in spots.items()})


def hits(lines: Counter, geo) -> int:
    return sum(n for line, n in lines.items() if _off(line, geo) is not None)


def read_lines(lines: Counter, rulers: list) -> list | None:
    """Das réguas ``rulers`` (já na tela), as que as linhas achadas na tela mostram; None se elas não dizem."""
    got = sorted(((hits(lines, r), i) for i, r in enumerate(rulers)), key=lambda g: (-g[0], g[1]))
    if not got or got[0][0] < LINE_MIN or got[0][0] < LINE_SHARE * sum(lines.values()):
        return None
    best = rulers[got[0][1]]
    others = [n for n, i in got if not same(rulers[i], best)]
    if others and got[0][0] < LINE_LEAD * max(others):
        return None
    return [r for r in rulers if same(r, best)]


# ---- as grades da live

def grids(presence: list, tiles: dict[int, Tile]) -> list[tuple[tuple[int, ...], float, list[tuple[float, float]]]]:
    """As grades que a live mostrou: (as telas na ordem fileira, coluna; segundos; trechos). Só telas de largura parecida
    juntas no mesmo quadro (``SIZE_TOL``); a parte de uma grade (uma tela apagada) conta na grade inteira que dura mais."""
    rows = [(float(a), float(b), int(i)) for i, a, b in presence or () if int(i) in tiles]
    cuts = sorted({a for a, _, _ in rows} | {b for _, b, _ in rows})
    spans: dict[tuple[int, ...], list[tuple[float, float]]] = {}
    ahead = sorted(rows)
    live: list[tuple[float, float, int]] = []
    n = 0
    for a, b in zip(cuts, cuts[1:]):
        while n < len(ahead) and ahead[n][0] <= a:
            live.append(ahead[n])
            n += 1
        live = [r for r in live if r[1] > a]
        for group in _by_size(sorted({i for lo, hi, i in live if lo <= a and hi >= b}), tiles):
            spans.setdefault(group, []).append((a, b))
    total = {g: sum(b - a for a, b in s) for g, s in spans.items()}
    whole: dict[tuple[int, ...], list[tuple[float, float]]] = {}
    for g in sorted(spans, key=lambda g: (-len(g), -total[g], g)):
        into = [w for w in whole if set(g) < set(w) and total[w] >= total[g]]
        if len(into) == 1:
            whole[into[0]] = whole[into[0]] + spans[g]
        else:
            whole[g] = list(spans[g])
    return [(g, sum(b - a for a, b in s), sorted(s)) for g, s in whole.items()]


def _by_size(seen: list[int], tiles: dict[int, Tile]) -> list[tuple[int, ...]]:
    out: list[list[int]] = []
    for i in sorted(seen, key=lambda i: -tiles[i].rect[2]):
        for g in out:
            if tiles[g[0]].rect[2] - tiles[i].rect[2] <= SIZE_TOL * tiles[g[0]].rect[2]:
                g.append(i)
                break
        else:
            out.append([i])
    return [_in_order(g, tiles) for g in out]


def _in_order(group: list[int], tiles: dict[int, Tile]) -> tuple[int, ...]:
    """Fileira por fileira, da esquerda para a direita (a fileira: o meio da tela a até meia tela do da 1ª dela)."""
    mid = {i: tiles[i].rect[1] + tiles[i].rect[3] / 2 for i in group}
    rows: list[list[int]] = []
    for i in sorted(group, key=lambda i: mid[i]):
        if rows and mid[i] - mid[rows[-1][0]] <= tiles[i].rect[3] / 2:
            rows[-1].append(i)
        else:
            rows.append([i])
    return tuple(i for row in rows for i in sorted(row, key=lambda i: tiles[i].rect[0]))


def _measure_box(group: list[Tile]) -> None:
    """A largura da tela inteira e o topo que falta em cada caixa (``wide``, ``top``). A caixa 16:9 é a tela inteira. A
    outra tem a largura das vizinhas, e perdeu o topo até a borda de cima da vizinha de fileira que está inteira; sem
    ela, a altura que falta para 16:9 (das caixas cortadas com vizinha inteira no treino, 46 perderam o topo e 1 o
    fundo)."""
    whole = [u for u in group if abs(u.rect[3] - u.rect[2] * 9 / 16) <= BOX_TOL * u.rect[2] / REF_W]
    for t in group:
        _, y, w, h = t.rect
        t.wide = float(w)
        if t not in whole:
            t.wide = median(u.rect[2] for u in group)
        high = t.wide * 9 / 16
        t.top = max(0.0, high - h)
        full = [u.rect[1] - max(0.0, high - u.rect[3]) for u in whole if u is not t and t not in whole
                and abs(u.rect[2] - t.wide) <= WIDE_TOL * t.wide and abs(u.rect[1] + u.rect[3] / 2 - y - h / 2) < h / 3]
        if full:
            t.top = max(0.0, y - min(full))


def within(t: float, spans, pad: float = 0.3) -> bool:
    return any(a - pad <= t <= b + pad for a, b in spans)


def _name(tile: Tile, spans=None) -> str | None:
    """O nick dos cards da tela (nos trechos ``spans``): o mais lido, com o dobro do 2º."""
    votes = Counter(w for t, w in tile.reads if spans is None or within(t, spans)).most_common(2)
    if not votes or (len(votes) > 1 and votes[0][1] < 2 * votes[1][1]):
        return None
    return votes[0][0]


# ---- a escolha

def choose(tiles: list[Tile], presence: list) -> dict[int, Ruler]:
    """A régua de cada tela sem régua que tem prova (tela -> ``Ruler``); as outras não entram."""
    by = {t.index: t for t in tiles}
    all_grids = grids(presence, by)
    for g, _, _ in sorted(all_grids, key=lambda g: g[1]):        # (a tela de duas grades fica com a que durou mais)
        _measure_box([by[i] for i in g])
    refs = [(g, s) for g, s, _ in all_grids
            if s >= MIN_REF_S and sum(by[i].geo is not None for i in g) >= MIN_REF]
    if not refs:
        return {}
    # a principal: a de mais telas medidas; entre elas, a que durou mais
    main = max(refs, key=lambda r: (sum(by[i].geo is not None for i in r[0]), r[1]))[0]
    out = {}
    for tile in tiles:
        if tile.geo is None and (got := _ruler_of(tile, main, all_grids, presence, by)) is not None:
            out[tile.index] = got
    return out


def _source_ok(tile: Tile) -> bool:
    return tile.geo is not None and tile.profile is not None and tile.fits


def _episodes(grid: tuple[int, ...], spans, presence: list, by: dict[int, Tile]) -> list[list[tuple[float, float]]]:
    """Os trechos ``spans`` da grade, juntos por episódio: entre um e outro ninguém entrou nem saiu. A grade que voltou depois
    de STRETCH_S, ou com uma tela que não é dela no meio (a grade de 5 de volta), é outro episódio."""
    others = [(float(a), float(b)) for i, a, b in presence if int(i) in by and int(i) not in grid]
    out: list[list[tuple[float, float]]] = []
    for a, b in sorted(spans):
        if out:
            end = out[-1][-1][1]
            if a - end <= STRETCH_S and not any(min(hi, a) - max(lo, end) > OTHER_S for lo, hi in others):
                out[-1].append((a, b))
                continue
        out.append([(a, b)])
    return out


def _joined(spans) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for a, b in sorted(spans):
        if out and a - out[-1][1] <= JOINT_S:
            out[-1] = (out[-1][0], max(b, out[-1][1]))
        else:
            out.append((a, b))
    return out


def _lines(tile: Tile, spans) -> Counter:
    """As linhas da direita da tela, achadas nos trechos ``spans``."""
    return right_lines(ln for ln in tile.lines if len(ln) < 4 or within(ln[3], spans))


def _ruler_of(tile: Tile, main: tuple[int, ...], all_grids, presence: list, by: dict[int, Tile]) -> Ruler | None:
    """A régua da tela, escolhida em cada episódio das grades dela em separado (``_ruler_in``). Uma tela só tem uma régua: fica
    a do episódio com mais linhas (sem linha nenhuma, o mais longo), e só os que dão essa mesma régua são lidos."""
    if tile.index in main or not tile.fits:
        return None
    got = []
    for g, _, spans in all_grids:
        if tile.index not in g:
            continue
        for part in _episodes(g, spans, presence, by):
            s = sum(b - a for a, b in part)
            if s >= MIN_GRID_S and (r := _ruler_in(tile, g, main, part, by)) is not None:
                got.append((r.hits, s, part, r))
    if not got:
        return None
    best = max(got, key=lambda g: g[:2])[3]
    pitch = by[best.source].geo[2]
    same_ = [g for g in got if same((g[3].xr, g[3].yb, by[g[3].source].geo[2]), (best.xr, best.yb, pitch))]
    own = [(float(a), float(b)) for i, a, b in presence if int(i) == tile.index]
    read = [(max(a, lo), min(b, hi)) for *_, part, _ in same_ for a, b in part for lo, hi in own if min(b, hi) >= max(a, lo)]
    rulers = [r for *_, r in same_]
    return Ruler(best.source, best.xr, best.yb, best.profile, " e ".join(sorted({w for r in rulers for w in r.why.split(" e ")})),
                 sum(r.hits for r in rulers), sum(r.seen for r in rulers), tuple(sorted({p for r in rulers for p in r.profiles})),
                 all(r.owner and r.source == best.source for r in rulers), _joined(read))


def _ruler_in(tile: Tile, grid: tuple[int, ...], main: tuple[int, ...], spans, by: dict[int, Tile]) -> Ruler | None:
    """A régua da tela num episódio só (``spans``) da grade ``grid``, com as provas dele."""
    places = _places(tile.index, grid, main, spans, by)
    if not places or any(not _source_ok(by[j]) for j in places):
        return None
    lines, order = _lines(tile, spans), sorted(places)
    rulers = [moved(by[j], tile) for j in order]
    if any(not same(r, rulers[0]) for r in rulers):
        return None
    seen = sum(lines.values())
    n_hits, k = max((hits(lines, r), -k) for k, r in enumerate(rulers))
    source, ruler = by[order[-k]], rulers[-k]
    others = [moved(by[j], tile) for j in main if by[j].geo is not None]
    card = _name(tile, spans)
    card_ok = card is not None and _name(source) == card
    if seen:
        # as linhas da própria tela: alguma na régua, e nenhuma régua de outro jogador com mais
        if (not n_hits or seen >= LINE_AGAINST and n_hits < LINE_AGAINST_SHARE * seen
                or any(hits(lines, r) > n_hits for r in others if not same(r, ruler))):
            return None
    elif not card_ok:
        return None
    # de quem é a tela: o card, ou as linhas numa régua que só um jogador tem (com os cinco medidos)
    told = read_lines(lines, others) if len(others) == len(main) else None
    owner = card_ok or (told is not None and len(told) == 1 and same(told[0], ruler))
    players = {source.index} if owner else {j for j in main if _source_ok(by[j]) and same(moved(by[j], tile), ruler)}
    return Ruler(source.index, int(round(ruler[0])), _settle(lines, ruler), source.profile,
                 " e ".join(w for w, ok in (("card", card_ok), ("linhas", n_hits)) if ok), n_hits, seen,
                 tuple(sorted({by[j].profile for j in players})), owner)


def _settle(lines: Counter, ruler) -> float:
    """A linha de baixo acertada pelas linhas da própria tela (pelo menos LINE_MIN na régua, metade delas na mesma altura):
    a conta do topo que falta pode errar 1 ou 2 px, e com 2 px os nomes já não são lidos."""
    offs = sorted(off for line, n in lines.items() if (off := _off(line, ruler)) is not None for _ in range(n))
    if len(offs) < LINE_MIN:
        return ruler[1]
    mid = offs[len(offs) // 2]
    if abs(mid) < 0.75 or 2 * sum(abs(o - mid) <= 1 for o in offs) < len(offs):
        return ruler[1]
    return ruler[1] + mid


def _places(index: int, grid: tuple[int, ...], main: tuple[int, ...], spans, by: dict[int, Tile]) -> set[int]:
    """As telas da principal que a tela ``index`` da grade ``grid`` pode ser no episódio ``spans``. Vazio sem nenhuma
    correspondência, ou se as linhas de todas as telas da grade, somadas, desmentem a ordem (GRID_SHARE)."""
    if len(grid) > len(main):
        return set()
    allowed = [_allowed(by[i], main, spans, by) for i in grid]
    lines = [_lines(by[i], spans) if by[i].geo is None and by[i].fits else Counter() for i in grid]
    fall = [{j: hits(ln, moved(by[j], by[i])) for j in main if by[j].geo is not None} for i, ln in zip(grid, lines)]
    at, out, agree = grid.index(index), set(), False
    for c in combinations(range(len(main)), len(grid)):
        if not all(main[j] in ok for j, ok in zip(c, allowed)):
            continue
        out.add(main[c[at]])
        told = [k for k, j in enumerate(c) if main[j] in fall[k]]
        seen = sum(sum(lines[k].values()) for k in told)
        agree = agree or seen < LINE_AGAINST or sum(fall[k][main[c[k]]] for k in told) >= GRID_SHARE * seen
    return out if agree else set()


def _allowed(tile: Tile, main: tuple[int, ...], spans, by: dict[int, Tile]) -> set[int]:
    """As telas da principal que as provas da própria tela deixam."""
    if tile.index in main:
        return {tile.index}
    ok = set(main)
    who = _name(tile, spans)
    if who is not None:
        names = {j: _name(by[j]) for j in main}
        ok = {j for j in ok if names[j] == who} or {j for j in ok if names[j] is None}
    near = {j for j in main if by[j].geo is not None}
    if tile.geo is not None:
        # a régua que ela tirou noutro episódio pode ser de quem estava nela então
        if tile.when and sum(within(t, spans) for t in tile.when) < LINE_SHARE * len(tile.when):
            return ok
        # (a que saiu de poucas linhas pode ser outra coisa: sem nenhuma parecida, não diz nada)
        like = {j for j in near if same(moved(by[j], tile), tile.geo, NEAR_X, NEAR_Y)}
        if like:
            ok &= like | {j for j in main if by[j].geo is None}
    elif tile.lines:
        rulers = {j: moved(by[j], tile) for j in main if by[j].geo is not None}
        told = read_lines(_lines(tile, spans), list(rulers.values()))
        if told is not None:
            ok &= {j for j, r in rulers.items() if any(same(r, q) for q in told)}
    return ok


# ---- a linha que estava no ar na troca de grade

@dataclass
class Shown:
    """Uma linha lida: a tela, quando nasceu, quando foi vista por último, e a fileira (0: a de baixo) em que nasceu."""
    tile: int
    birth: float
    end: float
    pos: int = 0


def repeated(shown: list[Shown], presence: list, inherited: set[int]) -> set[int]:
    """As linhas (índices) das telas de régua herdada que são de antes ou de depois da troca de grade:

    - a tela herdada aparece com linhas que já estavam no ar na grade que sumiu (a mais velha é a de cima): saem;
    - ela some com linhas no ar, e a tela que se mediu sozinha aparece com elas: saem as da herdada, e a kill fica como
      era lida antes, na tela que volta;
    - nos dois casos, também a que sumiu antes do fim da tela, se ainda estaria no ar quando a outra aparece e as duas somam
      uma vida só (STUCK_S): a caixa velha continua em uso um pouco depois da troca, e nela já não há linha;
    - a linha que a tela herdada viu a vida inteira (FULL_S) fica, e sai o pedaço dela (PIECE_S) na outra tela;
    - ela aparece depois das outras da mesma grade, com uma linha que elas já mostravam: sai se nasceu mais de JOIN_S
      depois. Menos que isso o consenso das telas já junta as duas numa kill só, e ela é mais uma prova (SR 8/31 Bank
      round 4, a morte do GMZ: numa tela aos 771,5 s, e na outra aos 772,0, quando ela aparece)."""
    spans: dict[int, list[tuple[float, float]]] = {}
    for i, a, b in presence or ():
        spans.setdefault(int(i), []).append((float(a), float(b)))
    of: dict[int, list[int]] = {}
    for k, ln in enumerate(shown):
        of.setdefault(ln.tile, []).append(k)
    born = [ln.birth for ln in shown]           # (na grade que troca duas vezes seguidas, a hora da 1ª tela)
    out: set[int] = set()

    def pairs(old: list[int], new: list[int], end: float) -> tuple:
        """(quantas, ..., [(a de ``old``, a de ``new`` que a continua)]), da mais velha para a mais nova: as duas cabem numa
        vida (LIFE_S; STUCK_S se a velha foi vista por último antes de ``end``). De todos os jeitos de juntar o maior número
        delas, vale o que menos passa de WHOLE_S; no empate, o das velhas que nasceram por último (a primeira a sumir é a mais
        velha) com as novas mais de cima."""
        olds, news = sorted(old, key=lambda k: born[k]), sorted(new, key=lambda k: (-shown[k].pos, shown[k].birth))

        @lru_cache(None)
        def tail(i: int, j: int) -> tuple:
            if i == len(olds) or j == len(news):
                return 0, 0.0, 0, 0, ()
            found = [tail(i + 1, j), tail(i, j + 1)]
            life = shown[news[j]].end - born[olds[i]]
            if life <= (LIFE_S if shown[olds[i]].end >= end else STUCK_S):
                n, over, age, top, got = tail(i + 1, j + 1)
                found.append((n + 1, over - max(0.0, life - WHOLE_S), age + i, top - j, ((olds[i], news[j]), *got)))
            return max(found)

        return tail(0, 0)

    for a, i, b in sorted((a, i, b) for i in inherited if i in of for a, b in spans.get(i, ())):
        here = [k for k in of[i] if a - 0.01 <= shown[k].birth <= b + 0.01]
        whole = [k for k in here if shown[k].end - shown[k].birth >= FULL_S - 0.01]
        first = [k for k in here if shown[k].birth <= a + EDGE_S and k not in whole]
        for still in (False, True):             # a grade que sumiu, e as telas que continuam na tela
            best: tuple = (0, 0.0, 0, 0, ())
            for j, parts in spans.items():
                before = max(((lo, hi) for lo, hi in parts if lo < a), default=None)
                if j != i and before is not None and (before[1] > a + EDGE_S) == still:
                    end = min(before[1], a) - EDGE_S
                    aired = [k for k in of.get(j, ()) if shown[k].birth < a - 0.01
                             and (shown[k].end >= end or not still and shown[k].birth + WHOLE_S >= a)]
                    best = max(best, pairs(aired, [k for k in first if k not in out], end), key=lambda r: r[:2])
            for o, k in best[-1]:
                born[k] = min(born[k], born[o])
                if not still or shown[k].birth - born[k] > JOIN_S:
                    out.add(k)
        for j, parts in spans.items() if whole else ():
            if j in inherited:
                continue
            scraps = [k for k in of.get(j, ()) if shown[k].end - shown[k].birth <= PIECE_S + 0.01]
            ends = max((hi for _, hi in parts if hi < a), default=None)
            begins = min((lo for lo, _ in parts if lo > b), default=None)
            if ends is not None:                # o pedaço de antes de ela aparecer, e o de depois de ela sumir
                out |= {o for o, _ in pairs([k for k in scraps if ends - EDGE_S <= shown[k].end <= ends + 0.01],
                                            [k for k in whole if shown[k].birth <= a + EDGE_S], 0.0)[-1]}
            if begins is not None:
                out |= {n for _, n in pairs([k for k in whole if shown[k].end >= b - EDGE_S],
                                            [k for k in scraps if begins - 0.01 <= shown[k].birth <= begins + EDGE_S], 0.0)[-1]}
        left = [k for k in here if k not in out and k not in whole]
        best = (0, 0.0, 0, 0, ())
        for j, parts in spans.items():
            for lo, _ in parts if j not in inherited else ():
                if b < lo <= b + LIFE_S and not any(x < lo - 0.01 and y >= b for x, y in parts):
                    back = [k for k in of.get(j, ()) if lo - 0.01 <= shown[k].birth <= lo + EDGE_S]
                    last = [k for k in left if shown[k].end >= b - EDGE_S or shown[k].birth + WHOLE_S >= lo]
                    best = max(best, pairs(last, back, b - EDGE_S), key=lambda r: r[:2])
        out |= {o for o, _ in best[-1]}
    return out
