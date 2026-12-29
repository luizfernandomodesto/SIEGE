"""A imagem de uma tela da grade para por uns segundos e volta (0.17.63): a linha que entrou no feed nesse meio tempo só nasce na volta,
e a 2ª kill seguida do mesmo jogador contava outra vez (``killfeed._missed``; SSG 6/16 parte 1 Fortress round 12).

As linhas de ``data/feed_tela_parada.json.gz`` são de uma live de treino, só com as notas dos nomes (dos moldes e da rede)."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from r6rounds import killfeed as KF
from r6rounds.rounds import MatchMap
from tests.test_killfeed import _decided, _round as _banner
from tests.test_killfeed_curta import _round
from tests.test_killfeed_troca_e_resto import _many, _row

DATA = Path(__file__).parent / "data" / "feed_tela_parada.json.gz"


def _case(name: str) -> list[KF.Line]:
    with gzip.open(DATA, "rt", encoding="utf-8") as fh:
        rows = json.load(fh)[name]
    out = []
    for d in rows:
        ln = KF.Line.from_dict(d)
        if "alt" in d:
            ln.alt, ln.alt_net = KF.Line.from_dict({**d, "obs": d["alt"]}).obs, d["alt_net"]
        ln.net_p, ln.net_all = d.get("net_p"), d.get("net_all")
        out.append(ln)
    return out


# ---------------------------------------------------------------- o round de verdade

def test_the_second_kill_shown_late_by_two_stopped_tiles_is_one():
    """SSG 6/16 pt 1 Fortress round 12 (perdido): duas kills do Kason, em 6445,0 e 6446,0, nas telas 4, 5 e 7; as telas 3 e 6 param em
    6447,0 só com a 1ª, e a 2ª nasce nelas em 6450,0 e 6449,5. Com a de 6454,5, ele matou 3."""
    rk = _decided(_case("ssg_6_16_fortress_r12"), [(12, 6459.0, "L")])
    assert rk.kills == {"Atom": 1, "Kason": 3}
    assert [(e.t, e.count) for e in rk.events if (e.kind, e.who) == ("kill", "Kason")] == [(6444.5, 2), (6454.5, 1)]
    assert rk.died == set(KF.NAMES)


# ---------------------------------------------------------------- a regra

KEY = ("kill", "Kason")


def _both(tile, n=11, second=251.5):
    """A tela que viu as duas kills do Kason na hora: a 2ª empurra a 1ª para cima."""
    return [_row(tile, 250.0, rows=(0, 0, 0, 1), kill="Kason"), _row(tile, second, n=n, kill="Kason")]


def _three(tile):
    return [*_both(tile), _row(tile, 252.5, kill="Kason")]


def _stopped(tile, n=10):
    """A que parou com a 1ª na fileira de baixo: a trilha dela vai até a volta da imagem (254,5)."""
    return [_row(tile, 250.0, n=n, kill="Kason")]


def _late(tile=3, t=254.5, n=5, **kw):
    """A linha que nasce na volta (a 2ª das outras telas some em 256,5; esta tela atrasa um pouco)."""
    return _row(tile, t, n=n, kill="Kason", **kw)


def _missed(ln, near, others=()):
    lines_ = [*near, ln, *others]
    by_tile = {k: [o for o in lines_ if o.tile == k] for k in {o.tile for o in lines_}}
    return KF._missed([ln], near, by_tile, {id(o): KEY for o in (*near, ln)} | {id(o): None for o in others})[0]


@pytest.mark.parametrize("ln, near, others, late", [
    (_late(), _both(1) + _both(2) + _stopped(3), (), True),
    (_late(n=7), _both(1) + _both(2) + _stopped(3), (), True),                      # some 1 s depois: o atraso da tela
    (_late(t=255.5, n=5), _three(1) + _three(2) + _stopped(3, n=5), (), True),      # perdeu a 2ª e a 3ª: a da volta é a 3ª
    (_late(n=11), _both(1) + _both(2) + _stopped(3), (), False),                    # viveu os 5 s dela: é outra kill
    (_late(n=8), _both(1) + _both(2) + _stopped(3), (), False),                     # some depois da outra: também
    (_late(t=253.5, n=4), _both(1) + _both(2) + _stopped(3, n=7), (), False),       # some bem antes: a leitura acabou ali
    (_late(t=255.5, n=3), _both(1) + _both(2) + _stopped(3, n=11), (), False),      # vista 3 vezes só: o fim junto não prova nada
    (_late(), _both(1) + _stopped(2) + _stopped(3), (), False),                     # uma tela só com as duas
    (_late(), _both(1) + _both(2) + _both(3), (), False),                           # a tela já tinha as duas: é a 3ª
    (_late(), _both(1) + _both(2), (), False),                                      # a que não tinha nenhuma: ``_continues``
    (_late(), _both(1) + _both(2, n=16) + _stopped(3), (), False),                  # a 2ª da tela 2 é uma emendada
    (_late(), _both(1) + _both(2, n=5) + _stopped(3), (), False),                   # ou não viveu inteira
    (_late(), _both(1) + _both(2) + _stopped(3), (_row(2, 254.0, n=5, named=False),), False),     # algo novo entrou na tela 2
    (_late(), _both(1) + _both(2) + _both(4) + _stopped(3), (_row(2, 254.0, n=5, named=False),), True),
    (_late(), _both(1) + _both(2) + _stopped(3), (_row(2, 254.5, n=5, rows=(1,), named=False),), False),       # ou em cima (a 2ª subida)
    (_late(), _both(1) + _both(2) + _stopped(3), (_row(3, 251.5, rows=(1,), named=False),), False),   # a tela tinha a 2ª, sem nome
    (_late(), _both(1) + _both(2) + _stopped(3), (_row(3, 251.5, n=4, rows=(1,), named=False),), True),        # (outra, já sumida)
])
def test_the_line_a_stopped_tile_shows_late(ln, near, others, late):
    assert _missed(ln, near, others) is late


def test_the_line_shown_late_is_not_one_more_kill():
    """Duas kills do Kason nas telas 1, 2 e 5; as telas 3 e 4 pararam só com a 1ª, e mostram a 2ª na volta."""
    seen = [ln for k in (1, 2, 5) for ln in _both(k)] + _stopped(3) + _stopped(4)
    assert _round(_many() + seen, result="L").kills == {"Kason": 2}
    assert _round(_many() + seen + [_late(3, n=6), _late(4, n=7)], result="L").kills == {"Kason": 2}
    assert _round(_many() + seen + [_late(3, n=6)], result="L").kills == {"Kason": 2}


def test_the_tile_that_stops_twice():
    """A tela 4 volta com a 2ª kill e para de novo, com a linha dela na imagem: a trilha dura mais que as outras. A tela 3 mostra a hora em
    que ela some."""
    seen = [ln for k in (1, 2, 5) for ln in _both(k)] + _stopped(3) + _stopped(4)
    assert _round(_many() + seen + [_late(3, n=6), _late(4, n=12)], result="L").kills == {"Kason": 2}


def test_the_reading_with_the_learned_nicks_does_not_bring_it_back():
    """A linha que só a leitura com os nicks aprendidos lê (``killfeed._add_extra``), nas duas telas que pararam: a que nasce tarde não
    entra no round; a que vive inteira é a 3ª kill."""
    seen = [ln for k in (1, 2, 5) for ln in _both(k)] + _stopped(3) + _stopped(4)

    def kills(lines_):
        round_ = _banner(12, 300.0, result="L")
        unread = [_row(ln.tile, ln.birth, n=ln.seen, kill="Kason", p=0.45, named=False) for ln in lines_]
        extra = KF.FeedEvent(min(ln.birth for ln in lines_), "kill", "Kason", 1, len(lines_), lines=tuple(lines_))
        KF.decide([MatchMap(1, [round_], name="Bank")], _many() + seen + unread, labeled=[extra])
        return round_.kills.kills
    assert kills([_late(3, n=6), _late(4, n=12)]) == {"Kason": 2}
    assert kills([_late(3, n=11), _late(4, n=11)]) == {"Kason": 3}


def test_a_real_third_kill_still_counts():
    """A 3ª kill entra em todas as telas e vive os 5 s dela, também nas que perderam a 2ª; e a que só as telas 3 e 4 mostram, inteira."""
    seen = [ln for k in (1, 2, 5) for ln in _both(k)] + _stopped(3) + _stopped(4)
    assert _round(_many() + seen + [_late(k, n=11) for k in range(1, 6)], result="L").kills == {"Kason": 3}
    assert _round(_many() + seen + [_late(3, n=11), _late(4, n=11)], result="L").kills == {"Kason": 3}


def test_the_new_kill_beside_the_one_shown_late():
    """A 3ª kill entra 1 s depois de as telas 3 e 4 mostrarem a 2ª: as duas linhas delas não são duas kills novas."""
    seen = [ln for k in (1, 2, 5) for ln in _both(k)] + _stopped(3, n=7) + _stopped(4, n=7)
    late = [_row(k, 253.5, n=7, rows=(0, 0, 0, 0, 1), kill="Kason") for k in (3, 4)]
    third = [_row(k, 255.5, kill="Kason") for k in range(1, 6)]
    assert _round(_many() + seen + late + third, result="L").kills == {"Kason": 3}


@pytest.mark.parametrize("cut", [256.5, 257.0, 257.5])
@pytest.mark.parametrize("read", [True, False])
def test_a_real_third_kill_cut_by_the_end_of_the_round(cut, read):
    """A 3ª kill fecha o round e o feed some em ``cut``, com a linha dela junto com a da 2ª. As telas 1, 2 e 5 tomaram a 3ª pela 2ª, que
    volta em cima, sem nome; as 3 e 4 mostram a 3ª, e a 2ª sem nome, ou não a mostram. São 3 kills: a linha que some junto com a 2ª das
    outras telas, sozinha, não prova que é a dela."""
    def upto(t):
        return min(11, int(2 * (cut - t)) + 1)
    lines_ = []
    for k in (1, 2, 5):
        lines_ += [_row(k, 250.0, rows=(0, 0, 0, 1), kill="Kason"), _row(k, 251.5, n=int(2 * (cut - 251.5)) + 1, kill="Kason"),
                   _row(k, 254.5, n=min(5, upto(254.5)), rows=(1,), kill="Kason", p=0.3, named=False)]
    for k in (3, 4):
        lines_ += [_row(k, 250.0, rows=(0, 0, 0, 1), kill="Kason"), _row(k, 254.5, n=upto(254.5), kill="Kason")]
        lines_ += [_row(k, 251.5, n=min(11, upto(251.5)), kill="Kason", p=0.3, named=False)] if read else []
    assert _round(_many() + lines_, result="L").kills == {"Kason": 3}
