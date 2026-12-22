"""Segunda leitura dos nomes do kill feed na grade (``feedalt``): a escala dos nomes medida em cada
tela, a troca só quando ela lê bem mais que os moldes do perfil, e o rótulo que junta as duas
leituras de uma linha (``killfeed.label``).

Os recortes são sintéticos: os moldes inteiros do perfil 2 ("Nome.100T") colados num fundo escuro
com ruído, no lugar de quem matou e da vítima, na escala que a "live" mostra."""

from __future__ import annotations

import numpy as np
import pytest

from r6rounds import feedalt as FA
from r6rounds import killfeed as KF
from r6rounds import readings

N = KF.NAMES


def _crop(rng, killer, victim, scale, noise=8.0):
    """Um recorte da linha (como o kills_linhas.npz) com 'killer -> victim' na escala ``scale``."""
    c = np.full(FA.CROP_SHAPE, 30, np.float32)
    p = FA.scaled(KF.profiles()[FA.CANON], scale)
    row = c[FA._Y0:FA._Y0 + KF.ROW_H, FA._X0:FA._X0 + FA._W]
    for name, x in ((killer, 8), (victim, None)):
        t = p.names[name]
        x = 198 - t.shape[1] if x is None else x
        y = (KF.ROW_H - t.shape[0]) // 2
        row[y:y + t.shape[0], x:x + t.shape[1]] = np.maximum(row[y:y + t.shape[0], x:x + t.shape[1]], t)
    c += rng.normal(0, noise, c.shape)
    return np.clip(c, 0, 255).astype(np.uint8)


def _live(tiles):
    """Leituras e recortes de uma live: ``tiles`` = {tela: (perfil, escala, linhas)}; cada linha tem 2
    recortes (obs 1 e 3, ``killfeed.CROP_OBS``) e 6 observações lidas com os moldes do perfil."""
    rng = np.random.default_rng(7)
    ps = KF.profiles()
    lines, rec, linha, obs, tela, ts, truth = [], [], [], [], [], [], []
    for t, (perf, scale, n) in tiles.items():
        for j in range(n):
            killer, victim = N[j % 5], N[(j + 2) % 5]
            birth = 10.0 * len(lines)
            crops = [_crop(rng, killer, victim, scale) for _ in range(6)]
            vals = []
            for k, c in enumerate(crops):
                names, you = KF.obs_scores(FA._row(c), ps[perf])
                vals.append(FA._flat(names, you, birth + 0.5 * k, 0))
            i = len(lines)
            lines.append({"tela": t, "t": birth, "n": 6, "obs": vals})
            for k in (1, 3):
                rec.append(crops[k])
                linha.append(i)
                obs.append(k)
                tela.append(t)
                ts.append(birth + 0.5 * k)
            truth.append((victim, killer))
    kills = {"telas": [{"tela": t, "perfil": perf} for t, (perf, _, _) in tiles.items()], "linhas": lines}
    crops = {"recortes": np.array(rec), "linha": np.array(linha, np.int32), "obs": np.array(obs, np.int32),
             "tela": np.array(tela, np.int32), "t": np.array(ts)}
    return kills, crops, truth


@pytest.fixture(scope="module")
def live():
    # tela 0: nomes menores (escala 0,80) que os moldes do perfil 1; tela 1: nomes do tamanho dos
    # moldes do perfil 2 (a segunda leitura não lê mais que eles)
    return _live({0: (1, 0.80, 30), 1: (2, 1.0, 30)})


def test_escala_medida_e_troca_so_onde_le_mais(live):
    kills, crops, _ = live
    alt = FA.second_reading(kills, crops)
    t0, t1 = alt["telas"]["0"], alt["telas"]["1"]
    assert t0["perfil"] == 1 and t0["usa"] and abs(t0["escala"] - 0.80) <= 0.04
    assert t0["seguras"][1] >= FA.SWITCH_RATIO * t0["seguras"][0] + FA.SWITCH_PLUS
    assert t1["perfil"] == 2 and not t1["usa"] and t1["seguras"][0] > 0
    # só as linhas da tela 0 ganham a segunda leitura, com as 2 observações recortadas
    on = {int(i) for i in alt["linhas"]}
    assert on == {i for i, ln in enumerate(kills["linhas"]) if ln["tela"] == 0}
    assert all(len(v) == 2 and len(v[0]) == 2 + 4 * len(N) + 4 for v in alt["linhas"].values())
    # a hora e a posição vêm das observações gravadas
    i = min(on)
    assert [o[0] for o in alt["linhas"][str(i)]] == [kills["linhas"][i]["obs"][k][0] for k in (1, 3)]
    assert "tela 0 (escala 0.80" in FA.summary(alt) and "tela 1" not in FA.summary(alt)


def _sparse(n: int, readable: int, scale: float = 0.80, perf: int = 1):
    """Uma tela (0) de ``n`` linhas em que só as ``readable`` primeiras têm nomes que se leem; as outras são o
    fundo com ruído (a tela que quase nunca mostra o feed nítido: borrada, tapada, pequena)."""
    rng = np.random.default_rng(11)
    ps = KF.profiles()
    lines, rec, linha, obs, tela, ts = [], [], [], [], [], []
    for j in range(n):
        birth = 10.0 * j
        if j < readable:
            crops = [_crop(rng, N[j % 5], N[(j + 2) % 5], scale) for _ in range(6)]
        else:
            crops = [np.clip(30 + rng.normal(0, 8.0, FA.CROP_SHAPE), 0, 255).astype(np.uint8) for _ in range(6)]
        vals = [FA._flat(*KF.obs_scores(FA._row(c), ps[perf]), birth + 0.5 * k, 0) for k, c in enumerate(crops)]
        lines.append({"tela": 0, "t": birth, "n": 6, "obs": vals})
        for k in (1, 3):
            rec.append(crops[k])
            linha.append(j)
            obs.append(k)
            tela.append(0)
            ts.append(birth + 0.5 * k)
    kills = {"telas": [{"tela": 0, "perfil": perf}], "linhas": lines}
    crops = {"recortes": np.array(rec), "linha": np.array(linha, np.int32), "obs": np.array(obs, np.int32),
             "tela": np.array(tela, np.int32), "t": np.array(ts)}
    return kills, crops


def test_tela_que_quase_nao_le_nao_troca():
    """A troca só vale na tela em que a segunda leitura lê bem: leituras seguras em pelo menos SWITCH_MIN_FRAC das
    fileiras olhadas. FaZe 5/3 tela 1: 5 -> 11 seguras em 280 fileiras (passa no "bem mais que os moldes do
    perfil", 11 >= 1,2 x 5 + 3); lá a segunda leitura leu de novo a kill do Atom numa linha rastreada de novo quando
    a faixa "DROPPED THE DEFUSER" sumiu (Chalet round 8, Atom 2 com o gabarito 1). Aqui: 200 fileiras, 4 nítidas
    (8 leituras seguras, vítima e quem matou: abaixo de 4,5% de 200) não trocam; 7 nítidas (14) trocam."""
    few = FA.second_reading(*_sparse(200, 4))["telas"]["0"]
    assert few["seguras"][1] >= FA.SWITCH_RATIO * few["seguras"][0] + FA.SWITCH_PLUS
    assert few["seguras"][1] < FA.SWITCH_MIN_FRAC * 200
    assert not few["usa"]
    more = FA.second_reading(*_sparse(200, 7))["telas"]["0"]
    assert more["seguras"][1] >= FA.SWITCH_MIN_FRAC * 200 and more["usa"]


def test_segunda_leitura_da_nome_as_linhas(live):
    kills, crops, truth = live
    alt = FA.second_reading(kills, crops)
    lines = FA.attach(KF.from_readings(kills), alt)
    for ln, (victim, killer) in zip(lines, truth):
        if ln.tile == 0:
            assert ln.alt is not None and len(ln.alt) == 2
            assert KF._label_one(ln)[:2] != (victim, killer)       # os moldes do perfil não leem
            assert KF.label(ln)[:2] == (victim, killer)
        else:
            assert ln.alt is None
            assert KF.label(ln)[:2] == (victim, killer)


def test_sem_recortes_ou_sem_perfil(live):
    kills, crops, _ = live
    assert FA.second_reading(kills, None) is None
    assert FA.second_reading(kills, {**crops, "recortes": crops["recortes"][:0]}) is None
    assert FA.second_reading({**kills, "telas": [{"tela": 0, "perfil": None}]}, crops) is None
    assert FA.summary(None) == ""


def test_recorte_alem_das_observacoes_gravadas(live):
    kills, crops, _ = live
    short = [dict(ln, obs=ln["obs"][:2]) for ln in kills["linhas"]]     # só obs 0 e 1 gravadas
    alt = FA.second_reading({**kills, "linhas": short}, crops)
    assert alt["linhas"] and all(len(v) == 1 for v in alt["linhas"].values())


def test_add_to_readings(live):
    kills, crops, _ = live

    def data(**extra):
        return {"kills": {**kills, **extra}}

    d = FA.add_to_readings(data(), crops)
    assert d["kills"][FA.KEY]["telas"]["0"]["usa"]
    assert FA.LBL_KEY not in d["kills"]          # sem os rounds (o leituras.json.gz inteiro), sem os rótulos
    assert d["kills"][FA.KEY]["rede"] == FA.NET_TAG
    # não mexe: sem recortes, leitura que já tem com a rede (0.17.46), live de uma tela só (OCR), kills com nota
    assert FA.KEY not in FA.add_to_readings(data(), None)["kills"]
    kept = {"x": 1, "rede": FA.NET_TAG}
    assert FA.add_to_readings(data(**{FA.KEY: kept}), crops)["kills"][FA.KEY] == kept
    # a de antes da 0.17.46 (sem a marca da rede) é refeita, com a rede
    redo = FA.add_to_readings(data(**{FA.KEY: {"x": 1}}), crops)["kills"][FA.KEY]
    assert redo["rede"] == FA.NET_TAG and redo["telas"]["0"]["usa"]
    assert FA.KEY not in FA.add_to_readings(data(ocr=True), crops)["kills"]
    assert FA.KEY not in FA.add_to_readings(data(nota="sem kill feed"), crops)["kills"]
    assert FA.add_to_readings({}, crops) == {}


def test_attach_indices():
    obs = [[1.0, 0] + [0.1, 0, 0.1, 0] * len(N) + [0.0, 0, 0.0, 0]]
    lines = [KF.Line(0, 1.0, 3, KF.Line.from_dict({"tela": 0, "t": 1.0, "n": 3, "obs": obs}).obs) for _ in range(2)]
    alt = {"linhas": {"1": [[1.5, 0] + [0.9, 1, 0.2, 0] * len(N) + [0.0, 0, 0.0, 0]], "7": obs}}
    out = FA.attach(lines, alt)
    assert out is lines and lines[0].alt is None
    assert len(lines[1].alt) == 1 and lines[1].alt[0].t == 1.5 and lines[1].alt[0].names[0] == (0.9, True, 0.2, False)
    assert FA.attach(lines, None) is lines
    # a segunda leitura não entra no leituras.json.gz pela linha (vai à parte, em "segunda_leitura")
    assert "alt" not in lines[1].to_dict()


def test_leitura_gravada_volta_igual(live, tmp_path):
    """A segunda leitura gravada no leituras.json.gz (json) volta às linhas igual à de agora."""
    import gzip
    import json

    kills, crops, _ = live
    alt = FA.second_reading(kills, crops)
    path = tmp_path / "leituras.json.gz"
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump({**kills, FA.KEY: alt}, fh)
    back = readings.load(path)
    now = FA.attach(KF.from_readings(kills), alt)
    saved = FA.attach(KF.from_readings(back), back[FA.KEY])
    assert [KF.label(a) for a in now] == [KF.label(b) for b in saved]


# ------------------------------------------------------------ o rótulo que junta as duas leituras

def _combo(monkeypatch, base, alt):
    """O rótulo de uma linha cuja leitura de sempre dá ``base`` e a segunda dá ``alt`` (cada um
    (vítima, quem matou, (nota, folga), (nota, folga)))."""
    first, second = [object()], [object()]
    out = {id(first): base, id(second): alt}
    monkeypatch.setattr(KF, "_label_one", lambda ln, you=None: out[id(ln.obs)])
    return KF.label(KF.Line(0, 0.0, 6, first, alt=second))


NONE = (None, None, (0.3, 0.0), (0.3, 0.0))


def test_sem_segunda_leitura_fica_a_de_sempre(monkeypatch):
    base = ("Atom", None, (0.8, 0.2), (0.3, 0.0))
    monkeypatch.setattr(KF, "_label_one", lambda ln, you=None: base)
    assert KF.label(KF.Line(0, 0.0, 6, [])) == base


def test_segunda_com_pouca_folga_nao_vale(monkeypatch):
    base = (None, "Spiritz", (0.3, 0.0), (0.7, 0.2))
    weak = ("Atom", None, (0.9, FA.ALT_MARGIN - 0.01), (0.3, 0.0))
    assert _combo(monkeypatch, base, weak) == base
    assert _combo(monkeypatch, NONE, weak) == NONE


def test_leitura_que_nao_diz_nada_nao_conta(monkeypatch):
    alt = ("GMZ", "Kason", (0.85, 0.2), (0.7, 0.2))
    assert _combo(monkeypatch, NONE, alt) == alt
    base = ("GMZ", None, (0.8, 0.1), (0.3, 0.0))
    assert _combo(monkeypatch, base, NONE) == base


def test_iguais_ou_que_se_completam_juntam(monkeypatch):
    base = ("Atom", None, (0.8, 0.1), (0.3, 0.0))
    alt = ("Atom", "Spiritz", (0.9, 0.3), (0.75, 0.2))
    # o par vem inteiro da segunda: Atom morto pelo Spiritz (TK que ela leu); a nota da vítima é a de sempre
    assert _combo(monkeypatch, base, alt) == ("Atom", "Spiritz", (0.8, 0.1), (0.75, 0.2))
    same = ("Atom", None, (0.95, 0.4), (0.3, 0.0))
    assert _combo(monkeypatch, base, same) == base


def test_contradicao_vale_a_leitura_inteira_mais_firme(monkeypatch):
    base = ("GMZ", None, (0.80, 0.10), (0.3, 0.0))          # 0,05 acima da vítima mínima
    strong = ("Spiritz", None, (0.90, 0.20), (0.3, 0.0))    # 0,15 acima
    weak = ("Spiritz", None, (0.77, 0.20), (0.3, 0.0))      # 0,02 acima
    assert _combo(monkeypatch, base, strong) == strong
    assert _combo(monkeypatch, base, weak) == base
    # quem matou diferente: compara a nota acima de KILLER_MIN
    kb = (None, "Kason", (0.3, 0.0), (0.66, 0.10))
    ka = (None, "Hotancold", (0.3, 0.0), (0.70, 0.10))
    assert _combo(monkeypatch, kb, ka) == ka
    # empate: a segunda
    tie = ("Spiritz", None, (0.80, 0.10), (0.3, 0.0))
    assert _combo(monkeypatch, base, tie) == tie


def test_um_pedaco_de_cada_nao_vira_tk(monkeypatch):
    """Shopify 6/4 Bank round 1: a de sempre leu "vítima GMZ", a segunda "Spiritz matou"; juntas
    fariam um TK que nenhuma leu. Vale a leitura inteira mais firme."""
    base = ("GMZ", None, (0.76, 0.05), (0.3, 0.0))           # 0,01 acima da vítima mínima
    alt = (None, "Spiritz", (0.3, 0.0), (0.72, 0.15))        # 0,12 acima de quem matou mínimo
    assert _combo(monkeypatch, base, alt) == alt
    base2 = ("GMZ", None, (0.95, 0.30), (0.3, 0.0))
    assert _combo(monkeypatch, base2, alt) == base2


def _alt_line(alt_scores, n=6):
    """Linha que a leitura de sempre não lê (tudo 0,30) e a segunda lê com ``alt_scores`` (nome -> nota da vítima)."""
    def obs(t, scores):
        return KF.Obs(t, 0, [(scores.get(w, 0.30), w in scores, 0.30, False) for w in N], (0.1, False, 0.1, False))

    return KF.Line(0, 10.0, n, [obs(10.0 + 0.5 * i, {}) for i in range(n)], alt=[obs(10.5, alt_scores), obs(11.5, alt_scores)])


def test_folga_de_005_da_segunda_leitura_vale_em_decimal():
    """A folga da segunda leitura é a diferença de duas notas de 3 casas: 0,05 em decimal vale ``ALT_MARGIN`` (no ponto
    flutuante, 0,80 - 0,75 passava e 0,83 - 0,78 = 0,04999999999999993 não), como vítima e como quem matou."""
    assert 0.83 - 0.78 < FA.ALT_MARGIN <= 0.80 - 0.75
    assert KF.label(_alt_line({"Atom": 0.80, "GMZ": 0.75}))[0] == "Atom"
    assert KF.label(_alt_line({"Atom": 0.83, "GMZ": 0.78}))[0] == "Atom"
    assert KF.label(_alt_line({"Atom": 0.83, "GMZ": 0.79}))[0] is None

    def killer(scores):
        def obs(t, sc):
            return KF.Obs(t, 0, [(0.30, False, sc.get(w, 0.30), w in sc) for w in N], (0.1, False, 0.1, False))

        return KF.Line(0, 10.0, 6, [obs(10.0 + 0.5 * i, {}) for i in range(6)], alt=[obs(10.5, scores), obs(11.5, scores)])

    assert KF.label(killer({"Kason": 0.83, "GMZ": 0.78}))[1] == "Kason"
    assert KF.label(killer({"Kason": 0.83, "GMZ": 0.79}))[1] is None


# ------------------------------------------------------------ o nick com outra tag, aprendido do vídeo

def _tagged(name):
    """O nick ``name`` com outra tag, mais curta que ".100T" (como ".SSG"): o molde inteiro do perfil 2 com as últimas
    colunas (a tag) trocadas por outro desenho (fixo)."""
    t = FA.scaled(KF.profiles()[FA.CANON], 1.0).names[name]
    cut = t.shape[1] - int(round(FA.TAG_W * t.shape[0] / 11.0))
    tag = np.clip(np.random.default_rng(99).normal(120, 80, (t.shape[0], t.shape[1] - cut - 5)), 0, 255).astype(np.float32)
    return np.hstack([t[:, :cut], tag])


def _enemy(seed=42, width=70):
    """O nick de um adversário: um desenho (fixo) que não é nenhum dos nossos."""
    h = FA.scaled(KF.profiles()[FA.CANON], 1.0).names["Atom"].shape[0]
    return np.clip(np.random.default_rng(seed).normal(110, 70, (h, width)), 0, 255).astype(np.float32)


def _row_crop(rng, killer_tpl, victim_tpl, victim_end=198, noise=6.0):
    c = np.full(FA.CROP_SHAPE, 30, np.float32)
    row = c[FA._Y0:FA._Y0 + KF.ROW_H, FA._X0:FA._X0 + FA._W]
    for t, x in ((killer_tpl, 8), (victim_tpl, victim_end - victim_tpl.shape[1])):
        y = (KF.ROW_H - t.shape[0]) // 2
        row[y:y + t.shape[0], x:x + t.shape[1]] = np.maximum(row[y:y + t.shape[0], x:x + t.shape[1]], t)
    c += rng.normal(0, noise, c.shape)
    return np.clip(c, 0, 255).astype(np.uint8)


def _rows(killer_tpl, victim_tpl, n=8, seed=3, **kw):
    rng = np.random.default_rng(seed)
    return [FA._row(_row_crop(rng, killer_tpl, victim_tpl, **kw)) for _ in range(n)]


def test_nick_com_outra_tag_e_aprendido_das_vitimas():
    """"Adversário -> Kason<outra tag>" em 8 fileiras: o molde sem a tag lê o Kason com segurança como vítima e o
    inteiro fica bem abaixo (``TAG_DROP``): o nick é aprendido (só ele) e a linha passa a dar a morte do Kason."""
    full = FA.scaled(KF.profiles()[FA.CANON], 1.0)
    rows = _rows(_enemy(), _tagged("Kason"))
    learned = FA.learned_names(rows, full)
    assert sorted(learned) == ["Kason"]
    p = FA.with_learned(full, learned)
    i = N.index("Kason")
    assert KF.obs_scores(rows[0], full)[0][i][0] < KF.VICTIM_MIN       # o molde inteiro não lê
    v, vok, _, _ = FA.obs_scores(rows[0], p)[0][i]
    assert v >= KF.VICTIM_MIN and vok
    # a linha que a leitura de sempre não lê, com a segunda leitura (como a gravada) nos 2 recortes
    flat = [FA._flat(*FA.obs_scores(r, p), 10.0 + k, 0) for k, r in enumerate(rows[:2])]
    low = [KF.Obs(10.0 + 0.5 * k, 0, [(0.30, False, 0.30, False)] * len(N), (0.1, False, 0.1, False)) for k in range(6)]
    ln = KF.Line(0, 10.0, 6, low, alt=KF.Line.from_dict({"tela": 0, "t": 10.0, "n": 6, "obs": flat}).obs)
    assert KF.label(ln)[:2] == ("Kason", None)


def test_adversario_com_nick_parecido_nao_e_aprendido():
    """A fileira em que quem matou é um dos nossos lido com segurança ("Atom.100T -> Kason<outra tag>") não ensina o
    nick: a vítima ali é adversário. Antes, um adversário de nick parecido com o nosso virava o nosso na tela, e a
    linha "Atom -> ele" virava a morte do Kason por fogo amigo, sem a kill do Atom."""
    full = FA.scaled(KF.profiles()[FA.CANON], 1.0)
    assert FA.learned_names(_rows(full.names["Atom"], _tagged("Kason")), full) == {}
    # com quem matou de fora, as mesmas vítimas ensinam
    assert sorted(FA.learned_names(_rows(_enemy(), _tagged("Kason")), full)) == ["Kason"]


def test_nick_com_a_tag_de_sempre_nao_e_aprendido():
    """O nick com a tag do molde inteiro ("Kason.100T"): o molde sem a tag lê a vítima com segurança, mas o inteiro lê
    igual (a queda fica longe de TAG_DROP): não há outra tag a aprender, e o nick da tela continua o do perfil."""
    full = FA.scaled(KF.profiles()[FA.CANON], 1.0)
    assert FA.learned_names(_rows(_enemy(), full.names["Kason"]), full) == {}


def test_learned_off_e_learned_end():
    """LEARNED_OFF: a nota do nick aprendido cai 0,10 como vítima e 0,15 como quem matou; LEARNED_END: só é vítima se
    acaba até LEARNED_END px do fim da fileira (o nick aprendido é cortado no fim da fileira)."""
    full = FA.scaled(KF.profiles()[FA.CANON], 1.0)
    rows = _rows(_enemy(), _tagged("Kason"), seed=5)
    p = FA.with_learned(full, FA.learned_names(rows, full))
    i = N.index("Kason")
    raw, _ = KF.obs_scores(rows[0], p)
    off, _ = FA.obs_scores(rows[0], p)
    # (os números, não a constante: o teste tem que cair se o desconto mudar)
    assert abs((raw[i][0] - off[i][0]) - 0.10) < 1e-6 and abs((raw[i][2] - off[i][2]) - 0.15) < 1e-6
    assert off[i][1]
    early = _rows(_enemy(), _tagged("Kason"), n=1, seed=6, victim_end=198 - 12)[0]
    assert KF.obs_scores(early, p)[0][i][1] and not FA.obs_scores(early, p)[0][i][1]


def test_o_nick_aprendido_dos_rotulos():
    """Os nicks aprendidos dos rótulos (``labeled_names``): as linhas nascidas junto com as mortes decididas de um
    jogador (``labels_of``) dão o molde do nick dele na tela, com pelo menos ``LBL_MIN`` linhas; e quem matou pelo
    nick aprendido é procurado antes do começo da vítima (``_victim_start``)."""
    from types import SimpleNamespace

    rng = np.random.default_rng(3)
    births = [100.0 + 20 * i for i in range(FA.LBL_MIN)]
    kills = {"linhas": [{"tela": 0, "t": b, "n": 6, "obs": [[b, 0]]} for b in births]}
    crops = {"recortes": [_crop(rng, "Atom", "Kason", 1.0) for _ in births], "linha": list(range(len(births)))}
    got = FA.labeled_names(kills, [("Kason", b + 0.5) for b in births], crops)
    tpl = got[0]["Kason"]
    full = KF.profiles()[FA.CANON].names["Kason"]
    assert tpl.shape[0] == 11 and abs(tpl.shape[1] - full.shape[1]) <= 3
    assert FA.labeled_names(kills, [("Kason", b + 0.5) for b in births[1:]], crops) == {}     # poucas linhas
    assert FA.labeled_names(kills, [("Kason", b) for b in births] + [("GMZ", births[0])], crops) == {}  # rótulo dividido
    row = FA._row(_crop(rng, "Atom", "Kason", 1.0, noise=0.0))
    assert abs(FA._victim_start(row) - (198 - full.shape[1])) <= 3
    assert FA._victim_start(np.full((KF.ROW_H, FA._W), 30, np.float32)) is None

    def fe(t, kind, who, **kw):
        return KF.FeedEvent(t, kind, who, 1, 2, **kw)

    rk = KF.RoundKills(events=[fe(10.0, "kill", "Atom"), fe(11.0, "kill", "GMZ", last=True),
                               fe(12.0, "morte", "Kason"), fe(13.0, "morte", "GMZ", late=True)],
                       icon_seen=[("Spiritz", 14.0)])
    maps = [SimpleNamespace(rounds=[SimpleNamespace(kills=rk), SimpleNamespace(kills=None)])]
    assert FA.labels_of(maps) == [("Kason", 12.0), ("Spiritz", 14.0)]
    rk.events[0].lines = (KF.Line(3, 10.0, 6, []),)
    lab = {"telas": {"3": {"usa": True, "usa_rot": True, "rotulados": ["Atom"], "sem_tag": []}}}
    assert [(e.t, e.kind, e.who) for e in FA.extra_events(maps, lab)] == [(10.0, "kill", "Atom"), (12.0, "morte", "Kason")]
    # quem matou sem o nick aprendido na tela que leu a kill: a kill não completa nada
    assert [(e.t, e.who) for e in FA.extra_events(maps, {"telas": {"3": {"usa": True, "rotulados": ["Atom"]}}})] == [(12.0, "Kason")]
    assert [(e.t, e.who) for e in FA.extra_events(maps, {"telas": {"3": {"usa": True, "sem_tag": ["Atom"]}}})] == [
        (10.0, "Atom"), (12.0, "Kason")]


def test_a_new_net_comes_with_a_new_tag():
    """A leitura gravada na pasta do vídeo é refeita quando a marca da rede (NET_TAG) muda: rede trocada sem trocar a marca
    deixaria as pastas antigas com a leitura da rede velha. Ao trocar o leitor_linhas.onnx, mude a NET_TAG e este par."""
    import hashlib

    from r6rounds import feedalt

    sha = hashlib.sha256(feedalt.NET_FILE.read_bytes()).hexdigest()[:16]
    assert (feedalt.NET_TAG, sha) == ("rede-c4", "ef434a7f34d6f538")
