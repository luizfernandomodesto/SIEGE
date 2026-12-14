"""Causa de cada round, pelo ícone da linha do tempo do placar (TAB).

A célula de cada round jogado tem um ícone branco: mira = o round acabou nas
kills, sem plant; losango = o desativador foi plantado no round; ampulheta = o
tempo acabou. Junto com o nosso lado no round ("ATK"/"DEF", pelos rótulos ao
lado das fileiras) e o resultado, isso diz o que o nosso time fez com o objetivo:

    DEF + W + objetivo = desativamos a bomba            ATK + W + objetivo = plantamos e ganhamos
    ATK + L + objetivo = plantamos e eles desativaram   DEF + L + objetivo = eles plantaram (nada nosso)
    kills ou tempo = ninguém plantou

O losango aparece sempre que houve plant, mesmo quando o round acaba em
eliminação depois dele (confirmado pelo analista): no JJ 12/11, Labs round 1,
eles plantaram e mataram os 5 (banner "YOUR TEAM HAS BEEN ELIMINATED", ícone
losango); no Liquid 11/3, Lair round 5, plantamos e matamos o último defensor
(banner "ENEMIES ELIMINATED", 5 kills nossas, ícone losango). Por isso o losango
de um round ganho no ataque não garante que a bomba explodiu, e a mira garante
que ninguém plantou.

Round perdido com a mira: os 5 do nosso time morreram (``wiped_out``). Ganho com
a mira não diz quantas kills fizemos (o adversário pode ter matado um dos dele).
"""

from __future__ import annotations

from .banner import LOSS, WIN

KILLS, OBJECTIVE, TIME = "kills", "objetivo", "tempo"
ATK, DEF = "ATK", "DEF"
# Letra gravada em cada leitura do placar (scoreboard.CAUSE_*) -> causa.
FROM_LETTER = {"K": KILLS, "O": OBJECTIVE, "T": TIME}

OUR_PLANT, OUR_DEFUSE, NOTHING_OURS = "plant nosso", "desativação nossa", "nada nosso"


def our_objective(result: str | None, cause: str | None, side: str | None) -> str | None:
    """O que o nosso time fez com o objetivo no round: "plant nosso", "desativação
    nossa", "nada nosso" ou None (não dá para saber só pelo placar)."""
    if cause in (KILLS, TIME):
        return NOTHING_OURS                # sem o losango, ninguém plantou (nem desativou)
    if cause != OBJECTIVE or result not in (WIN, LOSS) or side not in (ATK, DEF):
        return None                        # causa não lida; ou sem o lado não dá para saber de quem
    if side == ATK:
        return OUR_PLANT                   # ganhamos depois do plant (W) ou eles desativaram (L): o plant foi nosso
    return OUR_DEFUSE if result == WIN else NOTHING_OURS


def wiped_out(result: str | None, cause: str | None) -> bool | None:
    """Os 5 do nosso time morreram no round? True no round perdido com a mira (eliminados);
    False no perdido com a ampulheta (alguém estava vivo quando o tempo acabou); None quando o
    placar não diz (round ganho, causa não lida, ou perdido com o losango: depois do plant eles
    ganham explodindo a bomba, desativando, ou matando os 5)."""
    if result != LOSS or cause not in (KILLS, TIME):
        return None
    return cause == KILLS


def for_decision(ev) -> tuple[str | None, str | None]:
    """(causa, lado) do round que valem para DECIDIR as mortes e o Objetivo: o que
    ``rounds.apply_causes`` pôs em ``ev.cause`` e ``ev.side``, menos o que saiu de um voto
    fraco (``ev.cause_weak``: só placares com as células todas do mesmo resultado, em que a
    grade não é conferida e o ícone sai errado em 3 a 5% das leituras; ``ev.side_weak``: um
    placar só). O que é mostrado no resultado.txt continua sendo ``ev.cause`` e ``ev.side``."""
    cause = None if getattr(ev, "cause_weak", False) else getattr(ev, "cause", None)
    side = None if getattr(ev, "side_weak", False) else getattr(ev, "side", None)
    return cause, side


def other_side(side: str | None) -> str | None:
    return {ATK: DEF, DEF: ATK}.get(side)


def describe(result: str | None, cause: str | None, side: str | None) -> str:
    """Uma frase curta para o resultado.txt: "objetivo: plantamos e eles desativaram"."""
    if cause is None:
        return "não lida"
    if cause == KILLS:
        return "kills (ninguém plantou)"
    if cause == TIME:
        return "tempo (ninguém plantou)"
    ours = our_objective(result, cause, side)
    if ours is None:
        return "objetivo"
    if ours == OUR_DEFUSE:
        return "objetivo: desativamos a bomba"
    if ours == OUR_PLANT:
        return "objetivo: plantamos e " + ("ganhamos o round" if result == WIN else "eles desativaram")
    return "objetivo: eles plantaram e ganharam o round"
