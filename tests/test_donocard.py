"""Dono de cada tela da grade pelo nick do card da direita na escolha de operador (``donocard``) e a
verificação do dono em cada trecho da grade (``donocard.segment_owners``, em ``objective.decide``).

O analista: a grade de 4 telas nunca é planejada, é alguém que caiu ou fechou a tela; quando isso
acontece, é bom verificar de novo qual tela é de quem."""

from __future__ import annotations

import gzip
import json
import os
import types
from pathlib import Path

import cv2
import numpy as np
import pytest

from r6rounds import donocard as D
from r6rounds import killfeed as KF
from r6rounds import objective as OBJ
from r6rounds import feedalt, readings
from r6rounds.banner import Reading
from r6rounds.rounds import Detection, MatchMap, RoundEvent

HERE = Path(__file__).parent
DATA = HERE / "data" / "donocard_telas.npz"
# Faixas pequenas de telas de lives de treino, a 2 quadros por segundo (como a passada do kill
# feed). "pos": a faixa da fileira de cards (PNG, sem perda) e o nome-base do card da direita (o
# dono da tela, conferido no próprio quadro); "neg": a metade de baixo de telas sem a fileira (JPEG).
# SSG 6/16 pt2 (grade de 4, telas de 806x450): a tela de baixo à esquerda é do Kason (no 19,5 s;
# "parada" é a mesma tela 2 s antes, quando o OCR leu "Kssm.100T") e a de baixo à direita, do
# Spiritz (o OCR lê "Spam:100r": sem nome). 5F 10/28 mapa 3 (telas de 836x468): GMZ em cima à
# esquerda, Hotancold em cima à direita, Atom embaixo à esquerda. Negativos: 5F 6/3 (área de
# trabalho, TAB, fase de bans), SSG 6/16 pt2 (jogo com a mira do fuzil branco, "NO BAN PHASE", a
# aba OPERATORS com a grade de ícones e a aba LOCATIONS) e DZ 10/12 Kafe (jogo nos quadros em que
# o portão da 1ª versão quase disparou).


def _cases() -> list[tuple[str, str, str]]:
    z = np.load(DATA)
    return [tuple(c.split("|")) for c in z["casos"]]


def _tile(name: str) -> np.ndarray:
    """A tela no tamanho original, preta fora da faixa gravada."""
    z = np.load(DATA)
    h, w, y0 = (int(v) for v in z[name + "_geo"])
    band = cv2.imdecode(z[name], cv2.IMREAD_COLOR)
    tile = np.zeros((h, w, 3), np.uint8)
    tile[y0:y0 + band.shape[0]] = band
    return tile


CASES = _cases()
POSITIVE = {name: truth for name, kind, truth in CASES if kind == "pos"}
NEGATIVE = sorted(name for name, kind, _ in CASES if kind == "neg")


@pytest.fixture(scope="module")
def reader():
    from r6rounds.banner import BannerReader

    return BannerReader()


def test_the_cases_are_small_and_cover_both_kinds():
    assert len(POSITIVE) == 6 and len(NEGATIVE) == 10
    assert DATA.stat().st_size < 600_000


# ---- portão: a fileira de plaquinhas ---------------------------------------------------------------

@pytest.mark.parametrize("name", sorted(POSITIVE))
def test_row_of_plates_on_operator_select(name):
    """Na escolha de operador da grade de 4: 5 plaquinhas encostadas (4 com quem caiu: o vão vale
    2 passos) e a da direita perto da borda direita."""
    tile = _tile(name)
    row = D.plate_row(tile)
    assert row is not None
    assert len(row["plates"]) >= D.MIN_PLATES and D.regular(row["plates"])
    assert row["plates"][-1][1] >= D.RIGHT_X1 * tile.shape[1]
    assert D.ROW_Y[0] * tile.shape[0] <= row["y"][0] < row["y"][1] <= D.ROW_Y[1] * tile.shape[0]


@pytest.mark.parametrize("name", NEGATIVE)
def test_no_row_on_bans_desktop_tab_or_game(name):
    assert D.plate_row(_tile(name)) is None


def _grid_tiles(path: Path):
    from r6rounds.layout import LayoutTracker

    frame = cv2.imread(str(path))
    return [frame[t.y:t.y + t.h, t.x:t.x + t.w] for t in LayoutTracker().update(frame)]


@pytest.mark.parametrize("image", ["grid_spawn_select_2-5.webp", "grid_lost_round11.webp", "grid_won_round1.webp"])
def test_no_row_on_other_grid_screens(image):
    """Aba LOCATIONS (o mapa), fim de round ganho e perdido, nas 5 telas da grade."""
    tiles = _grid_tiles(HERE / "data" / image)
    assert len(tiles) == 5
    assert all(D.plate_row(tile) is None for tile in tiles)


@pytest.mark.parametrize("image", ["lost_round11_pov2.jpg", "lost_round11_pov3.jpg", "scoreboard_pov0.jpg",
                                   "scoreboard_pov1.jpg", "m80_10_12_tab_na_fase_de_bans_3-3.jpg"])
def test_no_row_on_scoreboard_or_tab_tiles(image):
    assert D.plate_row(cv2.imread(str(HERE / "data" / image))) is None


# ---- leitura do nick -----------------------------------------------------------------------------

@pytest.mark.parametrize("name", sorted(POSITIVE))
def test_nick_of_the_right_card(reader, name):
    """O card da direita é o do dono da tela. Na tela da grade de 4 o OCR lê o nick inteiro na
    maioria dos quadros; quando erra, não dá nome (nunca o de outro jogador)."""
    got = D.read_owner(reader, _tile(name))
    assert got is not None
    who, score, text = got
    assert who in (None, POSITIVE[name]), (who, text)
    if name in ("ssg_6_16_bl_kason", "5f_10_28_tl_gmz", "5f_10_28_tr_hotancold", "5f_10_28_bl_atom"):
        assert who == POSITIVE[name], text


# telas de 626x352 da grade de 5 já no repositório (escolha de operador, tela READY): o nick tem
# 4-5 px e o OCR quase nunca acerta; o que conta é nunca dar o nome de outro jogador
SMALL = {"c9_6_29_bank_round11_tela_1080p.png": "Hotancold", "c9_6_29_chalet_round10_tela_1080p.png": "Hotancold",
         "c9_6_29_chalet_round4_tela_1080p.png": "Hotancold", "liquid_11_3_lair_round5_tela_1080p.png": "Atom",
         "m80_6_30_pronto_um_nome_de_cada_lado.jpg": "Kason", "ol_9_29_villa_round5_tela_1080p.png": "Hotancold",
         "sr_8_31_lair_round11_tela_1080p.png": "Hotancold", "sr_8_31_pronto_cinco_nomes.jpg": "Hotancold",
         "tl_11_1_kafe_round5_tela_1080p.png": "Hotancold"}


@pytest.mark.parametrize("image", sorted(SMALL))
def test_small_grid_tile_never_gives_another_player(reader, image):
    tile = cv2.imread(str(HERE / "data" / image))
    row = D.plate_row(tile)
    assert row is not None and len(row["plates"]) == 5
    who, _, text = D.read_owner(reader, tile, row)
    assert who in (None, SMALL[image]), text


@pytest.mark.parametrize("text,name", [
    ("Kason.100T", "Kason"), ("Kason.SSG", "Kason"), ("Kasom.100T", "Kason"), ("hotancold.M80", "Hotancold"),
    ("Hotancalkd.100T", "Hotancold"), ("Hotarcih.100T", "Hotancold"), ("GNR.100T", "GMZ"), ("Gmz.SSG", "GMZ"),
    ("Atam.100Y", "Atom"), ("Atorn.100T", "Atom"), ("5piritz.100T", "Spiritz"), ("Spiritz.M80", "Spiritz"),
    ("YOU", None), ("Spsbet", None), ("Spam:100r", None), ("Kssm.100T", None), ("Hoanor", None), ("Son.100T", None),
    (".10", None), ("", None), ("R.100T", None), ("TN.100T", None), ("Heexa7OOT", None),
    ("amcor", None), ("amr", None),       # DZ 10/12 Kafe: o "Spiritz.100T" da tela de 626 (a 0,5 do Atom)
])
def test_player_is_the_base_name_never_the_tag(text, name):
    """Só o nome-base conta: "Kason.SSG" (janela de transferência) é o Kason, "hotancold.M80" é o
    Hotancold; "YOU" (o cliente do Hotancold troca o próprio nome) nunca vira nome."""
    assert D.player(text) == name


@pytest.mark.parametrize("text,name,strict", [
    ("Kason.100T", "Kason", True), ("Kasom.100T", "Kason", True), ("GNZ.100T", "GMZ", True),
    ("Hotarcih.100T", "Hotancold", True), ("GNR.100T", "GMZ", False), ("GAC.100T", "GMZ", False),
    # nicks de quem não é dos 5 (um reserva ou stand-in) só passam pela 2ª chance
    ("Kenzo.100T", "Kason", False), ("Gab.100T", "GMZ", False), ("Gru.SSG", "GMZ", False),
    ("Spoiled.M80", "Spiritz", False), ("Hellfire1.100T", "Hotancold", False), ("Abcd.100T", "Atom", False),
    ("YOU", None, False), ("", None, False),
])
def test_classify_tells_the_strict_rule_from_the_second_chance(text, name, strict):
    """A 2ª chance (o tamanho e a 1ª letra antes do ponto) pega o nick mal lido ("GNR.100T"), mas
    também o de quem não é do time: a leitura diz se o nome saiu pela regra estrita."""
    assert D.classify(text) == (name, strict)


# ---- captura na passada do kill feed --------------------------------------------------------------

class _Reader:
    """OCR de mentira: devolve os textos na ordem e conta as chamadas."""

    def __init__(self, *texts):
        self.texts, self.calls = list(texts), 0

    def recognize(self, crop):
        self.calls += 1
        return (self.texts.pop(0) if self.texts else "Kason.100T"), 0.6


def _noisy(tile: np.ndarray, seed: int) -> np.ndarray:
    """A mesma tela com outro ruído nas partes escuras (as letras do nick: outro quadro da tela em
    movimento, o recorte muda; as plaquinhas claras ficam como estão)."""
    noise = np.random.default_rng(seed).integers(-30, 31, tile.shape[:2] + (1,))
    dark = (tile.max(axis=2, keepdims=True) < 120) & (tile.max(axis=2, keepdims=True) > 0)
    return np.clip(tile.astype(int) + noise * dark, 0, 255).astype(np.uint8)


def test_watcher_reads_only_in_the_spans_and_only_grid_tiles():
    tile = _tile("ssg_6_16_bl_kason")
    fake = _Reader("Kason.SSG")
    w = D.CardWatcher(fake, [(100.0, 175.0)])
    w.look(99.5, tile, 3, 1920)                   # antes da escolha de operador
    w.look(175.5, tile, 3, 1920)                  # depois
    assert fake.calls == 0 and w.frames == 0
    w.look(120.0, cv2.resize(tile, (1800, 1004)), 3, 1920)      # tela cheia: não é da grade
    w.look(120.0, cv2.resize(tile, (380, 212)), 3, 1920)        # miniatura
    assert fake.calls == 0 and w.frames == 0
    w.look(120.0, _tile("5f_6_3_tab"), 3, 1920)   # sem a fileira: só o portão
    assert fake.calls == 0 and w.frames == 1 and w.rows == 0
    w.look(120.0, tile, 3, 1920)
    assert fake.calls == 1 and w.reads == [[120.0, 3, "Kason", 0.6, "Kason.SSG", 806, 1]]
    json.dumps(w.reads)
    assert D.CardWatcher(None, [(0.0, 1e9)]).look(1.0, tile, 0) is None   # sem OCR: nada


def test_watcher_does_not_read_the_same_still_crop_twice():
    """A tela parada repete o recorte pixel a pixel e o OCR repetiria o mesmo erro: não é lido de
    novo nem vira outro voto. O recorte que muda é lido."""
    fake = _Reader("Kssm.100T", "Kasom.100T")
    w = D.CardWatcher(fake, [(0.0, 75.0)])
    still = _tile("ssg_6_16_bl_parada")
    for t in (17.0, 17.5, 18.0, 18.5, 19.0):
        w.look(t, still, 7, 1920)
    assert fake.calls == 1 and w.repeated == 4
    w.look(19.5, _tile("ssg_6_16_bl_kason"), 7, 1920)
    assert fake.calls == 2 and [r[2] for r in w.reads] == [None, "Kason"]
    w.look(20.0, still, 2, 1920)                  # outra tela: lida
    assert fake.calls == 3


def test_watcher_budget_per_tile_and_round():
    tile = _tile("5f_10_28_tl_gmz")
    fake = _Reader(*["GMZ.100T"] * 10)
    w = D.CardWatcher(fake, [(0.0, 75.0), (200.0, 275.0)])
    for i in range(8):
        w.look(10.0 + 0.5 * i, _noisy(tile, i), 0, 1920)
    assert fake.calls == D.STOP_SAME                 # 3 iguais: para
    w.look(210.0, _noisy(tile, 99), 0, 1920)       # o round seguinte começa de novo
    assert fake.calls == D.STOP_SAME + 1
    fake = _Reader(*["?"] * 30)
    w = D.CardWatcher(fake, [(0.0, 75.0)])
    for i in range(20):
        w.look(10.0 + 0.5 * i, _noisy(tile, i), 0, 1920)
    assert fake.calls == D.MAX_READS                 # sem nome: no máximo tantas leituras


def test_watcher_survives_ocr_errors():
    class Broken:
        def recognize(self, crop):
            raise RuntimeError("onnx")

    w = D.CardWatcher(Broken(), [(0.0, 75.0)])
    w.look(1.0, _tile("ssg_6_16_bl_kason"), 0, 1920)
    assert w.errors == 1 and w.reads == [] and "onnx" in D.summary(w)


def test_select_spans_from_the_round_windows():
    windows = [(None, 100.0, 400.0, 30.0), (None, 400.0, 430.0, 30.0), (None, 0.0, 95.0, 0.0)]
    assert D.select_spans(windows) == [(0.0, 95.0), (100.0, 175.0), (400.0, 430.0)]


def test_presence_and_segments():
    """Os quadros de cada tela em intervalos; a tela que some mais que ``SEGMENT_GAP_S`` e volta
    começa outro trecho (a grade pode ter sido rearrumada no meio)."""
    p = D.Presence()
    for i in range(41):
        t = 100.0 + 0.5 * i
        p.frame(t, [0, 1] if t < 110 else [0])
    for i in range(10):
        p.frame(200.0 + 0.5 * i, [1])
    p.frame(230.0, [1])                           # sumiu 25 s: o mesmo trecho
    assert p.to_list() == [[0, 100.0, 120.0], [1, 100.0, 109.5], [1, 200.0, 204.5], [1, 230.0, 230.0]]
    assert D.segments(p.to_list()) == {0: [(100.0, 120.0)], 1: [(100.0, 109.5), (200.0, 230.0)]}
    assert D.segments(None) == {}


# M80 6/21 (leituras de treino): a grade de 5 (telas 1-5) vira a de 4 (telas 6, 7 e 8, de 836 px) de
# 4577 a 4592 s e volta aos mesmos retângulos: 15 s de sumiço, menos que ``SEGMENT_GAP_S``
M80_6_21 = ([[i, 4000.0, 4576.5] for i in range(1, 6)] + [[6, 4577.0, 4581.5], [7, 4582.0, 4591.5],
                                                          [8, 4582.0, 4591.5]]
            + [[i, 4592.0, 5000.0] for i in range(1, 6)])


def test_short_rearrangement_starts_a_new_segment():
    """O analista: a grade de 4 nunca é planejada (alguém caiu ou fechou a tela) e, quando acontece,
    o dono de cada tela tem que ser verificado de novo. Por mais curto que seja o sumiço, se outra
    grade apareceu no meio, a tela que volta começa outro trecho."""
    segs = D.segments(M80_6_21)
    assert all(segs[i] == [(4000.0, 4576.5), (4592.0, 5000.0)] for i in range(1, 6))
    assert segs[7] == [(4582.0, 4591.5)]
    # o mesmo sumiço de 15 s sem tela de outra grade no meio (a tela pausada, a caixa não achada): 1 trecho
    alone = [[i, 4000.0, 4576.5] for i in range(1, 6)] + [[i, 4592.0, 5000.0] for i in range(1, 6)]
    assert D.segments(alone)[1] == [(4000.0, 5000.0)]
    # a tela vizinha da mesma grade que sumiu uns quadros e volta no meio do sumiço não é outra grade
    # (foi vista junto no trecho): o C9 6/29, telas 3 e 4 em 7806-7832 s
    flicker = [[3, 7000.0, 7806.5], [4, 7000.0, 7800.0], [4, 7810.0, 8000.0], [3, 7812.0, 8000.0]]
    assert D.segments(flicker)[3] == [(7000.0, 8000.0)]
    # a tela cheia no meio também é outra grade; e a tela nova que chega junto com a volta também conta
    full = [[1, 0.0, 100.0], [0, 105.0, 110.0], [1, 112.0, 200.0]]
    assert D.segments(full)[1] == [(0.0, 100.0), (112.0, 200.0)]
    new_grid = [[1, 0.0, 100.0], [2, 0.0, 100.0], [1, 110.0, 200.0], [15, 110.0, 200.0]]
    assert D.segments(new_grid)[1] == [(0.0, 100.0), (110.0, 200.0)]
    assert D.segments(new_grid)[2] == [(0.0, 100.0)]


# ---- decisão: o dono de cada tela em cada trecho ---------------------------------------------------

def _reads(tile, name, n, t0=100.0, w=806, strict=True):
    return [[t0 + i, tile, name, 0.6, f"{name}.100T", w, int(strict and name is not None)] for i in range(n)]


PRES = [[0, 0.0, 1000.0], [1, 0.0, 1000.0], [2, 0.0, 1000.0], [3, 0.0, 1000.0]]


def _owner(table, tile):
    (s,) = [s for s in table if s["tela"] == tile]
    return s["dono"], s["motivo"]


def test_card_gives_the_unknown_tile_with_two_reads():
    owners = {0: "Atom", 1: "Hotancold", 2: "Kason"}
    assert _owner(D.segment_owners(owners, PRES, _reads(3, "Spiritz", 1)), 3) == (None, "")
    assert _owner(D.segment_owners(owners, PRES, _reads(3, "Spiritz", 2)), 3) == ("Spiritz", "card")
    # o 1º nome precisa do dobro do 2º
    mixed = _reads(3, "Spiritz", 2) + _reads(3, "GMZ", 1, 200.0)
    assert _owner(D.segment_owners(owners, PRES, mixed), 3)[0] == "Spiritz"
    tie = _reads(3, "Spiritz", 2) + _reads(3, "GMZ", 2, 200.0)
    assert _owner(D.segment_owners(owners, PRES, tie), 3)[0] is None
    # leituras sem nome não votam
    assert _owner(D.segment_owners(owners, PRES, _reads(3, None, 5) + _reads(3, "Spiritz", 2)), 3)[0] == "Spiritz"
    # a leitura de outra tela ou de fora do trecho não conta
    pres = [[0, 0.0, 1000.0], [3, 500.0, 900.0]]
    assert _owner(D.segment_owners(owners, pres, _reads(3, "Spiritz", 2, 100.0)), 3)[0] is None
    assert _owner(D.segment_owners(owners, pres, _reads(3, "Spiritz", 2, 497.0)), 3)[0] == "Spiritz"   # EDGE_S


def test_small_tile_needs_three_reads():
    owners = {0: "Atom"}
    assert _owner(D.segment_owners(owners, PRES, _reads(3, "Spiritz", 2, w=626)), 3)[0] is None
    assert _owner(D.segment_owners(owners, PRES, _reads(3, "Spiritz", 3, w=626)), 3)[0] == "Spiritz"


def test_card_name_already_on_another_tile_gives_nobody():
    owners = {0: "Atom", 1: "Hotancold", 2: "Kason"}
    got = D.segment_owners(owners, PRES, _reads(3, "Kason", 3))
    assert _owner(got, 3)[0] is None and "outra tela" in _owner(got, 3)[1]
    assert _owner(got, 2) == ("Kason", "")                   # o dono da live fica
    # duas telas sem dono com o mesmo nome pelo card: nenhuma das duas
    pres = PRES + [[4, 0.0, 1000.0]]
    got = D.segment_owners(owners, pres, _reads(3, "Spiritz", 2) + _reads(4, "Spiritz", 2))
    assert _owner(got, 3)[0] is None and _owner(got, 4)[0] is None
    # a outra tela sem dono com o mesmo nome pelo card (sem votos bastantes para ela) também barra
    got = D.segment_owners({0: "Atom"}, PRES, _reads(3, "Spiritz", 3) + _reads(1, "Spiritz", 3, w=626)[:2])
    assert _owner(got, 3)[0] == "Spiritz"                    # a tela 1 não deu nome (2 de 3 na pequena)...
    pres = PRES[:2] + [[3, 0.0, 1000.0]]
    got = D.segment_owners({0: "Atom"}, pres, _reads(3, "Spiritz", 3) + _reads(1, "Spiritz", 2))
    assert _owner(got, 3)[0] is None and _owner(got, 1)[0] is None
    # telas que não aparecem juntas (a grade mudou no meio) podem ter o mesmo jogador
    pres = [[2, 0.0, 300.0], [3, 400.0, 900.0]]
    got = D.segment_owners({2: "Kason"}, pres, _reads(3, "Kason", 2, 450.0))
    assert _owner(got, 3)[0] == "Kason"


def test_live_owner_is_kept_unless_the_segment_contradicts_it():
    owners = {0: "Atom", 1: "Hotancold"}
    assert _owner(D.segment_owners(owners, PRES, _reads(1, "Hotancold", 3)), 1) == ("Hotancold", "")
    assert _owner(D.segment_owners(owners, PRES, []), 1) == ("Hotancold", "")
    # o card do trecho dá outro: a tela fica sem dono no trecho (nunca com o outro nome)
    got = _owner(D.segment_owners(owners, PRES, _reads(1, "GMZ", 2)), 1)
    assert got[0] is None and "card" in got[1]
    # as mortes casadas no trecho dão outro jogador
    deaths = [(200.0, 1, "GMZ"), (300.0, 1, "GMZ")]
    got = _owner(D.segment_owners(owners, PRES, [], deaths), 1)
    assert got[0] is None and "mortes" in got[1]
    assert _owner(D.segment_owners(owners, PRES, [], deaths[:1]), 1)[0] == "Hotancold"   # 1 morte só
    # a tela sem dono: o card contra as mortes do trecho, nenhum dos dois
    got = _owner(D.segment_owners({}, PRES, _reads(2, "Kason", 2), [(200.0, 2, "GMZ"), (300.0, 2, "GMZ")]), 2)
    assert got[0] is None


def test_each_segment_is_checked_again():
    """Saiu da grade e voltou (trecho novo): o dono é verificado no trecho novo."""
    owners = {3: "Spiritz"}
    pres = [[3, 0.0, 300.0], [3, 400.0, 900.0]]
    table = D.segment_owners(owners, pres, _reads(3, "GMZ", 2, 450.0))
    assert [(s["inicio"], s["dono"]) for s in table] == [(0.0, "Spiritz"), (400.0, None)]
    assert D.owners_at(100.0, owners, table) == {3: "Spiritz"}
    assert D.owners_at(600.0, owners, table) == {}
    assert D.owners_at(350.0, owners, table) == {3: "Spiritz"}   # fora dos trechos: o da live


def test_players_back_in_another_order_after_a_short_rearrangement():
    """A grade de 5 vira a de 4 por 15 s e volta aos mesmos retângulos com o Atom e o Kason
    trocados: as leituras de antes (Atom) e as de depois (Kason) ficam em trechos diferentes, e o
    plant da tela 1 depois da volta não sai com o nome velho ("Atom"): fica "?", com o motivo."""
    owners = {1: "GMZ", 2: "Atom", 3: "Kason", 4: "Hotancold", 5: "Spiritz"}
    cards = (_reads(2, "Atom", 3, 4100.0, 626) + _reads(3, "Kason", 3, 4100.0, 626)
             + _reads(2, "Kason", 3, 4700.0, 626) + _reads(3, "Atom", 3, 4700.0, 626))
    table = D.segment_owners(owners, M80_6_21, cards)
    assert [(s["inicio"], s["dono"]) for s in table if s["tela"] == 2] == [(4000.0, "Atom"), (4592.0, None)]
    assert "o card do trecho dá Kason, não Atom" in [s for s in table if s["tela"] == 2][1]["motivo"]
    assert D.owners_at(4300.0, owners, table)[2] == "Atom" and 2 not in D.owners_at(4800.0, owners, table)
    # pelo objective.decide: o plant da tela 2 depois da volta
    telas = {}
    for k in range(1, 6):
        dx = 2.7 if k == 2 else 3.7 + 0.5 * k
        telas[str(k)] = {"caixa": [292, 0, 40, 22], "quadros": [[4849.0, [dx]], [4849.5, [dx]], [4851.0, []]]}
    rounds = [_round(1, 4600.0), _round(2, 4900.0, "L")]
    for ev in rounds:
        ev.kills = KF.RoundKills()
    OBJ.decide([MatchMap(1, rounds, name="Bank")], [{"t": 4850.0, "apoio": 20, "telas": telas}], dict(owners),
               KF.NAMES)
    assert rounds[1].kills.objective == ("Atom", "plant")            # sem os cards: o dono da live
    OBJ.decide([MatchMap(1, rounds, name="Bank")], [{"t": 4850.0, "apoio": 20, "telas": telas}], dict(owners),
               KF.NAMES, cards=cards, presence=M80_6_21)
    assert rounds[1].kills.objective == (None, "plant")
    assert rounds[1].kills.objective_note == "tela 2: dono não conferido — o card do trecho dá Kason, não Atom"


def test_card_of_a_short_grid_tile_does_not_clash_with_a_tile_not_shown():
    """SSG 6/16 pt2, 8620-8646 s: a grade de 5 some 25 s e no meio aparece a tela 19 (grade de 4),
    com 2 leituras do Kason; a tela do Kason na grade de 5 não aparecia nessa hora (o trecho dela
    não passa por cima do sumiço): a tela 19 ganha o Kason."""
    owners = {0: "GMZ", 1: "Atom", 2: "Kason", 3: "Hotancold", 4: "Spiritz"}
    pres = ([[i, 8000.0, 8620.5] for i in range(5)] + [[19, 8621.0, 8645.5]]
            + [[i, 8646.0, 9000.0] for i in range(5)])
    table = D.segment_owners(owners, pres, _reads(19, "Kason", 2, 8630.0))
    assert _owner(table, 19) == ("Kason", "card")
    assert [s["dono"] for s in table if s["tela"] == 2] == ["Kason", "Kason"]


def test_second_chance_alone_never_names_a_tile():
    """O nick de um reserva ("Kenzo.100T") só passa pela 2ª chance do ``classify``: vota, mas
    sozinho não dá o dono da tela; com uma leitura pela regra estrita no trecho, dá."""
    owners = {0: "Atom", 1: "Hotancold", 2: "Spiritz"}
    kenzo = _reads(3, "Kason", 3, strict=False)
    got = _owner(D.segment_owners(owners, PRES, kenzo), 3)
    assert got[0] is None and "só pelo tamanho do nick" in got[1]
    mixed = _reads(3, "GMZ", 1, strict=False) + _reads(3, "GMZ", 1, 200.0)          # "GAC.100T" + "GNZ.100T"
    assert _owner(D.segment_owners(owners, PRES, mixed), 3) == ("GMZ", "card")
    # contra o dono da live, a 2ª chance ainda tira o nome ("?", nunca o outro)
    got = _owner(D.segment_owners(owners, PRES, _reads(1, "Kason", 2, strict=False)), 1)
    assert got[0] is None and "não Hotancold" in got[1]
    # leitura sem o 7º campo: não é estrita
    assert _owner(D.segment_owners(owners, PRES, [r[:6] for r in _reads(3, "Kason", 3)]), 3)[0] is None



def test_card_name_of_a_tile_left_without_owner_still_clashes():
    """A outra tela do mesmo momento sem dono, mas com o card dando o mesmo nome (só pela 2ª chance
    do ``classify``, que sozinha não dá dono): o nome é disputado, e nenhuma das duas ganha."""
    owners = {0: "Atom", 2: "Kason"}
    alone = D.segment_owners(owners, PRES, _reads(3, "Spiritz", 2))
    assert _owner(alone, 3) == ("Spiritz", "card")
    got = D.segment_owners(owners, PRES, _reads(3, "Spiritz", 2) + _reads(1, "Spiritz", 2, 200.0, strict=False))
    assert _owner(got, 1)[0] is None and "só pelo tamanho do nick" in _owner(got, 1)[1]
    assert _owner(got, 3)[0] is None and "outra tela" in _owner(got, 3)[1]


def test_owner_at_a_time_comes_from_the_segment_that_contains_it():
    """Dois trechos da mesma tela a menos de 2 x ``EDGE_S`` um do outro (a grade rearrumada por
    poucos segundos): a hora dentro de um trecho usa o dele, não o vizinho."""
    owners = {3: "Spiritz"}
    pres = [[3, 0.0, 300.0], [3, 400.0, 900.0], [3, 903.0, 1500.0], [9, 900.5, 902.5]]
    table = D.segment_owners(owners, pres, _reads(3, "GMZ", 2, 1000.0))
    assert [(s["inicio"], s["dono"]) for s in table if s["tela"] == 3] == [(0.0, "Spiritz"), (400.0, "Spiritz"),
                                                                          (903.0, None)]
    assert D.owners_at(899.0, owners, table) == {3: "Spiritz"}
    assert D.owners_at(904.0, owners, table) == {}
    assert D.owners_at(902.0, owners, table) == {}                 # fora dos dois: o mais perto
    # cada leitura conta num trecho só
    table = D.segment_owners({}, pres, _reads(3, "GMZ", 2, 901.4))
    assert [s["leituras"] for s in table if s["tela"] == 3] == [0, 1, 1]


# ---- decisão no objective.decide ---------------------------------------------------------------------

OWNERS = {0: "Atom", 1: "Hotancold", 2: "Kason"}


def _round(n, t, result="W", reason=""):
    ev = RoundEvent(t_start=t, t_end=t + 3, round_no=n, result=result, how="", confidence=1.0)
    if reason:
        ev.readings.append(Detection(t, Reading(n, result, 1.0, f"{result} ROUND {n}", reason_text=reason)))
    return ev


def _plant(t, planter_tile):
    """Plant nosso visto na barra de cima de 4 telas; o quadradinho no ícone do dono só na tela
    ``planter_tile``."""
    telas = {}
    for k in range(4):
        dx = 2.7 if k == planter_tile else 3.7 + 0.8 * k
        telas[str(k)] = {"caixa": [292, 0, 40, 22],
                         "quadros": [[t - 1.0, [dx]], [t - 0.5, [dx]], [t + 1.0, []], [t + 2.0, []]]}
    return {"t": t, "apoio": 20, "telas": telas}


def _decided(owners, cards, presence=PRES, planter_tile=3):
    rounds = [_round(1, 300.0), _round(2, 600.0, "L")]
    for ev in rounds:
        ev.kills = KF.RoundKills()
    rounds[1].cause, rounds[1].side = "objetivo", "ATK"
    OBJ.decide([MatchMap(1, rounds, name="Bank")], [_plant(550.0, planter_tile)], dict(owners), KF.NAMES,
               cards=cards, presence=presence)
    return rounds[1].kills.objective, rounds[1].kills.objective_note


def test_old_readings_are_decided_as_before():
    """Sem ``dono_card`` (leituras de antes): nada muda; com a lista vazia, também."""
    assert _decided(OWNERS, None) == ((None, "plant"), "")
    assert _decided(OWNERS, [], None) == ((None, "plant"), "")
    assert _decided(OWNERS, []) == ((None, "plant"), "")
    assert _decided(OWNERS, None, planter_tile=1) == (("Hotancold", "plant"), "")
    assert _decided(OWNERS, [], planter_tile=1) == (("Hotancold", "plant"), "")


def test_card_names_the_planter_of_the_unknown_tile():
    who, note = _decided(OWNERS, _reads(3, "Spiritz", 2, 480.0))
    assert who == ("Spiritz", "plant") and "tela 3: dono Spiritz pelo card" in note
    assert _decided(OWNERS, _reads(3, "Spiritz", 1, 480.0))[0] == (None, "plant")
    assert _decided(OWNERS, _reads(3, "Kason", 3, 480.0))[0] == (None, "plant")       # já é da tela 2


def test_card_against_the_live_owner_takes_the_name_away():
    owners = {**OWNERS, 3: "GMZ"}
    assert _decided(owners, None) == (("GMZ", "plant"), "")
    who, note = _decided(owners, _reads(3, "Spiritz", 2, 480.0))
    assert who == (None, "plant") and "dono não conferido" in note
    assert _decided(owners, _reads(3, "GMZ", 2, 480.0)) == (("GMZ", "plant"), "")



def test_screen_owner_changing_while_the_evidence_was_seen_gives_no_name():
    """O plant (quadradinho e aviso "(F) DEFUSE": até ``PROMPT_BEFORE_S`` antes dele) na tela 3, sem
    dono na live; o card dá o Spiritz no trecho em que ela está na hora do plant, mas a grade foi
    rearrumada 4 s antes (a tela 9 de outra grade no meio): os quadros que decidiram podem ser do
    trecho de antes, sem dono conferido. Sem nome; com a rearrumação 20 s antes, o Spiritz."""
    cards = _reads(3, "Spiritz", 2, 700.0)
    base = [[0, 0.0, 1000.0], [1, 0.0, 1000.0], [2, 0.0, 1000.0]]
    pres = base + [[3, 0.0, 545.0], [9, 545.5, 545.5], [3, 546.0, 1000.0]]
    assert [s["dono"] for s in D.segment_owners(OWNERS, pres, cards) if s["tela"] == 3] == [None, "Spiritz"]
    assert _decided(OWNERS, cards, pres) == ((None, "plant"), "")
    pres = base + [[3, 0.0, 529.0], [9, 529.5, 529.5], [3, 530.0, 1000.0]]
    assert _decided(OWNERS, cards, pres) == (("Spiritz", "plant"),
                                             "tela 3: dono Spiritz pelo card da escolha de operador")


def test_hour_in_the_gap_between_two_segments_with_different_owners_gives_no_name():
    """A desativação na tela 3 (o aparelho de 594 a 596,5 s), sem dono na live; a grade de 5 vira a
    de 4 às 597 s e volta às 601,5 s, e o banner (600 s) cai no vão. O trecho mais perto é o de
    depois, com outra ordem de jogadores (o card do Spiritz, lido na escolha do round seguinte): ele
    não dá o nome a quem desativou no trecho de antes. Com o mesmo dono nos dois trechos, dá."""
    def defused(cards):
        rounds = [_round(1, 300.0), _round(2, 600.0, "W", "DEFUSER DISABLED")]
        for ev in rounds:
            ev.kills = KF.RoundKills()
        devices = [[594.0 + 0.5 * k, 3, 0.9] for k in range(6)]
        OBJ.decide([MatchMap(1, rounds, name="Bank")], [], dict(OWNERS), KF.NAMES, devices=devices,
                   cards=cards, presence=pres)
        return rounds[1].kills.objective, rounds[1].kills.objective_note

    pres = ([[i, 0.0, 597.0] for i in range(5)] + [[i, 597.5, 601.0] for i in (5, 6, 7, 8)]
            + [[i, 601.5, 1000.0] for i in range(5)])
    after = _reads(3, "Spiritz", 3, 660.0, 626) + _reads(4, "GMZ", 3, 660.0, 626)
    assert [s["dono"] for s in D.segment_owners(OWNERS, pres, after) if s["tela"] == 3] == [None, "Spiritz"]
    assert D.owners_at(600.0, OWNERS, D.segment_owners(OWNERS, pres, after)) == OWNERS
    assert defused(after) == ((None, "defuse"), "")
    both = _reads(3, "Spiritz", 3, 320.0, 626) + after
    assert defused(both) == (("Spiritz", "defuse"), "tela 3: dono Spiritz pelo card da escolha de operador")


def test_screen_rearranged_within_the_defuser_look_gives_no_name():
    """Desativação na tela 3, sem dono na live: o aparelho é procurado nos ``DEVICE_LOOK_S`` (25 s)
    antes do fim da janela do round (1 s depois do banner). A grade rearrumada 20 s antes do banner,
    com o card do Spiritz só no trecho de depois: o aparelho visto pode ser do trecho de antes, sem
    dono conferido. Sem nome; com a rearrumação 30 s antes (fora dos 25 s), o Spiritz."""
    def defused(gap_at):
        pres = ([[i, 0.0, 1000.0] for i in (0, 1, 2, 4)]
                + [[3, 0.0, gap_at], [9, gap_at + 0.5, gap_at + 0.5], [3, gap_at + 1.0, 1000.0]])
        rounds = [_round(1, 300.0), _round(2, 600.0, "W", "DEFUSER DISABLED")]
        for ev in rounds:
            ev.kills = KF.RoundKills()
        devices = [[594.0 + 0.5 * k, 3, 0.9] for k in range(6)]
        OBJ.decide([MatchMap(1, rounds, name="Bank")], [], dict(OWNERS), KF.NAMES, devices=devices,
                   cards=_reads(3, "Spiritz", 3, gap_at + 30.0), presence=pres)
        return rounds[1].kills.objective, rounds[1].kills.objective_note

    assert defused(580.0) == ((None, "defuse"), "")
    assert defused(570.0) == (("Spiritz", "defuse"), "tela 3: dono Spiritz pelo card da escolha de operador")
    # a janela vai de 24 s antes do banner (25 s antes do fim da janela, 1 s depois dele) a 1 s depois:
    # a rearrumação 24,5 s antes fica fora; e a de 0,4 s depois do banner, com o card só no trecho de
    # antes, fica dentro (o aparelho pode ser do trecho de depois)
    assert defused(575.5) == (("Spiritz", "defuse"), "tela 3: dono Spiritz pelo card da escolha de operador")
    pres = ([[i, 0.0, 1000.0] for i in (0, 1, 2, 4)]
            + [[3, 0.0, 600.2], [9, 600.4, 600.4], [3, 600.7, 1000.0]])
    rounds = [_round(1, 300.0), _round(2, 600.0, "W", "DEFUSER DISABLED")]
    for ev in rounds:
        ev.kills = KF.RoundKills()
    devices = [[594.0 + 0.5 * k, 3, 0.9] for k in range(6)]
    OBJ.decide([MatchMap(1, rounds, name="Bank")], [], dict(OWNERS), KF.NAMES, devices=devices,
               cards=_reads(3, "Spiritz", 3, 480.0), presence=pres)
    assert rounds[1].kills.objective == (None, "defuse")


def test_dead_screen_of_an_earlier_segment_does_not_move_the_defuse():
    """Desativação: a tela 3 era do GMZ, que morre aos 540 s (o ícone dela escurece); a grade é
    rearrumada aos 560 s (fora dos 24 s antes do banner) e a tela 3 volta com o Spiritz (card no
    trecho de depois), que desativa (o aparelho na tela 3). Mortes no feed: GMZ, Kason e Hotancold.
    As telas dos mortos são olhadas desde 6 s antes de cada morte: o ícone escuro do GMZ no trecho
    de antes não pode virar a morte do Spiritz e dar a desativação ao Atom. Sem nome, como sem card."""
    def run(cards):
        rounds = [_round(1, 300.0), _round(2, 600.0, "W", "DEFUSER DISABLED")]
        for ev in rounds:
            ev.kills = KF.RoundKills()
        rk = rounds[1].kills
        for t, who in ((540.0, "GMZ"), (545.0, "Kason"), (550.0, "Hotancold")):
            rk.events.append(KF.FeedEvent(t, "morte", who, 1, 1))
            rk.died.add(who)
        slots = [[303.0 + 0.5 * k, 3, 60 if 540.0 <= 303.0 + 0.5 * k <= 560.0 else 200, 1] for k in range(795)]
        devices = [[594.0 + 0.5 * k, 3, 0.9] for k in range(6)]
        pres = ([[i, 0.0, 1000.0] for i in (0, 1, 2, 4)]
                + [[3, 0.0, 560.0], [9, 560.5, 560.5], [3, 561.0, 1000.0]])
        OBJ.decide([MatchMap(1, rounds, name="Bank")], [], dict(OWNERS), KF.NAMES, devices=devices,
                   slots=slots, cards=cards, presence=pres)
        return rk.objective

    assert run(None) == (None, "defuse")
    assert run(_reads(3, "Spiritz", 3, 660.0)) == (None, "defuse")


def test_screen_rearranged_just_after_the_plant_gives_no_name():
    """O quadradinho que decide o plant é olhado até ``LOOK_S`` (3 s) depois dele. A tela 3, sem dono
    na live, tem o card do Spiritz no trecho da hora do plant (550 s), mas a grade é rearrumada 2 s
    depois e a tela volta num trecho sem card: os quadros de depois do plant podem ser de outro
    jogador. Sem nome; com o card do Spiritz também no trecho de depois, o Spiritz."""
    base = [[0, 0.0, 1000.0], [1, 0.0, 1000.0], [2, 0.0, 1000.0]]
    pres = base + [[3, 0.0, 552.0], [9, 552.5, 552.5], [3, 553.0, 1000.0]]
    before = _reads(3, "Spiritz", 2, 480.0)
    assert [s["dono"] for s in D.segment_owners(OWNERS, pres, before) if s["tela"] == 3] == ["Spiritz", None]
    assert D.owners_at(550.0, OWNERS, D.segment_owners(OWNERS, pres, before), 540.0) == {**OWNERS, 3: "Spiritz"}
    assert _decided(OWNERS, before, pres) == ((None, "plant"), "")
    both = before + _reads(3, "Spiritz", 2, 700.0)
    assert _decided(OWNERS, both, pres) == (("Spiritz", "plant"),
                                            "tela 3: dono Spiritz pelo card da escolha de operador")
    # longe do plant (a rearrumação 10 s depois): o trecho de depois não pesa
    pres = base + [[3, 0.0, 560.0], [9, 560.5, 560.5], [3, 561.0, 1000.0]]
    assert _decided(OWNERS, before, pres) == (("Spiritz", "plant"),
                                              "tela 3: dono Spiritz pelo card da escolha de operador")



def test_deaths_of_the_segment_reach_the_check_by_segment(monkeypatch):
    """O ``OBJ.decide`` passa ao ``segment_owners`` as mortes casadas com o ícone de cada tela
    (``OBJ.death_votes``): é com elas que o trecho contradiz o dono da live."""
    seen = []
    real = D.segment_owners

    def spy(owners, presence, cards, deaths=None, *args, **kwargs):
        seen.append(deaths)
        return real(owners, presence, cards, deaths, *args, **kwargs)

    monkeypatch.setattr(D, "segment_owners", spy)
    rounds = [_round(1, 300.0), _round(2, 600.0, "L")]
    for ev in rounds:
        ev.kills = KF.RoundKills()
    rounds[1].kills.events = [KF.FeedEvent(450.0, "morte", "Atom", 1, 2)]
    # o ícone do dono da tela 0 escurece na morte do Atom (450 s); os das outras, claros
    slots = [[300.0 + 0.5 * i, k, 40 if k == 0 and 300.0 + 0.5 * i >= 450.0 else 100, 1]
             for i in range(620) for k in range(4)]
    OBJ.decide([MatchMap(1, rounds, name="Bank")], [], dict(OWNERS), KF.NAMES, slots=slots, cards=[], presence=PRES)
    assert seen == [[(450.0, 0, "Atom")]]


def test_killfeed_decide_passes_cards_and_presence(monkeypatch):
    """O caminho do ``readings.replay`` e da análise: ``KF.decide(..., cards=..., presence=...)``."""
    monkeypatch.setattr(KF, "you_owners", lambda lines: dict(OWNERS))

    def run(cards):
        rounds = [_round(1, 300.0), _round(2, 600.0, "L", "FAILED TO PROTECT THE DEFUSER")]
        KF.decide([MatchMap(1, rounds, name="Bank")], [], [_plant(550.0, 3)], None, None,
                  cards=cards, presence=PRES)
        return rounds[1].kills.objective

    assert run(None) == (None, "plant")
    assert run(_reads(3, "Spiritz", 2, 480.0)) == ("Spiritz", "plant")


def _jj_12_11() -> dict:
    with gzip.open(HERE / "objetivo_reais" / "jj_12_11.json.gz", "rt", encoding="utf-8") as f:
        return json.load(f)


def test_readings_replay_passes_cards_and_presence(monkeypatch):
    """A refação (``readings.replay``) decide igual à análise: as duas chaves novas chegam ao
    ``KF.decide`` como foram gravadas (e None nas leituras de antes)."""
    data = _jj_12_11()
    seen = []
    real = KF.decide

    def spy(*args, **kwargs):
        seen.append((kwargs.get("cards"), kwargs.get("presence")))
        return real(*args, **kwargs)

    monkeypatch.setattr(KF, "decide", spy)
    readings.replay(data)
    assert seen == [(None, None)]
    data["kills"]["dono_card"] = cards = _reads(3, "Kason", 3, 612.0, 626)
    data["kills"]["presenca"] = presence = _presence_from_slots(data)
    readings.replay(data)
    assert seen[-1] == (cards, presence)



def _decide_calls(monkeypatch, data: dict, single: bool) -> tuple[tuple, tuple, object]:
    """Os argumentos com que a análise (``analyze.read_kills``, com a passada do vídeo trocada pelo
    que ela gravaria: ``data["kills"]``) e a refação (``readings.replay(data)``) chamam o
    ``KF.decide``, fora as linhas do feed (que a refação refaz das gravadas); mais o ``ScanStats``
    da análise (com as leituras que ela gravaria)."""
    from r6rounds import analyze, feedocr, relogio, replaycard, tabkd
    from r6rounds.video import VideoSource

    calls = []
    their = [(612.0, 1)]
    monkeypatch.setattr(KF, "decide", lambda maps, lines, *args, **kwargs: calls.append((args, kwargs)))
    monkeypatch.setattr(feedocr, "feed_lines", lambda *args: [])
    monkeypatch.setattr(feedocr, "their_teamkills", lambda lines, texts: their)
    maps = readings.replay(data)
    replayed = calls.pop()

    class Search:                              # a passada do kill feed, sem vídeo
        def __init__(self, path, **kwargs):
            self.seconds, self.frame_w, self.cards = 0.0, 1920, kwargs.get("cards")
            self.tab = types.SimpleNamespace(frames=0)
            self.clock = relogio.ClockWatcher()

        def run(self, todo):
            return []

    monkeypatch.setattr(analyze, "probe", lambda path: (1920, 1080, 30.0))
    monkeypatch.setattr(KF, "KillFeedSearch", Search)
    monkeypatch.setattr(KF, "to_readings", lambda search: dict(data["kills"]))
    monkeypatch.setattr(KF, "single_screen", lambda telas, w: single)
    monkeypatch.setattr(KF, "silent_players", lambda maps_: [])
    monkeypatch.setattr(KF, "line_crops", lambda search: {"recortes": []})
    monkeypatch.setattr(feedocr, "read", lambda reader, crops: data["kills"]["ocr"])
    monkeypatch.setattr(feedocr, "keep_read", lambda crops, texts: crops)
    monkeypatch.setattr(feedocr, "read_neighbors", lambda reader, crops: data["kills"].get("ocr_vizinhas"))
    monkeypatch.setattr(tabkd, "apply", lambda *args: None)
    monkeypatch.setattr(replaycard, "apply", lambda *args: None)
    stats = analyze.ScanStats(readings={})
    analyze.read_kills(VideoSource(path=Path("x.mp4"), title="x"), analyze.Options(), maps, stats,
                       log=lambda *_: None, reader=object())
    return calls.pop(), replayed, stats


def test_analysis_and_replay_pass_the_same_readings_to_decide(monkeypatch):
    """A análise de um vídeo novo e a refação das leituras decidem com as mesmas chaves: na grade,
    o plant/desativação ("objetivo", "desarme", "dono"), o aviso "(F) DEFUSE" ("plant_aviso"), os
    cards e os trechos ("dono_card", "presenca"), as linhas de mensagem do feed ("mensagens", que
    não viram kill) e os 10 ícones da barra de cima ("icones", 0.17.41); a leitura com os nicks aprendidos
    ("labeled" e, desde a 0.17.44, "renames": nenhuma sem a "leitura_rotulada"), a segunda metade das linhas longas
    ("joined", 0.17.53), os trechos lidos na tela de régua herdada ("lent", 0.17.53) e os do relógio do round ("clock",
    0.17.63); na live de uma tela só, o fogo amigo deles (``their_tk``). Uma chave esquecida num dos caminhos desligaria a
    parte nova só nele."""
    data = _jj_12_11()
    data["kills"]["plant_aviso"] = [[612.0, 3, 0.9, 4, 0.5, 0.7]]
    data["kills"]["dono_card"] = _reads(3, "Kason", 3, 612.0, 626)
    data["kills"]["presenca"] = _presence_from_slots(data)
    data["kills"]["relogio"] = [[3, 540.0, 600.0, 9, 700.0, 160.0]]
    analysis, replayed, _ = _decide_calls(monkeypatch, data, single=False)
    k = data["kills"]
    assert analysis == replayed == ((k["objetivo"], k["desarme"], k["dono"]),
                                    {"prompts": k["plant_aviso"], "cards": k["dono_card"], "presence": k["presenca"],
                                     "messages": [], "profiles": KF.tile_profiles(k["telas"]), "icons": None,
                                     "labeled": None, "renames": None, "joined": None, "lent": {}, "clock": k["relogio"]})
    assert analysis[1]["profiles"]          # o perfil de moldes de cada tela (a kill pela linha física)
    # os trechos lidos na tela de régua herdada (0.17.53)
    telas = [{**t, "regua_herdada": [2, 540, 112.75, "linhas", 3, 5, 1], "regua_trechos": [[609.0, 625.0]]} if t["tela"] == 3 else t
             for t in k["telas"]]
    analysis, replayed, _ = _decide_calls(monkeypatch, {**data, "kills": {**k, "telas": telas}}, single=False)
    assert analysis[1]["lent"] == replayed[1]["lent"] == {3: [[609.0, 625.0]]}
    # a segunda metade das linhas longas (0.17.53): a análise lê, usa e grava; a refação usa a gravada
    halves = {"rede": feedalt.NET_TAG, "lista": [[0, [0.9] + [0.0] * 9, [0.0] * 10, 0.1, 0.0]]}
    with monkeypatch.context() as m:
        m.setattr(feedalt, "joined_reading", lambda kills, crops: halves)
        analysis, _, stats = _decide_calls(m, data, single=False)
    assert analysis[1]["joined"] == stats.readings["kills"][feedalt.JOIN_KEY] == halves
    readings_ = {**data, "kills": {**data["kills"], feedalt.JOIN_KEY: halves}}
    assert _decide_calls(monkeypatch, readings_, single=False)[1][1]["joined"] == halves
    data["kills"]["icones"] = {"formato": 1, "quadros": [[612.0, 3, 1, "x" * 40]], "geometria": [], "miniaturas": []}
    analysis, replayed, _ = _decide_calls(monkeypatch, data, single=False)
    assert analysis[1]["icons"] == replayed[1]["icons"] == data["kills"]["icones"]
    del data["kills"]["icones"]
    data["kills"]["ocr"] = [[0, 1, "Brask.XY Rivo.XY", 0.7]]
    analysis, replayed, _ = _decide_calls(monkeypatch, data, single=True)
    assert analysis == replayed == ((), {"single": True, "their_tk": [(612.0, 1)]})


def test_grid_always_saves_the_line_crops(monkeypatch):
    """Na grade, os recortes das linhas vão para o kills_linhas.npz mesmo sem nenhum jogador quase
    sem kill nem morte (desde a 0.17.18): é com eles que uma leitura nova dos nomes (live borrada,
    nick novo) é montada e conferida sem o vídeo. O aviso da janela continua só com o jogador calado."""
    from r6rounds.readings import KILL_CROPS_KEY

    data = _jj_12_11()
    _, _, stats = _decide_calls(monkeypatch, data, single=False)
    assert stats.readings[KILL_CROPS_KEY] == {"recortes": []}
    assert "aviso" not in stats.readings["kills"] and not stats.kills_note


def test_card_reaches_the_objective_through_the_replay():
    """JJ 12/11 Border round 3: o plant do Hotancold (tela 3, de 609 a 669,5 s). Com 3 leituras do
    card do Kason nessa tela e 3 do card do Hotancold na tela do Kason (4) no trecho, gravadas no
    ``leituras.json.gz``, as duas telas ficam sem dono no trecho, sobram 2 vivos sem tela e a refação
    deixa o plant sem nome, com o motivo; os outros rounds ficam como estavam. Só com a tela 3 sem
    dono, as outras 4 tiram os outros 4 e o plant continua do Hotancold (a eliminação com a tela de
    quem sobra não lida, SSG 7/31 Bank round 7)."""
    data = _jj_12_11()

    def objectives(d):
        return {(m.name, ev.round_no): (ev.kills.objective, ev.kills.objective_note)
                for m in readings.replay(d) for ev in m.rounds if ev.kills}

    before = objectives(data)
    assert before[("Border", 3)] == (("Hotancold", "plant"), "")
    data["kills"]["dono_card"] = _reads(3, "Kason", 3, 612.0, 626)
    data["kills"]["presenca"] = _presence_from_slots(data)
    assert objectives(data) == before
    data["kills"]["dono_card"] += _reads(4, "Hotancold", 3, 612.0, 626)
    after = objectives(data)
    assert after[("Border", 3)][0] == (None, "plant")
    assert after[("Border", 3)][1] == "tela 4: dono não conferido — o card do trecho dá Hotancold, não Kason"
    assert {k: v for k, v in after.items() if k != ("Border", 3)} == {k: v for k, v in before.items()
                                                                       if k != ("Border", 3)}


def test_readings_carry_the_cards_only_on_the_grid():
    watcher = D.CardWatcher(None, [])
    watcher.reads = [[1.0, 0, "Kason", 0.6, "Kason.100T", 806, 1]]
    objective = OBJ.ObjectiveTracker()
    feed = types.SimpleNamespace(frames=10, info=lambda: {"tela": 0, "retangulo": [148, 548, 806, 450], "quadros": 10})
    search = types.SimpleNamespace(feeds=[feed], lines=[], objective=objective, tab=None, frame_w=1920,
                                   cards=watcher, presence=D.Presence())
    search.presence.frame(1.0, [0])
    out = KF.to_readings(search)
    assert out["dono_card"] == watcher.reads and out["presenca"] == [[0, 1.0, 1.0]]
    feed.info = lambda: {"tela": 0, "retangulo": [0, 0, 1920, 1080], "quadros": 10}
    assert "dono_card" not in KF.to_readings(search)                 # uma tela só
    search.cards = None
    assert "dono_card" not in KF.to_readings(search)                 # sem quem leia


def _presence_from_slots(data: dict) -> list:
    """Os trechos de cada tela, pelos quadros do ícone do dono (o que a passada nova grava em
    "presenca")."""
    p = D.Presence()
    by: dict[float, list[int]] = {}
    for t, tile, _, _ in data["kills"]["dono"]:
        by.setdefault(float(t), []).append(int(tile))
    for t in sorted(by):
        p.frame(t, by[t])
    return p.to_list()


@pytest.mark.parametrize("name", ["jj_12_11", "ssg_6_16"])
def test_real_lives_with_no_card_read_keep_the_same_objective(name):
    """Lives reais conferidas, como se a passada nova não tivesse lido nenhum card (lista vazia) e
    só os trechos de cada tela: a verificação por trecho não muda nenhum Objetivo (as mortes de
    cada trecho nunca contradizem o dono da live). A M80 6/15 (também em ``objetivo_reais``) é live
    cega: fica só na conferência "nunca piorar", não num teste que cobre a regra nova."""
    with gzip.open(HERE / "objetivo_reais" / f"{name}.json.gz", "rt", encoding="utf-8") as f:
        data = json.load(f)
    before = [(m.name, ev.round_no, ev.kills.objective if ev.kills else None)
              for m in readings.replay(data) for ev in m.rounds]
    data["kills"]["dono_card"] = []
    data["kills"]["presenca"] = _presence_from_slots(data)
    after = [(m.name, ev.round_no, ev.kills.objective if ev.kills else None)
             for m in readings.replay(data) for ev in m.rounds]
    assert after == before


# ---- de ponta a ponta, nos recortes dos vídeos (privados: só se existirem nesta máquina) ----------

# Pasta com os recortes (não vão para o repositório): ssg_6_16_pt2_border_r5.mp4 (20 s: grade de 5
# e depois de 4, escolha de operador do round 5) e 5f_10_28_mapa3.mp4 (60 s, grade de 4). Sem a
# variável, o teste é pulado
CLIPS = os.environ.get("R6_GRADE_RECORTES")
# (x, y) aproximado da tela e o dono pelo card da direita, conferido nos quadros
TRUTH = {"ssg_6_16_pt2_border_r5.mp4": {(148, 548): "Kason", (966, 546): "Spiritz"},
         "5f_10_28_mapa3.mp4": {(118, 66): "GMZ", (966, 66): "Hotancold"}}


@pytest.mark.parametrize("clip", sorted(TRUTH))
def test_end_to_end_cards_on_the_kill_feed_pass(request, clip):
    from r6rounds.layout import LayoutTracker
    from r6rounds.video import probe

    if not CLIPS:
        pytest.skip("R6_GRADE_RECORTES não definido (os recortes não vão para o repositório)")
    path = Path(CLIPS) / clip
    if not path.exists():
        pytest.skip("recorte não está nesta máquina")
    end = probe(path)[2]
    watcher = D.CardWatcher(request.getfixturevalue("reader"), [(0.0, end)])
    search = KF.KillFeedSearch(path, max_height=1080, make_tracker=lambda f: LayoutTracker(),
                               log=lambda *a: None, cards=watcher)
    search.run([(0.0, end)])
    data = KF.to_readings(search)
    rects = {t["tela"]: t["retangulo"] for t in data["telas"]}
    named = [(r[1], r[2]) for r in data["dono_card"] if r[2]]
    assert named
    for tile, who in named:
        x, y = rects[tile][:2]
        truth = [w for (tx, ty), w in TRUTH[clip].items() if abs(tx - x) + abs(ty - y) < 40]
        assert truth == [who], (tile, rects[tile], who)
    assert {w for _, w in named} >= ({"Kason"} if clip.startswith("ssg") else {"GMZ", "Hotancold"})
    assert data["presenca"] and watcher.errors == 0
