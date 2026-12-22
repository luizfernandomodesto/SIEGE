"""O primeiro duelo da live de uma tela só (0.17.49): a morte de antes da 1ª linha do feed, pelas fotos da barra de cima
(``icones.read_photos``, ``killfeed.photo_opening``), e a "morte" sem quem matou que era a linha da kill entrando."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from r6rounds import feedocr as FO
from r6rounds import icones as I
from r6rounds import killfeed as KF
from r6rounds.rounds import MatchMap, RoundEvent

DATA = Path(__file__).parent / "data" / "barra_tela_unica.npz"
# (as fotos da barra do kills_linhas.npz dos 2 rounds; em 113,5 do JJ a barra não aparece na foto)
OURS_LOW = {True: "J", False: "Y"}      # V da faixa de baixo: 76 (morto) e 136 (vivo)
THEIRS_LOW = {True: "N", False: "c"}    # 92 e 152


def _photos() -> dict[str, np.ndarray]:
    z = np.load(DATA)
    return {k: cv2.imdecode(z[k], cv2.IMREAD_COLOR) for k in z.files}


def _code(ours: int, theirs: int) -> str:
    """``slot_code`` com os ``ours`` primeiros nossos e os ``theirs`` primeiros deles mortos."""
    return "".join("UUU" + OURS_LOW[k < ours] for k in range(5)) + "".join("UUU" + THEIRS_LOW[k < theirs] for k in range(5))


def _ev(t, kind, who, count=1):
    return KF.FeedEvent(t, kind, who, count, 1, {0: (t, 0)})


def _map(events, result="W", banner=190.0, **rk):
    kills, died = {}, set(rk.get("wiped", ()))
    for e in events:
        if e.kind == "kill":
            kills[e.who] = kills.get(e.who, 0) + e.count
        else:
            died.add(e.who)
    kills = rk.pop("kills", kills)
    ev = RoundEvent(t_start=banner, t_end=banner + 3, round_no=1, result=result, how="", confidence=1.0)
    ev.kills = KF.RoundKills(kills=kills, died=died, events=list(events), **rk)
    return MatchMap(1, [ev], name="Villa")


def _opening(match, photos):
    KF.photo_opening([match], photos)
    return match.rounds[0].kills.opening


def test_the_icons_are_read_in_the_real_photos_of_the_top_bar():
    """Os mortos de cada lado nas fotos, conferidos a olho: M80 10/12 Fortress round 1 e JJ 12/9 Villa round 1."""
    bars = _photos()
    dead = {k: None if (code := I.photo_code(b)) is None else I.photo_dead(code) for k, b in bars.items()}
    assert dead == {"m80_12_10_296.5": (2, 0), "m80_12_10_302.5": (4, 0),
                    "jj_12_9_113.5": None, "jj_12_9_114.5": (1, 2), "jj_12_9_119": (1, 4)}
    crops = {"barras": np.stack([bars["jj_12_9_119"], bars["jj_12_9_113.5"], bars["jj_12_9_114.5"]]),
             "barra_t": np.array([119.0, 113.5, 114.5]), "barra_linha": np.arange(3)}
    assert [t for t, _ in I.read_photos(crops)] == [114.5, 119.0]            # em ordem, sem a que não foi lida
    assert I.read_photos({"recortes": []}) is None and I.read_photos(None) is None


def test_an_icon_between_alive_and_dead_makes_the_photo_worthless():
    assert I.photo_dead(_code(2, 1)) == (2, 1) and I.photo_dead(_code(0, 0)) == (0, 0)
    dim = _code(2, 1)
    assert I.photo_dead(dim[:11] + "Q" + dim[12:]) is None                   # um nosso em 104 (a tela escurecendo)
    assert I.photo_dead(dim[:-1] + "U") is None                              # um deles em 120


def test_only_the_single_screen_readings_get_the_photos():
    crops = {"barras": np.stack([_photos()["jj_12_9_119"]]), "barra_t": np.array([119.0]), "barra_linha": np.array([0])}
    single = I.add_to_readings({"kills": {"linhas": [{}], "ocr": []}}, crops)["kills"]
    assert [t for t, _ in single[I.PHOTOS_KEY]] == [119.0]
    assert I.PHOTOS_KEY not in I.add_to_readings({"kills": {"linhas": [{}]}}, crops)["kills"]        # grade
    assert I.PHOTOS_KEY not in I.add_to_readings({"kills": {"linhas": [{}], "ocr": []}}, None)["kills"]
    kept = {"kills": {"ocr": [], I.PHOTOS_KEY: []}}
    assert I.add_to_readings(kept, crops)["kills"][I.PHOTOS_KEY] == []


JJ_VILLA_R1 = [_ev(112.0, "morte", "Spiritz"), _ev(113.0, "kill", "GMZ"), _ev(115.0, "kill", "Spiritz"),
               _ev(117.5, "kill", "Kason"), _ev(163.0, "morte", "Atom"), _ev(167.0, "morte", "Kason"),
               _ev(189.0, "kill", "GMZ")]
JJ_FEED = {"GMZ": 2, "Spiritz": 1, "Kason": 1}
JJ_PHOTOS = [[114.5, _code(1, 2)], [116.5, _code(1, 3)], [119.0, _code(1, 4)], [164.5, _code(2, 4)], [168.5, _code(3, 4)]]


def test_a_kill_before_the_first_line_is_the_opk_of_who_the_scoreboard_gives_it_to():
    """JJ 12/9 Villa round 1: a 1ª linha vista é a morte do Spiritz (o dono da tela; sem ele o HUD some), e a barra já
    tinha um deles morto a mais. O TAB dá 2 kills ao Kason, o feed leu 1: o primeiro duelo é o OPK do Kason."""
    fixed = {**JJ_FEED, "Kason": 2}
    assert _opening(_map(JJ_VILLA_R1, kills=fixed, feed_kills=JJ_FEED), JJ_PHOTOS) == ("Kason", "OPK")
    feed = ("Spiritz", "OPD")
    assert _opening(_map(JJ_VILLA_R1, kills=fixed, feed_kills=JJ_FEED), None) == feed      # leituras sem as fotos
    assert _opening(_map(JJ_VILLA_R1), JJ_PHOTOS) == feed                                  # sem o TAB, sem nome
    # o TAB troca a kill de um pelo outro, ou dá duas a mais: não há um nome só
    assert _opening(_map(JJ_VILLA_R1, kills={"GMZ": 1, "Spiritz": 1, "Kason": 2}, feed_kills=JJ_FEED), JJ_PHOTOS) == feed
    assert _opening(_map(JJ_VILLA_R1, kills={**JJ_FEED, "Kason": 3}, feed_kills=JJ_FEED), JJ_PHOTOS) == feed
    # com 4 kills no round, o morto a mais pode ser fogo amigo deles (ou quem saiu), e a kill do TAB a última
    four = {"GMZ": 1, "Spiritz": 1, "Kason": 2}
    assert _opening(_map(JJ_VILLA_R1[:-1], kills=four, feed_kills={**four, "Kason": 1}), JJ_PHOTOS) == feed
    # as fotos batem com as linhas: a kill que falta foi depois
    same = [[114.5, _code(1, 1)], [116.5, _code(1, 2)], [119.0, _code(1, 3)], [168.5, _code(3, 4)]]
    assert _opening(_map(JJ_VILLA_R1, kills=fixed, feed_kills=JJ_FEED), same) == feed
    # a 1ª foto longe da 1ª linha não diz o que veio antes dela
    assert _opening(_map(JJ_VILLA_R1, kills=fixed, feed_kills=JJ_FEED), JJ_PHOTOS[2:]) == feed


def test_a_line_found_late_is_not_a_death_before_the_first_line():
    """SR 12/16 Fortress rounds 10 e 11: a barra mostra a morte antes da linha dela, que o programa achou 1 a 3 s
    atrasada; nas fotos seguintes a conta fecha."""
    late = [_ev(112.0, "morte", "Spiritz"), _ev(116.0, "kill", "GMZ"), _ev(150.0, "kill", "GMZ"), _ev(160.0, "kill", "Atom", 2)]
    rk = dict(kills={"GMZ": 3, "Atom": 2}, feed_kills={"GMZ": 2, "Atom": 2})
    assert _opening(_map(late, **rk), [[113.5, _code(1, 1)], [117.5, _code(1, 1)], [151.5, _code(1, 2)]]) == ("Spiritz", "OPD")
    # nas únicas fotos, a linha que falta aparece logo depois de cada uma: também não vale
    assert _opening(_map(late, **rk), [[113.5, _code(1, 1)], [114.5, _code(1, 1)]]) == ("Gomez", "OPK")
    assert _opening(_map([*late[:1], _ev(115.0, "kill", "GMZ"), *late[2:]], **rk),
                    [[113.5, _code(1, 1)], [114.0, _code(1, 1)]]) == ("Spiritz", "OPD")


M80_FORTRESS_R1 = [_ev(295.0, "morte", "Spiritz"), _ev(298.5, "morte", "Atom"), _ev(299.5, "morte", "GMZ"),
                   _ev(308.5, "kill", "Kason"), _ev(327.0, "morte", "Kason")]
M80_PHOTOS = [[296.5, _code(2, 0)], [300.0, _code(4, 0)], [302.5, _code(4, 0)], [310.0, _code(4, 1)]]


def test_a_death_before_the_first_line_is_the_opd_of_who_only_the_banner_killed():
    """M80 10/12 Fortress round 1: na foto da 1ª linha (a morte do Spiritz) já há dois nossos mortos, e só o Hotancold
    não tem a morte no feed (o banner deu: time eliminado)."""
    match = _map(M80_FORTRESS_R1, "L", 327.0, wiped=["Hotancold"])
    assert _opening(match, M80_PHOTOS) == ("Hotancold", "OPD")
    assert "pelos ícones da barra de cima: o primeiro duelo" in match.rounds[0].kills.text()
    # dois sem a morte no feed: não dá para saber qual
    assert _opening(_map(M80_FORTRESS_R1[:-1], "L", 327.0, wiped=["Hotancold", "Kason"]), M80_PHOTOS) == ("Spiritz", "OPD")
    # uma foto só não basta
    assert _opening(_map(M80_FORTRESS_R1, "L", 327.0, wiped=["Hotancold"]), M80_PHOTOS[:1]) == ("Spiritz", "OPD")
    # o começo do round não está no vídeo: a conta não vale
    assert _opening(_map(M80_FORTRESS_R1, "L", 327.0, wiped=["Hotancold"], start_missing=True), M80_PHOTOS) == ("Spiritz", "OPD")


def test_who_left_the_match_is_not_the_first_death():
    """Quem saiu da partida fica com o ícone apagado o round inteiro: o time eliminado o põe entre os mortos e a barra tem um
    morto a mais em todas as fotos, mas ele não morreu antes da 1ª linha. No fim do round anterior, ou no começo do
    seguinte, o morto a mais também está lá."""
    def opening(before, after):
        match, photos = _map(M80_FORTRESS_R1, "L", 327.0, wiped=["Hotancold"]), list(M80_PHOTOS)
        this = match.rounds[0]
        for dead, t in ((before, 100.0), (after, 400.0)):
            if dead is not None:
                match.rounds += _map([_ev(t, "morte", "Atom")], "L", t + 60).rounds
                photos.append([t + 1.5, _code(dead, 0)])
        match.rounds.sort(key=lambda ev: ev.t_start)
        KF.photo_opening([match], sorted(photos))
        return this.kills.opening

    assert opening(None, None) == opening(1, 1) == ("Hotancold", "OPD")
    assert opening(2, None) == opening(None, 2) == ("Spiritz", "OPD")


def _line(t, n=8, pos=0):
    return KF.Line(0, t, n, [KF.Obs(t + 0.5 * i, pos, [(0.3, False, 0.3, False)] * len(KF.NAMES), (0, False, 0, False))
                             for i in range(4)])


def test_the_killer_nick_alone_of_a_kill_still_sliding_in_is_not_his_death():
    """Packer 6/5 Lair round 5: "GMZ matou MikeW", "GMZ matou Beeno" (a linha ainda entrando da direita, lida só "GMZ"),
    "sylo matou Spiritz", "sylo matou GMZ". A morte de verdade vem 3,5 s depois da falsa: ninguém morre duas vezes, e
    ele matou no meio."""
    lines = [_line(100.0), _line(100.5), _line(102.0), _line(103.5)]
    texts = [[0, 1, "GMZ.100T", 0.7], [0, 3, "GMZ.100T", 0.7],
             [1, 1, "GMZ.100TBeeno.SR", 0.7], [1, 3, "GMZ.100TBeeno.SR", 0.7],
             [2, 1, "sylo.SRSpiritz.100T", 0.7], [2, 3, "sylo.SRSpiritz.100T", 0.7],
             [3, 1, "sylo.SRGMZ.100T", 0.7], [3, 3, "sylo.SRGMZ.100T", 0.7]]
    match = MatchMap(1, [RoundEvent(t_start=300.0, t_end=303.0, round_no=1, result="W", how="", confidence=1.0)])
    KF.decide([match], FO.feed_lines(lines, texts), single=True)
    rk = match.rounds[0].kills
    assert rk.opening == ("Gomez", "OPK") and rk.kills == {"GMZ": 1} and rk.died == {"GMZ", "Spiritz"}
    # a troca: a morte lida só "GMZ", a kill dele meio segundo depois, e a mesma linha da morte achada de novo uma fileira
    # acima (a kill a empurrou), agora com quem matou: é a morte dele, e ela abre o round
    traded = [_line(100.0), _line(100.5), _line(102.0, pos=1)]
    KF.decide([match], FO.feed_lines(traded, [*texts[:4], [2, 1, "sylo.SRGMZ.100T", 0.7], [2, 3, "sylo.SRGMZ.100T", 0.7]]),
              single=True)
    assert match.rounds[0].kills.opening == ("Gomez", "OPD")
    # sem a morte de verdade depois da kill, a sem quem matou fica (a armadilha de quem já morreu mata depois)
    KF.decide([match], FO.feed_lines(lines[:3], texts[:6]), single=True)
    assert match.rounds[0].kills.opening == ("Gomez", "OPD")
