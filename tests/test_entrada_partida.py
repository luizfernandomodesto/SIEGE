"""Entrada do jogador na partida no meio do vídeo: o round antes dela não está no vídeo.

SR 12/16 STATS (tela única, conferido pelo analista em 19/12): o round 1 do Kafe não aparece no
vídeo, o certo é NOT IN THE VOD (o L vem do placar). A tela "ROUND 2 / 0-1" aparece em 1:51, mais de
30 s depois do começo do vídeo, e a regra da tela (``rounds._ended_in_the_vod``) tirava o round 1 do
NOT IN THE VOD. Mas a mensagem que o jogo põe no feed quando o jogador entra na partida ("Voice chat
may be monitored per our Privacy Policy") aparece em 1:46, 5 s antes da tela: o jogador entrou na
partida depois do round 1. Nas outras partidas das lives de tela única de treino ela vem 250-300 s
antes da tela "ROUND 2" (antes dos bans do round 1)."""

from __future__ import annotations

from pathlib import Path

from r6rounds import readings
from r6rounds.banner import LOSS, WIN, Reading
from r6rounds.feedocr import entry_text
from r6rounds.rounds import Detection, ScoreObs, build_rounds, match_entries

CASE = Path(__file__).parent / "data" / "entrada_partida_sr_12_16_stats.json.gz"


def _banner(t, n, result, tile=0):
    how = "texto 'WON'" if result == WIN else "texto 'LOST'"
    return [Detection(t + 0.5 * i, Reading(n, result, 0.85, f"{'WON' if result == WIN else 'LOST'} ROUND {n}",
                                           how=how), tile=tile) for i in range(3)]


def _kafe(intro_t=111.0, start=0.0):
    """O começo do Kafe do SR 12/16 STATS: sem o banner do round 1, a tela "ROUND 2 / 0-1" em
    ``intro_t``, os banners dos rounds 2 e 3 e o placar com a linha do tempo L L W."""
    dets = _banner(337.0, 2, LOSS) + _banner(591.0, 3, WIN)
    scores = [ScoreObs(intro_t, 0, 1, kind="intro"), ScoreObs(348.5, 0, 2, kind="intro"),
              ScoreObs(602.5, 1, 2, kind="intro"), ScoreObs(697.5, 1, 2, "Kafe", timeline=("L", "L", "W"))]
    return build_rounds(dets, scores, max_rounds=12, lobbies=[], start=start)


def test_the_round_screen_still_proves_the_round_ended_in_the_vod_without_an_entry():
    (kafe,) = _kafe()
    first = kafe.rounds[0]
    assert kafe.letters == "LLW" and first.placeholder and not first.before_recording
    assert first.vod_proof == 111.0
    # sem a entrada lida (grade, live sem kills, leituras antigas): nada muda (SSG 9/20 Fortress)
    assert match_entries([kafe], []) == [] and not first.before_recording


def test_entry_just_before_the_round_screen_puts_the_round_back_before_the_recording():
    (kafe,) = _kafe()
    first = kafe.rounds[0]
    assert match_entries([kafe], [106.0]) == [first]
    assert first.before_recording and first.vod_proof is None
    assert first.notes[0].startswith("início da partida não está no vídeo")
    assert "entrou na partida em 1:46" in first.notes[1] and "5 s antes da tela \"ROUND 2\"" in first.notes[1]
    assert kafe.letters == "LLW"            # o resultado continua o do placar
    assert not any(ev.before_recording for ev in kafe.rounds[1:])


def test_entry_long_before_the_round_screen_or_before_the_video_changes_nothing():
    # entrou na partida 60 s antes da tela: viu o fim do round 1
    (kafe,) = _kafe()
    assert match_entries([kafe], [51.0]) == [] and not kafe.rounds[0].before_recording
    # a entrada depois da tela (outra partida, partida recriada) não conta
    assert match_entries([kafe], [200.0]) == [] and not kafe.rounds[0].before_recording
    # entrada antes do começo da análise não conta
    (kafe,) = _kafe(intro_t=150.0, start=100.0)
    assert match_entries([kafe], [95.0], start=100.0) == [] and not kafe.rounds[0].before_recording


def test_a_round_whose_own_round_screen_was_seen_is_never_touched():
    """Rounds 1 e 2 sem banner. A tela "ROUND 2 / 0-1" mostra o round 2 ainda por jogar
    (``_recorded_by_the_score``): ele está no vídeo, seja qual for a entrada; só o round 1, que só a
    tela tirava do NOT IN THE VOD, volta para lá. Uma entrada logo antes da tela "ROUND 3" (reconexão)
    não mexe em nada: o jogador já estava na partida antes."""
    dets = _banner(591.0, 3, WIN)
    scores = [ScoreObs(111.0, 0, 1, kind="intro"), ScoreObs(348.5, 0, 2, kind="intro"),
              ScoreObs(602.5, 1, 2, kind="intro"), ScoreObs(697.5, 1, 2, "Kafe", timeline=("L", "L", "W"))]
    (kafe,) = build_rounds(dets, scores, max_rounds=12, lobbies=[])
    assert [ev.vod_proof for ev in kafe.rounds] == [111.0, None, None]
    assert match_entries([kafe], [340.0]) == []
    assert not any(ev.before_recording for ev in kafe.rounds)
    assert match_entries([kafe], [106.0, 340.0]) == kafe.rounds[:1]
    assert [ev.before_recording for ev in kafe.rounds] == [True, False, False]


def test_entry_message_read_by_the_ocr():
    # textos do OCR das lives de tela única de treino (inteiros, com letras trocadas e cortados)
    for text in ("VoicechatmaybemonitoredperourPrlvacyPolicy", "eVoicechatmaybemonitoredperourPrivacyPollcy",
                 "Voicechatmaybemonitored perourPrivacyPolicy", "oo>bemonitoredperourPrivacyPolicy",
                 "ATkDEFonitoredperourPrivacyPolicy", "VoicechatmaybemonitoredperourPrivacyPollicy"):
        assert entry_text(text), text
    for text in ("nTioMnccFriendlyFire turnedoff until Action Phase", "Bae94.SRGMZ.100T", "552COMMANDOMANAGEMENT",
                 "Spiker.SRQAtom.1ooT", "ddttachnteandvialcutomizutinnetowurwnnon", "ORLACKRERD", "Policy", ""):
        assert not entry_text(text), text


def test_real_readings_sr_12_16_stats_kafe_round_1_not_in_the_vod():
    """As leituras de verdade (0.17.32) do começo do Kafe: o round 1 sai NOT IN THE VOD, com o L do placar;
    sem a mensagem de entrada lida, a tela "ROUND 2" em 1:51 deixava o round 1 no vídeo."""
    data = readings.load(CASE)
    (kafe,) = readings.replay(data)
    assert kafe.letters == "LLW"
    assert [ev.before_recording for ev in kafe.rounds] == [True, False, False]
    assert "entrou na partida em 1:46" in kafe.rounds[0].notes[1]
    blank = [[j, k, "" if entry_text(text) else text, conf] for j, k, text, conf in data["kills"]["ocr"]]
    (kafe,) = readings.replay({**data, "kills": {**data["kills"], "ocr": blank}})
    assert kafe.letters == "LLW" and not any(ev.before_recording for ev in kafe.rounds)
