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

from .conferencia import SABER, Ponto, Round, Video, conta

KILL_DEPOIS_S = 2.0             # kill_depois_de_morto: a kill mais do que isto depois da morte de quem matou
ANTES_DO_ROUND_S = 5.0          # relogio_impossivel: o lance mais do que isto antes do começo do round
SIGLA_MAIORIA = 80              # nick_de_outro_time: a sigla do mapa tem esta parte (%) dos lances com sigla, ou mais
NOMES_DO_TIME = 5               # nomes_demais: mais raízes de nome de adversário do que isto num mapa
MESMO_SEGUNDO_S = 1.0           # duelo_fora_da_ordem: os dois primeiros lances a menos disto: só para saber
PLANT_CEDO_S = 155              # plant_cedo: o plant com o relógio acima de 2:35
AUTOR_MORTO_S = 8.0             # autor_morto_antes: a morte de quem plantou mais do que isto antes do plant
TERCEIRO_BAN = 4                # personagem_banido: o 3º ban de cada tempo é feito no 4º round dele (o 4 e o 10)
MORTE_DELES = "morte"           # em ``RoundKills.theirs``: a linha de fogo amigo ou suicídio deles (a outra é "saiu")

_RELOGIO = re.compile(r"(\d+):(\d\d)")
_DEPOIS_DO_PLANT = "plant +"    # o relógio do lance de depois do plant (``momentos.after_plant``)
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


def _duelos(r: Round) -> list:
    """As kills e as mortes do round com a hora do vídeo, na ordem dela, sem a de quem saiu da partida (não é duelo)."""
    from .momentos import DEATH, KILL

    sairam = _saidas(r.rk)
    return sorted((m for m in r.lances if m.kind in (KILL, DEATH) and m.t is not None
                   and not (m.kind == DEATH and m.who in sairam)), key=lambda m: m.t)


# --------------------------------------------------------------------------
# Kills
# --------------------------------------------------------------------------

@conta("kill_depois_de_morto")
def _kill_depois_de_morto(v: Video):
    """O jogador com morte e kill no round, as duas com a hora do vídeo, e a kill mais de ``KILL_DEPOIS_S`` depois da
    morte. Um alerta por jogador, com a kill mais tardia."""
    from .momentos import DEATH, KILL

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
            yield v.alerta(
                "kill_depois_de_morto", r, jogador=morte.who, em=v.lance(morte.t),
                leu=f"morte {_curta(morte)}, kill {_curta(kill)}",
                motivo=f"{morte.who} morreu {_hora(morte)} e tem uma kill {_hora(kill)} ({_s(kill.t - morte.t)} depois): "
                       f"a morte pode ser falsa ou a kill é de outro." + _mais(len(depois) - 1, "kill", "kills", morte.who))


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
    cada tela é o da linha do evento (``killfeed._event_sides``, só com as linhas dele). Fora o fogo amigo nosso."""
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
            e, iguais = deles[0]
            yield v.alerta(
                "linha_do_mesmo_time", r, jogador=who, em=v.lance(e.t), leu=_n(iguais, "tela", "telas"),
                motivo=f"Kill do {who} em {format_time(e.t)} do vídeo: {'numa tela' if iguais == 1 else f'em {iguais} telas'} "
                       f"os dois nomes da linha têm a cor do mesmo time (pode ser adversário matando adversário)."
                       + _mais(len(deles) - 1, "kill", "kills", who))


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
    ou, na grade, de uma tela só. Fora quem saiu da partida e a morte que só o fim do round deu (``RoundKills.wiped``)."""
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
            if not linhas and m.who in pelos_icones:
                como = "só pelos ícones da barra"
            elif linhas and grade and max(e.tiles for e in linhas) <= 1:
                como = "lida numa tela só"
            else:
                continue
            yield v.alerta("morte_so_pelos_icones", r, jogador=m.who, em=_ponto(v, r, m.t), leu=como,
                           motivo=f"Morte do {m.who} {_hora(m)} sem adversário lido ({como}): pode não ser kill.")


def _marca_fraca(e, grade: bool) -> str | None:
    """A marca de kill fraca do evento do feed, uma só por kill (a mais específica primeiro): a emendada também é
    completada (``filled``), e a completada e a que valeu pela linha também são de uma tela só."""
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
       "kill_fraca_renascida")
def _kill_fraca(v: Video):
    """A kill que valeu com uma das marcas de prova fraca do ``killfeed.FeedEvent``: completada (``filled``), emendada
    (``spliced``), de uma tela só (``solo``, ou, na grade, 1 tela sem ``clear``), pela linha (``by_line``) e renascida
    (``reborn`` ou ``copies``). Cada kill acende uma regra só (``_marca_fraca``), e cada regra dá um alerta por jogador.
    A ``solo`` de 2 telas ou mais é a kill que nenhuma tela leu sozinha e as telas juntas deram: a frase diz isso.

    A renascida que voltou a contar perde as marcas (``killfeed._count_copies`` grava ``reborn=False, copies=0``): com
    os campos que existem, a regra só vê a kill com cópias que não foram contadas."""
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
            yield v.alerta(f"kill_fraca_{marca}", r, jogador=who, em=v.lance(e.t), leu=_n(e.tiles, "tela", "telas"),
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
    menos de ``MESMO_SEGUNDO_S``, a frase diz "no mesmo segundo" e o nível cai para "só para saber"."""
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
        primeiro = lances[0]
        if (OPENING_NAMES.get(primeiro.who, primeiro.who), OPK if primeiro.kind == KILL else OPD) == tuple(duelo):
            continue
        juntos = len(lances) > 1 and lances[1].t - primeiro.t < MESMO_SEGUNDO_S
        o_lance = f"a {'kill' if primeiro.kind == KILL else 'morte'} do {primeiro.who} {_hora(primeiro)}"
        yield v.alerta(
            "duelo_fora_da_ordem", r, em=v.lance(primeiro.t), nivel=SABER if juntos else None,
            leu=f"{duelo[1]} {duelo[0]}",
            motivo=f"1º duelo: {duelo[1]} do {duelo[0]}, mas o 1º lance da lista é {o_lance}"
                   + (", no mesmo segundo que o lance seguinte." if juntos else "."))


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
        ficou = f"O 1º duelo saiu {duelo[1]} {duelo[0]}." if duelo else "O 1º duelo ficou vazio."
        for who, t in sairam.items():
            if t >= primeiro.t:
                continue
            saida = next((m for m in r.lances if m.kind == DEATH and m.who == who), None)
            yield v.alerta(
                "duelo_saiu_antes", r, jogador=who, em=v.lance(t), leu=f"{duelo[1]} {duelo[0]}" if duelo else "",
                motivo=f"{who} saiu da partida {_no_video(t) if saida is None else _hora(saida)}, antes da 1ª "
                       f"{'kill' if primeiro.kind == KILL else 'morte'} ({primeiro.who} {_curta(primeiro)}). {ficou}")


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
    """O plant com o relógio "?"."""
    from .momentos import DOUBT, PLANT

    for r in v.rounds():
        for m in r.lances:
            if m.kind == PLANT and m.clock == DOUBT:
                yield v.alerta("plant_sem_hora", r, leu=DOUBT, motivo=f"{_lance(m)} sem a hora lida.")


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
