"""A conferência do fim da análise (``conferencia``): a tabela das regras, o registro das contas, os links, a ordem,
as marcas do envio e o ``alertas.json``. Os vídeos e os nomes são inventados.

A conferência só marca: o teste da pureza guarda que nada dos rounds muda (``killfeed.cap_kills`` continua o último
passo das kills)."""

from __future__ import annotations

import dataclasses
import inspect
import json
import pickle
import re
from pathlib import Path

import pytest

from r6rounds import conferencia as C
from r6rounds import killfeed as KF
from r6rounds.conferencia import CONFERIR, DUVIDA, SABER, Alerta
from r6rounds.inicio_round import map_links
from r6rounds.momentos import DEATH, KILL, PLANT, Moment
from r6rounds.report import sheet_rows
from r6rounds.rounds import MatchMap, RoundEvent, ScoreObs
from r6rounds.video import VideoSource

VIDEO = "abcDEF_123-"
LINK = re.compile(r"https://www\.youtube\.com/watch\?v=[A-Za-z0-9_-]{11}&t=([1-9]\d*)s")

# Os ids do desenho, com o nível de cada um. Subir para "?" só com a palavra do analista; o ``nick_de_outro_time`` nasceu
# "conferir" e desceu na medição do fechamento (23 rounds de treino, nenhum com erro de kill); ``lance_sem_hora`` e
# ``plant_sem_hora`` nasceram "só para saber" e subiram para "conferir" na medição de 29/12 (13 rounds, 12 acertados à mão)
NASCEM = {
    DUVIDA: ("wl_nao_lido bomb_nao_vista kills_nao_lidas kills_faltam kills_sobram kills_cortadas objetivo_sem_autor "
             "personagem_nao_lido ban_nao_lido bomb_de_outro_mapa"),
    CONFERIR: ("wl_a_conferir mapa_incompleto tab_discorda comeco_nao_visto trecho_sem_leitura tk_deles_na_abertura "
               "objetivo_replay_discorda aviso_do_video ban_poucas_leituras lado_nao_lido kill_depois_de_morto "
               "mesmo_adversario_2x seis_mortes_deles linha_do_mesmo_time relogio_impossivel "
               "nomes_demais morte_so_pelos_icones duelo_nao_lido duelo_fora_da_ordem duelo_saiu_antes "
               "objetivo_contra_o_icone plant_cedo autor_morto_antes personagem_banido cadeado_das_bombs "
               "lance_sem_hora plant_sem_hora relogio_contra_o_video link_no_round_de_antes duelo_de_prova_fraca "
               "objetivo_contra_os_lances ban_revelacao_discorda ban_operador_desconhecido kill_fraca_fileira_vaga "
               "releitura_kills releitura_morte releitura_duelo releitura_tk releitura_nao_feita "
               "plant_longe_do_fim wl_contra_as_mortes personagem_contra_o_cartao"),
    SABER: ("lance_sem_adversario mortes_pela_conta round_refeito bomb_pelo_cadeado "
            "kill_fraca_completada kill_fraca_emendada kill_fraca_uma_tela kill_fraca_pela_linha kill_fraca_renascida "
            "nick_de_outro_time releitura_corrigiu"),
}
CANDIDATAS = ("kill_depois_de_morto mesmo_adversario_2x seis_mortes_deles linha_do_mesmo_time relogio_impossivel "
              "morte_so_pelos_icones releitura_kills releitura_morte "
              "kill_fraca_completada kill_fraca_emendada kill_fraca_uma_tela kill_fraca_pela_linha "
              "kill_fraca_renascida kill_fraca_fileira_vaga objetivo_contra_o_icone objetivo_contra_os_lances autor_morto_antes "
              "personagem_banido personagem_contra_o_cartao").split()


def _round(n, t, result="W", **more):
    """O round ``n`` com o banner em ``t`` (None = banner não achado)."""
    if t is None:
        return RoundEvent(0.0, 0.0, n, result, "placar", 0.5, placeholder=True, **more)
    return RoundEvent(t, t + 2.0, n, result, "texto", 0.9, **more)


def _match(rounds, number=1, name="Villa", screens=()):
    """Um mapa com os rounds dados e as telas "ROUND N" (N, segundo), que dizem onde cada round começa."""
    scores = [ScoreObs(t + d, 0, 0, tile=tile, kind="intro") for _, t in screens for d, tile in ((0.0, 0), (0.5, 1))]
    return MatchMap(number, list(rounds), name, intro_rounds={n for n, _ in screens},
                    intro_times={n: t + 0.5 for n, t in screens}, scores=scores)


def _source(video_id=VIDEO):
    return VideoSource(path=Path("v.mp4"), title="Fulanos 6/22", video_id=video_id, date="2025-06-22")


def _kills():
    """Um round com tudo o que a conferência não pode mudar: kills, mortes, eventos, 1º duelo, objetivo e lances."""
    events = [KF.FeedEvent(410.0, "kill", "Atom", 1, 2), KF.FeedEvent(431.0, "morte", "Kason", 1, 3)]
    moments = [Moment("Atom", KILL, "2:20", 410.0, "", "Fulano.XYZ"), Moment("Kason", DEATH, "1:59", 431.0, "", "?"),
               Moment("Atom", PLANT, "0:41", 470.0)]
    return KF.RoundKills({"Atom": 1}, {"Kason"}, events, objective=("Atom", "plant"), moments=moments)


def _video():
    """Dois mapas. No primeiro, o round 1 é de antes da gravação, o 2 tem as kills lidas, o 3 ficou sem W/L com o banner
    achado e o 4 sem W/L e sem banner."""
    villa = _match([_round(1, None, "?", before_recording=True),
                    _round(2, 300.0, kills=_kills(), bomb="(Villa) Aviator / Games", picks={"Atom": "mir", "GMZ": "?"},
                           notes=["observação do round"], side="ATK"),
                    _round(3, 520.0, "?"), _round(4, None, "?"), _round(5, 990.0, "L")],
                   screens=[(3, 313.0), (4, 533.0), (5, 770.0)])
    bank = _match([_round(1, 1400.0, "W"), _round(2, 1620.0, "W")], number=2, name="Bank", screens=[(2, 1413.0)])
    return [villa, bank]


# --------------------------------------------------------------------------
# A tabela das regras
# --------------------------------------------------------------------------

def test_the_table_has_every_rule_of_the_design_with_its_birth_level():
    wanted = {regra: nivel for nivel, ids in NASCEM.items() for regra in ids.split()}
    assert len(wanted) == 63 and set(C.REGRAS) == set(wanted)
    assert {regra: r.nivel for regra, r in C.REGRAS.items()} == wanted
    assert sorted(regra for regra, r in C.REGRAS.items() if r.pode_subir) == sorted(CANDIDATAS)


def test_the_shape_of_every_rule():
    marks = {C.RESULT, C.BOMB, C.KILLS, C.OBJ, C.PICK}
    for regra, r in C.REGRAS.items():
        assert isinstance(r, C.Regra) and tuple(r) == (r.nivel, r.campos, r.pode_subir), regra
        assert re.fullmatch(r"[a-z0-9_]+", regra), regra
        assert r.nivel in C.NIVEIS and isinstance(r.campos, tuple) and set(r.campos) <= marks, regra
        assert r.pode_subir in (True, False), regra
        assert C.CELULAS[regra] and C.GRUPOS[regra] in (1, 2, 3, 4), regra
    assert set(C.CELULAS) == set(C.GRUPOS) == set(C.ORDEM) == set(C.REGRAS)
    assert list(C.ORDEM) == list(C.REGRAS) and sorted(C.ORDEM.values()) == list(range(len(C.REGRAS)))
    assert C.do_grupo(2) == ("bomb_de_outro_mapa",) and C.do_grupo(1, 2, 3, 4) == tuple(C.REGRAS)
    assert C.NIVEIS == ("?", "conferir", "saber")
    assert (C.RESULT, C.BOMB, C.KILLS, C.OBJ, C.pick("Atom")) == ("result", "bomb", "kills", "obj", "pick:Atom")


def test_the_locks_that_do_not_depend_on_measuring():
    """Nenhum "?" novo em W/L nem em 1º duelo, o cadeado nunca troca nem apaga, e regra nova nasce "conferir" ou
    "só para saber": só a bomb que não é do mapa nasce "?"."""
    for regra, r in C.REGRAS.items():
        locked = (C.RESULT in r.campos or C.CELULAS[regra] == "1º duelo" or regra.startswith("duelo_")
                  or regra in ("cadeado_das_bombs", "bomb_pelo_cadeado") or C.GRUPOS[regra] != 4)
        assert not (locked and r.pode_subir), regra
        assert not (r.pode_subir and not r.campos), regra           # (quem pode subir diz que célula apagaria)
        if C.GRUPOS[regra] >= 3:
            assert r.nivel != DUVIDA, regra
    assert [regra for regra in C.do_grupo(2, 3, 4) if C.REGRAS[regra].nivel == DUVIDA] == ["bomb_de_outro_mapa"]
    assert [regra for regra, r in C.REGRAS.items() if C.RESULT in r.campos] == ["wl_nao_lido"]


# --------------------------------------------------------------------------
# O registro das contas
# --------------------------------------------------------------------------

@pytest.fixture
def contas(monkeypatch):
    """As contas registradas só neste teste: começa vazio e volta ao que era."""
    monkeypatch.setattr(C, "_CONTAS", {})
    return C._CONTAS


def test_a_rule_outside_the_table_or_registered_twice_is_an_error(contas):
    with pytest.raises(KeyError):
        C.conta("regra_que_nao_existe")(lambda v: ())
    with pytest.raises(ValueError):
        C.conta()
    C.conta("plant_cedo")(lambda v: ())
    with pytest.raises(ValueError):
        C.conta("plant_sem_hora", "plant_cedo")(lambda v: ())
    assert C.registradas() == ("plant_cedo",)                         # (a que deu erro não registrou nem a outra)


def test_a_rule_without_a_registered_count_does_not_light_up(contas):
    assert C.conferir(_video(), _source()) == []


def test_the_example_rule_is_registered_and_the_new_counts_are_loaded():
    from r6rounds import conferencia_contas

    assert "wl_nao_lido" in C.registradas()
    assert conferencia_contas.conta is C.conta and set(C.registradas()) <= set(C.REGRAS)
    assert all(callable(f) for f in C._CONTAS.values())


def test_one_function_may_serve_several_rules_and_runs_once(contas):
    calls = []

    @C.conta("kill_fraca_completada", "kill_fraca_emendada")
    def _fracas(v):
        calls.append(1)
        r = v.rounds()[0]
        yield v.alerta("kill_fraca_emendada", r, motivo="Kill do Atom às 6:50 emendada.")
        yield v.alerta("kill_fraca_completada", r, motivo="Kill do Atom às 6:50 completada.")

    found = C.conferir(_video(), _source(), estrito=True)
    assert [a.regra for a in found] == ["kill_fraca_completada", "kill_fraca_emendada"] and calls == [1]
    assert [a.regra for a in C.conferir(_video(), _source(), regras=["kill_fraca_emendada"])] == ["kill_fraca_emendada"]
    assert C.conferir(_video(), _source(), regras=["plant_cedo"]) == [] and len(calls) == 2


def test_the_note_of_the_whole_video_reaches_the_counts(contas):
    C.conta("aviso_do_video")(lambda v: [v.alerta("aviso_do_video", motivo=v.kills_note)] if v.kills_note else [])
    assert C.conferir(_video(), _source(), estrito=True) == []
    found = C.conferir(_video(), _source(), kills_note="Fulano sem nenhuma kill lida em 24 rounds.", estrito=True)
    assert [(a.regra, a.mapa, a.round, a.motivo) for a in found] == [
        ("aviso_do_video", 0, 0, "Fulano sem nenhuma kill lida em 24 rounds.")]


def test_a_count_that_fails_does_not_bring_the_analysis_down(contas):
    @C.conta("plant_cedo")
    def _quebrada(v):
        yield v.alerta("plant_cedo", v.rounds()[0], motivo="Plant aos 2:52 de relógio.")
        raise RuntimeError("defeito da conta")

    @C.conta("plant_sem_hora")
    def _boa(v):
        yield v.alerta("plant_sem_hora", v.rounds()[0], motivo="Plant do Atom sem a hora lida.")

    assert [a.regra for a in C.conferir(_video(), _source())] == ["plant_sem_hora"]
    with pytest.raises(RuntimeError):
        C.conferir(_video(), _source(), estrito=True)


def test_a_count_that_fails_goes_to_the_log_of_whoever_asks(contas):
    """A conta com defeito sumia calada da aba "Alertas": a análise passa o log dela, e a linha diz qual conta foi e o
    erro. O log que também dá erro não derruba nada."""
    @C.conta("plant_cedo", "plant_sem_hora")
    def _quebrada(v):
        yield v.alerta("plant_cedo", v.rounds()[0], motivo="Plant aos 2:52 de relógio.")
        raise RuntimeError("defeito da conta")

    C.conta("wl_nao_lido")(lambda v: [])
    linhas = []
    assert C.conferir(_video(), _source(), log=linhas.append) == []
    assert linhas == ["Alertas: a conta de plant_cedo e plant_sem_hora deu erro e os alertas dela não saíram "
                      "(RuntimeError: defeito da conta). O resto da análise não muda."]

    def fechado(linha):
        raise OSError("log fechado")

    assert C.conferir(_video(), _source(), log=fechado) == []
    with pytest.raises(RuntimeError):                                 # (no modo estrito o erro aparece, sem log)
        C.conferir(_video(), _source(), log=linhas.append, estrito=True)
    assert len(linhas) == 1


def test_a_count_cannot_raise_a_level_above_the_table_nor_answer_for_another_rule(contas):
    @C.conta("plant_cedo")
    def _sobe(v):
        r = v.rounds()[0]
        yield v.alerta("plant_cedo", r, motivo="Plant cedo.", nivel=DUVIDA, campos=(C.OBJ,))
        yield v.alerta("plant_cedo", r, motivo="Plant cedo, só para saber.", nivel=SABER, jogador="Atom")

    found = C.conferir(_video(), _source())
    assert [a.nivel for a in found] == [CONFERIR, SABER] and C.marcas(found) == {}
    with pytest.raises(ValueError):
        C.conferir(_video(), _source(), estrito=True)

    C._CONTAS.clear()
    C.conta("plant_cedo")(lambda v: [v.alerta("plant_sem_hora", v.rounds()[0], motivo="De outra regra.")])
    assert C.conferir(_video(), _source()) == []
    with pytest.raises(ValueError):
        C.conferir(_video(), _source(), estrito=True)

    C._CONTAS.clear()
    C.conta("plant_cedo")(lambda v: [v.alerta("plant_cedo", v.rounds()[0], motivo=" ")])
    with pytest.raises(ValueError):                                   # (nenhum alerta sem motivo)
        C.conferir(_video(), _source(), estrito=True)


TORTOS = [("motivo", None), ("round", None), ("round", "3"), ("jogador", None), ("t", "12"), ("t", float("nan")), ("mapa", None),
          ("mapa", "1"), ("filhos", None), ("filhos", ((1,),)), ("filhos", ((1, "12", ""),)), ("campos", None),
          ("campos", (None,)), ("link", None), ("leu", 7), ("celula", None), ("mapa_nome", None)]


@pytest.mark.parametrize("campo, valor", TORTOS, ids=[f"{campo}={valor!r}" for campo, valor in TORTOS])
def test_an_alert_with_a_field_of_the_wrong_type_does_not_bring_the_analysis_down(contas, campo, valor):
    """A ordem dos alertas compara round, jogador, hora e motivo, e é feita fora da guarda das contas: um campo com o
    tipo errado quebrava ``conferir`` no modo solto, e a análise acabava sem gravar os arquivos. As marcas do envio
    (``marcas``) e o ``alertas.json`` também contam com os tipos."""
    @C.conta("plant_cedo")
    def _torta(v):
        r = v.rounds()[0]
        yield v.alerta("plant_cedo", r, motivo="Plant aos 2:52 de relógio.")
        yield dataclasses.replace(v.alerta("plant_cedo", r, motivo="Outro plant cedo."), **{campo: valor})

    @C.conta("plant_sem_hora")
    def _boa(v):
        yield v.alerta("plant_sem_hora", v.rounds()[0], motivo="Plant do Atom sem a hora lida.")

    found = C.conferir(_video(), _source())
    assert [a.regra for a in found] == ["plant_sem_hora"]             # a regra da conta com defeito não acende
    with pytest.raises(ValueError):
        C.conferir(_video(), _source(), estrito=True)


def test_the_numbers_of_an_alert_are_plain_ones(contas, tmp_path):
    """A hora que vem de uma conta com numpy não entra no JSON (``float32``), e o inteiro do numpy também não: o alerta
    sai da conferência com ``int`` e ``float`` puros, e o ``alertas.json`` grava."""
    import numpy as np

    @C.conta("plant_cedo")
    def _do_numpy(v):
        r = v.rounds()[0]
        a = v.alerta("plant_cedo", r, motivo="Plant aos 2:52 de relógio.")
        yield dataclasses.replace(a, t=np.float32(12.5), round=np.int64(1), mapa=np.int64(a.mapa),
                                  filhos=((np.int64(1), np.float32(12.5), ""), (2, None, "")))

    (a,) = C.conferir(_video(), _source(), estrito=True)
    assert (type(a.t), a.t, type(a.round), a.round, type(a.mapa)) == (float, 12.5, int, 1, int)
    assert a.filhos == ((1, 12.5, ""), (2, None, "")) and [type(x) for x in a.filhos[0]] == [int, float, str]
    C.gravar(tmp_path, [a], _source())
    assert C.ler(tmp_path) == [a]


# --------------------------------------------------------------------------
# A regra de exemplo
# --------------------------------------------------------------------------

def test_wl_not_read_lights_up_on_every_question_mark_and_only_on_them():
    found = C.conferir(_video(), _source(), regras=["wl_nao_lido"], estrito=True)
    assert [(a.mapa, a.mapa_nome, a.round) for a in found] == [(1, "Villa", 1), (1, "Villa", 3), (1, "Villa", 4)]
    for a in found:
        assert (a.regra, a.nivel, a.celula, a.campos, a.leu, a.jogador, a.filhos) == (
            "wl_nao_lido", DUVIDA, "W/L", ("result",), "?", "", ())
        assert a.motivo.startswith("W/L não lido: ") and a.motivo.endswith(".")
    antes, banner, sem_banner = found
    # com o banner: o fim do round, 3 s antes; sem ele: o começo do round; antes da gravação: nada para abrir
    assert (banner.t, banner.link) == (520.0, f"https://www.youtube.com/watch?v={VIDEO}&t=517s")
    assert (sem_banner.t, sem_banner.link) == (532.0, f"https://www.youtube.com/watch?v={VIDEO}&t=532s")
    assert (antes.t, antes.link) == (None, "")
    assert "banner do fim do round não foi achado" in sem_banner.motivo and "antes de a gravação" in antes.motivo
    assert len({a.motivo for a in found}) == 3
    assert C.marcas(found) == {(1, 1): frozenset({"result"}), (1, 3): frozenset({"result"}),
                               (1, 4): frozenset({"result"})}


def test_wl_read_does_not_light_up():
    maps = [_match([_round(1, 300.0, "W"), _round(2, 520.0, "L"), _round(3, None, "W")])]
    assert C.conferir(maps, _source(), regras=["wl_nao_lido"], estrito=True) == []
    assert C.conferir([], _source(), estrito=True) == [] and C.conferir([], None, estrito=True) == []


def test_a_video_from_a_file_has_no_link_and_keeps_the_time():
    found = C.conferir(_video(), _source(video_id=None), regras=["wl_nao_lido"], estrito=True)
    assert [(a.t, a.link) for a in found] == [(None, ""), (520.0, ""), (532.0, "")]
    assert [(a.t, a.link) for a in C.conferir(_video(), None, regras=["wl_nao_lido"])] == [(None, ""), (520.0, ""), (532.0, "")]


# --------------------------------------------------------------------------
# Os links
# --------------------------------------------------------------------------

def test_no_link_opens_before_one_second():
    source = _source()
    assert C.link(source, 0.0) == C.link(source, -4.0) == C.link(source, 0.99) == f"https://www.youtube.com/watch?v={VIDEO}&t=1s"
    assert C.link(source, 1.0).endswith("&t=1s") and C.link(source, 3725.9).endswith("&t=3725s")
    assert C.link(source, None) == C.link(None, 50.0) == C.link(_source(video_id=None), 50.0) == ""
    for seconds in (-10.0, 0.0, 0.5, 1.0, 2.0, 59.9, 7200.0):
        assert int(LINK.fullmatch(C.link(source, seconds)).group(1)) >= 1


def test_the_points_of_the_video():
    maps = _video()
    v = C.Video(maps, _source())
    villa, bank = maps
    antes, r2, r3, r4, r5 = v.rounds(villa)
    b1, b2 = v.rounds(bank)
    url = f"https://www.youtube.com/watch?v={VIDEO}&t=%ds"
    assert [(r.match.number, r.n) for r in v.rounds()] == [(1, 1), (1, 2), (1, 3), (1, 4), (1, 5), (2, 1), (2, 2)]
    # lance: 5 s antes, com o piso
    assert v.lance(410.0) == (410.0, url % 405) and v.lance(3.0) == (3.0, url % 1) and v.lance(None) == (None, "")
    # round: o começo dele (o mesmo segundo do "Link do round" da planilha, menos o piso)
    assert v.inicio(r3) == (312.0, url % 312) and v.inicio(r2) == (0.0, url % 1) and v.inicio(antes) == (None, "")
    assert v.inicio_s(villa, 4) == 532.0 and v.inicio_s(villa, 1) is None
    sheet = map_links(maps, _source())
    assert [v.inicio(r).link for r in v.rounds()] == [sheet[r.match.number, r.n].replace("&t=0s", "&t=1s") for r in v.rounds()]
    # fim: 3 s antes do banner; sem banner, o começo do round
    assert v.fim(r5) == (990.0, url % 987) and v.fim(r4) == v.inicio(r4) == (532.0, url % 532) and v.fim(antes) == (None, "")
    # plant: 10 s antes do plant (o dos lances do round, ou a hora dada)
    assert v.plant(r2) == (470.0, url % 460) and v.plant(r2, 480.0) == (480.0, url % 470)
    # ... na desativação, e sem a hora do plant, 25 s antes do fim do round
    r2.rk.objective = ("Atom", "defuse")
    assert v.plant(r2) == (300.0, url % 275) and v.plant(r5) == (990.0, url % 965) and v.plant(r4) == v.inicio(r4)
    assert v.plant(r2, 480.0) == (480.0, url % 470)
    # mapa: o primeiro round do mapa que está no vídeo
    assert v.mapa(villa) == v.inicio(r2) and v.mapa(bank) == v.inicio(b1) == (1040.0, url % 1040)
    assert v.mapa(_match([_round(1, None, before_recording=True)], number=3)) == (None, "")
    assert v.nome(villa) == "Villa" and v.nome(_match([], number=3, name=None)) == "Mapa 3"
    assert v.filho(r3) == (3, 312.0, url % 312) and v.filho(r5, v.fim(r5)) == (5, 990.0, url % 987)


def test_the_round_gives_the_kills_and_the_moments():
    v = C.Video(_video(), _source())
    antes, r2, r3 = v.rounds()[:3]
    assert r2.rk is r2.ev.kills and r3.rk is None and r2.no_video and not antes.no_video
    assert [(m.who, m.kind, m.clock, m.t, m.opponent) for m in r2.lances] == [
        ("Atom", "kill", "2:20", 410.0, "Fulano.XYZ"), ("Kason", "morreu", "1:59", 431.0, "?"), ("Atom", "plant", "0:41", 470.0, "")]
    assert r3.lances == [] and antes.lances == []


def test_the_alert_takes_level_marks_and_cell_from_the_table():
    maps = _video()
    v = C.Video(maps, _source())
    r = v.rounds()[2]
    a = v.alerta("personagem_nao_lido", r, jogador="GMZ", leu="?", motivo="Personagem não lido: GMZ (r3).")
    assert a == Alerta("personagem_nao_lido", DUVIDA, 1, "Villa", 3, "Personagem", ("pick:GMZ",), "GMZ", "?",
                       "Personagem não lido: GMZ (r3).", 312.0, f"https://www.youtube.com/watch?v={VIDEO}&t=312s", ())
    assert v.alerta("personagem_nao_lido", r, motivo="Sem o jogador, sem a marca.").campos == ()
    do_mapa = v.alerta("lado_nao_lido", match=maps[1], motivo="Lado não lido nos rounds 1 a 6.",
                       filhos=[v.filho(x) for x in v.rounds(maps[1])])
    assert (do_mapa.mapa, do_mapa.mapa_nome, do_mapa.round, do_mapa.nivel, do_mapa.celula) == (2, "Bank", 0, CONFERIR, "Lado")
    assert (do_mapa.t, do_mapa.filhos) == (1040.0, ((1, 1040.0, f"https://www.youtube.com/watch?v={VIDEO}&t=1040s"),
                                                   (2, 1412.0, f"https://www.youtube.com/watch?v={VIDEO}&t=1412s")))
    do_video = v.alerta("aviso_do_video", motivo="Hotancold sem nenhuma kill lida em 24 rounds.", em=v.mapa(maps[0]))
    assert (do_video.mapa, do_video.mapa_nome, do_video.round, do_video.link) == (
        0, "", 0, f"https://www.youtube.com/watch?v={VIDEO}&t=1s")
    outro = v.alerta("plant_cedo", r, motivo="x", nivel=SABER, celula="Plant", campos=[C.OBJ])
    assert (outro.nivel, outro.celula, outro.campos) == (SABER, "Plant", ("obj",))
    with pytest.raises(dataclasses.FrozenInstanceError):
        a.nivel = SABER
    with pytest.raises(KeyError):
        v.alerta("regra_que_nao_existe", r, motivo="x")


# --------------------------------------------------------------------------
# A conferência: ordem e pureza
# --------------------------------------------------------------------------

def test_the_order_is_the_one_he_fills_the_sheet_in(contas):
    """Os mapas na ordem do vídeo, o que é do mapa antes dos rounds, os rounds em ordem, e em cada round "?" antes de
    conferir antes de só para saber; no empate, a ordem da tabela."""
    @C.conta("round_refeito", "plant_cedo", "bomb_nao_vista", "wl_nao_lido", "lado_nao_lido", "aviso_do_video",
             "kills_faltam")
    def _todas(v):
        r = {(x.match.number, x.n): x for x in v.rounds()}
        yield v.alerta("round_refeito", r[2, 2], motivo="a")
        yield v.alerta("plant_cedo", r[1, 3], motivo="b")
        yield v.alerta("lado_nao_lido", match=r[2, 1].match, motivo="c")
        yield v.alerta("round_refeito", r[1, 3], motivo="d")
        yield v.alerta("kills_faltam", r[1, 3], motivo="e")
        yield v.alerta("bomb_nao_vista", r[1, 3], motivo="f")
        yield v.alerta("wl_nao_lido", r[1, 5], motivo="g")
        yield v.alerta("wl_nao_lido", r[1, 3], motivo="h")
        yield v.alerta("plant_cedo", r[1, 2], motivo="i")
        yield v.alerta("aviso_do_video", motivo="j")

    maps = _video()
    found = C.conferir(maps, _source(), estrito=True)
    assert "".join(a.motivo for a in found) == "jihfebdgca"
    assert [a.motivo for a in C.conferir(maps[::-1], _source(), estrito=True)][:4] == ["j", "c", "a", "i"]


def test_checking_changes_nothing_and_gives_the_same_list_twice():
    """A pureza: kills, mortes, eventos, W/L, bomb, 1º duelo, objetivo, personagens e notas iguais antes e depois."""
    maps, source = _video(), _source()
    before, source_before = pickle.dumps(maps), pickle.dumps(source)
    kept = [(ev.result, ev.bomb, dict(ev.picks), list(ev.notes), ev.side, ev.kills and (
        dict(ev.kills.kills), set(ev.kills.died), list(ev.kills.events), ev.kills.objective, ev.kills.opening,
        list(ev.kills.moments))) for m in maps for ev in m.rounds]
    first = C.conferir(maps, source, estrito=True)
    second = C.conferir(maps, source, estrito=True)
    assert first and first == second and C.conferir(maps, source) == first
    assert pickle.dumps(maps) == before and pickle.dumps(source) == source_before
    assert kept == [(ev.result, ev.bomb, dict(ev.picks), list(ev.notes), ev.side, ev.kills and (
        dict(ev.kills.kills), set(ev.kills.died), list(ev.kills.events), ev.kills.objective, ev.kills.opening,
        list(ev.kills.moments))) for m in maps for ev in m.rounds]
    # os pontos do vídeo e o molde também só leem
    v = C.Video(maps, source)
    for r in v.rounds():
        v.inicio(r), v.fim(r), v.plant(r), v.mapa(r.match), r.lances, v.alerta("plant_cedo", r, motivo="x")
    assert pickle.dumps(maps) == before


# --------------------------------------------------------------------------
# As marcas do envio e a chave do "Já vi"
# --------------------------------------------------------------------------

def test_only_the_question_mark_level_marks_the_upload():
    found = [Alerta("kills_faltam", DUVIDA, 1, "Villa", 3, "Kills", ("kills",)),
             Alerta("bomb_nao_vista", DUVIDA, 1, "Villa", 3, "Bomb", ("bomb",)),
             Alerta("kill_depois_de_morto", CONFERIR, 1, "Villa", 4, "Kills", ("kills",)),
             Alerta("kill_fraca_uma_tela", SABER, 1, "Villa", 5, "Kills", ("kills",)),
             Alerta("ban_nao_lido", DUVIDA, 1, "Villa", 0, "Bans"),
             Alerta("objetivo_sem_autor", DUVIDA, 2, "Bank", 3, "Objetivo", ("obj",)),
             # o agrupado por mapa marca os rounds dos filhos (um alerta por jogador)
             Alerta("personagem_nao_lido", DUVIDA, 2, "Bank", 0, "Personagem", ("pick:Atom",), "Atom",
                    filhos=((3, 50.0, ""), (7, None, ""))),
             Alerta("personagem_nao_lido", DUVIDA, 2, "Bank", 0, "Personagem", ("pick:GMZ",), "GMZ", filhos=((7, None, ""),))]
    assert C.marcas(found) == {(1, 3): frozenset({"kills", "bomb"}), (2, 3): frozenset({"obj", "pick:Atom"}),
                               (2, 7): frozenset({"pick:Atom", "pick:GMZ"})}
    assert C.marcas([]) == C.marcas(None) == {}
    assert all(isinstance(v, frozenset) for v in C.marcas(found).values())


def test_the_key_of_an_alert():
    a = Alerta("personagem_nao_lido", DUVIDA, 2, "Bank", 7, "Personagem", ("pick:Atom",), "Atom", "?", "motivo", 50.0, "link")
    assert C.chave(a) == "personagem_nao_lido|2|7|Personagem|Atom"
    assert C.chave(Alerta("aviso_do_video", CONFERIR)) == "aviso_do_video|0|0||"
    # a mesma dúvida numa análise refeita (outra hora, outro texto) tem a mesma chave
    assert C.chave(dataclasses.replace(a, motivo="outro texto", t=51.0, link="", leu="", nivel=CONFERIR)) == C.chave(a)


# --------------------------------------------------------------------------
# alertas.json e o bloco do resultado.txt
# --------------------------------------------------------------------------

def _alertas():
    link = f"https://www.youtube.com/watch?v={VIDEO}&t=517s"
    return [Alerta("aviso_do_video", CONFERIR, celula="Kills", motivo="Fulano sem nenhuma kill lida em 24 rounds."),
            Alerta("personagem_nao_lido", DUVIDA, 1, "Villa", 0, "Personagem", ("pick:Atom",), "Atom", "?",
                   "Personagem não lido: Atom (r3, r7).", 312.0, link, ((3, 312, link), (7, None, ""))),
            Alerta("wl_nao_lido", DUVIDA, 1, "Villa", 2, "W/L", ("result",), "", "?", "W/L não lido: o placar não decidiu.",
                   520.0, link),
            Alerta("lance_sem_hora", SABER, 2, "Bank", 0, "Relógio", motivo="3 lances sem a hora lida (r4, r9, r9).", t=1040)]


def test_saving_and_reading_give_the_same_list(tmp_path):
    found = _alertas()
    path = C.gravar(tmp_path / "live", found, _source())
    assert path == tmp_path / "live" / "alertas.json" == tmp_path / "live" / C.ARQUIVO
    assert C.ler(tmp_path / "live") == found and C.ler(str(tmp_path / "live")) == found
    read = C.ler(tmp_path / "live")
    assert all(isinstance(a.campos, tuple) and isinstance(a.filhos, tuple) for a in read)
    assert read[1].filhos == ((3, 312.0, found[1].link), (7, None, ""))
    assert [p.name for p in (tmp_path / "live").iterdir()] == ["alertas.json"]
    # gravar de novo troca tudo (o vídeo refeito)
    C.gravar(tmp_path / "live", found[:1], _source())
    assert C.ler(tmp_path / "live") == found[:1]
    C.gravar(tmp_path / "live", [], None)
    assert C.ler(tmp_path / "live") == [] and C.video_gravado(tmp_path / "live") == {"id": "", "titulo": ""}


def test_what_goes_into_the_file(tmp_path):
    C.gravar(tmp_path, _alertas(), _source())
    data = json.loads((tmp_path / C.ARQUIVO).read_text(encoding="utf-8"))
    from r6rounds import __version__

    assert list(data) == ["formato", "versao", "video", "alertas"]
    assert (data["formato"], data["versao"], data["video"]) == (1, __version__, {"id": VIDEO, "titulo": "Fulanos 6/22"})
    assert list(data["alertas"][0]) == [f.name for f in dataclasses.fields(Alerta)] == [
        "regra", "nivel", "mapa", "mapa_nome", "round", "celula", "campos", "jogador", "leu", "motivo", "t", "link", "filhos"]
    assert C.video_gravado(tmp_path) == {"id": VIDEO, "titulo": "Fulanos 6/22"}
    assert "v.mp4" not in (tmp_path / C.ARQUIVO).read_text(encoding="utf-8")       # (nada do caminho do vídeo)


def test_a_folder_without_the_file_reads_as_none(tmp_path):
    assert C.ler(tmp_path) is None and C.ler(tmp_path / "não existe") is None and C.video_gravado(tmp_path) == {}
    (tmp_path / C.ARQUIVO).write_text("{ isto não é json", encoding="utf-8")
    assert C.ler(tmp_path) is None
    (tmp_path / C.ARQUIVO).write_text('["uma lista"]', encoding="utf-8")
    assert C.ler(tmp_path) is None and C.video_gravado(tmp_path) == {}


def test_a_file_of_another_version_is_still_read(tmp_path):
    """Campo que esta versão não conhece é ignorado, o que falta fica vazio, e a regra que ela não tem aparece assim mesmo."""
    data = {"formato": 2, "versao": "9.9.9", "video": {"id": VIDEO}, "novo": 1, "alertas": [
        {"regra": "regra_do_futuro", "nivel": "?", "mapa": 1, "round": 3, "motivo": "Texto.", "campo_novo": [1, 2],
         "campos": ["kills"], "filhos": [[3, 10, "x", "a mais"], "estragado"]},
        {"regra": "wl_nao_lido", "nivel": "nível que não existe", "mapa": "1", "t": "cedo"},
        {"sem": "regra"}, "estragado"]}
    (tmp_path / C.ARQUIVO).write_text(json.dumps(data), encoding="utf-8")
    assert C.ler(tmp_path) == [
        Alerta("regra_do_futuro", DUVIDA, 1, "", 3, "", ("kills",), motivo="Texto.", filhos=((3, 10.0, "x"),)),
        Alerta("wl_nao_lido", CONFERIR)]
    assert C.video_gravado(tmp_path) == {"id": VIDEO, "titulo": ""}
    assert C.marcas(C.ler(tmp_path)) == {(1, 3): frozenset({"kills"})}
    assert C.texto(C.ler(tmp_path)).count("\n") == 2


def test_the_block_of_the_result_file():
    assert C.texto([]) == C.texto(None) == "Alertas: nenhum."
    lines = C.texto(_alertas()).splitlines()
    link = f"https://www.youtube.com/watch?v={VIDEO}&t=517s"
    assert lines == [
        'Alertas (2 com "?", 1 para conferir, 1 só para saber):',
        "  Kills [conferir]: Fulano sem nenhuma kill lida em 24 rounds.",
        f'  Villa, Personagem ["?"]: Personagem não lido: Atom (r3, r7).  ({link})',
        f'  Villa, round 2, W/L ["?"]: W/L não lido: o placar não decidiu.  ({link})',
        "  Bank, Relógio [só para saber]: 3 lances sem a hora lida (r4, r9, r9).  (em 17:20)"]
    assert C.resumo(_alertas()[:1]) == "1 para conferir" and C.resumo([]) == ""


def test_no_text_of_the_check_looks_like_a_kill_doubt_of_the_upload():
    """O texto dos alertas nunca pode virar "?" pela regex do envio (``oficial._UNSURE_RE``)."""
    from r6rounds.oficial import _UNSURE_RE

    found = C.conferir(_video(), _source(), estrito=True)
    assert found
    for text in [a.motivo for a in found] + [C.texto(found), C.texto([]), *C.CELULAS.values(), *C.NOME_DO_NIVEL.values()]:
        assert not _UNSURE_RE.search(text), text
    for a in found:
        assert a.motivo.strip() and (a.link == "" or LINK.fullmatch(a.link)), a


# --------------------------------------------------------------------------
# O resto do contrato: os campos novos, todos com padrão e no fim
# --------------------------------------------------------------------------

def test_the_new_fields_of_the_contract_have_defaults_and_come_last():
    from r6rounds import oficial
    from r6rounds.job import JobResult
    from r6rounds.oficial_envio import Item
    from r6rounds.report import SheetRow

    assert SheetRow._fields[-1] == "doubts" and SheetRow._field_defaults["doubts"] == ()
    assert SheetRow(1, "Bank", "W", "Fulanos", None).doubts == ()
    assert [f.name for f in dataclasses.fields(JobResult)][-2:] == ["alerts", "veredito"]
    assert JobResult(_source(), [], Path("saida")).alerts is None and JobResult(_source(), [], Path("saida")).veredito is None
    assert dataclasses.fields(Item)[-1].name == "new_scrim" and Item(None).new_scrim is False
    # (depois dele, só os da 0.17.67, também no fim e com valor de sempre)
    assert [(f.name, f.default) for f in dataclasses.fields(oficial.MapPlan)][-3:] == [("fresh", ""), ("options", ()), ("same", "")]
    assert oficial.MapPlan(None, "Fulanos 07/01 Border", None, "fora").fresh == ""
    wanted = inspect.signature(oficial.plan).parameters
    assert list(wanted)[-5:] == ["marked", "fresh", "times", "places", "at_home"]
    assert all(wanted[name].default is None for name in ("times", "places", "at_home")) and wanted["marked"].default == () and wanted["fresh"].default == ()


def test_the_check_does_not_import_the_report_the_upload_or_the_window():
    """É o ``report`` que chama a conferência, nunca o contrário."""
    for module in ("conferencia", "conferencia_contas"):
        source = (Path(C.__file__).parent / f"{module}.py").read_text(encoding="utf-8")
        imported = re.findall(r"^\s*(?:from\s+\.(\w*)\s+import\s+(.+)|import\s+(.+))$", source, re.M)
        names = {name for dotted, listed, plain in imported
                 for name in ([dotted] if dotted else re.split(r"[,\s]+", listed or plain))}
        assert not names & {"report", "oficial", "oficial_envio", "oficial_rede", "oficial_relogio", "homepage", "gui",
                            "gui_oficial", "gui_relogio", "gui_alertas", "tkinter", "job"}, (module, names)


# --------------------------------------------------------------------------
# As regras dos grupos 1 a 3: o caso que acende, o que não acende e a borda de cada uma
# --------------------------------------------------------------------------

def _so(regra, maps, source=None, **more):
    """Os alertas de uma regra só, com as contas em modo estrito (o erro de uma conta derruba o teste)."""
    return C.conferir(maps, _source() if source is None else source, regras=[regra], estrito=True, **more)


def _doze(mudar=None, number=1, name="Villa", **todos):
    """Um mapa inteiro, de 12 rounds com o banner de 220 em 220 s; ``mudar``: {round: campos só dele}."""
    rounds = []
    for n in range(1, 13):
        campos = {"result": "W" if n % 2 else "L", **todos, **(mudar or {}).get(n, {})}
        rounds.append(_round(n, 220.0 * n, campos.pop("result"), **campos))
    return _match(rounds, number, name, screens=[(n, 220.0 * (n - 1) + 13.0) for n in range(2, 13)])


def _eliminacao(result, kills, t=300.0, **rk):
    """Um round acabado por eliminação (a mira na linha do tempo do placar) com essas kills lidas."""
    return _round(2, t, result, cause="kills", kills=KF.RoundKills(dict(kills), **rk))


def _com(*rounds):
    """Um mapa com o round 1 limpo e depois os dados (o 2º banner em 300 s, o começo dele em 93 s)."""
    return [_match([_round(1, 80.0), *rounds], screens=[(n, 93.0 + 220.0 * (n - 2)) for n in range(2, len(rounds) + 2)])]


def test_wl_to_check_is_the_yellow_round_with_the_result_read():
    from r6rounds.report import FIXED_NOTE, needs_review

    conflict = "linha do tempo indica L, mas 3 telas leram W: conferir"
    rounds = [_round(1, 300.0, "W", notes=[conflict]),
              _round(2, 520.0, "?", notes=[conflict]),                                    # (o "?" é da outra regra)
              _round(3, 740.0, "L", notes=["número lido como 4, corrigido para 3"]),      # o placar não confirmou
              _round(4, 960.0, "L", notes=["número lido como 5, corrigido para 4"], score_checked=True),
              _round(5, 1180.0, "W", notes=[FIXED_NOTE, "depois do remake", "bomb pelo cadeado: trancada no round 6"]),
              _round(6, 1400.0, "W", notes=["REMAKE: partida recriada com o placar"], score_checked=True),
              _round(7, 1620.0, "W")]
    found = _so("wl_a_conferir", [_match(rounds)])
    assert [(a.round, a.leu, a.nivel, a.celula, a.campos) for a in found] == [
        (1, "W", CONFERIR, "W/L", ()), (3, "L", CONFERIR, "W/L", ()), (6, "W", SABER, "W/L", ())]
    assert found[0].motivo == f"W/L lido W, a conferir: {conflict}."
    assert found[1].motivo == "W/L lido L, a conferir: número lido como 4, corrigido para 3."
    assert (found[0].t, found[0].link) == (300.0, f"https://www.youtube.com/watch?v={VIDEO}&t=297s")
    assert C.marcas(found) == {}                                       # (nunca vira "?": a trava do W/L)
    # é o mesmo round que o relatório pinta de amarelo, com a mesma conta
    assert [C.a_conferir(ev) for ev in rounds] == [needs_review(ev) for ev in rounds] == [
        True, True, True, False, False, True, False]
    assert [a.round for a in _so("wl_nao_lido", [_match(rounds)])] == [2]


def test_wl_against_one_scoreboard_that_everything_else_confirms():
    """Um placar visto de relance disse o contrário do banner lido em várias telas: com o placar dos outros rounds e a eliminação
    dizendo o mesmo que o banner, é só para saber. Faltando uma das provas, continua para conferir."""
    nota = "linha do tempo indica W, mas 3 telas leram L: conferir"
    cinco = {"Atom", "GMZ", "Hotancold", "Spiritz", "Kason"}

    def nivel(result="L", notas=(nota,), placar=True, **rk):
        (a,) = _so("wl_a_conferir", _com(_round(2, 300.0, result, notes=list(notas), score_checked=placar,
                                                kills=KF.RoundKills(**{"kills": {}, "died": set(cinco), **rk}))))
        return a.nivel, a.motivo

    assert nivel() == (SABER, f"W/L lido L. {nota}. O placar dos outros rounds e a eliminação confirmam o banner.")
    assert nivel(notas=(nota, "REMAKE: partida recriada com o placar"))[0] == SABER
    ganho = "linha do tempo indica L, mas 2 telas leram W: conferir"
    assert nivel("W", (ganho,), kills={"Atom": 4}, died={"GMZ"}, theirs=[(250.0, "morte")])[0] == SABER
    assert nivel("W", (ganho,), kills={"Atom": 4}, died={"GMZ"})[0] == CONFERIR                    # 4 kills: sem eliminação
    for mudar in ({"placar": False}, {"died": cinco - {"Atom"}}, {"not_read": True}, {"kills": {"Atom": 5}}, {"result": "W"},
                  {"notas": ("linha do tempo indica W, mas 1 telas leram L: conferir",)},
                  {"notas": (nota, "banner lido como L, mas a linha do tempo do placar indica W: conferir")}):
        got = nivel(**mudar)
        assert got[0] == CONFERIR and ", a conferir: " in got[1], mudar
    ev = _round(2, 300.0, "L", notes=[nota], score_checked=True)
    assert C.a_conferir(ev) and not C.so_placar_contra([])               # (o amarelo do relatório não muda)


def test_wl_with_only_the_remake_notice_is_just_to_know():
    """Palavra do analista (29/12): o aviso de que a partida foi recriada ali, sem mais nada, é só para saber."""
    remake = "REMAKE: o round 3 começou, a partida foi recriada com o placar 2-0 e o round 3 recomeçou (lobby no vídeo em 1:04:05)"
    rounds = [_round(1, 300.0, "W", notes=[remake], score_checked=True),
              # o placar não confirmou o W/L: continua para conferir
              _round(2, 520.0, "L", notes=[remake]),
              _round(3, 740.0, "W", notes=[remake, "depois do remake (no jogo novo: round 1)", "bomb pelo cadeado: do round 6"],
                     score_checked=True),
              # com qualquer outra dúvida no round, continua para conferir
              _round(4, 960.0, "W", notes=[remake, "linha do tempo indica L, mas 3 telas leram W: conferir"], score_checked=True),
              _round(5, 1180.0, "W", notes=[remake, "número lido como 6, corrigido para 5"]),
              _round(6, 1400.0, "L", notes=["REMAKE: a partida foi recriada aqui (o mesmo mapa recomeçou do round 1, mas o lobby "
                                            "não foi encontrado no vídeo: conferir)"], score_checked=True),
              _round(7, 1620.0, "?", notes=[remake])]                                     # (o "?" é da outra regra)
    found = _so("wl_a_conferir", [_match(rounds)])
    assert [(a.round, a.nivel) for a in found] == [
        (1, SABER), (2, CONFERIR), (3, SABER), (4, CONFERIR), (5, CONFERIR), (6, CONFERIR)]
    assert found[0].motivo == f"W/L lido W. {remake}."
    assert found[1].motivo == f"W/L lido L, a conferir: {remake}."
    assert found[3].motivo.startswith(f"W/L lido W, a conferir: {remake}; linha do tempo")
    assert [C.a_conferir(ev) for ev in rounds] == [True] * 7           # o amarelo do relatório não muda
    assert not C.so_remake([])


def test_the_bomb_not_seen_the_one_of_another_map_and_the_one_from_the_lock():
    from r6rounds.bombsite import LOCK_NOTE, UNSURE_NOTE, labels_of

    villa, bank = labels_of("Villa"), labels_of("Bank")
    locked = "não apareceu neste round, que ganhamos, e está trancada na lista da defesa do round 7"
    rounds = [_round(1, None, "?", before_recording=True, bomb="?"),            # (a planilha deixa a dele vazia)
              _round(2, 300.0, bomb="?", notes=[f"{UNSURE_NOTE}: o aviso diz uma, e a lista do ataque, outra"]),
              _round(3, 520.0, bomb="?"),
              _round(4, 740.0, bomb=villa[0]),
              _round(5, 960.0, bomb=bank[0]),
              _round(6, 1180.0, bomb=villa[1], notes=[f"{LOCK_NOTE}: {locked}"]),
              _round(7, 1400.0, bomb=""),
              _round(8, 1620.0, bomb="?", notes=[f"{LOCK_NOTE}: {locked}"])]     # (cadeado que não decidiu: é só o "?")
    maps = [_match(rounds, screens=[(n, 93.0 + 220.0 * (n - 2)) for n in range(2, 9)])]
    seen = _so("bomb_nao_vista", maps)
    assert [(a.round, a.leu, a.nivel, a.campos) for a in seen] == [(n, "?", DUVIDA, ("bomb",)) for n in (2, 3, 8)]
    assert seen[0].motivo == "Bomb em dúvida: o aviso diz uma, e a lista do ataque, outra."
    assert seen[1].motivo == "Bomb não vista: nenhuma tela mostrou a bomb deste round."
    assert (seen[0].t, seen[0].link) == (92.0, f"https://www.youtube.com/watch?v={VIDEO}&t=92s")     # o começo do round
    other = _so("bomb_de_outro_mapa", maps)
    assert [(a.round, a.leu, a.nivel, a.campos) for a in other] == [(5, bank[0], DUVIDA, ("bomb",))]
    assert other[0].motivo == f'Bomb lida "{bank[0]}" não é do mapa Villa: vai como "?".'
    lock = _so("bomb_pelo_cadeado", maps)
    assert [(a.round, a.leu, a.nivel, a.campos) for a in lock] == [(6, villa[1], SABER, ())]
    assert lock[0].motivo == f'Bomb "{villa[1]}" pelo cadeado: {locked}.'
    # nunca um palpite: nenhum texto do "?" traz o nome de uma bomb
    assert not any(site in a.motivo for a in seen for site in villa + bank)
    assert C.marcas(C.conferir(maps, _source(), estrito=True)) == {
        (1, 1): frozenset({"result"}), (1, 2): frozenset({"bomb"}), (1, 3): frozenset({"bomb"}),
        (1, 5): frozenset({"bomb"}), (1, 8): frozenset({"bomb"})}
    # o mapa com outro nome para o mesmo jogo ("Labs") tem as bombs dele; o mapa sem nome não tem nenhuma
    labs = labels_of("Nighthaven Labs")
    assert _so("bomb_de_outro_mapa", [_match([_round(1, 300.0, bomb=labs[0])], name="Labs")]) == []
    assert C.bombs_do_mapa(_match([], name="Nighthaven Labs")) == labs and C.bombs_do_mapa(_match([], name=None)) == []


def test_the_kills_that_do_not_add_up():
    kill = [KF.FeedEvent(250.0, "kill", "Atom", 2, 3), KF.FeedEvent(271.0, "kill", "GMZ", 2, 3)]
    four = {"Atom": 2, "GMZ": 2}
    found = _so("kills_faltam", _com(_eliminacao("W", four, events=kill)))
    assert [(a.round, a.leu, a.nivel, a.celula, a.campos) for a in found] == [(2, "Atom 2, GMZ 2", DUVIDA, "Kills", ("kills",))]
    assert found[0].motivo == ("Round ganho por eliminação com 4 kills lidas (Atom 2, GMZ 2): eram 5 adversários, e 1 ficou "
                               "sem kill nossa lida.")
    assert (found[0].t, found[0].link) == (271.0, f"https://www.youtube.com/watch?v={VIDEO}&t=266s")    # a última kill lida
    one = _so("kills_faltam", _com(_eliminacao("W", {"Kason": 1})))
    assert one[0].motivo == ("Round ganho por eliminação com 1 kill lida (Kason 1): eram 5 adversários, e 4 ficaram sem kill "
                             "nossa lida.") and one[0].link.endswith("&t=297s")                         # sem kill: o fim
    none = _so("kills_faltam", _com(_eliminacao("W", {})))
    assert none[0].leu == "0" and none[0].motivo.startswith("Round ganho por eliminação com 0 kills lidas: eram 5")
    # a borda: com as 5, fecha; e sem a eliminação (o objetivo, o tempo, a causa não lida) 4 kills é normal
    assert _so("kills_faltam", _com(_eliminacao("W", {**four, "Kason": 1}))) == []
    for cause in ("objetivo", "tempo", None):
        ev = _eliminacao("W", four)
        ev.cause = cause
        assert _so("kills_faltam", _com(ev)) == []
    assert _so("kills_faltam", _com(_eliminacao("L", four))) == []
    # perdido por eliminação com as 5: sobra kill; com 4, fecha
    five = {"Atom": 2, "GMZ": 2, "Kason": 1}
    over = _so("kills_sobram", _com(_eliminacao("L", five, events=kill)))
    assert [(a.round, a.leu, a.campos) for a in over] == [(2, "Atom 2, GMZ 2, Kason 1", ("kills",))]
    assert over[0].motivo == ("Round perdido com o nosso time eliminado e 5 kills nossas lidas (Atom 2, GMZ 2, Kason 1): eram "
                              "5 adversários, sobra kill.")
    assert _so("kills_sobram", _com(_eliminacao("L", four))) == [] and _so("kills_sobram", _com(_eliminacao("W", five))) == []
    # o corte do cap_kills: a que saiu fica no aviso (e o link é o dela)
    cut = _so("kills_cortadas", _com(_eliminacao("W", five, events=kill, over=[("GMZ", 262.0)])))
    assert [(a.round, a.leu, a.campos, a.t) for a in cut] == [(2, "Atom 2, GMZ 2, Kason 1", ("kills",), 262.0)]
    assert cut[0].motivo == ("O feed deu 6 kills do time e só há 5 adversários: saiu a de prova mais fraca (GMZ às 4:22). "
                             "Ficaram: Atom 2, GMZ 2, Kason 1.")
    old = _so("kills_cortadas", _com(_eliminacao("W", {**five, "Spiritz": 1})))            # (leitura de antes do corte)
    assert old[0].motivo == "O feed deu 6 kills do time e só há 5 adversários (Atom 2, GMZ 2, Spiritz 1, Kason 1)."
    assert _so("kills_cortadas", _com(_eliminacao("W", five))) == []


def test_the_kills_that_were_not_read():
    blind = KF.RoundKills({}, not_read=True, unread=[(100.0, 280.0)])
    found = _so("kills_nao_lidas", _com(_round(2, 300.0, kills=blind)))
    assert [(a.round, a.leu, a.nivel, a.campos) for a in found] == [(2, "?", DUVIDA, ("kills",))]
    assert found[0].motivo == "As kills deste round não foram lidas: de 1:40 a 4:40 nenhuma tela mostrava o feed."
    assert (found[0].t, found[0].link) == (100.0, f"https://www.youtube.com/watch?v={VIDEO}&t=100s")   # o começo do trecho
    part = KF.RoundKills({"Atom": 1}, events=[KF.FeedEvent(290.0, "kill", "Atom", 1, 2)], not_read=True, unread=[(100.0, 280.0)])
    assert _so("kills_nao_lidas", _com(_round(2, 300.0, kills=part)))[0].motivo.endswith(
        "nenhuma tela mostrava o feed. Apareceram: Atom 1.")
    nothing = _so("kills_nao_lidas", _com(_round(2, 300.0, kills=KF.RoundKills({}, not_read=True, start_missing=True))))
    assert nothing[0].motivo == ("As kills deste round não foram lidas: nenhuma linha nossa apareceu no feed do round, e o "
                                 "começo do round não está no vídeo.") and nothing[0].link.endswith("&t=92s")
    # jogado de novo no jogo recriado sem o feed do refeito: as kills que há são as da tentativa abandonada
    again = _so("kills_nao_lidas", _com(_round(2, 300.0, kills=KF.RoundKills({"Atom": 2}, abandoned=900.0))))
    assert "tentativa abandonada: Atom 2." in again[0].motivo and (again[0].t, again[0].leu) == (900.0, "Atom 2")
    assert again[0].link.endswith("&t=897s")
    # com as kills lidas, e sem o kill feed lido no vídeo (kills = None), nada
    assert _so("kills_nao_lidas", _com(_round(2, 300.0, kills=KF.RoundKills({"Atom": 1})), _round(3, 520.0))) == []


def test_the_pieces_of_the_kill_doubt_are_the_ones_the_upload_looks_for():
    """Uma definição só: os pedaços da regex do envio, cada um com a regra que o explica, e o aviso da planilha."""
    from r6rounds import oficial, report

    assert {padrao for _, padrao in C.KILLS_EM_DUVIDA} == set(oficial._UNSURE_RE.pattern.split("|"))
    assert [regra for regra, _ in C.KILLS_EM_DUVIDA] == ["kills_nao_lidas", "kills_faltam", "kills_sobram", "kills_cortadas"]
    assert all(C.REGRAS[regra] == (DUVIDA, ("kills",), False) for regra, _ in C.KILLS_EM_DUVIDA)
    ev = _eliminacao("W", {"Atom": 2})
    assert report.kill_doubt(ev) == C.aviso_das_kills(ev) == "round ganho por eliminação com 2 kills (faltam 3)"
    assert report.kill_doubt(_round(1, 300.0)) == C.aviso_das_kills(_round(1, 300.0)) == ""
    assert (report.FIXED_NOTE, report.OPENING_NOTE, report.OBJECTIVE_NOTE, report.KILLS_NOTE) == (
        C.NOTA_RESULTADO_FIXADO, C.NOTA_DUELO_DADO, C.NOTA_OBJETIVO_DADO, C.NOTA_KILLS_DADAS)


def test_the_tab_that_disagrees_with_the_feed():
    def tab(feed, shown, **more):
        rk = KF.RoundKills(dict(feed), tab={"kills": dict(shown), "died": [], "t": 280.0, "motivo": "o TAB não fecha os 5"}, **more)
        return _com(_round(2, 300.0, kills=rk))

    found = _so("tab_discorda", tab({"Atom": 2, "GMZ": 1}, {"Atom": 2, "GMZ": 2}))
    assert [(a.round, a.leu, a.nivel, a.celula, a.campos) for a in found] == [(2, "Atom 2, GMZ 1", CONFERIR, "Kills", ())]
    assert found[0].motivo == "O TAB do round mostra Atom 2, GMZ 2 e o feed leu Atom 2, GMZ 1 (o TAB não fecha os 5)."
    assert (found[0].t, found[0].link) == (280.0, f"https://www.youtube.com/watch?v={VIDEO}&t=280s")    # o retrato do TAB
    # uma kill trocada entre dois jogadores é o normal do TAB: só para saber
    swapped = _so("tab_discorda", tab({"Atom": 2, "GMZ": 1}, {"Atom": 1, "GMZ": 2}))
    assert [a.nivel for a in swapped] == [SABER] and "vale o feed" in swapped[0].motivo
    # duas trocadas já não é o normal
    assert [a.nivel for a in _so("tab_discorda", tab({"Atom": 3, "GMZ": 0}, {"Atom": 1, "GMZ": 2}))] == [CONFERIR]
    # igual, consertado pelo TAB (o aviso da planilha já diz), kills "?" e round sem TAB: nada
    assert _so("tab_discorda", tab({"Atom": 2}, {"Atom": 2, "GMZ": 0})) == []
    assert _so("tab_discorda", tab({"Atom": 2}, {"Atom": 1}, feed_kills={"Atom": 1})) == []
    assert _so("tab_discorda", tab({"Atom": 2}, {"Atom": 1}, not_read=True)) == []
    assert _so("tab_discorda", _com(_round(2, 300.0, kills=KF.RoundKills({"Atom": 2})))) == []


def test_the_start_not_seen_and_the_stretch_without_reading():
    def rounds(**rk):
        return _com(_round(2, 300.0, kills=KF.RoundKills({"Atom": 1}, **rk)))

    start = _so("comeco_nao_visto", rounds(start_missing=True))
    assert [(a.round, a.nivel, a.celula, a.campos) for a in start] == [(2, CONFERIR, "Kills e 1º duelo", ())]
    assert start[0].motivo.startswith("O começo do round não está no vídeo") and start[0].link.endswith("&t=92s")
    assert _so("comeco_nao_visto", rounds(start_cut=True))[0].motivo.startswith("O 1º duelo foi antes do começo do vídeo")
    assert _so("comeco_nao_visto", rounds()) == []
    assert _so("comeco_nao_visto", rounds(start_missing=True, not_read=True)) == []      # (quem diz é kills_nao_lidas)
    gap = _so("trecho_sem_leitura", rounds(unseen=[(120.0, 150.0), (200.0, 215.0)], elsewhere=[(200.0, 215.0)]))
    assert [(a.round, a.nivel, a.celula, a.campos, a.t) for a in gap] == [(2, CONFERIR, "Kills", (), 120.0)]
    assert gap[0].motivo == ("De 3:20 a 3:35 a live mostrava outra coisa e de 2:00 a 2:30 nenhuma tela mostrava o feed: pode "
                             "faltar kill.")
    assert gap[0].link.endswith("&t=120s")
    assert _so("trecho_sem_leitura", rounds(unread=[(120.0, 150.0)]))[0].motivo == (
        "De 2:00 a 2:30 nenhuma tela mostrava o feed: pode faltar kill.")
    assert _so("trecho_sem_leitura", rounds()) == []
    assert _so("trecho_sem_leitura", rounds(unread=[(120.0, 150.0)], not_read=True)) == []


def test_the_stretch_before_the_action_is_not_a_gap():
    """Antes de a ação começar, pelo relógio das telas, ninguém mata: a espera de antes do round 1 sem o feed não é um buraco."""
    def maps(*spans, relogio=((0, 180.0), (1, 180.5))):
        out = _com(_round(2, 300.0, kills=KF.RoundKills({"Atom": 1}, unread=list(spans))))
        out[0].clocks = [[tile, t, 290.0, 30, t + 180.0, 179.0] for tile, t in relogio]
        return out

    assert _so("trecho_sem_leitura", maps((100.0, 150.0), (155.0, 169.0))) == []
    (a,) = _so("trecho_sem_leitura", maps((100.0, 150.0), (200.0, 230.0)))
    assert a.motivo == "De 3:20 a 3:50 nenhuma tela mostrava o feed: pode faltar kill."
    (a,) = _so("trecho_sem_leitura", maps((100.0, 230.0)))                      # o que entra pela ação continua, só com essa parte
    assert a.t == 170.0 and a.motivo.startswith("De 2:50 a 3:50")
    # sem o relógio, ou com ele numa tela só (pode ser um replay), tudo como antes
    for relogio in ((), ((0, 180.0),)):
        assert _so("trecho_sem_leitura", maps((100.0, 150.0), relogio=relogio))[0].t == 100.0


def test_the_opponent_that_died_alone_is_not_a_teamkill():
    """A 1ª linha com um nome só (ninguém no lugar de quem matou) é de quem morreu sozinho, se com ela as mortes deles fecham em 5."""
    from r6rounds.releitura import Row

    def nivel(row=(130.5, "", "Fulano.XYZ", 4), result="W", kills=4, gaps=(0.0, 400.0)):
        t, a, b, seen = row
        rk = KF.RoundKills({"Atom": kills}, {"GMZ"}, their_teamkill=130.0, theirs=[(130.0, "morte")])
        rk.reread = [Row(t, a, b, seen, seen, gaps)]
        (a,) = _so("tk_deles_na_abertura", _com(_round(2, 300.0, result, kills=rk)))
        return a.nivel, a.motivo

    assert nivel() == (SABER, "A 1ª linha do feed do round é a morte de Fulano.XYZ sem ninguém no lugar de quem matou, em 2:10: ele "
                              "morreu sozinho, e as mortes deles fecham em 5.")
    for mudar in ({"row": (130.5, "Beltrano.XYZ", "Fulano.XYZ", 4)}, {"row": (130.5, "?", "Fulano.XYZ", 4)}, {"kills": 3},
                  {"row": (130.5, "", "Fulano.XYZ", 1)}, {"row": (140.0, "", "Fulano.XYZ", 4)}, {"row": (130.5, "", "Atom", 4)},
                  {"result": "L", "kills": 3}, {"gaps": (0.0, 0.0)}):
        assert nivel(**mudar)[0] == CONFERIR, mudar


def test_their_teamkill_the_deaths_by_the_count_and_the_round_played_again():
    tk = _so("tk_deles_na_abertura", _com(_round(2, 300.0, kills=KF.RoundKills({"Atom": 1}, their_teamkill=130.0))))
    assert [(a.round, a.nivel, a.celula, a.campos, a.t) for a in tk] == [(2, CONFERIR, "1º duelo", (), 130.0)]
    assert tk[0].motivo == ("A 1ª linha do feed do round é fogo amigo deles (um adversário matou outro), em 2:10: o 1º duelo "
                            "é a 1ª linha com um dos nossos.") and tk[0].link.endswith("&t=125s")
    died = KF.RoundKills({"Atom": 1}, their_teamkill=130.0, theirs=[(130.0, "morte")])
    assert "a morte de um adversário sem kill nossa" in _so("tk_deles_na_abertura", _com(_round(2, 300.0, kills=died)))[0].motivo
    assert _so("tk_deles_na_abertura", _com(_round(2, 300.0, kills=KF.RoundKills({"Atom": 1})), _round(3, 520.0))) == []

    wiped = KF.RoundKills({}, {"Atom", "GMZ", "Kason"}, wiped=["GMZ", "Kason"], wiped_by="ícone do placar")
    found = _so("mortes_pela_conta", _com(_round(2, 300.0, "L", kills=wiped)))
    assert [(a.round, a.nivel, a.celula, a.campos, a.leu) for a in found] == [(2, SABER, "Morte", (), "GMZ e Kason")]
    assert found[0].motivo == "Time eliminado: as mortes de GMZ e Kason vieram da mira do placar, sem linha no feed."
    assert found[0].link.endswith("&t=297s")
    one = KF.RoundKills({}, {"Atom"}, wiped=["Atom"])
    assert _so("mortes_pela_conta", _com(_round(2, 300.0, "L", kills=one)))[0].motivo == (
        "Time eliminado: a morte de Atom veio do banner do round, sem linha no feed.")
    one.wiped_by = KF.WIPED_BY_PLANT
    assert _so("mortes_pela_conta", _com(_round(2, 300.0, "L", kills=one)))[0].motivo == (
        "Time eliminado: a morte de Atom veio de o round acabar antes de a bomb deles explodir, sem linha no feed.")
    assert _so("mortes_pela_conta", _com(_round(2, 300.0, "L", kills=KF.RoundKills({}, {"Atom"})))) == []

    redone = _so("round_refeito", _com(_round(2, 300.0, kills=KF.RoundKills({"Atom": 1}, redone=900.0))))
    assert [(a.round, a.nivel, a.celula, a.campos, a.t) for a in redone] == [(2, SABER, "Round", (), 900.0)]
    assert redone[0].motivo == ("Round jogado de novo no jogo recriado (o refeito acabou em 15:00): as kills, as mortes e o "
                                "1º duelo são os do refeito, e o que foi abandonado não conta.")
    assert redone[0].link.endswith("&t=897s")
    # só o placar provando que foi jogado de novo (o refeito fica entre os descartados, com ``replayed``)
    maps = _com(_round(2, 300.0, "L"))
    maps[0].discarded = [_round(2, 900.0, "L", redone=2, replayed=True)]
    assert [(a.round, a.t) for a in _so("round_refeito", maps)] == [(2, 900.0)]
    assert "do original só vale o resultado" in _so("round_refeito", maps)[0].motivo
    maps[0].discarded[0].replayed = False                              # (refeito às pressas para recriar o placar)
    assert _so("round_refeito", maps) == [] and _so("round_refeito", _com(_round(2, 300.0))) == []


def test_the_moments_without_the_opponent_and_without_the_clock_are_one_alert_per_map():
    def rk(*moments, **more):
        kills, died = {}, set()
        for m in moments:
            if m.kind == KILL:
                kills[m.who] = kills.get(m.who, 0) + 1
            elif m.kind == DEATH:
                died.add(m.who)
        return KF.RoundKills(kills, died, moments=list(moments), **more)

    villa = _match([_round(1, 80.0, kills=rk(Moment("Atom", KILL, "2:20", 50.0, "", "Fulano.XYZ"))),
                    _round(2, 300.0, kills=rk(Moment("Atom", KILL, "2:20", 250.0, "", "?"),
                                              Moment("GMZ", KILL, "?", 260.0, "", ""),
                                              Moment("Kason", DEATH, "1:10", 270.0, "", "Beltrano.XYZ"),
                                              Moment("Atom", PLANT, "?", 280.0))),
                    _round(3, 520.0, kills=rk(Moment("Atom", KILL, "?", None, "", "?"))),
                    _round(4, 740.0, kills=rk(Moment("GMZ", KILL, "?", 700.0, "", "?"), not_read=True)),
                    _round(5, 960.0)], screens=[(n, 93.0 + 220.0 * (n - 2)) for n in range(2, 6)])
    bank = _match([_round(1, 1400.0, kills=rk(Moment("Atom", KILL, "2:20", 1350.0, "", "Fulano.XYZ")))], number=2, name="Bank")
    name = _so("lance_sem_adversario", [villa, bank])
    assert [(a.mapa, a.round, a.nivel, a.celula, a.campos, a.leu) for a in name] == [(1, 0, SABER, "Adversário", (), "?")]
    assert name[0].motivo == "3 lances sem o nome do adversário (r2 ×2, r3)."
    link = f"https://www.youtube.com/watch?v={VIDEO}&t=%ds"
    # (o lance sem a hora do vídeo abre no começo do round dele)
    assert name[0].filhos == ((2, 250.0, link % 245), (2, 260.0, link % 255), (3, 312.0, link % 312))
    assert (name[0].t, name[0].link) == (250.0, link % 245)             # o do primeiro lance
    clock = _so("lance_sem_hora", [villa, bank])
    assert [(a.mapa, a.round, a.nivel, a.celula) for a in clock] == [(1, 0, CONFERIR, "Relógio")]
    assert clock[0].motivo == "2 lances sem a hora do relógio lida (r2, r3)."       # (o plant sem hora é de outra regra)
    assert C.marcas(name + clock) == {}
    # o mapa em que nenhum lance tem o nome (leitura de antes dos nomes) diz isso de uma vez
    old = _match([_round(1, 300.0, kills=rk(Moment("Atom", KILL, "?", 250.0), Moment("GMZ", DEATH, "?", 260.0)))])
    assert _so("lance_sem_adversario", [old])[0].motivo == "Nenhum dos 2 lances do mapa tem o nome do adversário."
    # (a leitura sem relógio nenhum, de antes da 0.17.53: não há o que conferir round a round)
    (clock,) = _so("lance_sem_hora", [old])
    assert (clock.motivo, clock.nivel) == ("Nenhum dos 2 lances do mapa tem a hora do relógio lida.", SABER)
    assert [a.nivel for a in _so("lance_sem_hora", [bank, old])] == [CONFERIR]      # o vídeo tem relógio, este mapa não


def test_the_objective_without_the_author_and_the_replay_that_disagrees():
    from r6rounds.replaycard import DISAGREES

    plant = KF.RoundKills({}, objective=(None, "plant"), objective_note="a barra de cima não mostrou o nome",
                          moments=[Moment("?", PLANT, "0:41", 470.0)])
    defuse = KF.RoundKills({}, objective=(None, "defuse"))
    named = KF.RoundKills({}, objective=("Atom", "defuse"), objective_note=f"{DISAGREES}GMZ, pelo card do replay")
    maps = _com(_round(2, 500.0, kills=plant), _round(3, 720.0, kills=defuse), _round(4, 940.0, kills=named),
                _round(5, 1160.0, kills=KF.RoundKills({}, objective=("Kason", "plant"))),
                _round(6, 1380.0, kills=KF.RoundKills({}, objective=())), _round(7, 1600.0, kills=KF.RoundKills({})))
    found = _so("objetivo_sem_autor", maps)
    assert [(a.round, a.leu, a.nivel, a.celula, a.campos) for a in found] == [
        (2, "?", DUVIDA, "Objetivo", ("obj",)), (3, "?", DUVIDA, "Objetivo", ("obj",))]
    assert found[0].motivo == "Plant nosso visto, sem dar para saber de quem: a barra de cima não mostrou o nome."
    assert found[1].motivo == "Desativação nossa vista, sem dar para saber de quem."
    # a que nenhuma tela mostrou (``momentos._ours_unnamed``) não é "vista"
    told = KF.RoundKills({}, objective=(None, "defuse"), objective_note="houve plant deles e nós ganhamos o round, o que só dá com a desativação")
    (only,) = _so("objetivo_sem_autor", _com(_round(2, 500.0, kills=told)))
    assert only.motivo == ("Plant ou desativação nossa, sem dar para saber de quem: houve plant deles e nós ganhamos o round, o que só dá "
                           "com a desativação.")
    # o plant: 10 s antes dele; a desativação: 25 s antes do fim do round
    assert [(a.t, a.link[-6:]) for a in found] == [(470.0, "t=460s"), (720.0, "t=695s")]
    replay = _so("objetivo_replay_discorda", maps)
    assert [(a.round, a.leu, a.nivel, a.campos) for a in replay] == [(4, "Atom", CONFERIR, ())]
    assert replay[0].motivo == "Desativação dada ao Atom, mas o replay dá o GMZ, pelo card do replay."
    assert C.marcas(found + replay) == {(1, 2): frozenset({"obj"}), (1, 3): frozenset({"obj"})}


def test_the_character_in_doubt_is_one_alert_per_map_and_player():
    villa = _doze({3: {"picks": {"Atom": "?", "GMZ": "AZA"}}, 7: {"picks": {"Atom": "?", "GMZ": "?"}},
                   8: {"picks": {"Atom": "MIR"}}, 9: {"picks": {"Atom": "?"}}})
    bank = _doze({1: {"picks": {"Kason": "?"}}, 2: {"picks": {}}}, number=2, name="Bank")
    found = _so("personagem_nao_lido", [villa, bank])
    assert [(a.mapa, a.round, a.jogador, a.campos, a.nivel, a.celula) for a in found] == [
        (1, 0, "Atom", ("pick:Atom",), DUVIDA, "Personagem"), (1, 0, "GMZ", ("pick:GMZ",), DUVIDA, "Personagem"),
        (2, 0, "Kason", ("pick:Kason",), DUVIDA, "Personagem")]
    assert found[0].motivo == ("Personagem do Atom em dúvida nos rounds 3, 7 e 9: a tela mostrou, mas não deu para saber com "
                               "qual ele ficou.")
    assert found[1].motivo.startswith("Personagem do GMZ em dúvida no round 7: ")
    assert [f[0] for f in found[0].filhos] == [3, 7, 9] and found[0].link == found[0].filhos[0][2]
    assert C.marcas(found) == {(1, 3): frozenset({"pick:Atom"}), (1, 7): frozenset({"pick:Atom", "pick:GMZ"}),
                               (1, 9): frozenset({"pick:Atom"}), (2, 1): frozenset({"pick:Kason"})}
    assert len({C.chave(a) for a in found}) == 3
    assert _so("personagem_nao_lido", [_doze({1: {"picks": {"Atom": "MIR", "GMZ": ""}}})]) == []


def test_the_bans_not_read_and_the_ones_seen_in_few_readings():
    from r6rounds.bans import MapBans

    values = ["SNA", "YIN", "GLA", "AZA", "SMO", "MIR", "WAM", "NOO", "KAI", "MON", "GRIM", "ACE"]

    def bans(*args, **more):
        maps = [_doze()]
        maps[0].bans = MapBans(*args, **more) if args else None
        return maps

    two = values[:1] + ["?"] + values[2:11] + ["?"]
    found = _so("ban_nao_lido", bans(two, True, notes=["Nosso ATK 2: só 1 leitura (YIN), fica ?"]))
    assert [(a.mapa, a.round, a.leu, a.nivel, a.celula, a.campos) for a in found] == [(1, 0, "?", DUVIDA, "Bans", ())]
    assert found[0].motivo == "Ban não lido: 2 de 12 (Deles ATK 3 e Nosso ATK 2). Nosso ATK 2: só 1 leitura (YIN), fica ?"
    assert found[0].link == f"https://www.youtube.com/watch?v={VIDEO}&t=1s"          # o começo do mapa, com o piso de 1 s
    assert C.marcas(found) == {}                                                     # (é da Homepage: não há marca de round)
    side = _so("ban_nao_lido", bans(values, None))
    assert side[0].motivo == 'Bans não lidos: os 12 ficaram "?" porque não deu para saber em que lado começamos.'
    assert _so("ban_nao_lido", bans(["?"] * 12, True))[0].motivo == "Bans não lidos: nenhum dos 12 apareceu."
    # todos lidos ("-" é não baniu), e o vídeo em que a fase de bans não foi procurada: nada
    assert _so("ban_nao_lido", bans(values[:11] + ["-"], True)) == [] and _so("ban_nao_lido", bans()) == []
    few = _so("ban_poucas_leituras", bans(values, True, notes=["Nosso DEF 2: KAI em só 3 de 11 leituras",
                                                               "pela tela de revelação (os ícones davam GRIM)"]))
    assert [(a.mapa, a.round, a.nivel, a.celula, a.campos) for a in few] == [(1, 0, CONFERIR, "Bans", ())]
    assert few[0].motivo == "Ban visto em poucas leituras: Nosso DEF 2: KAI em só 3 de 11 leituras."
    assert _so("ban_poucas_leituras", bans(values, True, notes=["pela tela de revelação (os ícones davam GRIM)"])) == []


def test_the_ban_that_may_be_a_new_operator():
    """Um alerta por mapa, e o ban continua o mesmo; com os lados sem saber, ou nenhuma vaga estranha, nada."""
    from r6rounds.bans import MapBans

    values = ["SNA", "YIN", "GLA", "AZA", "SMO", "MIR", "WAM", "NOO", "KAI", "MON", "GRIM", "-"]

    def found(slots, first=True):
        maps = [_doze()]
        maps[0].bans = MapBans(list(values), first, strange=[i in slots for i in range(12)])
        alerts = _so("ban_operador_desconhecido", maps)
        assert maps[0].bans.values == values
        return alerts

    (alert,) = found({0, 11})
    assert (alert.mapa, alert.round, alert.nivel, alert.celula, alert.campos) == (1, 0, CONFERIR, "Bans", ())
    assert alert.motivo == ("Ban que pode ser de operador novo ou pouco visto: Deles ATK 3 saiu sem ban e Nosso ATK 1 saiu SNA, mas o "
                            "ícone não casou bem, e a tela com o nome grande não confirmou. Veja na imagem quem foi banido.")
    assert found(()) == [] and found({0}, first=None) == []


def test_the_doubt_of_an_unreadable_card_says_it_may_be_a_new_operator():
    (known,) = _so("personagem_nao_lido", [_doze({1: {"picks": {"Atom": "?"}}})])
    (new,) = _so("personagem_nao_lido", [_doze({1: {"picks": {"Atom": "?"}, "picks_unread": frozenset({"Atom"})}})])
    assert new.motivo.startswith(known.motivo) and new.motivo.endswith("pode ser um operador novo.")
    assert "operador novo" not in known.motivo


def test_the_bans_of_a_half_that_is_not_in_the_video():
    """A gravação começou no 2º tempo: os bans do 1º foram feitos antes dela, e o alerta diz que não há o que olhar no vídeo. Ele
    continua à vista: a célula está sem resposta."""
    from r6rounds.bans import MapBans

    values = ["SNA", "YIN", "GLA", "AZA", "SMO", "MIR", "WAM", "NOO", "KAI", "MON", "GRIM", "ACE"]

    def alerta(lidos, fora=range(1, 7), first=True):
        maps = [_doze({n: {"before_recording": True} for n in fora})]
        maps[0].bans = MapBans(lidos, first)
        (a,) = _so("ban_nao_lido", maps)
        return a

    a = alerta(["?"] * 6 + values[6:])
    assert (a.nivel, a.leu) == (DUVIDA, "?")
    assert a.motivo == ("Os bans de Nosso ATK e Deles DEF não estão no vídeo: nenhum round desse tempo do mapa foi gravado. Ban não "
                        "lido: 6 de 12 (Nosso ATK 1, Nosso ATK 2, Nosso ATK 3, Deles DEF 1, Deles DEF 2 e Deles DEF 3).")
    assert alerta(["?"] * 6 + values[6:], first=False).motivo.startswith("Os bans de Nosso DEF e Deles ATK não estão")
    assert alerta(values[:6] + ["?"] * 6, fora=range(7, 13)).motivo.startswith("Os bans de Nosso DEF e Deles ATK não estão")
    # um round do tempo está no vídeo, falta também um ban do tempo gravado, ou não se sabe o lado
    assert alerta(["?"] * 6 + values[6:], fora=range(1, 6)).motivo.startswith("Ban não lido: 6 de 12")
    assert alerta(["?"] * 6 + values[6:11] + ["?"]).motivo.startswith("Ban não lido: 7 de 12")
    assert alerta(["?"] * 6 + values[6:], first=None).nivel == DUVIDA


def test_the_note_format_of_the_bans_still_has_the_words_the_check_looks_for():
    """As duas regras dos bans leem as notas do ``MapBans``: se o texto delas mudar, este teste avisa."""
    source = (Path(C.__file__).parent / "bans.py").read_text(encoding="utf-8")
    assert " em só " in source and ", fica ?" in source


def test_the_side_not_read_is_one_alert_per_map():
    from r6rounds.bans import MapBans
    from r6rounds.report import side_values

    def_first = ["SNA", "YIN", "GLA", "AZA", "SMO", "MIR", "WAM", "NOO", "KAI", "MON", "GRIM", "ACE"]
    sides = lambda first, second: {n: {"side": first if n <= 6 else second} for n in range(1, 13)}  # noqa: E731
    read = _doze(sides("ATK", "DEF"))
    assert _so("lado_nao_lido", [read]) == []
    # nenhum placar deu o lado e a fase de bans não foi lida
    empty = _doze()
    found = _so("lado_nao_lido", [empty])
    assert [(a.mapa, a.round, a.nivel, a.celula, a.campos) for a in found] == [(1, 0, CONFERIR, "Lado", ())]
    assert found[0].motivo == "Lado não lido nos rounds 1 a 12." and [f[0] for f in found[0].filhos] == list(range(1, 13))
    assert found[0].link == found[0].filhos[0][2] == f"https://www.youtube.com/watch?v={VIDEO}&t=1s"
    # ... e com a fase de bans dizendo o lado, a coluna está cheia: nada
    by_bans = _doze()
    by_bans.bans = MapBans(def_first, True)
    assert side_values(by_bans) == C.lados(by_bans) == ["Defesa"] * 6 + ["Ataque"] * 6
    assert _so("lado_nao_lido", [by_bans]) == []
    # um placar só deu o lado (voto fraco): sem os bans, fica vazio e avisa; com os bans dizendo o contrário, avisa
    weak = _doze({n: {"side": "ATK", "side_weak": True} for n in range(1, 7)})
    assert _so("lado_nao_lido", [weak])[0].motivo == "Lado não lido nos rounds 1 a 12 (só um placar deu o lado, e um só não vale)."
    weak.bans = MapBans(def_first, True)
    against = _so("lado_nao_lido", [weak])
    assert against[0].motivo == ("O lado nos rounds 1 a 6 veio da fase de bans, e o único placar que deu o lado diz o "
                                 "contrário.") and [f[0] for f in against[0].filhos] == [1, 2, 3, 4, 5, 6]
    agree = _doze({n: {"side": "DEF", "side_weak": True} for n in range(1, 7)})
    agree.bans = MapBans(def_first, True)
    assert _so("lado_nao_lido", [agree]) == []
    # a borda: um round só sem o lado; e o de antes da gravação não conta
    one = _doze({**sides("ATK", "DEF"), 4: {"side": None}})
    assert _so("lado_nao_lido", [one])[0].motivo == "Lado não lido no round 4."
    one.rounds[3].before_recording = True
    assert _so("lado_nao_lido", [one]) == []
    # fora da ordem de 6 e 6: o mesmo lado nas duas metades, ou os dois na mesma
    same = _so("lado_nao_lido", [_doze(sides("ATK", "ATK"))])
    assert same[0].motivo == "Os lados lidos não seguem a ordem de 6 e 6 (A A A A A A | A A A A A A)."
    mixed = _so("lado_nao_lido", [_doze({**sides("ATK", "DEF"), 2: {"side": "DEF"}})])
    assert mixed[0].motivo == "Os lados lidos não seguem a ordem de 6 e 6 (A D A A A A | D D D D D D)."
    assert C.marcas(found + against + same) == {}


def test_the_side_column_is_the_same_account_in_the_sheet_and_in_the_check():
    from r6rounds import report
    from r6rounds.bans import MapBans

    assert (report.SIDE_NAMES, report.SIDE_HALF, report.SIDE_MIN_BANS) == (C.NOME_DO_LADO, C.METADE, C.MIN_BANS_DO_LADO)
    def_first = ["SNA", "YIN", "GLA", "AZA", "SMO", "MIR", "WAM", "NOO", "KAI", "MON", "GRIM", "ACE"]
    for bans in (None, MapBans(def_first, True), MapBans(def_first[6:] + def_first[:6], False),
                 MapBans(def_first[:3] + ["?"] * 9, True), MapBans(["AZA"] + def_first[1:], True), MapBans(def_first, None)):
        for mudar in ({}, {1: {"side": "ATK"}}, {1: {"side": "ATK", "side_weak": True}}):
            match = _doze(mudar)
            match.bans = bans
            assert report.side_values(match) == C.lados(match)
            assert [row.side for row in report.sheet_rows([match])] == C.lados(match)


def test_the_map_that_did_not_keep_its_twelve_rounds():
    assert _so("mapa_incompleto", [_doze()]) == []
    nine = _match([_round(n, 220.0 * n) for n in range(1, 10)], name="Bank")
    found = _so("mapa_incompleto", [nine])
    assert [(a.mapa, a.round, a.leu, a.nivel, a.celula, a.campos) for a in found] == [(1, 0, "9 rounds", CONFERIR, "Mapa", ())]
    assert found[0].motivo == "Bank ficou com 9 rounds, e um mapa tem 12: pode estar incompleto."
    assert (found[0].t, found[0].link) == (1980.0, f"https://www.youtube.com/watch?v={VIDEO}&t=1977s")   # o fim do último
    # a borda: 11 e 13 acendem, 12 não; e o mapa sem nome diz "Mapa 3"
    eleven = _match([_round(n, 220.0 * n) for n in range(1, 12)], number=3, name=None)
    assert _so("mapa_incompleto", [eleven])[0].motivo.startswith("Mapa 3 ficou com 11 rounds, ")
    assert len(_so("mapa_incompleto", [_match([_round(n, 220.0 * n) for n in range(1, 14)])])) == 1
    one = _so("mapa_incompleto", [_match([_round(1, 220.0)])])
    assert one[0].motivo.startswith("Villa ficou com 1 round, ")
    # com os 12, a observação de mapa incompleto num round acende
    note = "o mapa pode estar incompleto: a contagem dos rounds voltou para trás sem o lobby no vídeo"
    noted = _so("mapa_incompleto", [_doze({5: {"notes": [note]}})])
    assert noted[0].motivo == "O mapa pode estar incompleto: a contagem dos rounds voltou para trás sem o lobby no vídeo."
    assert _so("mapa_incompleto", [_match([])]) == []
    # o último round sem banner: o link é o do último que tem
    short = _match([_round(1, 220.0), _round(2, 440.0), _round(3, None, "?")])
    assert _so("mapa_incompleto", [short])[0].t == 440.0


def test_the_notes_of_an_incomplete_map_are_still_written_by_the_rounds():
    """A regra lê as observações que o ``rounds`` escreve: se o texto delas mudar, este teste avisa."""
    source = (Path(C.__file__).parent / "rounds.py").read_text(encoding="utf-8")
    assert all(start in source for start in C.NOTAS_DE_MAPA_INCOMPLETO)


def test_the_note_of_the_whole_video_is_one_alert():
    maps = _video()
    assert _so("aviso_do_video", maps) == [] and _so("aviso_do_video", maps, kills_note="  ") == []
    found = _so("aviso_do_video", maps, kills_note="kills não lidos: o vídeo é 720p, e o kill feed precisa de 1080p")
    assert [(a.mapa, a.round, a.nivel, a.celula, a.campos) for a in found] == [(0, 0, CONFERIR, "Kills", ())]
    assert found[0].motivo == "Kills não lidos: o vídeo é 720p, e o kill feed precisa de 1080p."
    assert found[0].link == f"https://www.youtube.com/watch?v={VIDEO}&t=1s"         # o 1º round do 1º mapa que está no vídeo
    assert _so("aviso_do_video", [], kills_note="aviso")[0].link == ""


def test_every_rule_of_groups_one_to_three_has_its_count_and_no_other_group_is_written_here():
    assert set(C.do_grupo(1, 2, 3)) <= set(C.registradas()) and len(C.do_grupo(1, 2, 3)) == 25
    here = {regra for regra, conta in C._CONTAS.items() if conta.__module__ == C.__name__}
    assert here == set(C.do_grupo(1, 2, 3))
    assert set(C.que_marcam()) == {regra for regra, r in C.REGRAS.items() if r.nivel == DUVIDA and r.campos}
    assert set(C.que_marcam()) & set(C.do_grupo(1, 2, 3)) == set(
        "wl_nao_lido bomb_nao_vista kills_nao_lidas kills_faltam kills_sobram kills_cortadas objetivo_sem_autor "
        "personagem_nao_lido bomb_de_outro_mapa".split())


# --------------------------------------------------------------------------
# Tudo junto: um vídeo que acende todas as regras dos grupos 1 a 3
# --------------------------------------------------------------------------

def _zoo():
    """Três mapas inventados em que cada regra dos grupos 1 a 3 acende pelo menos uma vez."""
    from r6rounds.bans import MapBans
    from r6rounds.bombsite import LOCK_NOTE, UNSURE_NOTE, labels_of
    from r6rounds.replaycard import DISAGREES

    villa, bank = labels_of("Villa"), labels_of("Bank")
    kill = [KF.FeedEvent(250.0, "kill", "Atom", 2, 3)]
    first = _doze({
        1: {"result": "?", "before_recording": True},
        2: {"cause": "kills", "result": "W", "kills": KF.RoundKills({"Atom": 2}, events=kill,
                                                                     moments=[Moment("Atom", KILL, "?", 250.0, "", "?")])},
        3: {"result": "?", "bomb": "?", "notes": [f"{UNSURE_NOTE}: o aviso diz uma, e a lista do ataque, outra"]},
        4: {"cause": "kills", "result": "L", "kills": KF.RoundKills({"Atom": 3, "GMZ": 2}, wiped=["Kason"])},
        5: {"kills": KF.RoundKills({"Atom": 3, "GMZ": 2}, over=[("Kason", 1090.0)]), "bomb": bank[0]},
        6: {"kills": KF.RoundKills({}, not_read=True, unread=[(1150.0, 1300.0)]), "picks": {"Atom": "?", "GMZ": "MIR"}},
        7: {"kills": KF.RoundKills({}, objective=(None, "plant")), "bomb": villa[0], "notes": [f"{LOCK_NOTE}: trancada"]},
        8: {"notes": ["linha do tempo indica W, mas 3 telas leram L: conferir"],
            "kills": KF.RoundKills({"Atom": 1}, objective=("Atom", "defuse"), objective_note=f"{DISAGREES}GMZ")},
        9: {"kills": KF.RoundKills({"Atom": 2, "GMZ": 1}, tab={"kills": {"Atom": 2, "GMZ": 2}, "died": [], "t": 1960.0})},
        10: {"kills": KF.RoundKills({"Atom": 1}, start_missing=True, unseen=[(2100.0, 2130.0)], their_teamkill=2050.0)},
        11: {"kills": KF.RoundKills({"Atom": 1}, redone=2500.0)},
    })
    first.bans = MapBans(["SNA", "?", "GLA", "AZA", "SMO", "MIR", "WAM", "NOO", "KAI", "MON", "GRIM", "ACE"], None,
                         notes=["Nosso DEF 2: KAI em só 3 de 11 leituras"])
    second = _match([_round(n, 3000.0 + 220.0 * n) for n in range(1, 10)], number=2, name="Bank")
    return [first, second]


def test_the_zoo_lights_every_rule_and_respects_every_lock():
    from r6rounds.oficial import _UNSURE_RE

    maps, source = _zoo(), _source()
    before = pickle.dumps(maps)
    found = C.conferir(maps, source, kills_note="GMZ quase sem kill nem morte lida", regras=C.do_grupo(1, 2, 3), estrito=True)
    assert {a.regra for a in found} == set(C.do_grupo(1, 2, 3))
    # pureza: nada muda, e duas vezes dá a mesma lista
    assert pickle.dumps(maps) == before
    assert C.conferir(maps, source, kills_note="GMZ quase sem kill nem morte lida", regras=C.do_grupo(1, 2, 3), estrito=True) == found
    for a in found:
        assert a.motivo.strip() and not _UNSURE_RE.search(a.motivo), a
        assert a.link == "" or LINK.fullmatch(a.link), a
        assert all(link == "" or LINK.fullmatch(link) for _, _, link in a.filhos), a
        assert a.nivel == C.REGRAS[a.regra].nivel or (a.regra in ("tab_discorda", "lance_sem_hora") and a.nivel == SABER), a
        assert a.celula == C.CELULAS[a.regra], a
    assert not _UNSURE_RE.search(C.texto(found))
    # só o nível "?" marca, e nenhuma marca nova de W/L: a de resultado é só a do W/L que já é "?"
    marks = C.marcas(found)
    assert {key for key, what in marks.items() if "result" in what} == {(1, 1), (1, 3)}
    assert marks == C.marcas(C.conferir(maps, source, regras=C.que_marcam(), estrito=True))
    # sem o id do vídeo, nenhum link, e as mesmas horas
    offline = C.conferir(maps, _source(video_id=None), kills_note="GMZ quase sem kill nem morte lida",
                         regras=C.do_grupo(1, 2, 3), estrito=True)
    assert [(a.regra, a.round, a.t) for a in offline] == [(a.regra, a.round, a.t) for a in found]
    assert all(a.link == "" and all(link == "" for _, _, link in a.filhos) for a in offline)


def _unsure_today(row):
    """O ``unsure`` que o envio monta hoje (``oficial._round_out``, a expressão dele copiada), de uma linha da planilha."""
    from r6rounds import oficial
    from r6rounds.report import row_objective

    doubt = row.kill_doubt or ""
    objective = row_objective(row)
    nobody = bool(objective) and objective[0] is None
    bomb = row.bomb or ""
    read = dict(zip(oficial.PLAYERS, row.picks or ()))
    return frozenset(what for what, doubtful in (
        ("result", row.result == oficial.UNSURE), ("bomb", bomb == oficial.UNSURE),
        ("kills", oficial._UNSURE_RE.search(doubt)), ("obj", nobody),
        *((f"pick:{who}", pick == oficial.UNSURE) for who, pick in read.items())) if doubtful)


def _marks_today(maps, source=None):
    """{(mapa, round): marcas de hoje}, só dos rounds com alguma."""
    rows = iter(sheet_rows(maps, source, alerts=[]))
    out = {(m.number, n): _unsure_today(next(rows)) for m in maps for n in range(1, len(m.rounds) + 1)}
    return {key: marks for key, marks in out.items() if marks}


def test_group_one_gives_the_marks_the_upload_builds_today():
    """A equivalência nos casos montados à mão: só com o grupo 1, as marcas são o ``unsure`` de hoje, round a round."""
    from r6rounds import oficial

    for maps in (_zoo(), _video()):
        assert C.marcas(C.conferir(maps, _source(), regras=C.do_grupo(1), estrito=True)) == _marks_today(maps, _source())
    # o grupo 2 só acrescenta a bomb que não é do mapa
    maps = _zoo()
    more = C.marcas(C.conferir(maps, _source(), regras=C.do_grupo(1, 2), estrito=True))
    today = _marks_today(maps, _source())
    assert {key: what - today.get(key, frozenset()) for key, what in more.items() if what != today.get(key)} == {
        (1, 5): frozenset({"bomb"})}
    # e a cópia da expressão é mesmo a do envio: sem marca da coluna nova, o ``RoundOut.unsure`` é ela (sem a bomb de
    # outro mapa, que o envio passa a mandar "?" também na pasta antiga)
    maps[0].rounds[4].bomb = ""
    rows = sheet_rows(maps, _source(), alerts=[])
    assert [oficial._round_out(row, "", 1).unsure for row in rows] == [_unsure_today(row) for row in rows]


def _lives_with_readings():
    root = Path(__file__).parent
    return sorted([*(root / "lives_reais").glob("*.json.gz"), *(root / "kills_reais").glob("*.json.gz")])


def test_group_one_gives_the_marks_of_today_in_every_test_live_with_readings():
    """A equivalência em todos os rounds das lives de teste que têm leituras (refazer as 107 leva uns 25 s), e nelas a
    pureza, os textos, os links e a rapidez: a conferência de uma live inteira é questão de milissegundos."""
    import time

    from r6rounds import readings
    from r6rounds.oficial import _UNSURE_RE

    files = _lives_with_readings()
    if not files:
        pytest.skip("sem lives com leituras")
    source, wrong, slowest, rounds = _source(), [], 0.0, 0
    for path in files:
        maps = readings.replay(readings.load(path))
        rounds += sum(len(m.rounds) for m in maps)
        before = pickle.dumps(maps)
        start = time.perf_counter()
        found = C.conferir(maps, source, estrito=True)
        slowest = max(slowest, time.perf_counter() - start)
        if pickle.dumps(maps) != before or C.conferir(maps, source, estrito=True) != found:
            wrong.append((path.name, "pureza"))
        wrong += [(path.name, a.regra, a.motivo) for a in found if not a.motivo.strip() or _UNSURE_RE.search(a.motivo)
                  or not (a.link == "" or LINK.fullmatch(a.link))]
        one = C.marcas(C.conferir(maps, source, regras=C.do_grupo(1), estrito=True))
        today = _marks_today(maps, source)
        wrong += [(path.name, key, sorted(today.get(key, ())), sorted(one.get(key, ())))
                  for key in sorted(set(one) | set(today)) if one.get(key) != today.get(key)]
        # a planilha sai com as marcas da conferência inteira, e sem alertas dados faz a mesma conta
        marks = C.marcas(found)
        rows = iter(sheet_rows(maps, source, alerts=found))
        wrong += [(path.name, "planilha", key) for m in maps for key in ((m.number, n) for n in range(1, len(m.rounds) + 1))
                  if set(next(rows).doubts) != set(marks.get(key, ()))]
        if [r.doubts for r in sheet_rows(maps, source)] != [r.doubts for r in sheet_rows(maps, source, alerts=found)]:
            wrong.append((path.name, "planilha sem os alertas dados"))
    assert not wrong, wrong[:20]
    assert rounds > 1000 and slowest < 1.0, (rounds, slowest)        # (medido: 1 a 10 ms por live; a primeira, 50 ms)


# --------------------------------------------------------------------------
# A planilha de resultado: a coluna "Em dúvida", o alertas.json e o bloco do resultado.txt
# --------------------------------------------------------------------------

# O cabeçalho da aba "Rounds" e os campos da linha na 0.17.61: nada disto muda de lugar
ANTES = ("Adversário", "Round", "Side", "Mapa", "Resultado", "Data", "Placar final", "Observação", "Gabarito",
         "Gabarito placar", "Nosso DEF 1", "Nosso DEF 2", "Nosso DEF 3", "Deles ATK 1", "Deles ATK 2", "Deles ATK 3",
         "Nosso ATK 1", "Nosso ATK 2", "Nosso ATK 3", "Deles DEF 1", "Deles DEF 2", "Deles DEF 3", "Gabarito bans",
         "Atom Kills", "Atom Died", "Atom Objetivo", "GMZ Kills", "GMZ Died", "GMZ Objetivo", "Hotancold Kills",
         "Hotancold Died", "Hotancold Objetivo", "Spiritz Kills", "Spiritz Died", "Spiritz Objetivo", "Kason Kills",
         "Kason Died", "Kason Objetivo", "Gabarito kills", "OPK OR OPD", "Nome", "Gabarito OP", "Gabarito objetivo",
         "Conferir kills", "Bomb", "Link do round", "Atom Personagem", "GMZ Personagem", "Hotancold Personagem",
         "Spiritz Personagem", "Kason Personagem")
CAMPOS_ANTES = ("round", "map", "result", "opponent", "date", "note", "mark", "score", "bans", "ban_check", "kills",
                "kill_check", "op_name", "op_kind", "op_check", "obj", "obj_check", "side", "score_check", "kill_doubt",
                "bomb", "moments", "link", "picks")


def _old_sheet(monkeypatch, maps, path, source=None):
    """A planilha de um vídeo como a 0.17.61 a gravava: sem a coluna "Em dúvida"."""
    from r6rounds import report

    old = tuple(c for c in report.SHEET_COLUMNS if c[1] != "doubts")
    with monkeypatch.context() as patch:
        patch.setattr(report, "SHEET_COLUMNS", old)
        patch.setattr(report, "SHEET_HEADER", tuple(title for title, _, _ in old))
        path.parent.mkdir(parents=True, exist_ok=True)
        report.write_sheet(maps, path, source)


def _positions(maps):
    return [(m.number, n) for m in maps for n in range(1, len(m.rounds) + 1)]


def test_the_doubt_column_is_the_last_one_and_the_others_did_not_move():
    from r6rounds.report import DOUBT_NAMES, SHEET_COLUMNS, SHEET_HEADER, SheetRow, doubt_marks, doubts_text, read_doubts

    assert len(ANTES) == 51 and SHEET_HEADER == ANTES + ("Em dúvida",)
    assert SHEET_COLUMNS[-1][:2] == ("Em dúvida", "doubts") and SheetRow._fields == CAMPOS_ANTES + ("doubts",)
    # as marcas com o nome da coluna de cada uma, sempre na mesma ordem
    assert list(DOUBT_NAMES.items()) == [
        ("result", "Resultado"), ("kills", "Kills"), ("obj", "Objetivo"), ("bomb", "Bomb"), ("pick:Atom", "Atom Personagem"),
        ("pick:GMZ", "GMZ Personagem"), ("pick:Hotancold", "Hotancold Personagem"), ("pick:Spiritz", "Spiritz Personagem"),
        ("pick:Kason", "Kason Personagem")]
    assert {"Resultado", "Bomb", *DOUBT_NAMES.values()} - {"Kills", "Objetivo"} <= set(ANTES)
    assert doubts_text(frozenset({"bomb", "pick:GMZ", "kills"})) == "Kills; Bomb; GMZ Personagem" and doubts_text(()) == ""
    assert doubt_marks({"bomb", "kills", "marca do futuro"}) == ("kills", "bomb")
    assert read_doubts("Kills; Bomb; GMZ Personagem") == ("kills", "bomb", "pick:GMZ")
    assert read_doubts(" bomb ;KILLS; coisa de outra versão; ") == ("kills", "bomb")
    assert read_doubts("") == read_doubts(None) == ()
    for marks in ((), ("result",), tuple(DOUBT_NAMES)):
        assert read_doubts(doubts_text(marks)) == marks


def test_the_sheet_says_what_goes_as_a_question_mark(tmp_path, monkeypatch):
    from r6rounds.report import doubts_text, read_sheet, sheet_rows, write_sheet

    maps, source = _zoo(), _source()
    alerts = C.conferir(maps, source, estrito=True)
    marks = C.marcas(alerts)
    rows = sheet_rows(maps, source, alerts=alerts)
    assert [set(r.doubts) for r in rows] == [set(marks.get(key, ())) for key in _positions(maps)]
    assert [doubts_text(r.doubts) for r in rows][:8] == [
        "Resultado", "Kills", "Resultado; Bomb", "Kills", "Kills; Bomb", "Kills; Atom Personagem", "Objetivo", ""]
    assert not any(r.doubts for r in rows[8:])
    # sem os alertas, a conferência é feita ali, com o vídeo que foi dado; com a lista vazia, nenhuma marca
    assert sheet_rows(maps, source) == rows and sheet_rows(maps) == sheet_rows(maps, None, alerts=alerts)
    clean = sheet_rows(maps, source, alerts=[])
    assert not any(r.doubts for r in clean) and [r._replace(doubts=()) for r in rows] == clean       # só o campo novo muda
    # só o nível "?" marca: um "conferir" ou um "só para saber" num campo não aparece na coluna
    soft = [Alerta("kill_depois_de_morto", CONFERIR, 1, "Villa", 9, "Kills", ("kills",)),
            Alerta("kill_fraca_uma_tela", SABER, 1, "Villa", 9, "Kills", ("kills",))]
    assert sheet_rows(maps, source, alerts=soft) == clean
    # pasta nova: a planilha lida tem as marcas; pasta antiga: nenhuma, e todo o resto igual
    (tmp_path / "nova").mkdir()
    write_sheet(maps, tmp_path / "nova" / "planilha.xlsx", source, alerts=alerts)
    new = read_sheet(tmp_path / "nova" / "planilha.xlsx")
    assert [r.doubts for r in new] == [r.doubts for r in rows]
    _old_sheet(monkeypatch, maps, tmp_path / "antiga" / "planilha.xlsx", source)
    old = read_sheet(tmp_path / "antiga" / "planilha.xlsx")
    assert all(r.doubts == () for r in old) and len(old) == len(new) == 21
    assert old == [r._replace(doubts=()) for r in new]


def test_the_folder_of_a_video_has_the_alerts_the_block_and_the_column(tmp_path):
    from r6rounds.report import SHEET_FILE, combined_rows, read_sheet, sheet_rows, write_combined_sheet, write_outputs

    maps, source = _zoo(), _source()
    alerts = C.conferir(maps, source, kills_note="GMZ quase sem kill nem morte lida", estrito=True)
    before = pickle.dumps(maps)
    out = write_outputs(source, maps, tmp_path / "res" / f"Fulanos_6_22_{VIDEO}", timing="12 min", alerts=alerts)
    assert pickle.dumps(maps) == before
    assert C.ler(out) == alerts and C.video_gravado(out) == {"id": VIDEO, "titulo": "Fulanos 6/22"}
    text = (out / "resultado.txt").read_text(encoding="utf-8")
    assert text.endswith(f"\n\nTempo: 12 min\n\n{C.texto(alerts)}\n") and text.count("\nAlertas (") == 1
    assert "[conferir]: GMZ quase sem kill nem morte lida." in text
    rows = read_sheet(out / SHEET_FILE)
    assert [r.doubts for r in rows] == [r.doubts for r in sheet_rows(maps, source, alerts=alerts)] and any(r.doubts for r in rows)
    # quem refaz uma pasta não tem os alertas: a conferência é feita na gravação (sem o aviso do vídeo inteiro)
    again = write_outputs(source, maps, tmp_path / "res" / f"refeita_{VIDEO}")
    assert C.ler(again) == C.conferir(maps, source) == [a for a in alerts if a.regra != "aviso_do_video"]
    assert (again / "resultado.txt").read_text(encoding="utf-8").endswith(f"\n\n{C.texto(C.ler(again))}\n")
    assert [r.doubts for r in read_sheet(again / SHEET_FILE)] == [r.doubts for r in rows]
    # vídeo sem nada para conferir: o arquivo com a lista vazia (não é pasta antiga) e o bloco dizendo que não há
    calm = [_doze({n: {"side": "ATK" if n <= 6 else "DEF"} for n in range(1, 13)}, name="Bank")]
    quiet = write_outputs(_source("zyxWVU_987-"), calm, tmp_path / "limpo" / "CAG_7_1_zyxWVU_987-")
    assert C.ler(quiet) == [] and (quiet / "resultado.txt").read_text(encoding="utf-8").endswith("\n\nAlertas: nenhum.\n")
    assert all(r.doubts == () for r in read_sheet(quiet / SHEET_FILE))
    # a planilha geral do conjunto junta as pastas, com a coluna
    together = combined_rows(tmp_path / "res")
    assert len(together) == 2 * len(rows) and [r.doubts for r in together] == 2 * [r.doubts for r in rows]
    path = write_combined_sheet(tmp_path / "res")
    assert path is not None and [r.doubts for r in read_sheet(path)] == [r.doubts for r in together]


def test_the_general_sheet_still_works_with_old_and_new_folders(tmp_path, monkeypatch):
    from r6rounds.report import SHEET_FILE, combined_rows, read_sheet, write_combined_sheet, write_sheet

    maps, source = _zoo(), _source()
    (tmp_path / f"Fulanos_6_22_{VIDEO}").mkdir()
    write_sheet(maps, tmp_path / f"Fulanos_6_22_{VIDEO}" / SHEET_FILE, source)
    _old_sheet(monkeypatch, maps, tmp_path / "Fulanos_6_23_qrsTUV_456-" / SHEET_FILE, _source("qrsTUV_456-"))
    rows = combined_rows(tmp_path)
    assert len(rows) == 42 and sum(bool(r.doubts) for r in rows) == 7
    assert {r.link[32:43] for r in rows if r.doubts and r.link} == {VIDEO}         # (as marcas são as da pasta nova)
    path = write_combined_sheet(tmp_path)
    assert path is not None and [r.doubts for r in read_sheet(path)] == [r.doubts for r in rows]


def test_the_copy_buttons_copy_the_same_as_before(monkeypatch):
    """A coluna nova não entra em nenhum botão de copiar, e os alertas não mudam o que eles copiam."""
    from r6rounds import report

    maps, source = _zoo(), _source()
    copied = (report.sheet_tsv(maps, source), [report.opening_tsv(m) for m in maps], [report.killfeed_tsv(m) for m in maps],
              [report.date_tsv(m, source) for m in maps], [report.sheet_text(m) for m in maps])
    assert all("doubts" not in [field for _, field, _ in columns]
               for columns in (report.WL_COLUMNS, report.KILL_COLUMNS, report.OP_COLUMNS))
    assert len(copied[0].splitlines()) == 21 and all(len(line.split("\t")) == len(report.WL_COLUMNS)
                                                     for line in copied[0].splitlines())
    everything = [Alerta("wl_nao_lido", DUVIDA, m.number, m.name, n, "W/L", ("result", "bomb", "kills", "obj", "pick:Atom"))
                  for m in maps for n in range(1, len(m.rounds) + 1)]
    monkeypatch.setattr(C, "conferir", lambda *a, **k: list(everything))
    assert all(len(r.doubts) == 5 for r in report.sheet_rows(maps, source))
    assert copied == (report.sheet_tsv(maps, source), [report.opening_tsv(m) for m in maps],
                      [report.killfeed_tsv(m) for m in maps], [report.date_tsv(m, source) for m in maps],
                      [report.sheet_text(m) for m in maps])


def test_what_the_analyst_gave_for_the_live_is_no_longer_a_doubt(tmp_path, monkeypatch):
    """Pasta analisada antes de o analista dar o round, as kills ou quem plantou (``video.ROUND_FIXES`` e as outras):
    a planilha geral e o envio leem a linha com o que ele deu, e a marca daquele campo sai junto."""
    from r6rounds import video
    from r6rounds.report import read_sheet, up_to_date, write_sheet

    maps, source = _zoo(), _source()
    write_sheet(maps, tmp_path / "planilha.xlsx", source)
    rows = read_sheet(tmp_path / "planilha.xlsx")
    assert [r.doubts for r in rows[:7]] == [("result",), ("kills",), ("result", "bomb"), ("kills",), ("kills", "bomb"),
                                            ("kills", "pick:Atom"), ("obj",)]
    assert up_to_date(rows, "live_inventada") == rows
    monkeypatch.setitem(video.ROUND_FIXES, "live_inventada", {("Villa", 3): "W"})
    monkeypatch.setitem(video.KILL_FIXES, "live_inventada", {("Villa", 2): {"Atom": 2, "GMZ": 3}, ("Villa", 5): {"Atom": 4}})
    monkeypatch.setitem(video.OBJECTIVE_FIXES, "live_inventada", {("Villa", 7): "GMZ"})
    fixed = up_to_date(rows, "live_inventada")
    assert [r.doubts for r in fixed[:7]] == [("result",), (), ("bomb",), ("kills",), ("bomb",), ("kills", "pick:Atom"), ()]
    assert (fixed[2].result, fixed[1].kill_doubt, fixed[6].obj[1]) == ("W", "", "TRUE")
    assert [r.doubts for r in fixed[7:]] == [r.doubts for r in rows[7:]]


def test_the_analysis_survives_a_count_with_a_defect_and_says_so_in_its_log(tmp_path, monkeypatch, contas):
    """A análise de verdade (``job.analyze_video``, com a varredura trocada pelos mapas prontos): a conta com defeito não
    a derruba, os arquivos saem todos, os alertas das outras contas vão para a pasta e o log diz qual conta falhou."""
    from r6rounds import job

    C.conta("plant_cedo")(
        lambda v: [dataclasses.replace(v.alerta("plant_cedo", v.rounds()[0], motivo="Plant cedo."), round=None)])
    C.conta("plant_sem_hora")(lambda v: [v.alerta("plant_sem_hora", v.rounds()[0], motivo="Plant do Atom sem a hora lida.")])
    monkeypatch.setattr(job, "scan", lambda *_a, **_k: _video())
    settings = job.JobSettings(output_dir=tmp_path / "out", videos_dir=tmp_path / "videos")
    source = VideoSource(path=tmp_path / "v.mp4", title="Fulanos 6/22", video_id=VIDEO, date="2025-06-22")
    logs: list[str] = []
    result = job.analyze_video(job.Fetched(f"https://youtu.be/{VIDEO}", source, 1.0), None, settings, log=logs.append)
    assert [a.regra for a in result.alerts] == ["ia_resumo", "plant_sem_hora"]       # (a 1ª diz que não há chave da IA do Google)
    assert [line for line in logs if line.startswith("Alertas:")] == [
        "Alertas: a conta de plant_cedo deu erro e os alertas dela não saíram (ValueError: plant_cedo: None no lugar de um "
        "número inteiro). O resto da análise não muda."]
    out = result.out_dir
    assert C.ler(out) == result.alerts and (out / "planilha.xlsx").exists() and (out / "rounds.csv").exists()
    text = (out / "resultado.txt").read_text(encoding="utf-8")
    assert "Alertas (1 para conferir, 1 só para saber):" in text
    # a conta que deu erro não foi feita: a live não pode sair como conferida
    assert not result.veredito.pode() and "uma conta da conferência deu erro (plant_cedo)" in result.veredito.falta
    assert "uma conta da conferência deu erro (plant_cedo)" in text and "pode enviar" not in text


def test_the_job_checks_after_the_fixes_and_before_writing():
    """A chamada da análise: depois dos consertos por link, antes de gravar, com o aviso do vídeo inteiro; e os alertas
    seguem para a pasta, para o ``JobResult`` e para a planilha refeita depois da conferência com o gabarito."""
    from r6rounds import job

    source = inspect.getsource(job.analyze_video)
    fixes, check, write, result = (source.index(text) for text in (
        "for fix in (apply_round_fixes, apply_opening_fixes, apply_kill_fixes, apply_objective_fixes)",
        "alerts = conferencia.conferir(maps, source, kills_note=stats.kills_note, log=log, falhas=falhas)",
        "write_outputs(source, maps, out_dir,", "JobResult(source, maps, out, kills_note=stats.kills_note, alerts=alerts, veredito=found)"))
    assert fixes < check < write < result and "alerts=alerts," in source[write:result]
    # o veredito da live: a mesma conta para a pasta, a planilha e a janela
    assert check < source.index("found = veredito.dar(maps, source, alerts, falhas)") < write and "veredito=found)" in source[write:result]
    assert "alerts=result.alerts, veredito=result.veredito" in inspect.getsource(job.finish_video)
