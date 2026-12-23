"""O que o relógio do round marcava em cada kill nossa, em cada morte nossa e no plant.

Pedido do analista (23/12): "adaptar o programa para pegar o timing que o relógio do round estava quando uma kill foi pega por
parte do nosso time ou quando alguém do nosso time morreu. Todas as kills devem ter esse campo", com o exemplo:

    Spiritz kill 2:20
    Spiritz kill 2:00
    Spiritz morreu 1:30

É a última conta da análise (``decide``): só olha o que o resto já decidiu (``killfeed.RoundKills``) e não muda nada dele. As
leituras do relógio são as do ``relogio``.

- A hora é a da linha do feed na própria tela em que ela apareceu, com o relógio dessa tela: as telas da grade chegam com
  atrasos diferentes, mas numa tela a linha e o relógio são do mesmo instante. Com várias telas, vale a hora em que elas
  concordam (``AGREE_S``). A tela sem relógio nessa hora usa o das outras, com o atraso entre elas medido.
- A linha achada atrasada (nascida acima da fileira de baixo sem ter entrado junto com outra, a que só metade foi vista, a
  kill que veio só da conta do round) não dá a hora sozinha: sem outra tela concordando, "?".
- Com o desativador plantado não há relógio na tela: a kill e a morte de depois do plant saem com o tempo desde ele
  (``after_plant``: "plant +0:12"), e o plant também tem a linha dele, com o relógio de quando ele aconteceu.
- O que não dá para saber sai "?" (``DOUBT``): nada é inventado.

``fields`` é o único lugar que faz a conta fechar: um campo por kill e um por morte, por jogador, sempre os mesmos números das
colunas Kills e Died da planilha.
"""

from __future__ import annotations

from typing import NamedTuple

from . import relogio
from .killfeed import DOUBLE_GAP_S, FEED_LIFE_S, FPS, LAG_MAX_S, NAMES, REBORN_S, _came_first, _windows, redone_start

KILL, DEATH, PLANT = "kill", "morreu", "plant"
DOUBT = "?"
THEIRS = "Adversário"        # quem plantou, quando foi o outro time
AGREE_S = 1.0                # as telas que concordam na hora (a passada do feed lê um quadro a cada meio segundo)
LINK_BEFORE_S = 5.0          # o link abre o vídeo um pouco antes
CLOCK_BACK_S = 3.0           # o relógio lido tanto tempo depois do "plant": não era o plant
PLANT_MAX_S = 50.0           # o desativador leva 45 s: depois disso o round já acabou
PLANTING_S = 8.0             # quem começou a plantar antes de 0:00 ainda pode acabar uns 7 s depois, com o relógio parado em 0:00
FAR_S = 60.0                 # o relógio da tela lido até tanto tempo antes ou depois, no mesmo round
WHOLE_LIFE = (10, 12)        # uma linha fica 5,5 s no feed (11 quadros da passada): vista isso tudo, foi vista desde o começo
ARRIVED_S = 0.75             # a tela que só passou a mostrar o feed tão pouco antes da linha: ela já podia estar lá
HIDDEN_S = 0.75              # tela única: a linha que só aparece tanto tempo depois do banner é de antes dele


class Moment(NamedTuple):
    """Um campo do pedido: quem, o quê, o que o relógio marcava, e a hora do vídeo (s; None = não se sabe) com o link."""

    who: str                 # o jogador; no plant deles, ``THEIRS``; no nosso sem nome, "?"
    kind: str                # KILL, DEATH ou PLANT
    clock: str = DOUBT       # "2:34", "plant +0:12" ou "?"
    t: float | None = None
    link: str = ""

    def text(self) -> str:
        """No formato do analista: "Spiritz kill 2:20", "Spiritz morreu 1:30", "Atom plant 0:41"."""
        return f"{self.who} {self.kind} {self.clock}"


def after_plant(seconds: float) -> str:
    """O campo da kill (ou da morte) de depois do plant, quando a tela não tem mais relógio: o tempo desde o plant."""
    return f"plant +{relogio.text(seconds)}"


def fields(kills: dict[str, int], died, moments, planter: str | None = None) -> list[Moment]:
    """Os campos do round: exatamente ``kills[jogador]`` kills e uma morte para cada um de ``died``, na ordem do relógio, e o
    plant. É a garantia do pedido ("todas as kills devem ter esse campo") e vale para qualquer conta que mude as kills depois
    da leitura do feed (o TAB, as dadas pelo analista em ``video.KILL_FIXES``): o que falta sai "?", no fim; e, sobrando
    momento, sai o da mesma linha lida de novo (até ``REBORN_S`` depois) ou, sem saber qual sobra, todos os do jogador viram "?".
    ``planter``: quem plantou, pelo Objetivo do round, para o plant nosso que estava sem nome (o que o analista deu depois da
    leitura, ``video.OBJECTIVE_FIXES``)."""
    moments = [m._replace(who=planter) if planter and (m.kind, m.who) == (PLANT, DOUBT) else m for m in moments or ()]
    need = {**{(w, KILL): int(n) for w, n in kills.items() if n}, **{(w, DEATH): 1 for w in died}}
    out: list[Moment] = []
    for key, n in need.items():
        mine = [m for m in moments if (m.who, m.kind) == key]
        while len(mine) > n:
            again = next((b for a, b in zip(mine, mine[1:]) if None not in (a.t, b.t) and 0 <= b.t - a.t <= REBORN_S), None)
            if again is None:
                mine = []
                break
            mine.remove(again)
        out += mine
        need[key] = n - len(mine)
    place = {id(m): i for i, m in enumerate(moments)}
    out = sorted(out + [m for m in moments if m.kind == PLANT], key=lambda m: place[id(m)])
    order = {w: i for i, w in enumerate(NAMES)}
    return out + [Moment(w, kind) for (w, kind), n in sorted(need.items(), key=lambda x: (order.get(x[0][0], 9), x[0][1]))
                  for _ in range(n)]


def round_fields(ev) -> list[Moment]:
    """Os campos de um round da análise (``fields``); [] se o kill feed dele não foi lido."""
    rk = getattr(ev, "kills", None)
    if rk is None:
        return []
    return fields(rk.kills, rk.died, rk.moments, rk.objective[0] if rk.objective and rk.objective[1] == PLANT else None)


def decide(maps, kills: dict | None) -> None:
    """Põe em cada round com os kills lidos os momentos dele (``RoundKills.moments``), na ordem em que aconteceram. ``kills``:
    as leituras do kill feed (``"kills"`` do leituras.json.gz); sem ``"relogio"`` (leitura antiga), tudo sai "?", só com a
    hora do vídeo."""
    kills = kills or {}
    windows = {id(ev): (lo + quiet, hi) for ev, lo, hi, quiet in _windows(maps)}
    clocks = _Clocks(kills)
    for match in maps:
        before = 0.0
        for ev in match.rounds:
            rk = getattr(ev, "kills", None)
            if rk is not None:
                if rk.redone is not None:        # (os kills são os do round refeito: a janela é a dele)
                    new = next((x for x in match.discarded if x.t_start == rk.redone), None)
                    window = (before if new is None else redone_start(match, ev, new), rk.redone + 1.0)
                else:
                    ts = [e.t for e in rk.events]
                    window = windows.get(id(ev)) or (before, max(ts, default=before) + 1.0)
                rk.moments = _round(clocks, ev, rk, *window)
            if not ev.placeholder:
                before = max(before, ev.t_end)


def summary(maps) -> str:
    """Uma linha para o registro: em quantas kills e mortes a hora foi lida."""
    all_ = [m for match in maps for ev in match.rounds for m in round_fields(ev)]
    ours = [m for m in all_ if m.kind != PLANT]
    return (f"{sum(m.clock != DOUBT for m in ours)} de {len(ours)} kills e mortes com a hora do round, "
            f"{sum(m.kind == PLANT for m in all_)} plant(s)")


class _Clocks:
    """O relógio de cada tela (``relogio``) e as linhas do feed de cada uma, numa live."""

    def __init__(self, kills: dict):
        self.spans = kills.get("relogio") or []
        self.plants = kills.get("objetivo") or []
        self.born: dict[int, list[tuple[float, int]]] = {}       # tela -> as linhas do feed nela (quando e em que fileira nasceram)
        for ln in kills.get("linhas") or []:
            if ln["obs"]:
                self.born.setdefault(ln["tela"], []).append((ln["t"], ln["obs"][0][1]))
        self.shown: dict[int, list[float]] = {}                  # tela -> quando ela passou a mostrar o feed
        for tile, start, _ in kills.get("presenca") or []:
            self.shown.setdefault(int(tile), []).append(float(start))

    def entered(self, tile: int, t: float, pos: int, seen: int = 0) -> bool:
        """A linha achada em ``t`` na fileira ``pos`` (0 = a de baixo), vista ``seen`` vezes, entrou no feed nessa hora? Sim, se
        ela durou a vida inteira; ou se entrou embaixo (mais acima, só com as fileiras de baixo entrando junto: duas kills no
        mesmo quadro) numa tela que já mostrava o feed.

        Medido em 8 lives de treino (22 a 23/12, 4.150 linhas contra a hora das outras telas): das que passam aqui, 99,6%
        estão a até 1 s da hora certa."""
        if WHOLE_LIFE[0] <= seen <= WHOLE_LIFE[1]:
            return True
        near = {p for b, p in self.born.get(tile, ()) if abs(b - t) <= DOUBLE_GAP_S}
        return all(p in near for p in range(pos)) and not any(0 <= t - a < ARRIVED_S for a in self.shown.get(tile, ()))

    def end(self, tile: int, t: float, plant: float | None) -> float | None:
        """O segundo do vídeo em que o relógio da ação da ``tile`` chegaria a 0:00, na reta que vale em ``t``; None sem
        relógio que sirva. Depois do ``plant`` (a hora dele no vídeo) o relógio some, e vale a reta de antes dele."""
        for at in (t,) if plant is None or t < plant else (t, plant):
            span = relogio.span_at(self.spans, tile, at)
            if span is not None and relogio.is_action(self.spans, span) is not False:
                return span[relogio.END]
            # o relógio coberto nessa hora (a tela de quem morreu): a reta do mesmo round, até ``FAR_S`` antes ou depois
            same = [(max(s[relogio.T0] - at, at - s[relogio.T1]), s[relogio.END]) for s in self.spans
                    if s[relogio.TILE] == tile and s[relogio.END] - relogio.ACTION_S - 1 <= at <= s[relogio.END] + PLANTING_S
                    and relogio.is_action(self.spans, s)]
            if same and min(same)[0] <= FAR_S:
                return min(same)[1]
            # (sem o atraso entre as duas telas medido, o relógio da outra não serve)
            others = {s[relogio.TILE] for s in self.spans} - {tile}
            if any(relogio.at(self.spans, o, at) is not None and relogio.lag(self.spans, tile, o, at) is not None
                   for o in others):
                got = relogio.from_others(self.spans, tile, at)
                if got is not None and got[1] <= AGREE_S:
                    return got[0] + at
        return None


def _hits(fe, clocks: _Clocks) -> list[list[tuple[int, float, bool]]]:
    """Onde e quando a linha de cada kill do evento (``FeedEvent.count``) entrou: [(tela, hora, se a hora é a de quando ela
    entrou mesmo)]. Vazio para a kill que veio só da conta do round (``killfeed.close_counts``) e para a linha velha achada de
    novo depois do banner (``killfeed._late_events``)."""
    if not (fe.spliced or fe.lines or fe.order) and fe.tiles:
        # quem saiu do jogo (``killfeed.apply_left``): a mensagem dá a hora, sem dizer a tela
        return [[(tile, fe.t, False) for tile in sorted({s[relogio.TILE] for s in clocks.spans})]]
    if fe.late and fe.old_lines and not fe.extra:
        # a linha velha achada de novo depois do banner: as telas a mostram de novo juntas, e a hora em que elas concordam é
        # a de quando ela voltou, não a da kill (SSG 6/16 Lair round 7: 4 s depois do banner, em duas telas). A morte que só
        # os nicks aprendidos deram (``extra``) também é ``late``, mas é uma linha de dentro do round, com a hora dela
        return [[] for _ in range(max(1, fe.count))]
    if fe.spliced:
        # a segunda metade de uma linha longa: entrou uma vida antes de a linha sumir (estimado)
        return [[(ln.tile, ln.birth + ln.seen / FPS - FEED_LIFE_S, False) for ln in fe.spliced]]
    tiles: dict[int, list[tuple[float, int, int]]] = {}
    for ln in fe.lines:
        if ln.obs:
            tiles.setdefault(ln.tile, []).append((ln.birth, ln.obs[0].pos, ln.seen))
    for tile, (t, minus) in fe.order.items():
        tiles.setdefault(tile, [(t, -minus, 0)])
    out: list[list[tuple[int, float, bool]]] = [[] for _ in range(max(1, fe.count))]
    for tile, found in tiles.items():
        found = [(t, pos, clocks.entered(tile, t, pos, n)) for t, pos, n in sorted(found, key=lambda x: (x[0], -x[1]))]
        if len(found) > len(out):                # (a linha perdida e achada de novo na mesma tela)
            found = [x for x in found if x[2]] or found
        if len(found) >= len(out) or len(out) == 1:
            for k, (t, _, ok) in enumerate(found[:len(out)]):
                out[k].append((tile, t, ok))
    return out


def _agreed(found: list[tuple[float, float, bool]]) -> tuple[float, float] | None:
    """[(o que o relógio marcava, hora do vídeo, se a hora é certa)], um de cada tela -> (relógio, hora) em que as telas
    concordam. A linha nunca é vista antes de entrar, só depois: das que concordam, vale a que a viu antes. Uma tela só vale se
    a hora dela é certa; duas ou mais que discordam sem maioria não valem."""
    found = sorted(found, reverse=True)
    groups = [[x for x in found if 0 <= top[0] - x[0] <= AGREE_S] for top in found]
    groups = [g for g in groups if len(g) > 1 or g[0][2]]
    if not groups:
        return None
    most = max(len(g) for g in groups)
    best = [g for g in groups if len(g) == most]
    if most == 1 and len(best) > 1:
        return None
    return best[0][0][:2]


def _round(clocks: _Clocks, ev, rk, lo: float, hi: float) -> list[Moment]:
    action = [s for s in clocks.spans if s[relogio.T1] >= lo and s[relogio.T0] <= hi
              and relogio.is_action(clocks.spans, s) is not False]
    plant = _plant(clocks, ev, rk, action, lo, hi)
    left_at_plant, plant_t = plant[2:] if plant is not None else (None, None)
    # o último relógio lido no round: bem depois dele, sem a hora do plant, a tela já podia estar sem relógio
    last_read = min((s[relogio.END] - s[relogio.T1] for s in action), default=0.0)
    last_read -= relogio.SLACK_S if plant is None or left_at_plant is not None else AGREE_S
    rows: list[tuple] = []                                # (o que o relógio marcaria, o campo, o evento do feed se é um só)
    # na live de uma tela só, o começo do banner é o fim do round nela: a linha que só aparece bem depois estava escondida, e
    # a hora dela é a de quando a tela voltou a mostrar o feed (9 de umas 2.000 nas de treino; na grade cada tela tem um atraso)
    alone = len({s[relogio.TILE] for s in clocks.spans}) == 1
    over = (rk.redone if rk.redone is not None else ev.t_start) + HIDDEN_S if alone else float("inf")

    def clock_of(left: float) -> str:
        if left_at_plant is None or left >= left_at_plant - 0.5:
            return relogio.text(max(0.0, left)) if left >= max(last_read, -AGREE_S) else DOUBT
        gone = left_at_plant - left
        return after_plant(gone) if gone <= PLANT_MAX_S else DOUBT

    def timed(hits) -> tuple[float, float] | None:
        found = []
        for tile, t, ok in hits:
            end = clocks.end(tile, t, plant_t)
            if end is not None and end - t <= relogio.ACTION_S + 1.0:
                found.append((end - t, t, ok and t <= over))
        return _agreed(found)

    def put(who: str, kind: str, got: tuple[float, float] | None, t: float | None, fe=None) -> None:
        if got is None or clock_of(got[0]) == DOUBT:
            rows.append((None, Moment(who, kind, DOUBT, t), None))
        else:
            rows.append((got[0], Moment(who, kind, clock_of(got[0]), got[1]), fe if fe is not None and fe.count == 1 else None))

    for w in NAMES:
        # as kills: as do feed e, faltando uma na conta, a linha fraca que virou o primeiro duelo (``RoundKills.order_only``)
        mine = [e for e in rk.events if e.kind == "kill" and e.who == w]
        if sum(e.count for e in mine) < rk.kills.get(w, 0):
            mine += [e for e in rk.order_only if e.kind == "kill" and e.who == w][:1]
        for e in mine:
            for hits in _hits(e, clocks):
                put(w, KILL, timed(hits), min((t for _, t, _ in hits), default=e.t if e.tiles else None), e)
        if w not in rk.died:
            continue
        # a morte: a linha dela (a que mais telas viram) ou, sem ela, os ícones da barra de cima apagando
        deaths = [e for e in rk.events + rk.order_only if e.kind == "morte" and e.who == w]
        tries = [(_hits(e, clocks)[0], e) for e in sorted(deaths, key=lambda e: (e.order_only, -e.tiles, e.t))]
        tries += [([(tile, t, True) for tile, t in rk.icon_times.get(at, {}).items()], None)
                  for who, at in rk.icon_deaths + rk.icon_seen if who == w]
        got, fe = next(((x, e) for x, e in ((timed(hits), e) for hits, e in tries) if x is not None), (None, None))
        known = [e.t for e in deaths] + [t for who, t in rk.icon_deaths if who == w]
        put(w, DEATH, got, known[0] if known else None, fe)
    if plant is not None:
        who, clock, left, t = plant
        rows.append((left, Moment(who, PLANT, clock, t), None))
    # na ordem em que aconteceram: pelo relógio e, onde ele falta, pela hora do vídeo (a reta do round é a mediana das outras)
    ends = sorted(left + m.t for left, m, _ in rows if left is not None and m.t is not None)
    ref = ends[len(ends) // 2] if ends else 0.0

    def when(row) -> tuple:
        left, m, _ = row
        if left is None and m.t is None:
            return 1, 0.0
        return 0, -left if left is not None else m.t - ref

    rows.sort(key=when)
    # com o mesmo relógio, a linha de cima do feed é a primeira, como no primeiro duelo (SSG 8/30 Chalet round 5: a kill do
    # Kason e a do GMZ, as duas em 1:53)
    for _ in range(len(rows) ** 2):
        for i, ((_, a, x), (_, b, y)) in enumerate(zip(rows, rows[1:])):
            if a.clock == b.clock and x is not None and y is not None and x is not y and _came_first(y, x):
                rows[i:i + 2] = rows[i + 1], rows[i]
                break
        else:
            break
    return [m for _, m, _ in rows]


def _plant(clocks: _Clocks, ev, rk, action: list, lo: float, hi: float) -> tuple[str, str, float | None, float | None] | None:
    """O plant do round (nosso ou deles): (quem, o que o relógio marcava, o mesmo em segundos, a hora no vídeo); None se não
    houve. ``action``: os trechos do relógio na ação do round. O retângulo vermelho no lugar do tempo (``objective.timer_box``)
    também aparece solto, sem plant: só é ele se nenhuma tela leu o relógio depois e o ícone do placar não diz que ninguém
    plantou. O plant que houve e nenhuma tela mostrou (junto com o fim do round) sai "?"."""
    from .cause import ATK, KILLS, OBJECTIVE, TIME, for_decision
    from .objective import DEFUSE, PLANT as OURS, PLANT_MIN_SUPPORT, ours

    kind = rk.objective[1] if rk.objective else None
    cause, side = for_decision(ev)
    if rk.redone is not None:                # (o ícone é o do round original)
        cause = None
    if cause in (KILLS, TIME) and kind is None:
        return None
    mine = kind == OURS
    known = mine or kind == DEFUSE or cause == OBJECTIVE
    # (no nosso ataque o plant só pode ser nosso, mesmo com o Objetivo do round vazio)
    who = (rk.objective[0] or DOUBT) if mine else DOUBT if side == ATK else THEIRS
    for rec in clocks.plants:
        t = rec["t"]
        if not lo <= t < hi or not (known or ours(rec) or rec["apoio"] >= PLANT_MIN_SUPPORT):
            continue
        near = [s for s in action if s[relogio.T0] <= t + LAG_MAX_S]
        shown = [s for s in near if str(s[relogio.TILE]) in rec["telas"]] or near
        if not shown:
            if action:                       # o relógio deste round só começou depois: é o plant de um round anterior
                continue
            return who, DOUBT, None, t
        # a tela mais adiantada foi a 1ª com o retângulo, até meio segundo depois do plant, e o relógio lido por último foi
        # antes dele: o meio dos dois
        left = min(s[relogio.END] for s in shown) - t
        if left < -PLANTING_S or any(s[relogio.END] - s[relogio.T1] < left - CLOCK_BACK_S and s[relogio.N] > 1 for s in action):
            continue
        left = (left + max(left, min([left + 1 / FPS] + [s[relogio.END] - s[relogio.T1] for s in shown]))) / 2
        return who, relogio.text(max(0.0, left)) if left <= relogio.ACTION_S else DOUBT, left, t
    return (who, DOUBT, None, None) if known else None
