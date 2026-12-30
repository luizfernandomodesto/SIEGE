"""O veredito da live (``veredito``, 0.17.66): "pode enviar para a oficial" ou a lista curta dos rounds para olhar antes.
Os vídeos e os nomes são inventados."""

from __future__ import annotations

import copy
import json
import zipfile
from types import SimpleNamespace

import pytest

from r6rounds import conferencia as C
from r6rounds import killfeed as KF
from r6rounds import veredito as V
from r6rounds.bans import MapBans
from r6rounds.momentos import DEATH, Moment
from r6rounds.report import KILL_NAMES, sheet_rows, write_outputs, write_sheet
from r6rounds.rounds import MatchMap, RoundEvent
from r6rounds.video import VideoSource

SOURCE = VideoSource(path=None, title="vs Inventados - 28/12", video_id="abcDEF_123-", date="2026-12-28")
BANS = MapBans(["ACE"] * 12, True)
TELA_UNICA, SO_UMA_VEZ = "live de uma tela só", "sem a segunda leitura"


def _kills(tiles=5, reread=(), opponent="Fulano.XYZ", **more):
    events = [KF.FeedEvent(431.0, "morte", "Kason", 1, tiles)]
    return KF.RoundKills({}, {"Kason"}, events, objective=("Atom", "plant"), reread=None if reread is None else list(reread),
                         moments=[Moment("Kason", DEATH, "1:59", 431.0, "", opponent)], **more)


def _round(n, **more):
    more = {"kills": _kills(), "bomb": "(Bank) Garage / Lounge", "side": "ATK" if n <= 6 else "DEF",
            "picks": dict.fromkeys(KILL_NAMES, "ace"), **more}
    return RoundEvent(100.0 * n, 100.0 * n + 2, n, more.pop("result", "W"), "texto", 0.9, **more)


def _maps(**changed):
    """Um mapa inteiro e bem lido; ``r4={...}``: o que muda no round 4."""
    return [MatchMap(1, [_round(n, **changed.get(f"r{n}", {})) for n in range(1, 13)], "Bank", bans=BANS)]


def _alert(level, n, cell="Kills", *, who="", rule="kills_faltam", mapa=1, t=50.0, children=(), why="Motivo inventado."):
    link = f"https://www.youtube.com/watch?v=abcDEF_123-&t={int(t)}s" if t is not None else ""
    return C.Alerta(rule, level, mapa, "Bank" if mapa else "", n, cell, (), who, "?", why, t, link, tuple(children))


def _dar(maps, alerts=(), falhas=()):
    return V.dar(maps, SOURCE, list(alerts), falhas, estrito=True)


def test_a_live_with_nothing_to_look_at_can_be_sent():
    found = _dar(_maps(), [_alert(C.SABER, 3)])                 # (os "só para saber" não pedem nada)
    assert found == V.Veredito() and found.pode() and found.titulo() == "Conferida: pode enviar para a oficial."
    assert found.linhas() == ["Veredito: Conferida: pode enviar para a oficial."] and found.nao_conferido() == ""


def test_each_round_is_listed_once_with_all_its_reasons():
    """Dois alertas e uma célula "?" sem alerta no mesmo round: uma linha só, com o mais sério primeiro e o ponto dele."""
    maps = _maps(r4={"bomb": "?"}, r9={"picks": {**dict.fromkeys(KILL_NAMES, "ace"), "GMZ": "?"}})
    found = _dar(maps, [_alert(C.CONFERIR, 4, who="Kason", t=410.0), _alert(C.DUVIDA, 4, "Objetivo", rule="objetivo_sem_autor", t=430.0),
                        _alert(C.CONFERIR, 2, "1º duelo", rule="releitura_duelo", t=210.0)])
    assert [(o.round, o.o_que) for o in found.olhar] == [
        (2, ("1º duelo",)), (4, ('Objetivo ("?")', "Kills do Kason", 'Bomb ("?")')), (9, ('Personagem do GMZ ("?")',))]
    assert found.olhar[1].link.endswith("&t=430s") and found.olhar[1].texto == 'Bank round 4: Objetivo ("?"), Kills do Kason, Bomb ("?")'
    assert found.olhar[2].link.startswith("https://www.youtube.com/watch?v=abcDEF_123-&t=")       # (sem alerta: o começo do round)
    assert found.titulo() == "Olhe 3 rounds antes de enviar." and not found.pode() and not found.falta
    # a célula que o alerta já explica não aparece duas vezes
    only = _dar(_maps(r4={"bomb": "?"}), [_alert(C.DUVIDA, 4, "Bomb", rule="bomb_nao_vista")])
    assert [o.o_que for o in only.olhar] == [('Bomb ("?")',)]


def test_every_kind_of_unread_cell_is_listed():
    for change, label in (({"result": "?"}, 'W/L ("?")'), ({"bomb": "?"}, 'Bomb ("?")'), ({"bomb": None}, "Bomb (em branco)"),
                          ({"picks": {}}, "Personagens (em branco)"), ({"kills": None}, "Kills (em branco)")):
        [look] = _dar(_maps(r5=change)).olhar
        assert look.round == 5 and label in look.o_que, change


@pytest.mark.parametrize(("maps", "alerts", "falhas", "said"), [
    (_maps(**{f"r{n}": {"kills": _kills(1, None)} for n in range(1, 13)}), (), (), TELA_UNICA),
    (_maps(**{f"r{n}": {"kills": _kills(5, None)} for n in range(1, 13)}), (), (), SO_UMA_VEZ),
    (_maps(r1={"before_recording": True, "kills": None}), (), (), "round 1 não está no vídeo"),
    (_maps(), (), ("plant_cedo",), "deu erro (plant_cedo)"),
    (_maps(), (_alert(C.CONFERIR, 0, "Vídeo", rule="aviso_do_video", mapa=0, t=None, why="O vídeo veio abaixo de 1080p."),), (), "1080p"),
    (_maps(**{f"r{n}": {"kills": None} for n in range(1, 13)}), (), (), "o kill feed não foi lido"),
    (_maps(**{f"r{n}": {"picks": {}} for n in range(1, 13)}), (), (), "os personagens não foram lidos"),
    (_maps(**{f"r{n}": {"bomb": None} for n in range(1, 13)}), (), (), "as bombs não foram lidas"),
    ([], (), (), "nenhum round foi achado"),
], ids=["tela-unica", "sem-releitura", "fora-do-video", "conta-com-erro", "video-inteiro", "sem-kill-feed", "sem-personagens", "sem-bombs",
        "sem-rounds"])
def test_what_was_not_checked_is_said_and_never_goes_as_ready(maps, alerts, falhas, said):
    """O pedido do analista: na dúvida, nunca "pode enviar", nem com todos os rounds da lista já vistos."""
    found = _dar(maps, alerts, falhas)
    assert found.falta and said in found.nao_conferido()
    everything = {key for look in found.olhar for key in look.chaves}
    for text in (found.titulo(), found.titulo(everything)):
        assert "pode enviar" not in text.lower()
    assert not found.pode() and not found.pode(everything)
    assert _dar(_maps()).pode()


@pytest.mark.parametrize("moments", [None, [Moment("Kason", DEATH, "?", 431.0, "", "Fulano.XYZ")]], ids=["a conta deu erro", "sem hora"])
def test_a_live_with_no_clock_at_all_is_not_ready(moments):
    """Um lance sem a hora tem o alerta dele; com todos sem, a conferência só conta para saber, e quem diz é o veredito."""
    maps = _maps()
    for ev in maps[0].rounds:
        ev.kills.moments = moments
    found = _dar(maps, C.conferir(maps, SOURCE, estrito=True))
    assert not found.pode() and found.nao_conferido().count("o relógio das kills não foi lido") == 1


def test_bans_nobody_looked_for_are_not_ready():
    """``--sem-bans``, ou a leitura antiga: sem alerta nenhum, o veredito diz (e em qual mapa, se não foi em todos)."""
    maps = [*_maps(), MatchMap(2, _maps()[0].rounds, "Border", bans=None)]
    assert _dar(maps).falta == ("os bans não foram lidos em Border",) and not _dar(maps).pode()
    maps[0].bans = None
    assert _dar(maps).falta == ("os bans não foram lidos",)


def test_without_the_check_there_is_no_ready_live():
    assert not V.dar(_maps(), SOURCE, None).pode() and "a conferência não rodou" in V.dar(_maps(), SOURCE, None).falta
    # a conta que dá erro não derruba a análise e não libera a live
    broken = V.dar([object()], SOURCE, [])
    assert not broken.pode() and "a conta do veredito deu erro" in broken.nao_conferido()
    assert V.do_resultado(SimpleNamespace(maps=_maps(), source=SOURCE, alerts=None)) is None
    assert V.do_resultado(SimpleNamespace(maps=_maps(), source=SOURCE, alerts=[])) == V.Veredito()


def test_the_unread_stretch_of_a_map_goes_to_its_rounds_or_to_the_whole_map():
    children = [(n, 100.0 * n, "") for n in (2, 3)]
    some = _dar(_maps(), [_alert(C.CONFERIR, 0, rule="releitura_nao_feita", children=children)])
    assert [o.round for o in some.olhar] == [2, 3] and not some.falta
    every = _dar(_maps(), [_alert(C.CONFERIR, 0, rule="releitura_nao_feita", children=[(n, 1.0, "") for n in range(1, 13)])])
    assert not every.olhar and every.falta == ("Bank: motivo inventado",)


def test_the_opponent_not_read_is_a_note_and_does_not_hold_the_live():
    found = _dar(_maps(r3={"kills": _kills(opponent="?")}))
    assert found.pode() and found.avisos == ('1 nome de adversário vai com "?" na aba Kill Timings (não muda kill, morte nem W/L).',)


def test_what_he_has_seen_leaves_the_list():
    alerts = [_alert(C.CONFERIR, 2), _alert(C.CONFERIR, 7), _alert(C.CONFERIR, 7, "1º duelo", rule="releitura_duelo")]
    found = _dar(_maps(r9={"picks": {}}), alerts)
    keys = [C.chave(a) for a in alerts]
    assert found.titulo(keys[:1]) == "Olhe 2 rounds antes de enviar."
    assert [o.round for o in found.falta_olhar(keys[:2])] == [7, 9]             # (dos dois alertas do round 7, viu um)
    assert [o.round for o in found.falta_olhar(keys)] == [9]                    # (a célula sem alerta não tem "Já vi")
    assert _dar(_maps(), alerts).titulo(keys) == "Você já viu 2 rounds: pode enviar para a oficial."


def test_nothing_that_was_read_changes():
    maps = _maps(r4={"bomb": "?"}, r8={"result": "?"}, r9={"kills": None})
    alerts = C.conferir(maps, SOURCE, estrito=True)
    before = copy.deepcopy(maps), sheet_rows(maps, SOURCE, alerts=alerts), list(alerts)
    _dar(maps, alerts)
    assert (maps, sheet_rows(maps, SOURCE, alerts=alerts), alerts) == before


def test_the_folder_says_the_same_as_the_window(tmp_path):
    """O mesmo veredito no alto do resultado.txt, no alto da aba "Alertas" da planilha e no alertas.json."""
    maps = _maps(r4={"bomb": "?"})
    alerts = C.conferir(maps, SOURCE, estrito=True)
    found = _dar(maps, alerts)
    assert found.olhar
    write_outputs(SOURCE, maps, tmp_path, alerts=alerts, veredito=found)
    lines = (tmp_path / "resultado.txt").read_text(encoding="utf-8").splitlines()
    at = lines.index(f"Veredito: {found.titulo()}")
    assert at < 5 and lines[at + 1].strip().startswith(found.olhar[0].texto) and "youtube.com/watch?v=abcDEF_123-&t=" in lines[at + 1]
    assert V.da_pasta(tmp_path) == found and C.ler(tmp_path) == alerts
    with zipfile.ZipFile(tmp_path / "planilha.xlsx") as z:
        book = z.read("xl/workbook.xml").decode()
        assert 'name="Alertas"' in book
        last = sorted(n for n in z.namelist() if n.startswith("xl/worksheets/sheet"))[-1]
        tab = z.read(last).decode()
    assert found.titulo() in tab.split("</row>")[0] and "Bank" in tab and "&amp;t=" in tab
    # sem veredito, a planilha é a de sempre
    write_sheet(maps, tmp_path / "outra.xlsx", SOURCE, alerts=alerts)
    with zipfile.ZipFile(tmp_path / "outra.xlsx") as z:
        assert 'name="Alertas"' not in z.read("xl/workbook.xml").decode()


def test_an_old_or_broken_folder_has_no_verdict(tmp_path):
    assert V.da_pasta(tmp_path) is None
    C.gravar(tmp_path, [], SOURCE)                              # (antes da 0.17.66)
    assert V.da_pasta(tmp_path) is None
    C.gravar(tmp_path, [], SOURCE, V.Veredito())
    assert V.da_pasta(tmp_path) == V.Veredito()
    path = tmp_path / C.ARQUIVO
    for bad in ({"olhar": [{"mapa": 1}], "falta": [], "avisos": []}, {"olhar": [], "falta": "texto", "avisos": []}, [], "x", {}):
        path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "veredito": bad}), encoding="utf-8")
        assert V.da_pasta(tmp_path) is None, bad                # (o que não dá para ler nunca vira "pode enviar")


def test_the_question_before_sending(tmp_path):
    assert V.pergunta(V.Veredito()) == "" and V.pergunta_da_pasta([(tmp_path, set())]) == ""
    looks = tuple(V.Olhar(1, "Bank", n, ("Kills",), chaves=(f"k{n}",)) for n in range(1, 21))
    text = V.pergunta(V.Veredito(looks, ("algo",)))
    assert text.startswith("Olhe 20 rounds antes de enviar.\n- Bank round 1: Kills\n") and text.endswith("\n\nEnviar mesmo assim?")
    assert f"- e mais {20 - V.NA_PERGUNTA} (veja a aba Alertas)" in text and "Não conferido: algo." in text
    assert V.pergunta(V.Veredito(looks), {f"k{n}" for n in range(1, 21)}) == ""
    assert V.quantos((V.Olhar(1, "Bank", 0, ()), V.Olhar(1, "Bank", 2, ()))) == "1 round e 1 mapa"
