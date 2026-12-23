"""Os 10 ícones da barra de cima (``r6rounds.icones``): a leitura (0.17.39, só grava) e as mortes por eles (0.17.41:
mortes nossas que o feed não deu e o primeiro duelo, ``killfeed._icon_rules``)."""
import base64
import gzip
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from r6rounds import icones as I
from r6rounds import killfeed as KF
from r6rounds.rounds import MatchMap, RoundEvent

ALIVE_OURS = (200, 140, 40)      # BGR: fundo colorido do ícone vivo
ALIVE_THEIRS = (40, 60, 210)
DEAD = (45, 45, 45)              # apagado


def _bar(dead_ours=(), dead_theirs=(), tower=True):
    """Uma barra desenhada na escala da região (``REGION_W``): a torre, o nosso número, o relógio, o número
    deles e os 10 ícones nos lugares da geometria medida (``SLOT0``/``PITCH`` em G)."""
    img = np.full((110, I.REGION_W, 3), 30, np.uint8)
    y, h = 20, 12
    if tower:
        cv2.rectangle(img, (138, y), (145, y + h - 1), (255, 255, 255), -1)
    cv2.rectangle(img, (150, y), (157, y + h - 1), (255, 255, 255), -1)          # nosso número (8 x 12)
    for x in (172, 180, 188, 196):                                               # relógio, mais baixo
        cv2.rectangle(img, (x, y + 2), (x + 5, y + 10), (255, 255, 255), -1)
    cv2.rectangle(img, (214, y), (218, y + h - 1), (255, 255, 255), -1)          # o "1" deles (5 x 12)
    geo = (154.0, 216.5, y, h)
    for k, (x0, y0, x1, y1) in enumerate(I.slot_boxes(geo, img.shape[0])):
        ours = k < 5
        dead = (k in dead_ours) if ours else (k - 5 in dead_theirs)
        color = DEAD if dead else (ALIVE_OURS if ours else ALIVE_THEIRS)
        cv2.rectangle(img, (x0 + 1, y0 + 1), (x1 - 1, y1 - 1), color, -1)
    return img, geo


def test_the_score_pair_has_the_clock_in_the_middle():
    """O par é o nosso número e o deles, com o relógio (brancos mais baixos) no meio; a torre do lado, da
    altura do número, não fecha par com o número deles (o nosso número fica dentro)."""
    img, geo = _bar()
    found = I.score_pair(img)
    assert found is not None
    assert abs(found[0] - geo[0]) <= 1 and abs(found[1] - geo[1]) <= 1 and found[3] == geo[3]
    no_clock = img.copy()
    no_clock[:, 165:205] = 30                                                     # sem o relógio (a bomba)
    assert I.score_pair(no_clock) is None


def test_the_dead_icon_is_dark_and_without_color():
    img, geo = _bar(dead_ours=(0,), dead_theirs=(3,))
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    code = I.slot_code(hsv, I.slot_boxes(geo, img.shape[0]))
    vals = I.decode(code)
    assert vals.shape == (10, 4)
    assert vals[0, 0] < 60 and vals[0, 2] < 0.05                  # nosso 1º: morto
    assert vals[1:5, 0].min() > 120 and vals[1:5, 2].min() > 0.5  # os outros 4 vivos
    assert vals[8, 0] < 60 and vals[8, 2] < 0.05                  # o 4º deles: morto
    assert vals[[5, 6, 7, 9], 2].min() > 0.5


def test_the_watcher_records_each_frame_after_the_geometry_settles():
    """Com o par achado em GEO_MIN quadros, cada quadro vira uma linha [tempo, tela, achado, código]; a
    miniatura dos nossos 5 sai a cada THUMB_S; a geometria nova recomeça quando a tela muda de tamanho."""
    img, _ = _bar(dead_ours=(2,))
    tile = np.full((354, 629, 3), 30, np.uint8)
    reg = cv2.resize(img, (int(0.8 * 629) - int(0.2 * 629), int(0.3 * 354)), interpolation=cv2.INTER_LINEAR)
    tile[0:reg.shape[0], int(0.2 * 629):int(0.2 * 629) + reg.shape[1]] = reg
    w = I.IconWatcher()
    for k in range(8):
        w.look(k * 0.5, tile, 3)
    assert len(w.rows) == 8 - I.GEO_MIN + 1
    t, tela, found, code = w.rows[-1]
    assert (t, tela, found) == (3.5, 3, 1)
    vals = I.decode(code)
    assert vals[2, 2] < 0.05 and vals[[0, 1, 3, 4], 2].min() > 0.5
    assert len(w.thumbs) == 1 and w.thumbs[0][:2] == [2.0, 3]
    assert len(base64.b64decode(w.thumbs[0][2])) == 5 * I.THUMB * I.THUMB * 3
    w.look(4.0, tile[:300], 3)                                    # outro tamanho: sem geometria ainda
    assert len(w.rows) == 4
    out = w.to_dict()
    assert out["formato"] == 1 and len(out["quadros"]) == 4 and out["geometria"][0][1] == 3


# ---- As mortes pelos ícones (0.17.41) ----

ALIVE_CODE = I.CODE[50] + I.CODE[37] + I.CODE[63] + I.CODE[50]      # V 200, S 150, colorido, V de baixo 200
DEAD_CODE = I.CODE[11] + I.CODE[2] + I.CODE[0] + I.CODE[11]         # V 44: apagado


def _code(dead=()):
    return "".join(DEAD_CODE if k in dead else ALIVE_CODE for k in range(10))


def _icon_rows(deaths, tiles=range(5), t0=80.0, t1=505.0, lost=None):
    """As linhas [hora, tela, achou, código] das telas de ``t0`` a ``t1``, um quadro a cada 0,5 s. ``deaths``:
    [(hora, {tela: ícone})]: o ícone apaga nessa hora e fica apagado. ``lost``: (tela, hora) em que a tela perde a
    barra (a câmera da morte)."""
    rows = []
    for tile in tiles:
        for i in range(int((t1 - t0) / 0.5)):
            t = t0 + 0.5 * i
            dead = {by[tile] for when, by in deaths if t >= when and tile in by}
            found = 0 if lost and lost[0] == tile and t >= lost[1] else 1
            rows.append([t, tile, found, _code(dead)])
    return rows


def test_a_death_darkens_the_icon_in_every_tile_at_the_same_time():
    """Uma morte deles apaga o mesmo ícone (o 3º deles) nas 5 telas; uma nossa apaga um ícone diferente em cada tela
    (a ordem dos nossos 4 de fora muda), o 5º na tela do dono. A tela de quem morreu perde a barra."""
    ours = {0: 1, 1: 3, 2: 4, 3: 0, 4: 2}            # o Kason, dono da tela 2
    rows = _icon_rows([(300.0, {k: 7 for k in range(5)}), (302.0, ours)], lost=(2, 302.5))
    found = I.deaths(I.tile_series(rows), 80.0, 499.5, owners={2: "Kason", 0: "Atom"})
    assert [(d.t, d.side) for d in found] == [(300.0, "deles"), (302.0, "nosso")]
    assert found[0].slots == {k: 7 for k in range(5)} and found[0].owners == []
    assert found[1].slots == ours and found[1].owners == ["Kason"] and found[1].lost == ["Kason"]


def test_an_icon_dark_since_the_start_or_back_alive_is_no_death():
    """O ícone escuro desde o começo (quem já não estava) e o que apaga e volta (a barra piscando) não são morte."""
    rows = []
    for tile in range(5):
        for i in range(850):
            t = 80.0 + 0.5 * i
            dark = {0} | ({5} if 300.0 <= t < 304.0 else set())
            rows.append([t, tile, 1, _code(dark)])
    assert I.deaths(I.tile_series(rows), 80.0, 499.5) == []


def test_the_owner_icon_that_fades_slowly_names_no_one():
    """O ícone do dono mais claro na preparação que vai apagando devagar passa dos 72% sem cair de verdade: a morte
    das outras telas nessa hora fica sem o nome dele (Tryout 5/5 Border r7: o Spiritz só foi nocauteado)."""
    def code(v):
        return I.CODE[v // 4] + I.CODE[37] + I.CODE[63] + I.CODE[v // 4]
    ours = {0: 1, 1: 3, 3: 0, 4: 2}
    rows = []
    for tile in range(5):
        for i in range(850):
            t = 80.0 + 0.5 * i
            if tile == 2:
                v = 200 if t < 200.0 else 152 if t < 300.0 else 140
                rows.append([t, tile, 1, "".join(code(v) if k == I.OWNER_SLOT else ALIVE_CODE for k in range(10))])
            else:
                rows.append([t, tile, 1, _code({ours[tile]} if t >= 300.0 else set())])
    found = I.deaths(I.tile_series(rows), 80.0, 499.5, owners={2: "Kason"})
    assert [(d.t, d.side) for d in found] == [(300.0, "nosso")]
    assert found[0].slots == {**ours, 2: I.OWNER_SLOT} and found[0].owners == []
    assert KF._icon_victims(found[0]) == []
    sharp = _icon_rows([(300.0, {**ours, 2: I.OWNER_SLOT})])
    assert I.deaths(I.tile_series(sharp), 80.0, 499.5, owners={2: "Kason"})[0].owners == ["Kason"]


def _icon_round(lines_, icons, owners=None, result="W"):
    ev = RoundEvent(t_start=500.0, t_end=503.0, round_no=1, result=result, how="", confidence=1.0, cause="kills")
    maps = [MatchMap(1, [ev], name="Clubhouse")]
    KF.decide(maps, lines_)
    KF._icon_rules(KF._windows(maps), icons, owners or {})
    return ev.kills


def _feed(tile, t, victim=None, killer=None):
    names = []
    for w in KF.NAMES:
        a = [0.30, False, 0.35, False]
        if w == victim:
            a[0], a[1] = 0.92, True
        if w == killer:
            a[2], a[3] = 0.90, True
        names.append(tuple(a))
    obs = [KF.Obs(t + 0.5 * i, 0, names, (0.2, False, 0.2, False)) for i in range(min(4, KF.KEEP_OBS))]
    return KF.Line(tile, t, 4, obs)


def test_the_icons_give_our_death_the_feed_missed():
    """Morte nossa que o feed não deu (nick com outra tag em maio): o ícone do dono (o 5º) apagou na tela do Kason, e
    o mesmo jogador apagou nas outras telas no mesmo meio segundo: o Kason morreu (FaZe 5/3 e SSG 5/21: +21 células
    de Died, nenhuma pior). Sem dono conhecido, vale a única tela que perdeu a barra."""
    feed = [_feed(k, 200.0, killer="Atom") for k in range(3)]
    ours = {0: 1, 1: 3, 2: 4, 3: 0, 4: 2}
    rk = _icon_round(feed, {"quadros": _icon_rows([(302.0, ours)])}, owners={2: "Kason"})
    assert "Kason" in rk.died and rk.icon_deaths == [("Kason", 302.0)]
    assert rk.opening == ("Atom", "OPK")                         # o feed já deu o primeiro duelo antes
    assert "pelos ícones da barra de cima: mortes de Kason" in rk.text()
    rk = _icon_round(feed, {"quadros": _icon_rows([(302.0, {0: 1, 1: 3, 2: 2, 3: 0, 4: 2})], lost=(3, 302.5))},
                     owners={3: "GMZ"})
    assert rk.icon_deaths == [("GMZ", 302.0)]


def test_the_owner_of_the_last_tile_by_elimination():
    """Com 5 telas e o dono de 4 conhecido, a 5ª é do nosso que sobra: o ícone do dono dela apagou, e o Kason
    morreu (SSG 5/21, tela 9; Tryout 5/5, tela 2). O nome achado assim não vale junto com outro dono na mesma morte."""
    feed = [_feed(k, 200.0, killer="Atom") for k in range(3)]
    four = {0: "Atom", 1: "GMZ", 3: "Hotancold", 4: "Spiritz"}
    ours = {0: 1, 1: 3, 2: 4, 3: 0, 4: 2}
    rk = _icon_round(feed, {"quadros": _icon_rows([(302.0, ours)])}, owners=four)
    assert rk.icon_deaths == [("Kason", 302.0)]
    rk = _icon_round(feed, {"quadros": _icon_rows([(302.0, ours)])}, owners={0: "Atom", 1: "GMZ", 3: "Hotancold"})
    assert rk.icon_deaths == []                                  # 2 telas sem dono: nada por eliminação
    both = {0: 4, 1: 3, 2: 4, 3: 0, 4: 2}                        # o ícone do dono da tela 0 (Atom) e o da tela 2
    rk = _icon_round(feed, {"quadros": _icon_rows([(302.0, both)])}, owners=four)
    assert rk.icon_deaths == [("Atom", 302.0)]


def test_the_icons_give_the_first_duel_when_the_feed_line_came_late():
    """O 1º duelo pelos ícones: a 1ª morte do round (deles, em 300) veio antes da 1ª linha do feed (a morte do
    Kason em 301,0), sem morte nossa a menos de 1 s: OPK de quem tem a kill no feed a até 3 s (o Atom, 303,0; a
    linha dele demorou a ser lida, e nenhuma tela mostra as duas). Nas 4 lives da icones_parte_1 (parte 1), 8
    rounds, os 8 como no gabarito."""
    feed = [_feed(k, 301.0, victim="Kason") for k in range(3)] + [_feed(k, 303.0, killer="Atom") for k in (3, 4)]
    them = (300.0, {k: 6 for k in range(5)})
    rk = _icon_round(feed, {"quadros": _icon_rows([them, (301.5, {0: 1, 1: 3, 2: 2, 3: 0, 4: 4})])})
    assert rk.icon_opening == ("Atom", "OPK") and rk.opening == ("Atom", "OPK")
    assert "o primeiro duelo" in rk.text()
    # a nossa a menos de 1 s da deles: empate, fica o do feed
    rk = _icon_round(feed, {"quadros": _icon_rows([them, (300.5, {0: 1, 1: 3, 2: 2, 3: 0, 4: 4})])})
    assert rk.icon_opening is None and rk.opening == ("Kason", "OPD")
    # a linha do feed a menos de meio segundo depois: fica o do feed
    late = [_feed(k, 300.3, victim="Kason") for k in range(3)] + [_feed(k, 303.0, killer="Atom") for k in (3, 4)]
    rk = _icon_round(late, {"quadros": _icon_rows([them])})
    assert rk.icon_opening is None and rk.opening == ("Kason", "OPD")


@pytest.mark.parametrize("dies, tiles, opening", [
    (None, 0, ("Gomez", "OPD")),            # a linha da morte dele não foi lida: vale o ícone
    (193.0, 3, ("Gomez", "OPD")),           # a até ICON_NEAR_S do ícone: é a mesma morte
    (193.5, 3, ("Atom", "OPK")),            # mais tarde: o ícone de 190 não é a morte dele
    (260.0, 2, ("Atom", "OPK")),
    (260.0, 1, ("Gomez", "OPD")),           # numa tela só: pode ser a de outro com o nome trocado
])
def test_who_dies_later_in_the_feed_did_not_die_at_the_icon(dies, tiles, opening):
    """O ícone do dono (o GMZ) apaga em 190, antes da 1ª linha do feed (a kill do Atom), e o feed só mostra a morte dele
    mais tarde: ninguém morre duas vezes no round, e fica o primeiro duelo do feed (WC 5/22 Nighthaven Labs round 2: o
    ícone do Atom apaga 55 s antes de ele morrer). A linha dele nunca some da conta das mortes."""
    feed = [_feed(k, 191.0, killer="Atom") for k in range(3)]
    if dies is not None:
        feed += [_feed(k, dies, victim="GMZ") for k in range(tiles)]
    for icons in (_icon_rows([(190.0, {0: 1, 1: 3, 2: 2, 3: 4, 4: 2})]),                       # o ícone do dono dela
                  _icon_rows([(190.0, {0: 1, 1: 3, 2: 2, 3: 0, 4: 2})], lost=(3, 190.5))):     # ... ou a barra perdida
        rk = _icon_round(feed, {"quadros": icons}, owners={3: "GMZ"})
        assert rk.opening == opening and "GMZ" in rk.died
        assert (rk.icon_opening is None) == (opening[1] == "OPK")


@pytest.mark.parametrize("dies, tiles, opening", [
    (None, 0, ("Gomez", "OPD")), (193.0, 3, ("Gomez", "OPD")), (193.5, 3, ("Kason", "OPD")), (260.0, 2, ("Kason", "OPD")),
    (260.0, 1, ("Gomez", "OPD")),
])
def test_who_dies_later_in_the_feed_is_not_the_first_death_of_the_icons_either(dies, tiles, opening):
    """O mesmo quando o feed também dá uma morte nossa ali, a do Kason: o ícone do dono (o GMZ) só troca o nome dela se o
    feed não o mostra morrendo mais tarde."""
    feed = [_feed(k, 190.5, victim="Kason") for k in range(3)]
    if dies is not None:
        feed += [_feed(k, dies, victim="GMZ") for k in range(tiles)]
    rk = _icon_round(feed, {"quadros": _icon_rows([(190.0, {0: 1, 1: 3, 2: 2, 3: 4, 4: 2})])}, owners={3: "GMZ"})
    assert rk.opening == opening and "GMZ" in rk.died


def test_the_icons_do_not_turn_around_the_order_of_the_feed():
    """(0.17.48) A kill que daria o nome do OPK entra no feed embaixo da morte do Kason (depois dela): a morte deles que
    os ícones viram antes não é essa, e o primeiro duelo fica o do feed (FaZe 5/3 Bank round 9)."""
    feed = [_feed(k, 301.5, victim="Kason") for k in range(3)] + [_feed(k, 302.5, killer="Atom") for k in range(3)]
    them = (300.0, {k: 6 for k in range(5)})
    rk = _icon_round(feed, {"quadros": _icon_rows([them, (301.5, {0: 1, 1: 3, 2: 2, 3: 0, 4: 4})])})
    assert rk.icon_opening is None and rk.opening == ("Kason", "OPD")


def test_many_deaths_at_once_are_the_grid_changing():
    """3 ou mais mortes no mesmo meio segundo não valem: é a barra mudando (a grade trocou de telas). No SSG 5/21
    Border round 2, a troca dava a morte do Kason, que estava vivo."""
    at = 302.0
    deaths = [(at, {0: 4, 1: 1, 2: 1, 3: 1, 4: 1}), (at + 0.2, {0: 2, 1: 2, 2: 2, 3: 2, 4: 2}),
              (at + 0.3, {k: 8 for k in range(5)})]
    feed = [_feed(k, 200.0, killer="Atom") for k in range(3)]
    rk = _icon_round(feed, {"quadros": _icon_rows(deaths)}, owners={0: "Kason"})
    assert rk.icon_deaths == [] and "Kason" not in rk.died


def test_decide_uses_the_icons_only_in_the_grid():
    """``decide`` com os ícones gravados (``icons``) aplica as regras na grade, depois do Objetivo; na live de uma tela
    só, não."""
    feed = [_feed(k, 301.0, victim="Kason") for k in range(3)] + [_feed(k, 303.0, killer="Atom") for k in (3, 4)]
    icons = {"quadros": _icon_rows([(300.0, {k: 6 for k in range(5)})])}
    for single, want in ((False, ("Atom", "OPK")), (True, None)):
        ev = RoundEvent(t_start=500.0, t_end=503.0, round_no=1, result="W", how="", confidence=1.0, cause="kills")
        KF.decide([MatchMap(1, [ev], name="Clubhouse")], feed, [], single=single, icons=icons)
        assert ev.kills.icon_opening == want


def test_the_tile_that_darkens_whole_names_no_one():
    """A tela que escurece inteira (3 ou mais ícones nossos dela apagando a até 1 s) não dá o nome pelo ícone do dono:
    no Tryout 5/5 Consulate round 11, os 5 ícones nossos da tela 2 apagaram juntos e o do dono dava a morte do dono
    da tela, que estava vivo. A queda continua contando para a morte vista nas outras telas."""
    assert I._dimmed({0: 300.0, 1: 300.5, 4: 300.8, 7: 300.2}) == {0, 1, 4}
    assert I._dimmed({4: 300.0, 1: 310.0, 7: 300.0, 8: 300.0}) == set()
    ours = {0: 1, 1: 3, 3: 0, 4: 2}
    one = [(299.5, {**ours, 2: I.OWNER_SLOT})]
    found = I.deaths(I.tile_series(_icon_rows(one)), 80.0, 499.5, owners={2: "Kason"})
    assert found[0].owners == ["Kason"]
    dim = one + [(300.0, {2: s}) for s in (0, 1, 2)]
    found = I.deaths(I.tile_series(_icon_rows(dim)), 80.0, 499.5, owners={2: "Kason"})
    assert found[0].t == 299.5 and found[0].slots[2] == I.OWNER_SLOT and found[0].owners == []


def test_who_still_kills_later_did_not_die_there():
    """Os ícones não dão a morte de quem o feed mostra matando depois (``_alive_after``): nem pela tela que perdeu a
    barra na morte de outro (Packer 8/19 Villa round 8), nem pelo ícone do dono (5F 8/21 Chalet round 2)."""
    both = [_feed(k, 200.0, killer="Atom") for k in range(3)] + [_feed(k, 310.0, killer="GMZ") for k in range(3)]
    bar = {"quadros": _icon_rows([(302.0, {0: 1, 1: 3, 2: 2, 3: 0, 4: 2})], lost=(3, 302.5))}
    icon = {"quadros": _icon_rows([(302.0, {0: 1, 1: 3, 2: 2, 3: 4, 4: 2})])}
    for icons in (bar, icon):
        assert _icon_round(both[:3], icons, owners={3: "GMZ"}).icon_deaths == [("GMZ", 302.0)]
        rk = _icon_round(both, icons, owners={3: "GMZ"})
        assert rk.icon_deaths == [] and "GMZ" not in rk.died


@pytest.mark.parametrize("kill,dead", [(303.0, True), (303.5, True), (305.0, True), (305.5, False)])
def test_the_trade_does_not_deny_the_death(kill, dead):
    """Na troca de kills a dele entra no feed logo depois de ele morrer, e o ícone apaga antes de as duas linhas
    entrarem: a kill a até ``ICON_NEAR_S`` do ícone não desmente a morte (Tryout 5/5 Lair round 7: 1,5 s)."""
    feed = [_feed(k, 200.0, killer="Atom") for k in range(3)] + [_feed(k, kill, killer="GMZ") for k in range(3)]
    bar = {"quadros": _icon_rows([(302.0, {0: 1, 1: 3, 2: 2, 3: 0, 4: 2})], lost=(3, 302.5))}
    icon = {"quadros": _icon_rows([(302.0, {0: 1, 1: 3, 2: 2, 3: 4, 4: 2})])}
    for icons in (bar, icon):
        rk = _icon_round(feed, icons, owners={3: "GMZ"})
        assert rk.icon_deaths == ([("GMZ", 302.0)] if dead else []) and ("GMZ" in rk.died) == dead


def _icon_events(events, icons, owners):
    """``_icon_rules`` num round com os eventos do feed já prontos."""
    rk = KF.RoundKills(events=events, died={e.who for e in events if e.kind == "morte"})
    ev = RoundEvent(t_start=500.0, t_end=503.0, round_no=1, result="W", how="", confidence=1.0, cause="kills", kills=rk)
    KF._icon_rules([(ev, 0.0, 500.0, 75.0)], icons, owners, maps=[0])
    return rk


def test_a_kill_of_uncertain_time_does_not_deny_the_death():
    """A kill da LATE (achada de novo depois do banner) e a emendada têm a hora de quando foram achadas, não a de
    quando ele matou: não dizem que ele estava vivo depois."""
    icons = {"quadros": _icon_rows([(302.0, {0: 1, 1: 3, 2: 2, 3: 4, 4: 2})])}
    first = KF.FeedEvent(200.0, "kill", "Atom", 1, 3)
    for sure, extra in ((True, {}), (False, {"late": True}), (False, {"spliced": ((3, 300.0),)})):
        rk = _icon_events([first, KF.FeedEvent(310.0, "kill", "GMZ", 1, 3, **extra)], icons, {3: "GMZ"})
        assert rk.icon_deaths == ([] if sure else [("GMZ", 302.0)])


def test_who_still_kills_later_is_not_the_first_duel():
    """O mesmo no primeiro duelo pelos ícones: a 1ª morte do round, com o nome só na barra que o GMZ perdeu ou no ícone
    do dono, não é OPD dele se ele ainda mata; fica o do feed."""
    icons = {"quadros": _icon_rows([(190.0, {0: 1, 1: 3, 2: 2, 3: 0, 4: 2})], lost=(3, 190.5))}
    feed = [_feed(k, 200.0, killer="Atom") for k in range(3)]
    assert _icon_round(feed, icons, owners={3: "GMZ"}).opening == (KF.OPENING_NAMES.get("GMZ", "GMZ"), "OPD")
    later = [_feed(k, 310.0, killer="GMZ") for k in range(3)]
    rk = _icon_round(feed + later, icons, owners={3: "GMZ"})
    assert rk.icon_opening is None and rk.opening == ("Atom", "OPK")
    # o feed e os ícones com OPD, nomes diferentes: o do ícone do dono só vale se ele não mata depois
    icons = {"quadros": _icon_rows([(199.8, {0: 1, 1: 3, 2: 2, 3: 4, 4: 2})])}
    feed = [_feed(k, 200.0, victim="Atom") for k in range(3)]
    assert _icon_round(feed, icons, owners={3: "Hotancold"}).opening == ("Hotancold", "OPD")
    later = [_feed(k, 310.0, killer="Hotancold") for k in range(3)]
    assert _icon_round(feed + later, icons, owners={3: "Hotancold"}).opening == ("Atom", "OPD")
    # com a morte dele no feed logo depois, os ícones estão certos: a kill de 310 é a de quem ele tinha derrubado
    died = [_feed(k, 201.5, victim="Hotancold") for k in range(3)]
    assert _icon_round(feed + died + later, icons, owners={3: "Hotancold"}).opening == ("Hotancold", "OPD")
    # a morte dele no feed noutra hora não confirma essa
    died = [_feed(k, 320.0, victim="Hotancold") for k in range(3)]
    assert _icon_round(feed + later + died, icons, owners={3: "Hotancold"}).opening == ("Atom", "OPD")


def _real_rounds():
    path = Path(__file__).parent / "data" / "icones_vivo_depois.json.gz"
    return {c["nome"]: c for c in json.loads(gzip.decompress(path.read_bytes()))["casos"]}


@pytest.mark.parametrize("name", ["packer_8_19_villa_r8", "5f_8_21_chalet_r2", "tryout_5_5_lair_r7",
                                  "jj_12_11_fim_do_round", "5_fears_5_7_fim_do_round"])
def test_real_rounds_alive_later_and_dead_at_the_end(name):
    """Rounds reais de treino, com os ícones das 5 telas e os eventos do feed:

    - Packer 8/19 Villa round 8 (o Atom, 3 kills depois) e 5F 8/21 Chalet round 2 (o Kason, a última kill do round): os
      ícones davam a morte de um vivo, conferidos linha a linha no feed das 5 telas;
    - Tryout 5/5 Lair round 7: a troca de kills do Hotancold, com a linha da morte dele tirada do feed: a kill entra
      1,5 s depois de o ícone apagar, e os ícones continuam dando a morte;
    - JJ 12/11 Border round 6 e 5 Fears 5/7 Fortress round 4: morte de verdade no fim do round (1,5 s antes do banner),
      com a linha dela tirada do feed: os ícones continuam dando, pela barra perdida e pelo ícone do dono."""
    case = _real_rounds()[name]
    events = [KF.FeedEvent(t, kind, who, n, tiles) for t, kind, who, n, tiles in case["eventos"]]
    in_feed = {e.who for e in events if e.kind == "morte"}
    rk = KF.RoundKills(events=events, died=set(in_feed))
    ev = RoundEvent(t_start=case["banner"], t_end=case["banner"] + 3, round_no=1, result=case["resultado"], how="",
                    confidence=1.0, cause="kills", kills=rk)
    KF._icon_rules([(ev, *case["janela"])], {"quadros": case["quadros"]}, {int(k): w for k, w in case["donos"].items()},
                   maps=[0])
    assert [w for w, _t in rk.icon_deaths] == case["dao"] and rk.died == in_feed | set(case["dao"])
    assert case["vivo"] not in rk.died
    if name.endswith("fim_do_round"):
        assert all(case["banner"] - t <= 2.0 for _w, t in rk.icon_deaths)
