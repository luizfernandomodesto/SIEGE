"""Junta as leituras de todas as telas em rounds, separa mapas e confere pelo placar."""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace

import numpy as np

from .banner import LOSS, WIN, Reading, hue_distance
from .cause import FROM_LETTER as CAUSE_LETTERS, other_side

UNKNOWN = "?"

# Um banner dura alguns segundos e as telas não são sincronizadas (atraso de
# alguns segundos entre elas); leituras mais próximas que isso são o mesmo round.
SAME_BANNER_GAP = 10.0
# Dois grupos com o mesmo número de round tão próximos são o mesmo banner.
SAME_ROUND_GAP = 30.0
# Banner confirmado por tantas telas vale mais que um placar lido uma vez só.
STRONG_BANNER_TILES = 3
# Quantos rounds sem banner, no fim de uma partida, o placar pode acrescentar.
MAX_ROUNDS_FROM_SCORE = 3
# Um "round 1" a menos de 1 minuto do round anterior não é partida nova nem
# remake (sair e recriar a partida leva minutos): é leitura fora de sequência.
OUTLIER_GAP_S = 60.0
# O mesmo número de round de novo, tanto tempo depois: o primeiro era o round
# falso da saída dos jogadores, e a partida foi recriada com o placar.
REPLAYED_ROUND_GAP_S = 90.0
# Para cada round, quantas das leituras da linha do tempo MAIS ANTIGAS que o
# cobrem são usadas (depois de um remake a ordem antiga pode vir embaralhada).
TIMELINE_EARLIEST = 3
# Remake e partida nova exigem que os jogadores voltem ao lobby. Se o lobby não
# apareceu entre dois rounds, um número fora da sequência é leitura errada. A
# única exceção: partida nova depois de tanto tempo sem banner nenhum (troca de
# mapa leva ~9 min; dois rounds seguidos, no máximo ~5 min).
NEW_MAP_GAP_S = 420.0
# Número de round que volta para trás tão perto do anterior não precisa de lobby
# para ser explicado (é tela atrasada / leitura errada): nem procura.
LOBBY_MIN_GAP_S = 20.0
# Ao vivo, entre dois banners de rounds diferentes passa bem mais que isso (tela
# entre rounds, escolha de operador, preparação, ação). Banners de números
# diferentes mais próximos são de replay/highlight (ou leitura errada).
LIVE_ROUND_MIN_GAP_S = 60.0
# Quantos banners adiantados seguidos podem ser de um vídeo assistido no meio da partida (``drop_ahead_of_the_count``)
AHEAD_MAX = 2
# De um banner ao do round seguinte passam no máximo uns 5 minutos e meio (escolha, preparação, ação e o defuser); com um
# round não lido no meio, são dois rounds inteiros
NEXT_ROUND_S = 330.0
# O tempo mais curto de um banner de round ao seguinte (em 4.813 pares das lives guardadas, 4 vieram em menos)
FAST_ROUND_S = 110.0
# Banner com a tela de lobby à vista (em outra POV) a menos disso: os jogadores
# ainda estão no lobby, então nenhum round ao vivo está terminando ali (sair do
# lobby, carregar, escolher operador e a preparação levam bem mais de 1 min). É
# replay/highlight que alguém está assistindo.
LOBBY_WITH_BANNER_S = 8.0
# Lobby à vista e, menos disso depois, um banner: nenhum round ao vivo termina tão
# rápido (carregar, banir, escolher operador, 45 s de preparação e a ação). Nas lives
# gravadas (259 vezes que o lobby apareceu), o primeiro banner de verdade veio no
# mínimo 3 min depois. O "WON ROUND 5" do 5F 6/8 veio 65 s depois: um vídeo que
# alguém assistia entre o Kafe e a Lair, que já tinha acabado no round 12. Um jogo
# começado depois do lobby está no round 1 (e depois 2, 3...: o remake às vezes refaz
# rounds às pressas) ou, recriado com o placar, segue a partida de antes: esses ficam.
LOBBY_TO_ROUND_MIN_S = 120.0
# O placar com o round já contado aparece ~1 s depois do banner, e o banner pode ser lido até ~4 s atrasado: placar lido
# até estes segundos antes da hora do banner é o do próprio banner, e não prova que o round acabou antes dele (OL 9/1
# Chalet round 7, SSG 8/30 Chalet round 3, 5F 8/21 Kafe round 6: lido 1 s antes).
SCORE_WITH_BANNER_S = 5.0
# O banner de um round aparece no máximo tanto tempo antes da tela "ROUND N+1"
# (que fica na tela uns segundos depois do banner).
BANNER_BEFORE_INTRO_S = 60.0
# Partida recriada, provada sem contar as telas do banner (``_recreated_opening``): depois do lobby, a tela de abertura do
# mesmo round ("ROUND N", com o placar de antes dele) em tantas telas ou mais. Vídeo ou highlight assistido fica na tela de
# um jogador só, e a abertura de um jogo de verdade aparece em todas (5 telas na SSG 17/8 Kafe round 5).
RECREATED_TILES = 2


def lobby_between(lobbies: list[float] | None, a: float, b: float) -> bool:
    """O lobby apareceu entre os segundos ``a`` e ``b``? Sem informação de lobby
    (``None``: busca desligada), aceita como antes."""
    if lobbies is None:
        return True
    return any(a <= t <= b for t in lobbies)


def _clock(t: float) -> str:
    t = int(max(0, t))
    return f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def _lobby_note(lobbies: list[float] | None, a: float, b: float) -> str:
    seen = [t for t in (lobbies or []) if a <= t <= b]
    return f" (lobby no vídeo em {_clock(seen[0])})" if seen else ""


# "ATTACKERS WON ROUND 10" / "DEFENDERS WON ROUND 8": o banner do espectador (vídeo
# de campeonato, replay, live de outro time assistida na tela). No jogo de quem
# está jogando o banner é "WON/LOST ROUND N", do ponto de vista do time; esse diz
# o lado que ganhou, e não se o nosso time ganhou. Nas 59 lives conferidas com
# as leituras gravadas ele nunca era o jogo ao vivo (sempre numa tela só).
_SPECTATOR_SIDE_RE = re.compile(r"ATT?ACK|DEFEND|ATACANT|DEFENS")


def spectator_banner(reading: Reading) -> bool:
    """Banner com o lado na frente ("ATTACKERS WON ROUND 10"): visão de espectador."""
    head = re.split(r"WON|LOST|W0N|L0ST", (reading.team_text or "") + " " + (reading.main_text or "").upper())[0]
    return bool(_SPECTATOR_SIDE_RE.search(re.sub(r"[^A-Z]", "", head.upper())))


def drop_spectator_banners(detections: list[Detection]) -> tuple[list[Detection], list["RoundEvent"]]:
    """Tira os banners de espectador; devolve (os que ficam, os ignorados agrupados por banner)."""
    spectator = [d for d in detections if spectator_banner(d.reading)]
    if not spectator:
        return detections, []
    ignored = group_detections(spectator)
    for ev in ignored:
        ev.notes.insert(0, f"ignorado: \"{ev.readings[0].reading.main_text}\" é o banner de quem assiste "
                           "(vídeo de campeonato, replay, outra live na tela), não o do nosso jogo: "
                           "diz o lado que ganhou, não se o nosso time ganhou")
    ids = {id(d) for d in spectator}
    return [d for d in detections if id(d) not in ids], ignored


def drop_unlive(events: list["RoundEvent"]) -> tuple[list["RoundEvent"], list["RoundEvent"]]:
    """Tira banners que não são do jogo ao vivo: replay/highlight assistido na tela.

    Dois banners de rounds diferentes com menos de LIVE_ROUND_MIN_GAP_S entre
    eles não podem ser os dois ao vivo. Os que apareceram numa tela só saem
    (o replay costuma estar na tela de um jogador só); se todos foram vistos
    numa tela só, saem todos. Só vale em vídeo com grade: com uma POV só, todo
    banner aparece numa tela só e isso não diz nada. Devolve (que ficam, ignorados).
    """
    events = sorted(events, key=lambda e: e.t_start)
    if not _grid_video(events):
        return events, []
    burst = set()
    for a, b in zip(events, events[1:]):
        if (a.round_no is not None and b.round_no is not None and a.round_no != b.round_no
                and b.t_start - a.t_end < LIVE_ROUND_MIN_GAP_S):
            burst.update((id(a), id(b)))
    kept, ignored = [], []
    for ev in events:
        if id(ev) in burst and ev.tiles_total <= 1:
            ev.notes.insert(0, "ignorado: banner visto numa tela só, colado em banner de outro round "
                               "(replay/highlight na tela, não é o jogo ao vivo)")
            ignored.append(ev)
        else:
            kept.append(ev)
    return kept, ignored


def _grid_video(events: list["RoundEvent"]) -> bool:
    """Vídeo com grade (a maioria dos banners vista em 2 telas ou mais). Com uma
    POV só, todo banner aparece numa tela só e isso não diz nada."""
    seen_on = sorted(e.tiles_total for e in events if e.tiles_total > 0)
    return bool(seen_on) and seen_on[len(seen_on) // 2] >= 2


def _tiles_reading_number(ev: "RoundEvent") -> int:
    return len({d.tile for d in ev.readings if d.reading.round_no == ev.round_no})


def drop_after_the_end(events: list["RoundEvent"], max_rounds: int,
                       ignored: list["RoundEvent"], lobbies: list[float] | None = None) -> list["RoundEvent"]:
    """"WON ROUND 13" logo depois do round 12 de uma partida de 12: um jogador
    ficou na partida depois do fim (os outros já tinham saído) e o jogo seguiu
    sem ninguém (SSG 7/31, Labs). Não é round nem partida nova.

    "WON ROUND 12" de novo logo depois do round 12, sem lobby no meio: o vídeo da
    partida (ou do último round) assistido depois do fim (OL 9/7: 63 s depois do
    fim do Labs, em 3 telas). Um mapa novo não chega ao round 12 em minutos, e
    o round 12 não se repete sem remake (sem lobby, não houve remake)."""
    events = sorted(events, key=lambda e: e.t_start)
    kept: list[RoundEvent] = []
    for i, ev in enumerate(events):
        prev = next((e for e in reversed(kept) if e.round_no is not None), None)
        following = next((e for e in events[i + 1:] if e.round_no is not None), None)
        if (ev.round_no == max_rounds + 1 and ev.result != UNKNOWN and prev is not None
                and prev.round_no == max_rounds and ev.t_start - prev.t_end < NEW_MAP_GAP_S
                and not (following is not None and following.round_no == 2)):
            ev.notes.insert(0, f"ignorado: round {ev.round_no} depois do fim da partida ({max_rounds} rounds): "
                               "alguém ficou na partida depois do fim, não é round nem mapa novo")
            ignored.append(ev)
            continue
        if (ev.round_no == max_rounds and ev.result != UNKNOWN and prev is not None
                and prev.round_no == max_rounds and ev.t_start - prev.t_end < NEW_MAP_GAP_S
                and lobbies is not None and not lobby_between(lobbies, prev.t_end, ev.t_start)
                and not (following is not None and following.round_no in (2, 3)
                         and following.t_start - ev.t_end < NEW_MAP_GAP_S)):
            ev.notes.insert(0, f"ignorado: round {ev.round_no} de novo, {ev.t_start - prev.t_end:.0f} s depois do fim "
                               f"da partida e sem lobby no meio: o vídeo da partida assistido depois, não é "
                               "round nem mapa novo")
            ignored.append(ev)
            continue
        kept.append(ev)
    return kept


def drop_outnumbered(events: list["RoundEvent"], lobbies: list[float] | None,
                     ignored: list["RoundEvent"]) -> list["RoundEvent"]:
    """Banner visto numa tela só, fora da sequência, desmentido pelo seguinte.

    Ex.: CAG 7/5: depois do Fortress, um jogador assistia a um highlight de Labs
    ("ATTACKERS WON ROUND 2", numa tela); minutos depois o Labs de verdade
    começou com "LOST ROUND 1" em 3 telas, sem lobby no meio. O número voltar
    para trás sem lobby é impossível ao vivo: vale o banner visto em várias
    telas (e que a sequência confirma), e o de uma tela só sai.
    """
    events = sorted(events, key=lambda e: e.t_start)
    if lobbies is None or not _grid_video(events):
        return events
    numbered = [e for e in events if e.round_no is not None]
    drop = set()
    for k, ev in enumerate(numbered):
        if ev.tiles_total > 1 or k + 2 >= len(numbered):
            continue
        prev = numbered[k - 1] if k > 0 else None
        nxt, after = numbered[k + 1], numbered[k + 2]
        if (prev is not None and ev.round_no == prev.round_no + 1) or ev.round_no == 1:
            continue                      # continua a sequência: é round
        if (nxt.round_no < ev.round_no and _tiles_reading_number(nxt) >= 2
                and after.round_no == nxt.round_no + 1
                and not lobby_between(lobbies, ev.t_end, nxt.t_start)):
            ev.notes.insert(0, f"ignorado: visto numa tela só e desmentido pelo banner seguinte (round "
                               f"{nxt.round_no} em {nxt.tiles_total} telas, sem lobby no meio): "
                               "replay/highlight na tela, não é o jogo ao vivo")
            ev.not_live = True
            drop.add(id(ev))
            ignored.append(ev)
    return [e for e in events if id(e) not in drop]


def drop_ahead_of_the_count(events: list["RoundEvent"], lobbies: list[float] | None,
                            ignored: list["RoundEvent"], max_rounds: int = 12) -> list["RoundEvent"]:
    """Banner adiantado que a contagem desmente: depois do round 4 vem um "LOST ROUND 12", e a partida segue nos rounds 5, 6...
    sem lobby no meio. Ao vivo o 12 não vem antes do 5: era outra coisa na tela (a própria live aberta no navegador e voltada
    para o mapa anterior, um replay). As telas do vídeo assistido também formam uma grade, então contar em quantas telas o
    banner apareceu (``drop_unlive``, ``drop_outnumbered``) não ajuda.

    TL 11/1 Chalet: 27 s depois do round 4, quem gravava abriu a live no YouTube e voltou ao fim do Clubhouse, com o "LOST
    ROUND 12" em 5 telas. Ele ficava com o lugar do round 12 de verdade, meia hora depois, e o kill feed desse round não era
    lido (a janela dele acabava antes de começar).

    Sai o banner (até ``AHEAD_MAX`` seguidos) com número maior que o do round seguinte quando o próximo banner é o do round
    seguinte e: a contagem continua dele (o que vem depois é o outro); ou entre os dois vizinhos só cabe um round
    (``NEXT_ROUND_S``); ou ele veio a menos de ``LIVE_ROUND_MIN_GAP_S`` de um dos dois, onde não cabe round nenhum.

    O assistido também pode ser o vizinho, e o adiantado o round de verdade: fica como está quando dava tempo de jogar até o
    adiantado (``FAST_ROUND_S`` por round) e a partida demorou mais que um round (1, 6, 7 e a partida recriada no 2, com o lobby
    não visto), quando a contagem continua do adiantado (4, 7, 5, 6, 8), quando o ``prev`` já voltava a contagem (3, 1, 4, 2, 5,
    com o 1 e o 2 de um replay da partida) e, sem um terceiro banner que confirme a contagem, quando um único banner sem leitura
    explica a ordem (4, 6, e o replay do 5)."""
    events = sorted(events, key=lambda e: e.t_start)
    if lobbies is None:
        return events
    numbered = [e for e in events if e.round_no is not None and e.result != UNKNOWN]   # (sem W/L pode ser a abertura do round)
    drop = set()
    for k, prev in enumerate(numbered):
        due = prev.round_no + 1
        j = k + 1
        while j < len(numbered) and numbered[j].round_no > due:
            j += 1
        ahead, rest = numbered[k + 1:j], numbered[j:]
        if id(prev) in drop or not 0 < len(ahead) <= AHEAD_MAX or not rest or rest[0].round_no != due:
            continue
        if ahead[-1].round_no > max_rounds:     # (esse número não existe: é o de verdade mal lido, 3 como 13)
            continue
        if lobby_between(lobbies, prev.t_end, rest[0].t_start) or (not lobbies and rest[0].t_start - ahead[-1].t_end > NEW_MAP_GAP_S):
            continue
        fits = any(e.t_start - prev.t_end >= (e.round_no - prev.round_no) * FAST_ROUND_S for e in ahead)
        if fits and rest[0].t_start - prev.t_end > NEXT_ROUND_S:
            continue
        before = next((e for e in reversed(numbered[:k]) if id(e) not in drop), None)
        if (before is not None and before.round_no >= prev.round_no and prev.t_start - before.t_end < NEW_MAP_GAP_S
                and not lobby_between(lobbies, before.t_end, prev.t_start)):
            continue
        then = [e.round_no for e in rest[1:3]]
        if then[:1] == [due + 1]:
            goes_on = not (then[1:] == [ahead[-1].round_no + 1] and then[1] != due + 2)
        else:                       # (o banner de depois não foi lido, ou o jogo foi recriado)
            if then[:1] == [ahead[-1].round_no + 1] or ahead[0].round_no == due + 1:
                continue
            goes_on = rest[0].t_start - prev.t_end <= NEXT_ROUND_S
        too_close = (ahead[-1].t_start - prev.t_end < LIVE_ROUND_MIN_GAP_S
                     or rest[0].t_start - ahead[0].t_end < LIVE_ROUND_MIN_GAP_S)
        if not goes_on and not too_close:
            continue
        for ev in ahead:
            ev.notes.insert(0, f"ignorado: o round {ev.round_no} não vem entre o {prev.round_no} e o {due}, e a partida seguiu do "
                               f"{due} (sem lobby no meio): era outra coisa na tela (a live aberta no navegador, um replay), "
                               "não o jogo ao vivo")
            drop.add(id(ev))
            ignored.append(ev)
    return [e for e in events if id(e) not in drop]


def _live_scores(scores: list["ScoreObs"], events: list["RoundEvent"], watched: list["RoundEvent"]) -> list["ScoreObs"]:
    """Os placares sem os do vídeo assistido (drop_ahead_of_the_count): entre os dois rounds do jogo em que ele apareceu, o
    placar ao vivo tem tantos rounds quanto o número do último banner; o que tem outra conta é do vídeo."""
    numbered = [e for e in events if e.round_no is not None and e.result != UNKNOWN]
    spans = {}
    for ev in watched:
        prev = [e for e in numbered if e.t_start < ev.t_start][-1]
        after = next(e for e in numbered if e.t_start > ev.t_start)
        spans[id(prev)] = (prev.t_end + SCORE_WITH_BANNER_S, after.t_start - SCORE_WITH_BANNER_S, prev.round_no)
    return [o for o in scores if not any(a < o.t < b and o.us + o.them != played for a, b, played in spans.values())]


def ended_rounds(match) -> list["RoundEvent"]:
    """Os rounds descartados que acabaram no vídeo (o do remake, o falso da saída): o seguinte começou depois deles. O banner de
    um replay ou de um vídeo assistido não acaba round nenhum. Ele cortava o começo do round seguinte: com ele 36 a 54 s depois
    do banner de verdade (5 lives), a janela do kill feed começava com a ação já andando."""
    return [ev for ev in getattr(match, "discarded", []) if not ev.placeholder and not getattr(ev, "not_live", False)]


def drop_ghost_maps(maps: list["MatchMap"], events_seen: list["RoundEvent"],
                    ignored: list["RoundEvent"]) -> list["MatchMap"]:
    """Mapa "fantasma": só 1 ou 2 banners, cada um visto numa tela só, e nenhum
    placar com o nome do mapa, num vídeo com grade. Não é partida: é live/highlight
    que alguém abriu na tela (Zakkilla 7/15: live da Twitch com "WON ROUND 6") ou
    o round depois do fim de quem ficou sozinho na partida."""
    if len(maps) < 2 or not _grid_video(events_seen):
        return maps
    out = []
    for match in maps:
        real = [e for e in match.rounds if not e.placeholder]
        if real and len(real) <= 2 and all(e.tiles_total <= 1 for e in real) and not match.name:
            for ev in real:
                ev.notes = [n for n in ev.notes if not n.startswith("número do round inferido")]
                ev.notes.insert(0, "ignorado: mapa com só esse banner, visto numa tela só e sem placar "
                                   "(live/highlight aberto na tela de alguém, não é partida)")
                ignored.append(ev)
            continue
        out.append(match)
    return out


def lobby_banner_checks(detections: list["Detection"], lobbies: list[float] | None
                        ) -> list[tuple[float, float]]:
    """Onde conferir se o lobby ainda estava na tela junto com o banner: em volta
    do primeiro banner depois de cada lobby encontrado, se ele não é do round 1.

    Depois do lobby a partida (nova ou recriada) começa; um "WON ROUND 5" logo
    em seguida pode ser highlight que alguém assiste ainda no lobby (5F 6/8,
    Lair). Só o jogo recriado com o placar começa num round adiantado, e aí o
    lobby já saiu da tela quando o banner aparece.
    """
    if not lobbies:
        return []
    live, _ = drop_unlive(group_detections(list(detections)))
    events = [e for e in live if e.round_no is not None]
    out: list[tuple[float, float]] = []
    for t in sorted(lobbies):
        ev = next((e for e in events if e.t_start > t), None)
        if ev is not None and ev.round_no > 1:
            window = (ev.t_start - LOBBY_WITH_BANNER_S, ev.t_end + LOBBY_WITH_BANNER_S)
            if window not in out:
                out.append(window)
    return out


def drop_seen_in_lobby(events: list["RoundEvent"], in_lobby: list[float] | None,
                       ignored: list["RoundEvent"]) -> list["RoundEvent"]:
    """Tira os banners vistos com o lobby na tela ao mesmo tempo (``in_lobby``:
    segundos em que o lobby apareceu junto com um banner). Vão para ``ignored``."""
    if not in_lobby:
        return events
    kept = []
    for ev in events:
        seen = [t for t in in_lobby if ev.t_start - LOBBY_WITH_BANNER_S <= t <= ev.t_end + LOBBY_WITH_BANNER_S]
        if seen:
            ev.notes.insert(0, f"ignorado: o lobby estava na tela ao mesmo tempo (em {_clock(seen[0])}): "
                               "replay/highlight assistido no lobby, não é o jogo ao vivo")
            ignored.append(ev)
        else:
            kept.append(ev)
    return kept


def drop_right_after_lobby(events: list["RoundEvent"], lobbies: list[float] | None,
                           ignored: list["RoundEvent"], max_rounds: int = 12) -> list["RoundEvent"]:
    """Tira os banners que vêm logo depois de o lobby aparecer (menos de
    ``LOBBY_TO_ROUND_MIN_S``) com um número que nenhum jogo começado ali teria: fica
    o round 1 e os que vêm depois dele (2, 3...), e a continuação da partida que estava em
    andamento (recriada com o placar, o jogo novo segue a numeração: até o round
    seguinte ao último banner de antes do lobby, se ela não tinha acabado). O resto
    vai para ``ignored``."""
    if not lobbies:
        return events
    kept: list["RoundEvent"] = []
    for ev in events:
        seen = [t for t in lobbies if 0 <= ev.t_start - t < LOBBY_TO_ROUND_MIN_S]
        if not seen or ev.round_no in (None, 1):
            kept.append(ev)
            continue
        since = min(seen)
        before = [k.round_no for k in kept if k.t_start < since and k.round_no is not None]
        resumes = bool(before) and before[-1] < max_rounds and ev.round_no <= before[-1] + 1
        chain = any(k.round_no is not None and k.round_no < ev.round_no and k.t_start >= since for k in kept)
        if resumes or chain:
            kept.append(ev)
            continue
        last = max(seen)
        why = (f"a partida de antes acabou no round {before[-1]}" if before and before[-1] >= max_rounds
               else "não continua a partida de antes")
        ev.notes.insert(0, f"ignorado: o lobby estava na tela {ev.t_start - last:.0f} s antes (em "
                           f"{_clock(last)}); um jogo começado ali estaria no round 1, não no "
                           f"{ev.round_no}, e {why}: vídeo ou highlight assistido entre as partidas")
        ignored.append(ev)
    return kept


def lobby_suspects(detections: list["Detection"], scores: list["ScoreObs"] | None = None
                   ) -> list[tuple[float, float]]:
    """Trechos onde o lobby decide o que aconteceu: entre dois rounds em que o
    número volta para trás ou se repete (partida nova, remake ou leitura errada),
    e entre duas telas iguais de "ROUND N" (o round N recomeçou: remake)."""
    live, _ = drop_unlive(group_detections(list(detections)))
    events = [e for e in live if e.round_no is not None]
    out = []
    for prev, ev in zip(events, events[1:]):
        if ev.round_no <= prev.round_no and ev.t_start - prev.t_end >= LOBBY_MIN_GAP_S:
            out.append((prev.t_end + 2.0, ev.t_start - 5.0))
    for first, second in _repeated_intros(scores or []):
        out.append((first[-1].t + 2.0, second[0].t - 2.0))
    return sorted(out)


def _intro_screens(scores: list["ScoreObs"]) -> list[list["ScoreObs"]]:
    """Leituras da tela entre rounds agrupadas por aparição (telas e quadros vizinhos)."""
    intros = sorted((o for o in scores if o.kind == "intro"), key=lambda o: o.t)
    screens: list[list[ScoreObs]] = []
    for obs in intros:
        if screens and obs.t - screens[-1][-1].t <= SAME_ROUND_GAP:
            screens[-1].append(obs)
        else:
            screens.append([obs])
    return screens


def _screen_score(screen: list["ScoreObs"]) -> tuple[int, int]:
    return Counter((o.us, o.them) for o in screen).most_common(1)[0][0]


def _repeated_intros(scores: list["ScoreObs"]) -> list[tuple[list["ScoreObs"], list["ScoreObs"]]]:
    """Duas aparições seguidas da MESMA tela "ROUND N", bem separadas: o round N
    começou, a partida foi recriada e o round N recomeçou. O placar recriado pode
    vir diferente (o adversário recriou trocado: 1-2 em vez de 2-1)."""
    screens = _intro_screens(scores)
    out = []
    for a, b in zip(screens, screens[1:]):
        if sum(_screen_score(a)) == sum(_screen_score(b)) and b[0].t - a[-1].t >= REPLAYED_ROUND_GAP_S:
            out.append((a, b))
    return out


@dataclass
class Detection:
    t: float
    reading: Reading
    thumb: np.ndarray | None = None  # recorte pequeno do banner, para o relatório
    tile: int = 0                    # em qual tela da grade


@dataclass
class ScoreObs:
    """Uma leitura do placar entre rounds."""

    t: float
    us: int
    them: int
    map_name: str | None = None
    tile: int = 0
    # "placar": placar logo depois do round (aparece até depois de um round falso)
    # "intro": tela antes do round seguinte ("ROUND N" + placar + BAN PHASE / ROLE SWAP)
    kind: str = "placar"
    # Linha do tempo do placar (resultado de cada round já jogado, em ordem), se lida.
    timeline: tuple[str, ...] | None = None
    # Causa de cada round pelo ícone da célula (uma letra por round: K, O, T ou ?) e o
    # W/L de cada célula nessa leitura (scoreboard.timeline_grid); nosso lado na 1ª
    # metade ("ATK"/"DEF"). Informação a mais: não entra em nenhuma decisão de W/L.
    causes: str | None = None
    cause_results: str | None = None
    side: str | None = None


@dataclass
class RoundEvent:
    t_start: float
    t_end: float
    round_no: int | None
    result: str  # W, L ou ?
    how: str
    confidence: float
    hue: float | None = None
    readings: list[Detection] = field(default_factory=list)
    thumb: np.ndarray | None = None
    notes: list[str] = field(default_factory=list)
    map_no: int = 0
    placeholder: bool = False      # round cujo banner não foi encontrado
    before_recording: bool = False  # round anterior ao começo da gravação
    # Round que seria anterior à gravação, mas a tela "ROUND N+1" depois dele, vista bem depois
    # do começo do vídeo, mostrou que ele terminou no vídeo (``_ended_in_the_vod``): o segundo
    # dessa tela. ``match_entries`` olha de novo quando a passada dos kills diz quando o jogador
    # entrou na partida. None = qualquer outro round.
    vod_proof: float | None = None
    tiles_agree: int = 0           # quantas telas leram esse resultado
    tiles_total: int = 0           # quantas telas leram o banner
    score_after: tuple[int, int] | None = None
    score_checked: bool = False    # o placar confirmou o resultado
    # Kills e mortes do nosso time pelo kill feed (killfeed.RoundKills), lidos depois
    # da montagem dos rounds; None = não lidos (sem 1080p, round sem banner...).
    kills: object = None
    # A bomb do round como na coluna Bomb da planilha do analista ("(Chalet) Bar"), lida na tela
    # (bombsite.py); "?" = não achada, ou em dúvida; "" = a live não foi lida para isso (ou o round não está no vídeo).
    bomb: str = ""
    # O personagem de cada jogador nosso ({"Atom": "MIR", ...}; personagens.py), nos dois lados; "?" = visto, mas
    # em dúvida; quem não foi lido fica de fora.
    picks: dict = field(default_factory=dict)
    # Quem saiu com um personagem que não é o do cartão da escolha dele: {"Atom": ("JAG", "MIR")}, o do cartão e o da barra
    # de cima, que ficou (``personagens.by_owner``). Só para a conferência avisar.
    picks_over: dict = field(default_factory=dict)
    # Na defesa, quem acabou num card com o nome ilegível (``personagens.by_owner``): pode ser um operador novo.
    picks_unread: frozenset = frozenset()
    # Como o round acabou, pelo ícone da linha do tempo do placar: "kills", "objetivo",
    # "tempo" ou None (não lido), com (placares que leram isso, placares que leram
    # algum ícone); e o nosso lado no round ("ATK"/"DEF"/None). Ver cause.py.
    cause: str | None = None
    cause_votes: tuple[int, int] = (0, 0)
    side: str | None = None
    # A causa e o lado acima são o que se MOSTRA. Para DECIDIR mortes e Objetivo
    # (``cause.for_decision``) não valem com o voto fraco: ``cause_weak`` = só a leram
    # placares com as células todas do mesmo resultado (grade não conferida pelo W/L);
    # ``side_weak`` = menos de ``SIDE_MIN_VOTES`` placares leram esse lado.
    cause_weak: bool = False
    side_weak: bool = False
    # Round de resultado fixado pelo analista para a live (``video.ROUND_FIXES``): a letra que o
    # vídeo mostrou; ``result`` passa a ser a que vale. None = round normal (quase todos).
    fixed_from: str | None = None
    # (0.17.49) O round acabou antes de o tempo poder acabar e sem plant visto (``killfeed.EARLY_END_S``): foi eliminação
    early_end: bool = False
    # Round descartado que refez, no jogo recriado, o último round de antes do remake (``_merge_half_remake``): o número
    # dele na partida. As kills dele valem se o original acabou sem duelo (``killfeed._from_redone``). None = os outros.
    redone: int | None = None
    # ... e o placar prova que ele foi jogado de novo, e não refeito às pressas para recriar o placar (``_reopened``): do
    # original nada conta (kills, mortes, primeiro duelo, Objetivo, bomb, personagens e link são os do refeito)
    replayed: bool = False
    # Banner ignorado que não é do jogo ao vivo (replay, vídeo assistido, campeonato): nenhum round acabou ali (``ended_rounds``)
    not_live: bool = False

    @property
    def main_text(self) -> str:
        best = max(self.readings, key=lambda d: d.reading.confidence, default=None)
        return best.reading.main_text if best else ""

    @property
    def team_text(self) -> str:
        return _most_common([d.reading.team_text for d in self.readings if d.reading.team_text])

    @property
    def reason_text(self) -> str:
        return _most_common([d.reading.reason_text for d in self.readings if d.reading.reason_text])


def _most_common(texts: list[str]) -> str:
    """Texto mais lido; no empate, o lido primeiro (sempre o mesmo, execução após execução)."""
    return Counter(texts).most_common(1)[0][0] if texts else ""


@dataclass
class MatchMap:
    number: int
    rounds: list[RoundEvent]
    name: str | None = None
    remake: bool = False                       # a partida foi recriada no meio
    discarded: list[RoundEvent] = field(default_factory=list)   # rounds que não contam
    # Rounds N cuja tela de abertura ("ROUND N" + placar) apareceu: prova que o
    # round N-1 terminou de verdade e a partida seguiu.
    intro_rounds: set[int] = field(default_factory=set)
    # Último momento em que a tela do round N apareceu (N -> segundo do vídeo).
    intro_times: dict[int, float] = field(default_factory=dict)
    # Telas de lobby vistas antes dos rounds deste mapa: (segundo, imagem), para o relatório.
    lobby_shots: list = field(default_factory=list)
    # Leituras do placar deste mapa (na numeração do jogo, antes de juntar remakes).
    scores: list = field(default_factory=list)
    # Os segundos do vídeo em que o lobby apareceu e as telas de revelação dos bans lidas
    # (``reveal.Reveal``, postas por ``bans.decide_all``). São as do vídeo inteiro. Servem ao link do
    # começo de cada round (``inicio_round``), sem peso no W/L; o lobby entre dois rounds deste mapa
    # também diz aos bans que a sala foi recriada ali (``bans._new_games``).
    lobbies: list = field(default_factory=list)
    reveals: list = field(default_factory=list)
    # Também do vídeo inteiro e só para o link (``inicio_round.set_seen``): os trechos do relógio do round em cada tela
    # (``relogio``; [] nas leituras de antes da 0.17.53) e (segundo, tela) de cada leitura do lobby com os dois times
    # (``lobbynomes``; [] nas de antes da 0.17.56).
    clocks: list = field(default_factory=list, repr=False)
    rooms: list = field(default_factory=list, repr=False)
    # ... e quando a grade entrou no vídeo (None se não se sabe; 0.17.67)
    grid_from: float | None = field(default=None, repr=False)
    # Operadores banidos (bans.MapBans), lidos depois da montagem dos rounds; None se não foram procurados.
    bans: object = None
    # Escolhas de operador examinadas atrás dos bans: uma linha por escolha (bans/leitura.txt)
    # e fotos (nome do arquivo, imagem) para ver o que o programa viu.
    ban_log: list = field(default_factory=list)
    ban_shots: list = field(default_factory=list)

    @property
    def wins(self) -> int:
        return sum(ev.result == WIN for ev in self.rounds)

    @property
    def losses(self) -> int:
        return sum(ev.result == LOSS for ev in self.rounds)

    @property
    def unknown(self) -> int:
        return sum(ev.result == UNKNOWN for ev in self.rounds)

    @property
    def letters(self) -> str:
        return "".join(ev.result for ev in self.rounds)


def circular_mean(hues: list[float]) -> float | None:
    if not hues:
        return None
    s = sum(math.sin(math.radians(h)) for h in hues)
    c = sum(math.cos(math.radians(h)) for h in hues)
    return math.degrees(math.atan2(s, c)) % 360


# --------------------------------------------------------------------------
# Banner: cor como último recurso, voto entre telas
# --------------------------------------------------------------------------

def apply_color_fallback(detections: list[Detection]) -> None:
    """Último recurso para leituras sem WON/LOST nem motivo legíveis.

    O brilho atrás de "WON/LOST ROUND" tem a cor de quem venceu. Cada jogador
    pode customizar as cores, então a referência é calculada por tela, com as
    leituras daquela mesma tela que foram decididas pelo texto. Só decide quando
    as duas cores são conhecidas e bem diferentes.
    """
    by_tile: dict[int, list[Detection]] = defaultdict(list)
    for det in detections:
        by_tile[det.tile].append(det)
    for dets in by_tile.values():
        by_text = [d.reading for d in dets if d.reading.how.startswith("texto") and d.reading.glow_hue is not None]
        ours = circular_mean([r.glow_hue for r in by_text if r.result == WIN])
        theirs = circular_mean([r.glow_hue for r in by_text if r.result == LOSS])
        if ours is None or theirs is None or hue_distance(ours, theirs) < 40:
            continue
        for det in dets:
            r = det.reading
            if r.result is not None or r.glow_hue is None:
                continue
            dw, dl = hue_distance(r.glow_hue, ours), hue_distance(r.glow_hue, theirs)
            if dw <= 25 and dl - dw >= 30:
                r.result = WIN
            elif dl <= 25 and dw - dl >= 30:
                r.result = LOSS
            else:
                continue
            r.how = "cor do brilho"
            r.confidence = round(r.confidence * 0.6, 3)


def _summarize(group: list[Detection]) -> RoundEvent:
    numbers: dict[int, float] = defaultdict(float)
    for det in group:
        if det.reading.round_no is not None:
            numbers[det.reading.round_no] += 0.2 + det.reading.confidence
    round_no = max(numbers, key=numbers.get) if numbers else None

    # Cada tela vota uma vez (a tela com mais quadros não pesa mais).
    tile_votes: dict[int, tuple[str, float, str]] = {}
    by_tile: dict[int, list[Detection]] = defaultdict(list)
    for det in group:
        by_tile[det.tile].append(det)
    for tile, dets in by_tile.items():
        votes: dict[str, float] = defaultdict(float)
        hows: dict[str, list[str]] = defaultdict(list)
        for det in dets:
            if det.reading.result:
                votes[det.reading.result] += 0.2 + det.reading.confidence
                hows[det.reading.result].append(det.reading.how)
        if votes:
            best = max(votes, key=votes.get)
            tile_votes[tile] = (best, votes[best] / sum(votes.values()), max(set(hows[best]), key=hows[best].count))

    notes = []
    totals: dict[str, float] = defaultdict(float)
    for res, share, _ in tile_votes.values():
        totals[res] += share
    if totals:
        result = max(totals, key=totals.get)
        agree = [v for v in tile_votes.values() if v[0] == result]
        hows = [v[2] for v in agree]
        how = max(set(hows), key=hows.count)
        confidence = totals[result] / sum(totals.values())
        if len(totals) > 1:
            n_w = sum(v[0] == WIN for v in tile_votes.values())
            n_l = sum(v[0] == LOSS for v in tile_votes.values())
            notes.append(f"telas divergem ({n_w} W x {n_l} L)")
        if how == "cor do brilho":
            notes.append("WON/LOST ilegível; decidido pela cor do banner")
    else:
        result, confidence, how, agree = UNKNOWN, 0.0, "", []

    hue = circular_mean([d.reading.glow_hue for d in group if d.reading.glow_hue is not None])
    best = max(group, key=lambda d: (d.reading.result == result, d.reading.confidence))
    return RoundEvent(
        t_start=group[0].t,
        t_end=group[-1].t,
        round_no=round_no,
        result=result,
        how=how,
        confidence=round(confidence * max(d.reading.confidence for d in group), 3),
        hue=hue,
        readings=list(group),
        thumb=best.thumb,
        notes=notes,
        tiles_agree=len(agree),
        tiles_total=len(by_tile),
    )


def group_detections(detections: list[Detection]) -> list[RoundEvent]:
    detections = sorted(detections, key=lambda d: d.t)
    groups: list[list[Detection]] = []
    for det in detections:
        if groups and det.t - groups[-1][-1].t <= SAME_BANNER_GAP:
            groups[-1].append(det)
        else:
            groups.append([det])
    events = [_summarize(g) for g in groups]

    merged: list[RoundEvent] = []
    for ev in events:
        prev = merged[-1] if merged else None
        if (
            prev is not None
            and ev.t_start - prev.t_end <= SAME_ROUND_GAP
            and (ev.round_no is None or prev.round_no is None or ev.round_no == prev.round_no)
        ):
            merged[-1] = _summarize(prev.readings + ev.readings)
        else:
            merged.append(ev)
    return merged


# --------------------------------------------------------------------------
# Sequência de rounds e mapas
# --------------------------------------------------------------------------

def split_maps(events: list[RoundEvent], max_rounds: int = 12,
               lobbies: list[float] | None = None) -> list[list[RoundEvent]]:
    """Separa os rounds em mapas (o número do round volta para 1) e preenche lacunas.

    ``max_rounds``: uma partida nunca passa disso (scrim de 12 rounds). Número
    maior que isso é leitura errada; a sequência passar disso é partida nova.
    ``lobbies``: segundos do vídeo em que o lobby apareceu. Com essa informação,
    número que volta para trás sem lobby no meio é leitura errada, não partida nova.
    """
    events = sorted(events, key=lambda e: e.t_start)
    kept = []
    for ev in events:
        if ev.round_no is not None and ev.round_no > max_rounds:
            if ev.result == UNKNOWN:
                continue   # "ROUND 13" sem WON/LOST numa partida de 12: não é banner de resultado
            ev.notes.append(f"número lido como {ev.round_no} (acima de {max_rounds})")
            ev.round_no = None
        kept.append(ev)
    events = kept
    maps: list[list[RoundEvent]] = []
    current: list[RoundEvent] = []
    prev_no = 0

    def next_known(i: int) -> int | None:
        for ev in events[i + 1:]:
            if ev.round_no is not None:
                return ev.round_no
        return None

    # Último número corrigido sem lobby: (número lido, round dado). Os seguintes
    # da mesma sequência mantêm a distância entre os números lidos.
    relabeled: tuple[int, int] | None = None
    for i, ev in enumerate(events):
        expected = prev_no + 1
        n = ev.round_no
        last_relabel, relabeled = relabeled, None
        if n is None and expected > max_rounds:
            maps.append(current)
            current, prev_no, expected = [], 0, 1
        if (n is None and current and next_known(i) == expected
                and ev.t_start - current[-1].t_end < LIVE_ROUND_MIN_GAP_S):
            # Sem número, a menos de 1 minuto do round anterior (um round não cabe aí: só a preparação dura isso),
            # e o round que falta vem depois, com o número lido: não é um round (Packer 6/1, Consulate round 6: um
            # texto lido 42 s depois do round 5 ficava com o lugar do banner de verdade, 3 minutos depois).
            continue
        if n is None:
            ev.round_no = expected
            ev.notes.append("número do round inferido pela sequência")
        elif n > expected + 3 and current and next_known(i) == expected + 1:
            ev.notes.append(f"número lido como {n}, corrigido para {expected}")
            ev.round_no = expected
        elif (n < expected and current and next_known(i) == expected
              and ev.t_start - current[-1].t_end <= OUTLIER_GAP_S):
            # Leitura fora da sequência logo depois do round anterior (tela
            # atrasada, número mal lido) e a sequência segue normal depois: ignora.
            continue
        elif n < expected:
            following = next_known(i)
            if current and following == expected + 1:
                ev.notes.append(f"número lido como {n}, corrigido para {expected}")
                ev.round_no = expected
            elif not current:
                pass
            elif lobbies is not None:
                gap = ev.t_start - current[-1].t_end
                if (lobby_between(lobbies, current[-1].t_end, ev.t_start) or expected > max_rounds
                        or (n <= 2 and (gap >= NEW_MAP_GAP_S
                                        or _new_count_overflows(events[i:], expected, max_rounds, lobbies)))):
                    maps.append(current)     # partida nova (ou remake: decidido depois)
                    current = []
                elif following == expected:
                    # Sem lobby: não houve partida nova nem remake. A sequência
                    # segue normal depois deste: ele não é um round (tela atrasada,
                    # leitura falsa).
                    continue
                else:
                    # A sequência lida segue com a mesma distância: se o jogo pulou um
                    # número (o banner dele não foi lido), pula também (DZ 9/15,
                    # Villa: 2, 3, 5, 6 depois do round 7 = 8, 9, 11, 12; o 10 fica
                    # para o placar).
                    target = expected
                    if last_relabel is not None and 0 < n - last_relabel[0] <= 3:
                        target = min(max(expected, last_relabel[1] + n - last_relabel[0]), max_rounds)
                    ev.notes.append(f"número lido como {n}, corrigido para {target} "
                                    "(sem lobby antes: não foi partida nova nem remake)")
                    ev.round_no = target
                    relabeled = (n, target)
            elif n <= 2:
                maps.append(current)
                current = []
            else:
                ev.notes.append(f"número lido como {n}, corrigido para {expected}")
                ev.round_no = expected
        current.append(ev)
        prev_no = ev.round_no
    if current:
        maps.append(current)

    filled: list[list[RoundEvent]] = []
    for map_no, rounds in enumerate(maps, start=1):
        out: list[RoundEvent] = []
        expected = 1
        # Só o primeiro mapa do vídeo pode ter começado antes da gravação: os
        # seguintes começaram com o vídeo já rodando (e se o lobby apareceu antes
        # do primeiro mapa, o começo dele também está no vídeo).
        first_real = next((e.t_start for e in rounds if e.round_no is not None), None)
        may_predate = map_no == 1 and not (
            lobbies and first_real is not None and any(t < first_real for t in lobbies))
        for ev in rounds:
            while ev.round_no > expected:
                missing = missing_round(map_no, expected, ev.t_start)
                if may_predate and all(e.placeholder for e in out):
                    # Nada antes deste round na partida: a gravação provavelmente
                    # começou com a partida em andamento.
                    missing.notes = ["início da partida não está no vídeo (gravação começou depois?)"]
                    missing.before_recording = True
                out.append(missing)
                expected += 1
            ev.map_no = map_no
            out.append(ev)
            expected = ev.round_no + 1
        filled.append(out)
    return filled


def _new_count_overflows(events: list[RoundEvent], expected: int, max_rounds: int, lobbies: list[float]) -> bool:
    """A contagem que recomeçou no 1º destes banners (3 ou mais seguidos, todos numa metade) não cabe depois dos rounds já
    jogados: "ROUND 1" a "ROUND 6" depois do round 7 daria 13. Então ela não é a sequência lida errada: é outra partida, ou a
    sala recriada que refez rounds da 2ª metade (o "ROUND 1" dela é o round 7 de novo), e quem decide é ``_merge_maps``."""
    run = [events[0]]
    for ev in events[1:]:
        if ev.round_no is not None:
            if not 0 < ev.round_no - run[-1].round_no <= 3 or lobby_between(lobbies, run[-1].t_end, ev.t_start):
                break
            run.append(ev)
    first, last = run[0].round_no, run[-1].round_no
    return len(run) >= 3 and last <= max_rounds // 2 and expected + last - first > max_rounds


def missing_round(map_no: int, round_no: int, before: float) -> RoundEvent:
    return RoundEvent(
        t_start=before, t_end=before, round_no=round_no, result=UNKNOWN, how="",
        confidence=0.0, notes=["banner não encontrado no vídeo"],
        map_no=map_no, placeholder=True,
    )


# --------------------------------------------------------------------------
# Placar
# --------------------------------------------------------------------------

def _assign_scores(maps: list[list[RoundEvent]], scores: list[ScoreObs],
                   lobbies: list[float] | None = None) -> list[list[ScoreObs]]:
    """Cada leitura do placar vai para o mapa (ou parte do mapa) em andamento.

    Depois de um lobby, o que aparece já é da partida seguinte (mapa novo ou
    jogo recriado), mesmo antes do primeiro banner dela: a tela "ROUND 3 / 1 | 1"
    de um jogo recriado não pode corrigir os rounds da partida antiga. Sem o lobby
    no vídeo, quem diz onde a partida seguinte começou é o próprio placar
    (``_counts_again_from``).
    """
    starts = []
    prev_end, played = None, 0
    for rounds in maps:
        real = [e for e in rounds if not e.placeholder]
        start = min(e.t_start for e in real) if real else (rounds[0].t_start if rounds else 0.0)
        if lobbies is not None and prev_end is not None:
            after = [t for t in lobbies if prev_end < t < start]
            if after:
                start = min(after)
            elif real:
                start = _counts_again_from(played, real[0].round_no, prev_end, start, scores)
        starts.append(start)
        if real:
            prev_end, played = max(e.t_end for e in real), len(rounds)
    out: list[list[ScoreObs]] = [[] for _ in maps]
    for obs in scores:
        idx = 0
        for i, start in enumerate(starts):
            if obs.t >= start - 5:
                idx = i
        if out:
            out[idx].append(obs)
    return out


def _counts_again_from(played: int, first_no: int, prev_end: float, start: float, scores: list[ScoreObs]) -> float:
    """O segundo em que o placar da partida seguinte apareceu, sem lobby lido entre ela e a de antes; ``start`` (o primeiro
    banner dela) se não apareceu. O placar de uma partida nunca volta para menos rounds que os já jogados (``played``): a
    leitura com menos, depois da última do jogo de antes, já é da sala nova, que entrou no round ``first_no`` (Shopify 18/12
    Villa: 3-4 até 5492 s, e a sala recriada abriu em 1-0 aos 5640 s, 330 s antes do "WON ROUND 2" dela)."""
    between = [(o.t, o.us + o.them) for o in scores if prev_end + SCORE_WITH_BANNER_S < o.t < start]
    old = max((t for t, n in between if n >= played), default=prev_end)
    return min((t for t, n in between if t > old and 1 <= n < min(first_no, played)), default=start)


def _fmt(score: tuple[int, int]) -> str:
    return f"{score[0]}-{score[1]}"


def apply_timeline(rounds: list[RoundEvent], scores: list[ScoreObs], max_rounds: int = 12,
                   replayed_from: tuple[int, float] | None = None) -> None:
    """Usa a linha do tempo do placar (resultado de cada round, em ordem).

    Para cada round valem as leituras mais antigas que o cobrem (logo depois de
    ele ser jogado). Depois de um remake com o placar recriado a ordem dos rounds
    antigos pode vir errada, então ``replayed_from=(N, t)`` faz as leituras
    feitas a partir de ``t`` valerem só para os rounds N em diante.
    """
    readings = sorted((o for o in scores if o.timeline), key=lambda o: o.t)
    if not readings:
        return
    for idx, ev in enumerate(rounds[:max_rounds]):
        n = idx + 1
        usable = [o for o in readings if len(o.timeline) >= n
                  and not (replayed_from and o.t >= replayed_from[1] and n < replayed_from[0])]
        usable = usable[:TIMELINE_EARLIEST]
        if not usable:
            continue
        votes = Counter(o.timeline[n - 1] for o in usable)
        truth, count = votes.most_common(1)[0]
        if count * 2 <= len(usable):
            continue  # leituras empatadas: não decide
        if ev.result == UNKNOWN:
            ev.result, ev.how = truth, "linha do tempo"
            ev.notes.append("decidido pela linha do tempo do placar")
            ev.score_checked = True
        elif ev.result == truth:
            ev.score_checked = True
        elif ev.tiles_agree >= STRONG_BANNER_TILES and count < 2:
            ev.notes.append(f"linha do tempo indica {truth}, mas {ev.tiles_agree} telas leram {ev.result}: conferir")
        else:
            ev.notes.append(f"banner lido como {ev.result}, mas a linha do tempo do placar indica {truth}: conferir")
            ev.result, ev.how = truth, "linha do tempo"
            ev.score_checked = True


# Placares iguais para o lado DECIDIR (um placar sozinho lê o lado errado em 3 a 4% das
# vezes na grade em 1080p, 10% no placar de depois do round 1; dois iguais, 0,1 a 0,2%).
SIDE_MIN_VOTES = 2

# Placar com até este número de células (o de depois dos rounds 1, 2 e 3): o ícone sai
# trocado muito mais que nos outros, conferida a grade ou não. Nas 15 análises de dezembro
# com ícone, das células em que o round teve decisão firme, 33 de 90 nos placares de 1 a 3
# células tinham outro ícone (32 vezes o losango onde os placares maiores leram a mira; 10
# de 28 nos de grade conferida, 1-1, 2-1...), e nenhuma de 1292 nos de 4 a 12 células.
SMALL_GRID = 3


# Placar de jogo recriado sem o remake visto (``_recreated_from``): quantas células, no mínimo,
# têm que bater com os rounds depois dos rounds refeitos (no Shopify 6/4 Bank, 4 a 8 células
# depois de 3 refeitos; um placar de outro jogo bate por acaso em 2).
RECREATED_MIN_TAIL = 3
# ... de quantos momentos do jogo (placares com números de células diferentes) tem que sair a
# mesma primeira célula que vale (no Shopify 6/4 Bank, 3: os placares de 7, 10 e 11 células). Um
# placar sozinho que bate por acaso (o de outro jogo, uma grade com o espaçamento errado) não
# vota, nem o mesmo placar lido várias vezes.
RECREATED_MIN_BOARDS = 2
# ... e até quantas colunas de deslocamento são conferidas (``_shifted``).
RECREATED_MAX_SHIFT = 3


def _shifted(cells: str, results: list[str | None], lo: int) -> bool:
    """As células conferidas (de ``lo`` em diante) são os próprios rounds, lidos 1 a
    ``RECREATED_MAX_SHIFT`` colunas antes ou depois? Onde o round da comparação não tem
    decisão, a célula não desmente o deslocamento (um "?" esconde a troca de resultado)."""
    n = len(cells)
    for k in range(1, RECREATED_MAX_SHIFT + 1):
        early = [(cells[j], results[j - k]) for j in range(lo + k, n)]
        late = [(cells[j], results[j + k]) for j in range(lo, n - k)]
        for pairs in (early, late):
            decided = [(c, r) for c, r in pairs if r in (WIN, LOSS)]
            if decided and all(c == r for c, r in decided):
                return True
    return False


def _recreated_from(cells: str, results: list[str | None], lo: int, end: int) -> int | None:
    """Placar de um jogo recriado sem o remake ter sido visto: as células ``lo`` a
    ``end - 1`` (até a última que não bate com o round dela) são rounds refeitos às
    pressas e as de ``end`` em diante, os rounds jogados. Devolve ``end`` (a primeira
    célula que vale) quando: os rounds refeitos dão o mesmo placar dos jogados (o placar
    foi recriado; todos decididos), e as células de ``end`` em diante batem todas com os
    rounds (todos decididos: um "?" não confere nada), têm W e L e são pelo menos
    ``RECREATED_MIN_TAIL`` e pelo menos tantas quanto as refeitas; e as células não são os
    próprios rounds deslocados (``_shifted``).

    Um placar deslocado uma coluna só bate com os rounds onde o resultado se repete de um
    round para o outro: as células que batem depois da última errada são todas W ou todas
    L, e ele continua torto (None), como o do JJ 12/11 Labs. Deslocado duas colunas num fim
    de mapa que alterna W e L (rounds LLLWLWLWLW, células LWLLLWLWLW), ou uma coluna com um
    round sem decisão escondendo a troca de resultado, as células de depois da última
    errada batem todas e têm W e L: quem barra é o ``_shifted``, e o placar continua torto.
    O de outro jogo do mesmo mapa pode bater por acaso no fim (um 3-3 LLWWLW contra rounds
    WLWLLW: 2-2 nas 4 primeiras e as 2 últimas iguais); com poucas células assim, continua
    torto, e com mais só vota se um placar de outro momento do jogo der a mesma primeira
    célula (``RECREATED_MIN_BOARDS``, conferido no ``apply_causes``).

    Limite conhecido: os rounds refeitos só aparecem onde o W/L deles difere do dos jogados.
    Refeitos na mesma ordem (WLL -> WLL, ou qualquer 1-0, 2-0, 0-3), o placar não mostra o
    remake; com o fim igual (WLL -> LWL), ``end`` para na última célula diferente e a
    refeita que bate depois dela vota com o ícone do round refeito."""
    prefix = results[lo:end]
    if any(r not in (WIN, LOSS) for r in prefix):
        return None
    if Counter(cells[lo:end]) != Counter(prefix):
        return None
    played = results[end:len(cells)]
    if any(r not in (WIN, LOSS) for r in played):
        return None
    tail = cells[end:]
    if len(tail) < max(RECREATED_MIN_TAIL, len(prefix)) or not {WIN, LOSS} <= set(tail):
        return None
    if _shifted(cells, results, lo):
        return None
    return end


def _grid_checked(obs: ScoreObs) -> bool:
    """A grade dessa leitura foi conferida pelo W/L das células? Só quando há round ganho
    E round perdido: com as células todas iguais (todo placar de depois do round 1, um
    2-0, um 0-3...) qualquer coluna dentro da faixa colorida fecha com o placar, e a grade
    sai com o espaçamento errado sem ser descartada. Medido nas 699 leituras do estudo
    (moldes sem o vídeo testado), até a 0.17.10: ícone errado em 10 de 370 células lidas
    (2,7%) nos placares de células iguais e em 3 de 3309 (0,09%) nos outros; em 720p, 4,9% e
    0,13%. Na 0.17.11 ``scoreboard.timeline_grid`` passou a conferir o espaçamento desses
    placares pelas marcas das colunas (0 de 432 células erradas no estudo, no tamanho da
    grade); o voto deles continua fraco."""
    return WIN in (obs.cause_results or "") and LOSS in (obs.cause_results or "")


# Jogo recriado com os rounds refeitos na MESMA ordem (o W/L das células não denuncia, e o
# ``_recreated_from`` não vê): os rounds refeitos às pressas aparecem no placar com o losango
# (refeitos plantando). Quantos losangos, no mínimo, no começo do placar.
REFILLED_MIN_O = 2
# ... e quem desmente: um placar anterior com a grade conferida (``_grid_checked``) ou placares
# anteriores de pelo menos tantos momentos. No Outlast 6/4 Consulate só o placar 2-0 de 6683,5 s
# (células WW, grade não conferida, e com o lado trocado) leu a mira no round 2, que foi o plant do
# Spiritz: os 11 placares de depois, losango.
REFILLED_MIN_AGAINST = 2


def _refilled(readings: list[ScoreObs], start: dict[int, int | None]) -> dict[int, int]:
    """Placares de um jogo recriado com os rounds refeitos na mesma ordem: o começo do placar
    (desde o round 1, mesmo quando as primeiras células já não valem) é todo losango ou "?"
    (pelo menos ``REFILLED_MIN_O`` losangos) e placares ANTERIORES do mesmo jogo, lidos antes da
    recriação, mostram a mira ou a ampulheta num desses rounds em que ele mostra o losango, com o
    mesmo resultado na célula (um com a grade conferida, ou de ``REFILLED_MIN_AGAINST``
    momentos). Esse começo são os rounds refeitos: o placar só vota do round seguinte em diante.
    Devolve {id do placar: primeira célula que vale}.

    No Weibo 5/6 Border os placares até 7677 s mostram KKKKO nos rounds 1 a 5 e os de 8654 s em
    diante, OOOOO (o round 6 levou 19 minutos: a partida foi recriada em 3-2, sem lobby no
    vídeo); no M80 5/26 Border, o round 1 é mira até 536 s e o placar de 1036 s já mostra O?OK
    (recriada durante o round 4). Os losangos davam desativações nossas nos rounds 2 a 4 do
    Weibo e no 3 do M80, que o analista conferiu no vídeo: não teve nada. No WC 5/22 Clubhouse
    a partida foi recriada duas vezes (2-0 e 2-3): depois da segunda, os placares leem
    "OO??OKKKK", com "?" no meio do enchimento, e votavam losango no round 5 (mira no placar de
    1769 s, antes da recriação); por isso o começo se conta do round 1. O "?" não desmente: no
    Outlast 6/4 Consulate (sem recriação) os placares "OO?OOTK" leram "?" na mira do round 3, e
    o losango dos rounds 1, 2, 4 e 5 é de verdade."""
    out: dict[int, int] = {}
    ordered = sorted(readings, key=lambda o: o.t)
    for i, o in enumerate(ordered):
        s = start[id(o)] or 0
        k = 0
        while k < len(o.causes) and o.causes[k] in "O?":
            k += 1
        if k <= s or o.causes[:k].count("O") < REFILLED_MIN_O:
            continue
        against = [q for q in ordered[:i]
                   if q.t < o.t and any(o.causes[n] == "O" and q.causes[n] in "KT"
                                        and q.cause_results[n] == o.cause_results[n]
                                        and n >= (start[id(q)] or 0) for n in range(s, min(k, len(q.causes))))]
        if any(_grid_checked(q) for q in against) or len({q.t for q in against}) >= REFILLED_MIN_AGAINST:
            out[id(o)] = k
    return out


def apply_causes(rounds: list[RoundEvent], scores: list[ScoreObs], max_rounds: int = 12,
                 replayed_from: tuple[int, float] | None = None) -> None:
    """A causa de cada round (``ev.cause``) e o nosso lado nele (``ev.side``), pelo
    voto de todos os placares do jogo: a célula de um round aparece em todo placar
    lido depois dele. Não muda W/L nem mapa; com os kills lidos, entra na conta das
    mortes e do Objetivo (``killfeed.decide`` e ``objective.decide``).

    A causa e o lado saem sempre que há maioria (é o que se mostra). Para decidir, o voto
    tem que ser firme (``ev.cause_weak`` / ``ev.side_weak``, lidos por
    ``cause.for_decision``): a causa precisa de pelo menos um placar com a grade conferida
    (``_grid_checked``) entre os que votaram nela; o lado, de ``SIDE_MIN_VOTES`` placares.

    Um placar só vota se TODAS as células dele têm o resultado do round delas (uma
    grade lida torta não vota em round nenhum, nem no lado): no JJ 12/11 Labs um
    placar 6-5 saiu deslocado uma coluna (células WLWWLLWLLWW onde os rounds foram
    LWWLLWLLWWW); a célula do round 11 mostrava o ícone do round 10, o losango do
    plant do GMZ, e o W dela batia com o do round 11: sozinho, esse placar dava um
    plant nosso num round que acabou na eliminação. Deslocada uma coluna, a grade
    com W e L erra o resultado de alguma célula (onde o resultado muda de um round
    para o outro), desde que os rounds em volta estejam decididos; o placar de outro
    jogo do mesmo mapa (antes de um remake) também, se os resultados dele não forem
    os mesmos. Deslocada duas colunas num mapa que alterna W e L, passa.
    Depois de um remake com o placar recriado as células dos rounds antigos são de
    rounds refeitos às pressas: como em ``apply_timeline``, ``replayed_from=(N, t)``
    faz as leituras a partir de ``t`` valerem só para os rounds N em diante (e só
    essas células são conferidas); nas de antes de ``t`` conferem-se os rounds até
    o N-1. O remake recriado que passou sem ser visto (sem lobby no vídeo) aparece no
    próprio placar (``_recreated_from``): no Shopify 6/4 Bank, depois de W e WL, os
    placares passaram a mostrar LLWWWWLWWWL onde os rounds foram WLLWWWLWWWL: os
    rounds 1 a 3 refeitos às pressas (LLW, o mesmo 1-2 de WLL) e, do 4 em diante,
    célula a célula os rounds jogados. Nesses placares votam só as células do round 4
    em diante; antes da 0.17.11 as células refeitas que batiam votavam (o round 2
    ganhava o ícone de um round refeito), e na primeira versão da regra acima o placar
    inteiro saía, e com ele a causa e o lado do mapa todo. Um placar sozinho não basta
    para dizer que o jogo foi recriado: a mesma primeira célula, com o mesmo começo refeito
    antes dela (num jogo recriado ele não muda de um placar para o outro), tem que sair de
    placares de ``RECREATED_MIN_BOARDS`` momentos do jogo (números de células diferentes).
    O lado vem dos rótulos de cada metade (a troca é depois do round 6, como no placar)."""
    def first_cell(o: ScoreObs) -> tuple[int | None, str | None]:
        """A primeira célula de ``o`` que vale para os rounds (índice a partir de 0; None se
        o placar está torto e não vota em nada) e, quando ela saiu do ``_recreated_from``, o
        começo refeito que o placar mostra (as células de antes dela; None nos outros placares)."""
        lo, hi = 0, min(len(o.cause_results), len(rounds))
        if replayed_from:
            if o.t >= replayed_from[1]:
                lo = replayed_from[0] - 1
            else:
                hi = min(hi, replayed_from[0] - 1)
        wrong = [k for k in range(lo, hi)
                 if rounds[k].result in (WIN, LOSS) and o.cause_results[k] != rounds[k].result]
        if not wrong:
            return lo, None
        cell = _recreated_from(o.cause_results[:hi], [ev.result for ev in rounds[:hi]], lo, wrong[-1] + 1)
        return cell, o.cause_results[lo:cell] if cell is not None else ""

    found = {id(o): (*first_cell(o), len(o.cause_results)) for o in scores if o.cause_results}
    # jogo recriado: só com placares de momentos diferentes do jogo dando a mesma primeira célula
    # e mostrando o mesmo começo refeito (dois placares com começos diferentes se desmentem)
    moments: dict[tuple[int, str], set[int]] = defaultdict(set)
    for cell, begin, size in found.values():
        if cell is not None and begin is not None:
            moments[cell, begin].add(size)
    start = {key: None if cell is not None and begin is not None
             and len(moments[cell, begin]) < RECREATED_MIN_BOARDS else cell
             for key, (cell, begin, _) in found.items()}
    crooked = {key for key, cell in start.items() if cell is None}
    readings = [o for o in scores if o.causes and o.cause_results and len(o.causes) == len(o.cause_results)
                and id(o) not in crooked]
    for key, cell in _refilled(readings, start).items():
        start[key] = cell
    for idx, ev in enumerate(rounds[:max_rounds]):
        n = idx + 1
        if ev.result not in (WIN, LOSS):
            continue
        voters = [
            o for o in readings
            if len(o.causes) >= n and o.cause_results[n - 1] == ev.result and o.causes[n - 1] in CAUSE_LETTERS
            and n - 1 >= start[id(o)]
            and not (replayed_from and o.t >= replayed_from[1] and n < replayed_from[0])]
        # com algum placar de grade conferida votando no round, só eles votam: o de células
        # todas iguais erra o ícone muito mais (no DZ 7/12 Bank os placares 1-0, 2-0 e 3-0
        # leram losango nos rounds 1 e 2, e o 6-1, conferido, mira)
        voters = [o for o in voters if _grid_checked(o)] or voters
        # e, com algum placar de mais de SMALL_GRID células votando, só eles votam (no JJ 9/12
        # Bank três placares conferidos, 1-1, 1-1 e 1-2, leram losango no round 2 e os quatro
        # de 5 células ou mais, mira: 4 a 3)
        voters = [o for o in voters if len(o.causes) > SMALL_GRID] or voters
        votes = Counter(o.causes[n - 1] for o in voters)
        if not votes:
            continue
        (letter, count), total = votes.most_common(1)[0], sum(votes.values())
        if count * 2 > total:          # empate não decide
            ev.cause, ev.cause_votes = CAUSE_LETTERS[letter], (count, total)
            ev.cause_weak = not any(o.causes[n - 1] == letter and _grid_checked(o)
                                    and len(o.causes) > SMALL_GRID for o in voters)
    sides = Counter(o.side for o in scores if o.side and id(o) not in crooked)
    if not sides:
        return
    side_weak = max(sides.values()) < SIDE_MIN_VOTES    # o lado aparece, mas não decide
    for ev in rounds:
        ev.side_weak = side_weak
    (first_half, count), total = sides.most_common(1)[0], sum(sides.values())
    if count * 2 <= total:
        return
    # a troca de lado é a do placar lido: 6 colunas por metade (``scoreboard._HALF``), seja qual
    # for o máximo de rounds escolhido na janela; da prorrogação (round 13 em diante) os rótulos
    # não dizem nada, e ela fica sem lado
    half = 6
    for idx, ev in enumerate(rounds[:2 * half]):
        ev.side = first_half if idx < half else other_side(first_half)


def _rebase_recreated(rounds: list[RoundEvent], obs: list[ScoreObs], all_scores: list[ScoreObs],
                      replayed_from: tuple[int, float], lobbies: list[float] | None) -> list[ScoreObs]:
    """Remake em que o round N recomeçou com o placar recriado: se o placar
    recriado não é o dos rounds analisados (o adversário recriou errado, ex.:
    1-2 em vez de 2-1), valem os rounds analisados. As leituras do jogo recriado
    passam a contar a partir do placar certo (só a diferença entre elas importa)."""
    n, t_from = replayed_from
    if not lobbies or n < 2:
        return obs
    before = [t for t in lobbies if t <= t_from]
    if not before:
        return obs
    t_lobby = max(before)
    def intro(scores: list[ScoreObs]) -> list[ScoreObs]:
        return [o for o in scores if o.kind == "intro" and o.us + o.them == n - 1]

    # a tela "ROUND N" do jogo recriado (no remake com round falso ela fica fora de ``obs``)
    recreated = [(o.us, o.them) for o in intro(all_scores) if t_lobby < o.t <= t_from + 5]
    if not recreated:
        return obs
    recreated_score = Counter(recreated).most_common(1)[0][0]
    played = rounds[:n - 1]
    # O banner de um round lido errado, que o placar conserta depois, não faz o placar recriado parecer outro: a última
    # abertura do jogo de antes lida em várias telas, mais os banners dos rounds depois dela, também dá o placar analisado.
    for screen in reversed(_intro_screens([o for o in obs if o.t < t_lobby])):
        us, them = _screen_score(screen)
        if us + them < n and _screen_tiles([o for o in screen if (o.us, o.them) == (us, them)]) >= RECREATED_TILES:
            later = [e.result for e in played[us + them:]]
            if (us + later.count(WIN), them + later.count(LOSS)) == recreated_score:
                return obs
            break
    if len(played) == n - 1 and all(e.result in (WIN, LOSS) for e in played):
        analyzed = (sum(e.result == WIN for e in played), sum(e.result == LOSS for e in played))
    else:
        old = [(o.us, o.them) for o in intro(obs) if o.t < t_lobby]
        if not old:
            return obs
        analyzed = Counter(old).most_common(1)[0][0]
    if analyzed == recreated_score:
        return obs
    du, dt = analyzed[0] - recreated_score[0], analyzed[1] - recreated_score[1]
    target = next((e for e in rounds if e.round_no == n), None)
    if target is not None:
        target.notes.append(f"o jogo recriado voltou com o placar {_fmt(recreated_score)}, mas os rounds "
                            f"analisados davam {_fmt(analyzed)}: valem os analisados")
    out = []
    for o in obs:
        if o.t > t_lobby:
            if o.us + du < 0 or o.them + dt < 0:
                continue          # leitura que não cabe nem com o placar certo
            o = replace(o, us=o.us + du, them=o.them + dt)
        out.append(o)
    return out


def _screen_tiles(screen: list[ScoreObs]) -> int:
    """Quantas telas mostram essa leitura. A reanálise numera as telas de outro jeito (1000 em diante,
    ``analyze.RESCAN_TILE_OFFSET``): a mesma tela lida nas duas passadas conta uma vez só."""
    return max(Counter(late for late, _ in {(o.tile >= 1000, o.tile) for o in screen}).values(), default=0)


def _recreated_opening(n: int, a: float, b: float, lobbies: list[float] | None,
                       scores: list[ScoreObs] | None) -> list[ScoreObs]:
    """As leituras da tela de abertura do round ``n`` no jogo recriado: a última de ``a`` a ``b``, com o lobby entre ``a`` e
    ela, com ``n - 1`` rounds no placar, em ``RECREATED_TILES`` telas ou mais. O placar pode ser outro (o adversário
    recriou trocado: 1-2 em vez de 2-1); vale o número de rounds. [] se ela não foi lida, ou sem lobby no vídeo.

    ``b`` é um banner de depois do round: dela até lá passa pelo menos LIVE_ROUND_MIN_GAP_S (75 s ou mais nos 6.243 rounds
    das lives de treino com a abertura lida; o "WON ROUND 5" da saída no SSG 17/8 Kafe veio 26 s depois da abertura)."""
    seen = [t for t in lobbies or [] if a <= t <= b]
    if not seen:
        return []
    after = [o for o in scores or [] if o.kind == "intro" and min(seen) < o.t <= b - LIVE_ROUND_MIN_GAP_S]
    for screen in reversed(_intro_screens(after)):
        score = _screen_score(screen)
        same = [o for o in screen if (o.us, o.them) == score]
        if sum(score) == n - 1 and _screen_tiles(same) >= RECREATED_TILES:
            return same
    return []


def _replayed_opening(fake: RoundEvent, real: RoundEvent, lobbies: list[float] | None,
                      scores: list[ScoreObs] | None) -> list[ScoreObs]:
    """A abertura do jogo recriado (``_recreated_opening``) em que o round de ``fake`` acabou no banner ``real``. [] com outro
    lobby depois dela: esse jogo também foi largado, e o banner não é dele."""
    opening = _recreated_opening(real.round_no, fake.t_end, real.t_start, lobbies, scores)
    return [] if opening and lobby_between(lobbies, opening[-1].t, real.t_start) else opening


def _score_allows(score: tuple[int, int], result: str, a: float, b: float, scores: list[ScoreObs] | None) -> bool:
    """O placar lido de ``a`` a ``b`` deixa o round começado com ``score`` ter acabado com ``result``? Com um round a mais, ele
    tem de ser ``score`` mais esse ponto (UNKNOWN: um ponto, seja de quem for). Placar não lido não desmente nada."""
    read = Counter((o.us, o.them) for o in scores or [] if a <= o.t < b and o.us + o.them == sum(score) + 1)
    if not read:
        return True
    step = _step(score, read.most_common(1)[0][0])
    return step is not None and result in (step, UNKNOWN)


def drop_replayed_rounds(events: list[RoundEvent], lobbies: list[float] | None = None,
                         ignored: list[RoundEvent] | None = None, scores: list[ScoreObs] | None = None
                         ) -> tuple[list[RoundEvent], list[tuple[RoundEvent, RoundEvent]]]:
    """Round falso antes de remake com placar recriado.

    Os jogadores saem (pode aparecer um "WON/LOST ROUND N" falso), recriam a
    partida com o mesmo placar e o round N é jogado de novo. Se o mesmo número
    de round aparece de novo bem depois, com o lobby no meio, o primeiro sai da
    contagem. Sem lobby no meio é só leitura errada do número (fica para
    ``split_maps`` corrigir).
    Num remake todos voltam a jogar: se o round tinha sido visto em várias telas
    e o "jogado de novo" aparece numa tela só, é replay/highlight na tela de um
    jogador, não remake (vai para ``ignored``).
    A não ser que a tela de abertura prove que o round foi jogado de novo, seja em quantas
    telas o banner foi lido (``_replayed_opening``): depois do lobby ela veio de novo, em
    várias telas, com o placar de antes do round (SSG 17/8 Kafe round 5: "WON ROUND 5" falso em
    2 telas aos 904 s, na saída; lobby; a abertura 0-4 em 5 telas aos 1072 s; o round de verdade
    acabou aos 1281 s, com o banner lido numa tela só, e a abertura 1-4 veio em 5 telas 11 s
    depois). O highlight assistido no lobby não tem essa tela. O placar seguinte, lido até o
    próximo banner ou lobby, tem de ser o de antes do round mais o ponto do banner; se ele não
    foi lido (o último round do mapa não tem a tela "ROUND N+1"), a abertura basta: o round que
    ela começou acabou depois dela, e não no banner de antes do lobby.
    Devolve (eventos que ficam, [(falso, o que substituiu)]).
    """
    events = sorted(events, key=lambda e: e.t_start)
    kept: list[RoundEvent] = []
    replaced: list[tuple[RoundEvent, RoundEvent]] = []
    for i, ev in enumerate(events):
        prev = kept[-1] if kept else None
        if (prev is None or ev.round_no is None or ev.round_no != prev.round_no
                or ev.t_start - prev.t_end < REPLAYED_ROUND_GAP_S
                or not lobby_between(lobbies, prev.t_end, ev.t_start)):
            kept.append(ev)
            continue
        opening = _replayed_opening(prev, ev, lobbies, scores)
        until = min([e.t_start for e in events[i + 1:]] + [t for t in lobbies or [] if t > ev.t_end], default=math.inf)
        proven = (bool(opening) and ev.result in (WIN, LOSS)
                  and _score_allows(_screen_score(opening), ev.result, ev.t_start, until, scores))
        if ev.tiles_total <= 1 < prev.tiles_total and not proven:
            ev.notes.insert(0, f"ignorado: round {ev.round_no} de novo, mas numa tela só (antes, em "
                               f"{prev.tiles_total} telas): replay/highlight na tela, não remake")
            if ignored is not None:
                ignored.append(ev)
            continue
        prev.notes.append(f"descartado: round falso da saída dos jogadores para o remake "
                          f"(o round {ev.round_no} foi jogado de novo depois)")
        ev.notes.insert(0, f"REMAKE: partida recriada com o placar; round {ev.round_no} jogado de novo"
                        + _lobby_note(lobbies, prev.t_end, ev.t_start))
        kept[-1] = ev
        replaced.append((prev, ev))
    return kept, replaced


def drop_abandoned_ends(events: list[RoundEvent], lobbies: list[float] | None, ignored: list[RoundEvent],
                        scores: list[ScoreObs] | None = None
                        ) -> tuple[list[RoundEvent], list[tuple[RoundEvent, list[ScoreObs]]]]:
    """O banner falso da saída dos jogadores quando o do round jogado de novo não foi lido em tela nenhuma: ele não é o
    fim do round. O round fica sem banner (o placar diz o resultado, a reanálise procura o banner, e as kills e o link são
    os do jogo recriado), e o banner falso vai para ``ignored``.

    5F 7/7 Labs round 3, na leitura da 0.14.12: "WON ROUND 3" aos 661 s, lobby aos 701 s, a abertura 1-1 em 3 telas aos
    1065 s e a 2-1 aos 1276 s. O banner de verdade (1265 s) não foi lido, e o round acabava no falso.

    A prova é a abertura do mesmo round em várias telas depois do lobby (``_recreated_opening``) e o banner do round
    seguinte depois dela, sem a abertura do seguinte antes dela, que mostraria que o round tinha acabado mesmo. O banner de
    antes é o do round anterior. O placar seguinte, se foi lido, tem de ter um ponto a mais (``_score_allows``).

    No último round do mapa nada mostra que o jogo recriado chegou ao fim (a abertura pode ser também da partida assistida
    depois dela, em várias telas: OL 9/7 Labs, o round 12): o round fica com o banner dele, e a nota pede para conferir.

    Devolve (os eventos que ficam, [(banner falso, a abertura do jogo recriado)])."""
    abandoned: list[tuple[RoundEvent, list[ScoreObs]]] = []
    if not lobbies or not scores:
        return events, abandoned
    events = sorted(events, key=lambda e: e.t_start)
    numbered = [e for e in events if e.round_no is not None]
    for before, ev, after in zip(numbered, numbered[1:], numbered[2:] + [None]):
        n = ev.round_no
        last = after is None or after.round_no == 1
        if before.round_no != n - 1 or not (last or after.round_no == n + 1):
            continue
        end = after.t_start if after is not None else math.inf
        opening = _recreated_opening(n, ev.t_end, end, lobbies, scores)
        if not opening or any(o.kind == "intro" and o.us + o.them == n and ev.t_start < o.t < opening[0].t
                              for o in scores):
            continue
        if last:
            ev.notes.append(f"a tela \"ROUND {n}\" veio de novo em {_clock(opening[0].t)}, depois do lobby, e nenhum banner "
                            f"depois dela: conferir se o round {n} foi jogado de novo")
            continue
        if not _score_allows(_screen_score(opening), UNKNOWN, opening[-1].t, end, scores):
            continue
        ev.notes.append(f"descartado: round falso da saída dos jogadores para o remake (o round {n} foi jogado de novo"
                        f"{_lobby_note(lobbies, ev.t_end, opening[0].t)}, e o banner dele não foi lido)")
        ignored.append(ev)
        abandoned.append((ev, opening))
    gone = {id(ev) for ev, _ in abandoned}
    return [e for e in events if id(e) not in gone], abandoned


def drop_unread_ends(events: list[RoundEvent], scores: list[ScoreObs] | None = None,
                     lobbies: list[float] | None = None, max_rounds: int = 12) -> list[RoundEvent]:
    """O fim do round é o banner com o resultado: uma leitura sem WON/LOST nem motivo, vista antes dele no mesmo
    round, é outro texto (a tela de abertura "ROUND 1", uma mensagem do jogo), e não o fim.

    CAG 9/28 Villa round 3: "1FfinngRoomo", lido numa tela só, sem número, 2 minutos depois do round 2, ficava com o
    lugar do banner "LOST ROUND 3", lido em 3 telas 136 s depois (``split_maps`` jogava fora o segundo). O W/L saía certo
    pelo placar, mas o round acabava no meio: as kills dali até o banner não eram lidas, e o link, a bomb e os
    personagens saíam da hora errada.

    A leitura sai quando o banner seguinte (nenhum outro no meio) é o do mesmo lugar na sequência (``_same_place``) e
    vale mais que ela: resultado lido pelo texto, em tantas telas ou mais, com nota maior. Fica, como antes, se o lobby
    apareceu entre os dois (partida recriada) ou se o placar de depois do round foi lido entre eles, mais de
    ``SCORE_WITH_BANNER_S`` antes do banner: aí o round acabou mesmo ali, e o banner de depois é um vídeo dele. A
    leitura tirada não vai para os descartados: a janela das kills começa no fim do round descartado, e este round não
    acabou ali.

    Continua como antes, com o round acabando na leitura solta (nenhum caso nas leituras gravadas): a vista em mais telas
    do que as que leram o resultado no banner, e a sem número num jogo recriado que voltou a contar os rounds."""
    events = sorted(events, key=lambda e: e.t_start)
    kept: list[RoundEvent] = []
    for i in range(len(events) - 1, -1, -1):
        ev, banner = events[i], kept[-1] if kept else None
        if (ev.result == UNKNOWN and banner is not None and _same_place(ev, banner, events[:i], lobbies, max_rounds)
                and banner.how.startswith("texto") and banner.tiles_agree >= ev.tiles_total
                and banner.confidence > max(d.reading.confidence for d in ev.readings)
                and not lobby_between(lobbies, ev.t_end, banner.t_start)
                and not any(ev.t_end < o.t < banner.t_start - SCORE_WITH_BANNER_S and o.us + o.them == banner.round_no
                            for o in scores or [])):
            continue
        kept.append(ev)
    return kept[::-1]


def _same_place(ev: RoundEvent, banner: RoundEvent, before: list[RoundEvent], lobbies: list[float] | None,
                max_rounds: int) -> bool:
    """A leitura sem resultado ``ev`` é do round do ``banner`` seguinte? Pelo número lido nela; sem número, quando o
    banner é o do round seguinte ao último de antes (``before``): o último com resultado, ou uma leitura sem resultado
    que trouxe o número (o fim ilegível de um round). Se o lobby apareceu depois do último round com resultado, a leitura
    antes do banner do round 1 é dele, seja qual for o round em que o mapa anterior parou."""
    if ev.round_no is not None or banner.round_no is None:
        return ev.round_no is not None and ev.round_no == banner.round_no
    numbered = [e for e in before if e.round_no is not None]
    ended = [e for e in numbered if e.result != UNKNOWN]
    last = {found[-1].round_no if found else 0 for found in (numbered, ended)}
    if banner.round_no in {n + 1 if n < max_rounds else 1 for n in last}:
        return True
    return banner.round_no == 1 and bool(ended) and lobby_between(lobbies, ended[-1].t_end, ev.t_start)


def _step(before: tuple[int, int], after: tuple[int, int]) -> str | None:
    """W ou L quando o placar andou exatamente um ponto de ``before`` para ``after``."""
    du, dt = after[0] - before[0], after[1] - before[1]
    return WIN if (du, dt) == (1, 0) else LOSS if (du, dt) == (0, 1) else None


def drop_transposed_scores(rounds: list[RoundEvent], anchors: dict, votes: dict) -> None:
    """Placar de uma leitura só que troca a ordem de dois banners vizinhos (0.17.33).

    Banners n e n+1 lidos pelo texto ("WON/LOST ROUND n"), com resultados opostos (W L), e o
    placar depois do round n lido uma vez só, com o lado trocado (1-2 no lugar de 2-1): os
    placares n-1 e n+1 fecham com os dois banners, e o n desmente os dois, em sentidos opostos.
    Cada banner traz o próprio número do round; dois lidos errados, um para cada lado, é bem
    menos provável que uma leitura torta da tela "ROUND N+1". Na tela única todo banner vem de
    uma tela só e o placar de uma leitura ganharia dos dois (DZ 12/14 STATS Clubhouse, rounds 3
    e 4: "ROUND 4" lida 1-2, o certo era 2-1). A leitura n sai das âncoras; n-1 → n+1 continua
    conferindo os dois banners (um W e um L)."""
    for n in sorted(anchors):
        if n == 0 or n - 1 not in anchors or n + 1 not in anchors or n + 1 > len(rounds):
            continue
        if sum(votes[n].values()) != 1:
            continue
        before, score, after = anchors[n - 1][0], anchors[n][0], anchors[n + 1][0]
        a, b = rounds[n - 1], rounds[n]
        if a.result not in (WIN, LOSS) or b.result not in (WIN, LOSS) or a.result == b.result:
            continue
        if not (a.how.startswith("texto") and b.how.startswith("texto")):
            continue
        first, second = _step(before, score), _step(score, after)
        if first is None or second is None or first == a.result or second == b.result:
            continue
        a.notes.append(f"placar {_fmt(score)} (uma leitura) troca a ordem dos banners {n} e {n + 1}: "
                       f"placar ignorado, conferir")
        del anchors[n]


def reconcile_with_scores(rounds: list[RoundEvent], scores: list[ScoreObs], map_no: int,
                          max_rounds: int = 12) -> None:
    """Confere/preenche os resultados com as leituras do placar.

    Cada leitura (nós, eles) vale para o round nós+eles. Entre duas leituras
    conhecidas sabemos quantos pontos foram para cada lado; se só um round
    estiver em dúvida, ele é decidido pelo lado que somou o ponto.
    """
    apply_timeline(rounds, scores, max_rounds)

    votes: dict[int, Counter] = defaultdict(Counter)
    for obs in scores:
        n = obs.us + obs.them
        if 1 <= n <= max_rounds:
            votes[n][(obs.us, obs.them)] += 1

    anchors: dict[int, tuple[tuple[int, int], float]] = {0: ((0, 0), math.inf)}
    prev = (0, 0)
    for n in sorted(votes):
        value, count = votes[n].most_common(1)[0]
        if value[0] < prev[0] or value[1] < prev[1]:
            continue  # leitura que faria o placar "andar para trás"
        anchors[n] = (value, count)
        prev = value
    drop_transposed_scores(rounds, anchors, votes)

    # Placar mostra rounds além do último banner encontrado (ex.: banner final
    # perdido). Só acredita nisso com 2 leituras iguais e poucos rounds a mais,
    # para um placar lido errado não inventar rounds.
    for n in sorted(anchors, reverse=True):
        if n <= len(rounds):
            break
        if anchors[n][1] < 2 or n > len(rounds) + MAX_ROUNDS_FROM_SCORE:
            del anchors[n]
            continue
        while len(rounds) < n:
            t = rounds[-1].t_end + 30 if rounds else 0.0
            rounds.append(missing_round(map_no, len(rounds) + 1, t))

    ns = sorted(anchors)
    for a, b in zip(ns, ns[1:]):
        (ua, ta), _ = anchors[a]
        (ub, tb), strength = anchors[b]
        strength = min(strength, anchors[a][1])
        segment = rounds[a:b]
        dw, dl = ub - ua, tb - ta
        if b - a == 1:
            ev = segment[0]
            truth = WIN if (dw, dl) == (1, 0) else LOSS if (dw, dl) == (0, 1) else None
            if truth is None:
                continue
            change = f"placar {_fmt((ua, ta))} → {_fmt((ub, tb))}"
            if ev.result == UNKNOWN:
                ev.result, ev.how = truth, "placar"
                ev.notes.append(f"decidido pelo {change}")
                ev.score_checked = True
            elif ev.result == truth:
                ev.score_checked = True
            elif ev.tiles_agree >= STRONG_BANNER_TILES and strength < 2:
                ev.notes.append(f"{change} indica {truth}, mas {ev.tiles_agree} telas leram {ev.result}: conferir")
            else:
                ev.notes.append(f"banner lido como {ev.result}, mas o {change} indica {truth}: conferir")
                ev.result, ev.how = truth, "placar"
                ev.score_checked = True
            continue
        known_w = sum(e.result == WIN for e in segment)
        known_l = sum(e.result == LOSS for e in segment)
        unknown = [e for e in segment if e.result == UNKNOWN]
        rest_w, rest_l = dw - known_w, dl - known_l
        if rest_w < 0 or rest_l < 0:
            for e in segment:
                e.notes.append(f"placar {_fmt((ub, tb))} após o round {b} não bate com os banners: conferir")
            continue
        if not unknown:
            for e in segment:
                e.score_checked = True
        elif rest_w == 0 or rest_l == 0:
            # Ex.: a gravação começou com 3-0: os 3 rounds anteriores foram W.
            fill = LOSS if rest_w == 0 else WIN
            for e in unknown:
                e.result, e.how = fill, "placar"
                e.notes.append(f"decidido pelo placar {_fmt((ub, tb))} após o round {b}")
            for e in segment:
                e.score_checked = True
        else:
            # Ex.: a gravação começou com 2-1: não dá para saber a ordem.
            for e in unknown:
                e.notes.append(f"placar {_fmt((ub, tb))} após o round {b} não diz a ordem destes rounds "
                               f"({rest_w} W e {rest_l} L entre eles)")

    # Placar depois de cada round, quando dá para saber.
    state: tuple[int, int] | None = (0, 0)
    for n, ev in enumerate(rounds, start=1):
        if state is not None and ev.result in (WIN, LOSS):
            state = (state[0] + (ev.result == WIN), state[1] + (ev.result == LOSS))
        else:
            state = None
        if n in anchors:
            state = anchors[n][0]
        ev.score_after = state


def build_rounds(detections: list[Detection], scores: list[ScoreObs] | None = None,
                 max_rounds: int = 12, lobbies: list[float] | None = None,
                 in_lobby: list[float] | None = None, start: float = 0.0) -> list[MatchMap]:
    """Monta os mapas. ``lobbies``: segundos em que o lobby apareceu (None = não
    procurado; aí remake e partida nova são decididos só pela numeração).
    ``in_lobby``: segundos em que o lobby estava na tela junto com um banner
    (``lobby_banner_checks``): esse banner não é do jogo ao vivo. ``start``:
    segundo do vídeo em que a análise começou."""
    apply_color_fallback(detections)
    detections, spectator = drop_spectator_banners(detections)
    # (antes das regras que contam em quantas telas o banner apareceu: o de verdade lido numa tela só, colado no do vídeo
    # assistido, é que sairia)
    watched: list[RoundEvent] = []
    events = drop_ahead_of_the_count(group_detections(detections), lobbies, watched, max_rounds)
    if watched:
        scores = _live_scores(scores or [], events, watched)
    events, ignored = drop_unlive(events)
    ignored = spectator + watched + ignored
    for ev in ignored:
        ev.not_live = True
    events = drop_seen_in_lobby(events, in_lobby, ignored)
    events = drop_right_after_lobby(events, lobbies, ignored, max_rounds)
    events, replaced = drop_replayed_rounds(events, lobbies, ignored, scores)
    openings = [(real, _replayed_opening(fake, real, lobbies, scores)) for fake, real in replaced]
    events = drop_unread_ends(events, scores, lobbies, max_rounds)
    events = drop_after_the_end(events, max_rounds, ignored, lobbies)
    events = drop_outnumbered(events, lobbies, ignored)
    events, abandoned = drop_abandoned_ends(events, lobbies, ignored, scores)
    scores = list(scores or [])
    all_scores = list(scores)
    # Entre o round falso e o round jogado de novo aparece um placar falso: ignora.
    for fake, real in replaced:
        scores = [o for o in scores if not (fake.t_start <= o.t < real.t_start)]
    # Round recomeçado sem banner falso: a mesma tela "ROUND N" duas vezes, com o
    # lobby no meio. O que aparecer entre as duas é do round abandonado.
    restarts = []
    if lobbies is not None:
        for a, b in _repeated_intros(scores):
            if lobby_between(lobbies, a[-1].t, b[0].t) and not any(
                    a[-1].t <= real.t_start <= b[0].t + 600 for _, real in replaced):
                restarts.append((a, b))
        # O banner falso sem o de verdade lido: a primeira abertura do round pode não ter sido lida, e o que vem antes do
        # banner falso é do jogo de antes.
        for fake, opening in abandoned:
            if not any(a[-1].t < fake.t_start < b[0].t for a, b in restarts):
                restarts.append(([ScoreObs(fake.t_start - 1, *_screen_score(opening), kind="intro")], opening))
        for a, b in restarts:
            # (nem uma leitura da primeira abertura com o round já contado: ele ainda não acabou)
            scores = [o for o in scores if not (a[-1].t < o.t < b[0].t or a[0].t <= o.t <= a[-1].t
                                                and o.us + o.them > sum(_screen_score(b)))]
    maps = split_maps(events, max_rounds, lobbies)
    per_map = _assign_scores(maps, scores, lobbies)
    result = []
    for i, (rounds, obs) in enumerate(zip(maps, per_map), start=1):
        in_map = [(f, r) for f, r in replaced if r in rounds]
        replayed_from = (in_map[0][1].round_no, in_map[0][1].t_start) if in_map else None
        obs_ids = {id(o) for o in obs}
        restart = next(((a, b) for a, b in restarts if id(b[0]) in obs_ids), None)
        if restart is not None and replayed_from is None:
            us, them = _screen_score(restart[1])
            replayed_from = (us + them + 1, restart[1][0].t)
        with_causes = obs                              # as leituras deste jogo, na numeração dele
        if replayed_from:
            obs = _rebase_recreated(rounds, obs, all_scores, replayed_from, lobbies)
            apply_timeline(rounds, obs, max_rounds, replayed_from)
            obs = [o for o in obs if not o.timeline]   # já usadas, com o cuidado do remake
        obs, recreated = _rebase_relabeled(rounds, obs)
        reconcile_with_scores(rounds, obs, i, max_rounds)
        if recreated:
            # jogo recriado sem lobby no vídeo: as leituras do jogo novo (trocadas acima)
            # numeram as células de outro jeito; valem só as do jogo antigo
            same = {id(o) for o in obs}
            with_causes = [o for o in with_causes if id(o) in same]
        apply_causes(rounds, with_causes, max_rounds, replayed_from)
        _recorded_by_the_score(rounds, obs)
        _ended_in_the_vod(rounds, obs, start)
        names = Counter(o.map_name for o in obs if o.map_name)
        intro_rounds = {o.us + o.them + 1 for o in obs if o.kind == "intro"}
        intro_times: dict[int, float] = {}
        for o in obs:
            if o.kind == "intro":
                intro_times[o.us + o.them + 1] = max(o.t, intro_times.get(o.us + o.them + 1, o.t))
        match = MatchMap(i, rounds, names.most_common(1)[0][0] if names else None,
                         intro_rounds=intro_rounds, intro_times=intro_times, scores=list(obs))
        if in_map:
            match.remake = True
            match.discarded = [f for f, _ in in_map]
        if recreated:
            match.remake = True
        if restart is not None and not in_map:
            a, b = restart
            us, them = _screen_score(b)
            n = us + them + 1
            match.remake = True
            target = next((ev for ev in rounds if ev.round_no == n), None)
            note = (f"REMAKE: o round {n} começou, a partida foi recriada com o placar {us}-{them} e o round {n} "
                    f"recomeçou{_lobby_note(lobbies, a[-1].t, b[0].t)}")
            if target is not None:
                target.notes.insert(0, note)
        result.append(match)
    result = drop_ghost_maps(result, events, ignored)
    merged = merge_repeated_maps(result, max_rounds, lobbies)
    # Banners ignorados (replay/highlight) aparecem no relatório, no mapa em que caíram.
    for ev in ignored:
        target = None
        for match in merged:
            if any(not e.placeholder and e.t_start <= ev.t_start for e in match.rounds):
                target = match
        if target is None and merged:
            target = merged[0]
        if target is not None:
            ev.map_no = target.number
            target.discarded.append(ev)
    # A abertura do round jogado de novo saiu com os placares de entre os dois banners. Ela não decide W/L, mas é onde o
    # round começa (o link dele e a janela das kills, da bomb e dos personagens).
    for real, seen in openings:
        target = next((m for m in merged if any(e is real for e in m.rounds)), None)
        if seen and target is not None:
            target.intro_times[real.round_no] = max(o.t for o in seen)
            target.scores = target.scores + seen
    for match in merged:
        match.lobbies = list(lobbies or [])
        _drop_unplayed_last(match)
    return merged


# Último round que não foi jogado (SR 8/31 Fortress): do banner de um round ao começo da ação do seguinte passam uns
# 90 s (banner, placar, escolha dos operadores e preparação). O adversário saiu do jogo na preparação do round 12, e o
# jogo deu o round no segundo em que a ação começou, 90,3 s depois do banner do round 11. Nos 3423 rounds das lives de
# treino só outro acabou assim (SSG 8/30 Villa round 7, 90,0 s, refeito no remake); o round jogado mais curto levou
# 116 s, e o que o adversário largou já na ação, 105,5 s (5F 5/7 Fortress round 8, com uma morte nossa). Passando de
# UNPLAYED_S[1] já houve uns segundos de ação (cabe uma kill): conta. Menos que UNPLAYED_S[0] não é essa espera (banner
# de vídeo assistido e afins, que têm as suas regras). O banner do round anterior não engana a conta: a tela do round
# seguinte vem de 7 a 13 s depois dele em 99% dos rounds, então ele nunca é lido mais que ~4 s atrasado.
UNPLAYED_S = (84.0, 96.0)


def _drop_unplayed_last(match: MatchMap) -> None:
    """O último round do mapa com o banner na hora em que a ação começaria (``UNPLAYED_S`` depois do banner do round
    anterior): ninguém jogou, o outro time saiu na preparação e ninguém recriou a partida. Não conta: vai para os
    descartados. Se o mapa seguiu (o round foi refeito, há outro depois, ou o banner do mesmo round veio de novo, e o
    primeiro é que era falso), o round fica."""
    if len(match.rounds) < 2:
        return
    before, last = match.rounds[-2:]
    if before.placeholder or last.placeholder or last.round_no != before.round_no + 1:
        return
    if not UNPLAYED_S[0] <= last.t_start - before.t_start <= UNPLAYED_S[1]:
        return
    if any(ev.redone == last.round_no or ev.round_no == last.round_no and ev.t_start > last.t_start
           for ev in match.discarded):
        return                           # refeito, ou outro banner do mesmo round depois: a partida não acabou ali
    match.rounds.pop()
    last.notes.insert(0, f"descartado: round {last.round_no} não jogado, a partida acabou na preparação dele (o "
                         f"banner veio {last.t_start - before.t_start:.0f} s depois do anterior, na hora em que a ação "
                         f"começaria) e não foi recriada")
    match.discarded.append(last)


# --------------------------------------------------------------------------
# Mapa repetido = mesma partida (remake ou separação errada)
# --------------------------------------------------------------------------

def merge_repeated_maps(maps: list[MatchMap], max_rounds: int = 12,
                        lobbies: list[float] | None = None) -> list[MatchMap]:
    """Nunca há mapa repetido num vídeo: o mesmo mapa duas vezes seguidas é a mesma partida.

    - Se a segunda parte recomeça do round 1, foi um REMAKE: os jogadores saem
      (o que pode gerar um "WON/LOST ROUND N" falso) e a partida recriada
      recomeça do round 1, mas só até completar o total. Os rounds de antes
      continuam valendo; os do remake vêm em seguida.
    - Se não recomeça do round 1, a partida foi separada por engano: junta e
      segue a numeração.
    """
    out: list[MatchMap] = []
    for match in maps:
        prev = out[-1] if out else None
        if prev is not None and match.name and prev.name == match.name:
            out[-1] = _merge_maps(prev, match, max_rounds, lobbies)
        else:
            out.append(match)
    for number, match in enumerate(out, start=1):
        match.number = number
        for ev in match.rounds + match.discarded:
            ev.map_no = number
    return out


_RELABELED_RE = re.compile(r"número lido como (\d+), corrigido para (\d+) \(sem lobby antes")


def _rebase_relabeled(rounds: list[RoundEvent], obs: list[ScoreObs]) -> tuple[list[ScoreObs], bool]:
    """Jogo recriado sem o lobby no vídeo: a numeração voltou ("WON ROUND 2" depois
    do round 7) e os números foram corrigidos pela sequência (``split_maps``).
    Os placares do jogo novo (telas "ROUND N", placar com a linha do tempo) contam
    desde o começo dele: somados ao placar da partida antes do round em que ele
    recomeçou, passam a valer para os rounds do mapa (DZ 9/15, Villa: o jogo novo
    voltou no round 7; a tela "ROUND 5 / 2 | 2" do jogo novo = 6-4 depois do round
    10, que não teve banner lido). Só com 2 ou mais rounds corrigidos com a mesma
    distância (uma leitura errada solta não muda nada). Devolve (placares, se foi remake)."""
    run = []
    for i, ev in enumerate(rounds):
        found = next((m for m in map(_RELABELED_RE.match, ev.notes) if m), None)
        if found:
            run.append((i, int(found.group(1)), int(found.group(2))))
    if len(run) < 2:
        return obs, False
    offset, votes = Counter(r - n for _, n, r in run).most_common(1)[0]
    first = run[0][0]
    old = [e for e in rounds[:first] if not e.placeholder]
    if votes < 2 or offset < 1 or not old or offset > first:
        return obs, False
    t_cut = old[-1].t_end + 15.0          # a tela "ROUND N" do jogo antigo vem ~11 s depois do banner
    # placar da partida depois do round ``offset`` (antes do jogo novo), lido no jogo antigo
    before = Counter((o.us, o.them) for o in obs if o.t < t_cut and o.us + o.them == offset)
    if not before:
        return obs, False
    base = before.most_common(1)[0][0]
    rebased = []
    for o in obs:
        # no jogo antigo o placar nunca volta para menos que os rounds já jogados
        if o.t > t_cut and o.us + o.them < first:
            rebased.append(replace(o, us=o.us + base[0], them=o.them + base[1], timeline=None))
        else:
            rebased.append(o)
    for i, n, r in run:
        if r - n == offset:
            rounds[i].notes = [f"número lido como {n}: round {n} do jogo recriado = round {r} do mapa"
                               if _RELABELED_RE.match(note) else note for note in rounds[i].notes]
    rounds[offset].notes.insert(0, f"REMAKE: a partida foi recriada e o jogo novo voltou no round {offset + 1} "
                                   f"(a numeração voltou para 1; o lobby não foi encontrado no vídeo): o round N "
                                   f"do jogo novo é o round N+{offset} do mapa, e os placares dele somam o "
                                   f"{_fmt(base)} de antes")
    return rebased, True


def _score_states(rounds: list[RoundEvent]) -> None:
    """Placar do mapa inteiro depois de cada round (o do jogo recomeça no remake)."""
    state: tuple[int, int] | None = (0, 0)
    for ev in rounds:
        if state is not None and ev.result in (WIN, LOSS):
            state = (state[0] + (ev.result == WIN), state[1] + (ev.result == LOSS))
        else:
            state = None
        ev.score_after = state


def _recorded_by_the_score(rounds: list[RoundEvent], obs: list[ScoreObs]) -> None:
    """Round marcado como anterior à gravação, mas o placar dele ainda por jogar
    apareceu no vídeo (TAB 0-0 durante o round 1, tela "ROUND 1"): ele terminou
    no vídeo, só o banner é que não foi lido (SR 6/30, Bank).

    Só vale o placar visto antes do banner do round seguinte que está no vídeo: o 0-0 do mapa
    seguinte, lido depois do último round deste, não diz nada do começo deste (CAG 12/4, 2º
    vídeo: a gravação começa no round 5 do Kafe, e o TAB 0-0 do Clubhouse, 35 minutos depois,
    tirava o "NOT IN THE VOD" dos rounds 1 a 4; sem ele, o round 5 ficava sem os kills lidos,
    porque não se sabia onde ele começava)."""
    for n, ev in enumerate(rounds, start=1):
        if not ev.before_recording:
            continue
        following = next((e.t_start for e in rounds[n:] if not e.placeholder), None)
        if any(o.us + o.them < n and (following is None or o.t < following) for o in obs):
            ev.before_recording = False
            ev.notes = ["banner não encontrado no vídeo"] + [
                note for note in ev.notes if not note.startswith("início da partida")]


# A tela "ROUND N+1" aparece ~11 s depois do banner do round N. Vista pelo menos
# isso depois do começo do vídeo, o banner do round N também passou no vídeo.
INTRO_PROVES_ROUND_ENDED_S = 30.0


def _ended_in_the_vod(rounds: list[RoundEvent], obs: list[ScoreObs], start: float) -> None:
    """Round marcado como anterior à gravação, mas a tela "ROUND N+1" do round
    seguinte (placar depois dele) apareceu bem depois do começo do vídeo, antes
    do banner seguinte: o round terminou no vídeo, só o banner não foi lido (SSG
    9/20, Fortress: "LOST ROUND 1" em 2:37, a tela "ROUND 2 / 0 | 1" lida em 2:48;
    SR 9/3, Border). Numa live que começa com a partida em andamento (pt 2), a
    primeira coisa do vídeo é um round já no meio: nenhuma tela dessas antes."""
    for n, ev in enumerate(rounds, start=1):
        if not ev.before_recording:
            continue
        following = next((e.t_start for e in rounds[n:] if not e.placeholder), None)
        seen = [o.t for o in obs if o.kind == "intro" and o.us + o.them == n
                and o.t - start >= INTRO_PROVES_ROUND_ENDED_S and (following is None or o.t < following)]
        if seen:
            ev.before_recording = False
            ev.vod_proof = min(seen)
            ev.notes = [f"banner não encontrado no vídeo (a tela \"ROUND {n + 1}\" em {_clock(min(seen))} "
                        "mostra que o round terminou no vídeo)"] + [
                note for note in ev.notes if not note.startswith(("início da partida", "banner não encontrado"))]


def match_entries(maps: list[MatchMap], entries: list[float], start: float = 0.0) -> list[RoundEvent]:
    """A tela "ROUND N+1" só mostra que o round N terminou no vídeo se o vídeo já mostrava a
    partida uns INTRO_PROVES_ROUND_ENDED_S antes dela (``_ended_in_the_vod`` conta do começo do
    vídeo). ``entries``: os momentos em que o jogador da tela ENTROU na partida (a mensagem "Voice
    chat may be monitored per our Privacy Policy" no feed, lida pela passada dos kills,
    ``feedocr.entries``): o jogo no vídeo só começa aí. Em todas as partidas das lives de tela única
    de treino ela vem uns 250-300 s antes da tela "ROUND 2" (antes dos bans do round 1); no SR 12/16
    STATS (conferido pelo analista) ela vem 5 s antes da tela "ROUND 2 / 0-1" (1:51): o jogador
    entrou depois do round 1, e o round 1 não está no vídeo (NOT IN THE VOD), só o resultado dele,
    pelo placar. Volta a ser anterior à gravação o round que só a tela tirava de lá, quando a
    entrada vem menos de INTRO_PROVES_ROUND_ENDED_S antes dela e os rounds antes dele no mapa
    também são anteriores à gravação. Devolve os rounds mudados. Sem entrada lida (grade, live sem
    kills, leituras antigas), nada muda."""
    changed = []
    for match in maps:
        for n, ev in enumerate(match.rounds, start=1):
            proof = ev.vod_proof
            if proof is None or ev.before_recording or not ev.placeholder:
                continue
            if not all(e.before_recording for e in match.rounds[:n - 1]):
                continue
            late = [t for t in entries if start <= t <= proof and proof - t < INTRO_PROVES_ROUND_ENDED_S]
            if not late:
                continue
            entry = max(late)
            ev.before_recording = True
            ev.vod_proof = None
            ev.notes = ["início da partida não está no vídeo (gravação começou depois?)",
                        f"o jogador entrou na partida em {_clock(entry)} (mensagem do chat de voz), "
                        f"{proof - entry:.0f} s antes da tela \"ROUND {n + 1}\": o round {n} não passou no vídeo"] + [
                note for note in ev.notes if not note.startswith(("início da partida", "banner não encontrado"))]
            changed.append(ev)
    return changed


def _in_the_vod(ev: RoundEvent) -> None:
    """Round do jogo recriado sem banner: está no vídeo (depois do remake), não antes da gravação."""
    ev.vod_proof = None
    if ev.before_recording:
        ev.before_recording = False
        ev.notes = [n for n in ev.notes if not n.startswith("início da partida")] or ["banner não encontrado no vídeo"]


def _new_game_scores(a: MatchMap, b: MatchMap, a_end: float) -> list[ScoreObs]:
    """Placares do jogo recriado: os depois do último round antes do remake (a
    tela "ROUND 3 / 1 | 1" do jogo novo aparece antes do primeiro banner dele)."""
    return [o for o in a.scores + b.scores if o.t > a_end + 5]


def _reenacted(second_half: list[RoundEvent], scores: list[ScoreObs]) -> tuple[int, int, int]:
    """Compara o placar do jogo novo com os rounds já jogados da 2ª metade.
    Devolve (leituras que batem, que não batem, quantos rounds o jogo novo refez)."""
    agree = disagree = redone = 0
    for obs in scores:
        k = obs.us + obs.them            # rounds já jogados no jogo novo
        if not 1 <= k <= len(second_half) or any(e.result not in (WIN, LOSS) for e in second_half[:k]):
            continue
        expected = (sum(e.result == WIN for e in second_half[:k]), sum(e.result == LOSS for e in second_half[:k]))
        if (obs.us, obs.them) == expected:
            agree += 1
            redone = max(redone, k)
        else:
            disagree += 1
    return agree, disagree, redone


def _recreated_mismatch(second_half: list[RoundEvent], scores: list[ScoreObs]) -> str:
    """Aviso quando o placar com que o jogo novo voltou não é o dos rounds já jogados da 2ª metade."""
    k = len(second_half)
    if not k or any(e.result not in (WIN, LOSS) for e in second_half):
        return ""
    expected = (sum(e.result == WIN for e in second_half), sum(e.result == LOSS for e in second_half))
    seen = [(o.us, o.them) for o in scores if o.us + o.them == k and (o.us, o.them) != expected]
    if not seen:
        return ""
    us, them = seen[0]
    return (f"o jogo novo voltou com o placar {us}-{them}, mas os rounds {second_half[0].round_no}-"
            f"{second_half[-1].round_no} tinham ficado {expected[0]}-{expected[1]}: valem os resultados originais")


def _half_remake(a: MatchMap, b: MatchMap, max_rounds: int, a_end: float) -> bool:
    """Remake depois da troca de lado: o jogo novo recria só a 2ª metade.

    Os lados trocam depois do round 6 (metade de 12). Com remake depois disso,
    o jogo novo refaz rápido os rounds já jogados da 2ª metade (ex.: os rounds
    7 e 8, voltando a 1-1) e segue: o round N do jogo novo é o round 6+N, e ele
    vai só até 6. É o que costuma acontecer; só não vale se a numeração não
    couber, ou se o jogo novo recomeçou do round 1 e o placar dele desmente (não
    bate com os rounds já jogados da 2ª metade).

    Se o jogo novo voltou direto no meio da 2ª metade (o primeiro banner dele é
    o round seguinte aos já jogados: 9 rounds jogados -> "ROUND 4" no jogo novo),
    é remake da 2ª metade mesmo com o placar recriado diferente: ele pode vir
    trocado (SR 6/30, Fortress: os rounds 7-9 foram 2-1 e o jogo novo voltou 1-2).
    """
    half = max_rounds // 2
    played = len(a.rounds)
    if played <= half:
        return False
    b_max = max((e.round_no for e in b.rounds), default=0)
    if half + b_max > max_rounds:
        return False
    real = [e.round_no for e in b.rounds if not e.placeholder]
    resumed_at = min(real, default=1)
    # rounds que o jogo novo já tinha ao voltar: os da 2ª metade (ou um a menos,
    # se o último antes do remake foi o round falso da saída dos jogadores)
    if resumed_at > 1 and resumed_at - 1 in (played - half, played - half - 1):
        return True
    if _resumes_with_any_score(a, b, max_rounds):
        return False
    agree, disagree, _ = _reenacted(a.rounds[half:], _new_game_scores(a, b, a_end))
    return disagree <= agree


def _half_remake_unseen(a: MatchMap, b: MatchMap, max_rounds: int, a_end: float) -> bool:
    """Remake da 2ª metade (``_half_remake``) sem o lobby lido no vídeo. Aí quem prova que a sala foi recriada é o placar:
    a partida parou no meio, o mesmo mapa seguiu com a numeração de trás para a frente, em 2 rounds lidos ou mais (uma
    leitura solta não é uma partida), e o placar com que ele abriu, lido 2 vezes ou mais, é o dos rounds já jogados da 2ª
    metade. Shopify 18/12 Villa: 3-4 depois do round 7 (ganho), e a sala nova abriu em 1-0, já na defesa, e seguiu com os
    "ROUND 2" a "ROUND 6" dela, que são os rounds 8 a 12.

    Se o "ROUND 1" dela também foi lido, ela pode ter recomeçado do zero e jogado só os rounds que faltavam: aí só quando os
    rounds dela não cabem depois dos já jogados (7 + 6 = 13)."""
    numbers = [e.round_no for e in b.rounds if not e.placeholder]
    if len(a.rounds) >= max_rounds or len(numbers) < 2:
        return False
    if numbers[0] == 1 and len(a.rounds) + len(b.rounds) <= max_rounds:
        return False
    agree, disagree, _ = _reenacted(a.rounds[max_rounds // 2:], _new_game_scores(a, b, a_end))
    return agree >= 2 and agree > disagree and _half_remake(a, b, max_rounds, a_end)


def _warn_left_out(rounds: list[RoundEvent], out: list[RoundEvent], max_rounds: int) -> None:
    """Rounds lidos de novo (``out``) que ficaram fora da conta num mapa que não chegou ao fim: podem ser os que faltam,
    jogados numa sala recriada que não deu para provar. O último round do mapa diz isso ("Conferir manualmente")."""
    if out and len(rounds) < max_rounds:
        seen = ", ".join(f"{e.round_no} ({e.result}) em {_clock(e.t_start)}" for e in out)
        rounds[-1].notes.append(f"o mapa pode estar incompleto: a contagem dos rounds voltou para trás sem o lobby no vídeo, "
                                f"e estes ficaram fora da conta: {seen}; conferir se a partida foi recriada")


def _resumes_with_any_score(a: MatchMap, b: MatchMap, max_rounds: int) -> bool:
    """Jogo recriado com um placar qualquer: a partida segue do round seguinte.

    SSG 8/30, Border: 11 rounds jogados (9-2), remake, e o adversário recriou a
    partida com 3-0 (nem 0-0, nem o placar da 2ª metade). O "WON ROUND 4" do
    jogo novo foi o round 12. Como remake da 2ª metade ele seria o round 10,
    refeito, e o jogo novo não acrescentaria round nenhum: ninguém recria a
    partida para refazer rounds já jogados (o último, confirmado pela tela do
    round seguinte) e sair. Os rounds do jogo novo continuam a partida.
    """
    half = max_rounds // 2
    played = len(a.rounds)
    real = [e.round_no for e in b.rounds if not e.placeholder]
    if not real or played <= half or (played + 1) not in a.intro_rounds:
        return False
    resumed_at = min(real)
    return (resumed_at > 1 and half + resumed_at < played and half + max(real) <= played
            and played + max(real) - resumed_at + 1 <= max_rounds)


def _reopened(a: MatchMap, b: MatchMap, ea: RoundEvent, eb: RoundEvent, lobbies: list[float] | None) -> bool:
    """O último round de antes do remake (``ea``) foi abandonado e jogado de novo (``eb``)? A mesma prova do jogo recriado
    com a numeração da partida (``drop_replayed_rounds``), no jogo que recria só a 2ª metade: ele já abriu com o placar de
    ANTES do round (a tela de abertura dele em várias telas, ``_recreated_opening``, e nenhum placar com menos rounds antes
    dela), o primeiro banner dele é o do round, e no jogo de antes a tela do round seguinte não apareceu. Quem recria a
    partida para continuar depois do round põe o placar com ele, ou refaz às pressas os rounds desde o primeiro.

    DZ ACAD 7/13 Chalet round 9: alguém caiu, todos saíram, e o "WON ROUND 9" de 1727 s veio da saída; o lobby em 1772 s, o
    jogo novo abriu em 2-0 (os rounds 7 e 8) aos 2081 s, em 4 telas, e o round acabou aos 2324 s. O round 7 refeito não tem
    essa prova (a abertura do round 1 não mostra placar): ele continua com a do feed (``killfeed._from_redone``)."""
    if ea.round_no is None or (ea.round_no + 1) in a.intro_rounds:
        return False
    if eb.round_no != min(e.round_no for e in b.rounds if not e.placeholder):
        return False
    scores = a.scores + b.scores
    opening = _recreated_opening(eb.round_no, ea.t_end, eb.t_start, lobbies, scores)
    since = max((t for t in lobbies or [] if ea.t_end <= t <= eb.t_start), default=math.inf)
    if not opening or opening[0].t < since:              # (outro lobby depois da abertura: aquele jogo também foi largado)
        return False
    return not any(since < o.t < opening[0].t and o.us + o.them < eb.round_no - 1 for o in scores)


def _not_the_game(b: MatchMap) -> bool:
    """Depois do lobby, um banner só e nenhuma tela "ROUND N" do jogo (nem a do
    round dele, antes, nem a do seguinte, depois): não é o jogo recriado, é o
    vídeo da partida assistido depois de sair (SR 8/31, Fortress: remake
    desistido no lobby, e o "WON ROUND 1" era o vídeo da própria partida). Ao
    vivo a tela "ROUND N" quase sempre aparece (faltou dos dois lados em 6 de
    956 banners das lives conferidas)."""
    real = [e for e in b.rounds if not e.placeholder]
    if len(real) != 1:
        return False
    n = real[0].round_no
    return n not in b.intro_rounds and n + 1 not in b.intro_rounds


def _merge_half_remake(a: MatchMap, b: MatchMap, max_rounds: int, lobbies: list[float] | None,
                       a_end: float, b_start: float) -> MatchMap:
    half = max_rounds // 2
    played = len(a.rounds)
    # O último round antes do remake pode ser falso (saída dos jogadores): se não
    # veio a tela do round seguinte e o jogo novo jogou esse round, vale o novo.
    # Mas se o placar do jogo novo mostra que ele foi refeito, era verdadeiro.
    _, _, redone = _reenacted(a.rounds[half:], _new_game_scores(a, b, a_end))
    last_followed = (played + 1) in a.intro_rounds or half + redone >= played
    by_game = {e.round_no: e for e in b.rounds}
    rounds = list(a.rounds[:half])
    discarded = list(a.discarded) + list(b.discarded)
    first_new = None
    for pos in range(half + 1, max(played, half + max(by_game, default=0)) + 1):
        ea = a.rounds[pos - 1] if pos <= played else None
        eb = by_game.get(pos - half)
        eb_real = eb is not None and not eb.placeholder
        use_b = (ea is None or ea.placeholder and eb_real
                 or (pos == played and not last_followed and eb_real))
        if not use_b:
            rounds.append(ea)
            if eb_real:
                eb.notes.insert(0, f"round {pos} refeito no remake (no jogo novo: round {pos - half}); "
                                   "vale o resultado original")
                eb.redone = pos if pos == played else None
                if eb.redone is not None and ea.result == eb.result and _reopened(a, b, ea, eb, lobbies):
                    eb.replayed = True
                    eb.notes.insert(1, f"o jogo novo abriu com o placar de antes do round {pos}: ele foi jogado de novo, e "
                                       "do original só vale o resultado, igual nos dois (o link é o do refeito, e as "
                                       "kills e a bomb também, se o feed dele foi lido)")
                discarded.append(eb)
            continue
        replaces_fake = ea is not None and not ea.placeholder
        if replaces_fake:
            ea.notes.append("descartado: round falso da saída dos jogadores para o remake "
                            f"(o round {pos} foi jogado no jogo recriado)")
            discarded.append(ea)
        if eb is None:
            eb = missing_round(a.number, pos - half, b_start)
        _in_the_vod(eb)
        eb.notes.append(f"depois do remake (no jogo novo: round {eb.round_no})")
        eb.round_no = pos
        rounds.append(eb)
        if first_new is None and (pos > played or replaces_fake):
            first_new = eb
    if first_new is not None:
        unseen = "" if lobby_between(lobbies, a_end, b_start) else " (o lobby não foi encontrado no vídeo: pelo placar)"
        first_new.notes.insert(0, f"REMAKE: a partida foi recriada só com a 2ª metade (o jogo novo refez os "
                                  f"rounds {half + 1}-{played} e seguiu daqui)"
                                  + (_lobby_note(lobbies, a_end, b_start) or unseen))
        mismatch = _recreated_mismatch(a.rounds[half:], _new_game_scores(a, b, a_end))
        if mismatch:
            first_new.notes.insert(1, mismatch)
    _score_states(rounds)
    intro_times = dict(a.intro_times)
    intro_times.update({half + n: t for n, t in b.intro_times.items() if half + n > played})
    return MatchMap(a.number, rounds, a.name, True, discarded, a.intro_rounds, intro_times,
                    scores=a.scores + b.scores)


def _merge_maps(a: MatchMap, b: MatchMap, max_rounds: int, lobbies: list[float] | None = None) -> MatchMap:
    real_a = [e for e in a.rounds if not e.placeholder]
    real_b = [e for e in b.rounds if not e.placeholder]
    first_b = real_b[0].round_no if real_b else 1
    a_end = real_a[-1].t_end if real_a else (a.rounds[-1].t_end if a.rounds else 0.0)
    b_start = real_b[0].t_start if real_b else (b.rounds[0].t_start if b.rounds else a_end)
    left = lobby_between(lobbies, a_end, b_start)
    if lobbies is not None and left and _not_the_game(b):
        ev = real_b[0]
        ev.notes.insert(0, f"ignorado: depois do lobby, só este \"ROUND {ev.round_no}\" e nenhuma tela "
                           "\"ROUND N\" do jogo (nem antes, nem depois): vídeo da partida assistido depois "
                           "de sair, não é remake")
        return MatchMap(a.number, a.rounds, a.name, a.remake, a.discarded + b.discarded + [ev],
                        a.intro_rounds, a.intro_times, scores=a.scores)
    if lobbies is not None and (_half_remake if left else _half_remake_unseen)(a, b, max_rounds, a_end):
        return _merge_half_remake(a, b, max_rounds, lobbies, a_end, b_start)
    if first_b > 1 and not (lobbies is not None and left):
        # Mesma partida separada por engano: fica com o round lido de verdade em cada posição.
        merged = []
        for n in range(1, max(len(a.rounds), len(b.rounds)) + 1):
            ea = a.rounds[n - 1] if n <= len(a.rounds) else None
            eb = b.rounds[n - 1] if n <= len(b.rounds) else None
            merged.append(ea if ea is not None and (not ea.placeholder or eb is None or eb.placeholder) else eb)
        real_b[0].notes.append("partida tinha sido separada por engano; juntada (mesmo mapa)")
        _warn_left_out(merged, [e for e in real_b if e is not merged[e.round_no - 1]], max_rounds)
        return MatchMap(a.number, merged, a.name, a.remake or b.remake, a.discarded + b.discarded,
                        a.intro_rounds | b.intro_rounds, {**a.intro_times, **b.intro_times},
                        scores=a.scores + b.scores)

    # Remake. Às vezes a saída dos jogadores gera um "WON/LOST ROUND N" falso, e
    # se existir é sempre o round imediatamente antes do remake. Um round
    # verdadeiro é seguido pela tela do round seguinte; o falso não (todo mundo
    # saiu). Só descarta com as duas evidências: sem essa tela E o mapa passaria
    # do máximo de rounds.
    kept = list(a.rounds)
    discarded = list(a.discarded)
    resumes = lobbies is not None and left and _resumes_with_any_score(a, b, max_rounds)
    new_rounds = b.rounds[first_b - 1:] if resumes else b.rounds
    if kept:
        last = kept[-1]
        followed = (last.round_no + 1) in a.intro_rounds
        too_many = len(kept) + len(new_rounds) > max_rounds
        if followed:
            last.notes.append("último round antes do remake: a partida seguiu depois dele (round válido)")
            if too_many:
                last.notes.append(f"mapa ficou com {len(kept) + len(new_rounds)} rounds: conferir o remake")
        elif too_many and left:
            dropped = kept.pop()
            dropped.notes.append(
                "descartado: round falso da saída dos jogadores para o remake "
                f"(não apareceu a tela do round seguinte e o mapa passaria de {max_rounds} rounds)")
            discarded.append(dropped)
        else:
            last.notes.append("último round antes do remake: pode ter sido gerado pela saída dos jogadores "
                              "(não apareceu a tela do round seguinte), conferir")
    # Recriado com um placar qualquer: o 1º round do jogo novo é o seguinte da partida.
    offset = len(kept) - (first_b - 1 if resumes else 0)
    for ev in new_rounds:
        game_no = ev.round_no
        ev.round_no = offset + game_no
        _in_the_vod(ev)
        ev.notes.append(f"depois do remake (no jogo: round {game_no})")
    if new_rounds:
        if resumes:
            new_rounds[0].notes.insert(0, f"REMAKE: a partida foi recriada aqui com outro placar (o jogo novo "
                                          f"voltou no round {first_b}); a partida segue do round "
                                          f"{new_rounds[0].round_no}" + _lobby_note(lobbies, a_end, b_start))
        elif left:
            new_rounds[0].notes.insert(0, "REMAKE: a partida foi recriada aqui" + _lobby_note(lobbies, a_end, b_start))
        else:
            new_rounds[0].notes.insert(0, "REMAKE: a partida foi recriada aqui (o mesmo mapa recomeçou do round 1, "
                                          "mas o lobby não foi encontrado no vídeo: conferir)")
    rounds = kept + new_rounds
    if len(rounds) > max_rounds:
        rounds[-1].notes.append(f"mapa ficou com {len(rounds)} rounds (máximo {max_rounds}): conferir o remake")
    # Placar do mapa inteiro (o do jogo recomeça do 0-0 no remake).
    _score_states(rounds)
    intro_times = dict(a.intro_times)
    intro_times.update({offset + n: t for n, t in b.intro_times.items()})
    return MatchMap(a.number, rounds, a.name, True, discarded + b.discarded, a.intro_rounds, intro_times,
                    scores=a.scores + b.scores)


def last_banner_windows(maps: list[MatchMap], max_round_seconds: float = 330.0,
                        max_rounds: int = 12) -> list[tuple[float, float]]:
    """Trechos depois do último round de cada mapa onde o banner do round
    seguinte pode ter escapado: a tela do round seguinte apareceu, ou o mapa
    acabou perto do total, mas antes. No último round, quem sai da partida logo
    depois do banner tira a tela da grade: o banner pode ficar uma fração de
    segundo na tela (Arial 7/10, Kafe: 0,13 s, numa tela só). Esses trechos são
    reanalisados com muito mais quadros por segundo."""
    windows = []
    for match in maps:
        rounds = match.rounds
        nxt = len(rounds) + 1
        last_real = max((e.t_end for e in rounds if not e.placeholder), default=None)
        if nxt <= max_rounds and nxt in match.intro_times and (
                last_real is None or match.intro_times[nxt] > last_real):
            t_intro = match.intro_times[nxt]
            windows.append((t_intro, t_intro + max_round_seconds))
        elif max_rounds - MAX_ROUNDS_FROM_SCORE < nxt <= max_rounds and last_real is not None:
            # Mapa que acabou perto do total, mas antes: o último banner pode ter
            # aparecido numa tela só (os outros já tinham saído da partida).
            later = [e.t_start for m in maps if m is not match for e in m.rounds
                     if not e.placeholder and e.t_start > last_real]
            hi = min([last_real + max_round_seconds] + [t - 3 for t in later])
            if hi > last_real + 10:
                windows.append((last_real + 10, hi))
    return windows


def gap_windows(
    maps: list[MatchMap], video_start: float, max_round_seconds: float = 330.0, max_rounds: int = 12
) -> list[tuple[float, float]]:
    """Trechos do vídeo a reanalisar: rounds ainda em dúvida.

    Para round cujo banner não apareceu, o trecho vai do round anterior ao
    seguinte (``max_round_seconds`` é um teto generoso para a duração de um
    round). Para banner lido mas sem resultado, os segundos em volta dele
    (onde também aparece o placar). E depois do último round de um mapa, se a
    tela do round seguinte apareceu: o banner dele pode ter escapado.
    """
    windows = last_banner_windows(maps, max_round_seconds, max_rounds)
    prev_map_end = video_start
    for match in maps:
        rounds = match.rounds
        i = 0
        while i < len(rounds):
            ev = rounds[i]
            if ev.result != UNKNOWN:
                # Sem banner, mas decidido pelo placar: o banner apareceu pouco antes da
                # tela "ROUND N+1" (trecho curto; dá a imagem e o momento do round).
                if ev.placeholder and not ev.before_recording and i + 2 in match.intro_times:
                    t_intro = match.intro_times[i + 2]
                    windows.append((t_intro - BANNER_BEFORE_INTRO_S, t_intro - 2))
                i += 1
                continue
            if not ev.placeholder:
                windows.append((ev.t_start - 5, ev.t_end + 45))
                i += 1
                continue
            j = i
            while j < len(rounds) and rounds[j].placeholder and rounds[j].result == UNKNOWN:
                j += 1
            count = j - i
            before = rounds[i - 1] if i > 0 else None
            after = rounds[j] if j < len(rounds) else None
            lo = before.t_end + 10 if before else prev_map_end
            hi = after.t_start - 3 if after else lo + max_round_seconds * count
            lo = max(lo, hi - max_round_seconds * (count + 1))
            if hi > lo:
                windows.append((lo, hi))
            i = j
        real = [e for e in rounds if not e.placeholder]
        if real:
            prev_map_end = real[-1].t_end + 10
    windows.sort()
    merged: list[tuple[float, float]] = []
    for lo, hi in windows:
        if merged and lo <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
        else:
            merged.append((lo, hi))
    return merged
