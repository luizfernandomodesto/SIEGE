"""Regra das cores do kill feed na grade (``feedcor``): o nome nosso lido numa caixinha da cor do adversário daquela
tela perde a nota naquele papel.

Os recortes são sintéticos: os moldes inteiros do perfil 2 ("Nome.100T") colados num fundo escuro com ruído (como em
``test_feedalt``), e o recorte em cores com a caixinha de quem matou e a da vítima pintadas cada uma de uma cor."""

from __future__ import annotations

import numpy as np

from r6rounds import feedalt as FA
from r6rounds import feedcor as FC
from r6rounds import killfeed as KF

N = KF.NAMES
OURS = (200, 60, 160)          # BGR: roxo (o nosso time nesta tela)
THEIRS = (40, 200, 170)        # BGR: verde-amarelo (o adversário)
COLOR_SHAPE = (5, 72, 3)       # o recorte em cores da grade (``killfeed.COLOR_SCALE`` de ``feedalt.CROP_SHAPE``)


def _gray(rng, killer, victim):
    """O recorte em cinza com 'killer -> victim' (None: o nick do adversário, que não é nenhum molde nosso)."""
    c = np.full(FA.CROP_SHAPE, 30, np.float32)
    p = KF.profiles()[FA.CANON]
    row = c[FA._Y0:FA._Y0 + KF.ROW_H, FA._X0:FA._X0 + FA._W]
    for name, x in ((killer, 8), (victim, None)):
        if name is None:
            continue
        t = p.names[name]
        x = 198 - t.shape[1] if x is None else x
        y = (KF.ROW_H - t.shape[0]) // 2
        row[y:y + t.shape[0], x:x + t.shape[1]] = np.maximum(row[y:y + t.shape[0], x:x + t.shape[1]], t)
    c += rng.normal(0, 8.0, c.shape)
    return np.clip(c, 0, 255).astype(np.uint8)


def _color(killer_box, victim_box):
    """O recorte em cores: a caixinha de quem matou à esquerda de ``killfeed.VICTIM_X``, a da vítima à direita."""
    c = np.zeros(COLOR_SHAPE, np.uint8)
    cut = int((FA._X0 + KF.VICTIM_X) * COLOR_SHAPE[1] / FA.CROP_SHAPE[1])
    c[:, :cut] = killer_box
    c[:, cut:] = victim_box
    return c


def _live(spec):
    """Leituras e recortes: ``spec`` = [(tela, nascimento, quem matou, cor da caixinha dele, vítima, cor da dela,
    fileira dos recortes)]. Cada linha tem 6 observações lidas com os moldes do perfil 2 e 2 recortes (obs 1 e 3)."""
    rng = np.random.default_rng(11)
    ps = KF.profiles()
    lines, rec, cores, linha, obs, tela, ts, pos = [], [], [], [], [], [], [], []
    for t, birth, killer, kbox, victim, vbox, row_pos in spec:
        grays = [_gray(rng, killer, victim) for _ in range(6)]
        vals = []
        for k, g in enumerate(grays):
            names, you = KF.obs_scores(FA._row(g), ps[FA.CANON])
            vals.append(FA._flat(names, you, birth + 0.5 * k, 0))
        i = len(lines)
        lines.append({"tela": t, "t": birth, "n": 6, "obs": vals})
        for k in (1, 3):
            rec.append(grays[k])
            cores.append(_color(kbox, vbox))
            linha.append(i)
            obs.append(k)
            tela.append(t)
            ts.append(birth + 0.5 * k)
            pos.append(row_pos)
    tiles = sorted({s[0] for s in spec})
    kills = {"telas": [{"tela": t, "perfil": FA.CANON} for t in tiles], "linhas": lines}
    crops = {"recortes": np.array(rec), "cores": np.array(cores), "linha": np.array(linha, np.int32),
             "obs": np.array(obs, np.int32), "tela": np.array(tela, np.int32), "t": np.array(ts),
             "pos": np.array(pos, np.int32)}
    return kills, crops


def _sure(tile=0, n=12):
    """Linhas seguras da tela: um nome nosso matando um adversário, cada caixinha na cor do seu time."""
    return [(tile, 10.0 * j, N[j % 5], OURS, None, THEIRS, 0) for j in range(n)]


def _labels(kills, cv):
    lines = FC.attach(KF.from_readings(kills), cv)
    return [KF.label(ln)[:2] for ln in lines]


def test_nome_nosso_na_caixinha_do_adversario_perde_a_nota():
    # a última linha: GMZ (caixinha nossa) matou um adversário de nick parecido com o do Atom (caixinha deles)
    kills, crops = _live(_sure() + [(0, 200.0, "GMZ", OURS, "Atom", THEIRS, 0)])
    assert KF.label(KF.from_readings(kills)[-1])[:2] == ("Atom", "GMZ")
    cv = FC.color_vetoes(kills, crops)
    assert cv["telas"]["0"]["usa"] and cv["telas"]["0"]["amostras"] >= FC.MIN_SAMPLES
    last = str(len(kills["linhas"]) - 1)
    assert ["Atom", "v"] in cv["linhas"][last]
    assert not any(side == "k" for _, side in cv["linhas"][last])
    # nas linhas seguras nada é vetado
    assert all(int(i) == int(last) for i in cv["linhas"])
    # sem outra tela que leia outro nome nosso na mesma linha, a kill do GMZ fica
    assert _labels(kills, cv)[-1] == (None, "GMZ")


def test_nome_na_caixinha_certa_fica():
    # o Atom morto pelo adversário: a caixinha do Atom é a nossa, nada é vetado
    kills, crops = _live(_sure() + [(0, 200.0, None, THEIRS, "Atom", OURS, 0)])
    cv = FC.color_vetoes(kills, crops)
    assert str(len(kills["linhas"]) - 1) not in cv["linhas"]
    assert _labels(kills, cv)[-1] == ("Atom", None)


def test_recorte_fora_da_fileira_de_baixo_nao_conta():
    # a mesma linha impossível, mas recortada uma fileira acima (com o feed rolando): não veta
    kills, crops = _live(_sure() + [(0, 200.0, "GMZ", OURS, "Atom", THEIRS, 1)])
    cv = FC.color_vetoes(kills, crops)
    assert str(len(kills["linhas"]) - 1) not in cv["linhas"]


def test_linha_nosso_nosso_com_outra_tela_discordando_fica_neutra():
    # tela 0: "Atom matou Spiritz", a vítima na caixinha do adversário (antes, a morte do Spiritz); tela 1, a mesma
    # linha física: o Kason matou. Vetar só a vítima daria a kill ao Atom: a linha da tela 0 fica sem nome nosso
    spec = _sure() + [(0, 200.0, "Atom", OURS, "Spiritz", THEIRS, 0), (1, 200.0, "Kason", OURS, None, THEIRS, 0)]
    kills, crops = _live(spec)
    i = len(kills["linhas"]) - 2
    assert KF.label(KF.from_readings(kills)[i])[:2] == ("Spiritz", "Atom")
    cv = FC.color_vetoes(kills, crops)
    assert ["Spiritz", "v"] in cv["linhas"][str(i)]
    labs = _labels(kills, cv)
    assert labs[i] == (None, None)
    assert labs[i + 1] == (None, "Kason")


def test_linha_nosso_nosso_com_outra_tela_concordando_fica_com_quem_matou():
    spec = _sure() + [(0, 200.0, "GMZ", OURS, "Hotancold", THEIRS, 0), (1, 200.0, "GMZ", OURS, None, THEIRS, 0)]
    kills, crops = _live(spec)
    cv = FC.color_vetoes(kills, crops)
    i = len(kills["linhas"]) - 2
    assert KF.label(KF.from_readings(kills)[i])[:2] == ("Hotancold", "GMZ")
    assert _labels(kills, cv)[i] == (None, "GMZ")


def test_linha_nosso_nosso_de_outra_fileira_nao_conta_como_a_mesma():
    # a linha da tela 1 nasceu junto, mas uma fileira acima: não é a mesma linha física, a kill do GMZ fica
    spec = _sure() + [(0, 200.0, "GMZ", OURS, "Hotancold", THEIRS, 0), (1, 200.0, "Kason", OURS, None, THEIRS, 0)]
    kills, crops = _live(spec)
    kills["linhas"][-1]["obs"] = [[o[0], 1] + o[2:] for o in kills["linhas"][-1]["obs"]]
    cv = FC.color_vetoes(kills, crops)
    assert _labels(kills, cv)[len(kills["linhas"]) - 2] == (None, "GMZ")


def test_tela_sem_cores_separadas_nao_usa():
    # as duas caixinhas da mesma cor: a direção não tem tamanho, a regra não vale na tela
    spec = [(0, 10.0 * j, N[j % 5], OURS, None, OURS, 0) for j in range(12)] + [(0, 200.0, "GMZ", OURS, "Atom", OURS, 0)]
    kills, crops = _live(spec)
    cv = FC.color_vetoes(kills, crops)
    assert not cv["telas"]["0"]["usa"]
    assert cv["linhas"] == {}
    assert "nenhuma tela" in FC.summary(cv)


def test_sem_recortes_em_cores_nada_muda():
    kills, crops = _live(_sure() + [(0, 200.0, "GMZ", OURS, "Atom", THEIRS, 0)])
    sem = {k: v for k, v in crops.items() if k != "cores"}
    assert FC.color_vetoes(kills, sem) is None
    assert FC.color_vetoes(kills, None) is None
    lines = KF.from_readings(kills)
    before = [KF.label(ln)[:2] for ln in lines]
    assert [KF.label(ln)[:2] for ln in FC.attach(lines, None)] == before
    assert FC.summary(None) == ""


def test_add_to_readings():
    kills, crops = _live(_sure() + [(0, 200.0, "GMZ", OURS, "Atom", THEIRS, 0)])
    data = {"kills": kills}
    FC.add_to_readings(data, crops)
    assert FC.KEY in kills and kills[FC.KEY]["linhas"]
    # leitura já com a regra, live de uma tela só ou sem recortes: não mexe
    old = kills[FC.KEY]
    FC.add_to_readings(data, crops)
    assert kills[FC.KEY] is old
    single = {"kills": {**kills, "ocr": {}}}
    single["kills"].pop(FC.KEY)
    FC.add_to_readings(single, crops)
    assert FC.KEY not in single["kills"]
    bare = {"kills": {k: v for k, v in kills.items() if k != FC.KEY}}
    FC.add_to_readings(bare, None)
    assert FC.KEY not in bare["kills"]
    assert "1 linha(s)" in FC.summary(kills[FC.KEY])


def _weak(tile, birth, victim=None, killer=None, note=0.65):
    """Uma linha sem rótulo, lida com ``victim`` e ``killer`` só acima do mínimo do voto fraco do consenso."""
    names = [(note if n == victim else 0.30, n == victim, note if n == killer else 0.20, n == killer) for n in N]
    obs = [KF.Obs(birth + 0.5 * k, 0, list(names), (0.0, False, 0.0, False)) for k in range(4)]
    return KF.Line(tile, birth, 4, obs)


def test_consenso_empatado_sem_o_voto_da_linha_que_perdeu_o_rotulo():
    # 3 telas votam fraco "Hotancold morreu"; 3 votam "GMZ morreu", uma delas a linha que a regra das cores deixou sem
    # rótulo: o empate fica sem ela, e a morte do Hotancold vale
    lines = [_weak(t, 100.0 + 0.1 * t, victim="Hotancold") for t in range(3)]
    lines += [_weak(t, 100.0 + 0.1 * t, victim="GMZ") for t in range(3, 6)]
    labeled = [(ln, None, None) for ln in lines]
    assert [k for _, k, _ in KF._by_consensus(labeled, {})] == [None] * 6
    lines[5].color_off = True
    keys = [k for _, k, _ in KF._by_consensus(labeled, {})]
    assert keys == [("morte", "Hotancold")] * 3 + [None] * 3
    # sem empate, a linha vota como as outras
    labeled = [(ln, None, None) for ln in lines[3:]]
    assert [k for _, k, _ in KF._by_consensus(labeled, {})] == [("morte", "GMZ")] * 3


def test_linha_que_perde_o_rotulo_fica_marcada():
    # a linha "Atom matou Spiritz" que fica neutra (outra tela lê o Kason) perdeu o rótulo: ``color_off``; a da tela 1 e
    # a linha em que só a vítima sai (fica a kill do GMZ) não
    spec = _sure() + [(0, 200.0, "Atom", OURS, "Spiritz", THEIRS, 0), (1, 200.0, "Kason", OURS, None, THEIRS, 0),
                      (0, 300.0, "GMZ", OURS, "Atom", THEIRS, 0)]
    kills, crops = _live(spec)
    lines = FC.attach(KF.from_readings(kills), FC.color_vetoes(kills, crops))
    assert [ln.color_off for ln in lines[-3:]] == [True, False, False]
    assert not any(ln.color_off for ln in lines[:-3])
