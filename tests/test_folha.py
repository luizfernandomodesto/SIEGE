"""A folha final da rodada (``folha``): cada "?" uma vez só, com link, e nada gravado por ela. Os vídeos e os nomes são inventados."""

from __future__ import annotations

import html
import json
import re
from types import SimpleNamespace

import pytest

from r6rounds import conferencia as C
from r6rounds import folha as F
from r6rounds import killfeed as KF
from r6rounds import veredito as V
from r6rounds.bans import MapBans
from r6rounds.job import JobResult, JobSettings, finish_video
from r6rounds.momentos import DEATH, KILL, PLANT, Moment
from r6rounds.releitura import NONE, Row
from r6rounds.report import KILL_NAMES, write_outputs
from r6rounds.rounds import MatchMap, RoundEvent
from r6rounds.video import VideoSource

SOURCE = VideoSource(path=None, title="vs Inventados - 28/12", video_id="abcDEF_123-", date="2026-12-28")
BOMBS = ("(Bank) CEO", "(Bank) Open Area", "(Bank) Tellers", "(Bank) Basement")
BANS = MapBans(["MON"] * 12, True)
ELIMINADOS = "ENEMIES ELIMINATED"
ACES = dict.fromkeys(KILL_NAMES, "ace")


def _kills(t=431.0, opponent="Fulano.XYZ", clock="1:59", **more):
    return KF.RoundKills({}, {"Kason"}, [KF.FeedEvent(t, "morte", "Kason", 1, 5, lines=1)], objective=more.pop("objective", ("Atom", "plant")),
                         reread=[Row(t, opponent, "Kason", 5, 5, (900.0, 900.0))], moments=[Moment("Kason", DEATH, clock, t, "", opponent)], **more)


def _round(n, **more):
    more = {"kills": _kills(100.0 * n - 20), "bomb": BOMBS[n % 4], "side": "ATK" if n <= 6 else "DEF", "picks": ACES, **more}
    motivo = more.pop("lido", "")
    ev = RoundEvent(100.0 * n, 100.0 * n + 2, n, more.pop("result", "W"), "texto", 0.9, **more)
    if motivo:
        ev.readings = [SimpleNamespace(reading=SimpleNamespace(reason_text=motivo))]
    return ev


def _maps(bans=None, **changed):
    return [MatchMap(1, [_round(n, **changed.get(f"r{n}", {})) for n in range(1, 13)], "Bank", bans=bans or BANS)]


def _quatro_kills(**more):
    """Round ganho por eliminação com 4 kills nossas, e uma morte deles sem kill nossa."""
    return KF.RoundKills({"Atom": 4}, set(), [KF.FeedEvent(350.0 + i, "kill", "Atom", 1, 5, lines=1) for i in range(4)], **{
        "moments": [Moment("Atom", KILL, "1:00", 350.0 + i, "", f"Rival{i}.XYZ") for i in range(4)], "theirs": [(360.0, "morte")],
        "reread": [], **more})


def _pasta(raiz, maps, nome="video_a", source=SOURCE, alertas=None):
    alertas = C.conferir(maps, source) if alertas is None else alertas
    out = raiz / nome
    found = V.dar(maps, source, alertas)
    write_outputs(source, maps, out, alerts=alertas, veredito=found)
    return JobResult(source, maps, out, alerts=alertas, veredito=found)


def _perguntas(maps, alertas=None, vistos=()):
    return F.perguntas(F.dados(maps, SOURCE), C.conferir(maps, SOURCE) if alertas is None else alertas, vistos)


def _texto(caminho) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", caminho.read_text(encoding="utf-8").split("<main>")[1]))


def test_every_doubt_of_the_sheets_is_asked_once_with_a_link():
    bans = MapBans(["MON"] * 11 + ["?"], True)
    maps = _maps(bans, r1={"result": "?"}, r2={"bomb": "?"}, r3={"picks": {**ACES, "GMZ": "?", "Atom": "?"}},
                 r4={"kills": _kills(380.0, objective=(None, "plant"))}, r5={"kills": _kills(480.0, clock="?")},
                 r6={"kills": _kills(580.0, opponent="?")}, r7={"kills": _kills(680.0, unread=[(600.0, 690.0)], not_read=True)})
    lista = _perguntas(maps)
    duvidas = [(p["round"], p["grupo"]) for p in lista if p["duvida"]]
    assert sorted(duvidas) == sorted([(0, "Bans"), (1, "W/L"), (2, "Bomb"), (3, "Personagem"), (4, "Objetivo"), (5, "Relógio"), (7, "Kills")])
    assert len({(p["mapa"], p["round"], p["grupo"]) for p in lista}) == len(lista)
    assert all(re.fullmatch(r"https://www\.youtube\.com/watch\?v=abcDEF_123-&t=\d+s", p["link"]) for p in lista)
    assert next(p for p in lista if p["grupo"] == "Personagem")["pergunta"] == "Com que personagem estavam Atom e GMZ?"
    # o nome do adversário tem a lista dele, e não entra duas vezes
    nomes = F.dados(maps, SOURCE)["nomes"]
    assert [(x["round"], x["quem"], x["matou"]) for x in nomes] == [(6, "Kason", False)] and nomes[0]["link"].endswith("&t=575s")


def test_the_bomb_nobody_saw_is_his_and_the_rest_is_on_the_image():
    maps = _maps(r2={"bomb": "?"}, r4={"kills": _kills(380.0, objective=(None, "plant"))})
    assert {(p["round"], p["secao"]) for p in _perguntas(maps)} == {(2, F.SO_VOCE), (4, F.IMAGEM)}
    # a bomb que apareceu em dúvida tem o que olhar
    maps[0].rounds[1].notes.append(f"{__import__('r6rounds.bombsite', fromlist=['x']).UNSURE_NOTE}: duas telas")
    [bomb] = [p for p in _perguntas(maps) if p["round"] == 2]
    assert bomb["secao"] == F.IMAGEM and bomb["porque"]


def test_many_alerts_of_one_thing_are_one_question_and_seen_ones_leave():
    def alerta(nivel, celula, motivo, campos=()):
        return C.Alerta("releitura_kills", nivel, 1, "Bank", 4, celula, campos, "", "?", motivo, 380.0, "https://x/&t=380s")

    juntos = [alerta(C.CONFERIR, "Kills", "um"), alerta(C.CONFERIR, "Morte", "dois"), alerta(C.CONFERIR, "Kills (IA)", "três")]
    [p] = _perguntas(_maps(), juntos)
    assert p["grupo"] == "Kills" and p["porque"] == ["um", "dois", "três"] and not p["duvida"]
    assert _perguntas(_maps(), juntos, {C.chave(a) for a in juntos}) == []
    # o "?" continua na lista mesmo com o alerta visto
    duvida = C.Alerta("bomb_nao_vista", C.DUVIDA, 1, "Bank", 4, "Bomb", (C.BOMB,), leu="?", motivo="m")
    [p] = _perguntas(_maps(r4={"bomb": "?"}), [duvida], {C.chave(duvida)})
    assert p["duvida"] and p["link"]


@pytest.mark.parametrize("linha, diz", [
    (("Beltrano.XYZ", "Fulano.XYZ"), "Só 4 kills nossas porque Beltrano.XYZ matou o próprio companheiro Fulano.XYZ em 6:00 do vídeo (TK deles)."),
    ((NONE, "Fulano.XYZ"), "Só 4 kills nossas porque Fulano.XYZ morreu sozinho em 6:00 do vídeo (queda ou o próprio explosivo)."),
    (None, "Só 4 kills nossas porque um adversário morreu sem kill nossa em 6:00 do vídeo (TK deles ou morte sozinho).")])
def test_why_only_four_kills(linha, diz):
    relida = [Row(360.0, *linha, 5, 5, (900.0, 900.0))] if linha else []
    fraca = [Row(360.0, *linha, 0, 1, (5.0, 900.0))] if linha else []       # (o morto é certo, quem matou não)
    [x] = F.dados(_maps(r4={"lido": ELIMINADOS, "kills": _quatro_kills(reread=fraca)}), SOURCE)["explica"]
    assert "um adversário morreu sem kill nossa" in x["texto"]
    maps = _maps(r4={"lido": ELIMINADOS, "kills": _quatro_kills(reread=relida)})
    [x] = F.dados(maps, SOURCE)["explica"]
    assert x["texto"] == diz and x["link"].endswith("&t=355s") and not [p for p in _perguntas(maps) if p["grupo"] == "Kills" and p["duvida"]]


def test_a_rival_that_dropped_a_long_pause_and_a_cut_round():
    maps = _maps(r4={"lido": ELIMINADOS, "kills": _quatro_kills(theirs=[(360.0, "saiu")])}, r8={"placeholder": True}, r10={"kills": _kills(980.0, start_missing=True)})
    for ev in maps[0].rounds[11:]:                     # (o round 12 acaba 9 minutos depois do 11)
        ev.t_start, ev.t_end = 1640.0, 1642.0
    textos = {x["round"]: x["texto"] for x in F.dados(maps, SOURCE)["explica"]}
    assert textos[4] == "Só 4 kills nossas porque um adversário caiu da partida em 6:00 do vídeo."
    assert textos[8] == "O programa não achou no vídeo o aviso do fim deste round: o W/L (W) veio do placar."
    assert textos[10].startswith("Round cortado: a gravação começou") and textos[12].startswith("Pausa longa")


def test_rounds_out_of_the_video_are_one_question():
    maps = _maps(**{f"r{n}": {"before_recording": True, "kills": None, "bomb": None, "picks": {}} for n in (1, 2, 3)})
    fora = [p for p in _perguntas(maps) if p["round"] in (0, 1, 2, 3)]
    assert [(p["grupo"], p["secao"], p["pergunta"]) for p in fora] == [
        (F.FORA, F.SO_VOCE, "O que aconteceu nos rounds 1 a 3? Não estão no vídeo.")]


def test_the_name_the_ai_read_is_only_a_suggestion(tmp_path):
    """Aparece na folha, e em nenhum outro arquivo da pasta."""
    maps = _maps(r6={"kills": _kills(580.0, opponent="?")})
    result = _pasta(tmp_path / "lote", maps)
    antes = {p.name: p.read_bytes() for p in result.out_dir.iterdir() if p.is_file()}
    F.guardar_ia(result.out_dir, [("gemini-x", "respondeu"), ("gemini-y", "503/ocupado"), ("gemini-y", "503/ocupado")],
                 {1: {6: [(581.0, "Sicrano.XYZ", "Kason"), (500.0, "Outro.XYZ", "Kason")]}}, nova=True)
    assert F.gravar_video(result)
    texto = _texto(F.refazer(tmp_path / "lote"))
    assert "sugestão da IA: Sicrano.XYZ" in texto and "Pedidos à IA: gemini-x: respondeu (1); gemini-y: 503/ocupado (2)." in texto
    assert {n: (result.out_dir / n).read_bytes() for n in antes} == antes
    nome = F.dados(maps, SOURCE)["nomes"][0]
    for linhas in ([(590.0, "Sicrano", "Kason")], [(580.0, "A", "Kason"), (581.0, "B", "Kason")], [(580.0, "?", "Kason")],
                   [(580.0, "Atom", "Kason")], [(580.0, "Kason", "Sicrano")]):      # longe, dois nomes, sem nome, um dos nossos, ao contrário
        assert F.sugestao(nome, {"linhas": {"1": {"6": linhas}}}) == ""
    assert F.sugestao(nome, None) == ""


def test_the_name_the_program_read_again_is_only_a_suggestion(tmp_path):
    """O nome que a releitura viu na linha do lance: um só é sugestão; com duas kills quase juntas saem os dois, para ele olhar."""
    def rk(times, *rows):
        return KF.RoundKills({"Atom": len(times)}, set(), [KF.FeedEvent(t, "kill", "Atom", 1, 5, lines=1) for t in times],
                             moments=[Moment("Atom", KILL, "1:20", t, "", "?") for t in times],
                             reread=[Row(t, who, dead, 3, 5, (900.0, 90.0)) for t, who, dead in rows])

    def releu(kills): return [x["releu"] for x in F.dados(_maps(r6={"kills": kills}), SOURCE)["nomes"]]
    um = rk([560.0], (560.5, "Atom", "Fulano.XYZ"), (560.5, "Kason", "Outro.XYZ"), (590.0, "Atom", "Longe.XYZ"), (560.6, "Atom", "Kason"), (561.0, "Atom", "?"))
    par = rk([560.0, 561.5], (561.5, "Atom", "Beltrano.XYZ"), (560.0, "Atom", "Fulano.XYZ"))
    assert releu(um) == [["Fulano.XYZ"]] and releu(par) == [["Fulano.XYZ", "Beltrano.XYZ"]] * 2
    ja = rk([560.0], (560.0, "Atom", "Fulano.XYZ"))
    ja.kills["Kason"] = 1                                                                          # (quem já morreu para outro)
    ja.events.append(KF.FeedEvent(580.0, "kill", "Kason", 1, 5, lines=1))
    ja.moments.append(Moment("Kason", KILL, "1:00", 580.0, "", "Fulano.XYZ"))
    assert releu(ja) == [[]]
    for nome, kills, diz in (("um", um, "o programa releu: Fulano.XYZ"), ("par", par, "o programa releu Fulano.XYZ e Beltrano.XYZ perto daqui")):
        result = _pasta(tmp_path / nome, _maps(r6={"kills": kills}))
        antes = {p.name: p.read_bytes() for p in result.out_dir.iterdir() if p.is_file()}
        F.gravar_video(result)
        assert diz in _texto(F.refazer(tmp_path / nome)) and {n: (result.out_dir / n).read_bytes() for n in antes} == antes
    nome = {k: x for k, x in F.dados(_maps(r6={"kills": um}), SOURCE)["nomes"][0].items() if k != "releu"}
    assert "releu" not in F._nome(nome, "", None)                                                  # (a folha gravada antes ainda abre)


def test_two_kills_almost_together_never_get_each_others_name(tmp_path):
    """Duas kills do mesmo jogador com 1,5 s entre elas: nem com a IA lendo só a outra linha o nome dela vira sugestão."""
    rk = KF.RoundKills({"Atom": 2}, set(), [KF.FeedEvent(t, "kill", "Atom", 1, 5, lines=1) for t in (560.0, 561.5)], reread=[],
                       moments=[Moment("Atom", KILL, "1:20", 560.0, "", "?"), Moment("Atom", KILL, "1:18", 561.5, "", "Beltrano.XYZ")])
    result = _pasta(tmp_path / "lote", _maps(r6={"kills": rk}))
    F.gravar_video(result)
    [nome] = F.dados(result.maps, SOURCE)["nomes"]
    for linhas in ([(561.5, "Atom", "Beltrano.XYZ")], [(563.9, "Atom", "Beltrano.XYZ")],
                   [(560.0, "Atom", "Sicrano.XYZ"), (561.5, "Atom", "Beltrano.XYZ")]):
        F.guardar_ia(result.out_dir, [], {1: {6: linhas}}, nova=True)
        ia = json.loads((result.out_dir / F.IA).read_text(encoding="utf-8"))
        assert F.sugestao(nome, ia) == "" and "Beltrano.XYZ" in F.duvidosos(nome, ia)
        texto = _texto(F.refazer(tmp_path / "lote"))
        assert "sugestão da IA:" not in texto and "sem sugestão: há outra kill quase junto" in texto


def test_the_sheet_held_by_excel_is_said_and_the_live_is_not_ready(tmp_path, monkeypatch):
    """A planilha.xlsx presa: a nova fica na planilha_nova.xlsx, e a folha diz; fechado o Excel, ela entra no lugar e o aviso some."""
    from r6rounds import report

    result = _pasta(tmp_path / "lote", _maps())
    F.gravar_video(result)
    (result.out_dir / report.NEW_SHEET_FILE).write_bytes((result.out_dir / report.SHEET_FILE).read_bytes())
    (result.out_dir / report.STALE_FILE).write_text(report.NEW_SHEET_FILE, encoding="utf-8")
    trocar = report.os.replace

    def presa(de, para):
        if str(para).endswith(report.SHEET_FILE):
            raise PermissionError("em uso")
        trocar(de, para)

    with monkeypatch.context() as m:
        m.setattr(report.os, "replace", presa)
        texto = _texto(F.refazer(tmp_path / "lote"))
    assert "Não envie ainda" in texto and "planilha_nova.xlsx" in texto and "ode enviar" not in texto and "Prontas para enviar: 0 de 1." in texto
    texto = _texto(F.refazer(tmp_path / "lote"))
    assert "Não envie ainda" not in texto and "Prontas para enviar: 1 de 1." in texto


def test_the_requests_add_up_only_within_the_same_analysis(tmp_path):
    F.guardar_ia(tmp_path, [("m", "503/ocupado")], {1: {1: []}}, nova=True)
    F.guardar_ia(tmp_path, [("m", "503/ocupado"), ("m", "respondeu")], {2: {1: []}}, nova=False)
    data = json.loads((tmp_path / F.IA).read_text(encoding="utf-8"))
    assert data["pedidos"] == [["m", "503/ocupado", 2], ["m", "respondeu", 1]] and set(data["linhas"]) == {"1", "2"}
    F.guardar_ia(tmp_path, [], {}, nova=True)
    assert F.pedidos_texto(json.loads((tmp_path / F.IA).read_text(encoding="utf-8"))) == ""


def test_one_page_for_the_whole_set_and_the_same_question_numbers(tmp_path):
    """Duas lives (em subpastas diferentes) numa página só, na ordem da data, pelo caminho de verdade (``finish_video``)."""
    lote = tmp_path / "lote"
    settings = JobSettings(output_dir=lote, results_root=lote)
    logs = []
    novo = VideoSource(path=None, title="vs <Outros> - 03/01", video_id="ghiJKL_456-", date="2027-01-03")
    finish_video(_pasta(lote / "lote_parte_2", _maps(r2={"bomb": "?"}), "video_b", novo), settings, log=logs.append)
    finish_video(_pasta(lote / "lote_parte_1", _maps()), settings, log=logs.append)
    pagina = lote / F.ARQUIVO
    texto = _texto(pagina)
    assert any(str(pagina) in x for x in logs) and "Prontas para enviar: 1 de 2." in texto
    assert texto.index("vs Inventados") < texto.index("vs <Outros>") and "Pode enviar" in texto and "Travou em: Bomb (1)." in texto
    assert "<Outros>" not in pagina.read_text(encoding="utf-8")                       # (o título do vídeo não vira HTML)
    assert re.findall(r">(\d+)\.</span><b>(Strats|Bank round 2)", pagina.read_text(encoding="utf-8")) == [("1", "Strats"), ("2", "Bank round 2"), ("3", "Strats")]
    # a live de uma versão sem a folha é dita, e não some
    _pasta(lote, _maps(), "video_antigo")
    assert "Fora desta folha" in _texto(F.refazer(lote)) and "video_antigo" in _texto(pagina)


def test_the_page_follows_the_alerts_written_later(tmp_path):
    """A IA respondeu depois da análise: a folha do conjunto muda com o ``alertas.json``."""
    lote = tmp_path / "lote"
    result = _pasta(lote / "lote_parte_1", _maps())
    F.gravar_video(result)
    F.atualizar(result.out_dir)
    assert not (lote / F.ARQUIVO).exists()                         # (sem folha, não cria nenhuma)
    F.refazer(lote)
    novo = C.Alerta("ia_kills", C.CONFERIR, 1, "Bank", 3, "Kills (IA)", motivo="A IA leu outra coisa.", t=280.0)
    C.gravar(result.out_dir, [novo], SOURCE, V.dar(result.maps, SOURCE, [novo]))
    F.atualizar(result.out_dir)
    assert "A IA leu outra coisa." in _texto(lote / F.ARQUIVO) and "Prontas para enviar: 0 de 1." in _texto(lote / F.ARQUIVO)


def test_an_error_never_stops_the_analysis_nor_leaves_the_old_page_as_new(tmp_path, monkeypatch, caplog):
    result = _pasta(tmp_path / "lote", _maps())
    assert F.gravar_video(result)
    monkeypatch.setattr(F, "dados", lambda *_: 1 / 0)
    finish_video(result, JobSettings(output_dir=tmp_path / "lote", results_root=tmp_path / "lote"), log=lambda _: None)
    assert not (result.out_dir / F.DADOS).exists() and "não entra na folha_final.html" in caplog.text
    # os alertas que não foram gravados nunca viram "pode enviar"
    monkeypatch.undo()
    F.gravar_video(result)
    (result.out_dir / C.SEM_GRAVAR).write_text("x", encoding="utf-8")
    assert "Prontas para enviar: 0 de 1." in _texto(F.refazer(tmp_path / "lote"))


def test_a_live_with_no_map_is_on_the_page(tmp_path):
    result = _pasta(tmp_path / "lote", [])
    assert F.gravar_video(result)
    texto = _texto(F.refazer(tmp_path / "lote"))
    assert "Nenhum mapa achado no vídeo" in texto and "Prontas para enviar: 0 de 1." in texto


def test_plants_without_an_owner_are_one_question():
    rk = _kills(380.0, objective=(None, "plant"))
    rk.moments.append(Moment("?", PLANT, "1:54", 385.0))
    [p] = _perguntas(_maps(r4={"kills": rk}))
    assert p["grupo"] == "Objetivo" and p["duvida"]
    assert F._gabarito(SimpleNamespace(checks=None)) == []


@pytest.mark.parametrize("motivo, pergunta", [
    ("Plant nosso visto, sem dar para saber de quem.", "Quem plantou?"), ("Desativação nossa vista, sem dar para saber de quem.", "Quem desativou?"),
    ("Plant ou desativação nossa, sem dar para saber de quem: ou ele é nosso, ou nós desativamos.", "Alguém nosso plantou ou desativou? Quem?")])
def test_the_question_never_says_more_than_the_doubt(motivo, pergunta):
    [p] = _perguntas(_maps(), [C.Alerta("objetivo_sem_nome", C.DUVIDA, 1, "Bank", 4, "Objetivo", (C.OBJ,), motivo=motivo)])
    assert p["pergunta"] == pergunta


def test_what_is_not_in_the_video_is_not_on_the_image(tmp_path):
    fora = {f"r{n}": {"before_recording": True, "kills": None, "bomb": None, "picks": {}} for n in range(1, 7)}
    maps = _maps(MapBans(["?"] * 3 + ["MON"] * 6 + ["?"] * 3, True), **fora)
    alertas = [C.Alerta("ban_nao_lido", C.DUVIDA, 1, "Bank", 0, "Bans", leu="?", motivo="Os bans de Nosso ATK não estão no vídeo: nada gravado."),
               C.Alerta("comeco_nao_visto", C.CONFERIR, 1, "Bank", 7, "Kills e 1º duelo", motivo="O começo do round não está no vídeo.")]
    assert {p["secao"] for p in _perguntas(maps, alertas)} == {F.SO_VOCE}
    result = _pasta(tmp_path / "lote", maps, alertas=alertas)
    F.gravar_video(result)
    assert "5 de 12 rounds sem dúvida no que foi lido" in _texto(F.refazer(tmp_path / "lote"))


def test_a_second_analysis_forgets_the_first_and_sets_do_not_mix(tmp_path):
    result = _pasta(tmp_path / "lote", _maps(r2={"bomb": "?"}))
    F.gravar_video(result)
    F.guardar_ia(result.out_dir, [("m", "respondeu")], {}, nova=True)
    assert F.mais_recente(tmp_path) is None and F.refazer(tmp_path / "lote") and F.mais_recente(tmp_path) == tmp_path / "lote"
    assert F.refazer(tmp_path) is None                              # (a pasta de todos os conjuntos não junta as folhas deles)
    F.esquecer(result.out_dir)
    F.esquecer(tmp_path / "nao_existe")
    assert not (result.out_dir / F.DADOS).exists() and not (result.out_dir / F.IA).exists() and F.refazer(tmp_path / "lote") is None


def test_the_requests_of_one_live_never_go_to_the_next(tmp_path, monkeypatch):
    """O cliente da IA é o mesmo para a pasta inteira: a live que não abre não herda os pedidos da anterior."""
    from r6rounds import ia_feed, ia_google

    for nome in ("_descanso", "_caiu"):
        monkeypatch.setattr(ia_google.Cliente, nome, type(getattr(ia_google.Cliente, nome))())
    cliente = ia_google.Cliente("chave-inventada", enviar=lambda *_: (503, ""), dormir=lambda _: None)
    with pytest.raises(ia_google.SemResposta):
        cliente.perguntar({}, lambda d: d)
    assert cliente.pedidos and all("503" in o_que for _, o_que in cliente.pedidos)
    (tmp_path / "video_b").mkdir()
    ia_feed.de_uma_pasta(tmp_path / "video_b", cliente, log=lambda _: None)
    assert json.loads((tmp_path / "video_b" / F.IA).read_text(encoding="utf-8"))["pedidos"] == []
