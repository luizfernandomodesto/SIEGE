"""Tela de revelação dos bans ("THERMITE ⊘ NO BAN"): leitura e peso na decisão.

- ``revelacao_round10_clubhouse.png``: a tela que o analista mandou (610x336, uma
  tela da grade): round 10 do Clubhouse, nós banimos THERMITE e eles não baniram.
- ``sr_8_31_pronto_cinco_nomes.jpg``: a tela de "pronto" depois da escolha de
  operador (SR 8/31), com os 5 operadores do time na mesma altura dos nomes.
- ``m80_6_30_pronto_um_nome_de_cada_lado.jpg``: a mesma tela no M80 6/30, só com
  GRIM e RAM em branco (um de cada lado do centro, os dois atacantes).
"""

from __future__ import annotations

from pathlib import Path

import cv2
import pytest

from r6rounds import bans, reveal
from r6rounds.bans import ATK, CELLS, DEF, UNKNOWN, BanObs
from r6rounds.reveal import NO_BAN, Reveal
from r6rounds.rounds import MatchMap, RoundEvent

DATA = Path(__file__).parent / "data"
REVEAL_R10 = DATA / "revelacao_round10_clubhouse.png"
READY_FIVE = DATA / "sr_8_31_pronto_cinco_nomes.jpg"
READY_TWO = DATA / "m80_6_30_pronto_um_nome_de_cada_lado.jpg"
REVEAL_IQ = DATA / "wc_7_29_revelacao_iq.jpg"     # IQ | MAESTRO, round 10 do Bank (624x348)


@pytest.fixture(scope="module")
def reader():
    from r6rounds.banner import BannerReader
    return BannerReader()


def _tile(path: Path, width: int | None = None, quality: int = 90):
    img = cv2.imread(str(path))
    if width:
        img = cv2.resize(img, (width, round(width * img.shape[0] / img.shape[1])), interpolation=cv2.INTER_AREA)
    return cv2.imdecode(cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])[1], cv2.IMREAD_COLOR)


# ---------------------------------------------------------------- leitura

@pytest.mark.parametrize("width", [610, 416, 320])
@pytest.mark.parametrize("quality", [90, 40])
def test_reads_the_reveal_screen_at_grid_tile_sizes(reader, width, quality):
    """1080p (~620 px por tela), 720p (~416) e telas menores; vídeo bem comprimido."""
    found, candidate = reveal.read_reveal(reader, _tile(REVEAL_R10, width, quality), t=12.0, tile=3)
    assert candidate
    assert (found.ours, found.ours_side, found.theirs, found.theirs_side) == ("THE", ATK, NO_BAN, None)
    assert (found.t, found.tile) == (12.0, 3)


def test_reads_iq_although_the_ocr_sees_a_number(reader):
    """WC 7/29: o OCR lê o IQ (2 letras) como "10" ou "1Q" quase sempre; saía 1 leitura
    por revelação em vez de ~15 (não contava) e os ícones davam BLI. Na foto da análise,
    em 9 larguras de 624 a 320 px e 2 qualidades, tem que sair IQ na maioria."""
    assert reveal.match_name("10") == reveal.match_name("1Q") == reveal.match_name("IQ") == ("IQ", ATK)
    assert reveal.match_name("TH0RN") == ("THO", DEF) and reveal.match_name("Q") is None
    img = cv2.imread(str(REVEAL_IQ))
    found = []
    for width in (624, 600, 560, 520, 480, 440, 400, 360, 320):
        for quality in (90, 60):
            got, candidate = reveal.read_reveal(reader, _tile(REVEAL_IQ, width, quality))
            assert candidate
            found.append(got is not None and (got.ours, got.theirs) == ("IQ", "MAE"))
    assert sum(found) >= 0.7 * len(found)
    assert img.shape[:2] == (348, 624)


@pytest.mark.parametrize("path", [READY_FIVE, READY_TWO])
def test_ready_screen_with_operator_names_is_not_a_reveal(reader, path):
    """Nomes de operador na mesma altura, mas do próprio time: 5 numa fileira (não
    passa no filtro) ou um de cada lado, os dois do mesmo lado do jogo (lidos, recusados)."""
    found, _ = reveal.read_reveal(reader, _tile(path))
    assert found is None
    assert reveal.name_boxes(_tile(READY_FIVE)) is None


def test_operator_names_become_the_answer_key_codes():
    codes = {ATK: {"THE", "SNA"}, DEF: {"NOO", "JAG"}}
    assert reveal.match_name("THERMITE") == ("THE", ATK)
    assert reveal.match_name("THERMlTE") == ("THE", ATK)           # OCR troca I por l
    assert reveal.match_name("NO BAN") == reveal.match_name("NOBAN") == (NO_BAN, None)
    assert reveal.match_name("Jäger") == ("JAG", DEF)
    assert reveal.match_name("TUBARÃO") == ("TUB", DEF)
    assert reveal.match_name("NØKK") == ("NOK", ATK)
    assert reveal.match_name("SOLID SNAKE") == ("SNA", ATK)
    assert reveal.match_name("SENS") == ("SEN", ATK) and reveal.match_name("SENTRY") == ("SEN", DEF)
    assert reveal.match_name("NOOR", codes) == ("NOO", DEF)          # operador novo: pela sigla do ícone
    assert reveal.match_name("CAIT") is None and reveal.match_name("") is None


def test_watch_reads_once_per_second_per_tile_and_keeps_photos(reader):
    img = _tile(REVEAL_R10, 416)
    watch = reveal.RevealWatch(reader)
    for t in (100.0, 100.5, 101.0, 101.5, 102.0):
        watch.look(t, 0, img)
        watch.look(t, 1, img)
    assert [(r.t, r.tile) for r in watch.reveals] == [(100.0, 0), (100.0, 1), (101.0, 0), (101.0, 1),
                                                      (102.0, 0), (102.0, 1)]
    assert [(t, kind) for t, kind, _ in watch.photos] == [(100.0, "lida")]


# ---------------------------------------------------------------- decisão

def _ev(round_no: int, t: float) -> RoundEvent:
    return RoundEvent(t, t + 4, round_no, "W", "texto", 1.0)


def _map(number: int = 1, t0: float = 0.0) -> MatchMap:
    """12 rounds, um banner a cada 200 s."""
    return MatchMap(number, [_ev(n, t0 + 200.0 * n) for n in range(1, 13)])


def _obs(t: float, top_atk: bool, top: list[str], bottom: list[str]) -> BanObs:
    """Uma leitura do HUD com a fileira de cima ``top`` (do lado ``top_atk``) e a de baixo ``bottom``."""
    picks = {ATK: [], DEF: []}
    for row, col in CELLS:
        side = ATK if (row == 0) == top_atk else DEF
        name = (top if row == 0 else bottom)[col]
        picks[side].append([(name, 0.8)])
        picks[ATK if side == DEF else DEF].append([("XXX", 0.5)])
    return BanObs(t, 0, picks)


def _second_half_obs(match: MatchMap, n: int, top: list[str], bottom: list[str]) -> list[BanObs]:
    """``n`` leituras na escolha de operador do round 11 (2º tempo, com os 3 bans), nós defendendo."""
    lo = match.rounds[9].t_start + bans.WINDOW_FROM_S
    return [_obs(lo + 0.25 * i, True, top, bottom) for i in range(n)]


def _reveals(t: float, ours: str, ours_side, theirs: str, theirs_side, n: int = 3) -> list[Reveal]:
    return [Reveal(t + i, i % 5, ours, ours_side, theirs, theirs_side) for i in range(n)]


def test_reveal_phase_comes_from_the_banner_before_it():
    match = _map()
    assert bans.reveal_phase(match, 200.0 * 3 + 20) == 4
    assert bans.reveal_phase(match, 200.0 * 6 + 20) == 7
    assert bans.reveal_phase(match, 200.0 * 9 + 20) == 10
    assert bans.reveal_phase(match, 200.0 - 300) == 1            # antes do banner do round 1
    assert bans.reveal_phase(match, 200.0 * 4 + 20) is None      # round 5: não tem ban
    # depois dos 150 s, só vale perto do fim do round da fase (pausa antes dele)
    assert bans.reveal_phase(match, 200.0 * 3 + 160) == 4
    paused = MatchMap(1, [_ev(n, 200.0 * n + (400.0 if n >= 4 else 0.0)) for n in range(1, 13)])
    assert bans.reveal_phase(paused, 200.0 * 3 + 160) is None    # longe demais dos dois banners
    assert bans.reveal_phase(paused, 200.0 * 4 + 400 - 300) == 4
    assert bans.reveal_phase(match, 200.0 - 300, not_before=-50.0) is None   # é do mapa anterior
    missing = MatchMap(1, [ev for ev in _map().rounds if ev.round_no != 4])
    assert bans.reveal_phase(missing, 200.0 * 3 + 20) == 4      # banner do round 4 não lido


def test_reveal_outweighs_many_hud_reads():
    """O ícone do 3º ban (round 10) leu GLA 12 vezes; a tela de revelação, THERMITE em 3."""
    match = _map()
    hud = _second_half_obs(match, 12, ["SNA", "DEI", "GLA"], ["AZA", "MIR", "SMO"])
    without = bans.decide(match, hud)
    assert without.values[6:] == ["SNA", "DEI", "GLA", "AZA", "MIR", "SMO"]
    reveals = _reveals(200.0 * 9 + 20, "THE", ATK, NO_BAN, None)
    result = bans.decide(match, hud, reveals)
    assert result.values[6:] == ["SNA", "DEI", "THE", "AZA", "MIR", NO_BAN]
    assert result.votes[8] == 3 and result.votes[11] == 3
    assert "Nosso ATK 3: THE pela tela de revelação (os ícones davam GLA)" in result.notes
    assert "Deles DEF 3: - pela tela de revelação (os ícones davam SMO)" in result.notes


def test_revealed_name_wins_against_any_number_of_hud_reads():
    """TL 11/1, Kafe (0.14.8): o 3º ban deles foi revelado PULSE 11 vezes, e os ícones
    leram ROOK 146 vezes (o PULSE nunca); com 10 leituras do HUD por leitura da
    revelação, o ROOK ganhava. O nome revelado ganha, por mais ícones que haja contra."""
    match = _map()
    hud = _second_half_obs(match, 400, ["SNA", "DEI", "GLA"], ["AZA", "MIR", "ROO"])
    result = bans.decide(match, hud, _reveals(200.0 * 9 + 20, "THE", ATK, "PUL", DEF, n=2))
    assert result.values[6:] == ["SNA", "DEI", "THE", "AZA", "MIR", "PUL"]
    assert "Deles DEF 3: PUL pela tela de revelação (os ícones davam ROO)" in result.notes


def test_a_single_reveal_read_does_not_count():
    match = _map()
    hud = _second_half_obs(match, 12, ["SNA", "DEI", "GLA"], ["AZA", "MIR", "SMO"])
    result = bans.decide(match, hud, _reveals(200.0 * 9 + 20, "THE", ATK, NO_BAN, None, n=1))
    assert result.values[6:] == ["SNA", "DEI", "GLA", "AZA", "MIR", "SMO"]


def test_reveal_alone_gives_the_sides_and_its_bans():
    """Sem nenhuma leitura do HUD: a revelação do round 4 diz quem bane o quê no 1º tempo."""
    match = _map()
    result = bans.decide(match, [], _reveals(200.0 * 3 + 20, "MIR", DEF, "THE", ATK))
    assert result.we_defended_first is False                    # banimos um defensor: atacamos no 1º tempo
    assert result.values[:6] == [UNKNOWN, UNKNOWN, "MIR", UNKNOWN, UNKNOWN, "THE"]
    assert result.by_side()["nosso_def"] == [UNKNOWN, UNKNOWN, "MIR"]
    assert result.by_side()["nosso_atk"] == [UNKNOWN] * 3      # o 2º tempo não foi visto


def test_reveal_of_the_wrong_side_for_the_row_is_ignored():
    """Um nome que não é do lado que a fileira bane naquele tempo não entra na vaga
    (aqui os ícones decidem os lados: muitas leituras contra uma revelação com 2)."""
    match = _map()
    hud = _second_half_obs(match, 100, ["SNA", "DEI", "GLA"], ["AZA", "MIR", "SMO"])
    result = bans.decide(match, hud, _reveals(200.0 * 9 + 20, "MIR", DEF, "THE", ATK, n=2))
    assert result.values[6:] == ["SNA", "DEI", "GLA", "AZA", "MIR", "SMO"]


def test_two_ban_phase_keeps_the_hud_order_or_the_reveal_order():
    """Round 7 (2 bans de cada time): os dois nomes revelados entram nas 2 primeiras vagas;
    a ordem é a dos ícones quando eles mostram, senão a das revelações.

    Menos quando os ícones mostram os mesmos 2 operadores trocados: aí vale a ordem da revelação. Este teste
    cobrava a dos ícones (THE, ACE e KAI, MIR); a resposta esperada mudou pela resposta do analista em 23/12 sobre
    o 5F 8/26, Kafe ("o certo é grim primeiro e depois snake"): a revelação é o ban sendo feito, e o HUD com os
    mesmos operadores em outra ordem é de uma sala refeita, apareça ela no vídeo ou não. Com outro operador nos
    ícones (a última parte) fica como era."""
    match = _map()
    t = 200.0 * 6 + 20
    reveals = _reveals(t, "ACE", ATK, "MIR", DEF) + _reveals(t + 10, "THE", ATK, "KAI", DEF)
    alone = bans.decide(match, [], reveals)
    assert alone.values[6:8] == ["ACE", "THE"] and alone.values[9:11] == ["MIR", "KAI"]
    hud = _second_half_obs(match, 20, ["THE", "ACE", "GLA"], ["KAI", "MIR", "SMO"])
    both = bans.decide(match, hud, reveals)
    assert both.values[6:] == ["ACE", "THE", "GLA", "MIR", "KAI", "SMO"]
    wrong = _second_half_obs(match, 20, ["THE", "ZOF", "GLA"], ["KAI", "LES", "SMO"])
    fixed = bans.decide(match, wrong, reveals)
    assert fixed.values[6:] == ["THE", "ACE", "GLA", "KAI", "MIR", "SMO"]


def test_the_hud_with_the_same_two_bans_swapped_keeps_the_reveal_order():
    """Sem sala recriada à vista, a ordem dos 2 bans do round 7 é a da revelação quando o HUD mostra os mesmos 2
    operadores trocados (resposta do analista em 23/12), e o aviso diz o que foi visto. Um time de cada vez: aqui
    só os nossos estão trocados."""
    match = _map()
    t = 200.0 * 6 + 20
    reveals = _reveals(t, "ACE", ATK, "MIR", DEF) + _reveals(t + 10, "THE", ATK, "KAI", DEF)
    hud = _second_half_obs(match, 20, ["THE", "ACE", "GLA"], ["MIR", "KAI", "SMO"])
    result = bans.decide(match, hud, reveals)
    assert result.values[6:] == ["ACE", "THE", "GLA", "MIR", "KAI", "SMO"]
    assert result.notes == ["Nosso ATK: os ícones mostram os mesmos bans da tela de revelação em outra ordem (THE ACE "
                            "GLA), e não se viu a sala ser recriada neste tempo; vale a ordem da revelação"]
    assert result.votes[6:9] == [23, 23, 20]                # as leituras vão junto com o nome
    # poucas leituras do HUD ao contrário também não trocam a ordem da revelação (antes, uma já trocava)
    assert bans.decide(match, hud[:1], reveals).values[6:8] == ["ACE", "THE"]
    # com a sala recriada à vista (lobby antes do round 10) a ordem é a mesma, pela regra dela e com o aviso dela
    match.lobbies = [200.0 * 9 + 60]
    seen = bans.decide(match, hud, reveals)
    assert seen.values == result.values
    assert seen.notes == ["Nosso ATK: a sala foi recriada com os mesmos bans em outra ordem (THE ACE GLA); vale a da "
                          "sala inicial"]


def test_the_hud_order_stays_when_the_reveal_does_not_give_the_order_or_the_operators_differ():
    """Os casos do contrário, que ficam como eram: operador diferente no HUD (não dá para saber se é ícone mal lido ou
    sala refeita com outro ban), um nome só na revelação (a vaga de um nome sozinho não se sabe: nas lives de treino
    ele é o 2º ban em 44 fileiras e o 1º em 12), poucas leituras de um dos nomes, a tela de um dos nomes parada
    (``stuck_reveals``: não conta), ou os dois nomes na tela ao mesmo tempo (a revelação não diz qual veio antes)."""
    match = _map()
    t = 200.0 * 6 + 20
    first, second = _reveals(t, "ACE", ATK, "MIR", DEF), _reveals(t + 10, "THE", ATK, "KAI", DEF)
    hud = _second_half_obs(match, 20, ["THE", "ACE", "GLA"], ["KAI", "MIR", "SMO"])
    swapped = ["THE", "ACE", "GLA", "KAI", "MIR", "SMO"]
    assert bans.decide(match, hud, first + second).values[6:] == ["ACE", "THE", "GLA", "MIR", "KAI", "SMO"]
    for other in (["THE", "ZOF", "GLA"], ["ZOF", "ACE", "GLA"]):            # um dos 2 ícones é outro operador
        mixed = _second_half_obs(match, 20, other, ["KAI", "LES", "SMO"])
        result = bans.decide(match, mixed, first + second)
        assert result.values[6:] == swapped and not any("vale a ordem da revelação" in n for n in result.notes)
    for shown in (first, second, first + second[:1], first[:1] + second, []):    # um nome só, ou lido uma vez só
        result = bans.decide(match, hud, shown)
        assert result.values[6:] == swapped and result.notes == []
    parked = [Reveal(t + 10 + 3.0 * k, 2, "THE", ATK, "KAI", DEF) for k in range(9)]    # 24 s na mesma tela
    assert bans.stuck_reveals(first + parked) == {("THE", "KAI")}
    result = bans.decide(match, hud, first + parked)
    assert result.values[6:] == swapped and result.notes == []
    # a revelação de antes do fim do mapa anterior (``not_before``) é de outro mapa: não dá a ordem
    result = bans.decide(match, hud, first + second, not_before=t + 60.0)
    assert result.values[6:] == swapped and result.notes == []
    together = first + _reveals(t + 1, "THE", ATK, "KAI", DEF)             # o 2º entra antes de o 1º sair
    result = bans.decide(match, hud, together)
    assert result.values[6:] == swapped and result.notes == []
    phases = bans._counted_phases(match, together, -1e18)
    assert bans._reveal_order(phases[7], 0, 7, ATK) is None
    phases = bans._counted_phases(match, first + second, -1e18)
    assert bans._reveal_order(phases[7], 0, 7, ATK) == ["ACE", "THE"]
    assert bans._reveal_order(phases[7], 1, 7, DEF) == ["MIR", "KAI"]
    assert bans._reveal_order(phases[7], 0, 7, DEF) is None                 # nomes do outro lado
    assert bans._reveal_order(first, 0, 7, ATK) is None


def test_a_reveal_that_does_not_count_does_not_give_the_order():
    """A proteção da partida recriada continua valendo: no mapa que começou num remake, a revelação de antes do 1º
    banner pode ser da sala de antes e não conta (``_reveal_counts``). Ela também não diz a ordem: fica a dos
    ícones. Sem o remake, a mesma revelação manda."""
    t = 200.0 * 4 + bans.WINDOW_FROM_S                      # escolha de operador do round 5
    hud = [_obs(t + 0.25 * i, True, ["THE", "ACE", "GLA"], ["KAI", "MIR", "SMO"]) for i in range(20)]
    reveals = _reveals(60.0, "ACE", ATK, "MIR", DEF) + _reveals(70.0, "THE", ATK, "KAI", DEF)
    result = bans.decide(_map(), hud, reveals)
    assert result.values[:6] == ["ACE", "THE", "GLA", "MIR", "KAI", "SMO"] and len(result.notes) == 2
    remade = _map()
    remade.rounds[0].notes.append("REMAKE: a partida foi recriada com o placar aqui")
    assert bans._new_games(remade) == [] and not bans._counted_phases(remade, reveals, -1e18)[1]
    result = bans.decide(remade, hud, reveals)
    assert result.values[:6] == ["THE", "ACE", "GLA", "KAI", "MIR", "SMO"] and result.notes == []


def test_reveals_are_split_between_maps_and_saved_with_the_readings():
    first, second = _map(1, 0.0), _map(2, 3000.0)
    reveals = _reveals(3000.0 + 200.0 * 3 + 20, "THE", ATK, "MIR", DEF)
    bans.decide_all([first, second], [], reveals)
    assert not first.bans.found
    assert second.bans.values[2] == "THE" and second.bans.values[5] == "MIR"
    # o mesmo que vai para o leituras.json.gz (e volta ao refazer a conta)
    assert [Reveal.from_dict(r.to_dict()) for r in reveals] == reveals


def test_reveal_photos_and_log_go_to_the_map(reader):
    match = _map()
    img = _tile(REVEAL_R10, 416)
    reveals = _reveals(200.0 * 9 + 20, "THE", ATK, NO_BAN, None)
    bans.attach_reveal_photos([match], reveals, [(200.0 * 9 + 20, "lida", img), (50.0, "nao_lida", img)])
    assert [name for name, _ in match.ban_shots] == ["revelacao_mapa1_round10_01820s.jpg",
                                                     "revelacao_nao_lida_00050s.jpg"]
    [line] = match.ban_log
    assert line.startswith("Mapa 1, tela de revelação do round 10 (30:20): nosso THE (3x); deles - (3x)")


# ---------------------------------------------------------------- varredura

def test_scan_finds_the_reveal_screen_without_reading_any_frame_more(tmp_path, reader):
    """A procura vai junto com a varredura principal (os mesmos quadros)."""
    from r6rounds.analyze import Options, ScanStats, scan
    from r6rounds.video import VideoSource

    img = cv2.resize(cv2.imread(str(REVEAL_R10)), (1280, 704))
    path = tmp_path / "revelacao.mp4"
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 2.0, (1280, 704))
    for _ in range(8):
        out.write(img)
    out.release()
    stats = ScanStats()
    scan(VideoSource(path=path, title="revelação"), reader, Options(rescan=False, lobby=False, decode="full"),
         log=lambda *_: None, stats=stats)
    assert len(stats.reveals) >= 2
    assert {(r.ours, r.theirs) for r in stats.reveals} == {("THE", NO_BAN)}
    off = ScanStats()
    scan(VideoSource(path=path, title="revelação"), reader,
         Options(rescan=False, lobby=False, decode="full", bans=False), log=lambda *_: None, stats=off)
    assert off.reveals == [] and off.reveal_ocr == 0


# ---------------------------------------------------------------- lives reais

# Leituras gravadas pela 0.14.8 e 0.14.10 (``tests/data/bans_reais``): os 12 bans de cada mapa,
# na ordem da planilha (Nosso DEF, Deles ATK, Nosso ATK, Deles DEF), iguais à planilha
# de gabarito dos bans do analista. Agosto: 72 de 72. As telas de revelação foram
# achadas nos rounds 1, 4, 7 e 10 (uma tela por ban, uma depois da outra nos rounds 1 e 7).
# Novembro: 8 lives certas; no TL 11/1 (Kafe) a 0.14.8 deu ROO no lugar do PUL revelado
# (146 leituras erradas dos ícones contra 11 da revelação): desde a 0.14.10 o revelado
# ganha sempre. Liquid 11/3: o CAP do Lair (round 1 sem revelação) só saiu analisando o
# vídeo de novo com a 0.14.10 (molde novo do HUD: 29 de 29 leituras; antes, GRIM).
# Setembro (0.14.10): no CAG 9/28 (Villa) a revelação do round 4 veio 2:39 depois do
# round 3 (pausa) e ficava de fora: o 3º ban nosso saía JAG pelos ícones (era CAS).
# O OL 9/29 tem teste próprio (o THA do Villa só sai analisando de novo).
# Dezembro (0.14.11): DZ 12/10 conferida pelo analista (bans e W/L perfeitos).
# Julho (0.14.12, gabarito dos bans): CAG 7/5 (Border) e WC 7/1 (Fortress) tinham uma
# tela parada numa revelação (ver test_a_stuck_reveal_screen_does_not_count); WC 7/30
# (Kafe) foi recriado na 2ª metade (ver test_remake_without_the_new_game_ban_phase...).
# No WC 7/30 (Border) o gabarito anota MIR no 3º ban de defesa nosso, mas a revelação do
# round 4 mostra WAMAI | NOMAD (foto revelacao_mapa2_round04_04588s.jpg da análise).
# M80 6/15 (Fortress): deles, BAN e KAI na sala inicial e KAI e BAN na nova. O gabarito tem a da nova; desde a
# 0.17.53 sai a inicial, por decisão do analista (23/12): os mesmos operadores em outra ordem, vale a inicial.
REAL_BANS = {
    "dz_12_10": [  # Border, Fortress, Kafe
        "WAM AZA CLA SNA GRIM LIO YIN GLA GRIM THO AZA ELA",
        "WAM AZA NOO GRIM GLA ZOF SNA GRIM YIN MIR KAI CLA",
        "WAM MIR KAI YIN GRIM ACE YIN SNA GLA PUL THO SOL",
    ],
    "cag_9_28": [  # Chalet, Villa
        "WAM AZA KAI YIN GRIM MON SNA MON GLA WAM MIR CLA",
        "WAM AZA CAS GLA DEI MON SNA ACE MON AZA SMO MIR",
    ],
    "hkm_9_30": [  # Kafe, Border
        "WAM PUL KAI YIN MON SNA SNA GRIM MON WAM AZA MIR",
        "WAM AZA MIR YIN GLA ACE SNA ZOF DEI AZA MIR ELA",
    ],
    "ssg_9_30": [  # Lair, Fortress, Chalet
        "BAN MIR KAI SNA YIN GLA SNA GLA MAV MIR AZA CLA",
        "BAN KAI WAM SNA YIN GRIM SNA GLA MAV WAM AZA GOY",
        "WAM AZA CLA SNA YIN GLA SNA GLA MON WAM AZA MIR",
    ],
    "fearx_11_3": [  # Border, Chalet, Clubhouse
        "WAM AZA NOO GRIM YIN SNA YIN GRIM GLA WAM SMO AZA",
        "WAM AZA KAI SNA DEI GRIM SNA GRIM YIN AZA WAM THO",
        "BAN MIR AZA ACE THE GRIM ACE THE GRIM KAI BAN WAM",
    ],
    "cag_11_4": [  # Bank, Villa
        "WAM TUB AZA GLA MON GRIM ACE HIB GRIM WAM KAI AZA",
        "WAM AZA MIR SNA DEI CAP SNA ACE YIN WAM AZA MIR",
    ],
    "faze_11_4": [  # Lair, Fortress, Bank
        "WAM TAC SMO GRIM MON GLA SNA GRIM YIN MIR AZA WAM",
        "WAM AZA MIR SNA YIN MON SNA YIN - KAI BAN MIR",
        "WAM TUB MIR ACE HIB YIN ACE GLA HIB KAI MIR AZA",
    ],
    "los_11_2": [  # Villa, Chalet
        "WAM AZA MIR SNA ACE HIB SNA ACE DEI KAI AZA PUL",
        "WAM AZA CLA DEI GRIM SNA SNA GRIM YIN WAM AZA KAI",
    ],
    "vp_11_2": [  # Kafe, Bank, Border
        "WAM KAI AZA GRIM YIN DEI SNA GRIM YIN AZA WAM MIR",
        "WAM TUB AZA ACE HIB GLA ACE GLA HIB MIR ECH AZA",
        "WAM AZA NOO GLA GRIM BLI YIN SNA NOM AZA WAM KAI",
    ],
    "los_11_1": [  # Fortress, Nighthaven Labs
        "AZA WAM NOO MON SNA GRIM SNA YIN GLA AZA SMO MIR",
        "BAN MIR KAI MON GRIM THE ACE GRIM THE KAI MIR BAN",
    ],
    "tl_11_1": [  # Clubhouse, Chalet, Kafe
        "BAN MIR MUT ACE THE GRIM ACE THE MAV KAI MIR AZA",
        "WAM AZA CLA GLA DEI ACE SNA GRIM ACE WAM KAI AZA",
        "WAM AZA KAI SNA MON GRIM SNA GRIM YIN WAM KAI PUL",
    ],
    "tl_11_3": [  # Lair, Villa (leituras da 0.14.10)
        "BAN KAI MIR GLA CAP YIN SNA GLA GRIM KAI BAN MIR",
        "WAM AZA MIR ACE THA SNA SNA ACE HIB WAM AZA PUL",
    ],
    "falcons_11_5": [  # Clubhouse, Bank, Fortress
        "BAN MIR KAI ACE THE GRIM ACE THE GRIM KAI MIR AZA",
        "WAM AZA MIR GLA GRIM TWI ACE HIB SNA WAM MIR KAI",
        "WAM AZA MIR SNA GLA GRIM SNA YIN GLA KAI MIR BAN",
    ],
    "sr_8_31": [  # Bank, Lair, Fortress
        "KAI WAM THO ACE HIB YIN GLA HIB ACE KAI WAM SMO",
        "WAM TAC AZA MON BB GLA SNA DEI DOK AZA MIR SMO",
        "WAM SMO AZA SNA GLA ACE SNA DEI YIN AZA SMO WAM",
    ],
    "ssg_8_30": [  # Villa (remake na 2ª metade), Border (remake no round 12), Chalet
        "WAM AZA MIR SNA HIB ACE HIB ACE SNA AZA WAM MIR",
        "WAM SMO MIR SNA YIN GRIM SNA DEI TWI WAM AZA ELA",
        "WAM AZA ELA BLI BB MON SNA DEI GLA AZA WAM MIR",
    ],
    "m80_6_15": [  # Consulate, Fortress (remake na 2ª metade), Nighthaven Labs (leituras da 0.14.11)
        "KAI SMO BAN MON BLI DOK MON SNA GRIM AZA KAI BAN",
        "KAI AZA WAR MON ACE SNA MON SNA YIN BAN KAI SMO",
        "KAI MIR BAN THE ACE GRIM MON GRIM DOK BAN MIR KAI",
    ],
    "cag_7_5": [  # Fortress, Nighthaven Labs, Border (tela parada no round 1)
        "KAI BAN AZA MON BLI BB MON YIN BB CLA DEN THO",
        "KAI BAN MIR SNA MON BLI ACE GRIM THA TUB CLA MIR",
        "AZA MIR WAR THA GLA BLI YIN MON BLI CAS AZA MIR",
    ],
    "wc_7_1": [  # Kafe, Bank, Fortress (tela parada na revelação do round 7 do Bank)
        "AZA WAM CAS MON BB CAP GRIM YIN SNA MIR ARU PUL",
        "KAI CAS MIR MON BLI ACE MON HIB ACE KAI WAR CAS",
        "KAI BAN MIR MON BLI BB MON YIN TWI KAI BAN MIR",
    ],
    "wc_7_30": [  # Kafe (recriado na 2ª metade), Border, Nighthaven Labs
        "WAM MIR KAI BB BLI SNA DOK BRA SNA MIR VAL ECH",
        "VAL AZA WAM SNA DEI NOM DOK YIN SNA WAR MUT MIR",
        "KAI BAN MIR THE ACE MON DOK BRA MAV BAN MIR KAI",
    ],
}


@pytest.mark.parametrize("name", sorted(REAL_BANS))
def test_real_lives_bans_with_the_reveal_screens(name):
    from r6rounds import readings

    data = readings.load(DATA / "bans_reais" / f"{name}.json.gz")
    assert len(data["revelacoes"]) > 50
    maps = readings.replay(data)
    assert [" ".join(m.bans.sheet_values()) for m in maps] == REAL_BANS[name]


def test_after_a_remake_the_reveal_screens_of_that_half_do_not_count():
    """SSG 8/30, Villa: o jogo novo refez só a 2ª metade; a revelação do "round 1" dele
    (WAMAI | SOLID SNAKE, AZAMI | HIBANA) trouxe bans deles diferentes da do round 7 de
    antes (AZAMI | ACE): a do round 7 de antes não conta. A do round 4 do jogo novo
    (MIRA | ACE, o round 10 da partida) conta; o 1º tempo continua."""
    from r6rounds import readings

    villa = readings.replay(readings.load(DATA / "bans_reais" / "ssg_8_30.json.gz"))[0]
    assert bans.remake_half(villa) == 2
    reveals = [Reveal.from_dict(d) for d in readings.load(DATA / "bans_reais" / "ssg_8_30.json.gz")["revelacoes"]]
    [(half, _, _, seen)] = bans._new_game_phases(villa, reveals)
    assert half == 2 and seen
    cells, _, phases = bans._revealed(villa, reveals, -1e18)
    assert phases[7] == 0 and phases[10] > 0
    assert {key for counter in cells[2].values() for key in counter} == {("MIR", DEF), ("ACE", ATK)}


def test_remake_without_the_new_game_ban_phase_keeps_the_reveal_before():
    """DZ ACAD 7/13, Chalet, e WC 7/30, Kafe (0.14.12): recriados só com a 2ª metade, e a
    fase de ban do começo do jogo novo não apareceu na tela. A revelação do round 7 de
    antes do remake vale: o gabarito tem MONTAGNE (os ícones liam GLA) e VALKYRIE (ORY).
    O 2º ban de ataque deles no Chalet (round 1, sem revelação: CAP no gabarito) vem dos
    ícones, que liam THE."""
    from r6rounds import readings

    data = readings.load(DATA / "bans_reais" / "dz_acad_7_13.json.gz")
    chalet = readings.replay(data)[0]
    reveals = [Reveal.from_dict(d) for d in data["revelacoes"]]
    assert chalet.name == "Chalet" and bans.remake_half(chalet) == 2
    assert [seen for *_, seen in bans._new_game_phases(chalet, reveals)] == [False]
    values = chalet.bans.sheet_values()
    assert values[:4] + values[5:] == "THO ELA DEN DOK YIN MON SNA DEI THO CAS CLA".split()
    kafe = readings.replay(readings.load(DATA / "bans_reais" / "wc_7_30.json.gz"))[0]
    assert kafe.name == "Kafe" and kafe.bans.by_side()["deles_def"] == ["MIR", "VAL", "ECH"]


def test_the_new_game_ban_phase_ends_at_its_first_banner_even_a_redone_round():
    """DZ ACAD 7/13, Chalet, lida de novo pela 0.17.17: agora o banner do round 9 de antes
    do remake (28:47) foi lido, e o "WON ROUND 3" do jogo novo (38:44) é o round 9 refeito
    (descartado); o 1º round que conta do jogo novo é o 10 (44:38). A fase de ban do
    começo do jogo novo vai só até o 1º banner dele (38:44): a revelação DEIMOS | CLASH
    (39:11) é a do round 4 do jogo novo, fase 10 da partida, e não apaga a do round 7 de
    antes do remake (MONTAGNE; com a janela até 44:38, os ícones davam GLA)."""
    from r6rounds import readings

    data = readings.load(DATA / "bans_reais" / "dz_acad_7_13_0_17_17.json.gz")
    chalet = readings.replay(data)[0]
    reveals = [Reveal.from_dict(d) for d in data["revelacoes"]]
    assert chalet.name == "Chalet" and bans.remake_half(chalet) == 2
    assert [d.round_no for d in chalet.discarded if d.t_start == 2324.0] == [3]
    assert [(lo, start, seen) for _, lo, start, seen in bans._new_game_phases(chalet, reveals)] == [
        (1772.5, 2324.0, False)]          # do lobby em diante (o banner do round 8 foi às 28:47)
    values = chalet.bans.sheet_values()
    assert values[:4] + values[5:] == "THO ELA DEN DOK YIN MON SNA DEI THO CAS CLA".split()


@pytest.mark.parametrize("name, map_name, first, new", [
    ("packer_5_24", "Nighthaven Labs", "KAI MIR BAN YIN SNA GRIM GRIM NOM ACE BAN KAI CLA",
     "KAI MIR BAN YIN SNA GRIM GRIM NOM ACE KAI BAN CLA"),
    ("ssg_5_21", "Border", "AZA MIR SOL SNA DEI BLI GLA YIN SNA AZA MIR SMO",
     "AZA MIR SOL SNA DEI BLI YIN GLA SNA MIR AZA SMO"),
])
def test_in_a_recreated_room_the_ban_order_is_the_first_rooms(name, map_name, first, new):
    """Packer 5/24 Labs (remake no round 4) e SSG 5/21 Border (no 2): a sala foi recriada com o placar de
    antes e os bans postos à mão, os mesmos operadores em outra ordem.

    Vale a ordem da sala inicial. Até a 0.17.52 valia a da nova (é a que a planilha tinha nestes mapas), e
    este teste cobrava ela; mudou por decisão do analista em 23/12. O aviso diz qual era a da nova; sem as
    leituras da sala inicial, vale ela."""
    from r6rounds import readings

    data = readings.load(DATA / "bans_reais" / f"{name}.json.gz")
    match = next(m for m in readings.replay(data) if m.name == map_name)
    assert " ".join(match.bans.sheet_values()) == first
    groups = [(first.split()[i:i + 3], new.split()[i:i + 3]) for i in (0, 3, 6, 9)]
    said = [note.split("(")[1].split(")")[0] for note in match.bans.notes if "vale a da sala inicial" in note]
    assert said and sorted(said) == sorted(" ".join(later) for before, later in groups if before != later)
    [game] = [g for g in bans._new_games(match) if g.half == 1]
    assert game.round_no in (2, 4) and not game.fresh and bans.remake_half(match) != 1
    late = dict(data, bans=[o for o in data["bans"] if not match.rounds[0].t_start - 600 <= o["t"] < game.since],
                revelacoes=[r for r in data["revelacoes"] if not match.rounds[0].t_start - 600 <= r["t"] < game.since])
    again = next(m for m in readings.replay(late) if m.name == map_name)
    assert not any("vale a da sala inicial" in note for note in again.bans.notes)


def test_the_first_order_is_the_reveals_even_against_the_hud_of_that_room():
    """SSG 5/26, Chalet: a revelação do round 1 deu, dos nossos bans de ataque, GRIM (6893 s) e depois SNAKE
    (6913 s), em 3 telas. O HUD dos rounds 2 a 5 mostra SNA e GRIM, e o da sala recriada no round 5, GRIM e SNA de
    novo: a sala já tinha sido refeita antes do round 2, sem o lobby no vídeo. A ordem inicial é a da revelação,
    que é o próprio ban sendo feito (e é a da planilha); a do HUD só vale quando os 2 bans não apareceram nela."""
    from r6rounds import readings

    data = readings.load(DATA / "bans_reais" / "ssg_5_26.json.gz")
    chalet = next(m for m in readings.replay(data) if m.name == "Chalet")
    [room] = bans._early_rooms(chalet, 1)
    observations = [bans.BanObs.from_dict(d) for d in data["bans"]]
    reveals = [Reveal.from_dict(d) for d in data["revelacoes"]]
    assert bans._room_order(chalet, observations, [], -1e18, 1, True, room)[0] == ["SNA", "GRIM", "LIO"]
    assert bans._room_order(chalet, observations, reveals, -1e18, 1, True, room)[0] == ["GRIM", "SNA", "LIO"]
    assert " ".join(chalet.bans.sheet_values()) == "AZA THO SMO SNA DEI BLI GRIM SNA LIO AZA THO ELA"
    assert not any("vale a da sala inicial" in note for note in chalet.bans.notes)
    # sem a revelação do round 1, a sala inicial que se conhece é a do HUD dos rounds 2 a 5
    late = dict(data, revelacoes=[d for d in data["revelacoes"] if d["t"] > 7400.0])
    [again] = [m for m in readings.replay(late) if m.name == "Chalet"]
    assert again.bans.by_side()["nosso_atk"] == ["SNA", "GRIM", "LIO"]


def test_the_reveal_order_wins_the_swapped_hud_even_without_a_recreated_room_in_the_video():
    """5F 8/26, Kafe: a revelação do round 1 mostrou, dos atacantes que nós banimos, GRIM (3586 s) e depois SOLID
    SNAKE (3602 s), nas 5 telas. O HUD da escolha do round 4 mostra SNA, GRIM, ACE (87 leituras). Nenhum lobby
    aparece entre os banners do mapa, e o banner do round 1 só vem 7 min depois da revelação: a sala foi refeita
    sem aparecer no vídeo, e o programa não via sala recriada nenhuma (saía a ordem do HUD, SNA GRIM ACE, que era
    também a da planilha).

    Resposta do analista em 23/12: "O certo é grim primeiro e depois snake"; a planilha estava ao contrário e foi
    corrigida. A revelação é o próprio ban sendo feito: com os mesmos operadores em outra ordem no HUD, vale a dela.
    Os defensores que eles baniram (WAM, KAI) estão na mesma ordem nos dois."""
    from r6rounds import readings

    data = readings.load(DATA / "bans_reais" / "5f_8_26.json.gz")
    [kafe] = readings.replay(data)
    assert kafe.name == "Kafe" and bans._new_games(kafe) == [] and bans._early_rooms(kafe, 1) == []
    assert " ".join(kafe.bans.sheet_values()) == "WAM AZA MIR GRIM MON HIB GRIM SNA ACE WAM KAI PUL"
    assert kafe.bans.notes == ["Nosso ATK: os ícones mostram os mesmos bans da tela de revelação em outra ordem (SNA "
                               "GRIM ACE), e não se viu a sala ser recriada neste tempo; vale a ordem da revelação"]
    observations = [bans.BanObs.from_dict(d) for d in data["bans"]]
    reveals = [Reveal.from_dict(d) for d in data["revelacoes"]]
    round_1 = bans._counted_phases(kafe, reveals, -1e18)[1]
    assert bans._reveal_order(round_1, 0, 1, ATK) == ["GRIM", "SNA"]
    assert bans._reveal_order(round_1, 1, 1, DEF) == ["WAM", "KAI"]
    hud = bans._cell_votes(bans._assign(kafe, observations)[1], 1, True)
    assert [(hud[i].hud_top(), hud[i].total) for i in range(6)] == [
        ("SNA", 87), ("GRIM", 87), ("ACE", 87), ("WAM", 87), ("KAI", 87), ("PUL", 87)]
    assert bans.decide(kafe, observations, reveals).values == kafe.bans.values      # a conta direta e a do refazer

    def nosso_atk(**changed):
        [again] = readings.replay(dict(data, **changed))
        return again.bans.by_side()["nosso_atk"], again.bans.notes

    # os casos do contrário ficam como eram: um nome só na revelação (só a 1ª tela, só a 2ª), nenhuma revelação do
    # round 1, as duas telas misturadas no tempo
    alone = [[r for r in data["revelacoes"] if not lo < r["t"] < hi] for lo, hi in ((3595, 3700), (3500, 3595), (0, 4000))]
    mixed = [dict(r, t=r["t"] - 14.0) if 3595 < r["t"] < 3700 else r for r in data["revelacoes"]]
    for shown in (*alone, mixed):
        assert nosso_atk(revelacoes=shown) == (["SNA", "GRIM", "ACE"], [])
    # ... e operador diferente no HUD: o revelado ganha do ícone na vaga, e a ordem continua a dos ícones
    for cell, name, note in ((1, "GRIM", "Nosso ATK 2: GRIM pela tela de revelação (os ícones davam IQ)"),
                             (0, "SNA", "Nosso ATK 1: SNA pela tela de revelação (os ícones davam IQ)")):
        other = [dict(d, atk=[[["IQ", pick[0][1]], *pick[1:]] if i == cell and pick[0][0] == name else pick
                             for i, pick in enumerate(d["atk"])]) if d["t"] < 5000 else d for d in data["bans"]]
        assert nosso_atk(bans=other) == (["SNA", "GRIM", "ACE"], [note])
    # sem o HUD do 1º tempo a ordem já era a da revelação
    assert nosso_atk(bans=[d for d in data["bans"] if d["t"] > 5000])[0] == ["GRIM", "SNA", "ACE"]


def test_the_first_order_can_come_from_the_reveal_screens_alone():
    """C9 5/29, Fortress: a sala caiu depois do round 11 e a nova só jogou o 12. A revelação deu, dos
    atacantes que eles baniram, SNAKE e GLAZ no round 7 e MONTAGNE no 10; na sala nova os bans foram
    postos em outra ordem, MON, SNA, GLA. Da sala inicial nenhuma escolha de operador foi lida, mas a revelação
    basta: vale SNA, GLA, MON (até a 0.17.52, MON, SNA, GLA; decisão do analista em 23/12)."""
    from r6rounds import readings

    data = readings.load(DATA / "bans_reais" / "c9_5_29.json.gz")
    [fortress] = readings.replay(data)
    [game] = bans._new_games(fortress)
    assert (fortress.name, game.half, game.round_no, game.fresh) == ("Fortress", 2, 12, False)
    [room] = bans._early_rooms(fortress, 2)
    assert room.by_hand and not bans._room_items(fortress, [bans.BanObs.from_dict(d) for d in data["bans"]], 2, room)
    assert " ".join(fortress.bans.sheet_values()) == "KAI BAN CLA SNA GLA MON MON YIN SNA ELA THO CLA"
    [fortress] = readings.replay(dict(data, revelacoes=[]))
    assert " ".join(fortress.bans.sheet_values()) == "KAI BAN CLA MON SNA GLA MON YIN SNA ELA THO CLA"


def test_the_first_order_can_be_completed_only_when_the_bans_were_typed():
    """SSG 8/30, Villa: a sala caiu depois do round 7 e o jogo novo recomeçou do round 1. Antes, SNAKE e ACE; no
    jogo novo, SNAKE e HIBANA, e ACE só no 3º ban: outros operadores na fase, vale a ordem do jogo novo (SNA,
    HIB, ACE), e não a inicial completada com o que sobra (SNA, ACE, HIB)."""
    from r6rounds import readings

    data = readings.load(DATA / "bans_reais" / "ssg_8_30.json.gz")
    villa = readings.replay(data)[0]
    [room] = bans._early_rooms(villa, 2)
    reveals = [Reveal.from_dict(d) for d in data["revelacoes"]]
    order = bans._room_order(villa, [bans.BanObs.from_dict(d) for d in data["bans"]], reveals, -1e18, 2, False, room)
    assert not room.by_hand and order == [["WAM", "AZA", "?"], ["SNA", "ACE", "?"]]
    assert villa.bans.by_side()["deles_atk"] == ["SNA", "HIB", "ACE"]


def test_bans_typed_in_a_recreated_room_can_swap_phases():
    """SSG 5/26, Lair: antes da queda a revelação do round 7 deu DEIMOS e CAPITÃO e a do round 10,
    SOLID SNAKE (45 s depois do round 9, e o lobby só 3:26 depois: ela é do jogo de antes, não a fase
    de ban do novo). Na sala nova os bans foram postos à mão: DEI, SNA, CAP. O HUD de lá mostra a
    vaga de cada um, mas lia o CAPITÃO como DOKKAEBI; a revelação diz quem são os três. São os mesmos
    operadores: vale a ordem da sala inicial (decisão do analista em 23/12; até a 0.17.52 saía a da nova)."""
    from r6rounds import readings

    data = readings.load(DATA / "bans_reais" / "ssg_5_26.json.gz")
    lair = readings.replay(data)[1]
    assert lair.name == "Lair" and bans.remake_half(lair) == 2
    assert lair.bans.by_side()["nosso_atk"] == ["DEI", "CAP", "SNA"]
    assert lair.bans.by_side()["deles_def"] == ["KAI", "BAN", "MIR"]
    assert [note for note in lair.bans.notes if "vale a da sala inicial" in note] == [
        "Nosso ATK: a sala foi recriada com os mesmos bans em outra ordem (DEI SNA CAP); vale a da sala inicial",
        "Deles DEF: a sala foi recriada com os mesmos bans em outra ordem (MIR BAN KAI); vale a da sala inicial"]
    reveals = [Reveal.from_dict(d) for d in data["revelacoes"]]
    assert [seen for *_, seen in bans._new_game_phases(lair, reveals)] == [False]
    observations = [bans.BanObs.from_dict(d) for d in data["bans"]]
    game, phases = bans._typed_bans(lair, reveals, -1e18, bans._assign(lair, observations))[2]
    assert game.round_no == 10 and set(phases) == {7, 10}
    # outra queda depois do round 11, sem nenhuma escolha de operador lida depois dela: valem os bans da
    # sala de antes, na ordem dela (a última sala sem leitura desfazia a arrumação: 4 dos 6 bans trocados)
    values, not_before = lair.bans.values, bans._map_starts(readings.replay(data))[1]
    round_11 = next(t for t, n in bans._banners(lair) if n == 11)
    lair.lobbies = sorted([*lair.lobbies, round_11 + 100.0])
    assert [g.round_no for g in bans._new_games(lair) if g.half == 2] == [10, 12]
    assert bans.decide(lair, observations, reveals, not_before).values == values


def test_a_lobby_between_two_rounds_is_a_recreated_room_even_without_a_redone_round():
    """WC 5/22, Clubhouse: a sala caiu logo depois do round 5 (lobby 1:56 depois do banner) e o jogo novo
    abriu em 2-3 com o round 6: nenhum round refeito, nenhum aviso de remake. A escolha de operador do
    round 6 fica longe do banner do 5 e não era lida (o gabarito tem os mesmos bans em outra ordem):
    agora a janela dela, contada do banner do round 6, é a primeira a ser lida no 1º tempo."""
    from r6rounds import readings

    club = readings.replay(readings.load(DATA / "bans_reais" / "wc_5_22.json.gz"))[0]
    assert club.name == "Clubhouse"
    game = bans._new_games(club)[-1]
    assert (game.half, game.round_no, int(game.since), int(game.banner), game.fresh) == (1, 6, 1883, 2180, False)
    assert not any(note.startswith("REMAKE") for ev in club.rounds if ev.round_no == 6 for note in ev.notes)
    lo, hi = game.since, game.banner - bans.NEW_GAME_TO_S
    assert bans.reading_order(club)[1][0] == (6, lo, hi)


def test_a_stuck_reveal_screen_does_not_count():
    """Uma revelação fica uns 10 s na tela. CAG 7/5, Border: uma tela ficou parada em
    KAID | SOLID SNAKE (outra partida, com outras cores) por 4 min, 83 leituras contra 10
    da revelação de verdade (YING | CASTLE e MONTAGNE | AZAMI): o mapa saía com os lados
    trocados, 11 bans errados. WC 7/1, Fortress: uma tela travada na revelação do round 7
    do Bank (HIBANA | WARDEN) até o round 4 do Fortress."""
    from r6rounds import readings

    data = readings.load(DATA / "bans_reais" / "cag_7_5.json.gz")
    maps = readings.replay(data)
    border = maps[2]
    reveals = [Reveal.from_dict(d) for d in data["revelacoes"]]
    start = bans._map_starts(maps)[2]          # uma montagem só (antes: uma por revelação, 326 montagens)
    round1 = [r for r in reveals if bans.reveal_phase(border, r.t, start) == 1]
    assert bans.stuck_reveals(round1) == {("KAI", "SNA")}
    assert border.name == "Border" and border.bans.we_defended_first is True
    assert border.bans.by_side()["nosso_atk"] == ["YIN", "MON", "BLI"]
    fortress = readings.replay(readings.load(DATA / "bans_reais" / "wc_7_1.json.gz"))[2]
    assert fortress.bans.by_side()["nosso_atk"][:2] == ["MON", "YIN"]
    assert fortress.bans.by_side()["deles_def"][:2] == ["KAI", "BAN"]
    real = [Reveal(60.0 + k, k % 5, "YIN", ATK, "CAS", DEF) for k in range(5)]
    parked = [Reveal(55.0 + 2 * k, 7, "KAI", DEF, "SNA", ATK) for k in range(20)]
    assert bans.stuck_reveals(real + parked) == {("KAI", "SNA")}
    assert bans.stuck_reveals(real) == set()


def test_after_a_remake_only_the_new_game_icons_count_in_that_half():
    """M80 6/15, Fortress: recriada só com a 2ª metade (o jogo novo refez os rounds 7-9).
    Antes do remake deles BAN e KAI (revelação do round 7 e ícones dos rounds 7-9); o
    jogo novo baniu KAI e BAN (ícones dos rounds 11 e 12). Quem foi banido vem só dos ícones do
    jogo novo; a ordem, com os mesmos operadores, é a da sala inicial, BAN e KAI (decisão do analista em
    23/12; até a 0.17.52 saía a do jogo novo, a do gabarito)."""
    from r6rounds import readings

    data = readings.load(DATA / "bans_reais" / "m80_6_15.json.gz")
    fortress = readings.replay(data)[1]
    assert fortress.name == "Fortress" and bans.remake_half(fortress) == 2
    assert fortress.bans.by_side()["deles_def"] == ["BAN", "KAI", "SMO"]
    observations = [bans.BanObs.from_dict(d) for d in data["bans"]]
    second = bans._assign(fortress, observations)[2]
    assert second and {r for r, _ in second} == {11, 12}


def test_remake_with_the_same_round_numbers_keeps_the_reveal_screens():
    """OL 9/29, Villa (0.14.10): recriada com o placar 1-0 no round 2, o jogo novo segue a
    numeração da partida. As revelações dos rounds 4, 7 e 10 (ACE | KAIDO, WAMAI | SOLID
    SNAKE, AZAMI | ACE, MIRA | MONTAGNE) são as da partida e valem; antes, o remake no 1º
    tempo jogava fora todas. O 2º ban de ataque nosso (THA, sem revelação: a do round 1
    era uma tela com chiado) veio dos ícones, que liam YIN: só sai certo analisando de
    novo, com o molde do HUD do THATCHER (ver test_bans). Os 2 primeiros deles na sala de antes eram
    AZA e WAM, e na nova WAM e AZA: vale a ordem inicial (decisão do analista em 23/12)."""
    from r6rounds import readings

    data = readings.load(DATA / "bans_reais" / "ol_9_29.json.gz")
    maps = readings.replay(data)
    villa = maps[0]
    assert villa.name == "Villa" and bans.remake_half(villa) is None
    reveals = [Reveal.from_dict(d) for d in data["revelacoes"]]
    _, _, phases = bans._revealed(villa, reveals, -1e18)
    assert set(phases) == {4, 7, 10}
    values = villa.bans.sheet_values()
    assert values[:7] + values[8:] == "WAM AZA MIR SNA ACE MON SNA ACE AZA WAM KAI".split()
    assert [" ".join(m.bans.sheet_values()) for m in maps[1:]] == [
        "KAI BAN MIR THE ACE SNA ACE THE GRIM KAI BAN MIR",          # Clubhouse
        "WAM AZA MIR SNA ACE DEI SNA GLA MON AZA WAM THO",           # Chalet
    ]
    assert not any("recriada" in line for line in villa.ban_log)


def test_reveal_after_a_pause_counts_until_the_next_round_ends():
    """CAG 9/28, Villa: CASTLE | MONTAGNE lido 2:39 depois do banner do round 3 (mais que
    os 150 s de sempre: pausa antes do round 4) e 3:58 antes do fim do round 4: fica na
    fase 4 e o 3º ban nosso é CAS (os ícones davam JAG). Longe dos dois banners, não vale."""
    from r6rounds import readings

    villa = readings.replay(readings.load(DATA / "bans_reais" / "cag_9_28.json.gz"))[1]
    r3 = next(ev.t_start for ev in villa.rounds if ev.round_no == 3)
    r4 = next(ev.t_start for ev in villa.rounds if ev.round_no == 4)
    assert bans.reveal_phase(villa, r3 + 159) == 4
    assert villa.bans.sheet_values()[2] == "CAS"
    assert "Nosso DEF 3: CAS pela tela de revelação (os ícones davam JAG)" in villa.bans.notes
    match = MatchMap(1, [RoundEvent(1000.0, 1010.0, 3, "W", "banner", 1.0),
                         RoundEvent(1000.0 + 600, 1610.0, 4, "W", "banner", 1.0)])
    assert bans.reveal_phase(match, 1000.0 + 150) == 4                  # logo depois do round 3
    assert bans.reveal_phase(match, 1000.0 + 600 - 330) == 4            # perto do fim do round 4
    assert bans.reveal_phase(match, 1000.0 + 200) is None               # no meio da pausa longa
    assert r4 > r3
