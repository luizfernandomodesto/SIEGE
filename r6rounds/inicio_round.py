"""O começo de cada round no vídeo, para o link da planilha ("Link do round").

A regra é a da planilha de links que o analista já usa: o link abre no começo do round ou um
pouco antes, nunca depois. Usa só o que a análise já leu (nada é procurado de novo no vídeo) e não
entra em nenhuma decisão de round, ban ou kill.

Para cada round, na ordem:

1. A tela "ROUND N" (o placar que abre o round, antes da escolha de operador), 1 s antes da
   primeira leitura dela. É o caso de quase todos os rounds a partir do 2.
2. A fase de ban: no round 1 (e no primeiro round de um jogo recriado) o jogo não mostra essa tela,
   mas mostra os bans. A primeira revelação vem uns 25 a 30 s depois de o round começar.
3. O fim do round anterior: a tela "ROUND N" vem 8 a 14 s depois do banner dele.
4. Sem nada disso, a última vez que as telas mostraram o lobby com os dois times antes do round 1 (``lobby_nomes``, nas leituras
   desde a 0.17.56).
5. Sem ela também: o fim do round menos o que um round dura no máximo, nunca antes do fim do mapa
   anterior nem do lobby do jogo novo.

O começo que cai antes de a grade aparecer no vídeo pela primeira vez vai para lá (``_first_grid``, 0.17.67): o que a gravação mostra
antes dela é a área de trabalho de quem grava.

A partida que foi abandonada e refeita não conta: do que veio antes do último lobby, ou da ação que começou e não chegou ao
banner (o relógio do round, desde a 0.17.53: ``_abandoned``), nada vale: nem a tela "ROUND N", nem os bans, nem o começo do vídeo.

Medido nas lives de treino (os números de cada constante estão do lado dela).
"""

from __future__ import annotations

import copy
import csv
import math
import re
from pathlib import Path

from .relogio import ACTION_S, END, LAG_MAX_S, PREP_MAX_S, T0, T1, TILE, TOP

# A mesma tela é lida em várias telas da grade e em quadros seguidos: leituras a menos disso são a
# mesma. (Um jogo recriado mostra a tela de novo, mas nunca antes de 90 s.)
SAME_SCREEN_S = 30.0
# Um pouco antes da primeira leitura da tela "ROUND N"
BEFORE_SCREEN_S = 1.0
# Fim do banner -> tela "ROUND N" do round seguinte: 8,5 s ou mais em 99% de 3.221 rounds (metade
# deles, 11 s)
AFTER_BANNER_S = 8.0
# 1ª revelação de ban -> começo do round, antes dela. No round 1 as marcas do analista mais
# adiantadas ficam todas de 25 a 30 s antes da revelação. Nos rounds 4, 7 e 10, a tela "ROUND N" vem
# de 19 a 25 s antes.
REVEAL_NEW_GAME_S = 30.0
REVEAL_S = 25.0
# Nos rounds 1 e 7 são duas revelações, a segunda uns 20 a 25 s depois. Se só uma foi vista, pode ser
# a segunda: o link vai mais para trás.
SECOND_REVEAL_S = 20.0
# Revelações mais separadas que isso são de duas fases de ban (o jogo foi recriado): vale a última
SAME_BANS_S = 100.0
# Da 1ª revelação ao banner do round passam no mínimo 146 s: mais perto disso é outra coisa
REVEAL_MIN_S = 100.0
# Do começo ao banner, um round quase nunca dura mais que isso sem pausa (95% levam até 300 s); o
# primeiro de um jogo é mais longo (duas revelações, espera pelos jogadores)
LONGEST_ROUND_S = 330.0
LONGEST_FIRST_S = 360.0
# Primeiro round do vídeo sem nenhuma revelação nem lobby: a gravação começou com o round andando. Com
# o banner até aqui, o link é o do começo do vídeo.
RUNNING_AT_START_S = 600.0
# No rounds.csv só há o segundo do começo do banner: a tela "ROUND N" vem uns 11 a 14 s depois dele
AFTER_BANNER_START_S = 10.0
# O mesmo round no rounds.csv e nas leituras refeitas: banners a no máximo isso um do outro
SAME_BANNER_S = 15.0

# A última vez que as telas mostraram o lobby com os dois times -> começo do round 1: em 21 rounds 1 de treino, de 12 s antes a
# 3 s depois dele em 19, e 21 e 92 s antes nos outros 2 (as telas saíram do vídeo com o lobby ainda aberto)
LOBBY_S = 4.0

# --- O relógio do round, medido em 949 rounds de 27 lives de treino -------------------------------------------------------
# O ban e a escolha de operador contam 10, 15 ou 20 s; o relógio visto só de 6 s para baixo é o da volta de uma pausa
PICK_TOP_S = (7.0, 20.0)
# A escolha de operador pode contar 30 s (Tryout 5/5, a live inteira): dronagem (45 s) com certeza, só o relógio acima disso
LONG_PICK_S = 30.0
# Do começo da ação ao banner, no máximo 214 s (os 3:00 e mais 0:45 do desativador)
ACTION_MAX_S = 240.0
# O relógio que voltou para cima pelo menos isto é o de outra partida; o que continuou de onde estava foi só uma pausa
CLOCK_BACK_S = 10.0
# O relógio do 1º ban chega a 0:00 uns 26 s depois de o round 1 começar (a abertura do mapa, "ROUND 1" e os 15 s dele), e a
# revelação vem 2 a 3 s depois. Numa pausa, ela só vem quando a pausa acaba: no WC 22/5 Fortress, 52 s depois
BAN_CLOCK_S = 26.0


def set_seen(maps, data: dict) -> None:
    """Põe em cada mapa o que só o link usa das leituras (``readings``): os trechos do relógio do round, quando cada tela
    mostrou o lobby com os dois times e quando a grade apareceu no vídeo."""
    rooms = (data.get("lobby_nomes") or {}).get("mapas") or []
    seen = sorted({(s["t"], s["tela"]) for room in rooms for s in room.get("telas") or []})
    kills = data.get("kills") or {}
    grid = _grid_from(kills.get("presenca"))
    for match in maps:
        match.clocks, match.rooms = kills.get("relogio") or [], seen
        match.grid_from = grid


def _grid_from(presence) -> float | None:
    """A primeira vez que duas telas foram lidas ao mesmo tempo: a grade entrou no vídeo. ``presence``: [tela, de quando, até quando]
    de cada trecho em que ela foi lida (``kills["presenca"]``). None na live de uma tela só, e na leitura sem isso."""
    spans = [(t0, t1, tile) for tile, t0, t1 in presence or ()]
    return min((t for t, _, tile in spans if any(a <= t <= b and other != tile for a, b, other in spans)), default=None)


def _real(rounds) -> list:
    return [ev for ev in rounds if not ev.placeholder and not ev.before_recording]


def _screen(match, n: int, lo: float, hi: float, new_game: bool) -> float | None:
    """A primeira leitura da tela de abertura do round ``n`` entre ``lo`` e ``hi``."""
    seen = sorted(o.t for o in match.scores if o.kind == "intro" and lo < o.t < hi)
    last = match.intro_times.get(n)
    if last is None or not lo < last < hi:
        # no jogo recriado o número da tela é o do jogo novo: vale a última antes do banner
        if not new_game or not seen:
            return None
        last = seen[-1]
    first = last
    for t in reversed([t for t in seen if t <= last]):
        if last - t > SAME_SCREEN_S:
            break
        first = t
    return first


def _ban_phase(match, n: int, lo: float, hi: float, new_game: bool) -> float | None:
    """O começo do round pela última fase de ban entre ``lo`` e ``hi`` (None se não foi vista)."""
    from .bans import BAN_PHASES, stuck_reveals

    if not new_game and n not in BAN_PHASES:
        return None             # os bans são os de um round sem banner antes deste
    items = sorted((r for r in match.reveals if lo < r.t < hi - REVEAL_MIN_S), key=lambda r: r.t)
    stuck = stuck_reveals(items)
    first: dict[tuple, float] = {}
    last = None
    for r in items:
        if (r.ours, r.theirs) in stuck:
            continue
        if last is not None and r.t - last > SAME_BANS_S:
            first = {}
        first.setdefault((r.ours, r.theirs), r.t)
        last = r.t
    if not first:
        return None
    start = min(first.values())
    before = REVEAL_NEW_GAME_S if new_game else REVEAL_S
    if (new_game or n == 7) and max(first.values()) - start < SECOND_REVEAL_S / 2:
        before += SECOND_REVEAL_S
    clock = _ban_clock(match, lo, start) if new_game else None
    return start - before if clock is None else min(start - before, max(clock - BAN_CLOCK_S, lo))


def _ban_clock(match, lo: float, reveal: float) -> float | None:
    """Quando o relógio do primeiro ban depois de ``lo`` chegaria a 0:00, se a contagem dele começou antes da 1ª revelação
    (``reveal``); None se não foi lido. Os bans de outra partida ficam mais longe que SAME_BANS_S dela.

    A pausa na fase de ban atrasa a revelação, e não o relógio que já andava: o link ia para o meio dos bans (WC 22/5 Fortress, FaZe
    3/5 Chalet e Tryout 5/5 Border, de 41 a 54 s de pausa)."""
    need = min(2, len({s[TILE] for s in match.clocks}))
    ends = sorted((s[END], s[TILE]) for s in match.clocks
                  if lo < s[T0] and reveal - SAME_BANS_S <= s[T0] and s[END] <= reveal and s[TOP] <= PICK_TOP_S[1])
    for end, _ in ends:
        if len({tile for other, tile in ends if end <= other <= end + LAG_MAX_S}) >= need:
            return end
    return None


def _abandoned(match, lo: float, hi: float) -> float | None:
    """A última leitura do relógio da partida abandonada entre ``lo`` e o banner ``hi``, pelos trechos do relógio (na ação, ele
    chega a 0:00 ``ACTION_S`` depois de ela começar); None se nenhuma foi abandonada, ou se não dá para saber.

    A partida foi refeita, mesmo sem o lobby no vídeo, se a ação começou de novo, com o relógio lá em cima (C9 2/12 Labs: uma
    ação em 0:37, outra em 4:11 e o banner do round 1 em 6:21), ou se depois da dronagem veio a escolha outra vez. O relógio
    que só parou (uma pausa) continua de onde estava. Em 949 rounds de 27 lives de treino, só saem assim os refeitos de
    verdade e o par de rounds sem o banner no meio (``_start``).

    A escolha de operador pode contar 30 s: com o corte da dronagem em 20 s, a do Tryout 5/5 passava por dronagem, e a repescagem de 20 s
    depois dela (ou a volta de uma pausa) por outra escolha, em 5 rounds que nunca foram refeitos (LONG_PICK_S)."""
    need = min(2, len({s[TILE] for s in match.clocks}))      # (na grade, uma tela sozinha pode ser um vídeo de outra partida)
    found: list[list] = []                                   # [começo da ação, 1ª leitura, última leitura, telas]
    for start, t0, t1, tile in sorted((s[END] - ACTION_S, s[T0], s[T1], s[TILE]) for s in match.clocks if s[TOP] > PREP_MAX_S):
        if not lo < start < hi:
            continue
        if found and start - found[-1][0] <= LAG_MAX_S:
            found[-1][1:] = min(found[-1][1], t0), max(found[-1][2], t1), found[-1][3] | {tile}
        else:
            found.append([start, t0, t1, {tile}])
    found = [x for x in found if len(x[3]) >= need]
    if not found or hi - found[-1][0] > ACTION_MAX_S:        # (acabou muito antes do banner: a que valeu não foi lida)
        return None
    action, over = found[0][0], None
    for old, new in zip(found, found[1:]):
        if old[2] > new[1]:                                  # as duas ao mesmo tempo: uma é de outra partida, e não se sabe qual
            return None
        if (old[2] - old[0]) - (new[1] - new[0]) >= CLOCK_BACK_S:
            action, over = new[0], old[2]
    lo = lo if over is None else over
    before = [s for s in match.clocks if lo < s[T0] and s[END] < action - LAG_MAX_S]
    drone = [s for s in before if LONG_PICK_S < s[TOP] <= PREP_MAX_S]
    if len({s[TILE] for s in drone}) >= need:
        end = max(s[T1] for s in drone)
        if any(s[T0] > end and PICK_TOP_S[0] <= s[TOP] <= PICK_TOP_S[1] for s in before):
            over = end
    return over


def _last_play(match, n: int, lo: float, hi: float) -> float | None:
    """O último lance (kill, morte nossa, plant ou desativação) do round ``n`` entre ``lo`` e ``hi``; None sem os kills lidos."""
    kills = getattr(match.rounds[n - 1], "kills", None) if n else None
    return max((m.t for m in getattr(kills, "moments", None) or () if m.t is not None and lo < m.t < hi), default=None)


def _first_grid(match, start: float, hi: float | None) -> float:
    """``start``, ou a hora em que a grade entrou no vídeo, se ele cai antes dela: até ali a gravação mostrava a área de trabalho (os
    links dos rounds 1 das 4 lives de treino abriam nela, de 20 a 55 s antes do jogo). Só se nada do jogo foi lido antes da grade
    (uma tela aberta grande, com o jogo nela, já é o round), e ela entrou antes do banner (``hi``)."""
    grid = match.grid_from
    if grid is None or not start < grid or hi is not None and grid >= hi:
        return start
    seen = [*(s[T0] for s in match.clocks), *(o.t for o in match.scores), *(r.t for r in match.reveals), *(t for t, _ in match.rooms)]
    return start if any(t < grid for t in seen) else grid


def _last_lobby(match, lo: float, hi: float) -> list[float]:
    """[a última vez que o lobby com os dois times foi visto entre ``lo`` e ``hi``, com a folga], ou []. Na grade, em duas telas
    pelo menos: numa só pode ser alguém que ficou nele, ou que caiu e voltou, com o round andando nas outras."""
    last = {tile: t for t, tile in match.rooms if lo < t < hi}
    need = min(2, max(len({s[TILE] for s in match.clocks}), len({tile for _, tile in match.rooms})))
    return [sorted(last.values())[-need] - LOBBY_S] if last and len(last) >= need else []


def _next_seen(match, n: int, after: float) -> tuple[float | None, int]:
    """(o próximo momento conhecido depois do começo do round ``n``, quantos rounds cabem até ele): o
    banner dele ou, se o banner não foi achado, a tela ou o banner de um round seguinte."""
    for i in range(len(match.rounds) + 2 - n):
        screen = _screen(match, n + i, after, math.inf, False) if i else None
        if screen is not None:
            return screen - BEFORE_SCREEN_S, i
        ev = match.rounds[n - 1 + i] if n - 1 + i < len(match.rounds) else None
        if ev is not None and not ev.placeholder and ev.t_start > after:
            return ev.t_start, i + 1
    return None, 0


def _played_again(match):
    """O mapa com o round refeito no remake no lugar do original, quando as kills do round são as dele
    (``killfeed._from_redone``) ou o placar prova que ele foi jogado de novo (``rounds._reopened``): do original nada
    conta, e o link é o do começo do refeito."""
    from .killfeed import _redone_rounds

    again = {i: match.discarded[k] for _, i, k in _redone_rounds([match])
             if match.discarded[k].replayed
             or getattr(match.rounds[i].kills, "redone", None) == match.discarded[k].t_start}
    if again:
        match = copy.copy(match)
        match.rounds = [again.get(i, ev) for i, ev in enumerate(match.rounds)]
    return match


def round_starts(match, prev_end: float) -> dict[int, float]:
    """Posição do round no mapa (1 a n) -> segundo do vídeo em que ele começa.

    ``prev_end``: o fim do mapa anterior (0 no primeiro do vídeo). Round jogado antes de a gravação
    começar fica de fora. Num jogo recriado (remake), vale o começo do round que contou, depois do
    lobby, e não o que foi abandonado (``_played_again``)."""
    match = _played_again(match)
    starts: dict[int, float] = {}
    end = prev_end              # o fim do último round visto antes deste
    previous = None             # o que veio antes: None (nada neste mapa), "antes da gravação", "banner", "sem banner"
    for n, ev in enumerate(match.rounds, start=1):
        if ev.before_recording:
            previous = "antes da gravação"
            continue
        # (nunca antes do round de antes, quando o começo dele também foi estimado)
        start = max(0.0, _start(match, n, ev, end, previous), starts.get(n - 1, 0.0))
        starts[n] = _first_grid(match, start, None if ev.placeholder else ev.t_start)
        if ev.placeholder:
            previous = "sem banner"
        else:
            end, previous = max(end, ev.t_end), "banner"
    return starts


def _start(match, n: int, ev, end: float, previous: str | None) -> float:
    hi, count = _next_seen(match, n, end)
    if hi is None:
        return end + AFTER_BANNER_S if previous else end
    first = previous is None
    lobbies = [t for t in match.lobbies if end < t < hi] if first or match.remake and not ev.placeholder else []
    if first:
        lobbies += _last_lobby(match, end, hi)
    # (com um round sem banner no meio, não dá para saber de qual deles é cada ação)
    over = _abandoned(match, end, hi) if count == 1 else None
    again = bool(lobbies) or over is not None and previous != "sem banner"      # a partida foi refeita antes deste round
    new_game = first or again
    lo = max([end, *lobbies, *([over] if over is not None else [])])

    bans = _ban_phase(match, n, lo, hi, new_game) if count == 1 or first else None
    screen = _screen(match, n, lo, hi, again and not first)
    if screen is not None:
        # (no jogo recriado, a tela pode ser de quem ainda estava no jogo velho: aí os bans vêm depois)
        return max(screen - BEFORE_SCREEN_S, bans if bans is not None and again else 0.0)
    after_previous = min(end + AFTER_BANNER_S, hi) if previous == "banner" and not again else None
    if bans is not None or after_previous is not None:
        return max(t for t in (bans, after_previous, end) if t is not None)
    if previous == "antes da gravação" and over is None:
        return 0.0              # o vídeo começou com este round andando (sem a tela dele)
    if first and not lobbies and over is None and end <= 0 and hi <= RUNNING_AT_START_S:
        return 0.0
    guess = hi - LONGEST_ROUND_S * count - (LONGEST_FIRST_S - LONGEST_ROUND_S if new_game else 0.0)
    # o placar ainda 0 a 0 (TAB) só aparece com o round 1 já começado
    zeros = [o.t for o in match.scores if first and n == 1 and o.us + o.them == 0 and lo < o.t < hi]
    if zeros:
        guess = min(guess, min(zeros) - REVEAL_NEW_GAME_S)
    if over is not None and previous == "sem banner":
        # (o relógio do round anterior parou no plant dele, e as últimas kills vieram depois: Cyclops 4/11 Bank round 8)
        play = _last_play(match, n - 1, over, hi)
        lo = lo if play is None else max(lo, min(play + AFTER_BANNER_S, hi))
    return max(guess, lo)


def _all_starts(maps) -> list[tuple]:
    """(mapa, ``round_starts`` dele) de cada mapa do vídeo. O fim do mapa anterior é o último banner dos outros
    mapas antes do primeiro deste (o do round refeito no remake também: ele foi jogado depois do original)."""
    out = []
    for match in maps:
        first = min((ev.t_start for ev in _real(match.rounds)), default=None)
        others = [ev.t_end for m in maps if m is not match
                  for ev in _real([*m.rounds, *(d for d in m.discarded if d.redone is not None)])]
        out.append((match, round_starts(match, max((t for t in others if first is None or t < first), default=0.0))))
    return out


def map_links(maps, source) -> dict[tuple[int, int], str]:
    """(número do mapa, posição do round) -> o link do YouTube no começo do round; "" se o vídeo não é
    do YouTube ou o round foi antes da gravação."""
    links = {(match.number, n): "" for match in maps for n in range(1, len(match.rounds) + 1)}
    if source is not None and source.video_id:
        links.update({(match.number, n): source.link_at(start)
                      for match, starts in _all_starts(maps) for n, start in starts.items()})
    return links


# --------------------------------------------------------------------------
# Pasta de resultados de uma versão sem a coluna "Link do round"
# --------------------------------------------------------------------------

_VIDEO_ID = r"[A-Za-z0-9_-]{11}"
_LOBBY_NOTE = re.compile(r"lobby no vídeo em (?:(\d+):)?(\d+):(\d\d)\)")


def folder_links(folder) -> dict[tuple[str, int], str]:
    """(nome do mapa como na planilha, round) -> o link do começo do round, numa pasta de resultados já
    pronta. Refaz os rounds pelas leituras gravadas (``leituras.json.gz``), com a mesma regra da coluna; sem
    elas, sai do ``rounds.csv``, só com os banners. Vazio se o vídeo não é do YouTube. O mapa que aparece duas
    vezes no vídeo fica de fora: pelo nome não dá para saber de qual das duas partidas é o round."""
    from .video import VideoSource

    folder = Path(folder)
    rows = _csv_rows(folder)
    video_id = _video_id(folder, rows)
    if video_id is None:
        return {}
    starts, banners = _csv_starts(rows)
    from_readings, not_there = _readings_starts(folder)
    for key in not_there - set(banners):
        starts.pop(key, None)       # (versão que ainda não via que a gravação começou no meio do mapa)
    for key, (start, banner) in from_readings.items():
        # (a versão de hoje pode numerar um round de outro jeito: aí vale o que está no rounds.csv)
        if not rows or key in starts and (key not in banners or banner is None
                                          or abs(banner - banners[key]) <= SAME_BANNER_S):
            starts[key] = start
    names: dict[str, set[int]] = {}
    for name, number, _ in starts:
        names.setdefault(name, set()).add(number)
    source = VideoSource(folder, folder.name, video_id)
    return {(name, n): source.link_at(start) for (name, _, n), start in starts.items() if len(names[name]) == 1}


def _csv_rows(folder: Path) -> list[dict]:
    try:
        with open(folder / "rounds.csv", newline="", encoding="utf-8-sig") as fh:
            return list(csv.DictReader(fh, delimiter=";"))
    except (OSError, UnicodeError, csv.Error):
        return []


def _video_id(folder: Path, rows: list[dict]) -> str | None:
    """O id do vídeo: dos links do ``rounds.csv`` ou, sem ele, do fim do nome da pasta."""
    if rows and "link" in rows[0]:
        found = (re.search(rf"[?&]v=({_VIDEO_ID})(?:&|$)", row.get("link") or "") for row in rows)
        return next((m.group(1) for m in found if m), None)
    m = re.search(rf"(?:^|_)({_VIDEO_ID})$", folder.name)
    return m.group(1) if m else None


def _map_key(name: str | None, number: int) -> str:
    from .report import sheet_map_name

    return sheet_map_name(name) or f"Mapa {number}"


def _readings_starts(folder: Path) -> tuple[dict[tuple[str, int, int], tuple[float, float | None]], set]:
    """(mapa, número do mapa, round) -> (começo, banner ou None) pelas leituras gravadas na pasta, e os rounds
    jogados antes de a gravação começar, que não estão no vídeo."""
    from . import readings

    path = folder / readings.FILE
    if not path.exists():
        return {}, set()
    try:
        # sem os kills: não mudam os rounds e são a parte demorada. Do que se leu com eles, só o relógio do round
        data = readings.load(path)
        maps = readings.replay({**data, "kills": None})
        set_seen(maps, data)
    except Exception:  # noqa: BLE001 - leituras de outra versão ou estragadas: fica o rounds.csv
        return {}, set()
    not_there = {(_map_key(match.name, match.number), match.number, n) for match in maps
                 for n, ev in enumerate(match.rounds, start=1) if ev.before_recording}
    return {(_map_key(match.name, match.number), match.number, n):
            (start, None if match.rounds[n - 1].placeholder else match.rounds[n - 1].t_start)
            for match, starts in _all_starts(maps) for n, start in starts.items()}, not_there


def _csv_starts(rows: list[dict]) -> tuple[dict, dict]:
    """O começo e o banner de cada round do ``rounds.csv``, com a chave (mapa, número do mapa, round)."""
    starts: dict[tuple[str, int, int], float] = {}
    banners: dict[tuple[str, int, int], float] = {}
    end = 0.0                       # o último banner lido (deste mapa ou do anterior)
    number, previous = None, None
    for row in rows:
        if not (row.get("mapa") or "").isdigit() or not (row.get("round") or "").isdigit():
            continue                # round descartado
        if int(row["mapa"]) != number:
            number, previous = int(row["mapa"]), None
        n, notes = int(row["round"]), row.get("observacoes") or ""
        key = (_map_key(row.get("nome_mapa"), number), number, n)
        seconds = row.get("segundos") or ""
        banner = float(seconds) if seconds.isdigit() else None
        if banner is None and "início da partida" in notes:
            previous = "antes da gravação"
            continue
        if n == 1 or "REMAKE" in notes and banner is not None:
            start = end if banner is None else max(end, banner - LONGEST_FIRST_S)
            lobby = _LOBBY_NOTE.search(notes)
            if lobby and banner is not None:
                h, m, s = (int(x or 0) for x in lobby.groups())
                start = max(start, min(h * 3600 + m * 60 + s, banner))
        elif previous == "banner":
            start = end + AFTER_BANNER_START_S
        elif previous == "antes da gravação":
            start = 0.0
        else:
            start = end if banner is None else max(end, banner - LONGEST_ROUND_S)
        starts[key] = start
        if banner is not None:
            banners[key] = end = banner
        previous = "banner" if banner is not None else "sem banner"
    return starts, banners
