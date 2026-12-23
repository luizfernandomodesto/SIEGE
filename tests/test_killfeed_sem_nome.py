"""O fim do C9 6/29 Lair round 12, em que o mapa acaba e o feed passa em 1 a 2 s: a mensagem "SpiriTz.100T has left the
game" contava como kill do Spiritz, já morto, e a morte do Hotancold, nítida em 2 telas, não contava. E o 5F 7/7 Bank round
1: a mensagem "Friendly Fire turned off until Action Phase" era a primeira kill do round, do Kason.

Os casos (``data/feed_sem_nome.json.gz``) são as leituras de verdade do round, como em ``test_killfeed_conta_round``."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from r6rounds import killfeed as KF
from r6rounds.feedalt import KEY as ALT_KEY, LBL_KEY, attach, extra_events, rename_events
from r6rounds.feedcor import KEY as COR_KEY, attach as color_attach
from r6rounds.rounds import MatchMap, RoundEvent

DATA = Path(__file__).parent / "data"
N = len(KF.NAMES)


def _case(name):
    with gzip.open(DATA / "feed_sem_nome.json.gz", "rt", encoding="utf-8") as fh:
        return json.load(fh)[name]


def _round(case):
    """O round do caso decidido como em ``readings.replay``."""
    kills = case["kills"]
    evs = [RoundEvent(t_start=a, t_end=b, round_no=n, result=res, how="", confidence=1.0, cause=cause)
           for a, b, n, res, cause in case["rounds"]]
    maps = [MatchMap(1, evs, name="Mapa")]
    args = dict(presence=kills["presenca"], messages=kills["mensagens"]["linhas"], profiles=KF.tile_profiles(kills["telas"]))
    first, labeled, colors = KF.scratch_maps(maps), kills.get(LBL_KEY), kills.get(COR_KEY)
    KF.decide(first, color_attach(attach(KF.from_readings(kills), labeled), colors), **args)
    KF.decide(maps, color_attach(attach(KF.from_readings(kills), kills[ALT_KEY]), colors),
              labeled=extra_events(first, labeled), renames=rename_events(first, labeled), **args)
    KF.close_counts(maps, kills)
    KF.cap_kills(maps)
    return evs[-1]


def _kills(ev):
    return {w: n for w, n in ev.kills.kills.items() if n}


def test_the_message_of_who_left_is_not_a_kill_and_the_short_death_counts():
    ev = _round(_case("c9_6_29_lair_r12"))
    assert _kills(ev) == {"Atom": 2} and ev.kills.died == set(KF.NAMES)
    assert ev.kills.opening == ("Atom", "OPK")
    last = ev.kills.events[-1]
    assert (last.kind, last.who, last.tiles, last.last, last.short) == ("morte", "Hotancold", 2, True, True)


def test_the_message_of_the_preparation_is_not_the_first_kill():
    ev = _round(_case("s5f_7_7_bank_r1"))
    assert _kills(ev) == {"Atom": 1, "GMZ": 1, "Hotancold": 1, "Spiritz": 2} and not ev.kills.over
    assert ev.kills.opening == ("Atom", "OPK")


def _changed(change):
    """O round do C9 com as notas da rede (``rede_todas``) mudadas: ``change(linha, notas)``."""
    case = _case("c9_6_29_lair_r12")
    nets = case["kills"][ALT_KEY]["rede_todas"]
    for i, ln in enumerate(case["kills"]["linhas"]):
        if str(i) in nets:
            change(ln, nets[str(i)])
    return _round(case)


@pytest.mark.parametrize("name, note", [("Spiritz", 0.15), ("Atom", 0.15)])
def test_a_line_where_the_network_sees_some_name_stays(name, note):
    """A rede em dúvida (0,1 a 0,3) também aparece em kill de verdade, em live borrada: só o "nada" tira a kill."""
    def doubt(ln, p):
        if ln["t"] == 9126.5 and ln["tela"] == 16:
            p[KF.NAMES.index(name)] = note
    assert _kills(_changed(doubt)) == {"Atom": 2, "Spiritz": 1}


def _death(ln):
    return ln["t"] == 9127.0 and ln["tela"] in (16, 17)


def test_the_short_death_needs_two_screens():
    def one(ln, p):
        if _death(ln) and ln["tela"] == 17:
            p[N + KF.NAMES.index("Hotancold")] = 0.5
    assert "Hotancold" not in _changed(one).kills.died


def test_the_short_death_is_not_his_own_kill_read_backwards():
    """A linha da kill dele entrando deslocada, lida no papel trocado (vs JJ 12/11 Border round 5; CAG 11/4 Villa round 1)."""
    def kill(ln, p):
        if ln["t"] == 9127.5 and ln["tela"] == 18:
            p[KF.NAMES.index("Hotancold")] = 0.9
    assert "Hotancold" not in _changed(kill).kills.died


def test_the_short_death_of_a_teamkill_stays_out():
    def ours(ln, p):
        if _death(ln):
            p[KF.NAMES.index("Atom")] = 0.9
    assert "Hotancold" not in _changed(ours).kills.died
