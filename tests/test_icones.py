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
    [(hora, {tela: ícone})]: o ícone apaga nessa hora e fica apagado. ``lost``: (tela, hora[, hora em que volta]) em que
    a tela perde a barra (a câmera da morte)."""
    rows = []
    for tile in tiles:
        for i in range(int((t1 - t0) / 0.5)):
            t = t0 + 0.5 * i
            dead = {by[tile] for when, by in deaths if t >= when and tile in by}
            found = 0 if lost and lost[0] == tile and lost[1] <= t < (*lost, t1)[2] else 1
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


@pytest.mark.parametrize("dies, opening", [(None, ("Kason", "OPD")), (260.0, ("Atom", "OPK"))])
def test_who_dies_later_does_not_pass_the_first_duel_to_another(dies, opening):
    """A tela do GMZ perde a barra na 1ª morte do round, que o feed diz que é a do Kason, depois da kill do Atom. O OPD é
    do Kason; com o GMZ morrendo mais tarde no feed, a hora dos ícones não vale, e fica o primeiro duelo do feed."""
    feed = [_feed(k, 191.0, killer="Atom") for k in range(3)] + [_feed(k, 192.0, victim="Kason") for k in range(3)]
    if dies is not None:
        feed += [_feed(k, dies, victim="GMZ") for k in range(3)]
    icons = {"quadros": _icon_rows([(190.0, {0: 1, 1: 3, 2: 2, 3: 0, 4: 2})], lost=(3, 190.5))}
    rk = _icon_round(feed, icons, owners={3: "GMZ"})
    assert rk.opening == opening and rk.died == {"Kason"} | ({"GMZ"} if dies is not None else set())


@pytest.mark.parametrize("owners", [{1: "GMZ", 3: "Kason"}, {1: "Kason", 3: "GMZ"}])
@pytest.mark.parametrize("told, opening", [(None, ("Kason", "OPD")), ("Spiritz", ("Atom", "OPK"))])
def test_two_owners_in_the_first_death_do_not_depend_on_the_order_of_the_tiles(owners, told, opening):
    """Na 1ª morte do round apaga o ícone do dono em 2 telas, a do GMZ e a do Kason, e o feed mostra o GMZ morrendo só mais
    tarde: o OPD é do Kason, venha a tela dele antes ou depois da do GMZ. Se o feed diz que aquela morte é a de outro (o
    Spiritz), não é de nenhum dos dois, e fica o primeiro duelo do feed."""
    feed = [_feed(k, 191.0, killer="Atom") for k in range(3)] + [_feed(k, 260.0, victim="GMZ") for k in range(3)]
    if told is not None:
        feed += [_feed(k, 192.0, victim=told) for k in range(3)]
    rk = _icon_round(feed, {"quadros": _icon_rows([(190.0, {0: 1, 1: 4, 2: 2, 3: 4, 4: 2})])}, owners=owners)
    assert rk.opening == opening and rk.died == {"GMZ", told or "Kason"}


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


def _real_round(case, rows):
    events = [KF.FeedEvent(t, kind, who, n, tiles) for t, kind, who, n, tiles in case["eventos"]]
    rk = KF.RoundKills(events=events, died={e.who for e in events if e.kind == "morte"})
    ev = RoundEvent(t_start=case["banner"], t_end=case["banner"] + 3, round_no=1, result=case["resultado"], how="",
                    confidence=1.0, cause="kills", kills=rk)
    KF._icon_rules([(ev, *case["janela"])], {"quadros": rows}, {int(k): w for k, w in case["donos"].items()}, maps=[0])
    return rk


@pytest.mark.parametrize("name", ["packer_8_19_villa_r8", "5f_8_21_chalet_r2", "packer_8_19_villa_r5", "tryout_5_5_lair_r7",
                                  "jj_12_11_fim_do_round", "5_fears_5_7_fim_do_round"])
def test_real_rounds_alive_later_and_dead_at_the_end(name):
    """Rounds reais de treino, com os ícones das 5 telas e os eventos do feed:

    - Packer 8/19 Villa round 8 (o Atom, 3 kills depois) e 5F 8/21 Chalet round 2 (o Kason, a última kill do round): os
      ícones davam a morte de um vivo, conferidos linha a linha no feed das 5 telas;
    - Packer 8/19 Villa round 5: o GMZ morre, com a linha no feed, e a kill dele entra 20 s depois; a morte continua, e
      os ícones não dão a de mais ninguém;
    - Tryout 5/5 Lair round 7: a troca de kills do Hotancold, com a linha da morte dele tirada do feed: a kill entra
      1,5 s depois de o ícone apagar, e os ícones continuam dando a morte;
    - JJ 12/11 Border round 6 e 5 Fears 5/7 Fortress round 4: morte de verdade no fim do round (1,5 s antes do banner),
      com a linha dela tirada do feed: os ícones continuam dando, pela barra perdida e pelo ícone do dono."""
    case = _real_rounds()[name]
    rk = _real_round(case, case["quadros"])
    in_feed = {e.who for e in rk.events if e.kind == "morte"}
    assert [w for w, _t in rk.icon_deaths] == case["dao"] and rk.died == in_feed | set(case["dao"])
    assert case["vivo"] not in rk.died
    if name.endswith("fim_do_round"):
        assert all(case["banner"] - t <= 2.0 for _w, t in rk.icon_deaths)


OTHER = {0: 1, 1: 3, 2: 2, 3: 0, 4: 2}            # a morte de um nosso sem dono de tela conhecido (nenhum 5º ícone)


def test_the_death_the_feed_already_gave_is_not_of_who_lost_the_bar():
    """Uma morte dos ícones é de uma pessoa só (5F 8/26 Kafe rounds 9 e 12): a tela do GMZ perdeu a barra na morte do
    Spiritz, que o feed dá. O mesmo no 2º ícone do dono da mesma morte (Outlast 6/4 Consulate round 2)."""
    kill = [_feed(k, 200.0, killer="Atom") for k in range(3)]
    dead = kill + [_feed(k, 302.5, victim="Spiritz") for k in range(3)]
    bar = {"quadros": _icon_rows([(302.0, OTHER)], lost=(3, 302.5))}
    icon = {"quadros": _icon_rows([(302.0, {**OTHER, 1: 4, 3: 4})])}
    for icons, owners in ((bar, {3: "GMZ"}), (icon, {1: "Spiritz", 3: "GMZ"})):
        assert "GMZ" in _icon_round(kill, icons, owners=owners).died
        rk = _icon_round(dead, icons, owners=owners)
        assert rk.icon_deaths == [] and rk.died == {"Spiritz"}


def test_two_of_ours_dying_together_with_one_line_in_the_feed():
    """O contrário: os ícones mostram 2 mortes nossas quase juntas, e o feed deu uma. A que sobra é a de quem perdeu a
    barra, mesmo que a linha do outro case com a dela na hora."""
    feed = [_feed(k, 200.0, killer="Atom") for k in range(3)] + [_feed(k, 302.0, victim="Spiritz") for k in range(3)]
    second = {0: 0, 1: 1, 2: 0, 3: 1, 4: 1}
    for lost, one, two in (((3, 302.5), 302.0, 303.5), ((3, 303.9), 301.5, 303.5)):
        icons = {"quadros": _icon_rows([(one, OTHER), (two, second)], lost=lost)}
        assert [w for w, _t in _icon_round(feed, icons, owners={3: "GMZ"}).icon_deaths] == ["GMZ"]


def test_the_second_death_that_few_tiles_show_still_counts():
    """A conta de cada tela não chega às 2 mortes (cada uma vista em 3 das 5 telas), mas sobra uma morte dos ícones sem
    nome a até 2 s: a de quem perdeu a barra vale, mesmo com a linha do feed mais perto dela (Tryout 5/5 Consulate
    round 5)."""
    feed = [_feed(k, 200.0, killer="Atom") for k in range(3)] + [_feed(k, 302.0, victim="Spiritz") for k in range(3)]
    icons = {"quadros": _icon_rows([(302.0, {0: 1, 1: 3, 2: 2}), (304.0, {2: 0, 3: 1, 4: 1})], lost=(3, 302.5))}
    assert I.ours_out(I.tile_series(icons["quadros"]), 80.0, 499.5) == 1
    assert _icon_round(feed, icons, owners={3: "GMZ"}).icon_deaths == [("GMZ", 302.0)]


def test_the_feed_gives_the_death_to_someone_whose_own_tile_shows_alive():
    """O feed leu Spiritz na morte do GMZ, e a tela do Spiritz segue com o ícone dele aceso: o nome do feed está errado, e a
    morte é de quem perdeu a barra, mesmo que a tela dele não volte. Com o ícone do Spiritz apagado, ela é do Spiritz."""
    feed = [_feed(k, 200.0, killer="Atom") for k in range(3)] + [_feed(k, 302.5, victim="Spiritz") for k in range(3)]
    for slot, dies in ((3, True), (4, False)):
        icons = {"quadros": _icon_rows([(302.0, {**OTHER, 1: slot})], lost=(3, 302.5))}
        rk = _icon_round(feed, icons, owners={1: "Spiritz", 3: "GMZ"})
        assert rk.icon_deaths == ([("GMZ", 302.0)] if dies else []) and rk.died == {"Spiritz"} | ({"GMZ"} if dies else set())


@pytest.mark.parametrize("t", [250.0, 350.0])
def test_the_deaths_the_icons_gave_are_known_too(t):
    """2 mortes nossas nas telas: a do Kason, que o feed perdeu e o ícone do dono deu, e a do Spiritz, do feed. Não sobra
    nenhuma para o GMZ, que perdeu a barra na do Spiritz, venha a do Kason antes ou depois dela."""
    feed = [_feed(k, 200.0, killer="Atom") for k in range(3)] + [_feed(k, 302.5, victim="Spiritz") for k in range(3)]
    icons = {"quadros": _icon_rows([(t, {0: 0, 1: 1, 2: 4, 3: 1, 4: 1}), (302.0, OTHER)], lost=(3, 302.5))}
    rk = _icon_round(feed, icons, owners={2: "Kason", 3: "GMZ"})
    assert rk.icon_deaths == [("Kason", t)] and rk.died == {"Kason", "Spiritz"}


@pytest.mark.parametrize("t", [250.0, 350.0])
def test_the_death_named_by_the_order_of_the_icons_is_known_too(monkeypatch, t):
    """O mesmo com a do Kason dada pela ordem dos ícones no mapa (``_order_name``), sem o dono da tela dele."""
    monkeypatch.setattr(KF, "_order_name", lambda d, order: "Kason" if d.side == "nosso" and d.t == t else None)
    feed = [_feed(k, 200.0, killer="Atom") for k in range(3)] + [_feed(k, 302.5, victim="Spiritz") for k in range(3)]
    icons = {"quadros": _icon_rows([(t, {0: 0, 1: 1, 2: 0, 3: 1, 4: 1}), (302.0, OTHER)], lost=(3, 302.5))}
    ev = RoundEvent(t_start=500.0, t_end=503.0, round_no=1, result="W", how="", confidence=1.0, cause="kills")
    KF.decide([MatchMap(1, [ev], name="Fortress")], feed)
    KF._icon_rules(KF._windows([MatchMap(1, [ev], name="Fortress")]), icons, {3: "GMZ"}, maps=[0])
    assert ev.kills.icon_deaths == [("Kason", t)]


def test_only_as_many_deaths_as_the_tiles_show():
    """3 mortes nossas nas telas e 2 no feed, com a tela de outro perdendo a barra em cada uma das 2: a que falta é uma só,
    e só um deles ganha a morte."""
    feed = [_feed(k, 200.0, killer="Atom") for k in range(3)] + [
        _feed(k, t, victim=w) for t, w in ((302.5, "Spiritz"), (350.5, "Hotancold")) for k in range(3)]
    rows = _icon_rows([(302.0, OTHER), (350.0, {0: 0, 1: 1, 2: 0, 3: 1, 4: 1}), (400.0, {0: 2, 1: 0, 2: 1, 3: 2, 4: 0})])
    for r in rows:
        r[2] = 0 if r[1] in (3, 4) and r[0] >= {3: 302.5, 4: 350.5}[r[1]] else 1
    rk = _icon_round(feed, {"quadros": rows}, owners={3: "GMZ", 4: "Kason"})
    assert rk.icon_deaths == [("GMZ", 302.0)] and rk.died == {"Spiritz", "Hotancold", "GMZ"}


def test_who_still_kills_is_not_one_of_the_known_deaths():
    """A 2ª morte das telas dá o nome do Atom, que ainda mata depois: não se sabe de quem ela é, e a conta (2 nas telas, 1 no
    feed) dá a que falta ao GMZ, que perdeu a barra e não voltou."""
    feed = [_feed(k, 302.5, victim="Spiritz") for k in range(3)] + [_feed(k, 400.0, killer="Atom") for k in range(3)]
    icons = {"quadros": _icon_rows([(302.0, OTHER), (350.0, {0: 4, 1: 1, 2: 0, 3: 1, 4: 1})], lost=(3, 302.5))}
    rk = _icon_round(feed, icons, owners={0: "Atom", 3: "GMZ"})
    assert rk.icon_deaths == [("GMZ", 302.0)] and rk.died == {"GMZ", "Spiritz"}


def test_who_lost_the_bar_and_died_later_has_the_later_death():
    """O GMZ perde a barra na morte do Spiritz, volta uns segundos e morre depois: a morte dele é a do ícone do dono, e a
    1ª do round continua a do Spiritz."""
    kill = [_feed(k, 220.0, killer="Atom") for k in range(3)]
    dead = [_feed(k, 202.0, victim="Spiritz") for k in range(3)]
    icons = {"quadros": _icon_rows([(201.0, OTHER), (350.0, {0: 0, 1: 1, 2: 1, 3: 4, 4: 1})], lost=(3, 201.5, 216.0))}
    rk = _icon_round(dead + kill, icons, owners={3: "GMZ"})
    assert rk.icon_deaths == [("GMZ", 350.0)] and rk.opening == ("Spiritz", "OPD")


def test_the_tile_back_with_the_owner_icon_out_beats_the_name_in_the_feed():
    """O feed leu o nome errado (Spiritz) na morte do GMZ: a tela dele perde a barra e volta, com ele olhando um
    companheiro, com o ícone do dono apagado. É prova da morte: ela e o primeiro duelo são dele. A tela que não volta não
    prova nada, e fica o nome do feed."""
    for t, opening in ((302.0, ("Atom", "OPK")), (190.0, (KF.OPENING_NAMES.get("GMZ", "GMZ"), "OPD"))):
        feed = [_feed(k, 200.0, killer="Atom") for k in range(3)] + [_feed(k, t + 1.0, victim="Spiritz") for k in range(3)]
        others = {k: v for k, v in OTHER.items() if k != 3}
        for back, dies in ((t + 4.0, True), (t + 400.0, False)):
            icons = {"quadros": _icon_rows([(t, others), (back, {3: 4})], lost=(3, t + 0.5, back))}
            rk = _icon_round(feed, icons, owners={3: "GMZ"})
            assert rk.icon_deaths == ([("GMZ", t)] if dies else []) and rk.died == {"Spiritz"} | ({"GMZ"} if dies else set())
            assert rk.opening == (opening if dies or t > 200.0 else ("Spiritz", "OPD"))


def test_the_late_line_of_the_feed_tells_no_death():
    """A morte achada só no fim da linha (LATE) não tem hora certa: não diz de quem é a morte dos ícones."""
    d = I.IconDeath(302.0, "nosso", OTHER, lost=["GMZ"])
    line = KF.FeedEvent(302.5, "morte", "Spiritz", 1, 3)
    assert KF._told_by_feed([d], [line]) == {id(d): "Spiritz"}
    line.late = True
    assert KF._told_by_feed([d], [line]) == {}


def test_the_first_duel_of_the_feed_is_not_of_who_lost_the_bar():
    """A 1ª morte do round, que o feed dá 1 s depois (o Spiritz), não vira OPD de quem perdeu a barra nela. Com outra
    morte nossa logo depois, a 1ª é mesmo a dele, e a linha do feed é da 2ª."""
    feed = [_feed(k, 202.0, victim="Spiritz") for k in range(3)] + [_feed(k, 220.0, killer="Atom") for k in range(3)]
    one = {"quadros": _icon_rows([(201.0, OTHER)], lost=(3, 201.5))}
    assert _icon_round(feed, one, owners={3: "GMZ"}).opening == ("Spiritz", "OPD")
    two = {"quadros": _icon_rows([(200.5, OTHER), (202.1, {0: 0, 1: 1, 2: 0, 3: 1, 4: 1})], lost=(3, 201.0))}
    rk = _icon_round(feed, two, owners={3: "GMZ"})
    assert rk.opening == (KF.OPENING_NAMES.get("GMZ", "GMZ"), "OPD") and rk.died == {"GMZ", "Spiritz"}


def test_the_owner_icon_back_without_color_is_not_lit():
    """O ícone do dono que volta claro e com menos cor não prova que ele está vivo (Tryout 5/7 Kafe round 3: o Atom morreu, e
    volta com 90% do brilho e 77% da cor de antes), nem que morreu (Tryout Weibo 5/6, em 9923,5: o Spiritz, com 91% e 82%,
    mata 4 depois). Escuro como o de um morto, prova."""
    ts = np.arange(280.0, 330.0, 0.5)
    found = np.where((ts >= 302.0) & (ts < 306.0), 0.0, 1.0)
    for color, lit in ((150, True), (110, None), (60, False)):
        a = np.full((len(ts), 10, 4), 200.0)
        a[:, :, 1] = np.where(ts < 302.0, 150, color)[:, None]
        assert I._lit_after((ts, a, found), 301.5) is lit
    assert I._lit_after((ts, a, np.where(ts < 302.0, 1.0, 0.0)), 301.5) is None      # a tela não voltou: não se sabe


def test_the_owner_icon_alone_beats_the_name_in_the_feed():
    """O ícone do dono sozinho na morte continua dando o nome: aí é o feed que leu o nick errado."""
    feed = [_feed(k, 200.0, killer="Atom") for k in range(3)] + [_feed(k, 302.5, victim="Spiritz") for k in range(3)]
    rk = _icon_round(feed, {"quadros": _icon_rows([(302.0, {**OTHER, 3: 4})])}, owners={3: "GMZ"})
    assert rk.icon_deaths == [("GMZ", 302.0)]


def test_the_order_of_the_icons_beats_the_name_in_the_feed(monkeypatch):
    """O nome pela ordem dos ícones no mapa também: com os nicks ainda não aprendidos, o feed lê o Kason como Atom
    (Shopify 6/4 Fortress round 2)."""
    monkeypatch.setattr(KF, "_order_name", lambda d, order: "Kason" if d.side == "nosso" else None)
    feed = [_feed(k, 200.0, killer="GMZ") for k in range(3)] + [_feed(k, 302.5, victim="Atom") for k in range(3)]
    ev = RoundEvent(t_start=500.0, t_end=503.0, round_no=1, result="W", how="", confidence=1.0, cause="kills")
    KF.decide([MatchMap(1, [ev], name="Fortress")], feed)
    KF._icon_rules(KF._windows([MatchMap(1, [ev], name="Fortress")]), {"quadros": _icon_rows([(302.0, OTHER)])}, {}, maps=[0])
    assert ev.kills.icon_deaths == [("Kason", 302.0)]


def test_the_tile_back_with_the_owner_icon_lit_is_of_someone_alive():
    """A tela que perdeu a barra por uns segundos e volta com o ícone do dono aceso é de um vivo: não dá a morte nem o
    primeiro duelo dele, mesmo sem a linha de quem morreu no feed. Sem voltar, ou só com um quadro, continua dando."""
    feed = [_feed(k, 200.0, killer="Atom") for k in range(3)]
    for t, opening in ((302.0, ("Atom", "OPK")), (190.0, (KF.OPENING_NAMES.get("GMZ", "GMZ"), "OPD"))):
        for back, dies in ((t + 5.0, False), (t + 14.5, True), (t + 400.0, True)):
            rk = _icon_round(feed, {"quadros": _icon_rows([(t, OTHER)], lost=(3, t + 0.5, back))}, owners={3: "GMZ"})
            assert (rk.icon_deaths == [("GMZ", t)], "GMZ" in rk.died) == (dies, dies)
            assert rk.opening == (opening if dies else ("Atom", "OPK"))


def test_how_many_of_ours_are_out_at_the_end():
    """``ours_out``: os ícones nossos que caíram e ficaram apagados, a mediana das telas (a de baixo nas pares)."""
    rows = _icon_rows([(300.0, OTHER), (300.2, {k: 7 for k in range(5)}), (400.0, {0: 0, 1: 1, 2: 0})])
    assert I.ours_out(I.tile_series(rows), 80.0, 499.5) == 2
    assert I.ours_out(I.tile_series([r for r in rows if r[1]]), 80.0, 499.5) == 1
    assert I.ours_out({}, 80.0, 499.5) == 0


@pytest.mark.parametrize("name", ["5f_8_26_kafe_r9", "5f_8_26_kafe_r12", "5f_8_26_kafe_r12_sem_a_linha_do_kason"])
def test_real_rounds_the_bar_lost_when_another_died(name):
    """5F 8/26 Kafe (treino), com os ícones das 5 telas e os eventos do feed: a tela de um vivo perdeu a barra na morte
    de outro, e ele não mata mais no round (o Atom no 9, o GMZ no 12). Com a linha da morte do Kason tirada do feed, os
    ícones continuam dando a dele, e só ela."""
    path = Path(__file__).parent / "data" / "icones_outro_morreu.json.gz"
    cases = {c["nome"]: c for c in json.loads(gzip.decompress(path.read_bytes()))["casos"]}
    case = cases[name]
    rk = _real_round(case, cases[case.get("quadros_de", name)]["quadros"])
    assert [w for w, _t in rk.icon_deaths] == case["dao"] and case["vivo"] not in rk.died
