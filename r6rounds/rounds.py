"""Agrupa leituras de quadros em rounds, separa mapas e resolve casos duvidosos."""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np

from .banner import LOSS, WIN, Reading, hue_distance

UNKNOWN = "?"

# Um banner dura alguns segundos; leituras mais próximas que isso são o mesmo round.
SAME_BANNER_GAP = 8.0
# Dois grupos com o mesmo número de round tão próximos são o mesmo banner.
SAME_ROUND_GAP = 30.0


@dataclass
class Detection:
    t: float
    reading: Reading
    thumb: np.ndarray | None = None  # recorte pequeno do banner, para o relatório


@dataclass
class RoundEvent:
    t_start: float
    t_end: float
    round_no: int | None
    result: str  # W, L ou ?
    how: str
    confidence: float
    hue: float | None
    readings: list[Detection] = field(default_factory=list)
    thumb: np.ndarray | None = None
    notes: list[str] = field(default_factory=list)
    map_no: int = 0
    placeholder: bool = False  # round que não foi encontrado no vídeo

    @property
    def main_text(self) -> str:
        best = max(self.readings, key=lambda d: d.reading.confidence, default=None)
        return best.reading.main_text if best else ""

    @property
    def team_text(self) -> str:
        texts = [d.reading.team_text for d in self.readings if d.reading.team_text]
        return max(set(texts), key=texts.count) if texts else ""

    @property
    def reason_text(self) -> str:
        texts = [d.reading.reason_text for d in self.readings if d.reading.reason_text]
        return max(set(texts), key=texts.count) if texts else ""


def circular_mean(hues: list[float]) -> float | None:
    if not hues:
        return None
    s = sum(math.sin(math.radians(h)) for h in hues)
    c = sum(math.cos(math.radians(h)) for h in hues)
    return math.degrees(math.atan2(s, c)) % 360


def _summarize(group: list[Detection]) -> RoundEvent:
    numbers: dict[int, float] = defaultdict(float)
    votes: dict[str, float] = defaultdict(float)
    hows: dict[str, list[str]] = defaultdict(list)
    for det in group:
        r = det.reading
        if r.round_no is not None:
            numbers[r.round_no] += 0.2 + r.confidence
        if r.result:
            votes[r.result] += 0.2 + r.confidence
            hows[r.result].append(r.how)
    round_no = max(numbers, key=numbers.get) if numbers else None
    notes = []
    if votes:
        result = max(votes, key=votes.get)
        total = sum(votes.values())
        confidence = votes[result] / total
        if len(votes) > 1:
            notes.append(f"leituras conflitantes ({dict(votes)})")
        how = max(set(hows[result]), key=hows[result].count)
    else:
        result, confidence, how = UNKNOWN, 0.0, ""
    hue = circular_mean([d.reading.header_hue for d in group if d.reading.header_hue is not None])
    best = max(group, key=lambda d: (d.reading.result is not None, d.reading.confidence))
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


def apply_color_fallback(events: list[RoundEvent]) -> None:
    """Decide rounds sem texto legível pela cor do cabeçalho.

    Cada jogador pode escolher a cor do próprio time, mas dentro de um mesmo
    vídeo ela é constante. Usamos os rounds lidos com certeza como referência.
    """
    by_text = [e for e in events if e.how.startswith("texto") and e.hue is not None]
    ours = circular_mean([e.hue for e in by_text if e.result == WIN])
    theirs = circular_mean([e.hue for e in by_text if e.result == LOSS])
    if ours is None and theirs is None:
        return
    for ev in events:
        if ev.result != UNKNOWN or ev.hue is None:
            continue
        guess = None
        if ours is not None and theirs is not None:
            dw, dl = hue_distance(ev.hue, ours), hue_distance(ev.hue, theirs)
            if abs(dw - dl) >= 15:
                guess = WIN if dw < dl else LOSS
        elif ours is not None:
            d = hue_distance(ev.hue, ours)
            guess = WIN if d <= 30 else (LOSS if d >= 60 else None)
        else:
            d = hue_distance(ev.hue, theirs)
            guess = LOSS if d <= 30 else (WIN if d >= 60 else None)
        if guess:
            ev.result = guess
            ev.how = "cor do cabeçalho"
            ev.confidence = round(0.5 * max((d.reading.confidence for d in ev.readings), default=0.0), 3)
            ev.notes.append("cabeçalho ilegível; decidido pela cor do time")


def split_maps(events: list[RoundEvent]) -> list[list[RoundEvent]]:
    """Separa os rounds em mapas (o número do round volta para 1) e preenche lacunas."""
    events = sorted(events, key=lambda e: e.t_start)
    maps: list[list[RoundEvent]] = []
    current: list[RoundEvent] = []
    prev_no = 0

    def next_known(i: int) -> int | None:
        for ev in events[i + 1:]:
            if ev.round_no is not None:
                return ev.round_no
        return None

    for i, ev in enumerate(events):
        expected = prev_no + 1
        n = ev.round_no
        if n is None:
            ev.round_no = expected
            ev.notes.append("número do round inferido pela sequência")
        elif n > expected + 3 and current and next_known(i) == expected + 1:
            ev.notes.append(f"número lido como {n}, corrigido para {expected}")
            ev.round_no = expected
        elif n < expected:
            following = next_known(i)
            if current and following == expected + 1:
                ev.notes.append(f"número lido como {n}, corrigido para {expected}")
                ev.round_no = expected
            elif n <= 2 or not current:
                if current:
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
        for ev in rounds:
            while ev.round_no > expected:
                out.append(missing_round(map_no, expected, ev.t_start))
                expected += 1
            ev.map_no = map_no
            out.append(ev)
            expected = ev.round_no + 1
        filled.append(out)
    return filled


def missing_round(map_no: int, round_no: int, before: float) -> RoundEvent:
    return RoundEvent(
        t_start=before, t_end=before, round_no=round_no, result=UNKNOWN, how="",
        confidence=0.0, hue=None, notes=["banner não encontrado no vídeo"],
        map_no=map_no, placeholder=True,
    )


def gap_windows(
    maps: list[list[RoundEvent]], video_start: float, max_round_seconds: float = 330.0
) -> list[tuple[float, float]]:
    """Trechos do vídeo onde deveria haver um banner que não foi achado.

    ``max_round_seconds`` é um teto generoso para a duração de um round
    (seleção + preparação + ação + plant), usado quando não há limite melhor.
    """
    windows = []
    prev_map_end = video_start
    for rounds in maps:
        i = 0
        while i < len(rounds):
            if not rounds[i].placeholder:
                i += 1
                continue
            j = i
            while j < len(rounds) and rounds[j].placeholder:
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


def build_rounds(detections: list[Detection]) -> list[list[RoundEvent]]:
    events = group_detections(detections)
    apply_color_fallback(events)
    return split_maps(events)
