import os

import cv2
import numpy as np
import pytest

import synth
from r6rounds.banner import OcrLine
from r6rounds.layout import LayoutTracker, find_tiles
from r6rounds.scoreboard import match_map, read_scoreboard

DATA = os.path.join(os.path.dirname(__file__), "data")

# Telas da grade nos prints reais (1918x1078): 3 em cima, 2 embaixo.
EXPECTED = [(9, 179), (647, 179), (1283, 179), (327, 541), (964, 541)]


@pytest.mark.parametrize("name", ["grid_won_round1.webp", "grid_lost_round11.webp"])
@pytest.mark.parametrize("width", [1918, 1280])
def test_finds_the_five_discord_tiles(name, width):
    img = cv2.imread(os.path.join(DATA, name))
    img = cv2.resize(img, (width, int(round(img.shape[0] * width / img.shape[1]))))
    tiles = LayoutTracker().update(img)
    assert len(tiles) == 5
    scale = width / 1918
    for tile, (ex, ey) in zip(tiles, EXPECTED):
        assert abs(tile.x - ex * scale) <= 6 and abs(tile.y - ey * scale) <= 6
        assert abs(tile.w / tile.h - 16 / 9) < 0.06


def test_single_pov_video_is_one_tile():
    img = cv2.imread(os.path.join(DATA, "won_round1_pov0.jpg"))
    assert find_tiles(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)) == [(0, 0, img.shape[1], img.shape[0])]


def test_layout_change_keeps_ids_of_tiles_that_stay():
    tracker = LayoutTracker(every=1, history=1)
    canvas5 = np.zeros((720, 1280, 3), np.uint8)
    for x, y in [(8, 120), (432, 120), (856, 120), (220, 362), (644, 362)]:
        canvas5[y:y + 234, x:x + 416] = 120
    first = {t.rect[:2]: t.id for t in tracker.update(canvas5)}
    canvas4 = canvas5.copy()
    canvas4[362:596, 644:1060] = 0  # alguém saiu da call
    second = {t.rect[:2]: t.id for t in tracker.update(canvas4)}
    assert len(first) == 5 and len(second) == 4
    assert all(first[pos] == tid for pos, tid in second.items())


def _grid(rects, size=(1080, 1920)):
    canvas = np.zeros((*size, 3), np.uint8)
    for x, y, w, h in rects:
        canvas[y:y + h, x:x + w] = 120
    return canvas


def test_quick_sees_a_new_grid_in_two_frames():
    """SR 8/31 aos 771 s: a grade de 5 virou 3 telas grandes e as caixas velhas ficavam 3 s, depois uma
    "tela cheia" falsa 5 s (o brilho máximo dos últimos quadros junta as duas grades). Com ``quick`` (só o
    kill feed), a grade nova achada no próprio quadro em 2 quadros seguidos vale na hora."""
    five = [(10, 180, 626, 352), (648, 180, 626, 352), (1284, 180, 626, 352), (328, 542, 626, 352),
            (966, 542, 626, 352)]
    three = [(118, 66, 836, 468), (966, 66, 836, 468), (541, 546, 839, 469)]
    for quick, seen in ((False, 0), (True, 2)):
        tracker = LayoutTracker()
        tracker.quick = quick
        for _ in range(12):
            tracker.update(_grid(five))
        n = 0
        while n < 20 and len(tracker.update(_grid(three))) != 3:
            n += 1
        assert len(tracker.tiles) == 3 and all(max(abs(p - q) for p, q in zip(t.rect, r)) <= 4
                                               for t, r in zip(tracker.tiles, three))
        assert tracker.quick_changes == (1 if quick else 0)
        if quick:
            assert n == 1                                   # o 2º quadro da grade nova
        else:
            assert n >= 8                                   # a conta de sempre, com o brilho máximo limpo
    # uma tela que escurece (some) ou fica com um pedaço escuro não é grade nova; uma grade que aparece
    # num quadro só, também não
    tracker = LayoutTracker()
    tracker.quick = True
    for _ in range(12):
        tracker.update(_grid(five))
    part = [(110, 240, 400, 225) if i == 0 else r for i, r in enumerate(five)]     # 16:9, dentro da 1ª
    for frame in (_grid(five[1:]), _grid(part), _grid(part), _grid(three), _grid(five), _grid(five)):
        assert len(tracker.update(frame)) == 5
    assert tracker.quick_changes == 0


FIVE = [(10, 180, 626, 352), (648, 180, 626, 352), (1284, 180, 626, 352), (328, 542, 626, 352), (966, 542, 626, 352)]
FOUR = [(118, 66, 836, 468), (966, 66, 836, 468), (118, 546, 836, 470), (966, 546, 836, 470)]
WHOLE = [(0, 0, 1920, 1080)]


def _watched(shown, *, quick=True, single=False, warm=12):
    """Quantas telas o kill feed usa em cada quadro de ``shown`` (a grade de cada um), depois de ``warm`` com a de 5."""
    tracker = LayoutTracker()
    tracker.quick, tracker.single = quick, single
    for _ in range(warm):
        tracker.update(_grid(FIVE))
    return [len(tracker.update(_grid(rects))) for rects in shown], tracker


@pytest.mark.parametrize("warm", [12, 15, 18, 19])
def test_a_false_full_screen_never_replaces_the_grid_on_the_screen(warm):
    """SR 8/31 aos 838 s e SSG 8/30 aos 8284 s: na troca de grade, o brilho máximo dos últimos quadros não tem mais vãos,
    a conta dava o quadro inteiro e por 5 a 10 s o feed ficava sem leitura, com a grade à vista em cada quadro."""
    # um quadro claro de passagem (a troca de janela) e a mesma grade de volta
    seen, tracker = _watched([WHOLE] + [FIVE] * 24, warm=warm)
    assert seen[2:] == [5] * 23
    # a grade de 5 vira a de 4 e volta: as contas do meio não dão tela cheia, e a grade nova vale em 2 ou 3 quadros
    seen, _ = _watched([FOUR] * 15 + [FIVE] * 15, warm=warm)
    assert 1 not in seen and seen[3:15] == [4] * 12 and seen[18:] == [5] * 12


def test_a_real_full_screen_is_still_one_tile_and_the_grid_comes_back_in_two_frames():
    # alguém amplia a tela dele: vale a tela cheia (no próximo recálculo); fechada, a grade volta em 2 quadros
    seen, tracker = _watched([WHOLE] * 25 + [FIVE] * 9)
    assert seen[20:25] == [1] * 5 and seen[26:] == [5] * 8
    assert tracker.quick_changes == 1


def test_the_false_full_screen_rule_is_only_for_the_kill_feed_of_a_grid():
    # sem ``quick`` (a varredura do W/L e dos bans) e na live de uma tela só, fica como antes
    for kw in (dict(quick=False), dict(single=True)):
        seen, tracker = _watched([WHOLE] + [FIVE] * 24, **kw)
        assert seen.count(1) == 10 and tracker.false_full == 0
    # a tela única com uma cena cortada em caixas (2 quadros seguidos, e no quadro da conta): continua uma tela só
    tracker = LayoutTracker()
    tracker.quick = tracker.single = True
    boxes = [(100, 100, 800, 450), (1000, 100, 700, 600)]
    assert [len(tracker.update(_grid(r))) for r in [WHOLE] * 7 + [boxes] * 4 + [WHOLE] * 9] == [1] * 20


@pytest.fixture(scope="module")
def reader():
    from r6rounds.banner import BannerReader
    return BannerReader()


@pytest.mark.parametrize("name", ["scoreboard_pov0.jpg", "scoreboard_pov1.jpg"])
@pytest.mark.parametrize("size", [None, (419, 235)])  # tela da grade em 1080p e em 720p
def test_reads_real_scoreboard(reader, name, size):
    img = cv2.imread(os.path.join(DATA, name))
    if size:
        img = cv2.resize(img, size, interpolation=cv2.INTER_AREA)
    score = read_scoreboard(reader, img)
    assert (score.us, score.them) == (6, 5)
    assert score.map_name in ("Villa", None)


@pytest.mark.parametrize("name", ["won_round1_pov0.jpg", "lost_round11_pov3.jpg", "won_round1_pov2.jpg"])
def test_banner_is_not_a_scoreboard(reader, name):
    assert read_scoreboard(reader, cv2.imread(os.path.join(DATA, name))) is None


@pytest.mark.parametrize("us, them", [(0, 1), (1, 0), (4, 4), (7, 8), (10, 11), (3, 9)])
@pytest.mark.parametrize("colors", [(synth.CYAN, synth.RED), (synth.PURPLE, synth.LIME), (synth.ORANGE, synth.PURPLE)])
def test_reads_synthetic_scoreboards(reader, us, them, colors):
    sb = synth.draw_scoreboard(synth.backgrounds()[us % 5], us, them, "Clubhouse", own=colors[0], enemy=colors[1])
    for width in (416, 560):
        score = read_scoreboard(reader, cv2.resize(sb, (width, width * 9 // 16), interpolation=cv2.INTER_AREA))
        assert (score.us, score.them, score.map_name) == (us, them, "Clubhouse")


@pytest.mark.parametrize("text, name", [("VILLA", "Villa"), ("VlLLA", "Villa"), ("CLUBH0USE", "Clubhouse"),
                                        ("BOMB", None), ("Kasan.100T", None)])
def test_match_map(text, name):
    assert match_map(text) == name


def test_grid_with_chat_panel_beside_it():
    # Na live às vezes aparece o chat (ou outro painel) ao lado da grade: antes
    # a detecção desistia e usava o quadro inteiro como uma tela só.
    img = cv2.imread(os.path.join(DATA, "grid_won_round1.webp"))
    canvas = np.zeros((1080, 1920, 3), np.uint8)
    canvas[219:861, 0:1400] = cv2.resize(img[100:980, :], (1400, 642))
    canvas[:, 1440:1920] = (40, 38, 36)
    for y in range(40, 1060, 34):
        cv2.putText(canvas, "usuario: mensagem do chat", (1460, y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 200), 1)
    tiles = LayoutTracker().update(canvas)
    assert len(tiles) == 5
    assert all(t.x + t.w <= 1400 for t in tiles)


# ---------------------------------------------------------------- linha do tempo do placar (TAB)

@pytest.mark.parametrize("name, size, expected", [
    ("tab_lair_0-3.png", None, "LLL"),
    ("tab_lair_0-3.png", (419, 235), "LLL"),
    ("scoreboard_pov1.jpg", None, "WLWLWLWLWWL"),
    ("scoreboard_pov1.jpg", (419, 235), "WLWLWLWLWWL"),
    ("scoreboard_pov1.jpg", (560, 315), "WLWLWLWLWWL"),
    ("scoreboard_pov0.jpg", None, "WLWLWLWLWWL"),
    ("scoreboard_pov0.jpg", (419, 235), "WLWLWLWLWWL"),
    ("scoreboard_pov0.jpg", (560, 315), "WLWLWLWLWWL"),
])
def test_reads_real_round_timeline(reader, name, size, expected):
    # Cada round jogado é uma célula na cor do vencedor: em cima = nós, embaixo = eles.
    # Villa: gabarito do analista até o round 11. Lair (TAB): 0 a 3.
    img = cv2.imread(os.path.join(DATA, name))
    if size:
        img = cv2.resize(img, size, interpolation=cv2.INTER_AREA)
    score = read_scoreboard(reader, img)
    assert "".join(score.timeline) == expected


# ---------------------------------------------------------------- TAB aberto na fase de bans

def test_tab_aberto_na_fase_de_bans(reader):
    """M80 10/12, Fortress, live de uma tela só (960x539; o recorte vai da barra de cima ao fim
    do placar): TAB aberto no "BAN A DEFENDER" do round 7. A barra de cima da fase de bans também
    diz "YOUR TEAM 3 | 3 ENEMY TEAM", e o OCR lê os dois "YOUR TEAM" com a mesma nota: ficava o
    primeiro, que não é o do placar, e a tela saía sem leitura."""
    crop = cv2.imread(os.path.join(DATA, "m80_10_12_tab_na_fase_de_bans_3-3.jpg"))
    screen = np.zeros((539, 960, 3), np.uint8)
    screen[78:78 + crop.shape[0], 55:55 + crop.shape[1]] = crop      # de volta no lugar dele na tela
    score = read_scoreboard(reader, screen)
    assert (score.us, score.them, score.map_name) == (3, 3, "Fortress")
    assert (score.cause_results, score.causes, score.side) == ("LLLWWW", "OKKKKK", "DEF")


class _Lines:
    """Leitor de mentira: devolve como linhas do OCR as (texto, x0, y0, x1, y1) dadas."""

    def __init__(self, *lines):
        self.lines = [OcrLine(np.float32([[x0, y0], [x1, y0], [x1, y1], [x0, y1]]), text, 0.9)
                      for text, x0, y0, x1, y1 in lines]

    def ocr(self, image):
        return self.lines

    def recognize(self, image):
        return "", 0.0


def test_dois_your_team_na_tela_vale_o_que_esta_em_cima_do_enemy_team():
    screen = np.zeros((480, 854, 3), np.uint8)
    bar = ("YOUR TEAM", 241, 33, 306, 46)                     # barra de cima da fase de bans: sem número embaixo
    theirs = [("ENEMY TEAM", 94, 250, 180, 264), ("4", 150, 270, 175, 298)]
    score = read_scoreboard(_Lines(bar, ("YOUR TEAM", 97, 157, 181, 174), ("3", 150, 180, 175, 210), *theirs), screen)
    assert (score.us, score.them) == (3, 4)
    # um "YOUR TEAM" com número, mas fora da coluna do "ENEMY TEAM", não é o do placar
    assert read_scoreboard(_Lines(bar, ("YOUR TEAM", 300, 157, 384, 174), ("3", 353, 180, 378, 210), *theirs),
                           screen) is None
    # por esse caminho o 0-0 (fase de bans do round 1) continua sem leitura
    zeros = [("YOUR TEAM", 97, 157, 181, 174), ("0", 150, 180, 175, 210),
             ("ENEMY TEAM", 94, 250, 180, 264), ("0", 150, 270, 175, 298)]
    assert read_scoreboard(_Lines(bar, *zeros), screen) is None
    assert read_scoreboard(_Lines(*zeros), screen).rounds_played == 0      # sem a barra de cima, lido como sempre


def test_par_alternativo_nao_cruza_rotulos():
    """Pelo caminho novo cada rótulo só forma par com o vizinho dele: um "YOUR TEAM" solto mais acima
    (vídeo assistido, outro placar na mesma imagem) ou a frase da fase de bans, que o OCR às vezes dá
    como rótulo, não emprestam um número ao "ENEMY TEAM" do placar. Sem leitura, como sempre foi."""
    screen = np.zeros((480, 854, 3), np.uint8)
    bar = ("YOUR TEAM", 241, 33, 306, 46)
    ours, theirs = ("YOUR TEAM", 97, 157, 181, 174), [("ENEMY TEAM", 94, 250, 180, 264), ("4", 150, 270, 175, 298)]
    # o número do nosso lado não foi lido; mais acima, na mesma coluna, um rótulo solto com um 7 embaixo
    loose = [("YOUR TEAM", 100, 33, 176, 46), ("7", 150, 50, 172, 76)]
    assert read_scoreboard(_Lines(ours, *theirs, *loose), screen) is None
    # o mesmo com o rótulo do placar nem achado pelo OCR: o solto fica longe demais do "ENEMY TEAM"
    assert read_scoreboard(_Lines(bar, *loose, *theirs), screen) is None
    # fase de bans do round 1 (0-0) com a frase lida como rótulo e um número perto dela
    phrase = [("Selected Operator can't be used until role swap", 20, 100, 250, 112), ("5", 150, 116, 170, 140)]
    zeros = [ours, ("0", 150, 180, 175, 210), ("ENEMY TEAM", 94, 250, 180, 264), ("0", 150, 270, 175, 298)]
    assert read_scoreboard(_Lines(bar, *phrase, *zeros), screen) is None
    # dois placares na mesma imagem, cada um com um número sem ler: não junta o de cima com o de baixo
    below = [("YOUR TEAM", 97, 317, 181, 334), ("ENEMY TEAM", 94, 380, 180, 394), ("6", 150, 400, 175, 426)]
    above = [ours, ("3", 150, 180, 175, 210), ("ENEMY TEAM", 94, 220, 180, 234)]
    assert read_scoreboard(_Lines(*above, *below), screen) is None


def test_par_alternativo_nao_leva_a_linha_do_tempo():
    """Com o TAB por cima da fase de bans a linha do tempo antiga sai errada na maior parte das telas
    (fundo claro: células a mais, célula na fileira errada) e só a contagem de W e L a seguraria. É ela
    que passa por cima do banner na montagem dos rounds, então a leitura nova não a leva; a de sempre, sim."""
    screen = np.zeros((480, 854, 3), np.uint8)
    screen[132:144, 220:242] = (200, 120, 40)                 # célula do round 1, fileira de cima (nós)
    screen[150:162, 250:272] = (40, 120, 230)                 # célula do round 2, fileira de baixo (eles)
    board = [("FORTRESS", 60, 100, 150, 114), ("YOUR TEAM", 97, 157, 181, 174), ("1", 150, 180, 175, 210),
             ("ENEMY TEAM", 94, 250, 180, 264), ("1", 150, 270, 175, 298)]
    score = read_scoreboard(_Lines(*board), screen)
    assert (score.us, score.them, score.map_name, score.timeline) == (1, 1, "Fortress", ["W", "L"])
    score = read_scoreboard(_Lines(("YOUR TEAM", 241, 33, 306, 46), *board), screen)
    assert (score.us, score.them, score.map_name, score.timeline) == (1, 1, "Fortress", None)


def test_molde_da_causa_estragado_nao_derruba_a_leitura_do_placar(reader, tmp_path, monkeypatch):
    """A causa do round é informação a mais: com o arquivo dos moldes cortado (instalação ou
    atualização interrompida), o placar continua sendo lido e só a causa fica de fora."""
    from r6rounds import scoreboard
    broken = tmp_path / "placar_causa.npz"
    data = scoreboard._CAUSE_FILE.read_bytes()
    broken.write_bytes(data[: len(data) // 2])
    monkeypatch.setattr(scoreboard, "_CAUSE_FILE", broken)
    monkeypatch.setattr(scoreboard, "_templates", None)
    score = read_scoreboard(reader, cv2.imread(os.path.join(DATA, "scoreboard_pov1.jpg")))
    assert (score.us, score.them, "".join(score.timeline)) == (6, 5, "WLWLWLWLWWL")
    assert score.causes is None and score.side is None


def test_molde_da_causa_estragado_no_meio_nao_derruba_a_leitura_do_placar(reader, tmp_path, monkeypatch):
    """O arquivo dos moldes com o tamanho certo e um pedaço do meio estragado (disco ou cópia com
    defeito): o zip abre, mas o molde não descomprime (``zlib.error``). Também só a causa fica de fora."""
    from r6rounds import scoreboard
    broken = tmp_path / "placar_causa.npz"
    data = bytearray(scoreboard._CAUSE_FILE.read_bytes())
    data[60:124] = b"\xff" * 64
    broken.write_bytes(bytes(data))
    monkeypatch.setattr(scoreboard, "_CAUSE_FILE", broken)
    monkeypatch.setattr(scoreboard, "_templates", None)
    with pytest.raises(OSError):
        scoreboard.cause_templates()
    score = read_scoreboard(reader, cv2.imread(os.path.join(DATA, "scoreboard_pov1.jpg")))
    assert (score.us, score.them, "".join(score.timeline)) == (6, 5, "WLWLWLWLWWL")
    assert score.causes is None and score.side is None
