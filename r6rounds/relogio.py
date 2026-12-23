"""O relógio do round em cada tela: que horas ele marcava quando uma kill nossa ou uma morte nossa aconteceu.

Pedido do analista (23/12): "pegar o timing que o relógio do round estava quando uma kill foi pega por parte do nosso time ou
quando alguém do nosso time morreu".

O relógio (entre os dois números do placar) anda junto com o vídeo: numa tela, numa fase, ele é ``fim - t``, com ``fim`` = o
segundo do vídeo em que chegaria a 0:00. Por isso não é preciso lê-lo no quadro da kill: poucas leituras espalhadas dão a reta, e
a leitura errada, que não cai nela, fica de fora. Cada tela da grade chega com o seu atraso: a reta de uma não serve para
outra (``lag``).

As leituras viram trechos (``Span``), gravados em ``kills.relogio`` do leituras.json.gz: ``[tela, t0, t1, n, fim, maior]`` = a
tela, a 1ª e a última hora lida (s do vídeo), quantas leituras concordam, o ``fim`` e o maior valor lido no trecho (s). O
trecho acaba quando o relógio pula: outra fase, round refeito, a transmissão que travou ou atrasou.
"""

from __future__ import annotations

import math

TILE, T0, T1, N, END, TOP = range(6)    # os campos de um trecho

ACTION_S = 180.0                        # a fase de ação começa em 3:00
PREP_MAX_S = 60.0                       # a escolha e a dronagem têm menos de um minuto: acima disso é a ação
SLACK_S = 6.0                           # quanto antes da 1ª leitura do trecho, ou depois da última, a reta ainda vale
LAG_MAX_S = 10.0                        # o atraso entre duas telas nunca passa disso


def text(seconds: float) -> str:
    """O que o jogo mostra com ``seconds`` no relógio, no formato do analista ("2:34"; os centésimos finais viram "0:09")."""
    whole = max(0, math.floor(seconds + 1e-6))
    return f"{whole // 60}:{whole % 60:02d}"


def span_at(spans: list[list], tile: int, t: float, slack: float = SLACK_S) -> list | None:
    """O trecho da tela ``tile`` que vale na hora ``t`` do vídeo; None se nenhum chega a ``slack`` s dela, ou se nela o relógio
    dele já teria acabado."""
    best = None
    for span in spans:
        if span[TILE] != tile:
            continue
        away = max(span[T0] - t, t - span[T1], 0.0)
        left = span[END] - t
        if away > slack or left < 0 or left > ACTION_S + 1.0:
            continue
        if best is None or (away, -span[N]) < best[0]:
            best = (away, -span[N]), span
    return None if best is None else best[1]


def at(spans: list[list], tile: int, t: float, slack: float = SLACK_S) -> float | None:
    """Quantos segundos o relógio da tela ``tile`` marcava na hora ``t`` do vídeo (``text`` escreve); None sem relógio nela."""
    span = span_at(spans, tile, t, slack)
    return None if span is None else span[END] - t


def is_action(spans: list[list], span: list) -> bool | None:
    """O trecho é da fase de ação (True), da escolha ou da dronagem (False), ou não dá para saber (None: só há relógio abaixo de um
    minuto, em todas as telas)."""
    if span[TOP] > PREP_MAX_S:
        return True
    near = [s for s in spans if s[TOP] > PREP_MAX_S]
    # a mesma fase noutra tela (ou nesta, antes de um pulo da transmissão): o mesmo fim, a menos do atraso, e uma emendando na outra
    if any(abs(s[END] - span[END]) <= LAG_MAX_S and s[T0] - LAG_MAX_S <= span[T0] <= s[T1] + ACTION_S / 3 for s in near):
        return True
    # a dronagem: acaba onde a ação começa
    if any(abs(s[END] - ACTION_S - span[END]) <= LAG_MAX_S for s in near):
        return False
    return None


def action_at(spans: list[list], tile: int, t: float, slack: float = SLACK_S) -> bool | None:
    """Se na hora ``t`` a tela ``tile`` está na fase de ação (``is_action``); None sem relógio nela."""
    span = span_at(spans, tile, t, slack)
    return None if span is None else is_action(spans, span)


def lag(spans: list[list], tile: int, other: int, t: float) -> float | None:
    """Quanto o relógio da tela ``tile`` está à frente do da ``other`` perto da hora ``t`` (o que somar ao da ``other`` para ter o
    da ``tile``), pela fase mais perto em que as duas foram lidas; None se nenhuma foi."""
    best = None
    for a in spans:
        if a[TILE] != tile:
            continue
        for b in spans:
            if b[TILE] != other or abs(a[END] - b[END]) > LAG_MAX_S or min(a[T1], b[T1]) < max(a[T0], b[T0]) - SLACK_S:
                continue
            away = max(max(a[T0], b[T0]) - t, t - min(a[T1], b[T1]), 0.0)
            if best is None or away < best[0]:
                best = away, a[END] - b[END]
    return None if best is None else best[1]


def from_others(spans: list[list], tile: int, t: float, slack: float = SLACK_S) -> tuple[float, float] | None:
    """O relógio da tela ``tile`` na hora ``t`` pelo das outras: (segundos, a distância entre a que diz mais e a que diz menos).

    Vale a mediana das telas com relógio nessa hora, cada uma corrigida pelo atraso até a ``tile`` (``lag``), se ele foi medido em
    alguma fase; sem nenhuma medida, as horas delas como estão. None se nenhuma tem relógio."""
    fixed, plain = [], []
    for other in {s[TILE] for s in spans} - {tile}:
        value = at(spans, other, t, slack)
        if value is None:
            continue
        plain.append(value)
        shift = lag(spans, tile, other, t)
        if shift is not None:
            fixed.append(value + shift)
    got = sorted(fixed or plain)
    if not got:
        return None
    return (got[(len(got) - 1) // 2] + got[len(got) // 2]) / 2, got[-1] - got[0]
