"""Leituras de uma análise, gravadas junto com os resultados (``leituras.json.gz``).

São os dados que a montagem dos rounds usa: cada banner lido (segundo, tela,
número, resultado, confiança...), cada placar, e onde o lobby apareceu. Com eles
a montagem pode ser repetida sem o vídeo: cada live conferida pelo analista vira
um teste com as leituras reais dela (``tests/lives_reais``), e toda versão nova
tem que continuar dando o mesmo resultado.
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path

from .banner import Reading
from .caixapreta import KEY as BOX_KEY, box_path
from .lobbynomes import FILE as LOBBY_SHOTS_FILE, SHOTS_KEY as LOBBY_SHOTS_KEY
from .rounds import Detection, MatchMap, ScoreObs, build_rounds

FILE = "leituras.json.gz"
# Recorte do bloco de bans de cada leitura dos bans (bans.icon_block), na ordem de
# "bans" do leituras.json.gz: para testar moldes novos sem o vídeo (bans.reread).
ICONS_FILE = "bans_icones.npz"
ICONS_KEY = "bans_icones"
# Linhas do kill feed recortadas em resolução cheia (killfeed.line_crops), nas lives de uma
# tela só: para montar a leitura dessas lives sem o vídeo.
KILL_CROPS_FILE = "kills_linhas.npz"
KILL_CROPS_KEY = "kills_linhas"
KILL_CROPS_FIELDS = ("recortes", "linha", "obs", "t", "tela", "pos")
KILL_BAR_FIELDS = ("barras", "barra_linha", "barra_t")     # a partir da 0.16.5
# a segunda metade das linhas emendadas (killfeed.CROP_OBS_AGAIN), a partir da 0.17.48
KILL_AGAIN_FIELDS = ("emendas", "emenda_linha", "emenda_obs", "emenda_t")
KILL_COLOR_FIELDS = ("cores",)      # cada recorte em cores, com 1/4 do tamanho (a partir da 0.17.30)
# Faixa dos números do TAB (eliminações e mortes) de cada abertura dele, nas lives de uma tela
# só (tabkd.TabWatcher.strip_arrays): para refazer a leitura dos números sem o vídeo (tabkd.reread).
TAB_STRIPS_FILE = "tab_faixas.npz"
TAB_STRIPS_KEY = "tab_faixas"
TAB_STRIPS_FIELDS = ("faixas", "leitura", "origem")
# Recorte das duas linhas do card "WATCHING" ("WATCHING" e o nick) de cada leitura do replay do fim
# do round, nas lives de uma tela só (replaycard.ReplayWatcher.crop_arrays): para ler o nick de
# novo sem o vídeo.
REPLAY_CROPS_FILE = "replay_cartoes.npz"
REPLAY_CROPS_KEY = "replay_cartoes"
REPLAY_CROPS_FIELDS = ("cartoes", "leitura", "origem")
# ... e os da grade (replaycard.GridReplayWatcher.crop_arrays, a partir da 0.17.33): cada recorte num
# fundo preto do tamanho do maior, com o tamanho dele, e o índice em ``kills.replay_grade.leituras``
REPLAY_GRID_FIELDS = ("grade_cartoes", "grade_tamanho", "grade_leitura", "grade_origem")
# O TAB aberto numa tela da grade (tabgrade.GridTabWatcher.arrays, a partir da 0.17.56): o pedaço dos nicks do adversário
# e o dos números de cada abertura, na ordem de ``kills.tab_grade.aberturas``: para ler os nicks de novo (``tabnomes``)
TAB_GRID_FILE = "tab_grade.npz"
TAB_GRID_KEY = "tab_grade"
TAB_GRID_FIELDS = ("nicks", "numeros", "tamanhos")
# Pedaços do vídeo dos momentos que importam (``caixapreta``, a partir da 0.17.49): três vídeos pequenos num .zip, para
# ver ou ler de novo o que a leitura não guardou (e o relógio das kills das lives já rodadas, ``relogio_lives``).
FORMAT = 1


def dump(detections: list[Detection], scores: list[ScoreObs], *, max_rounds: int,
         lobbies: list[float] | None, in_lobby: list[float] | None, start: float = 0.0) -> dict:
    """As entradas da montagem dos rounds, como estão neste momento."""
    from . import __version__

    def det(d: Detection) -> dict:
        r = d.reading
        return {"t": round(d.t, 3), "tile": d.tile, "round": r.round_no, "result": r.result,
                "conf": round(r.confidence, 4), "text": r.main_text, "team": r.team_text,
                "reason": r.reason_text, "hue": None if r.glow_hue is None else round(r.glow_hue, 2),
                "how": r.how}

    def score(o: ScoreObs) -> dict:
        out = {"t": round(o.t, 3), "us": o.us, "them": o.them, "map": o.map_name, "tile": o.tile,
               "kind": o.kind, "timeline": list(o.timeline) if o.timeline else None}
        # causa de cada round pelo ícone da linha do tempo ("causas", com o W/L de cada
        # célula em "causas_wl") e nosso lado na 1ª metade ("lado"): só quando lidos
        if o.causes and o.cause_results:
            out["causas"], out["causas_wl"] = o.causes, o.cause_results
        if o.side:
            out["lado"] = o.side
        return out

    return {
        "formato": FORMAT, "versao": __version__, "max_rounds": max_rounds, "inicio": round(start, 3),
        "lobbies": None if lobbies is None else [round(t, 3) for t in lobbies],
        "lobby_com_banner": [round(t, 3) for t in in_lobby or []],
        "banners": [det(d) for d in detections],
        "placares": [score(o) for o in scores],
    }


def save(out_dir: Path, data: dict) -> Path:
    """Grava o leituras.json.gz e, se a análise leu os bans, o bans_icones.npz (e, numa
    live de uma tela só, o kills_linhas.npz)."""
    data = dict(data)
    icons = data.pop(ICONS_KEY, None)
    crops = data.pop(KILL_CROPS_KEY, None)
    strips = data.pop(TAB_STRIPS_KEY, None)
    cards = data.pop(REPLAY_CROPS_KEY, None)
    tabs = data.pop(TAB_GRID_KEY, None)
    box = data.pop(BOX_KEY, None)
    lobby = data.pop(LOBBY_SHOTS_KEY, None)
    path = Path(out_dir) / FILE
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
    icons_path = Path(out_dir) / ICONS_FILE
    if icons and len(icons["blocos"]):
        import numpy as np

        np.savez_compressed(icons_path, blocos=np.stack(icons["blocos"]).astype(np.float16),
                            meta=np.array(icons["meta"], np.float64),
                            t=np.array(icons["t"], np.float64), tela=np.array(icons["tela"], np.int32))
    elif icons_path.exists():
        icons_path.unlink()        # de uma análise anterior na mesma pasta
    crops_path = Path(out_dir) / KILL_CROPS_FILE
    if crops and len(crops["recortes"]):
        import numpy as np

        np.savez_compressed(crops_path, **{key: crops[key] for key in KILL_CROPS_FIELDS + KILL_BAR_FIELDS
                                           + KILL_AGAIN_FIELDS + KILL_COLOR_FIELDS if key in crops})
    elif crops_path.exists():
        crops_path.unlink()
    strips_path = Path(out_dir) / TAB_STRIPS_FILE
    if strips and len(strips["faixas"]):
        import numpy as np

        np.savez_compressed(strips_path, **{key: strips[key] for key in TAB_STRIPS_FIELDS})
    elif strips_path.exists():
        strips_path.unlink()
    cards_path = Path(out_dir) / REPLAY_CROPS_FILE
    if cards and (len(cards.get("cartoes", ())) or len(cards.get("grade_cartoes", ()))):
        import numpy as np

        np.savez_compressed(cards_path, **{key: cards[key] for key in REPLAY_CROPS_FIELDS + REPLAY_GRID_FIELDS
                                           if key in cards})
    elif cards_path.exists():
        cards_path.unlink()
    lobby_path = Path(out_dir) / LOBBY_SHOTS_FILE
    if lobby:
        import numpy as np

        _extra(np.savez, lobby_path, lobby)      # os recortes já são jpg
    elif lobby_path.exists():
        lobby_path.unlink()
    tabs_path = Path(out_dir) / TAB_GRID_FILE
    if tabs and len(tabs["tamanhos"]):
        import numpy as np

        _extra(np.savez_compressed, tabs_path, {key: tabs[key] for key in TAB_GRID_FIELDS})
    elif tabs_path.exists():
        tabs_path.unlink()
    if box is not None:
        box.store(Path(out_dir))       # nunca levanta: sem espaço ou com o arquivo aberto, só o aviso no registro
    else:
        try:
            box_path(out_dir).unlink(missing_ok=True)
        except OSError:
            pass
    return path


def _extra(save_as, path: Path, arrays: dict) -> None:
    """Um arquivo a mais, só para ler de novo depois: sem espaço no disco para ele, a live não pode ficar sem a planilha."""
    try:
        save_as(path, **arrays)
    except OSError:
        try:
            path.unlink(missing_ok=True)         # (o pedaço que coube não abre)
        except OSError:
            pass


def load_black_box(path: Path):
    """A caixa-preta (o arquivo ou a pasta da live, ``caixapreta.box_path``): ``caixapreta.Box``, com ``frames("feed" | "quadro" | "geral",
    lo, hi)``, ``cut`` (a parte de cima de cada tela) e ``cards`` (o card da morte); None se não há."""
    from .caixapreta import load as load_box

    return load_box(path)


def load_tab_strips(path: Path) -> dict | None:
    """O tab_faixas.npz (o arquivo ou a pasta dele): ``faixas`` (n, h, w), a ``leitura`` de cada
    uma (índice em ``kills.tab.leituras`` do leituras.json.gz) e a ``origem`` (x, y) dela na tela;
    None se não há. Os números de novo: ``tabkd.reread(faixas[i], origem[i], leitura["geo"])``."""
    path = Path(path)
    if path.is_dir():
        path = path / TAB_STRIPS_FILE
    if not path.exists():
        return None
    import numpy as np

    with np.load(path) as z:
        return {key: z[key] for key in TAB_STRIPS_FIELDS if key in z.files}


def load_tab_grid(path: Path) -> dict | None:
    """O tab_grade.npz (o arquivo ou a pasta dele), para ``tabgrade.load(leituras["kills"]["tab_grade"], ...)``: os
    recortes de cada abertura do TAB na grade; None se não há."""
    path = Path(path)
    if path.is_dir():
        path = path / TAB_GRID_FILE
    if not path.exists():
        return None
    import numpy as np

    with np.load(path) as z:
        return {key: z[key] for key in TAB_GRID_FIELDS}


def load_replay_cards(path: Path) -> dict | None:
    """O replay_cartoes.npz (o arquivo ou a pasta dele): ``cartoes`` (n, h, w), a ``leitura`` de
    cada um (índice em ``kills.replay.leituras`` do leituras.json.gz) e a ``origem`` (x, y) dele na
    tela 1080p; na grade, os mesmos com ``grade_`` na frente (índice em ``kills.replay_grade.leituras``)
    e o ``grade_tamanho`` (h, w) de cada recorte; None se não há."""
    path = Path(path)
    if path.is_dir():
        path = path / REPLAY_CROPS_FILE
    if not path.exists():
        return None
    import numpy as np

    with np.load(path) as z:
        return {key: z[key] for key in REPLAY_CROPS_FIELDS + REPLAY_GRID_FIELDS if key in z.files}


def load_icons(path: Path) -> dict | None:
    """O bans_icones.npz (o arquivo ou a pasta dele): ``blocos`` (n, BLOCK_H, BLOCK_W),
    ``meta`` (n, 8; ``bans.icon_block``), ``t`` e ``tela`` de cada leitura; None se não há.
    Uma leitura refeita com outros moldes: ``bans.reread(blocos[i], meta[i], t[i], tela[i], bank)``
    (numa tela única lida na área reduzida do HUD, com ``area=bans.HUD_AREAS[1]``)."""
    path = Path(path)
    if path.is_dir():
        path = path / ICONS_FILE
    if not path.exists():
        return None
    import numpy as np

    with np.load(path) as z:
        return {key: z[key] for key in ("blocos", "meta", "t", "tela")}


def load_kill_crops(path: Path) -> dict | None:
    """O kills_linhas.npz (o arquivo ou a pasta dele), com os campos de
    ``killfeed.line_crops`` (as barras de cima e as cores, só se gravadas); None se não há."""
    path = Path(path)
    if path.is_dir():
        path = path / KILL_CROPS_FILE
    if not path.exists():
        return None
    import numpy as np

    with np.load(path) as z:
        return {key: z[key] for key in KILL_CROPS_FIELDS + KILL_BAR_FIELDS + KILL_AGAIN_FIELDS + KILL_COLOR_FIELDS
                if key in z.files}


def load(path: Path) -> dict:
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def inputs(data: dict) -> tuple[list[Detection], list[ScoreObs]]:
    detections = [
        Detection(d["t"], Reading(d["round"], d["result"], d["conf"], d["text"], d.get("team", ""),
                                  d.get("reason", ""), d.get("hue"), d.get("how", "")), tile=d["tile"])
        for d in data["banners"]
    ]
    scores = [
        # "causas"/"causas_wl"/"lado" (ícones e rótulos da linha do tempo) só existem a partir da 0.17.10
        ScoreObs(o["t"], o["us"], o["them"], o.get("map"), o.get("tile", 0), o.get("kind", "placar"),
                 tuple(o["timeline"]) if o.get("timeline") else None,
                 o.get("causas"), o.get("causas_wl"), o.get("lado"))
        for o in data["placares"]
    ]
    return detections, scores


def after_kills(maps: list[MatchMap], kills: dict) -> None:
    """O que depende das kills já decididas, em toda live (grade ou uma tela só), igual na análise (``analyze.read_kills``) e na
    refação: a bomb e os personagens do round com os kills do refeito no remake, que também são os do refeito, e os personagens pelo
    dono de cada tela e pelo kill feed (``personagens.by_owner``)."""
    if kills.get("bomba"):
        from .bombsite import decide_redone, message_times

        decide_redone(maps, kills["bomba"], message_times(kills))
    if kills.get("personagens"):
        from .personagens import by_owner, decide_redone as redone_picks, with_colors

        redone_picks(maps, kills["personagens"])
        by_owner(maps, with_colors(kills))


def replay(data: dict) -> list[MatchMap]:
    """Monta os rounds de novo a partir das leituras gravadas (e os bans, se a análise os leu)."""
    from .bans import BanObs, decide_all

    detections, scores = inputs(data)
    # "inicio" (onde a análise começou) só existe a partir da 0.13.7: antes, do começo do vídeo
    maps = build_rounds(detections, scores, max_rounds=data["max_rounds"], lobbies=data["lobbies"],
                        in_lobby=data.get("lobby_com_banner"), start=data.get("inicio", 0.0))
    # "bans" só existe a partir da 0.14.0; "revelacoes" (tela de revelação dos bans), da 0.14.8
    if "bans" in data:
        from .reveal import Reveal

        decide_all(maps, [BanObs.from_dict(d) for d in data["bans"]],
                   [Reveal.from_dict(d) for d in data.get("revelacoes", [])])
    # "kills" (notas das linhas do kill feed) só existe a partir da 0.15.0, e só com os kills pedidos
    kills = data.get("kills")
    # o lado do mapa pela mensagem "X has found the bombs" (live de uma tela só, a partir da 0.17.65), antes de tudo o que usa o lado
    if kills and kills.get("ocr"):
        from .feedocr import sides_by_message

        sides_by_message(maps, kills)
    # "bomba" (a bomb do round lida nas telas, bombsite), a partir da 0.17.48; vale mesmo sem nenhuma linha do feed. A
    # segunda olhada nos segundos da mensagem do feed ("perto") e a hora dela ("mensagem"), a partir da 0.17.53.
    # Antes das decisões dos kills, como na análise (as janelas dos rounds são as mesmas dela)
    if kills and kills.get("bomba"):
        from .bombsite import decide as decide_bombs, message_times

        decide_bombs(maps, kills["bomba"], message_times(kills))
    if kills and kills.get("personagens"):
        from .personagens import decide as decide_picks

        decide_picks(maps, kills["personagens"])
    if kills and kills.get("linhas") and not kills.get("nota"):
        from .killfeed import decide, from_readings

        if "ocr" in kills:
            # live de uma tela só (a partir da 0.17.3): as linhas lidas pelo OCR; "ocr_vizinhas" (as
            # linhas vizinhas de cada recorte), a partir da 0.17.10
            from .feedocr import entries, feed_lines, their_teamkills
            from .rounds import match_entries

            raw = from_readings(kills)
            # a mensagem de entrada na partida no feed: o round que só a tela "ROUND N+1" tirava do
            # NOT IN THE VOD volta para lá se o jogador entrou na partida pouco antes dela
            match_entries(maps, entries(raw, kills["ocr"]), data.get("inicio", 0.0))
            # "ocr_emendas" (a segunda metade das linhas emendadas), a partir da 0.17.49
            decide(maps, feed_lines(raw, kills["ocr"], kills.get("ocr_vizinhas"), kills.get("ocr_emendas")), single=True,
                   their_tk=their_teamkills(raw, kills["ocr"]))
            # "tab" (o TAB aberto pelo jogador, tabkd), a partir da 0.17.13
            if kills.get("tab"):
                from .tabkd import apply

                apply(maps, kills["tab"], data.get("inicio", 0.0))
            # "barra_icones" (os 10 ícones nas fotos da barra de cima, icones.read_photos), a partir da 0.17.49: o
            # primeiro duelo de antes da 1ª linha do feed
            if kills.get("barra_icones"):
                from .killfeed import photo_opening

                photo_opening(maps, kills["barra_icones"])
            # "replay" (o card WATCHING do replay do fim do round, replaycard), a partir da 0.17.15:
            # o nome de quem desativou
            if kills.get("replay"):
                from .replaycard import apply as replay_apply

                replay_apply(maps, kills["replay"])
        else:
            # "objetivo" (plants vistos na barra de cima) só existe a partir da 0.17.0; "desarme"
            # (quadros com o aparelho de desativar na tela) e "dono" (brilho do ícone do dono de
            # cada tela), da 0.17.1; "plant_aviso" (quadros com o aviso "(F) DEFUSE" do plant), da 0.17.15;
            # "dono_card" (o nick do card da direita na escolha de operador de cada tela) e "presenca"
            # (os quadros em que cada tela foi lida), da 0.17.15: sem eles, o dono de cada tela é o da live
            # "mensagens" (as linhas que são mensagem do jogo, "X has found the bombs": feedmsg), a
            # partir da 0.17.27: não viram kill nem morte
            # "segunda_leitura" (a segunda leitura dos nomes nos recortes, feedalt), a partir da 0.17.35
            # "cores_dos_nomes" (a regra das cores: nome nosso na caixinha da cor do adversário, feedcor), a partir
            # da 0.17.36
            # "leitura_rotulada" (a leitura com os nicks aprendidos, feedalt.labeled_reading), a partir da 0.17.43: o
            # que ela decide completa a decisão (killfeed._add_extra) e, desde a 0.17.44, troca o nome de um evento
            # (killfeed._rename); sem a chave, tudo como antes. Desde a 0.17.46 a "segunda_leitura" vem com a rede
            # ("rede", feedalt.NET_TAG) e a "leitura_rotulada" sai da leitura de moldes (feedalt.add_to_readings)
            # "emendas_lidas" (a segunda metade das linhas que duraram mais que uma vida, feedalt.joined_reading), a
            # partir da 0.17.53
            from .feedalt import JOIN_KEY, KEY as ALT_KEY, LBL_KEY, attach, extra_events, rename_events
            from .feedcor import KEY as COR_KEY, attach as color_attach
            from .feedmsg import indices
            from .killfeed import lent_spans, tile_profiles

            pos = (kills.get("objetivo"), kills.get("desarme"), kills.get("dono"))
            args = dict(prompts=kills.get("plant_aviso"), cards=kills.get("dono_card"),
                        presence=kills.get("presenca"), messages=indices(kills.get("mensagens")),
                        profiles=tile_profiles(kills.get("telas")), icons=kills.get("icones"),
                        lent=lent_spans(kills.get("telas")), clock=kills.get("relogio"))
            extra = renames = None
            if kills.get(LBL_KEY):
                from .killfeed import scratch_maps

                first = scratch_maps(maps)
                decide(first, color_attach(attach(from_readings(kills), kills[LBL_KEY]), kills.get(COR_KEY)), *pos,
                       **args)
                extra = extra_events(first, kills[LBL_KEY])
                renames = rename_events(first, kills[LBL_KEY])
            decide(maps, color_attach(attach(from_readings(kills), kills.get(ALT_KEY)), kills.get(COR_KEY)),
                   *pos, labeled=extra, renames=renames, joined=kills.get(JOIN_KEY), **args)
            # "replay_grade" (o card WATCHING do replay do fim do round lido nas telas da grade,
            # replaycard), a partir da 0.17.33: o nome de quem desativou; sem a chave, tudo como antes
            if kills.get("replay_grade"):
                from .replaycard import apply_grid

                apply_grid(maps, kills["replay_grade"])
            # "saiu" (quem saiu do jogo, feedalt.who_left), a partir da 0.17.48: morreu no round
            if kills.get("saiu"):
                from .killfeed import apply_left

                apply_left(maps, kills["saiu"]["lista"])
            # as mortes deles sem kill nossa ("saiu", "deles", feeddeles) e o trecho do round sem tela lida
            from .killfeed import close_counts

            close_counts(maps, kills)
            # (0.17.67) o round que ainda não fecha as 5 kills, pela soma do que as telas leram (somafeed)
            from .somafeed import complete

            complete(maps, kills)
        # (o que nunca pode sair: mais de 5 kills do time num round, e o 0 do round em que o feed não foi lido)
        from .killfeed import cap_kills, mark_unread

        cap_kills(maps)
        mark_unread(maps, kills)
        after_kills(maps, kills)
        # "relogio" (o relógio do round em cada tela, relogio), a partir da 0.17.53: o que ele marcava em cada kill e em cada
        # morte nossa. Por último: só olha o que as decisões acima deixaram
        from .momentos import decide as decide_moments

        decide_moments(maps, kills)
        # "releitura" (o feed relido linha por linha), a partir da 0.17.63: a conferência compara, e ``releitura.correct`` conserta
        from .releitura import fill as fill_reread

        fill_reread(maps, kills)
    # ... e também o link do começo do round (inicio_round)
    from .inicio_round import set_seen

    set_seen(maps, data)
    return maps
