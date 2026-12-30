"""O nome do adversário em cada kill e em cada morte de uma live, depois de tudo decidido (``oponente.KEY``).

Na grade, junta o que o próprio vídeo mostra, e só ele (nenhum nome vem de fora nem de outro vídeo):

1. o KILL FEED manda (``nomegrade``): ele descobre os 5 nomes e diz qual deles está em cada linha;
2. o LOBBY de antes do mapa (``lobbynomes``), com letra bem maior, dá a grafia quando mostra os 5 confirmados e a imagem do kill
   feed concorda com ela;
3. o TAB (``tabnomes``) é a segunda prova de quem é o nome, e escolhe entre duas letras que o kill feed não separa (menos i, l
   e I, que nele também são o mesmo desenho). No mapa em que ele foi visto, o nome que não está lá não sai.

A letra que nada disso decide sai como foi mais bem lida: o jogador tem o mesmo nome na live inteira, e é isso que conta.

O resultado vai para as leituras (``kills[oponente.KEY]``) com as linhas do feed de cada lance: a refação põe os mesmos nomes sem
ler nada de novo. Um erro aqui deixa os nomes em "?" e o resto da live como está.
"""

from __future__ import annotations

import time

import numpy as np

from . import nomegrade, nomeunica, oponente, releitura, tabnomes
from .lobbynomes import from_readings
from .nomegrade import UNKNOWN

READER = 2                    # muda quando a leitura dos nomes muda: as lives já rodadas são lidas de novo
STEPS = 26                    # os passos de uma leitura comum, para o andamento
CROPS = ("recortes", "linha", "tela", "pos")
TAB_GAP = .10                 # a grafia que o TAB prefere por isto ganha da outra
TAB_BLIND = set("ilI")        # ... e as letras que ele não separa
MAX_SPENT_S = 100.            # o lobby, o TAB achado e o kill feed já levaram isto: o TAB não é lido (a soma fica em uns 2 minutos)
FIRST_ROUND_S = 240.          # o TAB do 1º round é até isto antes do banner do fim dele


def lobby_names(data: dict | None) -> list[str]:
    """Os nicks do lobby (``leituras["lobby_nomes"]``) que valem como grafia: os dos mapas com os 5 confirmados."""
    found = from_readings(data)
    return list(dict.fromkeys(n for number in sorted(found) if found[number].complete for n in found[number].names))


def lobby_five(data: dict | None) -> list[str]:
    """Os 5 adversários que o lobby mostrou, para fechar a lista do kill feed (``nomegrade.closed``); [] sem os 5, ou se eles mudam de
    um mapa para outro. Também vale o mapa com 4 confirmados e o 5º lido de um jeito só."""
    found = from_readings(data)
    sets = [m.names for m in found.values() if m.complete] or [
        m.names for m in found.values() if len(m.names) == nomegrade.TEAM and sum(m.sure) >= nomegrade.TEAM - 1]
    return list(sets[0]) if sets and all(set(x) == set(sets[0]) for x in sets) else []


def read(maps, kills: dict, crops: dict, lobby: dict | None = None, tabs: dict | None = None, tell=None, *,
         reread: bool = False) -> dict:
    """Lê os nomes dos lances que esperam por eles (``oponente.asked``). ``crops``: os do kills_linhas.npz; ``tabs``: os do
    tab_grade.npz; ``tell(de 0 a 1)``: o andamento, e pode levantar uma exceção para parar. Devolve o que vai para
    ``kills[oponente.KEY]`` (``oponente.fill``) e, com ``tabs``, põe em ``kills[tabnomes.KEY]`` os nicks do TAB. ``reread``
    (a análise): põe também em ``kills[releitura.KEY]`` o feed relido linha por linha com os nomes achados, para a conferência.

    Na live de uma tela só o OCR já disse quem é cada um: aqui só entra a sigla do time (``nomeunica``)."""
    t0, step = time.time(), 0
    if "ocr" in kills:
        found = nomeunica.names(kills, crops)
        return {"leitor": READER, "grafias": found, "tempo": round(time.time() - t0, 1)}

    def count() -> None:
        nonlocal step
        step += 1
        if tell is not None:
            tell(min(.97, step / STEPS))

    lines, events = oponente.Lines(kills), []
    for game, ev, i in oponente.asked(maps):
        m = ev.kills.moments[i]
        born = min((line.birth for line in m.opponent.lines), default=m.t)      # (a hora do momento já vem com consertos do relógio)
        events.append(nomegrade.Event(oponente.KINDS[m.kind], m.who, game, ev.round_no, born, lines.of(m.opponent),
                                      not any(getattr(line, "unteaching", False) for line in m.opponent.lines)))
    events = [e for e in events if e.who in nomegrade.OURS]
    feed = nomegrade.Feed(*(np.asarray(crops[k]) for k in CROPS), np.array([d["t"] for d in kills["linhas"]], float))
    got = nomegrade.read(feed, events, tell=count)
    # a grafia: a do lobby, se a imagem a aceita; senão a do kill feed, com as letras em dúvida
    five = lobby_five(lobby)
    lobby_has = nomegrade.with_list(got.reader, got.names, got.found, lobby_names(lobby) or five)
    five, lobby_has = nomegrade.closed(got, feed, five, lobby_has) if got.names else ([], lobby_has)
    spelled = {n: (nomegrade.written(lobby_has[n]), []) if n in lobby_has else (nomegrade.written(n), nomegrade.unsure(n, got.found[n].spelled))
               for n in got.names}
    good = {n: got.ok[n] or n in lobby_has for n in got.names}
    absent: set[tuple[int, str]] = set()
    spent = time.time() - t0 + sum(float((d or {}).get(k) or 0) for d, k in ((lobby, "segundos"), (kills.get("tab_grade"), "tempo")))
    if tabs and kills.get("tab_grade") and spent > MAX_SPENT_S:
        kills[tabnomes.KEY] = {**tabnomes.live_names(kills["tab_grade"], None), "erro": f"sem tempo: já tinham ido {spent:.0f} s"}
    elif tabs and kills.get("tab_grade"):
        tries = [t for text, doubts in spelled.values() for t in (text, *(d.other(text, x) for d in doubts for x in d.others))]
        seen = kills[tabnomes.KEY] = tabnomes.live_names(kills["tab_grade"], tabs, tries, [text for text, _ in spelled.values()])
        spelled = {n: _by_tab(seen, *x) for n, x in spelled.items()}
        absent = {(game, n) for game, match in enumerate(maps) for n, (text, _) in spelled.items()
                  if _absent(seen, kills["tab_grade"], match, text)}
    got.read_short(feed, good)              # (depois do TAB: o tempo daqui não conta no limite dele)
    out = {n: nomegrade.with_doubts(text, doubts) for n, (text, doubts) in spelled.items()}
    if five != got.names:                   # (a lista do lobby fecha a do kill feed: os lances sem nome são lidos de novo com ela)
        new = [n for n in five if n not in got.names]
        good, out = good | dict.fromkeys(new, True), out | {n: nomegrade.written(n) for n in new}
        got.read_left(feed, five, good, lobby_has)
    names, notes = got.lines(good)
    plays = []
    for e, n in zip(events, names):
        if (e.game, n) in absent:
            n, notes["fora do TAB"] = UNKNOWN, notes.get("fora do TAB", 0) + 1
        plays.append([e.game, e.round_no, e.kind, e.who, [i for _, i in e.lines], out.get(n, n)])
    if reread:
        kills[releitura.KEY] = releitura.of_video(maps, got, crops, kills["linhas"], out, {i for p in plays for i in p[4]},
                                                  five)
    return {"leitor": READER, "nomes": list(dict.fromkeys(out[n] for n in out if good[n])),
            "mal_lidos": [out[n] for n in got.names if not good[n] and n in five], "lances": plays,
            "regras": notes, "lobby": sorted(out[n] for n in lobby_has), "motivo": got.why,
            "tempo": round(time.time() - t0, 1)}


def nothing(why: str) -> dict:
    """O que fica nas leituras quando nada foi lido: tudo "?"."""
    return {"leitor": READER, "nomes": [], "mal_lidos": [], "lances": [], "regras": {}, "lobby": [], "motivo": why, "tempo": 0.0}


def _by_tab(seen: dict, text: str, doubts: list) -> tuple[str, list]:
    """A grafia com as letras em dúvida que o TAB decide: as do jogador que ele confirma que é o ``text``."""
    if (seen.get("provas", {}).get(text) or {}).get("prova") is not True:
        return text, doubts
    player = next((p for p in seen["jogadores"] if p["jogador"] == seen["provas"][text]["jogador"]), {})
    gaps, left, now = dict(player.get("candidatos", ())), [], text
    for d in doubts:
        options = {t: gaps.get(t) for t in (text, *(d.other(text, x) for x in d.others))}
        if set(text[d.at:d.at + d.size]).union(*d.others) & TAB_BLIND or None in options.values():
            left.append(d)
            continue
        first, second = sorted(options, key=options.get)[:2]
        if options[second] - options[first] < TAB_GAP:
            left.append(d)
        elif first != text:
            if len(first) != len(text):                  # (as outras dúvidas mudariam de lugar)
                left.append(d)
            else:
                now = now[:d.at] + first[d.at:d.at + d.size] + now[d.at + d.size:]
    return now, left


def _absent(seen: dict, grid: dict, match, text: str) -> bool:
    """O TAB mostrou os 5 adversários da partida, e nenhuma linha dele parece com o nome?"""
    real = [ev for ev in match.rounds if not ev.placeholder]
    if not real or (seen.get("provas", {}).get(text) or {}).get("prova") is not False:
        return False
    lo, hi = min(ev.t_start for ev in real) - FIRST_ROUND_S, max(ev.t_end for ev in real)
    return len(tabnomes.in_span(seen, grid["aberturas"], lo, hi)) == nomegrade.TEAM


def summary(read: dict | None) -> str:
    if not read:
        return "não lidos"
    if "grafias" in read:
        return f"{', '.join(read['grafias'].values()) or 'nenhum com a sigla'} ({read['tempo']:.0f} s)"
    if read["motivo"]:
        return f"não lidos ({read['motivo']})"
    named = {kind: [x[5] != UNKNOWN for x in read["lances"] if x[2] == kind] for kind in ("kill", "morte")}
    text = (f"{', '.join(read['nomes']) or 'nenhum'}; com nome {sum(named['kill'])} de {len(named['kill'])} kills e "
            f"{sum(named['morte'])} de {len(named['morte'])} mortes")
    if read["mal_lidos"]:
        text += f"; mal lidos, ficam \"?\": {len(read['mal_lidos'])}"
    if read["lobby"]:
        text += f"; escritos como no lobby: {', '.join(read['lobby'])}"
    return f"{text} ({read['tempo']:.0f} s)"
