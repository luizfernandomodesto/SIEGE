"""A IA grátis do Google (0.17.66): a folha, a comparação, os alertas, a cota e a chave. A rede é sempre falsa, a chave é inventada
e os nomes dos adversários também."""

import gzip
import json
import time
import urllib.error
from dataclasses import replace

import numpy as np
import pytest

from r6rounds import conferencia as C
from r6rounds import ajustes, ia_feed, ia_google, veredito
from r6rounds.killfeed import NAMES

CHAVE = "chave-INVENTADA-para-teste-0000"
RUIM = '{"error": {"code": 400, "message": "API key not valid. Please pass a valid API key."}}'
DO_DIA = '{"error": {"message": "Quota exceeded for metric: generate_requests_per_model_per_day, limit: 20"}}'
POR_MINUTO = '{"error": {"message": "Quota exceeded for metric: generate_requests_per_minute, limit: 5"}}'


def _esquecer(monkeypatch):
    """O programa acabou de abrir: nenhum modelo caiu."""
    for nome, valor in (("_descanso", {}), ("_caiu", {}), ("_falha", 0.0)):
        monkeypatch.setattr(ia_google.Cliente, nome, valor)


@pytest.fixture(autouse=True)
def _pc_limpo(tmp_path, monkeypatch):
    """Uma pasta de configuração só do teste, e a rede de verdade proibida."""
    monkeypatch.setenv("APPDATA", str(tmp_path / "config"))
    _esquecer(monkeypatch)
    monkeypatch.setattr(ia_feed, "POUCAS", 1)            # (as folhas daqui têm uma linha por round)
    monkeypatch.setattr(ia_google.urllib.request, "build_opener", lambda *_: pytest.fail("o teste foi à internet"))


def certo(*rounds):
    """A resposta do Google: ``rounds`` = {round: [(quem matou, quem morreu)]}."""
    dados = {"rounds": [{"round": n, "kills": [{"second": 60.0 + i, "killer": a, "victim": b, "sure": True}
                                               for i, (a, b) in enumerate(linhas)]} for r in rounds for n, linhas in r.items()]}
    return 200, json.dumps({"choices": [{"message": {"content": json.dumps(dados)}}]})


class Google:
    """O Google de mentira: ``respostas`` na ordem (a última se repete); exceção é levantada. Guarda o que foi pedido."""

    def __init__(self, *respostas):
        self.respostas, self.modelos, self.corpos, self.dormiu, self.hora = list(respostas), [], [], [], time.time()

    def __call__(self, caminho, corpo, chave, prazo):
        assert chave == CHAVE and 0 < prazo <= ia_google.TEMPO_S
        self.corpos.append(corpo)
        self.modelos.append(json.loads(corpo)["model"] if corpo else caminho)
        resposta = self.respostas.pop(0) if len(self.respostas) > 1 else self.respostas[0]
        if isinstance(resposta, Exception):
            raise resposta
        return resposta

    def _dormir(self, s):
        self.dormiu.append(s)
        self.hora += s

    def cliente(self, chave=CHAVE):
        return ia_google.Cliente(chave, enviar=self, dormir=self._dormir, agora=lambda: self.hora)


def pasta_com_recortes(tmp_path, rounds=2, forma=ia_feed.LINHA):
    """Uma pasta de vídeo com uma linha do feed por round: o round n começa em 100 n."""
    pasta = tmp_path / "video"
    pasta.mkdir(exist_ok=True)
    linhas = [{"t": 100.0 * n + 50, "tela": 6, "n": 9} for n in range(1, rounds + 1)]
    with gzip.open(pasta / "leituras.json.gz", "wt", encoding="utf-8") as fh:
        json.dump({"kills": {"linhas": linhas}}, fh)
    rng = np.random.default_rng(3)
    recortes = np.where(rng.random((rounds, *forma)) < .5, 30, 220).astype(np.uint8)
    np.savez_compressed(pasta / "kills_linhas.npz", recortes=recortes, linha=np.arange(rounds), obs=np.zeros(rounds, int),
                        t=np.array([x["t"] for x in linhas]), tela=np.full(rounds, 6), pos=np.zeros(rounds, int))
    return pasta


def rodada(n, kills=None, morreu=(), mapa=1, nome="Bank", t0=0):
    return ia_feed.Rodada(mapa, nome, n, 100 * n if t0 == 0 else t0, f"https://www.youtube.com/watch?v=INVENTADO&t={100 * n}s",
                          {w: (kills or {}).get(w, 0) for w in NAMES}, frozenset(morreu))


BATE = [("Kason", "fulano"), ("beltrano", "GMZ")]
RODADAS = [rodada(1, {"Kason": 1}, ["GMZ"]), rodada(2, {"Kason": 1}, ["GMZ"])]


# --------------------------------------------------------------------------
# A folha e a conta
# --------------------------------------------------------------------------

def test_the_sheet_has_the_measured_layout(tmp_path):
    folhas = ia_feed.Folhas(pasta_com_recortes(tmp_path))
    folha = folhas.folha(100, 200)
    assert folha.shape == (41, 496, 3) and (folha[:2] == (255, 0, 0)).all()       # (a linha vermelha do momento novo)
    assert (folha[11:30, 2:84] < 128).any() and folha[2:40, 92:].std() > 40       # o rótulo e o texto da linha
    assert folhas.folha(300, 400) is None
    dados = ia_feed.pedido({1: folha})["messages"][0]["content"]
    assert [p["type"] for p in dados] == ["text", "text", "image_url"] and dados[1]["text"] == "Round 1:"


def test_a_long_round_is_read_to_its_end():
    rounds = [rodada(1, t0=1000), rodada(2, t0=1900), rodada(3, t0=2100), rodada(4, t0=None), rodada(5, t0=2900)]
    comecos = sorted(r.t0 for r in rounds if r.t0) + [5000]
    ate = [ia_feed.ate_quando(r, rounds, comecos) for r in rounds if r.t0]
    assert ate == [1904, 2104, 2520, 3320]              # (o 3 não sabe onde acaba, e o 5 é o último do mapa)
    assert ia_feed.ate_quando(rounds[0], rounds, [1000, 9000]) == 1420


def test_only_the_crops_leave_the_pc(tmp_path):
    """Nem o mapa, nem o link, nem o nome da pasta vão no pedido."""
    google = Google(certo({1: BATE, 2: BATE}))
    ia_feed.ler(pasta_com_recortes(tmp_path), RODADAS, google.cliente(), log=lambda *_: None)
    corpo = google.corpos[0].decode()
    assert not any(x in corpo for x in ("Bank", "INVENTADO&t", "youtube", "video", str(tmp_path), CHAVE))
    textos = [p["text"] for p in json.loads(corpo)["messages"][0]["content"] if p["type"] == "text"]
    assert textos == [ia_feed.PEDIDO, "Round 1:", "Round 2:"]


def test_the_count_of_a_round():
    ia = ia_feed.leitura([[1, "Kasonn.100T", "fulano"], [1.5, "Kason", "Fulano"], [2, "GMZ", "Atom"], [3, "", "Spiritz"],
                          [4, "cicrano", "beltrano"]])
    assert {n: k for n, k in ia.kills.items() if k} == {"Kason": 1}               # repetida uma vez; fogo amigo não é kill
    assert ia.morreu == {"Atom", "Spiritz"} and len(ia.linhas) == 4


def test_equal_different_and_unread_rounds():
    certa = ia_feed.leitura([[60, a, b] for a, b in BATE])
    assert ia_feed.comparar(RODADAS[0], certa) is None
    a = ia_feed.comparar(rodada(1, {"Kason": 2}, ["GMZ"]), certa)
    assert (a.nivel, a.round, a.celula, a.campos, a.link) == (C.SABER, 1, "Kills (IA)", (), RODADAS[0].link)
    assert "Kason com 1 kill para a IA e 2 kills para o programa" in a.motivo and "deixou de ver" in a.motivo and "Kason > fulano" in a.motivo
    a = ia_feed.comparar(rodada(1, {"Kason": 1}), certa)
    assert "GMZ morreu para a IA e ficou vivo para o programa" in a.motivo and "deixou de ver" not in a.motivo and a.nivel == C.CONFERIR
    # o "?" continua "?", e o alerta diz o que ela leu (mesmo que seja igual à conta do programa)
    sem = ia_feed.Rodada(1, "Bank", 1, 100)
    a = ia_feed.comparar(sem, certa)
    assert a.leu == "?" and "Kason 1 kill; morreu GMZ" in a.motivo and a.campos == ()
    assert "É igual" in ia_feed.comparar(RODADAS[0], certa, em_duvida=True).motivo
    # 6 kills nossas é impossível, e ninguém morre duas vezes: quem errou foi ela
    assert ia_feed.comparar(RODADAS[0], ia_feed.leitura([[60, "Atom", f"x{i}"] for i in range(6)])) is None
    assert ia_feed.comparar(RODADAS[0], ia_feed.leitura([[60, "Atom", "x"], [400, "Kason", "X.ABC"]])) is None


def test_a_line_she_missed_is_only_for_checking_when_the_second_reading_missed_it_too():
    ia = ia_feed.leitura([[60, "Kason", "fulano"]])
    r = rodada(1, {"Kason": 1}, ["GMZ"])
    assert ia_feed.comparar(r, ia).nivel == C.SABER and "sai da partida" in ia_feed.comparar(r, ia).motivo
    assert ia_feed.comparar(replace(r, relidos=frozenset({("GMZ", "morte")})), ia).nivel == C.SABER
    a = ia_feed.comparar(replace(r, relidos=frozenset({("Kason", "kill")})), ia)
    assert a.nivel == C.CONFERIR and "segunda leitura" in a.motivo
    # uma linha a mais e outra a menos: conferir
    assert ia_feed.comparar(r, ia_feed.leitura([[60, "Atom", "fulano"]])).nivel == C.CONFERIR


def test_a_death_without_a_line_in_the_feed_is_not_a_difference():
    """Quem sai da partida conta como morto, e o feed não tem linha: a IA não tem como ver."""
    r = replace(rodada(1, {"Kason": 1}, ["GMZ"]), sem_linha=frozenset({"GMZ"}))
    assert ia_feed.comparar(r, ia_feed.leitura([[60, "Kason", "fulano"]])) is None
    a = ia_feed.comparar(r, ia_feed.leitura([[60, "Atom", "fulano"]]))
    assert "GMZ" not in a.motivo.split("Linhas")[0]


def test_a_kill_from_before_the_round_does_not_count():
    linhas = [[60, a, b] for a, b in BATE]
    assert ia_feed.comparar(RODADAS[0], ia_feed.leitura([[16.5, "Atom", "cicrano"], *linhas])) is None
    assert ia_feed.comparar(RODADAS[0], ia_feed.leitura([[50, "Atom", "cicrano"], *linhas])).nivel == C.CONFERIR


def test_an_opponent_with_a_similar_name_is_not_ours():
    assert [ia_feed.nosso(n) for n in ("Jason", "Mason", "Atomic", "Tom", "Karson.XYZ", "Spirit.ABC", "Atos", "?", "")] == [None] * 9
    assert [ia_feed.nosso(n) for n in ("KASON", "Kasonn.100T", "SpiriTz", "Hotanc0ld", "GMZ.xyz")] == [
        "Kason", "Kason", "Spiritz", "Hotancold", "GMZ"]


# --------------------------------------------------------------------------
# O Google: certo, diferente, cota, ocupado, resposta quebrada, chave
# --------------------------------------------------------------------------

def _ler(tmp_path, google, rodadas=RODADAS, **mais):
    return ia_feed.ler(pasta_com_recortes(tmp_path, len(rodadas)), rodadas, google.cliente(), log=lambda *_: None, **mais)


def test_a_map_that_matches_and_the_saved_answer(tmp_path):
    google = Google(certo({1: BATE, 2: BATE}))
    feito = _ler(tmp_path, google)
    assert feito.alertas == [] and not feito.faltou and google.modelos == [ia_google.MODELOS[0]]
    assert feito.resumo() == "IA do Google: conferiu Bank (2 rounds), e bateu com o programa."
    assert _ler(tmp_path, google).leram == feito.leram and len(google.modelos) == 1      # a mesma folha não é perguntada de novo
    assert not any(CHAVE in p.read_text(encoding="utf-8", errors="replace") for p in (tmp_path / "video").iterdir())


def test_a_different_round_and_one_the_ai_skipped(tmp_path):
    feito = _ler(tmp_path, Google(certo({1: [*BATE, ("Atom", "cicrano")], 2: []})))
    assert [a.round for a in feito.alertas] == [1] and feito.pedacos == [("Bank round 2", ia_feed.SEM_LINHA)] and not feito.faltou
    assert "com 1 round para olhar. Não conferiu Bank round 2" in feito.resumo()


def test_a_reading_that_does_not_add_up_is_not_called_checked(tmp_path):
    feito = _ler(tmp_path, Google(certo({1: [("Atom", f"x{i}") for i in range(6)], 2: BATE})))
    assert feito.resumo() == f"IA do Google: conferiu Bank (1 round), e bateu com o programa. Não conferiu Bank round 1: {ia_feed.DEMAIS}."


def test_half_an_answer_asks_only_for_the_rest(tmp_path):
    google = Google(certo({1: BATE}), (503, ""), (503, ""), certo({2: BATE}))
    feito = _ler(tmp_path, google)
    assert "Não conferiu Bank round 2: " + ia_feed.PARCIAL in feito.resumo() and len(google.modelos) == 1
    assert _ler(tmp_path, google).resumo() == feito.resumo()                       # (ocupado: fica o que já tinha)
    ia_google.Cliente._descanso.clear()
    assert _ler(tmp_path, google).resumo() == "IA do Google: conferiu Bank (2 rounds), e bateu com o programa."
    assert [p["text"] for p in json.loads(google.corpos[-1])["messages"][0]["content"] if p["type"] == "text"][1:] == ["Round 2:"]
    pedidos = len(google.modelos)
    assert not _ler(tmp_path, google).pedacos and len(google.modelos) == pedidos


def test_a_sheet_with_almost_nothing_is_not_sent(tmp_path, monkeypatch):
    monkeypatch.setattr(ia_feed, "POUCAS", 20)
    google = Google(certo({1: BATE}))
    assert not _ler(tmp_path, google).leram and google.modelos == []


def test_quota_goes_to_the_next_model_and_never_insists(tmp_path):
    google = Google((429, DO_DIA), certo({1: BATE, 2: BATE}))
    assert _ler(tmp_path, google).leram[1][2] == ia_google.MODELOS[1]
    assert google.modelos == list(ia_google.MODELOS[:2]) and google.dormiu == []
    # no mesmo dia o que acabou nem é tentado; no dia seguinte, sim
    google.modelos.clear()
    google.cliente().perguntar({}, lambda d: d)
    assert google.modelos == [ia_google.MODELOS[1]]
    google.hora += 26 * 3600
    google.modelos.clear()
    google.cliente().perguntar({}, lambda d: d)
    assert google.modelos == [ia_google.MODELOS[0]]


def test_no_quota_in_any_model_stops_the_live(tmp_path):
    google = Google((429, DO_DIA))
    feito = _ler(tmp_path, google, [RODADAS[0], rodada(2, mapa=2, nome="Border")])
    assert google.modelos == list(ia_google.MODELOS) and not feito.leram                # (o 2º mapa nem é tentado)
    assert feito.resumo() == "IA do Google: não conferiu Bank e Border: a cota grátis de hoje acabou."


def test_per_minute_limit_is_not_the_end_of_the_day():
    google = Google((429, POR_MINUTO), certo({1: BATE}))
    assert google.cliente().perguntar({}, lambda d: d)[0] == ia_google.MODELOS[1]
    google.hora += ia_google.DESCANSO_S + 1
    assert google.cliente().perguntar({}, lambda d: d)[0] == ia_google.MODELOS[0]


def _cai(google):
    with pytest.raises(ia_google.SemResposta) as erro:
        google.cliente().perguntar({}, lambda d: d)
    return erro.value


@pytest.mark.parametrize("queda", [(503, ""), ia_google._Demorou()])
def test_a_busy_google_costs_two_requests_and_the_next_try_is_with_the_others(queda):
    """O pedido que volta com erro também gasta a cota: na queda só mais um modelo é pedido, e a tentativa nova começa pelos outros."""
    google = Google(queda)
    erro = _cai(google)
    assert (erro.motivo, erro.geral) == (ia_google.OCUPADO, True) and google.modelos == list(ia_google.MODELOS[:2]) and google.dormiu == []
    google.hora += ia_google.DEMOROU_S + 1                          # (os dois primeiros já descansaram, e mesmo assim ficam para depois)
    _cai(google)
    assert google.modelos == list(ia_google.MODELOS)
    google.hora += ia_google.DEMOROU_S + 1                          # (todos caíram: o que caiu há mais tempo é o primeiro)
    _cai(google)
    assert google.modelos[4:] == list(ia_google.MODELOS[:2])


def test_every_model_resting_sends_nothing():
    google = Google((503, ""))
    _cai(google)
    _cai(google)
    google.modelos.clear()
    _cai(google)
    assert google.modelos == [] and not google.cliente().livre()
    google.hora += ia_google.DESCANSO_S + 1
    assert google.cliente().livre()


def test_a_model_that_fell_goes_back_to_its_place():
    google = Google((503, ""), certo({1: BATE}))
    assert google.cliente().perguntar({}, lambda d: d)[0] == ia_google.MODELOS[1]
    google.hora += ia_google.DESCANSO_S + 1
    assert google.cliente().perguntar({}, lambda d: d)[0] == ia_google.MODELOS[1]
    google.hora += ia_google.CAIU_S
    assert google.cliente().perguntar({}, lambda d: d)[0] == ia_google.MODELOS[0]


def test_an_answer_ends_the_wait():
    google = Google((503, ""), (503, ""), certo({1: BATE}))
    _cai(google)
    assert not google.cliente().livre(600.0) and google.cliente().livre()
    google.cliente().perguntar({}, lambda d: d)
    assert google.cliente().livre(3600.0)


def test_the_other_model_out_of_quota_is_skipped():
    """O primeiro caiu e o segundo está sem cota: o pedido vai ao terceiro, sem ficar preso em nenhum."""
    google = Google((503, ""), (429, DO_DIA), certo({1: BATE}))
    assert google.cliente().perguntar({}, lambda d: d)[0] == ia_google.MODELOS[2]
    assert google.modelos == list(ia_google.MODELOS[:3])


def test_a_live_stops_on_the_second_fall_in_a_row(tmp_path):
    google = Google((503, ""), certo({1: BATE}), (503, ""), (503, ""))
    feito = _ler(tmp_path, google, [RODADAS[0], rodada(2, mapa=2, nome="Border"), rodada(2, mapa=3, nome="Labs")])
    assert list(feito.leram) == [1] and list(feito.faltou) == [2, 3] and len(google.modelos) == 4


def test_the_falls_in_a_row_start_from_zero_after_an_answer_and_in_each_try(tmp_path):
    """O mesmo cliente em várias tentativas: a que parou por 2 quedas não trava a seguinte, e cai, passa, cai não para a live."""
    google = Google(*[(503, "")] * 7, certo({1: BATE}), (503, ""), certo({2: BATE}), certo({2: BATE}))
    cliente, pasta = google.cliente(), pasta_com_recortes(tmp_path)
    live = [RODADAS[0], rodada(2, mapa=2, nome="Border"), rodada(2, mapa=3, nome="Labs")]
    for espera in (0, 10, 30, 60):                                  # (a análise e as 3 tentativas: só a última anda, e vai até o fim)
        google.hora += espera * 60
        assert cliente.quedas == (ia_google.QUEDAS if espera else 0)
        feito = ia_feed.ler(pasta, live, cliente, log=lambda *_: None)
        assert espera == 60 or not feito.leram
    assert list(feito.leram) == [1, 2, 3] and not feito.faltou and cliente.quedas == 0 and ia_feed.pendente(pasta) == ()


def test_the_fall_on_the_missing_piece_of_a_map_also_stops_the_live(tmp_path):
    google = Google(certo({1: BATE}), (503, ""))
    live = [*RODADAS, rodada(2, mapa=2, nome="Border"), rodada(2, mapa=3, nome="Labs")]
    _ler(tmp_path, google, live)                                    # (o round 2 do Bank não veio, e o Border caiu)
    google.hora += ia_google.DESCANSO_S + 1
    google.modelos.clear()
    feito = _ler(tmp_path, google, live)
    assert list(feito.leram) == [1] and list(feito.faltou) == [2, 3] and len(google.modelos) == ia_google.QUEDAS


def test_the_weak_model_is_out_and_its_saved_answer_does_not_count(tmp_path):
    fraco = "gemini-3.5-flash-lite"
    assert fraco in ia_google.FRACOS and not ia_google.FRACOS & set(ia_google.MODELOS)
    google = Google(certo({1: [*BATE, ("Atom", "cicrano")], 2: BATE}), certo({1: BATE, 2: BATE}))
    assert len(_ler(tmp_path, google).alertas) == 1
    arquivo = tmp_path / "video" / ia_feed.ARQUIVO
    arquivo.write_text(arquivo.read_text(encoding="utf-8").replace(ia_google.MODELOS[0], fraco), encoding="utf-8")
    feito = _ler(tmp_path, google)                                  # (a mesma folha, perguntada de novo a um modelo bom)
    assert len(google.modelos) == 2 and feito.leram == {1: ("Bank", 2, ia_google.MODELOS[0])} and not feito.alertas
    assert fraco not in arquivo.read_text(encoding="utf-8") and _ler(tmp_path, google).leram == feito.leram and len(google.modelos) == 2


def test_the_maps_with_doubts_go_first(tmp_path):
    """Com a cota acabando no meio, o que ficou sem a IA é o mapa sem dúvida; o resumo sai na ordem do vídeo."""
    google = Google(certo({3: BATE}), certo({2: BATE}), (429, DO_DIA))
    rodadas = [rodada(n, {"Kason": 1}, ["GMZ"], mapa=n, nome=f"M{n}") for n in (1, 2, 3)]
    feito = _ler(tmp_path, google, rodadas, duvidas=frozenset({(2, 2), (3, 3), (3, 4)}))
    pedidos = [next(p["text"] for p in json.loads(c)["messages"][0]["content"][1:] if p["type"] == "text") for c in google.corpos]
    assert pedidos[:3] == ["Round 3:", "Round 2:", "Round 1:"]
    assert list(feito.leram) == [2, 3] and [a.mapa for a in feito.alertas] == [2, 3] and list(feito.faltou) == [1]


def test_the_folder_remembers_what_is_worth_asking_again(tmp_path):
    google = Google((503, ""))
    _ler(tmp_path, google)
    pasta = tmp_path / "video"
    assert ia_feed.pendente(pasta) == (ia_google.OCUPADO,)
    ia_google.Cliente._descanso.clear()
    _ler(tmp_path, Google(certo({1: BATE, 2: BATE})))
    assert ia_feed.pendente(pasta) == () and ia_feed.FALTA not in json.loads((pasta / ia_feed.ARQUIVO).read_text(encoding="utf-8"))
    assert ia_feed.pendente(tmp_path) == ()
    (pasta / ia_feed.ARQUIVO).unlink()
    _ler(tmp_path, Google((503, "")))
    _ler(tmp_path, Google((503, "")), parar=lambda: True)           # (parada no meio, porque a fila começou: continua esperando)
    assert ia_feed.pendente(pasta) == (ia_google.OCUPADO,)
    (pasta / ia_feed.ARQUIVO).unlink()
    ia_google.Cliente._descanso.clear()
    _ler(tmp_path, Google((400, RUIM)))                             # (a chave recusada não passa sozinha)
    assert ia_feed.pendente(pasta) == ()


@pytest.mark.parametrize("quebrada", ["", "<html>", '{"choices": []}', json.dumps({"choices": [{"message": {"content": '{"rounds": [{"rou'}}]}),
                                      certo({7: BATE})[1], json.dumps({"choices": [{"message": {"content": '{"rounds": [{"round": 1}]}'}}]})])
def test_a_broken_answer(tmp_path, quebrada):
    google = Google((200, quebrada))
    feito = _ler(tmp_path, google)
    assert not feito.leram and not feito.alertas and feito.faltou[1] == ("Bank", ia_google.QUEBRADA)
    assert google.modelos == list(ia_google.MODELOS[:2])           # (não gasta a cota de todos)


def test_broken_answers_stop_the_live(tmp_path):
    google = Google((200, "x"))
    feito = _ler(tmp_path, google, [rodada(n, mapa=n, nome=f"M{n}") for n in range(1, 5)])
    assert len(google.modelos) == 4 and len(feito.faltou) == 4


@pytest.mark.parametrize("resposta, motivo", [
    ((429, DO_DIA), "sem cota (acabou o dia)"),
    ((429, POR_MINUTO), "limite por minuto"),
    ((429, '{"error": {"message": "limit: 0"}}'), "sem cota (o modelo não está no plano grátis)"),
    ((429, '{"error": {"message": "limit: 0", "quotaId": "GenerateRequestsPerDayPerProjectPerModel"}}'), "sem cota (o modelo não está no plano grátis)"),
    ((429, ""), "limite do Google, sem dizer qual (429)"),
    ((503, ""), "503/ocupado"),
    ((500, ""), "erro 500 do Google"),
    ((504, ""), "demorou (504, o Google desistiu)"),
    (ia_google._Demorou(), "demorou (sem resposta no prazo)"),
    ((200, "metade de uma resp"), "a resposta não veio inteira"),
    ((404, ""), "erro 404 do Google (o modelo não existe mais)")])
def test_each_request_says_its_model_its_time_and_the_real_reason(tmp_path, resposta, motivo):
    """Uma linha por pedido, também para o que deu certo; o motivo é só para o registro, e o que o programa faz não muda."""
    dito, google = [], Google(resposta, certo({1: BATE, 2: BATE}))

    def enviar(*args):
        google.hora += 12
        return google(*args)

    cliente = ia_google.Cliente(CHAVE, enviar=enviar, dormir=google._dormir, agora=lambda: google.hora)
    ia_feed.ler(pasta_com_recortes(tmp_path), RODADAS, cliente, log=dito.append)
    pedidos = [x for x in dito if "pedido ao" in x]
    assert pedidos == [f"IA do Google: pedido ao {ia_google.MODELOS[0]}, 12 s: {motivo}",
                       f"IA do Google: pedido ao {ia_google.MODELOS[1]}, 12 s: respondeu"]
    assert len(pedidos) == len(google.modelos) and CHAVE not in "".join(dito)


def test_no_internet_is_said_in_each_try(tmp_path):
    dito, google = [], Google(ia_google._Rede())
    ia_feed.ler(pasta_com_recortes(tmp_path), RODADAS, google.cliente(), log=dito.append)
    assert [x.split(": ")[-1] for x in dito if "pedido ao" in x] == ["sem internet, ou a conexão caiu"] * 2


def test_a_model_that_is_gone():
    google = Google((404, "not found"), certo({1: BATE}))
    assert google.cliente().perguntar({}, lambda d: d)[0] == ia_google.MODELOS[1]


SEM_PLANO = '{"error": {"message": "Quota exceeded, limit: 0", "quotaId": "GenerateRequestsPerDayPerProjectPerModel"}}'
M1, M2, M3, M4 = ia_google.MODELOS
TROCAR = 'Para trocar, clique em "Ajustar modelos..." na aba Alertas.'
DEPOIS = 'Depois de trocar, use "Conferir uma pasta..." nesta live.'


def test_a_retired_model_is_said_even_when_another_answered(tmp_path):
    """Não é cota: sai o nome do modelo e onde trocar, e no mesmo dia ele nem é pedido de novo."""
    google = Google((404, ""), certo({1: BATE, 2: BATE}))
    feito = _ler(tmp_path, google)
    assert feito.resumo() == ("IA do Google: conferiu Bank (2 rounds), e bateu com o programa. O Google não oferece mais "
                              f"o modelo {M1} (saiu do ar, ou o nome está errado). {TROCAR}")
    google.cliente().perguntar({}, lambda d: d)
    assert google.modelos == [M1, M2, M2]
    google.hora += 26 * 3600                                        # (no dia seguinte é pedido uma vez: pode ter sido passageiro)
    google.cliente().perguntar({}, lambda d: d)
    assert google.modelos[3:] == [M1]


def test_no_model_left_is_not_called_quota(tmp_path):
    google = Google((404, ""))
    live = [RODADAS[0], rodada(2, mapa=2, nome="Border")]
    feito = _ler(tmp_path, google, live)
    assert google.modelos == list(ia_google.MODELOS)                # (o 2º mapa nem é tentado)
    assert feito.resumo() == (f"IA do Google: não conferiu Bank e Border: {ia_google.SEM_MODELO}. O Google não oferece mais os modelos {M1}, {M2}, "
                              f"{M3} e {M4} (saíram do ar, ou o nome está errado). {TROCAR} {DEPOIS}")
    assert "cota" not in feito.resumo() and ia_feed.pendente(tmp_path / "video") == ()
    assert not google.cliente().livre()


def test_three_gone_and_one_out_of_quota_says_both(tmp_path):
    """A cota volta amanhã (a live é tentada de novo), mas os três que sumiram não ficam escondidos atrás dela."""
    google = Google((404, ""), (404, ""), (429, SEM_PLANO), (429, DO_DIA))
    resumo = _ler(tmp_path, google).resumo()
    assert resumo == (f"IA do Google: não conferiu Bank: a cota grátis de hoje acabou. O Google não oferece mais os modelos {M1} e {M2} "
                      f"(saíram do ar, ou o nome está errado). O modelo {M3} não está no plano grátis do Google. {TROCAR}")
    assert ia_feed.pendente(tmp_path / "video") == (ia_google.COTA,)
    google.respostas = [certo({1: BATE, 2: BATE})]
    _ler(tmp_path, google)                                          # (no mesmo dia, nada sai)
    assert len(google.modelos) == 4


def test_only_quota_has_no_warning_about_models(tmp_path):
    google = Google((429, DO_DIA))
    assert _ler(tmp_path, google).avisos == () and google.cliente().avisos() == ()


def test_a_model_that_refuses_the_request_is_left_after_two(tmp_path):
    """400 que não é da chave: duas vezes seguidas, e o modelo fica fora desta live; a resposta boa zera a conta."""
    google = Google((400, "bad request"))
    live = [rodada(1, mapa=n, nome=f"M{n}") for n in (1, 2, 3)]
    feito = _ler(tmp_path, google, live)
    assert google.modelos == list(ia_google.MODELOS) * 2 and {p for _, p in feito.faltou.values()} == {ia_google.SUMIU}
    assert "não aceitaram o pedido do programa" in feito.resumo()
    google = Google((400, ""), certo({1: BATE}), certo({1: BATE}), (400, ""), certo({1: BATE}), (400, ""), certo({1: BATE}))
    cliente = google.cliente()
    for _ in range(4):
        cliente.perguntar({}, lambda d: d)
    assert google.modelos == [M1, M2, M1, M1, M2, M1, M2]
    cliente.perguntar({}, lambda d: d)
    assert google.modelos[7:] == [M2]


def test_the_refusals_are_of_one_live_only(tmp_path):
    """O mesmo cliente confere uma pasta com vários vídeos: o modelo que recusou dois mapas de um volta a ser pedido no outro."""
    google = Google((400, ""), certo({1: BATE}), (400, ""), certo({2: BATE}), certo({1: BATE}))
    cliente = google.cliente()
    ia_feed.ler(pasta_com_recortes(tmp_path), [RODADAS[0], rodada(2, mapa=2, nome="Border")], cliente, log=lambda *_: None)
    (tmp_path / "outro").mkdir()
    feito = ia_feed.ler(pasta_com_recortes(tmp_path / "outro"), RODADAS[:1], cliente, log=lambda *_: None)
    assert google.modelos == [M1, M2, M1, M2, M1] and feito.leram and feito.avisos == ()


def test_everyone_refusing_may_not_be_the_models(tmp_path):
    resumo = _ler(tmp_path, Google((400, "User location is not supported"))).resumo()
    assert "pode ser da conta ou do Google" in resumo and resumo.endswith(DEPOIS)


@pytest.mark.parametrize("texto, motivo", [("limit: 0", ia_google.FORA_DO_PLANO), ("limit: 0.", ia_google.FORA_DO_PLANO),
                                           ("per day, limit: 0.5", ia_google.COTA), ("per day, limit: 20", ia_google.COTA)])
def test_out_of_the_free_plan(texto, motivo):
    google = Google((429, texto), certo({1: BATE}))
    cliente = google.cliente()
    cliente.perguntar({}, lambda d: d)
    assert cliente._parados() == {M1: motivo}


def test_a_closed_model_of_his_list_is_not_the_key(tmp_path):
    """403 sem falar da chave: num modelo que ele pôs, passa ao próximo; num do programa continua sendo a chave."""
    _ajustar("modelos = gemini-9-fechado, padrão")
    google = Google((403, '{"error": {"status": "PERMISSION_DENIED"}}'), certo({1: BATE, 2: BATE}))
    feito = _ler(tmp_path, google)
    assert google.modelos == ["gemini-9-fechado", M1] and "gemini-9-fechado não aceitou o pedido" in feito.resumo()
    google = Google((403, "API_KEY_INVALID"))
    (tmp_path / "video" / ia_feed.ARQUIVO).unlink()
    assert {p for _, p in _ler(tmp_path, google).faltou.values()} == {ia_google.RECUSADA} and len(google.modelos) == 1


def test_the_next_try_looks_at_his_models():
    _ajustar("modelos = gemini-9-novo")
    google = Google((429, DO_DIA))
    with pytest.raises(ia_google.SemResposta) as erro:
        google.cliente().perguntar({}, lambda d: d)
    assert erro.value.geral and not google.cliente().livre()


def test_the_retired_model_saved_by_the_old_version(tmp_path):
    hoje = ia_google.dia_do_pacifico(time.time())
    ia_google._gravar(parados={M1: [hoje, ia_google.SUMIU], M2: [hoje, ia_google.COTA]})
    (aviso, trocar), google = Google(certo({1: BATE})).cliente().avisos(), Google(certo({1: BATE}))
    assert M1 in aviso and M2 not in aviso and trocar
    google.cliente().perguntar({}, lambda d: d)
    assert google.modelos == [M3]


# --------------------------------------------------------------------------
# O ajustes.txt
# --------------------------------------------------------------------------

def _ajustar(texto):
    arquivo = ajustes.criar(ia_google.MODELOS, "0.0.0")
    arquivo.write_bytes(texto if isinstance(texto, bytes) else texto.encode("utf-8"))
    return ajustes.ler(ia_google.MODELOS, ia_google.FRACOS)


def test_without_the_file_and_with_the_new_one_nothing_changes():
    assert ajustes.ler(ia_google.MODELOS) == ajustes.Ajustes(ia_google.MODELOS) and not ajustes.caminho().exists()
    arquivo = ajustes.criar(ia_google.MODELOS, "0.0.0")
    dados = arquivo.read_bytes()
    assert dados.startswith(b"\xef\xbb\xbf# Ajustes") and b"\r\n" in dados and b"\r\r" not in dados
    assert all(m in dados.decode("utf-8") for m in ia_google.MODELOS)
    assert ajustes.ler(ia_google.MODELOS) == ajustes.Ajustes(ia_google.MODELOS)
    assert ajustes.ler(("gemini-9-novo",)).modelos == ("gemini-9-novo",)      # (a atualização que troca a lista continua valendo)


def test_the_file_of_the_analyst_is_never_written_over():
    _ajustar("modelos = gemini-9-novo")
    assert ajustes.criar(ia_google.MODELOS, "9.9.9").read_bytes() == b"modelos = gemini-9-novo"


@pytest.mark.parametrize("texto, lista", [
    (f"modelos = {M2}, {M1}", (M2, M1)),
    ("Modelos=gemini-9-novo , padrão", ("gemini-9-novo", *ia_google.MODELOS)),
    (f"modelos = {M3}, padrao", (M3, M1, M2, M4)),
    (f"modelos =\n  {M2},\n  # {M1}\n  {M3}  # o de sempre\n", (M2, M3)),
    (f'modelos = "models/{M2}"; “{M1.upper()}”, {M2},', (M2, M1)),
    ("modelos = gemini-9-novo".encode("utf-16"), ("gemini-9-novo",)),
    ("\ufeffmodelos = padrão", ia_google.MODELOS),
    ("modelos = padra\u0303o", ia_google.MODELOS),
    (f"modelos = {M1.replace('-', chr(0x2011))}\u200b", (M1,)),
    ("# só explicação\nmodelos = padrão".encode("cp1252"), ia_google.MODELOS),
    ("modelos =", ia_google.MODELOS), ("", ia_google.MODELOS), ("# nada", ia_google.MODELOS)])
def test_what_he_can_write(texto, lista):
    assert _ajustar(texto) == ajustes.Ajustes(lista)


@pytest.mark.parametrize("texto, diz", [
    ("modelos = gemini 9 novo", '"gemini 9 novo" não parece nome de modelo'),
    (f"modelos = {M1} {M2}", "faltou uma vírgula"),
    ("modelos = gemini\x07x", '"gemini?x" não parece'),
    ("modelos = gemini\uffffx", '"gemini?x" não parece'),
    ("modelos = gemini".encode("utf-16-le"), "(linha 1)"),
    ("modelos = padrão, https://site.com/x?y", "não parece nome de modelo"),
    ("jogadores = fulano", 'não conheço "jogadores" (linha 1)'),
    ("gemini-9-novo", "a linha 1 não tem"),
    (f"modelos = {M1}\nmodelos = {M2}", "há duas linhas"),
    ("modelos = gemini-3.5-flash-lite", "já foi medido e erra demais"),
    ("modelos = " + ", ".join(f"gemini-{n}-x" for n in range(9)), "o máximo é 8"),
    (b"\xff\xfem\x00o", "Não consegui ler"),
    (b"\x00\x01\x02\x93", "a linha 1 não tem"),
    (b"#" * (ajustes.GRANDE + 1), "grande demais")])
def test_an_error_in_the_file_uses_the_list_of_the_program(texto, diz):
    lido = _ajustar(texto)
    assert lido.modelos == ia_google.MODELOS and diz in lido.problema and "vale a lista do programa" in lido.problema


@pytest.mark.parametrize("chave", ["AIzaInventada-para-o-teste-00000000000", "AQ.Inventada00000000000000"])
def test_a_key_in_the_wrong_place_is_never_shown(chave):
    lido = _ajustar(f"modelos = padrão, '{chave}'")
    assert lido.modelos == ia_google.MODELOS and "há uma chave do Google" in lido.problema and "nventada" not in lido.problema


def test_a_strange_character_does_not_break_the_sheet(tmp_path, monkeypatch):
    """A frase do erro vai para a aba Alertas da planilha: com um caractere de controle ela não abriria mais."""
    import openpyxl

    _ajustar("modelos = gemini\x07\x00x")
    resultado, *_ = _analise(tmp_path, monkeypatch, Google(certo({n: [] for n in range(1, 13)})))
    livro = openpyxl.load_workbook(resultado.out_dir / "planilha.xlsx")
    assert any("O ajustes.txt tem um erro" in str(c.value) for aba in livro for linha in aba for c in linha)


def test_a_file_that_does_not_open(monkeypatch):
    _ajustar("modelos = gemini-9-novo")
    monkeypatch.setattr(ajustes.Path, "open", lambda *a, **k: (_ for _ in ()).throw(PermissionError()))
    assert ajustes.ler(ia_google.MODELOS) == ajustes.Ajustes(ia_google.MODELOS, "Não consegui ler o ajustes.txt agora. Por enquanto vale a lista do programa.")


def test_the_live_follows_his_list(tmp_path):
    _ajustar("modelos = gemini-9-novo, gemini-9-outro")
    google = Google((404, ""), certo({1: BATE, 2: BATE}))
    feito = _ler(tmp_path, google)
    assert google.modelos == ["gemini-9-novo", "gemini-9-outro"] and feito.leram[1][2] == "gemini-9-outro"
    assert ia_google.Cliente(CHAVE)._ordem() == ["gemini-9-novo", "gemini-9-outro"]


def test_the_error_in_the_file_is_in_the_summary_of_the_live(tmp_path):
    _ajustar("modelos = gemini 9")
    google = Google(certo({1: BATE, 2: BATE}))
    resumo = _ler(tmp_path, google).resumo()
    assert google.modelos == [M1] and "bateu com o programa. O ajustes.txt tem um erro" in resumo and resumo.endswith(TROCAR)


def test_a_changed_list_does_not_stop_the_live_early(tmp_path):
    """Dois modelos velhos parados hoje não contam como os dois novos: uma resposta quebrada não para a live inteira."""
    google = Google((429, DO_DIA))
    _ajustar(f"modelos = {M1}, {M2}")
    _ler(tmp_path, google)
    _ajustar("modelos = gemini-9-novo, gemini-9-outro")
    google.respostas, google.modelos = [(200, "x"), (200, "x"), certo({2: BATE})], []
    feito = _ler(tmp_path, google, [RODADAS[0], rodada(2, mapa=2, nome="Border")])
    assert list(feito.leram) == [2] and google.modelos == ["gemini-9-novo", "gemini-9-outro", "gemini-9-novo"]


def _mostra(*modelos):
    return 200, json.dumps({"object": "list", "data": [{"id": f"models/{m}", "object": "model"} for m in modelos]})


def test_the_key_test_checks_each_model():
    def testa(*modelos):
        certa, texto = Google(_mostra(*modelos)).cliente().testar()
        assert certa                                                # (a chave presta, com ou sem os modelos)
        return texto

    assert testa(*ia_google.MODELOS) == "A chave funciona. No fim de cada análise, a IA confere as kills e as mortes de cada mapa."
    texto = testa(M2, M3, M4, "gemini-9-novo", "gemini-9-image", "gemini-embedding-2", "gemini-3.5-flash-lite")
    assert texto == (f"A chave funciona. Mas o Google não mostra mais {M1}; continua com {M2}, {M3} e {M4}. "
                     'Para trocar, clique em "Ajustar modelos...". O Google mostra, por exemplo: gemini-9-novo.')
    texto = testa("gemini-9-novo")
    assert "nenhum dos modelos da lista" in texto and "gemini-9-novo" in texto and "Me avise" not in texto
    _ajustar(f"modelos = gemini-9-novo, {M1}")
    assert testa(M1, "gemini-9-novo") == (f"A chave funciona. O Google tem gemini-9-novo e {M1}, nesta ordem. O programa nunca foi medido com "
                                          "gemini-9-novo: confira os alertas da primeira live com calma.")
    _ajustar("modelos = gemini 9")
    assert testa(*ia_google.MODELOS).count("O ajustes.txt tem um erro") == 1
    assert "O ajustes.txt tem um erro" in Google((429, "")).cliente().testar()[1]


def test_the_key_test_says_what_went_wrong_today(tmp_path):
    """O nome está na lista do Google, mas os pedidos de hoje voltaram com erro: o teste não pode dizer que está tudo certo."""
    _ler(tmp_path, Google((429, "limit: 0")))
    texto = Google(_mostra(*ia_google.MODELOS)).cliente().testar()[1]
    assert texto.startswith(f"A chave funciona. Mas hoje os modelos {M1}, {M2}, {M3} e {M4} não estão no plano grátis do Google. Para trocar")


@pytest.mark.parametrize("codigo, texto", [(400, RUIM), (401, ""), (403, "")])
def test_a_refused_key_stops_right_away(tmp_path, codigo, texto):
    google = Google((codigo, texto))
    feito = _ler(tmp_path, google, [RODADAS[0], rodada(2, mapa=2, nome="Border")])
    assert len(google.modelos) == 1 and {m for _, m in feito.faltou.values()} == {ia_google.RECUSADA}
    assert google.cliente().testar()[0] is False


def test_no_internet(tmp_path):
    google = Google(ia_google._Rede())
    feito = _ler(tmp_path, google, [RODADAS[0], rodada(2, mapa=2, nome="Border")])
    assert len(google.modelos) == 2 and {m for _, m in feito.faltou.values()} == {ia_google.SEM_REDE}
    assert "internet" in google.cliente().testar()[1]


def test_a_slow_google_is_not_asked_twice_the_same():
    google = Google(ia_google._Demorou(), certo({1: BATE}))
    assert google.cliente().perguntar({}, lambda d: d)[0] == ia_google.MODELOS[1] and len(google.modelos) == 2
    google.hora += ia_google.DESCANSO_S + 1              # (ele fica de fora por mais tempo que o ocupado)
    assert google.cliente().perguntar({}, lambda d: d)[0] == ia_google.MODELOS[1] and len(google.modelos) == 3


def test_the_queue_does_not_wait_forever(tmp_path, monkeypatch):
    """Só conta o tempo dos pedidos, e o motivo é o dela."""
    google = Google(certo({n: BATE for n in range(1, 7)}))
    responde = google.__call__

    def lento(*a):
        google.hora += 260
        return responde(*a)

    cliente = ia_google.Cliente(CHAVE, enviar=lento, dormir=google._dormir, agora=lambda: google.hora)
    rodadas = [rodada(n, {"Kason": 1}, ["GMZ"], mapa=n, nome=f"M{n}") for n in range(1, 7)]
    feito = ia_feed.ler(pasta_com_recortes(tmp_path, 6), rodadas, cliente, log=lambda *_: None)
    assert len(feito.leram) == 3 and feito.faltou == {m: (f"M{m}", ia_feed.PASSOU) for m in (4, 5, 6)}


@pytest.mark.parametrize("problema", ["sem rede", "sem cota", "parar"])
def test_what_was_already_read_never_leaves_the_verdict(tmp_path, monkeypatch, problema):
    """Conferir de novo e parar (ou ficar sem internet) num mapa não apaga o alerta do mapa seguinte, lido da outra vez."""
    pasta = pasta_com_recortes(tmp_path, 3)
    monkeypatch.setattr(ia_feed, "da_pasta", lambda _: [rodada(n, {"Kason": 1}, ["GMZ"], mapa=n, nome=f"M{n}") for n in (1, 2, 3)])
    C.gravar(pasta, [], None, veredito.Veredito())
    quebrada = (200, "quebrada")
    ia_feed.de_uma_pasta(pasta, Google(certo({1: BATE}), quebrada, quebrada, certo({3: [*BATE, ("Atom", "sicrano")]})).cliente())
    antes = veredito.da_pasta(pasta)
    assert [(o.mapa, o.round) for o in antes.olhar] == [(3, 3)] and not antes.pode()
    google = Google({"sem rede": ia_google._Rede(), "sem cota": (429, DO_DIA), "parar": quebrada}[problema])
    voltas = []
    ia_feed.de_uma_pasta(pasta, google.cliente(), parar=lambda: problema == "parar" and (voltas.append(1) or len(voltas) > 1))
    assert veredito.da_pasta(pasta).olhar == antes.olhar and [a.mapa for a in C.ler(pasta) if a.regra == "ia_kills"] == [3]
    assert len(google.modelos) == {"sem rede": 2, "sem cota": 4, "parar": 0}[problema]


def test_the_folder_does_not_lose_the_proof_of_the_analysis(tmp_path, monkeypatch):
    """O lance que nem a IA nem a releitura viram é "conferir" na análise. A pasta não guarda a releitura: com a mesma resposta,
    conferir de novo não pode rebaixar o alerta e soltar o "pode enviar"."""
    pasta = pasta_com_recortes(tmp_path, 1)
    google = Google(certo({1: [("beltrano", "GMZ")]}))
    da_analise = replace(RODADAS[0], relidos=frozenset({("GMZ", "morte")}))
    feito = ia_feed.ler(pasta, [da_analise], google.cliente(), log=lambda *_: None)
    assert [a.nivel for a in feito.alertas] == [C.CONFERIR]
    C.gravar(pasta, *[(x, None, v) for x, v in [ia_feed.juntar([], veredito.Veredito(), feito.alertas, feito.resumo())]][0])
    antes = veredito.da_pasta(pasta)
    monkeypatch.setattr(ia_feed, "da_pasta", lambda _: [RODADAS[0]])
    assert ia_feed.de_uma_pasta(pasta, google.cliente()).diferentes == 1 and len(google.modelos) == 1
    assert veredito.da_pasta(pasta) == antes and not antes.pode()


def test_stopping_in_the_middle(tmp_path):
    google = Google(certo({1: BATE, 2: BATE}))
    feito = _ler(tmp_path, google, [RODADAS[0], rodada(2, mapa=2, nome="Border")], parar=lambda: bool(google.modelos))
    assert list(feito.leram) == [1] and feito.faltou == {2: ("Border", ia_feed.PARADA)}


def test_a_dripping_answer_has_a_deadline(monkeypatch):
    class Pinga:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read1(self, n):
            time.sleep(.02)
            return b"x"

    monkeypatch.setattr(ia_google.urllib.request, "build_opener", lambda *_: type("A", (), {"open": lambda s, p, timeout: Pinga()})())
    comeco = time.monotonic()
    with pytest.raises(ia_google._Demorou):
        ia_google.enviar("/x", b"{}", CHAVE, .2)
    assert time.monotonic() - comeco < 5


def test_the_key_survives_a_file_that_did_not_open(monkeypatch):
    ia_google.guardar_chave(CHAVE)
    le = ia_google.Path.read_text
    with monkeypatch.context() as m:
        m.setattr(ia_google.Path, "read_text", lambda *a, **k: (_ for _ in ()).throw(PermissionError()))
        assert ia_google._gravar(parados={}) is False and ia_google.chave() == ""
    assert ia_google.Path.read_text is le and ia_google.chave() == CHAVE


def test_one_screen_live_and_missing_files(tmp_path):
    google = Google(certo({1: BATE}))
    feito = ia_feed.ler(pasta_com_recortes(tmp_path, 2, (58, 875)), RODADAS, google.cliente(), log=lambda *_: None)
    assert "uma tela só" in feito.resumo() and google.modelos == []
    feito = ia_feed.ler(tmp_path / "nada", RODADAS, google.cliente(), log=lambda *_: None)
    assert ia_feed.SEM_FEED in feito.resumo()


def test_the_key_stays_in_this_pc_and_is_never_shown(tmp_path, monkeypatch):
    assert ia_google.chave() == "" and ia_feed.cliente_deste_pc() is None
    assert ia_google.guardar_chave(CHAVE) and ia_google.chave() == CHAVE
    assert (tmp_path / "config" / "R6 Rounds" / ia_google.ARQUIVO).exists()
    assert CHAVE not in repr(ia_feed.cliente_deste_pc())
    ia_google.guardar_chave("")
    assert ia_google.chave() == ""
    assert ia_google.limpar(f' "{CHAVE}"\n') == CHAVE and not ia_google.parece_chave("com espaço e acentuação aqui")

    class Aberto:
        def open(self, pedido, timeout):
            raise urllib.error.URLError(f"erro com {pedido.get_header('Authorization')}")

    monkeypatch.setattr(ia_google.urllib.request, "build_opener", lambda *_: Aberto())
    with pytest.raises(ia_google._Rede) as erro:
        ia_google.enviar("/models", None, CHAVE, 1)
    assert CHAVE not in str(erro.value) and erro.value.__context__ is None and erro.value.__cause__ is None


@pytest.mark.parametrize("utc, dia", [("2026-12-30T07:59", "2026-12-29"), ("2026-12-30T08:00", "2026-12-30"),
                                      ("2026-07-01T06:59", "2026-06-30"), ("2026-07-01T07:00", "2026-07-01"),
                                      ("2026-03-08T09:59", "2026-03-08"), ("2026-11-02T07:30", "2026-11-01")])
def test_the_quota_day_is_the_pacific_one(utc, dia):
    import datetime as dt

    assert ia_google.dia_do_pacifico(dt.datetime.fromisoformat(utc + "+00:00").timestamp()) == dia


# --------------------------------------------------------------------------
# Os alertas, o veredito e a análise
# --------------------------------------------------------------------------

def _alerta(mapa, n, nivel=C.CONFERIR, regra="releitura_kills"):
    return C.Alerta(regra, nivel, mapa, "Bank", n, "Kills", motivo="outra dúvida")


def test_joining_changes_only_what_is_hers():
    antes = [_alerta(1, 2), _alerta(1, 5, C.SABER)]
    v = veredito.Veredito((veredito.Olhar(1, "Bank", 2, ("Kills",), ("outra dúvida",), chaves=(C.chave(antes[0]),)),), (), ("um aviso",))
    dela = [ia_feed.comparar(rodada(n), ia_feed.leitura([[60, "Atom", "x"]])) for n in (1, 2)]
    todos, novo = ia_feed.juntar(antes, v, dela, "IA do Google: resumo.")
    assert [(a.regra, a.round) for a in todos] == [("ia_resumo", 0), ("ia_kills", 1), ("releitura_kills", 2), ("ia_kills", 2),
                                                   ("releitura_kills", 5)]
    assert [(o.round, o.o_que) for o in novo.olhar] == [(1, ("Kills (IA)",)), (2, ("Kills", "Kills (IA)"))]
    assert novo.titulo() == "Olhe 2 rounds antes de enviar." and novo.avisos == ("um aviso", "IA do Google: resumo.")
    assert C.marcas(todos) == C.marcas(antes) == {}                 # (nada vira "?")
    assert novo.falta_olhar({C.chave(a) for a in todos}) == ()      # ("Já vi" vale para os dela)
    # de novo, sem nada diferente: volta a ser o que era
    todos, novo = ia_feed.juntar(todos, novo, [], "IA do Google: outro.")
    assert [a for a in todos if a.regra != "ia_resumo"] == antes and novo.olhar == v.olhar
    assert novo.avisos == ("um aviso", "IA do Google: outro.")
    assert ia_feed.juntar(None, None, [], "x")[1] is None


def _analise(tmp_path, monkeypatch, google):
    """``job.analyze_video`` de uma varredura inventada, com as kills de cada round e os recortes dele."""
    from test_rounds import _video

    from r6rounds import job
    from r6rounds.killfeed import RoundKills
    from r6rounds.rounds import build_rounds

    maps = build_rounds(_video("WLWLWLWLWLWL"))
    maps[0].name = "Bank"
    for ev in maps[0].rounds:
        ev.kills = RoundKills({})
    modelo = pasta_com_recortes(tmp_path, 1)
    crops = dict(np.load(modelo / "kills_linhas.npz"))
    from r6rounds.inicio_round import _all_starts

    comecos = sorted(dict(_all_starts(maps)[0][1]).values())
    linhas = [{"t": t + 30, "tela": 6, "n": 9} for t in comecos]
    n = len(linhas)
    crops |= {"recortes": np.repeat(crops["recortes"], n, 0), "linha": np.arange(n), "obs": np.zeros(n, int),
              "t": np.array([x["t"] for x in linhas]), "tela": np.full(n, 6), "pos": np.zeros(n, int)}

    def scan(source, reader, options, *, log, on_progress, stats):
        stats.readings = {"kills": {"linhas": linhas}, "kills_linhas": crops}
        return maps

    monkeypatch.setattr(job, "scan", scan)
    if google is not None:
        monkeypatch.setattr(ia_feed, "cliente_deste_pc", google.cliente)
    video = tmp_path / "vs Inventados.mp4"
    video.write_bytes(b"")
    ditos = []
    settings = job.JobSettings(output_dir=tmp_path / "saida")
    return job.run_job(str(video), None, settings, log=ditos.append), "\n".join(ditos)


def test_the_analysis_with_the_ai(tmp_path, monkeypatch):
    sem, _ = _analise(tmp_path, monkeypatch, None)
    antes = _planilha(sem.out_dir)
    assert "não há chave neste PC" in next(a for a in sem.alerts if a.regra == "ia_resumo").motivo and not any(
        ia_feed.NOME in a for a in sem.veredito.avisos)
    com, ditos = _analise(tmp_path, monkeypatch, Google(certo({n: [("Atom", "fulano")] for n in range(1, 13)})))
    assert _planilha(com.out_dir) == antes                          # nenhuma célula muda
    dela = [a for a in com.alerts if a.regra == "ia_kills"]
    assert len(dela) == 12 and {a.nivel for a in dela} == {C.CONFERIR}
    assert "conferiu Bank (12 rounds), com 12 rounds para olhar" in ditos and CHAVE not in ditos
    assert C.ler(com.out_dir) == com.alerts and "Atom com 1 kill para a IA" in (com.out_dir / "resultado.txt").read_text(encoding="utf-8")
    assert (com.out_dir / ia_feed.RELATO).exists()


@pytest.mark.parametrize("problema", [(429, DO_DIA), (400, RUIM), (200, "quebrada"), ia_google._Rede(), ValueError(CHAVE)])
def test_the_analysis_ends_whatever_happens_to_the_ai(tmp_path, monkeypatch, problema):
    sem, _ = _analise(tmp_path, monkeypatch, None)
    com, ditos = _analise(tmp_path, monkeypatch, Google(problema))
    assert _planilha(com.out_dir) == _planilha(sem.out_dir) and com.veredito.olhar == sem.veredito.olhar
    assert "IA do Google: não conferiu Bank" in ditos and CHAVE not in ditos
    assert "não conferiu Bank" in (com.out_dir / "resultado.txt").read_text(encoding="utf-8")


def test_who_left_the_match_is_not_an_alert(tmp_path, monkeypatch):
    from r6rounds import job, killfeed

    conferir = job.conferencia.conferir

    def com_saida(maps, *a, **k):
        ev = maps[0].rounds[2]
        if "GMZ" not in ev.kills.died:
            assert killfeed.apply_left(maps, [[ev.t_start - 20, "GMZ", "x"]])
        return conferir(maps, *a, **k)

    monkeypatch.setattr(job.conferencia, "conferir", com_saida)
    com, _ = _analise(tmp_path, monkeypatch, Google(certo({n: [("fulano", "beltrano")] for n in range(1, 13)})))
    assert "GMZ" in com.maps[0].rounds[2].kills.died and not [a for a in com.alerts if a.regra == "ia_kills"]


def _planilha(pasta):
    from r6rounds.report import SHEET_FILE, read_sheet

    return read_sheet(pasta / SHEET_FILE)


def test_a_folder_already_done(tmp_path):
    from r6rounds import report
    from r6rounds.killfeed import RoundKills
    from r6rounds.rounds import build_rounds
    from r6rounds.video import VideoSource
    from test_rounds import _video

    maps = build_rounds(_video("WLWLWLWLWLWL"))
    maps[0].name = "Nighthaven Labs"
    for ev in maps[0].rounds:
        ev.kills = RoundKills({})
    pasta = pasta_com_recortes(tmp_path, 1)
    source = VideoSource(path=tmp_path / "x.mp4", title="vs Inventados", video_id="INVENTADO00")
    report.write_outputs(source, maps, pasta)
    rodadas = ia_feed.da_pasta(pasta)
    # (a planilha não diz o que a releitura viu nem quem morreu sem linha no feed)
    assert rodadas == [replace(r, relidos=None, sem_linha=frozenset()) for r in ia_feed.da_analise(maps, source)]
    assert rodadas[0].t0 is not None and rodadas[1].link == f"https://www.youtube.com/watch?v=INVENTADO00&t={rodadas[1].t0}s"
    linhas = [{"t": r.t0 + 30, "tela": 6, "n": 9} for r in rodadas]
    with gzip.open(pasta / "leituras.json.gz", "wt", encoding="utf-8") as fh:
        json.dump({"kills": {"linhas": linhas}}, fh)
    z = dict(np.load(pasta / "kills_linhas.npz"))
    z |= {"recortes": np.repeat(z["recortes"], 12, 0), "linha": np.arange(12), "t": np.array([x["t"] for x in linhas])}
    np.savez_compressed(pasta / "kills_linhas.npz", **z)
    antes = _planilha(pasta)
    feito = ia_feed.de_uma_pasta(pasta, Google(certo({n: [("Atom", "fulano")] for n in range(1, 13)})).cliente(), log=lambda *_: None)
    assert feito.diferentes == 12 and _planilha(pasta) == antes
    assert sum(a.regra == "ia_kills" for a in C.ler(pasta)) == 12 and C.video_gravado(pasta)["titulo"] == "vs Inventados"
    assert veredito.da_pasta(pasta).olhar[0].mapa_nome == "Labs"


# --------------------------------------------------------------------------
# A janela
# --------------------------------------------------------------------------

@pytest.fixture
def app(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    from r6rounds import gui

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    janela = gui.build(root)
    janela.tabs.select(janela.alerts.page)
    root.update()
    yield janela
    root.destroy()


def _esperar(app):
    fim = time.monotonic() + 20
    while app.ia.trabalhando:
        app.root.update()
        assert time.monotonic() < fim
        time.sleep(.01)


def _estado(app):
    return app.ia.estado.cget("text")


def test_the_key_in_the_window(app, monkeypatch):
    google = Google((400, RUIM), (200, json.dumps({"data": [{"id": f"models/{m}"} for m in ia_google.MODELOS]})))
    monkeypatch.setattr(ia_google, "Cliente", lambda chave, de_verdade=ia_google.Cliente: de_verdade(chave, enviar=google))
    painel = app.ia
    assert "Sem chave" in _estado(app) and painel.botoes["pasta"].instate(["disabled"]) and painel.caixa.cget("show") == "•"
    painel.testar()
    assert "Cole a chave" in _estado(app)
    painel.texto.set("curta")
    painel.testar()
    assert "não parece" in _estado(app) and not google.modelos
    painel.texto.set(f" {CHAVE}\n")
    painel.testar()
    _esperar(app)
    assert "não aceitou" in _estado(app) and ia_google.chave() == ""
    painel.testar()
    _esperar(app)
    assert "funciona" in _estado(app) and ia_google.chave() == CHAVE and painel.texto.get() == ""
    assert painel.botoes["apagar"].instate(["!disabled"]) and CHAVE not in app.log_box.get("1.0", "end")
    from r6rounds import gui_ia

    monkeypatch.setattr(gui_ia.messagebox, "askyesno", lambda *a, **k: True)
    painel.apagar()
    assert ia_google.chave() == "" and "Sem chave" in _estado(app)
    assert "Nunca clique em \"Set up billing\"" in gui_ia.AJUDA


def test_the_models_button(app, monkeypatch):
    from r6rounds import gui, gui_ia

    abertos, botao = [], app.ia.botoes["modelos"]
    monkeypatch.setattr(gui, "open_path", abertos.append)
    assert botao.cget("text") == ia_google.BOTAO and botao.instate(["!disabled"])       # (também sem a chave)
    botao.invoke()
    assert abertos == [ajustes.caminho()] and ajustes.caminho().exists() and _estado(app) == gui_ia.ABRI
    _ajustar("modelos = gemini 9")
    ia_google.guardar_chave(CHAVE)
    app.ia._mostrar()
    assert "tem um erro" in _estado(app)
    app.ia.trabalhando = True                                       # (a linha de estado é da conferência que está andando)
    app.ia._mostrar("andando")
    dito = []
    monkeypatch.setattr(app, "log", dito.append)
    botao.invoke()
    assert _estado(app) == "andando" and "ajustes.txt" in dito[0]
    app.ia.trabalhando = False

    def nao_abre(_):
        raise OSError

    monkeypatch.setattr(gui, "open_path", nao_abre)
    botao.invoke()
    assert str(ajustes.caminho()) in _estado(app)
    monkeypatch.setattr(ajustes, "criar", lambda *_: nao_abre(0))
    botao.invoke()
    assert "Não consegui criar" in _estado(app)


def test_the_stop_button(app, tmp_path, monkeypatch):
    from r6rounds import gui_ia

    ia_google.guardar_chave(CHAVE)
    for nome in "ab":
        (tmp_path / "c" / nome).mkdir(parents=True)
        (tmp_path / "c" / nome / "planilha.xlsx").write_bytes(b"")
    vistos = []

    def lento(video, cliente, log, parar):
        vistos.append(video)
        fim = time.monotonic() + 20
        while not parar() and time.monotonic() < fim:
            time.sleep(.01)
        return ia_feed.Conferido(leram={1: ("Bank", 12, "m")})

    monkeypatch.setattr(ia_feed, "de_uma_pasta", lento)
    app.ia.conferir_pasta(tmp_path / "c")
    while not vistos:
        app.root.update()
    botao = app.ia.botoes["pasta"]
    assert app.ia.conferindo and botao.cget("text") == "Parar" and botao.instate(["!disabled"])
    botao.invoke()
    assert _estado(app) == gui_ia.PARANDO and botao.instate(["disabled"])
    _esperar(app)
    assert len(vistos) == 1 and _estado(app).startswith("Parei.") and botao.cget("text") == gui_ia.PASTA


def test_a_folder_in_the_window(app, tmp_path, monkeypatch):
    from r6rounds import gui_ia

    ia_google.guardar_chave(CHAVE)
    pasta = tmp_path / "conjunto" / "video"
    pasta.mkdir(parents=True)
    (pasta / "planilha.xlsx").write_bytes(b"")
    feito = ia_feed.Conferido(leram={1: ("Bank", 12, "m")}, faltou={2: ("Border", ia_google.COTA)})
    monkeypatch.setattr(ia_feed, "de_uma_pasta", lambda video, cliente, log, parar: feito)
    app.ia.conferir_pasta(tmp_path / "conjunto")
    _esperar(app)
    assert not app.ia.conferindo and app.ia.botoes["pasta"].cget("text") == gui_ia.PASTA
    assert "conferiu 1 mapa, com 0 rounds para olhar" in _estado(app) and ia_google.COTA in _estado(app)


def test_the_window_asks_again_with_the_queue_idle(app, tmp_path, monkeypatch):
    """Só com a fila parada: primeiro a live com kills em dúvida, e para na que o Google não respondeu."""
    from types import SimpleNamespace

    from r6rounds import gui_ia

    pastas = {nome: tmp_path / nome for nome in "abc"}
    vistas, falta = [], {nome: [ia_google.OCUPADO] for nome in "abc"}
    for nome, pasta in pastas.items():
        pasta.mkdir()
        ia_feed._guardar(pasta, {ia_feed.FALTA: falta[nome]})
    app.rows.extend(SimpleNamespace(id=100 + i, result=SimpleNamespace(out_dir=p, alerts=[], veredito=None, source=None))
                    for i, p in enumerate(pastas.values()))
    monkeypatch.setattr(C, "ler", lambda p: [] if str(p).startswith(str(tmp_path)) else None)
    monkeypatch.setattr(ia_feed, "duvidas", lambda alertas: frozenset())
    monkeypatch.setattr(app.alerts, "show", lambda *_: None)
    responde = {"a"}

    def ler(video, cliente, log, parar):
        vistas.append(video.name)
        if video.name in responde:
            ia_feed._guardar(video, {})
        return ia_feed.Conferido()

    monkeypatch.setattr(ia_feed, "de_uma_pasta", ler)
    assert not app.ia.de_novo()                                     # sem a chave
    ia_google.guardar_chave(CHAVE)
    monkeypatch.setattr(app, "busy", lambda: True)
    assert not app.ia.de_novo() and not vistas                      # com a fila andando
    monkeypatch.setattr(app, "busy", lambda: False)
    assert app.ia.de_novo() and app.ia.conferindo                   # (a atualização espera, e o botão é "Parar")
    _esperar(app)
    assert vistas == ["a", "b"] and "A IA terminou de conferir 1 live" in _estado(app) and not app.ia.conferindo
    # a que nunca é respondida para depois de umas vezes; a que só espera a cota do dia, não
    for _ in range(2 * len(gui_ia.ESPERAS_S) + 1):
        vistas.clear()
        if app.ia.de_novo():
            _esperar(app)
    assert vistas == [] and not app.ia.de_novo()
    ia_feed._guardar(pastas["c"], {ia_feed.FALTA: [ia_google.COTA]})
    app.ia._vezes.clear()
    ia_feed._guardar(pastas["b"], {})
    for _ in range(len(gui_ia.ESPERAS_S) + 3):
        assert app.ia.de_novo()
        _esperar(app)
    monkeypatch.setattr(ia_google.Cliente, "livre", lambda self, espera=0.0: False)
    assert not app.ia.de_novo()                                     # (sem modelo para pedir, nem abre as pastas)
    # o relógio: marca de novo sempre, mesmo com erro
    marcados = []
    monkeypatch.setattr(app.root, "after", lambda ms, chamar=None: marcados.append(ms))
    monkeypatch.setattr(app.ia, "de_novo", lambda: 1 / 0)
    app.ia._hora_de_novo()
    assert marcados == [gui_ia.DE_NOVO_MS] and gui_ia.DE_NOVO_MS > 1000 * ia_google.DESCANSO_S
    del app.rows[-3:]


def _live_na_fila(app, tmp_path, monkeypatch, google, rodadas):
    """Uma live da fila que caiu na análise; o relógio da janela é o do Google de mentira."""
    from types import SimpleNamespace

    ia_google.guardar_chave(CHAVE)
    monkeypatch.setattr(ia_feed, "cliente_deste_pc", google.cliente)
    monkeypatch.setattr(ia_feed, "da_pasta", lambda pasta: rodadas)
    monkeypatch.setattr(app, "busy", lambda: False)
    pasta = pasta_com_recortes(tmp_path, 3)
    app.rows.append(SimpleNamespace(id=100, result=SimpleNamespace(out_dir=pasta, alerts=[], veredito=None, source=None)))
    ia_feed.ler(pasta, rodadas, google.cliente(), log=lambda *_: None)
    return pasta


def _olhadas(app, google, quantas):
    """A janela olha a cada ``DE_NOVO_MS`` -> os minutos, desde agora, em que saiu pedido."""
    from r6rounds import gui_ia

    comeco, minutos = google.hora, []
    for _ in range(quantas):
        google.hora += gui_ia.DE_NOVO_MS / 1000
        antes = len(google.modelos)
        if app.ia.de_novo():
            _esperar(app)
        minutos += [round((google.hora - comeco) / 60)] * (len(google.modelos) - antes)
    return minutos


def test_the_worst_case_is_eight_requests_each_time_further_apart(app, tmp_path, monkeypatch):
    """Google fora o dia inteiro: a análise e mais 3 tentativas, 2 pedidos por modelo."""
    google = Google((503, ""))
    _live_na_fila(app, tmp_path, monkeypatch, google, [RODADAS[0], rodada(2, mapa=2, nome="Border")])
    assert _olhadas(app, google, 100) == [10, 10, 41, 41, 102, 102]
    assert google.modelos == list(ia_google.MODELOS) * 2
    app.rows.pop()


def test_an_answer_puts_the_wait_back_to_the_start(app, tmp_path, monkeypatch):
    """Na 2ª tentativa um mapa passa e o seguinte cai: a live volta a esperar 10 minutos, e termina."""
    google = Google(*[(503, "")] * 4, certo({1: BATE}), *[(503, "")] * 2, certo({2: BATE}), certo({3: BATE}))
    tres = [RODADAS[0], rodada(2, mapa=2, nome="Border"), rodada(3, mapa=3, nome="Labs")]
    pasta = _live_na_fila(app, tmp_path, monkeypatch, google, tres)
    assert _olhadas(app, google, 20) == [10, 10, 41, 41, 41, 51, 51]
    assert ia_feed.pendente(pasta) == () and app.ia._vezes == {}
    app.rows.pop()


def test_the_long_status_is_never_cut(app, monkeypatch):
    """Com "Parar" no lugar de "Conferir uma pasta...", a frase comprida continua inteira ao lado do botão."""
    from r6rounds import gui_ia

    monkeypatch.setattr(app.ia, "_mostrar", lambda texto, m=app.ia._mostrar: (m(texto), app.root.update(), app.root.update()))
    for largura in (900, 1100, 1366):
        app.root.geometry(f"{largura}x700")
        app.root.update()
        for conferindo in (False, True, False):
            app.ia.conferindo = conferindo
            app.ia._mostrar("curta")
            app.ia._mostrar("uma frase comprida de verdade " * 12)
            estado = app.ia.estado
            assert estado.winfo_reqwidth() <= estado.winfo_width() and estado.winfo_reqheight() <= estado.winfo_height()
            assert app.ia.botoes["pasta"].cget("text") == ("Parar" if conferindo else gui_ia.PASTA)


def test_the_update_waits_for_the_folder(app, monkeypatch):
    """A conferência de uma pasta pode começar durante o download da atualização: o programa não fecha no meio dela."""
    from r6rounds import updater

    instalou, depois = [], []
    monkeypatch.setattr(updater, "install", instalou.append)
    monkeypatch.setattr(app.root, "after", lambda ms, chamar=None: depois.append(chamar))
    app.ia.conferindo = True
    app.on_update_event("update_ready", "instalador.exe")
    assert not instalou and len(depois) == 1 and "conferência da IA" in app.status.get()
    app.ia.conferindo = False
    depois.pop()()
    assert instalou == ["instalador.exe"]
