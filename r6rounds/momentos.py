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
- No round em que as kills são "?" (``killfeed.RoundKills.not_read``: quase nada do feed foi lido), a primeira linha diz isso
  (``UNREAD``), e as que apareceram saem embaixo dela, com a hora: não pode parecer que o round teve só aquelas.
- Round refeito: a hora é sempre a do que valeu. Sem o feed dele lido, as kills ainda são as da tentativa abandonada
  (``RoundKills.abandoned``) e a hora delas sai "?".
- Junto vai o adversário da kill e da morte (``oponente``, a coluna "Opponent"): só um campo a mais, que não muda nada.

``fields`` é o único lugar que faz a conta fechar: um campo por kill e um por morte, por jogador, sempre os mesmos números das
colunas Kills e Died da planilha.
"""

from __future__ import annotations

import statistics
from bisect import bisect_left, bisect_right
from itertools import combinations
from typing import NamedTuple

from . import oponente, relogio
from .banner import WIN
from .killfeed import (
    CROP_OBS_LATE, DOUBLE_GAP_S, FEED_LIFE_S, FPS, LAG_MAX_S, NAMES, REBORN_S, _came_first, _last_seen, _windows, lent_spans,
    redone_start,
)

KILL, DEATH, PLANT = "kill", "morreu", "plant"
VERBS = {KILL: "matou", DEATH: "morreu para"}                # ... com o nome do adversário
UNREAD = "kills do round"    # o round de kills "?": um aviso só, antes das que apareceram
UNREAD_WHY = "quase nada do feed foi lido"
DOUBT = "?"
THEIRS = "Adversário"        # quem plantou, quando foi o outro time
SO_PELO_RESULTADO = "houve plant"        # (``objective_note``) o começo do motivo do Objetivo "?" que saiu do plant e do resultado
AGREE_S = 1.0                # as telas que concordam na hora (a passada do feed lê um quadro a cada meio segundo)
ALONE_S = 0.95               # a tela sozinha tanto tempo antes de todas as outras: seguia a linha de antes no lugar da nova
LINK_BEFORE_S = 5.0          # o link abre o vídeo um pouco antes
CLOCK_BACK_S = 3.0           # o relógio lido tanto tempo depois do "plant": não era o plant
PLANT_MAX_S = 50.0           # o desativador leva 45 s: depois disso o round já acabou
PLANTING_S = 8.0             # quem começou a plantar antes de 0:00 ainda pode acabar uns 7 s depois, com o relógio parado em 0:00
FAR_S = 60.0                 # o relógio da tela lido até tanto tempo antes ou depois, no mesmo round
WHOLE_LIFE = (10, 12)        # uma linha fica 5,5 s no feed (11 quadros da passada): vista isso tudo, foi vista desde o começo
CAME_SEEN = 7                # vista tantos quadros (2/3 da vida dela) desde a fileira de baixo: a tela viu a linha entrar
LIFE_S = (4.5, 5.5)          # ... e da 1ª à última vez que ela é vista passa isto
UNREAD_S = 0.6               # o nome lido mais tarde que isso não foi lido no 1º recorte da linha (meio segundo depois de ela nascer)
FOUND_S = 1.0                # a linha perdida é achada de novo até tanto tempo depois
TRACK_MAX_S = 20.0           # a trilha mais longa que se olha para trás (várias linhas emendadas)
GLIMPSE_S = 2.0              # o feed que só apareceu por tão pouco tempo: a linha já podia estar nele
ARRIVED_S = 0.75             # a tela que só passou a mostrar o feed tão pouco antes da linha: ela já podia estar lá
SOFT_SUPPORT = 15            # o vermelho com um pouco menos de apoio que o ``objective.PLANT_MIN_SUPPORT``, com o relógio sumindo ali (``_stopped``)
ORDER_S = 1.6                # dois lances até tanto um do outro no relógio: quem diz a ordem é o lugar no feed (``_by_place``)
REREAD_S = 6.0               # a linha relida é a do lance até tanto da hora dele (``reread_clocks``)
SAME_TIME_S = 0.3            # a linha vista no mesmo quadro que o plant (um quadro depois já são 0,5 s)
ENDING_S = 3.0               # tela única: o feed que some tão perto do banner some porque o round acabou
HIDDEN_S = 0.75              # tela única: a linha que só aparece tanto tempo depois do banner é de antes dele


class Moment(NamedTuple):
    """Um campo do pedido: quem, o quê, o que o relógio marcava, e a hora do vídeo (s; None = não se sabe) com o link."""

    who: str                 # o jogador; no plant deles, ``THEIRS``; no nosso sem nome, "?"
    kind: str                # KILL, DEATH, PLANT ou UNREAD (o round de kills "?")
    clock: str = DOUBT       # "2:34", "plant +0:12" ou "?"
    t: float | None = None
    link: str = ""
    opponent: str = ""       # o nick do adversário (``oponente``): "?" sem certeza, "" não procurado (e no plant)

    def text(self) -> str:
        """No formato do analista: "Spiritz matou Kyno.DZ 2:20", "Spiritz morreu para Kyno.DZ 1:30"; sem o nome, "Spiritz kill
        2:20" e "Spiritz morreu 1:30"; "Atom plant 0:41"; e "kills do round: ? (...)"."""
        if self.kind == UNREAD:
            return f"{UNREAD}: {DOUBT} ({UNREAD_WHY})"
        if self.kind in VERBS and self.opponent not in ("", DOUBT, oponente.TK):
            return f"{self.who} {VERBS[self.kind]} {self.opponent} {self.clock}"
        return f"{self.who} {self.kind} {self.clock}"


def after_plant(seconds: float) -> str:
    """O campo da kill (ou da morte) de depois do plant, quando a tela não tem mais relógio: o tempo desde o plant."""
    return f"plant +{relogio.text(seconds)}"


def fields(kills: dict[str, int], died, moments, planter: str | None = None, unread: bool = False) -> list[Moment]:
    """Os campos do round: exatamente ``kills[jogador]`` kills e uma morte para cada um de ``died``, na ordem do relógio, e o
    plant. É a garantia do pedido ("todas as kills devem ter esse campo") e vale para qualquer conta que mude as kills depois
    da leitura do feed (o TAB, as dadas pelo analista em ``video.KILL_FIXES``): o que falta sai "?", no fim; e, sobrando
    momento, sai o da mesma linha lida de novo (até ``REBORN_S`` depois) ou, sem saber qual sobra, todos os do jogador viram "?".
    ``planter``: quem plantou, pelo Objetivo do round, para o plant nosso que estava sem nome (o que o analista deu depois da
    leitura, ``video.OBJECTIVE_FIXES``). ``unread``: as kills do round são "?", e ``kills`` são só as que apareceram: o aviso
    (``UNREAD``) vem antes delas."""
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
    out += [Moment(w, kind) for (w, kind), n in sorted(need.items(), key=lambda x: (order.get(x[0][0], 9), x[0][1]))
            for _ in range(n)]
    return [Moment(DOUBT, UNREAD), *out] if unread else out


def round_fields(ev) -> list[Moment]:
    """Os campos de um round da análise (``fields``); [] se o kill feed dele não foi lido."""
    rk = getattr(ev, "kills", None)
    if rk is None:
        return []
    return fields(rk.kills, rk.died, rk.moments, rk.objective[0] if rk.objective and rk.objective[1] == PLANT else None,
                  rk.not_read)


def decide(maps, kills: dict | None) -> None:
    """Põe em cada round com os kills lidos os momentos dele (``RoundKills.moments``), na ordem em que aconteceram. ``kills``:
    as leituras do kill feed (``"kills"`` do leituras.json.gz); sem ``"relogio"`` (leitura antiga), tudo sai "?", só com a
    hora do vídeo. Na grade os nomes dos adversários vêm das leituras (``oponente.fill``); na análise eles ainda não foram lidos,
    e o ``nomefeed`` os põe depois."""
    kills = kills or {}
    windows = {id(ev): (lo + quiet, hi) for ev, lo, hi, quiet in _windows(maps)}
    clocks = _Clocks(kills)
    for match, names in zip(maps, _opponents(maps, kills)):
        before = 0.0
        for ev in match.rounds:
            rk = getattr(ev, "kills", None)
            if rk is not None and rk.abandoned is not None:
                # as kills são as da tentativa abandonada: a hora delas não é a do round que valeu
                rk.moments = [Moment(rk.objective[0] or DOUBT, PLANT)] if rk.objective and rk.objective[1] == PLANT else []
            elif rk is not None:
                if rk.redone is not None:        # (os kills são os do round refeito: a janela é a dele)
                    new = next((x for x in match.discarded if x.t_start == rk.redone), None)
                    window = (before if new is None else redone_start(match, ev, new), rk.redone + 1.0)
                else:
                    ts = [e.t for e in rk.events]
                    window = windows.get(id(ev)) or (before, max(ts, default=before) + 1.0)
                rk.moments = _round(clocks, ev, rk, *window, names)
                _ours_unnamed(ev, rk)
            if not ev.placeholder:
                before = max(before, ev.t_end)
    try:
        oponente.fill(maps, kills)
    except Exception:  # noqa: BLE001 - é só mais um campo: sem ele o resto dos momentos vale
        pass


def _ours_unnamed(ev, rk) -> None:
    """O Objetivo não sai "ninguém" quando os lances do round dizem que houve plant ou desativação nossa (``RoundKills.objective``
    vazio -> sem dono, "?"): o plant nosso sem autor, e o plant deles no round que nós ganhamos (depois dele, só se ganha com a
    desativação). O ``objective.decide`` é mais exigente com o vermelho do relógio do que ``_plant``, e os dois saíam dizendo coisas
    diferentes. Só põe a dúvida: o nome continua sendo dado por quem viu o plant (ou pelo analista, ``video.OBJECTIVE_FIXES``)."""
    from .cause import for_decision
    from .objective import DEFUSE

    if rk.objective != ():
        return
    plant = next((m for m in rk.moments or () if m.kind == PLANT), None)
    if plant is None:
        return
    if plant.who == DOUBT:
        rk.objective, rk.objective_note = (None, PLANT), "o relógio do round parou no plant, e nenhuma tela mostrou o autor"
    elif plant.who == THEIRS and getattr(ev, "result", None) == WIN and rk.redone is None:
        # (sem o lado do round, o plant tanto pode ser nosso quanto deles com a nossa desativação: os dois são nossos)
        known = for_decision(ev)[1] is not None
        rk.objective = None, DEFUSE if known else ""
        rk.objective_note = f"{SO_PELO_RESULTADO} deles e nós ganhamos o round, o que só dá com a desativação" if known else \
            f"{SO_PELO_RESULTADO} e nós ganhamos o round: ou ele é nosso, ou nós desativamos"
        alive = [w for w in NAMES if w not in rk.died]
        if known and len(alive) == 1:            # (só diz: quem desativou quem confirma é ele)
            rk.objective_note += f"; dos nossos, só o {alive[0]} estava vivo"


def _opponents(maps, kills: dict) -> list:
    """Quem dá o adversário de cada partida (``oponente.Match``); None onde não há como. Um erro aqui não tira a hora."""
    try:
        return oponente.Video(kills).matches(maps)
    except Exception:  # noqa: BLE001 - é só mais um campo: sem ele os adversários saem "?"
        return [None] * len(maps)


def _named(found, *args) -> str:
    """O adversário pelo ``found`` (``Match.kill`` ou ``Match.death``); "" sem ele."""
    if found is None:
        return ""
    try:
        return found(*args)
    except Exception:  # noqa: BLE001 - idem
        return DOUBT


def summary(maps) -> str:
    """Uma linha para o registro: em quantas kills e mortes a hora foi lida."""
    all_ = [m for match in maps for ev in match.rounds for m in round_fields(ev)]
    ours = [m for m in all_ if m.kind in (KILL, DEATH)]
    unread = sum(m.kind == UNREAD for m in all_)
    named = sum(m.opponent not in ("", DOUBT) for m in ours)
    return (f"{sum(m.clock != DOUBT for m in ours)} de {len(ours)} kills e mortes com a hora do round, "
            f"{sum(m.kind == PLANT for m in all_)} plant(s)" + (f", {unread} round(s) com as kills \"?\"" if unread else "")
            + (f", {named} com o nick do adversário" if any(m.opponent for m in ours) else ""))


class _Track(NamedTuple):
    """Uma linha do feed numa tela, como o rastreio a seguiu (``killfeed._TileFeed``)."""

    birth: float
    row: int                 # a fileira em que nasceu (0 = a de baixo)
    seen: int                # em quantos quadros
    last: float              # quando foi vista por último
    last_row: int            # ... e em que fileira (a das observações guardadas)


class _Clocks:
    """O relógio de cada tela (``relogio``) e as linhas do feed de cada uma, numa live."""

    def __init__(self, kills: dict):
        self.spans = kills.get("relogio") or []
        self.plants = kills.get("objetivo") or []
        self.single = "ocr" in kills                             # live de uma tela só: a linha guarda quando o nome foi lido
        self.tracks: dict[int, list[_Track]] = {}                # tela -> as linhas do feed nela, na ordem em que nasceram
        for ln in kills.get("linhas") or []:
            if ln["obs"]:
                obs = ln["obs"]
                self.tracks.setdefault(ln["tela"], []).append(_Track(
                    ln["t"], obs[0][1], ln["n"], obs[-1][0] + max(0, ln["n"] - len(obs)) / FPS, obs[-1][1]))
        for found in self.tracks.values():
            found.sort()
        self.shown: dict[int, list[float]] = {}                  # tela -> quando ela passou a mostrar o feed
        for tile, start, _ in kills.get("presenca") or []:
            self.shown.setdefault(int(tile), []).append(float(start))
        for tile, read in lent_spans(kills.get("telas")).items():        # (a de régua herdada só mostra o feed onde foi lida)
            self.shown.setdefault(tile, []).extend(float(start) for start, _ in read)

    def near(self, tile: int, lo: float, hi: float) -> list[_Track]:
        """As linhas da tela nascidas de ``lo`` a ``hi``."""
        found = self.tracks.get(tile, [])
        return found[bisect_left(found, lo, key=lambda x: x.birth):bisect_right(found, hi, key=lambda x: x.birth)]

    def entered(self, tile: int, t: float, row: int, seen: int = 0, read: float | None = None,
                known: frozenset = frozenset(), came: tuple = ()) -> tuple[float, bool]:
        """(a hora em que entrou no feed a linha achada em ``t`` na fileira ``row`` (0 = a de baixo) e vista ``seen`` vezes, se
        essa hora é certa). ``read``: na live de uma tela só, quando o nome foi lido nela pela 1ª vez. ``known``: quando nasceram
        as linhas desta tela em que o nome já foi lido. ``came``: quando as telas viram a linha deste evento entrar embaixo: a
        achada de novo na fileira de cima junto com uma delas é a de antes, que a nova empurrou (um Consulate, round 11: a 2ª kill do
        Spiritz saía na hora da 1ª, 3,5 s antes).

        A hora é a de ``t`` se a linha durou a vida inteira; ou se entrou embaixo (mais acima, só com as fileiras de baixo
        entrando junto: duas kills no mesmo quadro) numa tela que já mostrava o feed. Menos quando ela já estava lá, seguida
        como se fosse a de antes (``_followed``): aí vale a hora em que a de antes foi empurrada para cima (``_pushed_at``), se
        dela até a linha sumir dá uma vida; senão a hora não é certa.

        Medido nas 8 lives de treino gravadas também em grade (23/12, 1.427 campos contra as telas da grade): as 13 linhas que
        essa regra muda ficam a até 0,5 s da hora certa; estavam a de 1 a 4,5 s dela."""
        whole = WHOLE_LIFE[0] <= seen <= WHOLE_LIFE[1]
        again = not any(abs(x - t) <= DOUBLE_GAP_S for x in came)
        mine = next((x for x in self.near(tile, t - 0.01, t + 0.01) if x.seen == seen), None)
        if mine is not None and seen >= WHOLE_LIFE[0] and read is not None and read - t > UNREAD_S:
            # o nome só apareceu depois de a linha de antes subir: a trilha é a de antes, e a nova entrou no lugar dela
            late = read - t >= CROP_OBS_LATE[0] / FPS                  # (nos dois primeiros recortes era outra linha)
            at = self._pushed_at(tile, mine, mine, t + CROP_OBS_LATE[-1] / FPS if late else read)
            if at is not None or late and not whole:
                return (t, False) if at is None else (at, True)
        if whole:
            return t, True
        # (a que durou mais que uma vida são duas linhas: na fileira de cima, a 1ª delas também pode ser a achada de novo)
        host = self._followed(tile, mine) if mine is not None and (seen < WHOLE_LIFE[0] or mine.row) else None
        if host is not None:
            at = self._pushed_at(tile, host, mine, t - DOUBLE_GAP_S)
            if at is not None or host.seen > WHOLE_LIFE[1]:            # (duas linhas numa trilha só: não se sabe quando a 2ª entrou)
                return (t, False) if at is None else (at, True)
            if (again and row and mine.row and host.row == host.last_row == 0 and host.birth not in known
                    and LIFE_S[0] <= mine.last - host.birth <= LIFE_S[1]):
                # a própria linha, que entrou embaixo: o rastreio a perdeu quando outra a empurrou para cima, e a achou de novo
                # na fileira de cima (5F 21/8 Bank round 3: a kill do Atom saía 1,5 s depois, e atrás da do Spiritz)
                return host.birth, True
        rows = {x.row for x in self.near(tile, t - DOUBLE_GAP_S, t + DOUBLE_GAP_S)}
        if again and row == 1 and 0 not in rows and mine is not None and seen < WHOLE_LIFE[0]:
            # nada nasceu embaixo dela: a trilha de baixo era a dela até outra a empurrar, e seguiu na que entrou (M80 23/6 Bank
            # round 10: a morte do Kason saía 2 s depois, na hora da kill do Atom)
            under = [x.birth for x in self.near(tile, t - LIFE_S[1], t - DOUBLE_GAP_S - 0.01)
                     if x.row == x.last_row == 0 and x.last > t and x.birth not in known
                     and LIFE_S[0] <= mine.last - x.birth <= LIFE_S[1]]
            if under:
                # (outra já achada em cima antes desta: a trilha de baixo trocou de dona ali, e foi quando esta entrou)
                swaps = [x.birth for x in self.near(tile, under[-1] + 0.01, t - 0.01)
                         if x.row >= 1 and x.birth not in known
                         and not any(y.row < x.row for y in self.near(tile, x.birth - DOUBLE_GAP_S, x.birth + DOUBLE_GAP_S))]
                return (swaps or under)[-1], True
        return t, (all(p in rows for p in range(row))
                   and not any(0 <= t - a < ARRIVED_S for a in self.shown.get(tile, ())))

    def second_kill(self, tile: int, t: float, row: int, mine: dict[int, list[float]]) -> bool:
        """Num evento de duas kills do mesmo jogador, a linha dele achada em ``t`` na fileira ``row`` é a da 1ª, que a 2ª acabou de
        empurrar para cima? Aí ``t`` é a hora em que a 2ª entrou: a trilha de baixo, já lida com o nome dele, durou mais que uma vida
        (o rastreio seguiu a 2ª no lugar da 1ª), e de ``t`` até ela sumir dá uma vida (C9 6/12 Clubhouse round 6: a última kill do
        Kason, a que acabou o round, saía "?"). ``mine``: quando nasceram as linhas deste evento, por tela.

        Não vale se quem entrou aí pode ser outro jogador: uma linha deste evento nasceu depois disso, ou, nessa hora, noutra tela,
        entrou embaixo uma linha que não é deste evento. Quase sempre é isso: nas lives de treino, 19 das 23 trilhas assim são a
        morte de um dos nossos empurrada pela linha de outro."""
        under = self.near(tile, t - LIFE_S[1], t - DOUBLE_GAP_S - 0.01)
        if row != 1 or any(x.row == 0 for x in self.near(tile, t - DOUBLE_GAP_S, t + DOUBLE_GAP_S)) or not any(
                x.birth in mine.get(tile, ()) and x.row == x.last_row == 0 and x.seen > WHOLE_LIFE[1]
                and LIFE_S[0] <= x.last - t <= LIFE_S[1] for x in under):
            return False
        if any(b > t + DOUBLE_GAP_S for b in mine[tile]):
            return False
        for other in self.tracks.keys() - {tile}:
            at, ours = t + (relogio.lag(self.spans, other, tile, t) or 0.0), mine.get(other, ())
            if any(b > at + AGREE_S for b in ours) or any(
                    x.row == 0 and x.birth not in ours for x in self.near(other, at - AGREE_S, at + AGREE_S)):
                return False
        return True

    def _followed(self, tile: int, line: _Track) -> _Track | None:
        """A linha de antes que o rastreio seguia no lugar de ``line`` até ela ser achada; None se ``line`` é nova. A linha nova
        entra embaixo com um desenho parecido com o da velha, que sobe: às vezes o rastreio segue a nova como se fosse a
        velha, e só quando a perde a acha com o texto dela, 2 a 4 s depois (DZ 12/10 Fortress round 3, tela única: a kill do
        Atom em 1:15 saía 1:11). A de antes acaba quando ``line`` nasce, na fileira de onde ``line`` veio: a mesma, menos as
        que entraram embaixo dela nessa hora."""
        def host(x: _Track) -> _Track | None:
            below = len({y.row for y in self.near(tile, x.birth - DOUBLE_GAP_S, x.birth + DOUBLE_GAP_S) if y.row < x.row})
            return max((y for y in self.near(tile, x.birth - TRACK_MAX_S, x.birth - DOUBLE_GAP_S - 0.01)
                        if 0 < x.birth - y.last <= FOUND_S and y.last_row == x.row - below), key=lambda y: y.last, default=None)

        found = host(line)
        # a de cima continua a de antes: a de baixo é a nova
        if found is not None and any(x.row > line.row and host(x) is found
                                     for x in self.near(tile, line.birth - DOUBLE_GAP_S, line.birth + DOUBLE_GAP_S)):
            return None
        return found

    def _pushed_at(self, tile: int, host: _Track, line: _Track, until: float) -> float | None:
        """A hora (até ``until``) em que uma linha nova entrou embaixo enquanto o rastreio seguia ``host``: a velha apareceu na
        fileira de cima sem nenhuma nascer embaixo dela. Só com a vida de uma linha certa daí até ``line`` sumir (se ela emenda
        duas linhas, não se sabe quando a 1ª sumiu: basta ela ainda estar viva quando foi achada)."""
        def fits(at: float) -> bool:
            if line.seen > WHOLE_LIFE[1] and line is not host:
                return line.birth - at <= LIFE_S[0]
            return LIFE_S[0] <= line.last - at <= LIFE_S[1]

        found = [x.birth for x in self.near(tile, host.birth + 0.01, min(until, host.last))
                 if x is not host and x.row >= 1 and fits(x.birth)
                 and not any(y.row < x.row for y in self.near(tile, x.birth - DOUBLE_GAP_S, x.birth + DOUBLE_GAP_S))]
        return found[-1] if found else None

    def glimpse(self, tile: int, t: float, seen: int) -> float | None:
        """A última hora do relance em que a linha achada em ``t`` foi vista: a tela mostrou o feed por até ``GLIMPSE_S``, com nada
        nele logo antes nem logo depois; None se não é isso (JJ 11/12 Border round 9, tela única: duas linhas vistas por 1,5 s,
        4 s depois de entrarem)."""
        around = self.near(tile, t - TRACK_MAX_S, t + GLIMPSE_S + FOUND_S)
        mine = [x for x in around if abs(x.birth - t) <= DOUBLE_GAP_S]
        end = max((x.last for x in mine), default=t)
        if not seen or end - t > GLIMPSE_S or any(x not in mine and x.last >= t - FOUND_S and x.birth <= end + FOUND_S
                                                  for x in around):
            return None
        return end

    def end(self, tile: int, t: float, plant: float | None) -> float | None:
        """O segundo do vídeo em que o relógio da ação da ``tile`` chegaria a 0:00, na reta que vale em ``t``; None sem
        relógio que sirva. Depois do ``plant`` (a hora dele no vídeo) o relógio some, e vale a reta de antes dele: o que só
        aparece depois não é o deste round (a última kill, segundos antes do banner, pegava a contagem da escolha de operador do
        seguinte: 5F 13/9 Villa round 9, 20 s depois do plant, saía "plant +0:10")."""
        spans = self.spans if plant is None or t < plant else [s for s in self.spans if s[relogio.T0] <= plant + LAG_MAX_S]
        for at in (t,) if plant is None or t < plant else (t, plant):
            span = relogio.span_at(spans, tile, at)
            if span is not None and relogio.is_action(self.spans, span) is not False:
                return span[relogio.END]
            # o relógio coberto nessa hora (a tela de quem morreu): a reta do mesmo round, até ``FAR_S`` antes ou depois
            same = [(max(s[relogio.T0] - at, at - s[relogio.T1]), s[relogio.END]) for s in spans
                    if s[relogio.TILE] == tile and s[relogio.END] - relogio.ACTION_S - 1 <= at <= s[relogio.END] + PLANTING_S
                    and relogio.is_action(self.spans, s)]
            if same and min(same)[0] <= FAR_S:
                return min(same)[1]
            # (sem o atraso entre as duas telas medido, o relógio da outra não serve)
            others = {s[relogio.TILE] for s in spans} - {tile}
            if any(relogio.at(spans, o, at) is not None and relogio.lag(spans, tile, o, at) is not None for o in others):
                got = relogio.from_others(spans, tile, at)
                if got is not None and got[1] <= AGREE_S:
                    return got[0] + at
        return None


def _hits(fe, clocks: _Clocks, over: float | None = None) -> list[list[tuple[int, float, bool]]]:
    """Onde e quando a linha de cada kill do evento (``FeedEvent.count``) entrou: [(tela, hora, se a hora é a de quando ela
    entrou mesmo)]. ``over``: na live de uma tela só, quando o round acabou (depois disso a hora não vale). Vazio para a kill que
    veio só da conta do round (``killfeed.close_counts``) e para a linha velha achada de novo depois do banner
    (``killfeed._late_events``)."""
    if not (fe.spliced or fe.lines or fe.order) and fe.tiles:
        # quem saiu do jogo (``killfeed.apply_left``): a mensagem dá a hora, sem dizer a tela
        return [[(tile, fe.t, False) for tile in sorted({s[relogio.TILE] for s in clocks.spans})]]
    if fe.late and fe.old_lines and not fe.extra and not any(WHOLE_LIFE[0] <= ln.seen <= WHOLE_LIFE[1] for ln in fe.lines):
        # a linha velha achada de novo depois do banner: as telas a mostram de novo juntas, e a hora em que elas concordam é
        # a de quando ela voltou, não a da kill (C9 12/6 Clubhouse round 8). A morte que só os nicks aprendidos deram (``extra``)
        # também é ``late``, mas é uma linha de dentro do round, com a hora dela. E a que foi vista a vida inteira daí em diante
        # não é velha: entrou ali, já em cima de outra que entrou junto (5F 7/7 Labs round 10, o Kason; SSG 6/16 Lair round 7, o
        # Hotancold numa tela 4 s atrasada: os dois vistos nos recortes)
        return [[] for _ in range(max(1, fe.count))]
    if fe.spliced:
        # a segunda metade de uma linha longa: entrou uma vida antes de a linha sumir (estimado)
        return [[(ln.tile, ln.birth + ln.seen / FPS - FEED_LIFE_S, False) for ln in fe.spliced]]
    tiles: dict[int, list[tuple[float, int, int, float | None]]] = {}
    for ln in fe.lines:
        if ln.obs:
            tiles.setdefault(ln.tile, []).append((ln.birth, ln.obs[0].pos, ln.seen, ln.obs[0].t if clocks.single else None))
    for tile, (t, minus) in fe.order.items():
        tiles.setdefault(tile, [(t, -minus, 0, None)])
    if fe.kind != "kill" and fe.count > 1:
        tiles = _one_death(tiles, clocks)        # (uma morte é uma só: com a conta de 2, só votavam as telas com duas linhas)
    out: list[list[tuple[int, float, bool]]] = [[] for _ in range(max(1, fe.count) if fe.kind == "kill" else 1)]
    if len(out) == 1:
        # a linha que a tela perdeu e achou de novo no fim (``killfeed._rest_of``): entrou uma vida antes de sumir. A trilha do
        # começo pode ser a da linha de antes (Tryout 5/5 Chalet round 12: a kill do Atom é 1:16, e saía 1:17, na hora da morte de
        # antes dela)
        gone = {ln.tile: _last_seen(ln) for ln in fe.ends}
        out[0] += [(tile, t - FEED_LIFE_S, True) for tile, t in gone.items()]
        tiles = {tile: found for tile, found in tiles.items() if tile not in gone}
    came = tuple(x[0] for found in tiles.values() for x in found if x[1] == 0 and x[2] >= CAME_SEEN)
    births = {tile: [x[0] for x in found] for tile, found in tiles.items()}
    short: list[tuple[int, list[tuple[float, bool]]]] = []         # as telas com linhas a menos
    for tile, found in tiles.items():
        got, known = [], frozenset(x[0] for x in found)
        for line in sorted(found, key=lambda x: (x[0], -x[1])):
            t, ok = clocks.entered(tile, *line, known, came)
            ok = ok or fe.kind == "kill" and fe.count > 1 and t == line[0] and clocks.second_kill(tile, t, line[1], births)
            if over is not None:
                end = clocks.glimpse(tile, line[0], line[2])
                ok = ok and t <= over + HIDDEN_S and (end is None or end >= over - ENDING_S)
            got.append((t, ok))
        found = sorted(got, key=lambda x: x[0])
        if len(found) > len(out):                # (a linha perdida e achada de novo na mesma tela)
            found = [x for x in found if x[1]] or found
        if len(found) >= len(out) or len(out) == 1:
            for k, (t, ok) in enumerate(found[:len(out)]):
                out[k].append((tile, t, ok))
        else:
            short.append((tile, found))
    if fe.piled and all(out):
        _place(out, short, clocks)
    return out


def _one_death(tiles: dict[int, list[tuple]], clocks: _Clocks) -> dict[int, list[tuple]]:
    """A linha da morte lida duas vezes no round (``FeedEvent.count`` de 2), uma por tela: {tela: [(nascimento, fileira, quadros,
    1ª vez)]}. A que nasce já em cima de outra, na tela que já tinha a dele, é a mesma linha achada de novo quando a de baixo a
    empurrou. Sobrando duas que entraram embaixo, uma é de outro lance com o nome dele: vale a que as telas de uma linha só viram,
    pelo relógio de cada uma; no empate, a 1ª."""
    out = {}
    for tile, found in tiles.items():
        first = min(x[0] for x in found)
        out[tile] = sorted(x for x in found if x[1] <= 0 or x[0] == first)

    def left(tile: int, x: tuple) -> float | None:
        end = clocks.end(tile, x[0], None)
        return None if end is None else end - x[0]

    two = [(a, b) for tile, found in out.items() if len(found) > 1
           if (a := left(tile, found[0])) is not None and (b := left(tile, found[-1])) is not None]
    second = 0
    if two:
        a, b = (statistics.median(x[k] for x in two) for k in (0, 1))
        for tile, found in out.items():
            if len(found) == 1 and (at := left(tile, found[0])) is not None:
                second += 1 if abs(at - b) < abs(at - a) else -1
    return {tile: found[-1:] if second > 0 else found[:1] for tile, found in out.items()}


def _place(out: list[list[tuple[int, float, bool]]], short: list[tuple[int, list[tuple[float, bool]]]], clocks: _Clocks) -> None:
    """(0.17.63) Põe em cada kill do evento (``out``) a linha das telas com linhas a menos (``short``), se só há um jeito de elas
    baterem, a até um quadro (DOUBLE_GAP_S), com a hora das telas que têm todas. Só na conta que a pilha aumentou
    (``FeedEvent.piled``): sem isso, a tela que tinha todas as linhas da conta de antes deixava de votar, e a hora mudava (C9 9/23
    Lair round 2: a 3ª kill do Hotancold, 1:14, saía 1:13). Nas outras contas a tela com linhas a menos continua sem voto."""
    full = [list(hits) for hits in out]

    def far(k: int, tile: int, t: float) -> float:
        gaps = sorted(abs(t - at - (relogio.lag(clocks.spans, tile, other, at) or 0.0)) for other, at, _ in full[k])
        return gaps[len(gaps) // 2]

    for tile, found in short:
        ways = [ks for ks in combinations(range(len(out)), len(found))
                if all(far(k, tile, t) <= DOUBLE_GAP_S + 0.01 for k, (t, _) in zip(ks, found))]
        if len(ways) == 1:
            for k, (t, ok) in zip(ways[0], found):
                out[k].append((tile, t, ok))


def _agreed(found: list[tuple[float, float, bool]]) -> tuple[float, float] | None:
    """[(o que o relógio marcava, hora do vídeo, se a hora é certa)], um de cada tela -> (relógio, hora) em que as telas
    concordam. A linha nunca é vista antes de entrar, só depois: das que concordam, vale a que a viu antes. Uma tela só vale se
    a hora dela é certa; duas ou mais que discordam sem maioria não valem.

    A tela que diz 1 s antes de todas as outras, e as outras juntas, também não vale: quase sempre a trilha dela começou na
    linha de antes ("X has found the bombs" ou outra kill), que a nova empurrou para cima (DZ 12/10 Kafe round 6: a kill do
    Kason saía antes da morte do Atom). Medido nas 16 lives de treino e em 2 vídeos inteiros (24/12): muda 19 de umas 4.200
    linhas; nos vídeos, olhados quadro a quadro, só as 2 erradas das 170."""
    found = sorted(found, reverse=True)
    if len(found) > 2 and found[0][0] - found[1][0] >= ALONE_S and found[1][0] - found[-1][0] <= AGREE_S:
        found = found[1:]
    groups = [[x for x in found if 0 <= top[0] - x[0] <= AGREE_S] for top in found]
    groups = [g for g in groups if len(g) > 1 or g[0][2]]
    if not groups:
        return None
    most = max(len(g) for g in groups)
    best = [g for g in groups if len(g) == most]
    if most == 1 and len(best) > 1:
        return None
    left, t = best[0][0][:2]
    return left + entered_before(most), t


def _seen_at(hits: list[tuple[int, float, bool]], default: float | None) -> float | None:
    """A hora do vídeo da linha, para o link, quando não se sabe o que o relógio marcava: a em que as telas concordam e, sem
    maioria, a da que a viu antes. Uma tela só enganada (a linha achada de novo no lugar de outra) não puxa o link (M80
    8/27 Bank round 8: a 2ª kill do GMZ abria 3,5 s antes, na hora da 1ª). Medido em 4.058 linhas de 18 vídeos de treino que têm
    o relógio lido (24/12): fora de 1 s da hora com o relógio ficavam 17, ficam 10, e nenhuma piora."""
    got = _agreed([(-t, t, ok) for _, t, ok in hits])
    return got[1] if got is not None else min((t for _, t, _ in hits), default=default)


def entered_before(tiles: int) -> float:
    """Quanto antes do quadro em que foi vista a linha entrou, em média: a passada do feed lê um quadro a cada meio segundo; com
    várias telas (cada uma num ponto do meio segundo), a que a viu antes estava mais perto da hora certa."""
    return 1 / FPS / (tiles + 1)


def _round(clocks: _Clocks, ev, rk, lo: float, hi: float, names=None) -> list[Moment]:
    from .cause import KILLS, TIME, for_decision
    from .objective import PLANT_MIN_SUPPORT

    phases = [(relogio.is_action(clocks.spans, s), s) for s in clocks.spans if s[relogio.T1] >= lo and s[relogio.T0] <= hi]
    # com a ação do round na tela, o relógio que não se sabe de que fase é não é dela: no 1º round, o dos bans, onde um vermelho
    # solto virava o plant (M80 23/6 Border round 1: o de 2:12 saía 0:02, e as kills de depois dele, com um relógio que já não havia)
    action = [s for is_, s in phases if is_] or [s for is_, s in phases if is_ is None]
    plant = _plant(clocks, ev, rk, action, lo, hi)
    left_at_plant, plant_t = plant[2:] if plant is not None else (None, None)
    # o último relógio lido no round: bem depois dele, sem a hora do plant, a tela já podia estar sem relógio
    last_read = min((s[relogio.END] - s[relogio.T1] for s in action), default=0.0)
    last_read -= relogio.SLACK_S if plant is None or left_at_plant is not None else AGREE_S
    rows: list[tuple] = []                                # (o que o relógio marcaria, o campo, o evento do feed se é um só)
    # na live de uma tela só, o começo do banner é o fim do round nela: a linha que só aparece bem depois estava escondida, e
    # a hora dela é a de quando a tela voltou a mostrar o feed (9 de umas 2.000 nas de treino; na grade cada tela tem um atraso)
    alone = len({s[relogio.TILE] for s in clocks.spans}) == 1
    over = (rk.redone if rk.redone is not None else ev.t_start) if alone else None

    # o ícone do placar diz que ninguém plantou, e nenhuma tela mostrou o retângulo vermelho: o relógio andou até o fim do round,
    # mesmo sem ser lido nos últimos segundos (em vermelho, com os centésimos). E quem morre ou mata depois de 0:00 está em volta de
    # alguém que ainda planta: ele fica em 0:00
    began = min((s[relogio.T0] for s in action), default=lo)
    nobody = (plant is None and rk.redone is None and for_decision(ev)[0] in (KILLS, TIME)
              and not any(began <= p["t"] < ev.t_start and p["apoio"] >= PLANT_MIN_SUPPORT for p in clocks.plants))

    def clock_of(left: float) -> str:
        if left_at_plant is None or left >= left_at_plant:
            sure = nobody or left_at_plant is not None and left <= 0
            return relogio.text(max(0.0, left)) if left >= (-PLANTING_S if sure else max(last_read, -AGREE_S)) else DOUBT
        gone = left_at_plant - left
        return after_plant(gone) if gone <= PLANT_MAX_S else DOUBT

    def timed(hits) -> tuple[float, float] | None:
        found = []
        for tile, t, ok in hits:
            end = clocks.end(tile, t, plant_t)
            if end is not None and end - t <= relogio.ACTION_S + 1.0:
                found.append((end - t, t, ok))
        return _agreed(found)

    def put(who: str, kind: str, got: tuple[float, float] | None, t: float | None, fe=None, opponent: str = "") -> None:
        if got is not None and left_at_plant is not None and 0 < left_at_plant - got[0] <= SAME_TIME_S:
            # no mesmo quadro que o plant: o relógio parou no dele, e a linha sai antes (CAG 6/28 Lair round 5: a kill do Atom
            # entrou 0,25 s antes do vermelho, os dois em 0:44, e saía "0:43", depois do plant)
            got = left_at_plant, got[1]
        if got is None or clock_of(got[0]) == DOUBT:
            rows.append((None, Moment(who, kind, DOUBT, t, opponent=opponent), None))
        else:
            rows.append((got[0], Moment(who, kind, clock_of(got[0]), got[1], opponent=opponent),
                         fe if fe is not None and fe.count == 1 else None))

    for w in NAMES:
        # as kills: as do feed e, faltando uma na conta, a linha fraca que virou o primeiro duelo (``RoundKills.order_only``)
        mine = [e for e in rk.events if e.kind == "kill" and e.who == w]
        if sum(e.count for e in mine) < rk.kills.get(w, 0):
            mine += [e for e in rk.order_only if e.kind == "kill" and e.who == w][:1]
        for e in mine:
            for k, hits in enumerate(_hits(e, clocks, over)):
                put(w, KILL, timed(hits), _seen_at(hits, e.t if e.tiles else None), e,
                    _named(names and names.kill, e, k))
        if w not in rk.died:
            continue
        # a morte: a linha dela (a que mais telas viram) ou, sem ela, os ícones da barra de cima apagando
        deaths = [e for e in rk.events + rk.order_only if e.kind == "morte" and e.who == w]
        tries = [(_hits(e, clocks, over)[0], e) for e in sorted(deaths, key=lambda e: (e.order_only, -e.tiles, e.t))]
        tries.append(([(tile, t, over is None or t <= over + HIDDEN_S) for tile, t in rk.icon_times.get(w, {}).items()], None))
        got, fe = next(((x, e) for x, e in ((timed(hits), e) for hits, e in tries) if x is not None), (None, None))
        known = [e.t for e in deaths] + [t for who, t in rk.icon_deaths if who == w]
        put(w, DEATH, got, known[0] if known else None, fe, _named(names and names.death, w, deaths))
    if plant is not None:
        who, clock, left, t = plant
        rows.append((left, Moment(who, PLANT, clock, t), None))
    # na ordem em que aconteceram: pelo relógio e, onde ele falta, pela hora do vídeo (a reta do round é a mediana das outras)
    ends = sorted(left + m.t for left, m, _ in rows if left is not None and m.t is not None)
    ref = ends[len(ends) // 2] if ends else 0.0

    def when(row) -> tuple:
        left, m, _ = row
        if left is None and m.t is None:
            return 1, 0.0, 0
        return 0, -left if left is not None else m.t - ref, m.kind == PLANT

    rows.sort(key=when)
    out = [m for _, m, _ in _by_place(rows)]
    once = iter(oponente.once([m.opponent for m in out if m.kind == KILL]))
    return [m._replace(opponent=next(once)) if m.kind == KILL else m for m in out]


def _by_place(rows: list[tuple]) -> list[tuple]:
    """[(o que o relógio marcaria, o campo, o evento do feed)] na ordem do feed: com o mesmo relógio, ou quase (``ORDER_S``: cada
    linha é vista num quadro de meio em meio segundo e tira a hora das telas dela), a linha de cima é a primeira, como no primeiro
    duelo (SSG 8/30 Chalet round 5: a kill do Kason e a do GMZ, as duas em 1:53). A que estava com a hora de depois fica com a de
    antes, e a outra com a dela: quem está em cima não entrou depois."""
    for _ in range(len(rows) ** 2):
        for i, ((p, a, x), (q, b, y)) in enumerate(zip(rows, rows[1:])):
            if x is None or y is None or x is y or not _came_first(y, x):
                continue
            if a.clock == b.clock:
                rows[i:i + 2] = rows[i + 1], rows[i]
            elif p - q <= ORDER_S:
                rows[i:i + 2] = (p, b._replace(clock=a.clock, t=a.t), y), (q, a._replace(clock=b.clock, t=b.t), x)
            else:
                continue
            break
        else:
            break
    return rows


def reread_clocks(maps, kills: dict | None) -> int:
    """A hora do lance que ficou sem ela, pela linha dele no feed relido (``releitura.Row``): a morte que só a conta do time eliminado
    deu (a linha dela entrou no lugar de outra, e o rastreio seguiu as duas como uma só). Só com a linha certa: os dois nomes lidos
    (na morte, basta o morto), uma só para o lance, e o relógio ainda na tela, ou o plant com a hora. O lance volta para o lugar dele
    na ordem do relógio. Devolve quantos ganharam a hora."""
    kills = kills or {}
    if not kills.get("relogio"):
        return 0
    clocks, lines, done = _Clocks(kills), kills.get("linhas") or [], 0
    for match in maps:
        for ev in match.rounds:
            rk = getattr(ev, "kills", None)
            if rk is None or not rk.reread or not rk.moments or rk.abandoned is not None or rk.redone is not None:
                continue
            for m in [m for m in rk.moments if m.kind in VERBS and m.clock == DOUBT]:
                got = _reread_time(clocks, lines, ev, rk, m)
                if got is None:
                    continue
                left, new = got
                rest = [x for x in rk.moments if x is not m]
                plant = next((x for x in rest if x.kind == PLANT), None)
                at = next((i for i, x in enumerate(rest) if (was := _left(x, plant)) is not None and was < left), len(rest))
                rk.moments, done = [*rest[:at], new, *rest[at:]], done + 1
    return done


def _left(m: Moment, plant: Moment | None) -> float | None:
    """O que o relógio marcava no lance, em segundos (depois do plant, o que ele marcaria); None no "?"."""
    text, after = m.clock, 0.0
    if text.startswith("plant +"):
        if plant is None or plant.clock == DOUBT:
            return None
        text, after = plant.clock, _seconds(text[len("plant +"):])
    return None if text == DOUBT else _seconds(text) - after


def _seconds(text: str) -> float:
    minutes, seconds = text.split(":")
    return 60.0 * int(minutes) + int(seconds)


def _reread_time(clocks: _Clocks, lines: list, ev, rk, m: Moment) -> tuple[float, Moment] | None:
    """(o que o relógio marcaria, o lance com a hora) pela linha relida dele; None sem a certeza."""
    kill = m.kind == KILL
    mine = [x for x in rk.reread if x.seen and (x.sure and x.killer == m.who if kill else x.dead and x.victim == m.who)]
    told = [x.t for x in rk.moments if x is not m and (x.who, x.kind) == (m.who, m.kind) and x.t is not None]
    if len(mine) != rk.kills_of(m.who) if kill else len(mine) != 1:
        return None
    mine = [x for x in mine if not any(abs(x.t - t) <= REREAD_S for t in told) and (m.t is None or abs(x.t - m.t) <= REREAD_S)]
    if len(mine) != 1:
        return None
    plant = next((x for x in rk.moments if x.kind == PLANT), None)
    if plant is not None and plant.clock == DOUBT:
        return None
    plant_t = None if plant is None else plant.t
    found = []
    for tile, line, part in mine[0].lines:
        t = mine[0].t if part else lines[line]["t"]
        end = clocks.end(tile, t, plant_t)
        if end is not None and end - t <= relogio.ACTION_S + 1.0:
            found.append((end - t, t, True))
    got = _agreed(found)
    if got is None:
        return None
    left, t = got
    if plant is not None and left < _seconds(plant.clock):
        gone = _seconds(plant.clock) - left
        return (left, m._replace(clock=after_plant(gone), t=t)) if gone <= PLANT_MAX_S else None
    # (sem plant, o relógio tem de ter sido lido perto dali: bem depois da última leitura, a tela já podia estar sem ele)
    if left < 0 or not any(s[relogio.T0] <= t <= s[relogio.T1] + relogio.SLACK_S for s in clocks.spans):
        return None
    return left, m._replace(clock=relogio.text(left), t=t)


def _stopped(rec: dict, action: list, end: float) -> bool:
    """O relógio da ação sumiu no vermelho ``rec``, em todas as telas, e não voltou até o round acabar (``end``), com o round
    durando mais que o tempo entre duas leituras: foi um plant de verdade, mesmo com o apoio um pouco abaixo do mínimo (os
    quadros em que a tela piscou não contam)."""
    t = rec["t"]
    last = [s[relogio.T1] for s in action if s[relogio.N] > 1]
    return (rec["apoio"] >= SOFT_SUPPORT and end - t >= 2 * relogio.STEADY_S and len({s[relogio.TILE] for s in action}) > 1
            and bool(last) and max(last) <= t + AGREE_S and max(last) >= t - AGREE_S and min(last) >= t - relogio.LAG_MAX_S)


def _plant(clocks: _Clocks, ev, rk, action: list, lo: float, hi: float) -> tuple[str, str, float | None, float | None] | None:
    """O plant do round (nosso ou deles): (quem, o que o relógio marcava, o mesmo em segundos, a hora no vídeo); None se não
    houve. ``action``: os trechos do relógio na ação do round. O retângulo vermelho no lugar do tempo (``objective.timer_box``)
    também aparece solto, sem plant: só é ele se nenhuma tela leu o relógio depois e o ícone do placar não diz que ninguém
    plantou. O plant que houve e nenhuma tela mostrou sai "?", a não ser que o relógio tenha sido lido até o fim do round."""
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
        if not lo <= t < hi or not (known or ours(rec) or rec["apoio"] >= PLANT_MIN_SUPPORT
                                    or rk.redone is None and not ev.placeholder and _stopped(rec, action, ev.t_start)):
            continue
        # (a ação lida só bem depois do vermelho, com mais de um minuto no relógio: ele é de antes dela, do round anterior sem o
        # banner ou da partida que não valeu. WC 14/9 Border round 7: o vermelho 1 min 15 s antes do 1º lance saía o plant, em 0:46)
        if any(s[relogio.T0] > t + LAG_MAX_S and s[relogio.TOP] > relogio.PREP_MAX_S and s[relogio.N] > 1 for s in action):
            continue
        # (o relógio que já tinha acabado bem antes não é o deste plant: a dronagem de uma partida que não começou, por exemplo)
        still = [s for s in action if s[relogio.END] >= t - PLANTING_S]
        near = [s for s in still if s[relogio.T0] <= t + LAG_MAX_S]
        shown = [s for s in near if str(s[relogio.TILE]) in rec["telas"]] or near
        if not shown:
            if action:                       # o relógio deste round só começou depois: é o plant de um round anterior
                continue
            return who, DOUBT, None, t
        # a tela mais adiantada foi a 1ª com o retângulo, até meio segundo depois do plant, e o relógio lido por último foi
        # antes dele: o meio dos dois
        left = min(s[relogio.END] for s in shown) - t
        # (a última leitura de bem depois do fim do round não é dele: é a contagem da escolha de operador do seguinte, que por
        # acaso caiu na mesma reta. FearX 3/11 Clubhouse round 3: 0:08 lido 21 s depois do banner, e o plant de 0:33 saía "?")
        last = {id(s): s[relogio.END] - s[relogio.T1] for s in still if s[relogio.T1] <= hi + LAG_MAX_S}
        if left < -PLANTING_S or any(last.get(id(s), left) < left - CLOCK_BACK_S and s[relogio.N] > 1 for s in still):
            continue
        # essa tela não diz se o relógio parou no vermelho: outra tem que ter parado nele. O relógio firme só é lido a cada STEADY_S:
        # no plant que se sabe que houve, com o vermelho visto como só o de verdade é, a última leitura pode ser a de antes de uma
        # perdida (vs JJ 9/12 Bank round 1: 4 telas não diziam nada, a 5ª foi lida 6 s antes do vermelho, e o plant de 0:35 saía "?")
        stopped = 2 * relogio.STEADY_S if known and rec["apoio"] >= PLANT_MIN_SUPPORT else LAG_MAX_S
        if len(last) < len(still) and not any(
                id(s) in last and s[relogio.N] > 1 and s[relogio.T1] >= t - stopped for s in still):
            continue
        left = (left + max(left, min([left + 1 / FPS] + [last[id(s)] for s in shown if id(s) in last]))) / 2
        return who, relogio.text(max(0.0, left)) if left <= relogio.ACTION_S else DOUBT, left, t
    if not known:
        return None
    # O plant que acabou o round (o ataque ganhou) com o relógio ainda andando no quadro de antes do banner: ele foi feito entre os
    # dois, e a hora dele é a última lida. Não há vermelho para ver. Tryout 5/5 Border round 8: 6,2 s no relógio meio segundo antes
    # do banner, com o Atom ainda plantando. Na desativação não: ela leva uns segundos, sem relógio. E a tela atrasada mostra o
    # relógio andando depois do plant: só vale uma das mais adiantadas
    won = getattr(ev, "result", None) == WIN
    # (com o vermelho de verdade visto antes, na ação do round, o plant foi ali, e o relógio lido até o banner é uma reta errada)
    seen = any(lo <= rec["t"] < hi and rec["apoio"] >= PLANT_MIN_SUPPORT for rec in clocks.plants)
    attack = won if mine else side is not None and won == (side == ATK)
    if kind != DEFUSE and attack and not seen and rk.redone is None and not ev.placeholder:
        read = sorted((s for s in action if s[relogio.N] > 1), key=lambda s: s[relogio.END])
        for s in read:
            left = s[relogio.END] - s[relogio.T1]
            if (abs(ev.t_start - s[relogio.T1]) <= AGREE_S and s[relogio.END] - read[0][relogio.END] <= AGREE_S
                    and 0 <= left <= relogio.ACTION_S):
                return who, relogio.text(left), left, s[relogio.T1]
        # (com a reta firme o relógio só é lido a cada ``STEADY_S``: a última leitura pode ficar até isso antes do banner, e o
        # plant está entre as duas: vale o meio)
        near = max((s for s in read if s[relogio.END] - read[0][relogio.END] <= AGREE_S), key=lambda s: s[relogio.T1], default=None)
        if near is not None and 0 <= ev.t_start - near[relogio.T1] <= relogio.STEADY_S:
            t = (near[relogio.T1] + ev.t_start) / 2
            left = near[relogio.END] - t
            if 0 <= left <= relogio.ACTION_S:
                return who, relogio.text(left), left, t
    return who, DOUBT, None, None
