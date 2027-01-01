"""Bans: os 12 operadores banidos de cada mapa, lidos nos ícones do HUD da escolha de operador.

Trechos reais (LOS 11/01, Fortress), 8 s a 2 quadros por segundo, 720p:

- ``los_11_1_bans_escolha_round4.mp4``: escolha de operador do round 4 (1º tempo,
  nós defendendo). HUD: nosso SNA YIN | GLA, deles AZA SMO | MIR.
- ``los_11_1_bans_escolha_round10.mp4``: escolha de operador do round 10 (2º tempo).
  HUD: nosso AZA WAM | NOO, deles MON SNA | GRIM.

Gabarito dos bans do analista (colunas D-O): aza wam noo | mon sna grim | sna yin gla | aza smo mir
(nossos de defesa, deles de ataque, nossos de ataque, deles de defesa).

Telas reais de lives em 1080p (uma tela da grade, em cinza, das fotos da pasta bans):

- ``c9_6_29_chalet_round4_tela_1080p.png``: C9 6/29, Chalet, escolha do round 4
  (bloco de bans de junho). HUD: nosso GRIM DOK | THA, deles AZA SOL | TUB.
- ``sr_6_30_bank_round4_tela_1080p.png``: SR 6/30, Bank, escolha do round 4 (junho).
  HUD: nosso MON HIB | ACE, deles KAI ECH | VAL.
- ``falcons_11_5_bank_round11_tela_1080p.png``: Falcons 11/05, Bank, escolha do
  round 11 (bloco de novembro). HUD: nosso ACE HIB | SNA, deles WAM MIR | KAI.
- ``falcons_11_5_bank_round5_tela_1080p.png``: Falcons 11/05, Bank, escolha do
  round 5 (novembro, nós atacando: fileira de cima é defesa). HUD: deles WAM AZA | MIR,
  nosso GLA GRIM | TWI. Na 0.14.4 o GLA saía THE.
- ``c9_6_29_bank_round11_tela_1080p.png``: C9 6/29, Bank, escolha do round 11 (junho,
  fileira de cima é defesa). HUD: nosso KAI ECH | AZA, deles GRIM YIN | DOK. A
  referência do HUD de novembro dá nota baixa nessa tela (0,59): na 0.14.4 esse
  tempo não teve nenhuma leitura.
- ``sr_6_30_border_round10_tela_1080p.png``: SR 6/30, Border, escolha do round 10 (junho,
  fileira de cima é defesa). HUD: nosso AZA WAM | CLA, deles YIN SNA | GLA. Na 0.14.5 o
  CLA saía JAG (o emblema do JAG parece com vários ícones redondos no HUD).
- ``c9_6_29_chalet_round10_tela_1080p.png``: C9 6/29, Chalet, escolha do round 10 (junho,
  fileira de cima é defesa). HUD: nosso AZA THO | SOL, deles MON SNA | YIN.
- ``sr_8_31_lair_round11_tela_1080p.png``: SR 8/31, Lair, escolha do round 11 (bloco de
  novembro, fileira de cima é ataque). HUD: nosso SNA DEI | DOK, deles AZA MIR | SMO. Na
  0.14.6 o DOK saía YIN, GLA ou ZOF: o molde do DOK só valia no bloco de junho.
- ``ssg_8_30_chalet_round4_tela_1080p.png``: SSG 8/30, Chalet, escolha do round 4
  (novembro, fileira de cima é defesa). HUD: nosso WAM AZA | ELA, deles BLI BB | MON. Na
  0.14.6 o BLI saía THE.
- ``ol_9_29_villa_round5_tela_1080p.png``: OL 9/29, Villa, escolha do round 5 (novembro,
  fileira de cima é ataque). HUD: nosso SNA THA | ACE, deles WAM AZA | KAI. Na 0.14.10 o
  THA saía YIN ou GRIM.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from r6rounds import bans
from r6rounds.bans import ATK, CELLS, DEF, NO_BAN, UNKNOWN, BanObs, MapBans
from r6rounds.rounds import MatchMap, RoundEvent

DATA = Path(__file__).parent / "data"
ROUND4 = DATA / "los_11_1_bans_escolha_round4.mp4"
ROUND10 = DATA / "los_11_1_bans_escolha_round10.mp4"
LOS_FORTRESS = ["SNA", "YIN", "GLA", "AZA", "SMO", "MIR", "AZA", "WAM", "NOO", "MON", "SNA", "GRIM"]
# a mesma coisa na ordem das planilhas (e do gabarito de bans do analista, colunas D-O)
LOS_SHEET = ["AZA", "WAM", "NOO", "MON", "SNA", "GRIM", "SNA", "YIN", "GLA", "AZA", "SMO", "MIR"]


def _ev(round_no, t, result="W"):
    return RoundEvent(t, t + 4, round_no, result, "texto", 1.0)


def _search(clip, round_before, offset=0.0):
    """Lê o trecho como a escolha de operador seguinte ao banner do round ``round_before``
    (o banner fica 10 s antes do começo do trecho, onde a janela começa)."""
    from r6rounds.layout import LayoutTracker

    search = bans.BanSearch(clip, fps=2.0, max_height=720, keyframes_only=False,
                            make_tracker=lambda frame: LayoutTracker(), log=lambda *_: None)
    search.run([MatchMap(1, [_ev(round_before, -bans.WINDOW_FROM_S)])])
    for obs in search.observations:
        obs.t += offset
    return search.observations


def test_op_selects_looked_at_are_saved_for_checking(tmp_path):
    """Pasta bans dos resultados: uma linha por escolha de operador examinada e fotos
    (o quadro com o HUD mais parecido e um quadro fixo), para ver o que o programa viu."""
    import cv2

    from r6rounds.layout import LayoutTracker
    from r6rounds.report import write_outputs
    from r6rounds.video import VideoSource

    match = MatchMap(1, [_ev(3, -bans.WINDOW_FROM_S)], name="Fortress")
    search = bans.BanSearch(ROUND4, fps=2.0, max_height=720, keyframes_only=False,
                            make_tracker=lambda frame: LayoutTracker(), log=lambda *_: None)
    search.run([match])
    [line] = match.ban_log
    assert line.startswith("Mapa 1, escolha do round 4 (0:00 a 1:05): 16 quadros; telas: 5x 416x232; ")
    assert "melhor HUD 0,99 (precisa de 0,60)" in line and "HUD em 100% do tamanho normal;" in line
    assert int(line.rsplit("; ", 1)[1].split()[0]) == len(search.observations) > 0
    names = [name for name, _ in match.ban_shots]
    assert names[0].startswith("escolha_mapa1_round04_") and any("_hud" in n for n in names)
    assert all(img.shape == (720, 1280, 3) for _, img in match.ban_shots)       # o quadro inteiro
    match.bans = bans.decide(match, search.observations)
    out = write_outputs(VideoSource(path=ROUND4, title="LOS 11/1"), [match], tmp_path / "los")
    assert (out / "bans" / "leitura.txt").read_text(encoding="utf-8").count("escolha do round") == 1
    saved = sorted(p.name for p in (out / "bans").glob("*.jpg"))
    assert saved == sorted(names) and cv2.imread(str(out / "bans" / saved[0])).shape == (720, 1280, 3)


@pytest.fixture(scope="module")
def real_obs():
    return _search(ROUND4, 3), _search(ROUND10, 9, offset=1000.0)


def _fortress():
    return MatchMap(1, [_ev(3, -bans.WINDOW_FROM_S), _ev(9, 1000.0 - bans.WINDOW_FROM_S)])


# ---------------------------------------------------------------- trechos reais

def test_real_clips_give_the_12_bans(real_obs):
    first, second = real_obs
    assert len(first) >= 15 and len(second) >= 15              # telas com o HUD inteiro, quadro a quadro
    result = bans.decide(_fortress(), first + second)
    assert result.values == LOS_FORTRESS
    assert result.we_defended_first is True
    assert not result.notes


def test_real_clips_match_the_analyst_answer_key_by_side(real_obs):
    result = bans.decide(_fortress(), real_obs[0] + real_obs[1])
    assert result.sheet_values() == LOS_SHEET
    assert result.by_side() == {"nosso_def": ["AZA", "WAM", "NOO"], "deles_atk": ["MON", "SNA", "GRIM"],
                                "nosso_atk": ["SNA", "YIN", "GLA"], "deles_def": ["AZA", "SMO", "MIR"]}


def test_half_not_seen_stays_unknown(real_obs):
    result = bans.decide(MatchMap(1, [_ev(3, -bans.WINDOW_FROM_S)]), real_obs[0])
    assert result.values == LOS_FORTRESS[:6] + [UNKNOWN] * 6
    assert result.found


def test_third_ban_only_from_the_op_select_after_it(real_obs):
    """Na escolha de operador dos rounds 2 e 3 o 3º ban (round 4) ainda não aconteceu:
    a coluna da direita do HUD não conta, mesmo que tenha algo desenhado."""
    early = MatchMap(1, [_ev(1, -bans.WINDOW_FROM_S)])          # o mesmo trecho como escolha do round 2
    result = bans.decide(early, real_obs[0])
    assert result.values[:6] == ["SNA", "YIN", UNKNOWN, "AZA", "SMO", UNKNOWN]


def test_bans_are_outside_the_op_select_windows_are_ignored(real_obs):
    late = MatchMap(1, [_ev(3, 500.0)])                         # banner do round 3 bem depois do trecho
    assert bans.decide(late, real_obs[0]).values == [UNKNOWN] * 12


def test_hud_is_found_on_the_real_frame():
    import cv2
    import numpy as np

    gray = cv2.cvtColor(cv2.imread(str(bans.ASSETS / "selftest_bans.png")), cv2.COLOR_BGR2GRAY).astype(np.float32)
    hud = bans.find_hud(gray)
    assert hud is not None and hud.legible() and hud.ref == 0 and hud.full_scale(gray.shape[1])
    obs = bans.read_tile(0.0, 0, gray, hud)
    assert obs is not None and obs.quality(True) > obs.quality(False)   # fileira de cima = ataque (defendemos)
    assert [obs.best(i, obs.side_of(row, True))[0] for i, (row, _) in enumerate(CELLS)] == LOS_FORTRESS[:6]


def test_frame_without_hud_is_not_read():
    import numpy as np

    rng = np.random.default_rng(1)
    gray = rng.uniform(0, 255, (232, 416)).astype(np.float32)
    hud = bans.find_hud(gray)
    assert hud is None or not hud.legible()


# tela -> (tamanho do bloco de bans, fileira de cima é ataque, as 6 vagas na ordem de CELLS)
TILES_1080P = {
    "c9_6_29_chalet_round4_tela_1080p.png": ("junho", True, ["GRIM", "DOK", "THA", "AZA", "SOL", "TUB"]),
    "c9_6_29_bank_round11_tela_1080p.png": ("junho", False, ["KAI", "ECH", "AZA", "GRIM", "YIN", "DOK"]),
    "c9_6_29_chalet_round10_tela_1080p.png": ("junho", False, ["AZA", "THO", "SOL", "MON", "SNA", "YIN"]),
    "sr_6_30_bank_round4_tela_1080p.png": ("junho", True, ["MON", "HIB", "ACE", "KAI", "ECH", "VAL"]),
    "sr_6_30_border_round10_tela_1080p.png": ("junho", False, ["AZA", "WAM", "CLA", "YIN", "SNA", "GLA"]),
    "sr_8_31_lair_round11_tela_1080p.png": ("novembro", True, ["SNA", "DEI", "DOK", "AZA", "MIR", "SMO"]),
    "ssg_8_30_chalet_round4_tela_1080p.png": ("novembro", False, ["WAM", "AZA", "ELA", "BLI", "BB", "MON"]),
    "falcons_11_5_bank_round11_tela_1080p.png": ("novembro", True, ["ACE", "HIB", "SNA", "WAM", "MIR", "KAI"]),
    "falcons_11_5_bank_round5_tela_1080p.png": ("novembro", False, ["WAM", "AZA", "MIR", "GLA", "GRIM", "TWI"]),
    # 0.14.10: o PUL e o CAP do HUD só saem com os moldes hud_def_PUL_novembro / hud_atk_CAP_novembro
    "tl_11_1_kafe_round5_tela_1080p.png": ("novembro", True, ["SNA", "GRIM", "YIN", "WAM", "KAI", "PUL"]),
    "liquid_11_3_lair_round5_tela_1080p.png": ("novembro", False, ["BAN", "KAI", "MIR", "GLA", "CAP", "YIN"]),
    # 0.14.11: o THA do HUD no bloco de novembro só sai com o molde hud_atk_THA_novembro
    "ol_9_29_villa_round5_tela_1080p.png": ("novembro", True, ["SNA", "THA", "ACE", "WAM", "AZA", "KAI"]),
}


def _tile_1080p(name):
    import cv2

    gray = cv2.imread(str(DATA / name), cv2.IMREAD_GRAYSCALE)
    return bans.tile_gray(cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR))


@pytest.mark.parametrize("name", sorted(TILES_1080P))
def test_1080p_tiles_are_read_in_both_ban_block_sizes(name):
    """Lives em 1080p (C9 6/29, SR 6/30, Falcons 11/05): a tela é reduzida para a largura
    da referência, e o bloco de bans de junho (maior, colunas mais afastadas) é lido
    tão bem quanto o de novembro. Na versão 0.14.3 essas lives não tiveram nenhuma leitura."""
    _, top_atk, expected = TILES_1080P[name]
    gray = _tile_1080p(name)
    assert gray.shape[1] == bans.REF_W
    hud = bans.find_hud(gray)
    assert hud.legible() and hud.full_scale(gray.shape[1])
    obs = bans.read_tile(0.0, 0, gray, hud)
    assert obs is not None and (obs.quality(True) > obs.quality(False)) == top_atk
    assert [obs.best(i, obs.side_of(row, top_atk))[0] for i, (row, _) in enumerate(CELLS)] == expected


@pytest.mark.parametrize("name", sorted(TILES_1080P))
def test_each_tile_only_reads_well_in_its_own_ban_block_size(name):
    layout_name, top_atk, _ = TILES_1080P[name]
    gray = _tile_1080p(name)
    hud = bans.find_hud(gray)
    for layout in bans.LAYOUTS:
        # sem os moldes reais, como o read_tile: eles não decidem o tamanho do bloco
        cells = np.where(bans.icons().real, -1.0, bans.read_cells(gray, hud, layout=layout))
        obs = BanObs.from_cells(0.0, 0, cells)
        if layout.name == layout_name:
            assert obs.quality(top_atk) >= bans.QUALITY_MIN
        else:
            assert max(obs.quality(True), obs.quality(False)) < bans.QUALITY_MIN


def test_june_hud_reference_gives_the_score_where_the_november_one_is_too_low(monkeypatch):
    """C9 6/29, Bank, 2º tempo: com a referência de novembro a nota fica abaixo do
    mínimo; a de junho (média das telas de junho) dá a nota, no mesmo lugar, e com
    mínimo mais alto, porque ela é mais borrada."""
    gray = _tile_1080p("c9_6_29_bank_round11_tela_1080p.png")
    hud = bans.find_hud(gray)
    assert hud.ref == 1 and hud.need() == bans.HUD_MINS[1] > bans.HUD_MINS[0]
    assert hud.legible()
    for name in ("falcons_11_5_bank_round11_tela_1080p.png", "falcons_11_5_bank_round5_tela_1080p.png"):
        assert bans.find_hud(_tile_1080p(name)).ref == 0                  # novembro: a referência de sempre
    only_november = bans._refs()[:1]
    monkeypatch.setattr(bans, "_refs", lambda: only_november)
    alone = bans.find_hud(gray)
    assert (alone.x, alone.y, alone.k) == (hud.x, hud.y, hud.k) and not alone.legible()


def test_hud_templates_only_count_in_their_ban_block_size():
    """Moldes do HUD feitos só com telas de um tamanho do bloco (``hud_atk_BB_junho.png``)
    não valem no outro: um de BB feito com lives de junho lia o GRIM do Falcons como BB."""
    bank = bans.icons()
    idx = {(side, name, only): i for i, (name, side, only) in enumerate(zip(bank.names, bank.sides, bank.layouts))}
    nov, jun = bank.allowed("novembro"), bank.allowed("junho")
    assert not nov[idx[(ATK, "BB", "junho")]] and jun[idx[(ATK, "BB", "junho")]]
    assert not nov[idx[(ATK, "GLA", "junho")]] and not jun[idx[(ATK, "TWI", "novembro")]]
    assert nov[idx[(ATK, "CAP", "novembro")]] and not jun[idx[(ATK, "CAP", "novembro")]]
    assert nov[idx[(DEF, "PUL", "novembro")]] and not jun[idx[(DEF, "PUL", "novembro")]]
    assert nov[idx[(ATK, "THA", "novembro")]] and not jun[idx[(ATK, "THA", "novembro")]]
    assert jun[idx[(ATK, "THA", "junho")]] and not nov[idx[(ATK, "THA", "junho")]]
    assert nov[idx[(ATK, "ACE", None)]] and jun[idx[(ATK, "ACE", None)]]
    assert nov[idx[(ATK, "GLA", None)]]                                   # o emblema vale sempre
    # DOK e THO: feitos com telas de junho, mas acertam também no bloco de novembro (SR 8/31)
    assert (ATK, "DOK", None) in idx and (DEF, "THO", None) in idx and (ATK, "BLI", None) in idx
    gray = _tile_1080p("falcons_11_5_bank_round5_tela_1080p.png")
    cells = bans.read_cells(gray, bans.find_hud(gray), layout=bans.LAYOUTS[0])
    assert (cells[:, ~nov] == -1.0).all() and (cells[:, nov] > -1.0).all()


def _bank(keep):
    """Os moldes do programa, só os destes índices."""
    full, bank = bans.icons(), bans.Icons.__new__(bans.Icons)
    bank.names, bank.images = [full.names[i] for i in keep], [full.images[i] for i in keep]
    bank.layouts, bank._by_size = [full.layouts[i] for i in keep], {}
    bank.sides, bank.real = full.sides[keep], full.real[keep]
    bank.groups = {ATK: {}, DEF: {}}
    for i, (name, side) in enumerate(zip(bank.names, bank.sides)):
        bank.groups[side].setdefault(name, []).append(i)
    return bank


@pytest.mark.parametrize("name, cell, wrong", [
    ("tl_11_1_kafe_round5_tela_1080p.png", 5, {"ROO", "LES", "MIR"}),
    ("liquid_11_3_lair_round5_tela_1080p.png", 4, {"GRIM", "LIO", "NOM", "YIN"}),
    ("ol_9_29_villa_round5_tela_1080p.png", 1, {"GRIM", "YIN"}),
])
def test_pulse_capitao_and_thatcher_need_the_hud_templates(monkeypatch, name, cell, wrong):
    """Novembro (0.14.8): o ícone do PULSE no HUD nunca saía (ROOK, LESION, MIRA) e o do
    CAPITÃO saía GRIM, LION, NOMAD... (TL 11/1 Kafe e Liquid 11/3 Lair erraram o ban).
    Os moldes tirados do HUD das lives de novembro (cada live testada com o molde das
    outras: PUL 14 de 14 vagas, CAP 7 de 10, nenhuma das outras 4 400 vagas piorou).
    Setembro (0.14.10): no bloco de novembro o THATCHER saía GRIM ou YIN (OL 9/29 Villa
    errou o ban); o molde do HUD (Liquid 11/3 e OL 9/29, cada uma testada com o molde da
    outra) acerta 33 de 33 vagas de THA, e das outras 4 900 vagas uma piorou (GRIM->THA)."""
    _, top_atk, expected = TILES_1080P[name]
    gray = _tile_1080p(name)
    hud = bans.find_hud(gray)
    full = bans.icons()
    old = _bank([i for i, (n, only) in enumerate(zip(full.names, full.layouts))
                 if not full.real[i] and not (n in ("PUL", "CAP", "THA") and only == "novembro")])
    monkeypatch.setattr(bans, "_ICONS", old)
    obs = bans.read_tile(0.0, 0, gray, hud)
    row = CELLS[cell][0]
    assert obs.best(cell, obs.side_of(row, top_atk))[0] in wrong
    monkeypatch.setattr(bans, "_ICONS", full)
    obs = bans.read_tile(0.0, 0, gray, hud)
    assert obs.best(cell, obs.side_of(row, top_atk))[0] == expected[cell]


def test_720p_tiles_are_not_resized():
    import numpy as np

    for w in (416, 418, 450):
        assert bans.tile_gray(np.zeros((232, w, 3), np.uint8)).shape == (232, w)
    assert bans.tile_gray(np.zeros((350, 624, 3), np.uint8)).shape == (233, bans.REF_W)


# ---------------------------------------------------------------- uma tela só, área do HUD reduzida

# Lives de uma tela só de dezembro sem o Discord em volta (o jogo na tela toda, 1080p): a área
# do HUD foi reduzida no jogo para 90% da largura e 75% da altura, e o HUD encolhe junto, fora
# de proporção. Recortes em cinza só do placar e do bloco de bans (``SINGLE_CROP`` da tela
# de 1916x1076); nome -> (fileira de cima é ataque, as 6 vagas na ordem de CELLS):
# - ``jj_12_9_villa_round4_hud_reduzido.png``: JJ 12/9, Villa, escolha do round 4. HUD: nosso
#   ACE SNA | BLI, deles AZA MIR | CLA (BLI e CLA também na tela de revelação do round 4).
# - ``m80_12_10_villa_round10_hud_reduzido.png``: M80 12/10, Villa, escolha do round 10. HUD:
#   nosso SNA ACE | NOM, deles WAM MIR | MUT. A revelação do round 7 (SNA, ACE | WAM, MIR) não
#   conta (partida recriada naquele tempo): só os ícones dão esses 4 bans.
# Na 0.17.8 o HUD dessas telas dava 0,50-0,59 (precisa de 0,60) e nenhuma leitura em 8 lives.
SINGLE_SCREEN = {
    "jj_12_9_villa_round4_hud_reduzido.png": (True, ["ACE", "SNA", "BLI", "AZA", "MIR", "CLA"]),
    "m80_12_10_villa_round10_hud_reduzido.png": (True, ["SNA", "ACE", "NOM", "WAM", "MIR", "MUT"]),
}
SINGLE_SIZE = (1076, 1916)
SINGLE_CROP = (560, 120)              # canto do recorte na tela


def _single_screen_tile(name):
    """O recorte de volta no lugar dele numa tela de 1916x1076 com o cinza do fundo do jogo."""
    import cv2

    crop = cv2.imread(str(DATA / name), cv2.IMREAD_GRAYSCALE)
    tile = np.full(SINGLE_SIZE, int(np.median(crop)), np.uint8)
    x0, y0 = SINGLE_CROP
    tile[y0:y0 + crop.shape[0], x0:x0 + crop.shape[1]] = crop
    return cv2.cvtColor(tile, cv2.COLOR_GRAY2BGR)


@pytest.mark.parametrize("name", sorted(SINGLE_SCREEN))
def test_single_screen_hud_in_a_reduced_hud_area(name):
    """Na tela toda o HUD não é aceito; na área de 90% x 75% esticada de volta ele fica do
    tamanho normal (escala 1,00, no mesmo lugar do da 5F 12/3 pelo Discord) e as 6 vagas saem."""
    top_atk, expected = SINGLE_SCREEN[name]
    tile = _single_screen_tile(name)
    full = bans.tile_gray(tile)
    hud = bans.find_hud(full)
    assert not (hud.legible() and hud.full_scale(full.shape[1]) and bans.read_tile(0.0, 0, full, hud))
    assert bans.HUD_AREAS[1] == (0.915, 0.75)
    gray = bans.tile_gray(tile, bans.HUD_AREAS[1])
    assert gray.shape == full.shape == (234, bans.REF_W)
    hud = bans.find_hud(gray)
    assert hud.legible() and hud.full_scale(gray.shape[1]) and abs(hud.k - 1.0) < 0.03
    assert abs(hud.x - 116) <= 2 and abs(hud.y - 1) <= 2
    obs = bans.read_tile(0.0, 0, gray, hud)
    assert obs is not None and (obs.quality(True) > obs.quality(False)) == top_atk
    assert [obs.best(i, obs.side_of(row, top_atk))[0] for i, (row, _) in enumerate(CELLS)] == expected


def _frames(tile, n=4):
    def iter_frames(path, fps, *, start=None, end=None, **_):
        for i in range(n):
            yield (start or 0.0) + i / fps, tile.copy()
    return iter_frames


def test_single_screen_search_falls_back_to_the_reduced_hud_area(monkeypatch):
    """BanSearch numa live de uma tela só: sem leitura na área normal, procura na reduzida,
    guarda a área da tela e as escolhas seguintes já são lidas nela."""
    from r6rounds import video
    from r6rounds.layout import LayoutTracker

    name = "jj_12_9_villa_round4_hud_reduzido.png"
    tile = _single_screen_tile(name)
    monkeypatch.setattr(video, "iter_frames", _frames(tile))
    h, w = SINGLE_SIZE
    search = bans.BanSearch("x.mp4", fps=2.0, max_height=1080, keyframes_only=False,
                            make_tracker=lambda frame: LayoutTracker(fixed_area=(0, 0, w, h)), log=lambda *_: None)
    match = MatchMap(1, [_ev(3, -bans.WINDOW_FROM_S)])
    search.run([match])
    assert len(search.observations) == 4 and list(search.areas.values()) == [bans.HUD_AREAS[1]]
    [line] = match.ban_log
    assert "HUD em 100% do tamanho normal (área do HUD reduzida: 92% x 75% da tela); 4 leitura(s)" in line
    top_atk, expected = SINGLE_SCREEN[name]
    for obs in search.observations:
        assert [obs.best(i, obs.side_of(row, top_atk))[0] for i, (row, _) in enumerate(CELLS)] == expected
    # o recorte gravado (bans_icones.npz) refaz a mesma leitura com a área da tela (o recorte
    # não a guarda; ele é guardado em float16: a nota pode mudar 0,001, como em MON 0,694 ->
    # 0,693 na vaga 5 com o ícone mais alto)
    for block, meta, obs in zip(search.blocks, search.block_meta, search.observations):
        again = bans.reread(block, meta, area=bans.HUD_AREAS[1])
        assert again is not None
        for side in (bans.ATK, bans.DEF):
            assert [[n for n, _ in cell] for cell in again.picks[side]] == [[n for n, _ in cell] for cell in obs.picks[side]]
            for a, b in zip(again.picks[side], obs.picks[side]):
                assert all(abs(x - y) <= 0.002 for (_, x), (_, y) in zip(a, b))


def test_reduced_hud_area_is_only_tried_on_a_single_screen(monkeypatch):
    """A mesma tela ocupando só metade do quadro (uma tela da grade): nada muda, nenhuma leitura."""
    from r6rounds import video
    from r6rounds.layout import LayoutTracker

    tile = _single_screen_tile("jj_12_9_villa_round4_hud_reduzido.png")
    h, w = SINGLE_SIZE
    frame = np.zeros((h, 2 * w, 3), np.uint8)
    frame[:, :w] = tile
    monkeypatch.setattr(video, "iter_frames", _frames(frame))
    search = bans.BanSearch("x.mp4", fps=2.0, max_height=1080, keyframes_only=False,
                            make_tracker=lambda f: LayoutTracker(fixed_area=(0, 0, w, h)), log=lambda *_: None)
    search.run([MatchMap(1, [_ev(3, -bans.WINDOW_FROM_S)])])
    assert search.observations == [] and search.areas == {}


def test_icon_bank_has_every_operator_and_no_ban():
    bank = bans.icons()
    names = {(side, name) for name, side in zip(bank.names, bank.sides)}
    assert {(ATK, NO_BAN), (DEF, NO_BAN)} <= names
    assert {(ATK, "SLE"), (ATK, "NOM"), (ATK, "GRIM"), (DEF, "MIR"), (DEF, "NOO")} <= names
    assert len({n for s, n in names if s == ATK}) >= 38 and len({n for s, n in names if s == DEF}) >= 38


# ---------------------------------------------------------------- decisão (leituras montadas)

def _obs(t, top, bottom, top_atk=True, score=0.9, other=0.3, tile=0):
    """Leitura de uma tela: fileira de cima ``top`` (3 siglas) e de baixo ``bottom``.
    O lado certo de cada fileira lê com ``score``; o lado errado lê lixo com ``other``."""
    picks = {ATK: [], DEF: []}
    for row, col in CELLS:
        name = (top if row == 0 else bottom)[col]
        right = ATK if (row == 0) == top_atk else DEF
        for side in (ATK, DEF):
            if side == right:
                cell = [(name, score), ("XXX", score - 0.2)] if isinstance(name, str) else list(name)
            else:
                cell = [("LIXO", other)]
            picks[side].append(cell)
    return BanObs(t, tile, picks)


def _map(*banners):
    return MatchMap(1, [_ev(n, t) for n, t in banners])


def test_sides_flip_at_halftime():
    m = _map((3, 0.0), (9, 1000.0))
    obs = [_obs(20 + i, ["SLE", "THA", "ASH"], ["MIR", "KAI", "BAN"], top_atk=True) for i in range(5)]
    obs += [_obs(1020 + i, ["MIR", "VAL", "ECH"], ["ASH", "ZOF", "-"], top_atk=False) for i in range(5)]
    result = bans.decide(m, obs)
    assert result.we_defended_first is True
    assert result.values == ["SLE", "THA", "ASH", "MIR", "KAI", "BAN", "MIR", "VAL", "ECH", "ASH", "ZOF", "-"]
    assert result.by_side() == {"nosso_def": ["MIR", "VAL", "ECH"], "deles_atk": ["ASH", "ZOF", "-"],
                                "nosso_atk": ["SLE", "THA", "ASH"], "deles_def": ["MIR", "KAI", "BAN"]}


def _strange(cell, reveals=(), score=0.9):
    """As vagas que podem ser de operador novo, com ``cell`` na 2ª vaga de cima do 1º tempo."""
    m = _map((3, 0.0), (9, 1000.0))
    obs = [_obs(20 + i, ["SLE", cell, "ASH"], ["MIR", "KAI", "BAN"], score=score) for i in range(5)]
    obs += [_obs(1020 + i, ["MIR", "VAL", "ECH"], ["ASH", "ZOF", "NOM"], top_atk=False, score=score) for i in range(5)]
    result = bans.decide(m, obs, list(reveals))
    assert result.values[1] == "THA"                      # só avisa: o ban não muda
    return [i for i, new in enumerate(result.strange) if new]


def test_an_icon_that_matches_badly_may_be_a_new_operator():
    assert _strange([("THA", 0.9), ("ACE", 0.7)]) == []
    assert _strange([("THA", 0.7), ("ACE", 0.5)]) == [1]                                # casou mal
    assert _strange([("THA", 0.9), ("ACE", 0.89)]) == [1]                               # quase empatou com o 2º
    # na live borrada (720p, tela única) todos casam mal: não dá para saber, e não avisa
    assert _strange([("THA", 0.7), ("ACE", 0.5)], score=0.82) == []


def test_the_ban_given_by_hand_is_not_a_new_operator():
    """A resposta do analista apaga a dúvida da vaga, e só a dela."""
    answer = MapBans(["SLE", "THA", "ASH", "MIR", "KAI", "BAN", "MIR", "VAL", "ECH", "ASH", "ZOF", "NOM"], True, strange=[True] * 12)
    titles = list(bans.SHEET_TITLES)
    slot = titles[answer.sheet_values().index("THA")]
    answer.give(slot, "ACE")
    assert answer.values[1] == "ACE" and answer.strange == [True, False] + [True] * 10


def test_we_attacked_first():
    m = _map((3, 0.0), (9, 1000.0))
    obs = [_obs(20 + i, ["MIR", "VAL", "ECH"], ["SLE", "THA", "ASH"], top_atk=False) for i in range(5)]
    obs += [_obs(1020 + i, ["ASH", "ZOF", "NOM"], ["MIR", "KAI", "BAN"], top_atk=True) for i in range(5)]
    result = bans.decide(m, obs)
    assert result.we_defended_first is False
    assert result.by_side()["nosso_def"] == ["MIR", "VAL", "ECH"]
    assert result.by_side()["deles_def"] == ["MIR", "KAI", "BAN"]
    assert "começamos atacando" in result.text()


def test_majority_of_reads_wins_each_slot():
    m = _map((3, 0.0))
    obs = [_obs(20 + i, ["SLE", "THA", "ASH"], ["MIR", "KAI", "BAN"]) for i in range(6)]
    obs += [_obs(30 + i, ["SLE", "THE", "ASH"], ["MIR", "KAI", "BAN"]) for i in range(2)]   # THA lido como THE
    result = bans.decide(m, obs)
    assert result.values[:6] == ["SLE", "THA", "ASH", "MIR", "KAI", "BAN"]
    assert result.votes[1] == 6


def test_same_team_does_not_ban_the_same_operator_twice():
    """Duas vagas da mesma fileira com o mesmo operador mais votado: a vaga com mais
    votos fica com ele e a outra vai para a 2ª opção dela."""
    m = _map((3, 0.0))
    obs = [_obs(20 + i, ["SLE", [("SLE", 0.8), ("SEN", 0.78)], "ASH"], ["MIR", "KAI", "BAN"]) for i in range(5)]
    obs += [_obs(30 + i, ["SLE", "SEN", "ASH"], ["MIR", "KAI", "BAN"]) for i in range(bans.MIN_VOTES)]
    result = bans.decide(m, obs)
    assert result.values[:3] == ["SLE", "SEN", "ASH"]


def test_no_ban_may_repeat():
    m = _map((3, 0.0))
    obs = [_obs(20 + i, ["-", "-", "-"], ["MIR", "-", "-"]) for i in range(4)]
    assert bans.decide(m, obs).values[:6] == ["-", "-", "-", "MIR", "-", "-"]


def test_nothing_read_is_unknown():
    result = bans.decide(_map((3, 0.0), (9, 1000.0)), [])
    assert result.values == [UNKNOWN] * 12 and result.we_defended_first is None
    assert not result.found and result.by_side() is None
    assert result.text() == "Bans: não foram lidos (HUD dos bans não achado ou ilegível)"


def test_note_when_the_winner_has_less_than_half_of_the_reads():
    m = _map((3, 0.0))
    obs = [_obs(20 + i, ["SLE", name, "ASH"], ["MIR", "KAI", "BAN"])
           for i, name in enumerate(["THA", "THA", "THA", "THE", "THE", "TWI", "ZOF"])]
    result = bans.decide(m, obs)
    assert result.values[1] == "THA"
    assert result.notes == ["Nosso ATK 2: THA em só 3 de 7 leituras"]       # defendemos: banimos atacantes


def test_a_ban_needs_a_few_agreeing_reads():
    """Ícones parecidos se confundem numa leitura só (YIN/ZOF, MIR/LES): com menos de
    MIN_VOTES leituras a favor, o ban fica "?" (melhor que um ban errado)."""
    m = _map((3, 0.0))
    obs = [_obs(20 + i, ["SLE", "THA", "ASH"], ["MIR", "KAI", "BAN"]) for i in range(bans.MIN_VOTES)]
    obs += [_obs(30, ["SLE", "THA", "ASH"], ["MIR", "KAI", "BAN"], top_atk=False)]   # não bate com os lados
    assert bans.decide(m, obs).values[:6] == ["SLE", "THA", "ASH", "MIR", "KAI", "BAN"]
    few = bans.decide(m, obs[:bans.MIN_VOTES - 1])
    assert few.values[:6] == ["?"] * 6 and not few.found
    assert few.notes[0] == "Nosso ATK 1: só 2 leitura(s) (SLE), fica ?"
    assert few.text() == "Bans: não foram lidos (HUD dos bans não achado ou ilegível)"


# A única leitura de bans do Falcons 11/05 (Fortress, mapa 3, 2:45:27): notas baixas e
# 4 de 6 erradas (gabarito: nosso ATK SNA YIN GLA, deles DEF KAI MIR BAN).
FALCONS_ONE_READ = {
    "t": 9927.0, "tile": 7,
    "atk": [[["SNA", 0.629], ["BLI", 0.569], ["NOM", 0.507]], [["ZOF", 0.875], ["GLA", 0.865], ["MON", 0.853]],
            [["GLA", 0.837], ["MON", 0.809], ["NOM", 0.789]], [["STR", 0.49], ["GRID", 0.453], ["DOK", 0.434]],
            [["TWI", 0.838], ["ZOF", 0.81], ["BLI", 0.802]], [["GLA", 0.814], ["MON", 0.786], ["NOM", 0.786]]],
    "def": [[["ELA", 0.537], ["AZA", 0.507], ["ALI", 0.493]], [["ROO", 0.818], ["ARU", 0.816], ["LES", 0.814]],
            [["JAG", 0.834], ["ARU", 0.822], ["ROO", 0.822]], [["ECH", 0.694], ["KAP", 0.619], ["FEN", 0.522]],
            [["LES", 0.852], ["ROO", 0.85], ["ARU", 0.814]], [["ARU", 0.826], ["LES", 0.79], ["BAN", 0.786]]]}


def test_one_loose_read_does_not_become_bans():
    m = _map(*[(n, 9200.0 + 100 * n) for n in range(1, 12)])          # a leitura cai numa escolha do 2º tempo
    result = bans.decide(m, [bans.BanObs.from_dict(FALCONS_ONE_READ)])
    assert result.sheet_values() == ["?"] * 12 and not result.found


def test_reads_that_do_not_fit_the_half_sides_are_dropped():
    """Uma tela cuja leitura só bate com os lados trocados (ex.: o jogador abriu outro
    vídeo) não vota no tempo em que os lados são os outros."""
    m = _map((3, 0.0))
    obs = [_obs(20 + i, ["SLE", "THA", "ASH"], ["MIR", "KAI", "BAN"], top_atk=True) for i in range(6)]
    obs += [_obs(30 + i, ["VAL", "ECH", "MUT"], ["ZOF", "NOM", "IQ"], top_atk=False) for i in range(2)]
    result = bans.decide(m, obs)
    assert result.values[:6] == ["SLE", "THA", "ASH", "MIR", "KAI", "BAN"]


def test_settled_needs_enough_agreeing_reads():
    m = _map((3, 0.0))
    few = [_obs(20 + i, ["SLE", "THA", "ASH"], ["MIR", "KAI", "BAN"]) for i in range(bans.SETTLED_VOTES - 1)]
    assert not bans.settled(m, few, 1)
    enough = few + [_obs(40, ["SLE", "THA", "ASH"], ["MIR", "KAI", "BAN"])]
    assert bans.settled(m, enough, 1)
    assert not bans.settled(m, enough, 2)


def test_op_select_windows_follow_the_banners():
    m = _map((1, 100.0), (2, 140.0), (3, 300.0))
    assert bans.op_select_windows(m) == [(2, 110.0, 140.0), (3, 150.0, 215.0), (4, 310.0, 375.0)]


def test_a_recreated_room_is_read_first_and_before_its_own_banner():
    """Sala recriada no meio do 1º tempo (lobby visto aos 1400 s, entre os banners dos rounds 4 e 5): a
    escolha de operador do round 5 vem depois do lobby, longe do banner do 4; a janela dela é contada do
    banner do 5. As do jogo novo são lidas primeiro (as de antes bastavam para parar de ler), e de tudo o
    que foi lido são elas que dizem quem foi banido."""
    m = _map((1, 200.0), (2, 500.0), (3, 800.0), (4, 1100.0), (5, 1800.0), (6, 2100.0))
    normal = [(5, 1110.0, 1175.0), (6, 1810.0, 1875.0)]
    assert bans.op_select_windows(m)[-3:] == [*normal, (7, 2110.0, 2175.0)]
    assert [r for r, _, _ in bans.reading_order(m)[1]] == [4, 5, 6, 2, 3]
    m.lobbies = [1400.0]
    new = (5, 1470.0, 1750.0)                       # 330 a 50 s antes do banner do round 5
    assert bans.op_select_windows(m)[-1] == new
    assert bans.reading_order(m)[1][:3] == [new, normal[1], (4, 810.0, 875.0)]
    old = [_obs(820 + i, ["SLE", "THA", "ASH"], ["MIR", "KAI", "BAN"]) for i in range(40)]
    late = [_obs(1600 + i, ["THA", "SLE", "BUC"], ["BAN", "MIR", "VIG"]) for i in range(bans.SETTLED_VOTES)]
    assert bans.decide(m, old + late[1:]).by_side()["nosso_atk"] == ["SLE", "THA", "ASH"]     # poucas: valem todas
    bans_ = bans.decide(m, old + late).by_side()
    assert (bans_["nosso_atk"], bans_["deles_def"]) == (["THA", "SLE", "BUC"], ["BAN", "MIR", "VIG"])


# Decisão do analista (23/12): "Se a ordem dos bans mudou, mas os operadores se mantiveram iguais", vale a ordem
# inicial. Até a 0.17.52 valia a ordem da última sala, e estes testes cobravam ela.
@pytest.mark.parametrize("first, by_hand, last, order", [
    ("SLE THA ASH", True, "ASH SLE THA", "SLE THA ASH"),      # os mesmos operadores: a ordem da sala inicial
    ("SLE THA ASH", False, "ASH SLE THA", "SLE THA ASH"),     # ... também se a nova recomeçou do round 1
    ("SLE THA ASH", True, "ASH SLE BUC", "ASH SLE BUC"),      # outro operador: a sala nova
    ("? ? ?", True, "ASH SLE THA", "ASH SLE THA"),            # sala inicial não lida: a sala nova
    ("SLE ? ?", True, "ASH SLE THA", "ASH SLE THA"),          # lida de menos para saber a ordem: a sala nova
    ("? ? ASH", True, "THA ASH SLE", "THA ASH SLE"),
    ("SLE THA ?", True, "THA SLE ASH", "SLE THA ASH"),        # caiu antes do 3º ban: a ordem dos 2 que tinha
    ("SLE THA ?", False, "THA SLE ASH", "SLE THA ASH"),
    ("SLE THA ?", True, "ASH THA SLE", "SLE THA ASH"),        # posta à mão, com os mesmos: sobra o 3º
    ("SLE ? ASH", True, "ASH THA SLE", "SLE THA ASH"),
    ("SLE THA ?", False, "SLE ASH THA", "SLE ASH THA"),       # refez os bans: 2 primeiros diferentes, a sala nova
    ("SLE THA ?", True, "THA BUC ASH", "THA BUC ASH"),
    ("SLE THA ASH", True, "THA ? ASH", "THA ? ASH"),          # a nova com uma vaga sem leitura: não dá para comparar
    ("SLE - ASH", True, "ASH SLE -", "SLE - ASH"),            # "sem ban" também tem lugar
    ("- - ASH", True, "- ASH -", "- - ASH"),
])
def test_the_ban_order_is_the_first_rooms_when_the_operators_are_the_same(first, by_hand, last, order):
    assert " ".join(bans._first_order(last.split(), [(first.split(), by_hand)])) == order


def test_with_more_than_one_recreated_room_the_order_is_the_first_one_that_was_read():
    rooms = [(["?"] * 3, True), (["THA", "ASH", "SLE"], True), (["SLE", "THA", "ASH"], True)]
    assert bans._first_order(["ASH", "SLE", "THA"], rooms) == ["THA", "ASH", "SLE"]
    # a 1ª sala com outros operadores: vale a 1ª que já tinha os da última
    rooms[0] = (["BUC", "THA", "SLE"], True)
    assert bans._first_order(["ASH", "SLE", "THA"], rooms) == ["THA", "ASH", "SLE"]


def test_a_recreated_room_keeps_the_ban_order_of_the_first_room():
    """Sala recriada nos rounds 5 e 6: vale a ordem da inicial, mesmo com menos leituras e lida só até onde dá
    para dizer a ordem; o time que trocou um operador fica com a da sala nova. O aviso diz o que aconteceu."""
    m = _map((1, 200.0), (2, 500.0), (3, 800.0), (4, 1100.0), (5, 1800.0), (6, 2500.0))
    m.lobbies = [1400.0, 2050.0]
    first = [_obs(820 + i, ["SLE", "THA", "ASH"], ["MIR", "KAI", "BAN"]) for i in range(bans.MIN_VOTES)]
    late = [_obs(1500 + i, ["THA", "SLE", "ASH"], ["KAI", "MIR", "VIG"]) for i in range(20)]
    late += [_obs(2200 + i, ["ASH", "SLE", "THA"], ["VIG", "KAI", "MIR"]) for i in range(30)]
    assert [(room.since, room.until) for room in bans._early_rooms(m, 1)] == [(-1e18, 1400.0), (1400.0, 2050.0)]
    result = bans.decide(m, first + late)
    assert result.by_side()["nosso_atk"] == ["SLE", "THA", "ASH"]           # a inicial
    assert result.by_side()["deles_def"] == ["KAI", "MIR", "VIG"]           # VIG no lugar do BAN: a 1ª com os três
    assert result.votes[:6] == [30] * 6
    assert result.notes == [
        "Nosso ATK: a sala foi recriada com os mesmos bans em outra ordem (ASH SLE THA); vale a da sala inicial",
        "Deles DEF: a sala foi recriada com os mesmos bans em outra ordem (VIG KAI MIR); vale a da sala inicial"]
    # uma leitura a menos na inicial: não diz a ordem, e vale a da sala seguinte; sem nenhuma, a da nova
    assert bans.decide(m, first[1:] + late).by_side()["nosso_atk"] == ["THA", "SLE", "ASH"]
    assert bans.decide(m, late[20:]).by_side()["nosso_atk"] == ["ASH", "SLE", "THA"]
    # só com os 2 primeiros bans lidos na sala inicial (escolha do round 2), o 3º é o que sobra
    early = [_obs(220 + i, ["THA", "ASH", "-"], ["MIR", "KAI", "-"]) for i in range(5)]
    assert bans.decide(m, early + late).by_side()["nosso_atk"] == ["THA", "ASH", "SLE"]
    # sem sala recriada não há ordem inicial: todas as leituras do tempo contam juntas
    m.lobbies = []
    assert bans._early_rooms(m, 1) == [] and not bans.decide(m, first + late).notes


def test_the_reveal_gives_the_first_order_only_when_it_showed_both_bans():
    """Sala recriada no round 5. Na inicial, o HUD mostra SLE e THA; a revelação do round 1 deu THA e SLE: vale a
    dela, que veio antes. Com um dos dois nomes só, a revelação não diz em que vaga ele ficou, e vale o HUD."""
    from r6rounds.reveal import Reveal

    m = _map((1, 200.0), (2, 500.0), (3, 800.0), (4, 1100.0), (5, 1800.0), (6, 2500.0))
    m.lobbies = [1400.0]
    seen = [_obs(820 + i, ["SLE", "THA", "ASH"], ["MIR", "KAI", "BAN"]) for i in range(20)]
    seen += [_obs(1500 + i, ["ASH", "SLE", "THA"], ["MIR", "KAI", "BAN"]) for i in range(20)]
    shown = [Reveal(t, tile, ours, ATK, theirs, DEF) for t, ours, theirs in ((10.0, "THA", "MIR"), (30.0, "SLE", "KAI"))
             for tile in range(3)]
    assert bans.decide(m, seen, shown).by_side()["nosso_atk"] == ["THA", "SLE", "ASH"]
    assert bans.decide(m, seen, shown[:3]).by_side()["nosso_atk"] == ["SLE", "THA", "ASH"]
    assert bans.decide(m, seen, shown[3:]).by_side()["nosso_atk"] == ["SLE", "THA", "ASH"]
    assert bans.decide(m, seen).by_side()["nosso_atk"] == ["SLE", "THA", "ASH"]


def test_a_ban_revealed_alone_does_not_say_its_place():
    """A sala caiu depois da fase de ban do round 4, e da inicial só se viu a revelação. Nosso time: um dos 2
    bans do round 1 (THA) e o 3º (ASH). THA tanto pode ser o 1º como o 2º (nas lives de treino, o 2º em 44 de
    56): não dá para saber a ordem inicial, vale a da sala nova. Do outro time apareceram os 2: vale a inicial."""
    from r6rounds.reveal import Reveal

    m = _map((1, 200.0), (2, 500.0), (3, 800.0), (4, 1100.0), (5, 1800.0), (6, 2500.0))
    m.lobbies = [1400.0]
    late = [_obs(1500 + i, ["SLE", "THA", "ASH"], ["MIR", "KAI", "BAN"]) for i in range(20)]
    shown = [Reveal(t, tile, ours, ATK, theirs, DEF) for tile in range(3)
             for t, ours, theirs in ((10.0, "THA", "KAI"), (30.0, "THA", "MIR"), (900.0, "ASH", "BAN"))]
    [room] = bans._early_rooms(m, 1)
    assert bans._room_order(m, late, shown, -1e18, 1, True, room) == [["?", "?", "ASH"], ["KAI", "MIR", "BAN"]]
    result = bans.decide(m, late, shown).by_side()
    assert (result["nosso_atk"], result["deles_def"]) == (["SLE", "THA", "ASH"], ["KAI", "MIR", "BAN"])
    # com o HUD da sala inicial a vaga dele se sabe, e o outro é o que sobra
    early = [_obs(520 + i, ["XXX", "THA", "-"], ["KAI", "MIR", "-"]) for i in range(5)]
    assert bans._room_order(m, early, shown, -1e18, 1, True, room)[0] == ["XXX", "THA", "ASH"]
    early = [_obs(520 + i, ["THA", "SLE", "-"], ["KAI", "MIR", "-"]) for i in range(5)]
    assert bans.decide(m, early + late, shown).by_side()["nosso_atk"] == ["THA", "SLE", "ASH"]
    # um "sem ban" no round 1 e outro no round 4: cada um na vaga dele
    shown = [Reveal(t, tile, ours, None if ours == "-" else ATK, "KAI", DEF) for tile in range(3)
             for t, ours in ((10.0, "THA"), (30.0, "-"), (900.0, "-"))]
    assert bans._room_order(m, late, shown, -1e18, 1, True, room)[0] == ["THA", "-", "-"]


def test_the_ban_phase_at_the_start_of_a_middle_room_is_not_the_round_10_one():
    """Duas quedas no 2º tempo: a sala do round 10 recomeçou do round 1 e refez os bans (eles, SNA e HIB, e depois
    ACE), e a do 11 abriu com os mesmos. A revelação antes do round 10 é a dos 2 primeiros bans do jogo novo, e não
    a do 3º ban da partida: não conta para a ordem da sala do meio (saía ACE, HIB, SNA)."""
    from r6rounds.reveal import Reveal

    m = _map(*[(n, 300.0 * n) for n in range(1, 10)], (10, 3400.0), (11, 4200.0), (12, 4500.0))
    m.lobbies = [2800.0, 3700.0]
    m.rounds[9].notes += ["REMAKE: a partida foi recriada", "depois do remake (no jogo novo: round 1)"]
    assert [(room.banner, room.shown, room.by_hand) for room in bans._early_rooms(m, 2)] == [
        (-1e18, 2800.0, False), (3400.0, 3700.0, True)]
    obs = [_obs(2120 + i, ["VAL", "ECH", "-"], ["ZOF", "NOM", "-"], top_atk=False) for i in range(20)]
    obs += [_obs(3420 + i, ["VAL", "ECH", "-"], ["SNA", "HIB", "-"], top_atk=False) for i in range(20)]
    obs += [_obs(4220 + i, ["VAL", "ECH", "MUT"], ["SNA", "HIB", "ACE"], top_atk=False) for i in range(20)]
    shown = [Reveal(t, tile, ours, DEF, theirs, ATK) for tile in range(3)
             for t, ours, theirs in ((3100.0, "VAL", "SNA"), (3120.0, "ECH", "HIB"))]
    assert {bans.reveal_phase(m, r.t) for r in shown} == {10}
    assert bans.decide(m, obs, shown).by_side()["deles_atk"] == ["SNA", "HIB", "ACE"]


def test_a_room_that_starts_again_from_round_1_also_keeps_the_first_order():
    """A sala caiu na escolha de operador do round 7 e o jogo novo refez a fase de ban: nosso time baniu os
    mesmos 2 em outra ordem (vale a inicial, e o 3º ban é o do jogo novo); eles trocaram um (vale a nova, mesmo
    que o operador de antes volte no 3º ban)."""
    m = _map(*[(n, 300.0 * n) for n in range(1, 7)], *[(n, 600.0 + 300.0 * n) for n in range(7, 13)])
    m.lobbies = [1870.0]
    [room] = bans._early_rooms(m, 2)
    assert bans._new_games(m)[0].fresh and not room.by_hand
    first = [_obs(1820 + i, ["VAL", "ECH", "-"], ["ZOF", "NOM", "-"], top_atk=False) for i in range(20)]
    second = [_obs(3320 + i, ["ECH", "VAL", "MUT"], ["ZOF", "IQ", "NOM"], top_atk=False) for i in range(20)]
    result = bans.decide(m, first + second).by_side()
    assert (result["nosso_def"], result["deles_atk"]) == (["VAL", "ECH", "MUT"], ["ZOF", "IQ", "NOM"])


def test_the_order_of_the_first_half_does_not_change_the_second():
    """A sala que entrou no round 5 não muda a ordem dos bans do 1º tempo, mas os do 2º foram feitos nela."""
    m = _map(*[(n, 300.0 * n) for n in range(1, 5)], *[(n, 600.0 + 300.0 * n) for n in range(5, 13)])
    m.lobbies = [1400.0]
    first = [_obs(920 + i, ["SLE", "THA", "ASH"], ["MIR", "KAI", "BAN"]) for i in range(20)]
    first += [_obs(2000 + i, ["ASH", "THA", "SLE"], ["MIR", "KAI", "BAN"]) for i in range(20)]
    second = [_obs(3320 + i, ["VAL", "ECH", "MUT"], ["ZOF", "NOM", "IQ"], top_atk=False) for i in range(20)]
    result = bans.decide(m, first + second).by_side()
    assert (result["nosso_atk"], result["nosso_def"]) == (["SLE", "THA", "ASH"], ["VAL", "ECH", "MUT"])
    assert bans._early_rooms(m, 2) == []


def test_without_the_lobby_the_reveal_between_the_two_rooms_does_not_count_for_the_first():
    """Sem o lobby no vídeo não dá para saber de que sala é a revelação entre os dois banners: a da sala
    inicial vai só até o banner anterior."""
    m = _map((1, 200.0), (2, 500.0), (3, 800.0))
    m.rounds[2].notes.append("REMAKE: a partida foi recriada com o placar aqui")
    [room] = bans._early_rooms(m, 1)
    assert (room.until, room.shown, room.by_hand) == (800.0, 500.0, True)
    m.lobbies = [600.0]
    [room] = bans._early_rooms(m, 1)
    assert (room.until, room.shown) == (600.0, 600.0)


def test_a_room_that_starts_again_from_round_1_still_reads_every_window():
    """A janela nova não passa por cima da do banner anterior, e sem lobby no vídeo não há janela nova."""
    m = _map((1, 200.0), (2, 500.0))
    m.lobbies = [260.0]
    assert bans.op_select_windows(m)[-1] == (2, 275.0, 450.0)       # começa onde a outra acaba
    m.rounds[1].notes.append("REMAKE: a partida foi recriada com o placar aqui")
    m.lobbies = []
    assert bans.op_select_windows(m) == [(2, 210.0, 275.0), (3, 510.0, 575.0)]
    assert [(g.round_no, g.since) for g in bans._new_games(m)] == [(2, 500.0)]


def test_observation_round_trip():
    obs = _obs(12.5, ["SLE", "THA", "ASH"], ["MIR", "KAI", "BAN"], tile=3)
    back = BanObs.from_dict(obs.to_dict())
    assert back == obs


# ---------------------------------------------------------------- saídas

def _fortress_bans():
    return MapBans(list(LOS_FORTRESS), True, [20] * 12)


def test_bans_go_to_the_last_row_of_each_map(tmp_path):
    from test_answers import _maps

    from r6rounds.report import BAN_TITLES, read_sheet, sheet_tsv, write_outputs
    from r6rounds.video import VideoSource

    maps = _maps(("WLWLWLWLWLWL", "Fortress"), ("WWWWWWLLLLL", "Lair"))
    maps[0].bans = _fortress_bans()
    maps[1].bans = bans.empty_bans()
    source = VideoSource(path=tmp_path / "v.mp4", title="LOS 11/1", date="2026-11-01")
    out = write_outputs(source, maps, tmp_path / "a")
    rows = read_sheet(out / "planilha.xlsx")
    assert [r.bans for r in rows if r.map == "Fortress"] == [()] * 11 + [tuple(LOS_SHEET)]
    assert [r.bans for r in rows if r.map == "Lair"] == [()] * 10 + [(UNKNOWN,) * 12]
    # a ordem da planilha de gabarito dos bans, seja qual for o lado em que começamos
    assert BAN_TITLES == ("Nosso DEF 1", "Nosso DEF 2", "Nosso DEF 3", "Deles ATK 1", "Deles ATK 2", "Deles ATK 3",
                          "Nosso ATK 1", "Nosso ATK 2", "Nosso ATK 3", "Deles DEF 1", "Deles DEF 2", "Deles DEF 3")
    tsv = sheet_tsv(maps, source).splitlines()
    assert tsv[11].split("\t")[-13:-1] == LOS_SHEET and tsv[0].split("\t")[-13:] == [""] * 13
    html = (out / "relatorio.html").read_text(encoding="utf-8")
    assert "GRIM" in html and "começamos defendendo" in html and "Nosso DEF 1" in html


def test_maps_without_ban_search_leave_the_columns_empty(tmp_path):
    from test_answers import _maps

    from r6rounds.report import read_sheet, write_outputs
    from r6rounds.video import VideoSource

    maps = _maps(("WLW", "Bank"))
    out = write_outputs(VideoSource(path=tmp_path / "v.mp4", title="x 1/1", date="2026-01-01"), maps, tmp_path / "a")
    assert all(r.bans == () for r in read_sheet(out / "planilha.xlsx"))


def test_summary_has_the_bans_line(tmp_path):
    from test_answers import _maps

    from r6rounds.report import summary_text
    from r6rounds.video import VideoSource

    maps = _maps(("WLWLWLWLWLWL", "Fortress"))
    maps[0].bans = _fortress_bans()
    text = summary_text(VideoSource(path=tmp_path / "v.mp4", title="LOS 11/1"), maps)
    assert ("Bans (começamos defendendo): Nosso DEF AZA WAM NOO | Deles ATK MON SNA GRIM | Nosso ATK SNA YIN GLA"
            " | Deles DEF AZA SMO MIR") in text


def test_replay_recomputes_the_bans_from_the_readings(real_obs):
    """leituras.json.gz guarda as leituras dos bans: refazer a conta sem o vídeo dá o mesmo."""
    from test_rounds import _video

    from r6rounds.readings import dump, replay
    from r6rounds.rounds import build_rounds

    dets = _video("WLWLWLWLWLWL")
    maps = build_rounds(dets)
    starts = {ev.round_no: ev.t_start for ev in maps[0].rounds}
    # as leituras reais, levadas para depois dos banners dos rounds 3 e 9 deste vídeo montado
    first, second = real_obs
    moved = [BanObs(o.t + starts[3] + bans.WINDOW_FROM_S, o.tile, o.picks) for o in first]
    moved += [BanObs(o.t - 1000.0 + starts[9] + bans.WINDOW_FROM_S, o.tile, o.picks) for o in second]
    bans.decide_all(maps, moved)
    assert maps[0].bans.values == LOS_FORTRESS
    data = dump(dets, [], max_rounds=12, lobbies=None, in_lobby=None)
    data["bans"] = [o.to_dict() for o in moved]
    again = replay(data)
    assert again[0].bans.values == LOS_FORTRESS
    del data["bans"]                                        # leituras de versões antigas: sem bans
    assert replay(data)[0].bans is None


def _windows_read(monkeypatch, found, lobbies=()):
    """Rounds cujas escolhas de operador foram lidas, com ``found(round)`` leituras em cada uma."""
    m = _map(*[(n, 200.0 * n) for n in range(1, 12)])
    m.lobbies = list(lobbies)
    by_lo = {lo: r for r, lo, _ in bans.op_select_windows(m)}
    read = []

    def window(self, lo, hi, photo=False):
        r = by_lo[lo]
        read.append(r)
        top_atk = bans.half_of(r) == 1
        self.observations += [_obs(lo + i, ["SLE", "THA", "ASH"], ["MIR", "KAI", "BAN"], top_atk=top_atk)
                              for i in range(found(r))]
        return bans._Look(photo=photo)

    monkeypatch.setattr(bans.BanSearch, "_window", window)
    bans.BanSearch("x.mp4", fps=2.0, max_height=720, keyframes_only=False, make_tracker=None).run([m])
    return read


def test_rounds_4_to_6_and_10_to_12_are_read_first_and_agreeing_reads_stop_the_half(monkeypatch):
    assert _windows_read(monkeypatch, lambda r: 20) == [4, 10]
    # sala recriada no round 5: a nova diz quem foi banido e a inicial, a ordem; cada uma é lida até bastar
    assert _windows_read(monkeypatch, lambda r: 20, [850.0]) == [5, 4, 10]
    assert _windows_read(monkeypatch, lambda r: 5, [850.0]) == [5, 6, 4, 5, 10, 11]
    # recriada no round 3: a inicial só tem os 2 primeiros bans, e uma escolha de operador basta
    assert _windows_read(monkeypatch, lambda r: 20, [450.0]) == [4, 2, 10]


def test_half_without_any_legible_hud_is_given_up_after_three_op_selects(monkeypatch):
    assert _windows_read(monkeypatch, lambda r: 0) == [4, 5, 6, 10, 11, 12]
    # uma escolha com leituras (mas poucas) zera a contagem
    assert _windows_read(monkeypatch, lambda r: 2 if r == 6 else 0) == [4, 5, 6, 2, 3, 10, 11, 12]
    # sala recriada no round 5 (lobby aos 850 s): as do jogo novo primeiro (a do 5 pelo banner dele, 6), e
    # a janela a mais não tira a vez de nenhuma das outras
    assert _windows_read(monkeypatch, lambda r: 0, [850.0]) == [5, 6, 4, 5, 10, 11, 12]


# ---------------------------------------------------------------- recorte dos ícones (bans_icones.npz)

@pytest.mark.parametrize("name", sorted(TILES_1080P))
def test_the_saved_icon_crop_gives_the_same_reading(name):
    """O recorte do bloco de bans gravado com cada leitura refaz a mesma leitura (com os
    mesmos moldes): é com ele que um molde novo é testado nas lives inteiras, sem o vídeo."""
    gray = _tile_1080p(name)
    hud = bans.find_hud(gray)
    obs = bans.read_tile(0.0, 0, gray, hud)
    block, meta = bans.icon_block(gray, hud)
    assert block.shape == (bans.BLOCK_H, bans.BLOCK_W) and block.dtype == np.float16
    again = bans.reread(block, meta)
    for side in (bans.ATK, bans.DEF):
        assert [cell[0][0] for cell in obs.picks[side]] == [cell[0][0] for cell in again.picks[side]]
        for a, b in zip(obs.picks[side], again.picks[side]):
            assert abs(a[0][1] - b[0][1]) <= 0.01
    # nos mesmos pixels: com o cinza em float16 (como no recorte), cada ícone dá a
    # mesma nota em cada vaga, nos dois tamanhos do bloco
    calls = []
    real = bans.read_cells
    try:
        bans.read_cells = lambda g, h, bank=None, layout=bans.LAYOUTS[0]: calls.append(real(g, h, bank, layout)) or calls[-1]
        bans.read_tile(0.0, 0, gray.astype(np.float16).astype(np.float32), hud)
        bans.reread(block, meta)
    finally:
        bans.read_cells = real
    n = len(bans.LAYOUTS)
    for full, crop in zip(calls[:n], calls[n:]):
        assert np.abs(full - crop).max() < 1e-5


def test_the_icon_crop_holds_every_cell_up_to_the_largest_scale():
    """As 9 posições de cada vaga, nos dois tamanhos do bloco, cabem no recorte de
    escala 0,5 a 1,26 (tela de 457 px, a maior que não é reduzida), em qualquer posição."""
    for k in np.arange(0.5, 1.2601, 0.01):
        for hx in range(130, 134):
            for hy in range(0, 4):
                hud = bans.Hud(1.0, float(k), hx, hy)
                _, (_, _, _, _, x0, y0, _, _) = bans.icon_block(np.zeros((300, 457), np.float32), hud)
                for layout in bans.LAYOUTS:
                    size = hud.icon_size(layout)
                    for row, col in CELLS:
                        cx, cy = hud.cell(row, col, layout)
                        assert cx - 1 >= x0 and cy - 1 >= y0
                        assert cx + 1 + size <= x0 + bans.BLOCK_W and cy + 1 + size <= y0 + bans.BLOCK_H


def test_the_search_keeps_one_icon_crop_per_reading(tmp_path):
    from r6rounds import readings
    from r6rounds.layout import LayoutTracker

    search = bans.BanSearch(ROUND4, fps=2.0, max_height=720, keyframes_only=False,
                            make_tracker=lambda frame: LayoutTracker(), log=lambda *_: None)
    search.run([MatchMap(1, [_ev(3, -bans.WINDOW_FROM_S)])])
    assert len(search.blocks) == len(search.block_meta) == len(search.observations) > 0
    for block, meta, obs in zip(search.blocks, search.block_meta, search.observations):
        again = bans.reread(block, meta, obs.t, obs.tile)
        assert again is not None and (again.t, again.tile) == (obs.t, obs.tile)
        for side in (bans.ATK, bans.DEF):
            for a, b in zip(obs.picks[side], again.picks[side]):
                assert a[0][0] == b[0][0] and abs(a[0][1] - b[0][1]) <= 0.02
    # gravado ao lado do leituras.json.gz (que não muda), na ordem de "bans"
    data = {"formato": 1, "bans": [o.to_dict() for o in search.observations],
            readings.ICONS_KEY: {"blocos": search.blocks, "meta": search.block_meta,
                                 "t": [o.t for o in search.observations], "tela": [o.tile for o in search.observations]}}
    readings.save(tmp_path, data)
    assert readings.ICONS_KEY not in readings.load(tmp_path / readings.FILE)
    icons = readings.load_icons(tmp_path)
    assert icons["blocos"].shape == (len(search.observations), bans.BLOCK_H, bans.BLOCK_W)
    assert list(icons["t"]) == [o.t for o in search.observations]
    assert list(icons["tela"]) == [o.tile for o in search.observations]
    for i in range(len(search.observations)):
        from_file = bans.reread(icons["blocos"][i], icons["meta"][i], icons["t"][i], icons["tela"][i])
        assert from_file.picks == bans.reread(search.blocks[i], search.block_meta[i]).picks
    # análise sem bans na mesma pasta: o arquivo velho sai
    readings.save(tmp_path, {"formato": 1})
    assert readings.load_icons(tmp_path) is None


def test_the_analysis_saves_the_icon_crops_next_to_the_readings(tmp_path):
    """Na análise de verdade: o bans_icones.npz sai na pasta do vídeo, ao lado do
    leituras.json.gz, um recorte por leitura de "bans"."""
    from r6rounds import analyze, readings
    from r6rounds.analyze import Options, ScanStats
    from r6rounds.report import write_outputs
    from r6rounds.video import VideoSource

    source = VideoSource(path=ROUND4, title="LOS 11/1")
    match = MatchMap(1, [_ev(3, -bans.WINDOW_FROM_S)], name="Fortress")
    stats = ScanStats()
    stats.readings = {"formato": readings.FORMAT}
    analyze.read_bans(source, Options(), False, [match], stats, log=lambda *_: None)
    out = write_outputs(source, [match], tmp_path / "los", readings=stats.readings)
    data = readings.load(out / readings.FILE)
    icons = readings.load_icons(out)
    assert readings.ICONS_KEY not in data and len(data["bans"]) > 0
    assert icons["blocos"].shape == (len(data["bans"]), bans.BLOCK_H, bans.BLOCK_W)
    assert list(icons["t"]) == [o["t"] for o in data["bans"]]


def test_a_taller_icon_reads_the_bb_ban_squashed_in_the_reduced_hud_area():
    """SR 16/12 STATS, Kafe, "Deles ATK 2" (live de uma tela só, com a área do HUD reduzida e sem
    a tela de revelação no vídeo): o ícone do BLACKBEARD perde meio pixel de altura no quadrado
    8x8 e dava 0,58, perdendo para os moldes borrados do THATCHER e do BLITZ (THE em 34 de 41
    leituras). Na área reduzida o ícone também é comparado 1 px mais alto (``ICON_TALLER``):
    dá 0,80 e sai BB em todas. Na área normal (a grade) fica só o quadrado, como antes.
    São os recortes gravados (bans_icones.npz) das 41 leituras da escolha do round 4. Isso é com os
    moldes sem os reais (``_bank``); com os reais do BB, sai BB nas duas áreas."""
    z = np.load(DATA / "bans_sr_12_16_stats_kafe_round4.npz")
    assert len(z["t"]) == 41

    plain = _bank(np.nonzero(~bans.icons().real)[0])

    def votes(area, bank=plain):
        got = Counter()
        for block, meta, t, tile in zip(z["blocos"], z["meta"], z["t"], z["tela"]):
            obs = bans.reread(block, meta, float(t), int(tile), bank=bank, area=area)
            assert obs is not None                       # as mesmas leituras de antes
            got[obs.best(4, ATK)[0]] += 1
        return got

    assert votes(bans.HUD_AREAS[1]) == Counter({"BB": 41})
    normal = votes(bans.HUD_AREAS[0])
    assert normal["BB"] == 0 and normal.most_common(1)[0][0] == "THE"
    assert [votes(area, bans.icons())["BB"] for area in bans.HUD_AREAS] == [41, 41]


# Recortes gravados (bans_icones.npz) de vagas que o programa errava em lives de treino: 15 leituras de
# cada, espalhadas. (live, mapa, ban): (vaga em CELLS, quantas leituras o certo tem de ganhar no mínimo).
REAL_ICONS = {"iVloW42xdbE Lair MON": 8, "0EswoJ0mjRs Lair MON": 8, "o5NxQGaqoKg Kafe MON": 12,
              "o5NxQGaqoKg Kafe CAS": 8, "EJ_LhF0v45Y Kafe CAP": 12, "E-ho3pEeXE4 Chalet CAP": 8,
              "tHivN0h47M0 Border MUT": 12}


@pytest.mark.parametrize("cell", sorted(REAL_ICONS))
def test_icons_that_the_shrunken_emblem_confuses_need_the_real_templates(cell):
    """5F 6/3, CAG 6/28 e ZAKKILLA 7/15 (MONTAGNE lido GLAZ), ZAKKILLA 7/15 (CASTLE lido JAGER),
    Outlast 6/4 e DZ ACAD 7/13 (CAPITÃO lido GLAZ/THERMITE), SSG 6/16 (MUTE lido CASTLE): sem a
    tela de revelação, o ban saía errado pelos ícones. Com os moldes tirados dos recortes de verdade
    (a live de cada um testada também com os moldes das outras), sai certo."""
    z = np.load(DATA / "bans_moldes_reais.npz")
    name = cell[-3:]
    side = DEF if name in ("CAS", "MUT") else ATK
    idx = [i for i, q in enumerate(z["qual"]) if q == cell]
    assert len(idx) == 15
    plain = _bank(np.nonzero(~bans.icons().real)[0])

    def votes(bank):
        return Counter(bans.reread(z["blocos"][i], z["meta"][i], bank=bank).best(int(z["vaga"][i]), side)[0]
                       for i in idx)

    assert votes(plain).most_common(1)[0][0] != name
    now = votes(None)
    assert now.most_common(1)[0][0] == name and now[name] >= REAL_ICONS[cell]


@pytest.mark.parametrize("cell, sees", [("hrlyEqb4eMI Villa AZA", "ELA"), ("9bdt1RPimC4 Consulate GRIM", "FLO"),
                                        ("Aip7hWleBzQ Kafe MON", "GLA"), ("UousR4epd5Q Bank HIB", "MON")])
def test_an_operator_without_real_templates_keeps_what_its_emblem_reads(monkeypatch, cell, sees):
    """27 operadores nunca foram banidos nas lives de treino e não têm molde real (ASH, BUC, JAG, ROO...).
    Imitados aqui tirando os moldes reais de quem tem (dez recortes gravados de cada vaga): o emblema acertava,
    e o molde real de um parecido passava na frente (``NO_REAL_BONUS``)."""
    z = np.load(DATA / "bans_sem_molde_real.npz")
    name = cell.split()[-1]
    side = DEF if name == "AZA" else ATK
    idx = [i for i, q in enumerate(z["qual"]) if q == cell]
    assert len(idx) == 10
    full = bans.icons()

    def votes(bank):
        return Counter(bans.reread(z["blocos"][i], z["meta"][i], bank=bank).best(int(z["vaga"][i]), side)[0]
                       for i in idx)

    plain = _bank(np.nonzero(~full.real)[0])
    others = _bank(np.nonzero(~full.real | (np.array(full.names) != name))[0])
    assert votes(plain)[name] == votes(None)[name] == 10
    assert votes(others)[name] >= 9
    monkeypatch.setattr(bans, "NO_REAL_BONUS", 0.0)
    assert votes(others).most_common(1)[0][0] == sees


def test_the_advantage_is_only_for_the_emblem_winner_without_real_templates():
    """O JAGER (sem molde real) segura a vaga que o emblema dele ganha até 0,07; acima disso é do outro. Quem
    não ganharia pelos emblemas não leva vantagem nenhuma, e a nota guardada é sempre a medida."""
    bank = bans.icons()
    emblem = {n: idx[0] for n, idx in bank.without_real[DEF][0].items()}
    real = {n: next(i for i in bank.groups[DEF][n] if bank.real[i]) for n in ("CLA", "CAS")}
    assert "JAG" in bank.without_real[DEF][1] and "CLA" not in bank.without_real[DEF][1]

    def best(**notes):
        scores = np.full(len(bank), -1.0, np.float32)
        for key, value in notes.items():
            name, kind = key.split("_")
            scores[(emblem if kind == "emblema" else real)[name]] = value
        return bank.ranked(scores, DEF)[0]

    assert best(JAG_emblema=0.80, CLA_real=0.86) == ("JAG", 0.8)
    assert best(JAG_emblema=0.80, CLA_real=0.88) == ("CLA", 0.88)
    assert best(JAG_emblema=0.80, CLA_emblema=0.81, CLA_real=0.82) == ("CLA", 0.82)
    assert best(JAG_emblema=0.80, CLA_emblema=0.81, CAS_real=0.82) == ("CAS", 0.82)


def test_the_real_templates_do_not_decide_whether_it_is_the_operator_select(monkeypatch):
    """A nota do bloco (é a escolha de operador? em que tamanho?) sai dos moldes sem os reais: quatro
    vagas iguaizinhas a moldes reais (nota 1 neles, bem menos nos emblemas) não fazem uma leitura."""
    bank = bans.icons()
    assert bank.real.sum() >= 100 and all(bank.allowed(layout.name)[bank.real].all() for layout in bans.LAYOUTS)
    layout = bans.LAYOUTS[0]
    monkeypatch.setattr(bans, "LAYOUTS", (layout,))
    hud = bans.Hud(1.0, 1.0, 100, 10, 0)
    size = hud.icon_size(layout)
    mat = bank.matrix(size)
    gray = np.zeros((200, 416), np.float32)
    for row, side in enumerate((ATK, DEF)):
        plain = np.nonzero(~bank.real & bank.allowed(layout.name) & (bank.sides == side))[0]
        far = min(np.nonzero(bank.real & (bank.sides == side))[0], key=lambda i: (mat[plain] @ mat[i]).max())
        icon = bans.cv2.resize(bank.images[far], (size, size), interpolation=bans.cv2.INTER_AREA)
        for col in (0, 1):
            x, y = hud.cell(row, col, layout)
            gray[y:y + size, x:x + size] = icon
    cells = bans.read_cells(gray, hud, layout=layout)
    with_real = BanObs.from_cells(0.0, 0, cells).quality(True)
    plain = BanObs.from_cells(0.0, 0, np.where(bank.real, -1.0, cells)).quality(True)
    assert with_real > 0.95 and plain < 0.85
    monkeypatch.setattr(bans, "QUALITY_MIN", (with_real + plain) / 2)
    assert bans.read_tile(0.0, 0, gray, hud) is None
    monkeypatch.setattr(bans, "QUALITY_MIN", plain - 0.05)
    obs = bans.read_tile(0.0, 0, gray, hud)                 # a nota passou: quem diz a sigla são todos
    assert obs.quality(True) == pytest.approx(with_real, abs=0.01)
