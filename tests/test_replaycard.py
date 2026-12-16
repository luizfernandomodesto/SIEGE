"""Replay da desativação (live de uma tela só): o round de DEF ganho desativando termina com o
replay de quem desativou, com a marca "REPLAY" em cima à direita e o card "WATCHING <nick>" embaixo
à esquerda. O nick do card dá o nome da desativação nossa que saía sem dono ("?"). Na dúvida
continua "?": o "?" com nome no gabarito já conta ACERTOU, e um nome errado é a única piora
possível.

Recortes de treino: C9 5/12 Kafe round 6 (desativou o Atom; antes do fim a tela assistia o Kason)
e DZ 10/12 Border round 5 (Hotancold)."""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from r6rounds import killfeed as KF
from r6rounds import readings, replaycard as RC, tabkd
from r6rounds.answers import KillKey, KillRound, objective_marks
from r6rounds.banner import Reading
from r6rounds.report import objective_values
from r6rounds.rounds import Detection, MatchMap, RoundEvent

DATA = Path(__file__).parent / "data"
LIVES = Path(__file__).parent / "lives_reais"
# Cada PNG: em cima o recorte da marca (x 1300-1900, y 200-330 da tela 1080p) e embaixo o do card
# (x 280-700, y 760-880), à esquerda
MARK_AT, MARK_SIZE = (1300, 200), (600, 130)
CARD_AT, CARD_SIZE = (280, 760), (420, 120)
C9_REPLAY = "replay_tela_unica_c9_12_5_kafe_round6.png"         # 20 s do recorte: Atom
DZ_REPLAY = "replay_tela_unica_dz_12_10_border_round5.png"      # 18 s do recorte: Hotancold
C9_BEFORE = "sem_replay_tela_unica_c9_12_5_kafe_round6_antes_do_fim.png"   # 14 s: WATCHING Kason, sem a marca
C9_BANS = "sem_replay_tela_unica_c9_12_5_kafe_fase_de_bans.png"            # 36,5 s: fase de bans


def _frame(name: str) -> np.ndarray:
    """A tela 1080p com os dois recortes no lugar deles (o resto preto)."""
    im = cv2.imread(str(DATA / name))
    frame = np.zeros((1080, 1920, 3), np.uint8)
    (mx, my), (mw, mh) = MARK_AT, MARK_SIZE
    (cx, cy), (cw, ch) = CARD_AT, CARD_SIZE
    frame[my:my + mh, mx:mx + mw] = im[:mh]
    frame[cy:cy + ch, cx:cx + cw] = im[mh:mh + ch, :cw]
    return frame


def _pasted(name: str, origin=(280, 290)) -> np.ndarray:
    im = cv2.imread(str(DATA / name))
    frame = np.zeros((1080, 1920, 3), np.uint8)
    frame[origin[1]:origin[1] + im.shape[0], origin[0]:origin[0] + im.shape[1]] = im
    return frame


@pytest.fixture(scope="module")
def reader():
    from r6rounds.banner import BannerReader

    return BannerReader()


# --- Quem é: o nick do card ------------------------------------------------------------------------

def test_card_player_wants_our_nick_with_the_tag_at_the_start():
    """O nick nosso seguido da tag, no começo do texto, e só um dos 5. O ``tabkd.match_player``
    (feito para casar 5 linhas do TAB com 5 jogadores) aceitaria "Atomic.SR" e "2F Aviator Room"."""
    ok = {"Atom.100T": "Atom", "WATCHING Atom.100T": "Atom", "Atom.1OOT": "Atom", "Hotaneold.100T": "Hotancold",
          "GMZ.100T": "GMZ", "Gmz.100T": "GMZ", "SpiriTz.100T": "Spiritz", "Kason.SSG": "Kason",
          "Hotancold.M80": "Hotancold", "lAtom.100T": "Atom", "Kason.0oT": "Kason"}
    no = ["Atomic.SR", "Fultz.DZ", "", "WATCHING", "2F Aviator Room", "Atom.100T Kason.100T", "GMX.100T",
          "Spirrrz.100T", "dfuzr.M80", "xxxAtom.100T"]
    for text, who in ok.items():
        assert RC.card_player(text)[0] == who, text
    for text in no:
        assert RC.card_player(text)[0] is None, text
    assert tabkd.match_player("Atomic.SR")[0] == "Atom" and tabkd.match_player("2F Aviator Room")[0] == "Atom"
    assert RC.is_watching("WATCHING") and RC.is_watching("WATCHlNG") and not RC.is_watching("Atom.100T")


# --- A marca e o card nos quadros reais ------------------------------------------------------------

def test_real_replay_frames_have_the_mark_and_the_card(reader):
    for name, who in ((C9_REPLAY, "Atom"), (DZ_REPLAY, "Hotancold")):
        frame = _frame(name)
        before = frame.copy()
        score, (scale, x, y) = RC.mark_score(frame)
        assert score >= RC.REPLAY_MARK_MIN and scale == 1.0 and abs(x - 1380) <= 4 and abs(y - 248) <= 4, name
        # o lugar aprendido dá a mesma nota, bem mais barato
        assert RC.mark_score(frame, (scale, x, y))[0] == pytest.approx(score, abs=1e-4)
        card = RC.find_card(reader, frame)
        assert card is not None and abs(card[0] - 306) <= 4 and abs(card[1] - 810) <= 6, name
        watching, text, nota, crop = RC.read_card(reader, frame, card)
        assert watching is not None and RC.card_player(text)[0] == who, (name, text)
        assert crop.ndim == 2 and crop.shape[0] > 2 * card[4]
        assert np.array_equal(frame, before)            # o quadro da passada do kill feed não muda


def test_frames_without_the_replay_have_no_mark(reader):
    """Fora do replay a nota fica abaixo de ``REPLAY_MARK_KEEP``: o card WATCHING do dono da tela
    morto assistindo um colega (C9 5/12 Kafe round 6, o Kason, antes do fim), a fase de bans (sem o
    piso de variância, a região lisa dava 0,91), o TAB e o jogo (CAG 12/4, DZ 10/12) e o quadro
    quase preto da transição."""
    others = [_frame(C9_BEFORE), _frame(C9_BANS), np.zeros((1080, 1920, 3), np.uint8),
              np.full((1080, 1920, 3), 12, np.uint8)]
    others += [_pasted(n) for n in ("tab_tela_unica_cag_12_4_villa_depois_do_round1.jpg",
                                    "tab_tela_unica_dz_12_10_fortress_depois_do_round4.jpg",
                                    "sem_tab_tela_unica_cag_12_4_villa_30s.jpg", "sem_tab_tela_unica_cag_12_4_villa_58s.jpg",
                                    "sem_tab_tela_unica_dz_12_10_fortress_181s.jpg",
                                    "sem_tab_tela_unica_dz_12_10_fortress_600s.jpg")]
    for frame in others:
        assert RC.mark_score(frame)[0] < RC.REPLAY_MARK_KEEP
    # o card do Kason é lido no mesmo lugar do card do replay: só a marca separa os dois
    card = RC.find_card(reader, _frame(C9_REPLAY))
    watching, text, _, _ = RC.read_card(reader, _frame(C9_BEFORE), card)
    assert watching is not None and RC.card_player(text)[0] == "Kason"


def _watch(reader, banner: float, frames: list[tuple[float, str]]) -> RC.ReplayWatcher:
    watcher = RC.ReplayWatcher(reader, [banner, banner + 300.0])
    cache = {}
    for t, name in frames:
        cache.setdefault(name, _frame(name))
        watcher.look(t, cache[name])
    return watcher


def _defuse_round(n: int, t: float) -> RoundEvent:
    ev = _round(n, t, "W", cause="objetivo", side="DEF")
    ev.kills = KF.RoundKills()
    return ev


@pytest.mark.parametrize("name,who", [(C9_REPLAY, "Atom"), (DZ_REPLAY, "Hotancold")])
def test_the_watcher_reads_the_defuser_in_the_replay_and_not_the_card_before_the_end(reader, name, who):
    """C9 5/12 Kafe round 6: antes do fim a tela assistia o Kason (card WATCHING sem a marca), e
    quem desativou foi o Atom (o card do replay). Antes do banner e fora da marca nada é lido."""
    b = 600.0
    seq = [(b - 2.0 + 0.5 * i, C9_BEFORE) for i in range(4)]               # antes do banner
    seq += [(b + 1.0 + 0.5 * i, C9_BEFORE) for i in range(4)]              # na janela, sem a marca
    seq += [(b + 3.0 + 0.5 * i, name) for i in range(10)]                  # o replay
    seq += [(b + RC.REPLAY_MAX_S + 0.5 * i, name) for i in range(3)]       # depois da janela
    watcher = _watch(reader, b, seq)
    got = watcher.to_dict()
    assert got["quadros"] == len(seq) and got["janela"] == 4 + 10 and got["triagem"] == 10
    # 4 leituras com o mesmo nick bastam (STOP_SAME): o resto do replay só passa pela triagem
    assert got["lidos"] == RC.STOP_SAME and [RC.card_player(r["texto"])[0] for r in got["leituras"]] == [who] * 4
    assert all(r["watching"] and r["marca"] >= RC.REPLAY_MARK_MIN for r in got["leituras"])
    assert got["marca"][0] == 1.0 and abs(got["marca"][1] - 1380) <= 4 and got["card"] is not None
    assert len(got["marcas"]) == 10 and not got.get("erros")
    json.dumps(got)                                                         # vai para o leituras.json.gz
    cards = watcher.crop_arrays()
    assert cards["cartoes"].shape[0] == 4 and cards["cartoes"].dtype == np.uint8
    assert cards["leitura"].tolist() == [0, 1, 2, 3] and cards["origem"].shape == (4, 2)
    # a decisão
    ev = _defuse_round(5, b)
    match = MatchMap(1, [ev], name="Kafe")
    KF._objective_by_icon([match], single=True)
    assert ev.kills.objective == (None, "defuse")
    RC.apply([match], got)
    assert ev.kills.objective == (who, "defuse")
    assert ev.kills.objective_note == "pelo card WATCHING do replay (4 de 4 leituras)"
    assert f"desativou: {who} (pelo card WATCHING do replay (4 de 4 leituras))" in ev.kills.text()
    assert "1 de 1 rounds de desativação" in RC.summary([match], got)


def test_reads_with_a_weak_mark_do_not_stop_the_reading(monkeypatch):
    """A parada em ``STOP_SAME`` leituras iguais só conta as que a decisão usa (marca de
    ``REPLAY_MARK_MIN``): 4 leituras com a marca fraca no começo do replay (o TAB aberto) não
    podem deixar o replay sem nenhuma leitura que valha."""
    marks = iter([0.55] * 4 + [0.8] * 6)
    monkeypatch.setattr(RC, "mark_score", lambda tile, place=None: (next(marks), (1.0, 1380.0, 248.0)))
    monkeypatch.setattr(RC, "read_card", lambda reader, tile, card: (["WATCHING", 0.85], "Atom.100T", 0.9,
                                                                    np.zeros((30, 200), np.uint8)))
    watcher = RC.ReplayWatcher(object(), [600.0])
    watcher.card = [306.0, 810.0, 430.0, 830.0, 20.0]          # achado no replay de um round anterior
    frame = np.zeros((1080, 1920, 3), np.uint8)
    for i in range(10):
        watcher.look(603.0 + 0.5 * i, frame)
    got = watcher.to_dict()
    assert [r["marca"] for r in got["leituras"]] == [0.55] * 4 + [0.8] * 4 and got["lidos"] == RC.MAX_READS
    ev = _defuse_round(5, 600.0)
    match = MatchMap(1, [ev], name="Kafe")
    KF._objective_by_icon([match], single=True)
    RC.apply([match], got)
    assert ev.kills.objective == ("Atom", "defuse")
    assert ev.kills.objective_note == "pelo card WATCHING do replay (4 de 4 leituras)"


def test_the_watcher_without_reader_only_screens_and_never_breaks_the_feed(monkeypatch):
    watcher = RC.ReplayWatcher(None, [100.0])
    frame = _frame(C9_REPLAY)
    for i in range(4):
        assert watcher.look(103.0 + 0.5 * i, frame) is None
    assert watcher.passed == 4 and watcher.records == [] and watcher.crop_arrays() is None
    # tela pequena (a grade): nem conta
    assert watcher.look(104.0, np.zeros((351, 625, 3), np.uint8)) is None and watcher.frames == 4

    def boom(*_a, **_k):
        raise ValueError("quebrou")

    monkeypatch.setattr(RC, "mark_score", boom)
    assert watcher.look(105.0, frame) is None
    assert watcher.errors == 1 and watcher.to_dict()["erro"] == "ValueError: quebrou"


def test_the_window_after_each_banner():
    watcher = RC.ReplayWatcher(None, [100.0, 110.0, 300.0])
    assert watcher._banner(99.0) is None and watcher._banner(100.5) is None
    assert watcher._banner(101.0) == 0 and watcher._banner(109.5) == 0
    assert watcher._banner(110.5) is None                   # o banner seguinte veio antes de +1 s
    assert watcher._banner(111.0) == 1 and watcher._banner(123.5) == 1 and watcher._banner(124.0) is None
    assert watcher._banner(313.9) == 2 and watcher._banner(314.0) is None


# --- A decisão --------------------------------------------------------------------------------------

def _round(n, t, result="W", reason="", cause=None, side=None):
    ev = RoundEvent(t_start=t, t_end=t + 3, round_no=n, result=result, how="", confidence=1.0)
    if reason:
        ev.readings.append(Detection(t, Reading(n, result, 1.0, f"{result} ROUND {n}", reason_text=reason)))
    ev.cause, ev.side = cause, side
    return ev


def _decided(cause="objetivo", side="DEF", result="W", reads=(), died=(), objective="icon", intro=None,
             reason="", weak=False, discarded_at=None):
    r1, r2, r3 = _round(1, 300.0), _round(2, 600.0, result, reason, cause, side), _round(3, 900.0)
    r2.cause_weak = weak
    m = MatchMap(1, [r1, r2, r3], name="Kafe")
    if intro is not None:
        m.intro_times[3] = intro
    if discarded_at is not None:
        m.discarded.append(_round(9, discarded_at))
    for ev in m.rounds:
        ev.kills = KF.RoundKills()
    r2.kills.died = set(died)
    if objective == "icon":
        KF._objective_by_icon([m], single=True)
    else:
        r2.kills.objective = objective
    RC.apply([m], {"versao": 1, "leituras": list(reads)})
    return r2.kills.objective


def _reads(text, t0=605.0, n=4, marca=0.8, watching=True):
    return [{"t": t0 + 0.5 * i, "tela": 0, "marca": marca, "watching": ["WATCHING", 0.85] if watching else None,
             "texto": text, "nota": 0.9} for i in range(n)]


def test_the_name_comes_only_from_a_clear_replay_of_our_defuse():
    atom = _reads("Atom.100T")
    assert _decided(reads=atom) == ("Atom", "defuse")
    assert _decided(reads=[]) == (None, "defuse")                                     # nada lido
    assert _decided(reads=_reads("Fultz.DZ")) == (None, "defuse")                     # adversário
    assert _decided(reads=_reads("Atom.100T", n=3) + _reads("Fultz.DZ", 607.0, 3)) == (None, "defuse")
    assert _decided(reads=_reads("Atom.100T", n=2) + _reads("Kason.100T", 607.0, 2)) == (None, "defuse")
    assert _decided(reads=_reads("Atom.100T", n=2)) == (None, "defuse")               # poucas leituras
    assert _decided(reads=_reads("Atom.100T", n=3)) == ("Atom", "defuse")
    assert _decided(reads=_reads("Atom.100T", n=4) + _reads("Fultz.DZ", 607.0, 1)) == ("Atom", "defuse")
    assert _decided(reads=_reads("Atom.100T", marca=0.55)) == (None, "defuse")        # marca fraca
    assert _decided(reads=_reads("Atom.100T", watching=False)) == (None, "defuse")    # sem a linha WATCHING
    assert _decided(reads=_reads("Atom.100T", t0=590.0)) == (None, "defuse")          # antes do banner
    assert _decided(reads=_reads("Atom.100T", t0=614.5)) == (None, "defuse")          # depois de REPLAY_MAX_S
    assert _decided(reads=_reads("Atom.100T", t0=612.0), intro=610.0) == (None, "defuse")  # depois da abertura
    assert _decided(reads=atom, intro=611.0) == ("Atom", "defuse")
    assert _decided(reads=atom, discarded_at=605.6) == (None, "defuse")               # banner (descartado) no meio
    assert _decided(reads=atom, died={"Atom"}) == (None, "defuse")                    # morto não desativa
    assert _decided(reads=atom, side="ATK") == (None, "plant")                        # plantamos e ganhamos
    assert _decided(reads=_reads("Fultz.DZ"), side="ATK", result="L") == (None, "plant")  # eles desativaram
    assert _decided(reads=atom, cause="kills") == ()                                  # a mira: ninguém
    assert _decided(reads=atom, weak=True) is None                                    # ícone de voto fraco
    assert _decided(reads=atom, objective=("Kason", "defuse")) == ("Kason", "defuse")  # nunca troca nome
    assert _decided(reads=atom, cause=None, side=None, reason="DEFUSER DISABLED") == ("Atom", "defuse")


def test_the_note_says_why_the_round_stays_without_a_name():
    def note(reads, died=()):
        ev = _defuse_round(2, 600.0)
        ev.kills.died = set(died)
        m = MatchMap(1, [ev], name="Kafe")
        KF._objective_by_icon([m], single=True)
        RC.apply([m], {"leituras": reads + _reads("GMZ.100T", t0=100.0)})     # (leitura de outro round)
        return ev.kills.objective, ev.kills.objective_note

    assert note([]) == ((None, "defuse"), "replay não visto")
    assert note(_reads("Fultz.DZ")) == ((None, "defuse"), "replay: nick de adversário")
    assert note(_reads("Atom.100T", n=2) + _reads("Kason.100T", 607.0, 2)) == (
        (None, "defuse"), "replay: leituras divididas (Atom 2, Kason 2)")
    assert note(_reads("Atom.100T"), died={"Atom"}) == ((None, "defuse"), "replay: Atom, mas ele morreu no feed")
    ev = _defuse_round(2, 600.0)
    ev.kills.objective = (None, "defuse")
    ev.kills.objective_note = "replay não visto"
    assert ev.kills.text().endswith("desativou: ? (não deu para saber quem) (replay não visto)")
    # sem as leituras gravadas (análise antiga, grade): nada muda, nem a nota
    for replay in (None, {}, {"versao": 1, "leituras": []}):
        ev = _defuse_round(2, 600.0)
        m = MatchMap(1, [ev], name="Kafe")
        KF._objective_by_icon([m], single=True)
        RC.apply([m], replay)
        assert ev.kills.objective == (None, "defuse") and ev.kills.objective_note == ""
        assert ev.kills.text().endswith("desativou: ? (não deu para saber quem)")


def test_the_name_goes_to_the_sheet_and_only_a_wrong_name_is_worse():
    """Na planilha o nome sai TRUE na coluna do jogador. Na conferência, o "?" com nome no
    gabarito já é ACERTOU: o nome certo continua ACERTOU, o errado vira ERROU nas duas colunas."""
    ev = _round(2, 600.0, "W", cause="objetivo", side="DEF")
    ev.kills = KF.RoundKills(objective=(None, "defuse"))
    assert objective_values(ev) == ("?",) * 5
    ev.kills.objective = ("Atom", "defuse")
    assert objective_values(ev) == ("TRUE", "FALSE", "FALSE", "FALSE", "FALSE")

    def key(who):
        k = KillKey("C9", "2026-12-05", "Kafe")
        k.rounds[1] = KillRound({}, set(), None, frozenset(who))
        return k

    for truth, before, after in ((["Atom"], "ACERTOU", "ACERTOU"),
                                 (["Kason"], "ACERTOU", "ERROU: Atom Objetivo, Kason Objetivo"),
                                 ([], "CONFERIR: ?", "CONFERIR: Atom Objetivo")):
        assert objective_marks(key(truth), {1: (None, "defuse")})[0][1] == before
        assert objective_marks(key(truth), {1: ("Atom", "defuse")})[0][1] == after


# --- Leituras gravadas -------------------------------------------------------------------------------

def _objectives(maps) -> dict:
    return {(m.name, ev.round_no): (ev.kills.objective if ev.kills is not None else "x") for m in maps for ev in m.rounds}


def _everything(maps) -> list:
    return [(m.name, ev.round_no, ev.result, None if ev.kills is None else
             (sorted(ev.kills.kills.items()), sorted(ev.kills.died), ev.kills.opening)) for m in maps for ev in m.rounds]


@pytest.mark.parametrize("live,mapa,rn,who,arquivo", [
    ("c9_12_5_stats", "Kafe", 6, "Atom", "replay_c9_12_5_kafe_round6_leituras.json"),
    ("dz_12_10_stats", "Border", 5, "Hotancold", "replay_dz_12_10_border_round5_leituras.json"),
])
def test_real_lives_get_the_defuser_from_the_replay_and_nothing_else_changes(live, mapa, rn, who, arquivo):
    """As leituras conferidas da live (sem a chave "replay", como todas as gravadas até a 0.17.14)
    mais o "replay" lido pela versão nova no recorte do round (as horas do recorte levadas para as
    da live): só o Objetivo do round da desativação muda, de "?" para o nome do gabarito. Sem a
    chave, ou com ela vazia, tudo igual."""
    data = json.load(gzip.open(LIVES / f"{live}.json.gz"))
    assert "replay" not in data["kills"]
    base = readings.replay(data)
    before = _objectives(base)
    assert before[(mapa, rn)] == (None, "defuse")
    data["kills"]["replay"] = {"versao": 1, "leituras": []}
    assert _objectives(readings.replay(data)) == before
    data["kills"]["replay"] = json.loads((DATA / arquivo).read_text(encoding="utf-8"))
    maps = readings.replay(data)
    after = _objectives(maps)
    assert after[(mapa, rn)] == (who, "defuse")
    assert {k: v for k, v in after.items() if k != (mapa, rn)} == {k: v for k, v in before.items() if k != (mapa, rn)}
    assert _everything(maps) == _everything(base)
    data["kills"].pop("replay")
    assert _objectives(readings.replay(data)) == before


# O Objetivo de cada round das lives de treino de uma tela só em tests/lives_reais, como a 0.17.14
# dá ("-" ninguém, "D?" desativação sem dono, "P?" plant sem dono, "." não lido, "x" round sem kills)
FROZEN = {
    "c9_12_5_stats": {"Clubhouse": "- - - - - - - - - - - .", "Fortress": "- - - - - - - - - - - -",
                      "Kafe": "- - - - - D? - P? P? - - -"},
    "dz_12_10_stats": {"Border": "- - - - D? - - - - - - -", "Fortress": "x x x x P? - - - - - - .",
                       "Kafe": "- - - - - - - - - - - -"},
    "jj_12_9_stats": {"Villa": "- - - - - - - - - - P? -", "Bank": "- - - - - - - - P? - . .",
                      "Clubhouse": "- - - - - - - - - - - -"},
    "jj_12_11_stats": {"Border": "- - P? - - - - - - - - -"},
    "m80_12_10_stats": {"Fortress": "- - - - - - - - - - - .", "Villa": "- - - - - - - - . . . ."},
    "cag_12_4_stats": {"Villa": "- - - - - - - - - - - -"},
}


def _code(o) -> str:
    if o is None:
        return "."
    if o == ():
        return "-"
    return ("P" if o[1] == "plant" else "D") + (o[0] or "?")


@pytest.mark.parametrize("live", sorted(FROZEN))
def test_readings_without_the_new_key_give_the_same_objective(live):
    data = json.load(gzip.open(LIVES / f"{live}.json.gz"))
    assert "replay" not in data["kills"]
    maps = readings.replay(data)
    got = {m.name: " ".join(_code(ev.kills.objective) if ev.kills is not None else "x" for ev in m.rounds)
           for m in maps}
    assert got == FROZEN[live]
    assert all(not ev.kills.objective_note for m in maps for ev in m.rounds if ev.kills is not None)


def test_the_cards_go_to_their_own_file_and_come_back(tmp_path):
    cards = {"cartoes": np.arange(2 * 51 * 225, dtype=np.uint8).reshape(2, 51, 225) % 251,
             "leitura": np.array([0, 3], np.int32), "origem": np.array([[299, 804], [299, 804]], np.int32)}
    data = {"formato": 1, "kills": {"replay": {"versao": 1, "leituras": []}}, readings.REPLAY_CROPS_KEY: cards}
    readings.save(tmp_path, data)
    assert readings.REPLAY_CROPS_KEY not in readings.load(tmp_path / readings.FILE)
    back = readings.load_replay_cards(tmp_path)
    assert all(np.array_equal(back[k], cards[k]) for k in readings.REPLAY_CROPS_FIELDS)
    readings.save(tmp_path, {"formato": 1})                 # outra análise na mesma pasta, sem replay
    assert readings.load_replay_cards(tmp_path) is None


# --- Na passada do kill feed ---------------------------------------------------------------------------

class _FullScreen:
    """Rastreador de mentira: a tela cheia em todo quadro."""

    def update(self, frame):
        return [SimpleNamespace(rect=(0, 0, frame.shape[1], frame.shape[0]))]


def test_the_kill_feed_pass_is_the_same_with_and_without_the_watcher(monkeypatch, reader):
    """Com e sem o ``ReplayWatcher``: as mesmas linhas, o mesmo TAB e os mesmos quadros (o watcher
    só lê cópias). "replay" só vai para as leituras quando ele existe; o replay do último round do
    trecho é lido nos quadros a mais do TAB (``_tab_frames``), que não vão para o kill feed."""
    from r6rounds import video

    frames = {name: _frame(name) for name in (C9_BEFORE, C9_REPLAY)}
    sums = {name: int(f.sum()) for name, f in frames.items()}

    def picture(t):
        return frames[C9_REPLAY] if 103.0 <= t < 109.0 else frames[C9_BEFORE]

    def iter_frames(path, fps, *, start=None, end=None, **_):
        t = start
        while t < end - 1e-6:
            yield t, picture(t)
            t += 1 / fps

    monkeypatch.setattr(video, "iter_frames", iter_frames)

    def run(replay, segment=(95.0, 112.0)):
        search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=lambda f: _FullScreen(),
                                   log=lambda *_: None, tab=tabkd.TabWatcher(reader), tab_tail_s=tabkd.TAIL_S,
                                   replay=replay)
        search.run([segment])
        out = KF.to_readings(search)
        if "tab" in out:
            out["tab"].pop("segundos")
        return search, out

    _, without = run(None)
    _, with_ = run(RC.ReplayWatcher(reader, [100.0]))
    assert "replay" not in without
    got = with_.pop("replay")
    assert with_ == without
    assert got["lidos"] == RC.STOP_SAME and {RC.card_player(r["texto"])[0] for r in got["leituras"]} == {"Atom"}
    assert {name: int(f.sum()) for name, f in frames.items()} == sums
    # o trecho acaba antes do replay (o último round do mapa): o replay sai dos quadros a mais,
    # que não vão para o kill feed
    _, tail = run(RC.ReplayWatcher(reader, [100.0]), (95.0, 101.0))
    assert tail.pop("replay")["lidos"] == RC.STOP_SAME
    assert tail == run(None, (95.0, 101.0))[1]
    # ... também sem ninguém olhando o TAB
    search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=lambda f: _FullScreen(), log=lambda *_: None,
                               tab_tail_s=tabkd.TAIL_S, replay=RC.ReplayWatcher(reader, [100.0]))
    search.run([(95.0, 101.0)])
    assert search.replay.read == RC.STOP_SAME and "tab" not in KF.to_readings(search)


def test_the_replay_goes_to_the_readings_only_in_a_single_screen_live(reader):
    search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None, replay=RC.ReplayWatcher(reader, [100.0]))
    assert "replay" not in KF.to_readings(search)
    search.frame_w = 1920
    full = search._feed((0, 0, 1920, 1080), 0.0)
    full.frames = 10
    search._look_tab(full, 104.0, _frame(C9_REPLAY))
    got = KF.to_readings(search)["replay"]
    assert got["quadros"] == 1 and got["lidos"] == 1 and "tab" not in KF.to_readings(search)
    # tela pequena (a grade): o replay não olha
    tile = search._feed((10, 180, 626, 352), 0.0)
    search._look_tab(tile, 104.5, np.zeros((1080, 1920, 3), np.uint8))
    assert search.replay.frames == 1
    # live em grade com uma tela maximizada de passagem: nem olha, nem vai para as leituras
    tile.frames, full.frames = 100, 3
    search._look_tab(full, 105.0, _frame(C9_REPLAY))
    assert search.replay.frames == 1 and "replay" not in KF.to_readings(search)
