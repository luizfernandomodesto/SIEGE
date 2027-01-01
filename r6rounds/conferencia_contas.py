"""As contas novas da conferência: o grupo 4 das regras (0.17.62).

São as regras que o programa ainda não calculava (kill depois de morto, o mesmo adversário duas vezes, seis mortes
deles, a linha do mesmo time, o relógio impossível, os nomes de adversário, a kill fraca de cada marca, o 1º duelo, o
objetivo contra o ícone do round, o personagem banido e o cadeado das bombs). A tabela (``conferencia.REGRAS``) diz o
nível de cada uma: nascem "conferir" ou "só para saber", e só sobem para "?" pela medição, com a palavra do analista.

Cada conta é uma função registrada com ``@conta(id)``, que recebe o ``Video`` e devolve os alertas feitos com
``Video.alerta``. Só lê: não muda kills, mortes, W/L, bomb, 1º duelo, objetivo, personagens nem as notas de nenhum
round. Este módulo é carregado no fim de ``conferencia``, com a tabela e o registro já definidos.

Nenhuma conta olha planilha, vídeo ou rede, e nenhuma traz nome de adversário: os nomes são os que o próprio vídeo deu
(``momentos.Moment.opponent``). Os limiares são os do desenho; nenhum foi ajustado olhando lives.
"""

from __future__ import annotations

import re
from collections import Counter
from statistics import median_low

from .conferencia import (NOTA_KILLS_DADAS, SABER, TIME, Ponto, Round, Video, _e, _nos_rounds, conta, eliminacao,
                          tem_relogio)

KILL_DEPOIS_S = 2.0             # kill_depois_de_morto: a kill mais do que isto depois da morte de quem matou
ARMADILHA = frozenset({"FRO", "GRID", "KAP", "LES", "THO"})     # ... e os personagens com armadilha, que mata sem ele
ANTES_DO_ROUND_S = 5.0          # relogio_impossivel: o lance mais do que isto antes do começo do round
FORA_DO_RITMO_S = 5.0           # relogio_contra_o_video: o relógio e a hora do vídeo de um lance fora dos outros por isto ou mais
DEPOIS_DO_LANCE_S = 4.0         # link_no_round_de_antes: o começo do round a menos disto do último lance do round anterior
SIGLA_MAIORIA = 80              # nick_de_outro_time: a sigla do mapa tem esta parte (%) dos lances com sigla, ou mais
NOMES_DO_TIME = 5               # nomes_demais: mais raízes de nome de adversário do que isto num mapa
MESMO_SEGUNDO_S = 1.0           # duelo_fora_da_ordem: os dois primeiros lances a menos disto: "no mesmo segundo"
PLANT_CEDO_S = 155              # plant_cedo: o plant com o relógio acima de 2:35
AUTOR_MORTO_S = 8.0             # autor_morto_antes: a morte de quem plantou mais do que isto antes do plant
TERCEIRO_BAN = 4                # personagem_banido: o 3º ban de cada tempo é feito no 4º round dele (o 4 e o 10)
RELIDA_PERTO_S = 6.0            # releitura_*: a linha relida é a do lance do programa até esta distância (o atraso entre as telas)
PLANT_ATE_O_FIM_S = 60.0        # plant_longe_do_fim: do plant à explosão passam 45 s; a folga é a do banner lido com atraso
MORTE_DELES = "morte"           # em ``RoundKills.theirs``: a linha de fogo amigo ou suicídio deles (a outra é "saiu")

_RELOGIO = re.compile(r"(\d+):(\d\d)")
_DEPOIS_DO_PLANT = "plant +"    # o relógio do lance de depois do plant (``momentos.after_plant``)
# (a nota que o ``bans`` dá à vaga: "Nosso ATK 3: DOK pela tela de revelação (os ícones davam BRA)")
_REVELACAO = re.compile(r"(?P<vaga>[^:]+): (?P<revelacao>\S+) pela tela de revelação \(os ícones davam (?P<icones>\S+)\)")
_MAPA_DA_BOMB = re.compile(r"^\([^)]*\)\s*")


# --------------------------------------------------------------------------
# O que várias contas usam
# --------------------------------------------------------------------------

def _segundos(clock: str | None) -> int | None:
    """O relógio "m:ss" em segundos; None no "?" e no lance de depois do plant ("plant +0:12")."""
    lido = _RELOGIO.fullmatch(clock or "")
    return None if lido is None else 60 * int(lido[1]) + int(lido[2])


def _no_video(t: float | None) -> str:
    from .video import format_time

    return "sem a hora lida" if t is None else f"em {format_time(t)} do vídeo"


def _hora(m) -> str:
    """Quando foi o lance, para a frase: "às 1:22" (o relógio do round), "0:12 depois do plant" ou a hora do vídeo."""
    clock = m.clock or ""
    if _segundos(clock) is not None:
        return f"às {clock}"
    if clock.startswith(_DEPOIS_DO_PLANT):
        return f"{clock[len(_DEPOIS_DO_PLANT):]} depois do plant"
    return _no_video(m.t)


def _curta(m) -> str:
    """A hora do lance entre parênteses, depois do nome: "1:40"."""
    from .video import format_time

    if m.clock and m.clock != "?":
        return m.clock
    return "sem a hora" if m.t is None else f"{format_time(m.t)} do vídeo"


def _s(segundos: float) -> str:
    """"9 s", "2,1 s"."""
    inteiro = abs(segundos - round(segundos)) < 0.05
    return (f"{segundos:.0f} s" if inteiro else f"{segundos:.1f} s").replace(".", ",")


def _n(n: int, um: str, varios: str) -> str:
    return f"{n} {um if n == 1 else varios}"


def _lista(itens) -> str:
    itens = list(itens)
    return itens[0] if len(itens) == 1 else ", ".join(itens[:-1]) + " e " + itens[-1]


def _onde(rounds) -> str:
    """Os rounds de uma lista de lances, como nos agrupados por mapa da conferência: "r1 ×2, r3"."""
    return ", ".join(f"r{n}" + (f" ×{k}" if k > 1 else "") for n, k in Counter(rounds).items())


def _lance(m) -> str:
    """"Kill do Atom", "Morte do Atom", "Plant do Atom" (ou "Plant deles", "Plant nosso (sem autor)")."""
    from .momentos import DOUBT, KILL, PLANT, THEIRS

    if m.kind == PLANT:
        return "Plant deles" if m.who == THEIRS else "Plant nosso (sem autor)" if m.who in ("", DOUBT) else f"Plant do {m.who}"
    return f"{'Kill' if m.kind == KILL else 'Morte'} do {m.who}"


def _ponto(v: Video, r: Round, t: float | None) -> Ponto:
    """O link ``lance``; sem a hora do lance, o começo do round."""
    return v.inicio(r) if t is None else v.lance(t)


def _mais(n: int, o_que: str, varios: str, who: str) -> str:
    """O resto da frase do alerta que junta os lances iguais de um jogador no round (um alerta por jogador)."""
    return "" if n < 1 else f" Há mais {_n(n, o_que, varios)} do {who} assim neste round."


def _raiz(nick: str) -> str:
    """O nome do adversário sem a sigla do time, em minúsculas."""
    from . import oponente

    return oponente.shown(nick).lower()


def _sigla(nick: str) -> str:
    """A sigla do time no nick (o que vem depois do ponto); "" sem ela."""
    from . import oponente

    inteiro, nome = oponente.whole(nick), oponente.shown(nick)
    return inteiro[len(nome):].strip(" .") if nome and inteiro.startswith(nome) else ""


def _saidas(rk) -> dict[str, float]:
    """Quem dos nossos saiu da partida no round, e quando: a morte que ``killfeed.apply_left`` põe, sem linha do feed
    (a mesma conta de ``momentos._hits``)."""
    return {e.who: e.t for e in rk.events if e.kind == "morte" and e.tiles and not (e.spliced or e.lines or e.order)}


def _grade(v: Video) -> bool:
    """O vídeo é de grade? Algum lance dele foi lido em 2 telas ou mais. Na live de uma tela só toda linha é de uma
    tela, e "lida numa tela só" não diz nada."""
    return any(e.tiles >= 2 for r in v.rounds() if r.rk is not None for e in (*r.rk.events, *r.rk.order_only))


def _do_duelo(duelo) -> str:
    """"OPD do GMZ": o 1º duelo com o nome que os lances usam (na coluna da planilha ele é "Gomez")."""
    from .killfeed import OPENING_NAMES

    nomes = {na_coluna: nome for nome, na_coluna in OPENING_NAMES.items()}
    return f"{duelo[1]} do {nomes.get(duelo[0], duelo[0])}"


def _confirmada(r: Round, who: str, kind: str, t: float | None):
    """A linha relida (``releitura.Row``) que é a deste lance de um dos nossos: a kill dele perto dessa hora, com as kills do
    programa iguais às linhas dele, ou a morte dele. As duas leituras são independentes: com ela, a dúvida sobre a prova do lance
    está respondida, e o alerta desce para "só para saber". None sem ela (também na leitura sem a releitura)."""
    from .momentos import KILL
    from .releitura import NONE, YOU

    linhas = (_relidas(r) or ()) if r.rk is not None and t is not None else ()
    if kind == KILL:
        dele = [x for x in linhas if x.sure and x.killer == who and x.victim not in {*_nossos(), YOU}]
        if len(dele) != r.rk.kills_of(who):
            return None
    else:
        dele = [x for x in linhas if x.dead and x.victim == who and (x.killer != NONE or x.seen > 1)]
    return next((x for x in dele if abs(x.t - t) <= RELIDA_PERTO_S), None)


def _dele_na_releitura(r: Round, who: str, t: float):
    """A linha relida perto dessa hora em que quem matou é ``who`` com sobra (``releitura.CLEAR_GAP``), em 3 telas ou mais, e quem
    morreu não é um dos nossos, mesmo sem dizer qual adversário é: a linha é uma kill nossa, e não de um adversário matando outro.
    Como em ``_confirmada``, as linhas relidas dele são tantas quantas as kills do programa (fora a que certamente é fogo amigo).
    None sem ela."""
    from .releitura import CLEAR_GAP, YOU

    nossos = {*_nossos(), YOU}
    dele = [x for x in _relidas(r) or () if x.killer == who and not (x.sure and x.victim in nossos)]
    if len(dele) != r.rk.kills_of(who):
        return None
    return next((x for x in dele if x.gaps[0] >= CLEAR_GAP and x.seen >= 3 and x.victim not in nossos
                 and abs(x.t - t) <= RELIDA_PERTO_S), None)


def _duelos(r: Round) -> list:
    """As kills e as mortes do round com a hora do vídeo, na ordem dela, sem a de quem saiu da partida (não é duelo)."""
    from .momentos import DEATH, KILL

    sairam = _saidas(r.rk)
    return sorted((m for m in r.lances if m.kind in (KILL, DEATH) and m.t is not None
                   and not (m.kind == DEATH and m.who in sairam)), key=lambda m: m.t)


# --------------------------------------------------------------------------
# Kills
# --------------------------------------------------------------------------

def _tab_igual(r: Round) -> bool:
    """O TAB do round (``killfeed.RoundKills.tab``) dá as mesmas kills e as mesmas mortes de cada um dos nossos."""
    tab = r.rk.tab
    return bool(tab) and set(tab["died"]) == set(r.rk.died) and all(tab["kills"].get(who, 0) == r.rk.kills_of(who) for who in _nossos())


def _bem_lida(r: Round, kill, grade: bool) -> bool:
    """A kill foi lida nítida numa tela, vista em duas ou mais, e o nome do adversário saiu. Sem o nome dele, ou na live de uma tela
    só (onde toda linha é de uma tela), quem prova é a conta: o round ganho por eliminação com as kills nossas fechando em 5
    (``conferencia.eliminacao``). Ela não diz de quem é a kill nem quem morreu: na grade isso vem da linha relida, dele contra um
    adversário (``_confirmada`` ou ``_dele_na_releitura``); na live de uma tela só, que não é relida, do TAB do round (``_tab_igual``)
    ou do personagem dele, que é de armadilha (``ARMADILHA``)."""
    from .momentos import KILL

    dela = [e for e in r.rk.events if e.kind == "kill" and e.who == kill.who and abs(e.t - kill.t) < MESMO_SEGUNDO_S and e.clear]
    if grade and not any(e.tiles >= 2 for e in dela):
        return False
    if grade and kill.opponent not in ("", "?"):
        return True
    if not dela or not r.ev.result == eliminacao(r) == "W":
        return False
    if not grade:
        return _tab_igual(r) or (r.ev.picks or {}).get(kill.who) in ARMADILHA
    return (_confirmada(r, kill.who, KILL, kill.t) or _dele_na_releitura(r, kill.who, kill.t)) is not None


@conta("kill_depois_de_morto")
def _kill_depois_de_morto(v: Video):
    """O jogador com morte e kill no round, as duas com a hora do vídeo, e a kill mais de ``KILL_DEPOIS_S`` depois da
    morte. Um alerta por jogador, com a kill mais tardia. Quem morreu ainda pode matar com um gadget que deixou (palavra do
    analista): se todas essas kills foram bem lidas (``_bem_lida``), o alerta desce para "só para saber"."""
    from .momentos import DEATH, KILL

    grade = _grade(v)
    for r in v.rounds():
        lances = r.lances
        for morte in lances:
            if morte.kind != DEATH or morte.t is None:
                continue
            depois = [k for k in lances if k.kind == KILL and k.who == morte.who and k.t is not None
                      and k.t - morte.t > KILL_DEPOIS_S]
            if not depois:
                continue
            kill = max(depois, key=lambda k: k.t)
            certa = all(_bem_lida(r, k, grade) for k in depois)
            porque = ("quem morreu ainda pode matar com um gadget que deixou, e a linha foi bem lida." if certa else
                      "pode ser um gadget que ficou, mas a linha foi mal lida: a kill pode ser de outro ou a morte ser falsa.")
            yield v.alerta(
                "kill_depois_de_morto", r, jogador=morte.who, em=v.lance(kill.t), nivel=SABER if certa else None,
                leu=f"morte {_curta(morte)}, kill {_curta(kill)}",
                motivo=f"{morte.who} morreu {_hora(morte)} e tem uma kill {_hora(kill)} ({_s(kill.t - morte.t)} depois): "
                       f"{porque}" + _mais(len(depois) - 1, "kill", "kills", morte.who))


@conta("mesmo_adversario_2x")
def _mesmo_adversario_2x(v: Video):
    """Duas kills do round com o mesmo adversário (o nome sem a sigla, em minúsculas; fora "?", vazio e "TK"). Só acende
    na grade: na live de uma tela só o nome repetido já sai "?" (``oponente.once``, em ``momentos``), e o que sobra é a
    mesma pessoa escrita de dois jeitos. Um alerta por round."""
    from . import oponente
    from .momentos import KILL

    if not _grade(v):
        return
    for r in v.rounds():
        mortos: dict[str, list] = {}
        for m in r.lances:
            if m.kind == KILL and oponente.known(m.opponent) and _raiz(m.opponent):
                mortos.setdefault(_raiz(m.opponent), []).append(m)
        repetidos = [lances for lances in mortos.values() if len(lances) > 1]
        if not repetidos:
            continue
        frases = [f"{oponente.shown(lances[0].opponent)} aparece morto "
                  f"{'duas vezes' if len(lances) == 2 else f'{len(lances)} vezes'} "
                  f"({_lista(f'{m.who} {_curta(m)}' for m in lances)})" for lances in repetidos]
        yield v.alerta("mesmo_adversario_2x", r, em=_ponto(v, r, repetidos[0][0].t),
                       leu=", ".join(oponente.whole(lances[0].opponent) for lances in repetidos),
                       motivo=f"{_lista(frases)}: pode ser a mesma linha contada duas vezes.")


@conta("seis_mortes_deles")
def _seis_mortes_deles(v: Video):
    """As kills nossas mais as mortes deles sem kill nossa (``RoundKills.theirs``, só as de tipo "morte": quem saiu não
    entra) passam de 5. O programa não conta essas linhas, e uma das kills pode ser uma delas."""
    from .killfeed import ROUND_KILLS
    from .video import format_time

    for r in v.rounds():
        rk = r.rk
        if rk is None:
            continue
        nossas = sum(rk.kills.values())
        deles = sorted(t for t, tipo in rk.theirs if tipo == MORTE_DELES)
        if not deles or nossas + len(deles) <= ROUND_KILLS:
            continue
        horas = _lista(format_time(t) for t in deles)
        uma = len(deles) == 1
        yield v.alerta(
            "seis_mortes_deles", r, em=v.lance(deles[0]), leu=f"{nossas} + {len(deles)}",
            motivo=f"{_n(nossas, 'kill nossa', 'kills nossas')} e mais {_n(len(deles), 'morte', 'mortes')} deles sem kill "
                   f"nossa (fogo amigo ou suicídio) em {horas} do vídeo: são {nossas + len(deles)} mortes deles. "
                   f"Uma das kills pode ser {'essa linha' if uma else 'uma dessas linhas'}.")


@conta("linha_do_mesmo_time")
def _linha_do_mesmo_time(v: Video):
    """A kill nossa que valeu com a linha dela, em pelo menos 1 tela, com as duas caixinhas da cor do mesmo time
    (``abs(Line.side_apart)`` abaixo de ``killfeed.SAME_TEAM_CUT``) e nenhuma tela com a cor de kill nossa (acima de
    ``killfeed.SIDE_CUT``). O programa só derruba a kill com 2 telas ou mais assim (``killfeed._same_team``). O lado de
    cada tela é o da linha do evento (``killfeed._event_sides``, só com as linhas dele). Fora o fogo amigo nosso.
    A kill que o feed relido confirma (``_confirmada``) é só para saber (medida em 29/12: 11 rounds de treino, nenhum errado), e
    também a de quem matou lido com sobra em 3 telas ou mais, com o nome do morto por ler (``_dele_na_releitura``): a cor de uma
    tela só perde para elas."""
    from . import oponente
    from .killfeed import SAME_TEAM_CUT, SIDE_CUT, _event_sides
    from .momentos import KILL
    from .video import format_time

    for r in v.rounds():
        rk = r.rk
        if rk is None:
            continue
        nosso_tk = {m.who for m in r.lances if m.kind == KILL and m.opponent == oponente.TK}
        achados: dict[str, list] = {}
        for e in rk.events:
            if e.kind != "kill" or not e.lines or e.who in nosso_tk:
                continue
            lados = _event_sides(e, ([], []))
            iguais = sum(abs(x) < SAME_TEAM_CUT for x in lados)
            if iguais and not any(x > SIDE_CUT for x in lados):
                achados.setdefault(e.who, []).append((e, iguais))
        for who, deles in achados.items():
            relidas = [_confirmada(r, who, KILL, e.t) or n == 1 and _dele_na_releitura(r, who, e.t) or None for e, n in deles]
            certa = None not in relidas
            e, iguais = deles[0]
            yield v.alerta(
                "linha_do_mesmo_time", r, jogador=who, em=v.lance(e.t), leu=_n(iguais, "tela", "telas"),
                nivel=SABER if certa else None,
                motivo=f"Kill do {who} em {format_time(e.t)} do vídeo: {'numa tela' if iguais == 1 else f'em {iguais} telas'} "
                       "os dois nomes da linha têm a cor do mesmo time"
                       + (f", mas relendo o feed linha por linha é dele mesmo: {_linha(relidas[0])}." if certa else
                          " (pode ser adversário matando adversário).") + _mais(len(deles) - 1, "kill", "kills", who))


@conta("relogio_impossivel")
def _relogio_impossivel(v: Video):
    """A kill ou a morte com o relógio lido acima de 3:00 (a ação do round dura 3 minutos), ou com a hora do vídeo mais
    de ``ANTES_DO_ROUND_S`` antes do começo do round. Um alerta por jogador."""
    from .momentos import DEATH, KILL
    from .relogio import ACTION_S
    from .video import format_time

    for r in v.rounds():
        comeco = v.inicio_s(r.match, r.n) if r.no_video else None
        achados: dict[str, list] = {}
        for m in r.lances:
            if m.kind not in (KILL, DEATH):
                continue
            lido = _segundos(m.clock)
            if lido is not None and lido > ACTION_S:
                frase = f"{_lance(m)} com o relógio em {m.clock}"
            elif m.t is not None and comeco is not None and comeco - m.t > ANTES_DO_ROUND_S:
                frase = f"{_lance(m)} em {format_time(m.t)} do vídeo, {_s(comeco - m.t)} antes do começo do round"
            else:
                continue
            achados.setdefault(m.who, []).append((m, frase))
        for who, deles in achados.items():
            m, frase = deles[0]
            yield v.alerta("relogio_impossivel", r, jogador=who, em=_ponto(v, r, m.t), leu=_curta(m),
                           motivo=f"{frase}: a linha pode não ser deste round." + _mais(len(deles) - 1, "lance", "lances", who))


@conta("relogio_contra_o_video")
def _relogio_contra_o_video(v: Video):
    """O relógio de um lance que não anda com a hora do vídeo. No mesmo round, a hora do vídeo mais o que o relógio marcava é
    sempre a mesma soma, e a hora do plant é a do lance menos o "plant +": o lance fora da soma dos outros por
    ``FORA_DO_RITMO_S`` ou mais é de outro round (o plant do round anterior), ou o relógio dele foi lido errado. O 0:00 fica
    de fora: ele espera quem ainda planta. Um alerta por jogador."""
    from .momentos import PLANT
    from .relogio import ACTION_S

    for r in v.rounds():
        rk = r.rk
        if rk is None or not r.no_video or rk.abandoned is not None:
            continue
        antes, depois, plant = [], [], None
        for m in r.lances:
            if m.t is None:
                continue
            if 0 < (_segundos(m.clock) or 0) <= ACTION_S:        # (acima de 3:00 é o relogio_impossivel e o plant_cedo)
                antes.append((m, m.t + _segundos(m.clock)))
                plant = m if m.kind == PLANT else plant
            elif (m.clock or "").startswith(_DEPOIS_DO_PLANT):
                depois.append((m, m.t - (_segundos(m.clock[len(_DEPOIS_DO_PLANT):]) or 0)))
        achados: dict[str, list] = {}
        for lances, certo in ((antes, None), (depois, None if plant is None else plant.t)):
            if len(lances) < (2 if certo is None else 1):
                continue
            meio = median_low(x for _, x in lances) if certo is None else certo
            for m, soma in lances:
                if abs(soma - meio) >= FORA_DO_RITMO_S:
                    achados.setdefault(m.who, []).append((m, abs(soma - meio)))
        for who, deles in achados.items():
            m, longe = deles[0]
            yield v.alerta("relogio_contra_o_video", r, jogador=who, em=_ponto(v, r, m.t), leu=_curta(m),
                           motivo=f"{_lance(m)} {_hora(m)}, mas a hora do vídeo dá {_s(longe)} de diferença para os outros "
                                  "lances do round: o relógio pode estar errado, ou o lance ser de outro round."
                                  + _mais(len(deles) - 1, "lance", "lances", who))


@conta("link_no_round_de_antes")
def _link_no_round_de_antes(v: Video):
    """O link do round abre antes (ou a menos de ``DEPOIS_DO_LANCE_S``) do último lance do round anterior: o jogo leva mais do
    que isso do fim de um round ao começo do outro. Acontece no round de banner não achado, em que o fim dele é estimado."""
    from .momentos import DEATH, KILL
    from .video import format_time

    for match in v.maps:
        for antes, r in zip(v.rounds(match), v.rounds(match)[1:]):
            rk, comeco = antes.rk, v.inicio_s(match, r.n) if r.no_video else None
            if comeco is None or rk is None or rk.redone is not None or rk.abandoned is not None:
                continue
            ultimo = max((m for m in antes.lances if m.kind in (KILL, DEATH) and m.t is not None), key=lambda m: m.t, default=None)
            if ultimo is None or comeco - ultimo.t >= DEPOIS_DO_LANCE_S:
                continue
            depois = comeco - ultimo.t
            yield v.alerta("link_no_round_de_antes", r, leu=format_time(comeco),
                           motivo=f"O link do round {r.n} abre em {format_time(comeco)} do vídeo, {_s(abs(depois))} "
                                  f"{'depois' if depois >= 0 else 'antes'} do último lance do round {antes.n} "
                                  f"({_lance(ultimo)}, {_curta(ultimo)}): ele pode abrir no round errado.")


@conta("nick_de_outro_time")
def _nick_de_outro_time(v: Video):
    """O adversário com a sigla (o que vem depois do ponto) diferente da sigla do mapa: a que tem ``SIGLA_MAIORIA`` por
    cento ou mais dos lances com sigla dele. Maiúsculas e minúsculas contam como a mesma sigla (a leitura não separa
    "XYZ" de "Xyz"). O time misto, sem maioria, não acende. Um alerta por mapa, com um filho por lance: o jogador
    emprestado de outro time aparece em todos os rounds (eram 30 alertas numa live só), e a pergunta é uma."""
    from . import oponente
    from .momentos import DEATH, KILL

    for match in v.maps:
        com_sigla = [(r, m, _sigla(m.opponent)) for r in v.rounds(match) for m in r.lances
                     if m.kind in (KILL, DEATH) and oponente.known(m.opponent) and _sigla(m.opponent)]
        if not com_sigla:
            continue
        do_mapa, lances = Counter(sigla.upper() for *_, sigla in com_sigla).most_common(1)[0]
        if lances * 100 < SIGLA_MAIORIA * len(com_sigla):
            continue
        escrita = Counter(sigla for *_, sigla in com_sigla if sigla.upper() == do_mapa).most_common(1)[0][0]
        de_fora = [(r, m) for r, m, sigla in com_sigla if sigla.upper() != do_mapa]
        if not de_fora:
            continue
        nicks: dict[str, list[int]] = {}
        for r, m in de_fora:
            nicks.setdefault(oponente.whole(m.opponent), []).append(r.n)
        primeiro, lance = de_fora[0]
        if len(de_fora) == 1:
            em = "em" if lance.kind == KILL else "para"
            com = f'{_lance(lance)} {em} "{oponente.whole(lance.opponent)}" no round {primeiro.n}'
        else:
            com = f"{len(de_fora)} lances com " + _lista(f'"{nick}" ({_onde(rounds)})' for nick, rounds in nicks.items())
        yield v.alerta("nick_de_outro_time", match=match, em=_ponto(v, primeiro, lance.t), leu=_lista(nicks),
                       filhos=[v.filho(r, _ponto(v, r, m.t)) for r, m in de_fora],
                       motivo=f'{com}; os outros adversários do mapa são ".{escrita}".')


@conta("nomes_demais")
def _nomes_demais(v: Video):
    """Mais de ``NOMES_DO_TIME`` nomes de adversário diferentes no mapa (sem a sigla, em minúsculas), ou dois nomes
    escritos de jeitos diferentes que ``oponente.same_nick`` dá como o mesmo jogador. Um alerta por mapa, com o link no
    lance do nome mais raro. Não troca nome nenhum: qual é o certo é de olho."""
    from . import oponente
    from .momentos import DEATH, KILL

    for match in v.maps:
        vistos: dict[str, list] = {}
        for r in v.rounds(match):
            for m in r.lances:
                if m.kind in (KILL, DEATH) and oponente.known(m.opponent):
                    vistos.setdefault(oponente.whole(m.opponent), []).append((r, m))
        nomes = sorted(vistos, key=lambda nome: -len(vistos[nome]))           # (o mais visto primeiro; no empate, o 1º do vídeo)
        raizes = {_raiz(nome) for nome in nomes} - {""}
        pares = [(a, b) for i, a in enumerate(nomes) for b in nomes[i + 1:] if oponente.same_nick(a, b)]
        if len(raizes) <= NOMES_DO_TIME and not pares:
            continue
        frases = []
        if len(raizes) > NOMES_DO_TIME:
            frases.append(f"{len(raizes)} nomes de adversário neste mapa.")
        if pares:
            a, raro = pares[0]
            frases.append(f'"{a}" ({_n(len(vistos[a]), "lance", "lances")}) e "{raro}" ({len(vistos[raro])}) podem ser o mesmo.')
            if len(pares) > 1:
                frases.append(f"Há mais {_n(len(pares) - 1, 'par', 'pares')} de nomes assim.")
        else:
            raro = nomes[-1]
            frases.append(f'O mais raro é "{raro}" ({_n(len(vistos[raro]), "lance", "lances")}).')
        r, m = vistos[raro][0]
        yield v.alerta("nomes_demais", match=match, em=_ponto(v, r, m.t), leu=_n(len(raizes), "nome", "nomes"),
                       filhos=[v.filho(r, _ponto(v, r, m.t))], motivo=" ".join(frases))


@conta("morte_so_pelos_icones")
def _morte_so_pelos_icones(v: Video):
    """A morte nossa sem adversário lido que só veio dos ícones da barra (``RoundKills.icon_deaths``, sem linha do feed)
    ou, na grade, de uma tela só. Fora quem saiu da partida e a morte que só o fim do round deu (``RoundKills.wiped``), também
    a que tem uma linha que só diz a hora (``FeedEvent.wiped_only``). A que o feed relido mostra (``_confirmada``) é só para saber
    (medida em 29/12: 10 rounds de treino, todas as mortes certas)."""
    from . import oponente
    from .momentos import DEATH

    grade = _grade(v)
    for r in v.rounds():
        rk = r.rk
        if rk is None:
            continue
        sairam, pelos_icones = _saidas(rk), {who for who, _ in rk.icon_deaths}
        for m in r.lances:
            if m.kind != DEATH or m.opponent not in ("", oponente.DOUBT) or m.who in sairam or m.who in rk.wiped:
                continue
            linhas = [e for e in rk.events if e.kind == "morte" and e.who == m.who]
            if linhas and all(e.wiped_only for e in linhas):
                continue
            if not linhas and m.who in pelos_icones:
                como = "só pelos ícones da barra"
            elif linhas and grade and max(e.tiles for e in linhas) <= 1:
                como = "lida numa tela só"
            else:
                continue
            relida = _confirmada(r, m.who, DEATH, m.t)
            yield v.alerta("morte_so_pelos_icones", r, jogador=m.who, em=_ponto(v, r, m.t), leu=como,
                           nivel=None if relida is None else SABER,
                           motivo=f"Morte do {m.who} {_hora(m)} sem adversário lido ({como}): " + (
                               "pode não ser kill." if relida is None else
                               f"relendo o feed linha por linha, ela está lá: {_linha(relida)}."))


def _marca_fraca(e, grade: bool) -> str | None:
    """A marca de kill fraca do evento do feed, uma só por kill (a mais específica primeiro): a emendada também é
    completada (``filled``), e a completada e a que valeu pela linha também são de uma tela só."""
    if e.vacant:
        return "fileira_vaga"
    if e.spliced:
        return "emendada"
    if e.filled:
        return "completada"
    if e.by_line:
        return "pela_linha"
    if e.reborn or e.copies:
        return "renascida"
    if e.solo or (grade and e.tiles == 1 and not e.clear):
        return "uma_tela"
    return None


def _frase_fraca(marca: str, e) -> str:
    if marca == "emendada":
        return "lida na segunda metade de uma linha longa do feed (a hora é estimada)."
    if marca == "fileira_vaga":
        return "que é uma de duas quase juntas: uma tela só leu as duas, e nas outras a linha dessa hora não deu para ler."
    if marca == "completada":
        return "que só entrou para fechar a conta do round ganho por eliminação."
    if marca == "pela_linha":
        return "lida numa tela só, que valeu pela mesma linha em outra tela."
    if marca == "renascida":
        if e.copies:
            uma = e.copies == 1
            return (f"com mais {_n(e.copies, 'linha igual', 'linhas iguais')} nas telas que não "
                    f"{'foi contada' if uma else 'foram contadas'} (a mesma linha renascida no feed).")
        return "que é a linha de uma kill já contada, renascida no feed."
    if e.tiles > 1:        # (``solo`` também é a kill que só entrou com as telas juntas: ``killfeed._net_joint`` e as outras)
        return f"que nenhuma tela leu sozinha: valeu pelas {e.tiles} telas juntas."
    return "lida numa tela só."


@conta("kill_fraca_completada", "kill_fraca_emendada", "kill_fraca_uma_tela", "kill_fraca_pela_linha",
       "kill_fraca_renascida", "kill_fraca_fileira_vaga")
def _kill_fraca(v: Video):
    """A kill que valeu com uma das marcas de prova fraca do ``killfeed.FeedEvent``: completada (``filled``), emendada
    (``spliced``), de uma tela só (``solo``, ou, na grade, 1 tela sem ``clear``), pela linha (``by_line``), renascida
    (``reborn`` ou ``copies``) e de uma tela só com a fileira vaga nas outras (``vacant``). Cada kill acende uma regra só
    (``_marca_fraca``), e cada regra dá um alerta por jogador.
    A ``solo`` de 2 telas ou mais é a kill que nenhuma tela leu sozinha e as telas juntas deram: a frase diz isso.
    A que o feed relido confirma (``_confirmada``) é só para saber.

    A renascida que voltou a contar perde as marcas (``killfeed._count_copies`` grava ``reborn=False, copies=0``): com
    os campos que existem, a regra só vê a kill com cópias que não foram contadas."""
    from .momentos import KILL
    from .video import format_time

    grade = _grade(v)
    for r in v.rounds():
        rk = r.rk
        if rk is None:
            continue
        achados: dict[tuple, list] = {}
        for e in rk.events:
            marca = _marca_fraca(e, grade) if e.kind == "kill" else None
            if marca is not None:
                achados.setdefault((marca, e.who), []).append(e)
        for (marca, who), deles in achados.items():
            e = deles[0]
            certa = all(_confirmada(r, who, KILL, e.t) is not None for e in deles)
            yield v.alerta(f"kill_fraca_{marca}", r, jogador=who, em=v.lance(e.t), leu=_n(e.tiles, "tela", "telas"),
                           nivel=SABER if certa else None,
                           motivo=f"Kill do {who} em {format_time(e.t)} do vídeo {_frase_fraca(marca, e)}"
                                  + _mais(len(deles) - 1, "kill", "kills", who))


# --------------------------------------------------------------------------
# 1º duelo (nenhuma sobe: a célula fica como foi lida)
# --------------------------------------------------------------------------

@conta("duelo_nao_lido")
def _duelo_nao_lido(v: Video):
    """O round do vídeo com kills ou mortes lidas e o 1º duelo vazio. O round de kills "?" fica de fora (as kills dele
    não foram lidas: é o alerta das kills que pede para olhar)."""
    for r in v.rounds():
        rk = r.rk
        if rk is None or not r.no_video or rk.not_read or rk.opening is not None:
            continue
        kills, mortes = sum(rk.kills.values()), len(rk.died)
        if not kills and not mortes:
            continue
        ha = "kills e mortes" if kills and mortes else "kills" if kills else "mortes"
        yield v.alerta("duelo_nao_lido", r, motivo=f"1º duelo não lido (há {ha} no round).")


@conta("duelo_fora_da_ordem")
def _duelo_fora_da_ordem(v: Video):
    """O 1º duelo não é o 1º lance pela hora do vídeo entre as kills e as mortes do round. Fora o round com fogo amigo
    deles na abertura (``RoundKills.their_teamkill``), o de começo fora do vídeo, o 1º duelo dado pelo analista
    (``fixed_opening``) e a saída da partida, que não é duelo (``duelo_saiu_antes``). Com os dois primeiros lances a
    menos de ``MESMO_SEGUNDO_S``, vale a ordem da lista que ele vê (o relógio e a linha de cima do feed): se ela começa pelo 1º
    duelo, os dois dizem o mesmo; se não, a frase diz "no mesmo segundo" (era só para saber; medida em 29/12: 4 rounds de
    2.177, 2 com o 1º duelo e 1 com a ordem dos lances acertados à mão). Se o feed relido também abre com esse lance, quem diz é o
    ``releitura_duelo``: seriam dois alertas do mesmo erro."""
    from .killfeed import OPD, OPENING_NAMES, OPK
    from .momentos import KILL

    for r in v.rounds():
        rk = r.rk
        if rk is None or not r.no_video:
            continue
        duelo = rk.opening
        if (duelo is None or rk.fixed_opening is not None or rk.their_teamkill is not None or rk.start_cut
                or rk.start_missing):
            continue
        lances = _duelos(r)
        if not lances:
            continue
        juntos = [m for m in lances if m.t - lances[0].t < MESMO_SEGUNDO_S]
        primeiro = next(m for m in r.lances if m in juntos)
        o_dele = (OPENING_NAMES.get(primeiro.who, primeiro.who), OPK if primeiro.kind == KILL else OPD)
        relido = _duelo_relido(r)
        if o_dele == tuple(duelo) or relido is not None and relido[1] == o_dele:
            continue
        o_lance = f"a {'kill' if primeiro.kind == KILL else 'morte'} do {primeiro.who} {_hora(primeiro)}"
        yield v.alerta(
            "duelo_fora_da_ordem", r, em=v.lance(primeiro.t), leu=f"{duelo[1]} {duelo[0]}",
            motivo=f"1º duelo: {_do_duelo(duelo)}, mas o 1º lance da lista é {o_lance}"
                   + (", no mesmo segundo que o lance seguinte." if len(juntos) > 1 else "."))


@conta("duelo_saiu_antes")
def _duelo_saiu_antes(v: Video):
    """Um dos nossos saiu da partida antes do 1º lance de kill ou de morte do round."""
    from .momentos import DEATH, KILL

    for r in v.rounds():
        rk = r.rk
        if rk is None or not r.no_video:
            continue
        sairam = _saidas(rk)
        lances = _duelos(r) if sairam else []
        if not lances:
            continue
        primeiro = lances[0]
        duelo = rk.opening
        ficou = f"O 1º duelo saiu {_do_duelo(duelo)}." if duelo else "O 1º duelo ficou vazio."
        for who, t in sairam.items():
            if t >= primeiro.t:
                continue
            saida = next((m for m in r.lances if m.kind == DEATH and m.who == who), None)
            yield v.alerta(
                "duelo_saiu_antes", r, jogador=who, em=v.lance(t), leu=f"{duelo[1]} {duelo[0]}" if duelo else "",
                motivo=f"{who} saiu da partida {_no_video(t) if saida is None else _hora(saida)}, antes da 1ª "
                       f"{'kill' if primeiro.kind == KILL else 'morte'} ({primeiro.who} {_curta(primeiro)}). {ficou}")


@conta("duelo_de_prova_fraca")
def _duelo_de_prova_fraca(v: Video):
    """O 1º duelo do round é um lance sem o relógio lido, ou uma kill com uma das marcas de prova fraca (``_marca_fraca``): se
    ela não é deste round, ou não é kill, o 1º duelo é outro. Medida em 29/12: 3 rounds de 2.177, 2 com o 1º duelo errado. A kill
    fraca que o feed relido confirma (``_confirmada``) é só para saber."""
    from .killfeed import OPD, OPENING_NAMES, OPK
    from .momentos import DOUBT, KILL
    from .video import format_time

    grade, relogio = _grade(v), tem_relogio(v)
    for r in v.rounds():
        rk = r.rk
        if rk is None or not r.no_video or rk.opening is None or rk.fixed_opening is not None or rk.not_read:
            continue
        lances = _duelos(r)
        if not lances:
            continue
        primeiro = lances[0]
        kill = primeiro.kind == KILL
        if (OPENING_NAMES.get(primeiro.who, primeiro.who), OPK if kill else OPD) != tuple(rk.opening):
            continue                            # (é o ``duelo_fora_da_ordem``)
        e = next((e for e in rk.events if e.kind == "kill" and e.who == primeiro.who and abs(e.t - primeiro.t) <= KILL_DEPOIS_S),
                 None) if kill else None
        marca = _marca_fraca(e, grade) if e is not None else None
        marca = None if marca == "renascida" else marca        # (a dúvida dela é quantas kills são, não se houve a 1ª)
        if marca is None and not (relogio and primeiro.clock == DOUBT):
            continue
        como = "sem a hora do relógio lida." if marca is None else _frase_fraca(marca, e)
        certa = marca is not None and _confirmada(r, primeiro.who, KILL, primeiro.t) is not None
        yield v.alerta("duelo_de_prova_fraca", r, jogador=primeiro.who, em=v.lance(primeiro.t), nivel=SABER if certa else None,
                       leu=f"{rk.opening[1]} {rk.opening[0]}",
                       motivo=f"O 1º duelo é a {'kill' if kill else 'morte'} do {primeiro.who} em {format_time(primeiro.t)} do "
                              f"vídeo, {como} Se ela não valer, o 1º duelo é outro.")


# --------------------------------------------------------------------------
# O feed relido linha por linha (``releitura``) contra o que o programa decidiu
# --------------------------------------------------------------------------

def _relidas(r: Round) -> list | None:
    """As linhas do feed do round relidas (``releitura.Row``), na ordem do feed; None no round que não foi relido."""
    return getattr(r.rk, "reread", None) if r.no_video else None


def _nossos() -> frozenset:
    from .killfeed import NAMES

    return frozenset(NAMES)


def _linha(x, com_hora: bool = True) -> str:
    """"Fulano.XYZ > Atom (1:02:30)", a linha relida e a hora do vídeo; na queda e no suicídio, só quem morreu. ("YOU" que ficou sem
    nome é o dono da tela.)"""
    from .releitura import NONE, UNKNOWN, YOU
    from .video import format_time

    quem = {YOU: "YOU (o dono da tela)", UNKNOWN: "alguém"}
    matou, morreu = quem.get(x.killer, x.killer), quem.get(x.victim, x.victim) or "alguém"
    return (f"{matou} > {morreu}" if x.killer != NONE else f"{morreu}, sem ninguém no lugar de quem matou") + (
        f" ({format_time(x.t)})" if com_hora else "")


def quem_faltou(r: Round, n: int) -> str:
    """O fim da frase do ``kills_faltam`` quando o feed relido mostra as mesmas kills nossas e fecha a conta: os ``n`` que faltam
    morreram por fogo amigo ou suicídio deles. "" se não fecha. Só ajuda a responder: o "?" continua (medida em 29/12: 5 dos 10
    rounds de treino, as kills certas nos 5)."""
    from .releitura import NONE, YOU

    nossos, linhas = _nossos(), _relidas(r) or ()
    matou = sum(x.sure and x.killer in nossos and x.victim not in {*nossos, YOU} for x in linhas)
    deles = [x for x in linhas if (x.sure and x.killer != x.victim or x.dead and x.killer == NONE and x.seen > 1)
             and not {x.killer, x.victim} & {*nossos, YOU}]
    if len(deles) != n or matou != sum(r.rk.kills.values()):
        return ""
    return (f" Relendo o feed linha por linha, {'quem falta morreu' if n == 1 else 'os que faltam morreram'} sem kill nossa: "
            f"{_lista(_linha(x) for x in deles)}.")


def _mortos(linhas) -> str:
    """"Fulano.XYZ em 1:02:30 e Beltrano.XYZ em 1:02:41 do vídeo": quem morreu em cada linha relida, e a hora do vídeo."""
    from .releitura import UNKNOWN
    from .video import format_time

    return _lista(f"{'alguém' if x.victim == UNKNOWN else x.victim} em {format_time(x.t)}" for x in linhas) + " do vídeo"


def _sem_par(horas: list[float], linhas: list) -> tuple[list[float], list]:
    """Os lances do programa sem linha relida perto (``RELIDA_PERTO_S``), e as linhas relidas sem lance: cada um casa com o mais
    perto que sobrou."""
    horas, linhas = list(horas), list(linhas)
    while horas and linhas:
        d, i, j = min((abs(t - x.t), i, j) for i, t in enumerate(horas) for j, x in enumerate(linhas))
        if d > RELIDA_PERTO_S:
            break
        del horas[i], linhas[j]
    return horas, linhas


def _no_escuro(r: Round, who: str, kind: str) -> int:
    """Quantos lances de um dos nossos caem num trecho em que nenhuma tela mostrava o feed (``RoundKills.unread``), ou, sem hora,
    podem cair: a releitura também não tinha como vê-los (Tryout 5/5 Labs r7, a 2ª kill do Atom)."""
    if not r.rk.unread:
        return 0
    return sum(m.kind == kind and m.who == who and (m.t is None or any(a - RELIDA_PERTO_S <= m.t <= b + RELIDA_PERTO_S for a, b in r.rk.unread))
               for m in r.lances)


def _nessa_hora(t: float | None, linhas: list, fora: str) -> str:
    """O que o feed relido mostra na hora de um lance que não está nele: " Perto de 1:02:30 do vídeo o feed diz Fulano.XYZ > Atom."."""
    from .video import format_time

    if t is None:
        return ""
    perto = min((x for x in linhas if x.sure and abs(x.t - t) <= RELIDA_PERTO_S and x.killer != fora), key=lambda x: abs(x.t - t),
                default=None)
    if perto is None:
        return f" Não achei a linha do lance de {format_time(t)} do vídeo."
    return f" Perto de {format_time(t)} do vídeo o feed diz {_linha(perto, False)}."


@conta("releitura_kills")
def _releitura_kills(v: Video):
    """As kills de um dos nossos que não são tantas quanto as linhas dele no feed relido. A linha que não deu para ler inteira e pode
    ser dele conta a favor do programa: só não acende o alerta de kill a mais. Não é dele a que uma tela só mostra e em que o morto
    não é nenhum dos dez: é treino contra bots (CAG 10/4 Villa r1, "kills" de antes do round)."""
    from .momentos import KILL
    from .releitura import CLEAR_GAP, UNKNOWN, YOU
    from .video import format_time

    nossos = _nossos()
    for r in v.rounds():
        linhas = _relidas(r)
        if linhas is None or r.rk.not_read or any(n.startswith(NOTA_KILLS_DADAS) for n in r.ev.notes):
            continue
        certas = [x for x in linhas if x.sure and x.victim not in {*nossos, YOU}]     # (o dono da tela também é nosso)
        mortos = {x.victim for x in certas} | nossos
        for who in sorted(nossos):
            dele = [x for x in certas if x.killer == who]
            talvez = [x for x in linhas if not x.sure and x.killer in (who, UNKNOWN, YOU) and (x.victim or x.seen > 1)
                      and (x.victim not in mortos or x.killer == who and x.gaps[0] >= CLEAR_GAP)]
            talvez += [x for x in dele if x.either]                       # (a linha que duas telas leram com mortos diferentes)
            talvez += [x for x in certas if x.killer == YOU]              # (a tela de alguém, e nenhuma outra que diga quem é)
            n = r.rk.kills_of(who)
            if len(dele) <= n <= len(dele) + len(talvez) + _no_escuro(r, who, KILL):
                continue
            horas, novas = _sem_par([m.t for m in r.lances if m.kind == KILL and m.who == who and m.t is not None], dele)
            vejo = f"vejo {len(dele)} ({_mortos(dele)})." if dele else "não vejo nenhuma."
            if n > len(dele):
                t = horas[0] if horas else None
                bot = next((x for x in linhas if x.killer == who and not x.victim and t is not None and abs(x.t - t) <= RELIDA_PERTO_S), None)
                resto = _nessa_hora(t, linhas, who) if bot is None else (
                    f" Na linha de {format_time(bot.t)} do vídeo o morto não é nenhum dos dez nomes da partida, e só uma tela a mostra.")
            else:
                t = novas[0].t if novas else dele[0].t
                a_que = "A que" if len(novas) == 1 else "As que"
                resto = f" {a_que} o programa não contou: {_mortos(novas)}." if novas and n else ""
            contou = f"contou {_n(n, 'kill', 'kills')}" if n else "não contou nenhuma kill"
            yield v.alerta("releitura_kills", r, jogador=who, leu=str(n), em=_ponto(v, r, t),
                           motivo=f"O programa {contou} do {who}; relendo o feed linha por linha, {vejo}{resto}")


def _barra_sem_morte(r: Round, t: float) -> bool:
    """Os ícones da barra de cima (``killfeed.RoundKills.bar``) foram lidos e nenhum dos nossos apagou perto dessa hora. Só no round
    ganho: no perdido, uma morte em cada quatro não tem o ícone (a barra some com o time), e aí isso não diz nada."""
    return r.ev.result == "W" and r.rk.bar is not None and all(abs(apagou - t) > RELIDA_PERTO_S for apagou, *_ in r.rk.bar[1])


@conta("releitura_morte")
def _releitura_morte(v: Video):
    """A morte de um dos nossos que o programa deu e o feed relido não mostra, ou o contrário. A que veio só dos ícones da barra
    (``morte_so_pelos_icones``) também: a linha dela é o que falta (nas lives de treino, as 3 sem linha relida eram falsas). A linha
    sem quem matou e numa tela só não acusa a falta de uma morte: é treino contra bots, de antes do round 1 (DZ Acad 6/11 Labs r1). A
    de uma tela só com quem matou ilegível, sem o morto lido com sobra, pode ser uma mensagem do jogo apagada: é só para saber quando
    os ícones da barra dizem que ninguém morreu ali (``_barra_sem_morte``)."""
    from .momentos import DEATH
    from .releitura import CLEAR_GAP, NONE, UNKNOWN, YOU

    for r in v.rounds():
        linhas = _relidas(r)
        if linhas is None or r.rk.not_read:
            continue
        sem_linha = {*r.rk.wiped, *_saidas(r.rk)}          # (o time eliminado e quem saiu: ninguém espera a linha)
        for who in sorted(_nossos()):
            dele = [x for x in linhas if x.dead and x.victim == who]
            provas = [x for x in dele if x.seen > 1 or x.killer != NONE]
            boas = [x for x in provas if x.seen > 1 or x.killer != UNKNOWN or x.gaps[1] >= CLEAR_GAP or not _barra_sem_morte(r, x.t)]
            prova = next(iter(boas or provas), None)
            if prova is not None and who not in r.rk.died:
                yield v.alerta("releitura_morte", r, jogador=who, leu="vivo", em=v.lance(prova.t), nivel=None if boas else SABER,
                               motivo=f"O programa não contou a morte do {who}; relendo o feed linha por linha, " + (
                                   f"ela está lá: {_linha(prova)}." if boas else
                                   f"uma tela só mostra o que pode ser ela, e nos ícones da barra ninguém morreu ali: {_linha(prova)}."))
            if dele or who not in r.rk.died or who in sem_linha or _no_escuro(r, who, DEATH) or any(
                    x.victim == who or x.seen and x.victim in (UNKNOWN, YOU) for x in linhas):
                continue
            t = next((m.t for m in r.lances if m.kind == DEATH and m.who == who), None)
            yield v.alerta("releitura_morte", r, jogador=who, leu="morto", em=_ponto(v, r, t),
                           motivo=f"O programa contou a morte do {who}; relendo o feed linha por linha, não vejo a linha dela."
                                  f"{_nessa_hora(t, linhas, '')}")


def _duelo_relido(r: Round) -> tuple | None:
    """(a 1ª linha do feed relido com um dos nossos, o 1º duelo que ela dá) do round em que ele não é o do programa; None se é, ou se
    a releitura não diz (``releitura.first_duel``)."""
    from .releitura import first_duel

    return first_duel(r.rk, _nossos()) if _relidas(r) else None


@conta("releitura_duelo")
def _releitura_duelo(v: Video):
    """O 1º duelo que não é a 1ª linha do feed relido com um dos nossos (``_duelo_relido``)."""
    for r in v.rounds():
        achado = _duelo_relido(r)
        if achado is not None:
            x, relido = achado
            duelo = r.rk.opening
            yield v.alerta("releitura_duelo", r, leu=f"{duelo[1]} {duelo[0]}", em=v.lance(x.t),
                           motivo=f"1º duelo: o programa deu {_do_duelo(duelo)}; relendo o feed linha por linha, a 1ª linha com "
                                  f"um dos nossos é {_linha(x)}, {_do_duelo(relido)}.")


@conta("releitura_tk")
def _releitura_tk(v: Video):
    """O round que abre com fogo amigo ou suicídio deles no feed relido, e o programa não viu (``tk_deles_na_abertura`` é o que ele
    viu). O suicídio (a linha sem ninguém no lugar de quem matou) tem de estar em mais de uma tela."""
    from .releitura import NONE, YOU

    fora = {*_nossos(), YOU}
    for r in v.rounds():
        linhas = _relidas(r)
        if linhas is None or r.rk.not_read or r.rk.start_cut or r.rk.start_missing or r.rk.their_teamkill is not None:
            continue
        x = next((x for x in linhas if not x.seen or x.sure or x.dead and x.killer == NONE and x.seen > 1), None)
        if x is None or not x.seen or x.killer == x.victim or any({y.killer, y.victim} & fora for y in linhas[:linhas.index(x) + 1] if y is x or y.seen > 1):
            continue
        yield v.alerta("releitura_tk", r, em=v.lance(x.t),
                       motivo=f"Relendo o feed linha por linha, a 1ª linha do round é {'fogo amigo' if x.killer else 'suicídio'} deles: "
                              f"{_linha(x)}. O programa não viu. O 1º duelo é o da 1ª linha com um dos nossos.")


@conta("releitura_corrigiu")
def _releitura_corrigiu(v: Video):
    """O que a releitura consertou sozinha (``releitura.correct``), só para o analista saber: um por round, com o que mudou e a linha
    que provou. O que ele mesmo deu depois (as kills ou o 1º duelo da lista) não entra."""
    for r in v.rounds():
        dadas = {"kill"} if any(n.startswith(NOTA_KILLS_DADAS) for n in r.ev.notes) else set()
        dadas |= {"duelo"} if r.rk is not None and r.rk.fixed_opening is not None else set()
        feitos = [x for x in (r.rk.reread_fixes if r.rk is not None else ()) if x.kind not in dadas]
        if not feitos:
            continue
        mudou = _e(f"as kills do {x.who} de {x.was} para {int(x.was) + 1}" if x.kind == "kill" else
                   f"o 1º duelo de {x.was or 'nenhum'} para {' '.join(reversed(r.rk.opening))}" for x in feitos)
        linha = feitos[0].row                  # (uma kill que falta, no máximo, e o 1º duelo é o dela ou o do round sem ela)
        provas = [x.row for x in feitos if x.row is not linha]
        yield v.alerta("releitura_corrigiu", r, jogador=feitos[0].who, em=v.lance(linha.t),
                       motivo=f"Olhei o kill feed de novo e corrigi {mudou}. O que prova: "
                              f"{_e(f'{_linha(x)}, em {x.seen} telas' for x in [linha, *provas])}.")


@conta("releitura_nao_feita")
def _releitura_nao_feita(v: Video):
    """O feed que devia ter sido relido e não foi (``RoundKills.reread_why``): sem isto, o silêncio das regras de cima pareceria que as
    duas leituras concordam. Um alerta da live inteira, ou um por mapa com os rounds que ficaram de fora."""
    lidos = [r for r in v.rounds() if r.no_video and r.rk is not None and not r.rk.not_read]
    fora = [r for r in lidos if r.rk.reread is None and r.rk.reread_why]
    if fora and len(fora) == len(lidos):
        porque = "a releitura parou no meio" if fora[0].rk.reread_why.startswith("erro") else fora[0].rk.reread_why     # (o erro está no log)
        yield v.alerta("releitura_nao_feita", em=v.mapa(v.maps[0]),
                       motivo=f"Não consegui reler o kill feed desta live linha por linha ({porque}): kills, mortes e 1º duelo dela "
                              "ficaram sem essa segunda conferência.")
        return
    for match in v.maps:
        dele = [r for r in fora if r.match is match]
        if dele:
            filhos = [v.filho(r) for r in dele]
            yield v.alerta("releitura_nao_feita", match=match, filhos=filhos, em=Ponto(filhos[0][1], filhos[0][2]),
                           motivo=f"Não consegui reler o kill feed linha por linha {_nos_rounds(r.n for r in dele)}: kills, mortes e "
                                  "1º duelo ficaram sem essa segunda conferência.")


# --------------------------------------------------------------------------
# Objetivo, personagem e bomb
# --------------------------------------------------------------------------

@conta("objetivo_contra_o_icone")
def _objetivo_contra_o_icone(v: Video):
    """O Objetivo lido e o ícone do round no placar dizem coisas diferentes (``cause.our_objective`` com o que vale para
    decidir, ``cause.for_decision``): o ícone diz que não houve nada nosso e há um nome no Objetivo; ou diz plant ou
    desativação nossa e o Objetivo saiu sem nada. No round refeito o ícone é o do round original: fica de fora."""
    from . import cause
    from .momentos import PLANT
    from .objective import DEFUSE

    for r in v.rounds():
        rk = r.rk
        if rk is None or rk.objective is None or rk.redone is not None:
            continue
        causa, lado = cause.for_decision(r.ev)
        nosso = cause.our_objective(r.ev.result, causa, lado)
        autor = rk.objective[0] if rk.objective else None
        if nosso == cause.NOTHING_OURS and autor and autor != "?":
            desativou = rk.objective[1] == DEFUSE
            plant = next((m for m in r.lances if m.kind == PLANT and m.who == autor), None)
            lido = f"{'Desativação' if desativou else 'Plant'} do {autor} lid{'a' if desativou else 'o'}"
            if plant is not None and not desativou and plant.clock != "?":
                lido += f" em {plant.clock}"
            fim = {cause.KILLS: "ele acabou por eliminação, sem plant", cause.TIME: "ele acabou por tempo, sem plant"}.get(
                causa, "o plant foi deles e nós perdemos o round")
            yield v.alerta("objetivo_contra_o_icone", r, jogador=autor, em=v.plant(r), leu=f"{autor} ({rk.objective[1]})",
                           motivo=f"{lido}, mas o ícone do round diz que {fim}.")
        elif nosso in (cause.OUR_PLANT, cause.OUR_DEFUSE) and rk.objective == ():
            plant = nosso == cause.OUR_PLANT
            yield v.alerta("objetivo_contra_o_icone", r, em=v.plant(r), leu="nada nosso",
                           motivo=f"O ícone do round diz que houve {'plant nosso' if plant else 'desativação nossa'}, mas "
                                  f"{'nenhum plant nosso foi lido' if plant else 'nenhuma desativação nossa foi lida'}.")


@conta("objetivo_contra_os_lances")
def _objetivo_contra_os_lances(v: Video):
    """O Objetivo saiu sem ninguém, e os lances do round dizem que houve plant nosso (o plant sem autor), ou plant deles num
    round que nós ganhamos: depois do plant deles, só se ganha com a desativação. É o que o ``objetivo_contra_o_icone`` não vê
    quando o ícone do placar é fraco ou não foi lido (com ele firme, o alerta é o dele)."""
    from . import cause
    from .killfeed import NAMES
    from .momentos import DOUBT, PLANT, THEIRS

    for r in v.rounds():
        rk = r.rk
        if rk is None or not r.no_video or rk.objective != () or rk.redone is not None or rk.abandoned is not None:
            continue
        causa, lado = cause.for_decision(r.ev)
        plant = next((m for m in r.lances if m.kind == PLANT), None)
        if plant is None or cause.our_objective(r.ev.result, causa, lado) in (cause.OUR_PLANT, cause.OUR_DEFUSE):
            continue
        quando = "" if plant.clock == DOUBT else f" {_hora(plant)}"
        if plant.who == DOUBT:
            motivo = f"O programa viu um plant nosso{quando}, mas o Objetivo saiu sem ninguém."
        elif plant.who == THEIRS and r.ev.result == "W" and lado is None:
            motivo = (f"Um plant foi visto{quando} e nós ganhamos o round, mas o Objetivo saiu sem ninguém: ou o plant é nosso, "
                      "ou nós desativamos.")
        elif plant.who == THEIRS and r.ev.result == "W":
            motivo = (f"O plant deles foi visto{quando} e nós ganhamos o round, o que só dá com a desativação, mas o Objetivo "
                      "saiu sem ninguém.")
            vivos = [w for w in NAMES if w not in rk.died]
            if len(vivos) == 1:                 # (só avisa: quem desativou quem diz é ele)
                motivo += f" Dos nossos, só o {vivos[0]} estava vivo."
        else:
            continue
        yield v.alerta("objetivo_contra_os_lances", r, em=v.plant(r, plant.t), leu="nada nosso", motivo=motivo)


@conta("plant_cedo")
def _plant_cedo(v: Video):
    """O plant com o relógio acima de 2:35 (menos de 25 s de ação)."""
    from .momentos import PLANT
    from .relogio import ACTION_S

    for r in v.rounds():
        for m in r.lances:
            lido = _segundos(m.clock) if m.kind == PLANT else None
            if lido is None or lido <= PLANT_CEDO_S:
                continue
            yield v.alerta("plant_cedo", r, em=v.plant(r, m.t), leu=m.clock,
                           motivo=f"{_lance(m)} aos {m.clock} de relógio ({_s(max(0.0, ACTION_S - lido))} de round): "
                                  f"pode ser falso.")


@conta("autor_morto_antes")
def _autor_morto_antes(v: Video):
    """Quem plantou morreu mais de ``AUTOR_MORTO_S`` antes da hora do plant; quem desativou, mais do que isso antes do
    fim do round (a desativação é o fim dele). As duas horas são as do vídeo."""
    from .momentos import DEATH, PLANT
    from .objective import DEFUSE

    for r in v.rounds():
        rk = r.rk
        if rk is None or not rk.objective or not rk.objective[0]:
            continue
        autor, desativou = rk.objective[0], rk.objective[1] == DEFUSE
        lances = r.lances
        morte = next((m for m in lances if m.kind == DEATH and m.who == autor and m.t is not None), None)
        plant = None if desativou else next((m for m in lances if m.kind == PLANT and m.t is not None), None)
        if desativou:
            fim = rk.redone if rk.redone is not None else None if r.ev.placeholder or r.ev.before_recording else r.ev.t_start
        else:
            fim = plant.t if plant is not None else None
        if morte is None or fim is None or fim - morte.t <= AUTOR_MORTO_S:
            continue
        antes = _s(fim - morte.t)
        if desativou:
            motivo = f"Desativação do {autor} no fim do round, e o {autor} morreu {_hora(morte)} ({antes} antes do fim)."
        else:
            motivo = f"Plant do {autor} {_hora(plant)}, e o {autor} morreu {_hora(morte)} ({antes} antes)."
        yield v.alerta("autor_morto_antes", r, jogador=autor, em=v.plant(r, None if desativou else plant.t),
                       leu=f"{autor} ({rk.objective[1]})", motivo=motivo)


@conta("plant_sem_hora")
def _plant_sem_hora(v: Video):
    """O plant com o relógio "?". Sem ele, a kill de depois do plant sai com a hora que o relógio marcaria, e não com o tempo
    desde o plant. Na leitura sem relógio nenhum (``tem_relogio``) é só para saber."""
    from .momentos import DOUBT, PLANT

    nivel = None if tem_relogio(v) else SABER
    for r in v.rounds():
        for m in r.lances:
            if m.kind == PLANT and m.clock == DOUBT:
                yield v.alerta("plant_sem_hora", r, leu=DOUBT, motivo=f"{_lance(m)} sem a hora lida.", nivel=nivel)


@conta("plant_longe_do_fim")
def _plant_longe_do_fim(v: Video):
    """O plant mais de ``PLANT_ATE_O_FIM_S`` antes do banner do fim do round: a bomba explode em 45 s, então a hora do plant
    (ou o próprio plant) está errada. Vale mesmo sem relógio lido: o link do plant sai da hora do vídeo. No treino (30/12), os
    plants certos vão até 45,5 s, e os 4 mais longe que isso estavam 177 s ou mais antes do fim."""
    from .momentos import PLANT

    for r in v.rounds():
        if r.ev.placeholder or not r.no_video:
            continue
        for m in r.lances:
            if m.kind == PLANT and m.t is not None and r.ev.t_start - m.t > PLANT_ATE_O_FIM_S:
                yield v.alerta("plant_longe_do_fim", r, leu=m.clock, em=v.plant(r, m.t),
                               motivo=f"{_lance(m)} {_no_video(m.t)}, {r.ev.t_start - m.t:.0f} s antes do fim do round, e a bomba "
                                      f"explode em 45 s: a hora do plant está errada, ou não foi um plant.")


@conta("wl_contra_as_mortes")
def _wl_contra_as_mortes(v: Video):
    """O resultado do round que as mortes e o plant lidos não deixam acontecer (as kills de vitória que faltam e as que sobram
    já têm a regra delas, ``kills_faltam`` e ``kills_sobram``):

    - derrota na defesa sem plant deles e com um dos nossos vivo: na defesa só se perde eliminado ou com a bomba deles;
    - derrota com os 5 deles mortos, algum nosso vivo e nenhum plant deles;
    - vitória com os 5 nossos mortos, algum deles vivo e nenhum plant nosso.

    Com os dois times eliminados não se sabe quem ficou por último. Fora o round refeito, o abandonado, o de kills "?" e o
    de resultado fixado pelo analista. No treino (30/12), nenhum dos 2.479 rounds com as kills lidas acende."""
    from .momentos import PLANT, THEIRS
    from .banner import LOSS, WIN

    for r in v.rounds():
        ev, rk = r.ev, r.rk
        if (ev.placeholder or not r.no_video or rk is None or rk.not_read or rk.redone is not None or rk.abandoned is not None
                or getattr(ev, "fixed_from", None) or ev.result not in (WIN, LOSS)):
            continue
        plants = {m.who == THEIRS for m in r.lances if m.kind == PLANT}
        nossos, deles = len(rk.died), sum(rk.kills.values()) + len(rk.theirs)
        vivo = nossos < TIME
        if ev.result == LOSS and True not in plants and vivo and (ev.side == "DEF" or deles >= TIME):
            por_que = ("com os 5 deles mortos" if deles >= TIME else f"na defesa, com {nossos} dos 5 nossos mortos") + " e sem plant deles"
        elif ev.result == WIN and False not in plants and not vivo and deles < TIME:
            por_que = f"com os 5 nossos mortos, {deles} deles e sem plant nosso"
        else:
            continue
        yield v.alerta("wl_contra_as_mortes", r, leu=ev.result, em=v.fim(r),
                       motivo=f'"{ev.result}" {por_que}: o resultado está errado, ou falta uma morte ou um plant.')


@conta("personagem_contra_o_cartao")
def _personagem_contra_o_cartao(v: Video):
    """O cartão da escolha de operador, com o nome por escrito, dizia um personagem, e o round saiu com outro, o que o ícone da
    barra de cima mostrou (``RoundEvent.picks_over``). Quase sempre é o ícone que o programa leu errado; às vezes ele trocou
    depois do cartão."""
    from .personagens import sigla

    for r in v.rounds():
        picks = getattr(r.ev, "picks", None) or {}
        for who, (cartao, barra) in (getattr(r.ev, "picks_over", None) or {}).items():
            if picks.get(who) == barra:              # (o corrigido à mão para esta live não é mais dúvida)
                yield v.alerta("personagem_contra_o_cartao", r, jogador=who, leu=sigla(barra),
                               motivo=f'{who} com "{sigla(barra)}" pelo ícone da barra de cima, e o cartão da escolha dele dizia '
                                      f'"{sigla(cartao)}".')


@conta("personagem_banido")
def _personagem_banido(v: Video):
    """O personagem lido de um jogador está nos bans que valem para ele no round: os do adversário no tempo do round
    (quem defende bane atacantes: os bans deles são do papel que nós jogamos), os 2 primeiros desde o 1º round do tempo
    e o 3º do 4º round dele em diante (``bans``: o ban do round 4 ou do 10). O ``personagens`` não olha os bans."""
    from . import bans, personagens
    from .bombsite import HALF

    for match in v.maps:
        lidos = getattr(match, "bans", None)
        if lidos is None:
            continue
        for r in v.rounds(match):
            n, picks = r.ev.round_no, getattr(r.ev, "picks", None) or {}
            if not picks or n is None or not 1 <= n <= 2 * HALF:
                continue
            tempo = 1 if n <= HALF else 2
            deles = list(lidos.half(tempo)[1])
            valem = deles if (n - 1) % HALF + 1 >= TERCEIRO_BAN else deles[:2]
            grupo = ""
            if lidos.we_defended_first is not None:
                # (no tempo em que defendemos, os bans deles são de defensores)
                rotulos = dict(bans.SHEET_GROUPS)
                grupo = rotulos["deles_def" if lidos.we_defended_first == (tempo == 1) else "deles_atk"]
            for who, lido in picks.items():
                ban = "SEN" if lido == personagens.SENS else str(lido).upper()
                if ban in ("", bans.UNKNOWN, bans.NO_BAN) or ban not in valem:
                    continue
                sigla = personagens.sigla(lido if lido == personagens.SENS else ban)
                onde = f" ({grupo} {valem.index(ban) + 1})" if grupo else ""
                yield v.alerta("personagem_banido", r, jogador=who, leu=sigla,
                               motivo=f'{who} com "{sigla}" no round {r.n}, e "{sigla}" está nos bans do mapa{onde}: '
                                      f"um dos dois está errado.")


@conta("cadeado_das_bombs")
def _cadeado_das_bombs(v: Video):
    """O round que a defesa ganhou com uma bomb, e a mesma bomb lida de novo 1 ou 2 rounds depois, do mesmo lado e na
    mesma metade do mapa (``bombsite.HALF``, ``LOCK_ROUNDS``): com o cadeado ligado ela estaria trancada. Só avisa:
    nunca troca, apaga nem sugere bomb (há casos reais com as duas certas, e o cadeado nem sempre está ligado). Um
    alerta no round de depois, com o link dos dois."""
    from .bombsite import DOUBT, HALF, LOCK_ROUNDS, SIDE_LISTS

    for match in v.maps:
        lidos = {r.ev.round_no: r for r in v.rounds(match) if r.ev.round_no is not None and r.ev.bomb not in ("", DOUBT)}
        for n, r in sorted(lidos.items()):
            lado = r.ev.side
            if lado not in SIDE_LISTS:
                continue
            antes = [a for k in range(n - LOCK_ROUNDS, n) if (a := lidos.get(k)) is not None
                     and (k - 1) // HALF == (n - 1) // HALF and a.ev.bomb == r.ev.bomb and a.ev.side == lado
                     and a.ev.result == SIDE_LISTS[lado][1]]
            if not antes:
                continue
            bomb = _MAPA_DA_BOMB.sub("", r.ev.bomb)
            yield v.alerta(
                "cadeado_das_bombs", r, leu=bomb, filhos=[v.filho(x) for x in (*antes, r)],
                motivo=f"Rounds {_lista(str(x.n) for x in (*antes, r))} com {bomb}, e a defesa ganhou "
                       f"{_lista(f'o {a.n}' for a in antes)}: o cadeado não deixaria repetir. Nada foi trocado.")


@conta("ban_operador_desconhecido")
def _ban_operador_desconhecido(v: Video):
    """(0.17.74) O ban que pode ser de um operador que o programa não conhece (``bans.MapBans.strange``): sem este aviso, o operador
    novo sai com o nome do mais parecido."""
    from .bans import NO_BAN, SHEET_TITLES

    for m in v.maps:
        if m.bans is None:
            continue
        vagas = [(titulo, sigla) for titulo, sigla, novo in zip(SHEET_TITLES, m.bans.sheet_values(), m.bans.sheet_strange()) if novo]
        if vagas:
            lidos = _e([f"{titulo} saiu {'sem ban' if sigla == NO_BAN else sigla}" for titulo, sigla in vagas])
            yield v.alerta("ban_operador_desconhecido", match=m, leu=", ".join(sigla for _, sigla in vagas),
                           motivo=f"Ban que pode ser de operador novo ou pouco visto: {lidos}, mas o ícone não casou bem, e a tela "
                                  "com o nome grande não confirmou. Veja na imagem quem foi banido.")


@conta("ban_revelacao_discorda")
def _ban_revelacao_discorda(v: Video):
    """O ban em que a tela de revelação (o nome grande) dá um operador e os ícones da barra dão outro: vale o da revelação, e o
    que muda isso é a sala recriada com outro ban. Um alerta por mapa. Medida em 29/12: 3 mapas de 125, 2 com o ban errado."""
    for m in v.maps:
        notas = [_REVELACAO.fullmatch(n) for n in (m.bans.notes if m.bans is not None else ())]
        vagas = [f"{n['vaga']}: {n['revelacao']} na tela de revelação e {n['icones']} nos ícones" for n in notas if n]
        if vagas:
            yield v.alerta("ban_revelacao_discorda", match=m, leu=", ".join(n["revelacao"] for n in notas if n),
                           motivo=f"Ban lido de dois jeitos ({'; '.join(vagas)}): vale o da revelação, a não ser que a sala tenha "
                                  "sido recriada com outros bans.")
