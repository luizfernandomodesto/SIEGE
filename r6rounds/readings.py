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
from .rounds import Detection, MatchMap, ScoreObs, build_rounds

FILE = "leituras.json.gz"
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
        return {"t": round(o.t, 3), "us": o.us, "them": o.them, "map": o.map_name, "tile": o.tile,
                "kind": o.kind, "timeline": list(o.timeline) if o.timeline else None}

    return {
        "formato": FORMAT, "versao": __version__, "max_rounds": max_rounds, "inicio": round(start, 3),
        "lobbies": None if lobbies is None else [round(t, 3) for t in lobbies],
        "lobby_com_banner": [round(t, 3) for t in in_lobby or []],
        "banners": [det(d) for d in detections],
        "placares": [score(o) for o in scores],
    }


def save(out_dir: Path, data: dict) -> Path:
    path = Path(out_dir) / FILE
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
    return path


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
        ScoreObs(o["t"], o["us"], o["them"], o.get("map"), o.get("tile", 0), o.get("kind", "placar"),
                 tuple(o["timeline"]) if o.get("timeline") else None)
        for o in data["placares"]
    ]
    return detections, scores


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
    if kills and kills.get("linhas") and not kills.get("nota"):
        from .killfeed import decide, from_readings

        decide(maps, from_readings(kills))
    return maps
