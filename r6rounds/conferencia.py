"""A conferência do que a análise leu: os alertas da aba "Alertas" (0.17.62).

Pedido do analista (28/12): a conferência que era feita à mão, com o zip, passa a ser do próprio programa. Na dúvida,
o programa põe "?" e mostra na aba o que leu, por que duvida e o link do vídeo no segundo.

- É a última coisa da análise, depois de ``killfeed.cap_kills`` e dos consertos por link, e **só marca**: não muda
  kills, mortes, W/L, bomb, 1º duelo, objetivo, personagens nem as notas de nenhum round. ``conferir`` só lê.
- Cada regra tem um id fixo e uma linha na tabela ``REGRAS``: o nível com que ela nasce, as marcas que ela põe no envio
  quando o nível é "?" e se a medição pode fazê-la subir. Promover uma regra é trocar uma palavra na tabela.
- A conta de cada regra é uma função registrada com ``@conta(id)``. Regra da tabela sem conta registrada não acende.
  As contas dos grupos 1 a 3 ficam neste arquivo; as do grupo 4, em ``conferencia_contas`` (carregado no fim).
- A bomb nunca é deduzida: regra de bomb só avisa ou troca o valor por "?", nunca dá palpite nem a lista das que sobram.
- O texto do alerta é uma frase para o analista, com o que foi lido e por que há dúvida. Nunca vai para a coluna
  "Conferir kills" da planilha (uma frase com "faltam 2" viraria "?" no envio).

Este módulo não importa ``report``, ``oficial`` nem nada de janela: é o ``report`` que o chama.
"""

from __future__ import annotations

import contextlib
import json
import math
import os
import re
from dataclasses import asdict, dataclass, fields, replace
from numbers import Integral, Real
from pathlib import Path
from typing import NamedTuple

ARQUIVO = "alertas.json"                # na pasta do vídeo: a saída da conferência
SEM_GRAVAR = "alertas_nao_gravados.txt"  # ... e, com ele lá, o ``ARQUIVO`` é de antes: a última análise não conseguiu trocá-lo
VISTOS = "alertas_vistos.json"          # ... e as chaves do "Já vi" (só a janela escreve)
FORMATO = 1

# Os níveis, do mais forte para o mais fraco: vai como "?" para a planilha; o valor lido é mantido e ele confere; só
# para saber (fora do filtro da aba).
DUVIDA, CONFERIR, SABER = "?", "conferir", "saber"
NIVEIS = (DUVIDA, CONFERIR, SABER)
NOME_DO_NIVEL = {DUVIDA: '"?"', CONFERIR: "conferir", SABER: "só para saber"}

# As marcas: o que o envio para a oficial troca por "?" no round (``oficial.RoundOut.unsure``)
RESULT, BOMB, KILLS, OBJ = "result", "bomb", "kills", "obj"
PICK = "pick:"                          # ... e o personagem de um jogador: "pick:Atom" (``pick``)

NAO_LIDO = "?"
PISO_S = 1.0                            # nenhum link abre o vídeo antes disso (nunca "t=0s")
LANCE_ANTES_S = 5.0                     # o link do lance abre um pouco antes dele (``momentos.LINK_BEFORE_S``)
FIM_ANTES_S = 3.0                       # ... o do fim do round, um pouco antes do banner
PLANT_ANTES_S = 10.0                    # ... o do plant, como nas planilhas das bolas laranjas
DESATIVACAO_ANTES_S = 25.0              # ... e o da desativação, tanto tempo antes do fim do round


def pick(jogador: str) -> str:
    """A marca do personagem de um jogador: "pick:Atom"."""
    return f"{PICK}{jogador}"


@dataclass(frozen=True)
class Alerta:
    """Uma dúvida do programa, como a aba "Alertas" a mostra."""

    regra: str                           # o id da regra (``REGRAS``)
    nivel: str                           # DUVIDA, CONFERIR ou SABER
    mapa: int = 0                        # o número do mapa no vídeo (``MatchMap.number``); 0 = o vídeo inteiro
    mapa_nome: str = ""
    round: int = 0                       # a posição do round no mapa (1 = o primeiro); 0 = o mapa ou o vídeo
    celula: str = ""                     # o rótulo que ele lê: "Kills", "Bomb", "W/L", "1º duelo", "Objetivo"...
    campos: tuple = ()                   # as marcas (RESULT, BOMB, KILLS, OBJ, "pick:<jogador>") que valem com DUVIDA
    jogador: str = ""
    leu: str = ""                        # o que o programa leu, em texto
    motivo: str = ""                     # a frase para ele: o que foi lido e por que há dúvida
    t: float | None = None               # a hora do vídeo (s) do que o alerta mostra; None = não se sabe
    link: str = ""                       # o vídeo nesse ponto; "" no vídeo de arquivo
    filhos: tuple = ()                   # nos agrupados por mapa: (round, t, link) de cada round


class Regra(NamedTuple):
    """Uma linha de ``REGRAS``."""

    nivel: str                           # o nível com que a regra nasce
    campos: tuple                        # as marcas que ela põe no envio com o nível DUVIDA; ``PICK`` = a do jogador do alerta
    pode_subir: bool                     # a medição pode promovê-la a DUVIDA (com a palavra do analista)


# --------------------------------------------------------------------------
# A tabela das regras
# --------------------------------------------------------------------------
# Uma linha por regra: (id, nível de nascença, marcas, pode subir, célula). É o único lugar que diz o nível de uma regra:
# promover é trocar a palavra do nível aqui. A ordem é a do desenho, e desempata os alertas do mesmo round.
#
# Travas que não dependem de medição (o teste cobra): regra com a marca RESULT, regra de 1º duelo e as duas do cadeado
# nunca sobem; regra nova nasce CONFERIR ou SABER, e só "bomb_de_outro_mapa" nasce DUVIDA.

# Grupo 1: explicam o "?" que o programa já punha. As marcas delas são as que o envio já monta: nenhuma célula muda.
_GRUPO_1 = (
    ("wl_nao_lido", DUVIDA, (RESULT,), False, "W/L"),
    ("bomb_nao_vista", DUVIDA, (BOMB,), False, "Bomb"),
    ("kills_nao_lidas", DUVIDA, (KILLS,), False, "Kills"),
    ("kills_faltam", DUVIDA, (KILLS,), False, "Kills"),
    ("kills_sobram", DUVIDA, (KILLS,), False, "Kills"),
    ("kills_cortadas", DUVIDA, (KILLS,), False, "Kills"),
    ("objetivo_sem_autor", DUVIDA, (OBJ,), False, "Objetivo"),
    ("personagem_nao_lido", DUVIDA, (PICK,), False, "Personagem"),
    ("ban_nao_lido", DUVIDA, (), False, "Bans"),                  # (o "?" do ban é da Homepage: sem marca no round)
    ("lance_sem_adversario", SABER, (), False, "Adversário"),     # (um por mapa)
    # (um por mapa; medida em 29/12: 9 rounds, 8 deles acertados à mão. Na leitura sem relógio nenhum cai para SABER)
    ("lance_sem_hora", CONFERIR, (), False, "Relógio"),
)
# Grupo 2: perda zero, "?" no dia um (a célula hoje fica em branco, calada).
_GRUPO_2 = (
    ("bomb_de_outro_mapa", DUVIDA, (BOMB,), False, "Bomb"),
)
# Grupo 3: o que o programa já calcula e se perdia. Nenhuma é candidata a subir.
_GRUPO_3 = (
    ("wl_a_conferir", CONFERIR, (), False, "W/L"),
    ("mapa_incompleto", CONFERIR, (), False, "Mapa"),
    ("tab_discorda", CONFERIR, (), False, "Kills"),
    ("comeco_nao_visto", CONFERIR, (), False, "Kills e 1º duelo"),
    ("trecho_sem_leitura", CONFERIR, (), False, "Kills"),
    ("tk_deles_na_abertura", CONFERIR, (), False, "1º duelo"),
    ("objetivo_replay_discorda", CONFERIR, (), False, "Objetivo"),
    ("aviso_do_video", CONFERIR, (), False, "Kills"),             # (do vídeo inteiro)
    ("ban_poucas_leituras", CONFERIR, (), False, "Bans"),
    ("lado_nao_lido", CONFERIR, (), False, "Lado"),               # (um por mapa; não há "?" de lado)
    ("mortes_pela_conta", SABER, (), False, "Morte"),
    ("round_refeito", SABER, (), False, "Round"),
    ("bomb_pelo_cadeado", SABER, (), False, "Bomb"),
)
# Grupo 4: contas novas (``conferencia_contas``). Nascem CONFERIR; as candidatas (pode subir) só sobem pela medição.
_GRUPO_4 = (
    # kills
    ("kill_depois_de_morto", CONFERIR, (KILLS,), True, "Kills"),
    ("mesmo_adversario_2x", CONFERIR, (KILLS,), True, "Kills"),
    ("seis_mortes_deles", CONFERIR, (KILLS,), True, "Kills"),
    ("linha_do_mesmo_time", CONFERIR, (KILLS,), True, "Kills"),
    ("relogio_impossivel", CONFERIR, (KILLS,), True, "Kills"),
    ("relogio_contra_o_video", CONFERIR, (), False, "Relógio"),
    ("link_no_round_de_antes", CONFERIR, (), False, "Link do round"),
    # (um por mapa; SABER: medida em 23 rounds sem nenhum erro de kill, e o nick errado do adversário não importa ao analista)
    ("nick_de_outro_time", SABER, (), False, "Adversário"),
    ("nomes_demais", CONFERIR, (), False, "Adversário"),          # (um por mapa)
    # (não existe "?" de morte: promovida, a dúvida de morte vira "?" nas kills do round)
    ("morte_so_pelos_icones", CONFERIR, (KILLS,), True, "Morte"),
    # uma por marca do ``killfeed.FeedEvent``; nascem SABER (não se sabe quanto acendem), cada uma medida à parte
    ("kill_fraca_completada", SABER, (KILLS,), True, "Kills"),    # ``filled``
    ("kill_fraca_emendada", SABER, (KILLS,), True, "Kills"),      # ``spliced``
    ("kill_fraca_uma_tela", SABER, (KILLS,), True, "Kills"),      # ``solo``, ou 1 tela sem ``clear``
    ("kill_fraca_pela_linha", SABER, (KILLS,), True, "Kills"),    # ``by_line``
    ("kill_fraca_renascida", SABER, (KILLS,), True, "Kills"),     # ``reborn`` / ``copies``
    # (CONFERIR: em 84 lives a regra só acendeu num round, o que a fez; não se sabe quanto ela erra)
    ("kill_fraca_fileira_vaga", CONFERIR, (KILLS,), True, "Kills"),    # ``vacant``
    # 1º duelo: nenhuma sobe (a célula fica como foi lida)
    ("duelo_nao_lido", CONFERIR, (), False, "1º duelo"),
    ("duelo_fora_da_ordem", CONFERIR, (), False, "1º duelo"),
    ("duelo_saiu_antes", CONFERIR, (), False, "1º duelo"),
    ("duelo_de_prova_fraca", CONFERIR, (), False, "1º duelo"),
    # o feed relido linha por linha (``releitura``) contra o que o programa decidiu
    ("releitura_kills", CONFERIR, (KILLS,), True, "Kills"),
    ("releitura_morte", CONFERIR, (KILLS,), True, "Morte"),
    ("releitura_duelo", CONFERIR, (), False, "1º duelo"),
    ("releitura_tk", CONFERIR, (), False, "1º duelo"),
    ("releitura_corrigiu", SABER, (), False, "Releitura"),        # (o que ``releitura.correct`` consertou sozinho)
    ("releitura_nao_feita", CONFERIR, (), False, "Kills"),        # (um da live inteira, ou um por mapa)
    # objetivo, personagem, bomb
    ("objetivo_contra_o_icone", CONFERIR, (OBJ,), True, "Objetivo"),
    ("objetivo_contra_os_lances", CONFERIR, (OBJ,), True, "Objetivo"),
    ("plant_cedo", CONFERIR, (), False, "Objetivo"),
    ("autor_morto_antes", CONFERIR, (OBJ,), True, "Objetivo"),
    ("plant_sem_hora", CONFERIR, (), False, "Objetivo"),          # (medida em 29/12: 4 rounds, os 4 acertados à mão)
    # (medida em 30/12, 77 lives de treino: só com relógio "?", 4 rounds, os 4 com a hora do plant errada)
    ("plant_longe_do_fim", CONFERIR, (), False, "Objetivo"),
    ("personagem_banido", CONFERIR, (PICK,), True, "Personagem"),
    # (medida em 30/12: 6 rounds em 3.058 de treino, 4 deles errados)
    ("personagem_contra_o_cartao", CONFERIR, (PICK,), True, "Personagem"),
    # W/L: nunca sobe (medida em 30/12: nenhum round certo aceso em 3.058 de treino; com o W/L trocado de propósito, 395 de 435)
    ("wl_contra_as_mortes", CONFERIR, (), False, "W/L"),
    ("cadeado_das_bombs", CONFERIR, (), False, "Bomb"),           # (nunca sobe: o cadeado não troca nem apaga)
    ("ban_revelacao_discorda", CONFERIR, (), False, "Bans"),      # (um por mapa)
    ("ban_operador_desconhecido", CONFERIR, (), False, "Bans"),   # (um por mapa, e nunca muda o ban)
)
_GRUPOS = (_GRUPO_1, _GRUPO_2, _GRUPO_3, _GRUPO_4)

REGRAS: dict[str, Regra] = {regra: Regra(nivel, campos, sobe)
                            for grupo in _GRUPOS for regra, nivel, campos, sobe, _ in grupo}
CELULAS: dict[str, str] = {regra: celula for grupo in _GRUPOS for regra, *_, celula in grupo}
GRUPOS: dict[str, int] = {linha[0]: n for n, grupo in enumerate(_GRUPOS, start=1) for linha in grupo}
ORDEM: dict[str, int] = {regra: i for i, regra in enumerate(REGRAS)}


def do_grupo(*grupos: int) -> tuple[str, ...]:
    """Os ids das regras desses grupos do desenho (1 a 4), na ordem da tabela."""
    return tuple(regra for regra in REGRAS if GRUPOS[regra] in grupos)


def que_marcam() -> tuple[str, ...]:
    """Os ids das regras que põem "?" no envio (nível "?" com marca), na ordem da tabela: para quem só quer as marcas
    (``marcas``) não fazer a conta das outras."""
    return tuple(regra for regra, r in REGRAS.items() if r.nivel == DUVIDA and r.campos)


# --------------------------------------------------------------------------
# O registro das contas
# --------------------------------------------------------------------------

_CONTAS: dict[str, object] = {}         # id da regra -> a função que faz a conta dela


def conta(*regras: str):
    """Registra a conta de uma regra (ou de várias que saem da mesma passada, como as ``kill_fraca_*``):

        @conta("wl_nao_lido")
        def _wl_nao_lido(v: Video):
            for r in v.rounds():
                if r.ev.result == NAO_LIDO:
                    yield v.alerta("wl_nao_lido", r, leu="?", motivo="...", em=v.fim(r))

    A função recebe o ``Video`` e devolve (ou gera) os ``Alerta`` das regras dela, feitos com ``Video.alerta``. Só lê:
    não muda nada dos mapas. Id fora de ``REGRAS`` ou com conta já registrada é erro na hora de importar."""
    if not regras:
        raise ValueError("conta sem regra")

    def registrar(funcao):
        for regra in regras:
            if regra not in REGRAS:
                raise KeyError(f"regra fora da tabela REGRAS: {regra}")
            if regra in _CONTAS:
                raise ValueError(f"a regra {regra} já tem conta ({_CONTAS[regra].__name__})")
        for regra in regras:
            _CONTAS[regra] = funcao
        return funcao

    return registrar


def registradas() -> tuple[str, ...]:
    """Os ids das regras que já têm conta, na ordem da tabela."""
    return tuple(regra for regra in REGRAS if regra in _CONTAS)


# --------------------------------------------------------------------------
# Links
# --------------------------------------------------------------------------

class Ponto(NamedTuple):
    """Um ponto do vídeo para o alerta mostrar: a hora do que aconteceu e o link, que abre um pouco antes."""

    t: float | None = None
    link: str = ""


def link(source, segundos: float | None) -> str:
    """O link do vídeo nesse segundo, nunca antes de ``PISO_S``; "" no vídeo de arquivo (sem id do YouTube) e sem a hora."""
    if segundos is None or source is None or not getattr(source, "video_id", None):
        return ""
    return source.link_at(max(PISO_S, segundos)) or ""


class Round(NamedTuple):
    """Um round de um mapa do vídeo, como as contas o recebem."""

    match: object                        # ``rounds.MatchMap``
    n: int                               # a posição do round no mapa (1 = o primeiro): é o ``Alerta.round``
    ev: object                           # ``rounds.RoundEvent``

    @property
    def rk(self):
        """As kills do round (``killfeed.RoundKills``); None se o kill feed não foi lido."""
        return getattr(self.ev, "kills", None)

    @property
    def no_video(self) -> bool:
        """O round está no vídeo (não foi jogado antes de a gravação começar)."""
        return not self.ev.before_recording

    @property
    def lances(self) -> list:
        """Os ``momentos.Moment`` do round como a planilha os mostra (``momentos.round_fields``): um por kill, um por morte
        e o plant, com a hora do vídeo (``t``), o relógio (``clock``) e o adversário (``opponent``). No round de kills "?",
        o primeiro é o aviso (``kind == momentos.UNREAD``). [] sem o kill feed lido."""
        from .momentos import round_fields

        return round_fields(self.ev)


class Video:
    """O que as contas recebem: os mapas e o vídeo, com o que várias regras usam (os rounds, os pontos do vídeo com o
    link e o molde do alerta). Feito uma vez por ``conferir``; nada aqui muda os mapas."""

    def __init__(self, maps, source=None, kills_note: str | None = None):
        self.maps = list(maps)
        self.source = source
        # o aviso do vídeo inteiro que a análise deu (``analyze.ScanStats.kills_note``); None fora dela (a planilha, a refação)
        self.kills_note = kills_note
        self._inicios: dict | None = None

    # --- os rounds ---------------------------------------------------------------------------------

    def rounds(self, match=None) -> list[Round]:
        """Os rounds que contam, na ordem do vídeo (os de um mapa só, com ``match``). Vêm todos, também o de banner não
        achado (``ev.placeholder``) e o de antes da gravação (``Round.no_video`` falso): cada conta diz o que pula."""
        return [Round(m, n, ev) for m in (self.maps if match is None else [match])
                for n, ev in enumerate(m.rounds, start=1)]

    def nome(self, match) -> str:
        """O nome do mapa no alerta: o do jogo, ou "Mapa 2" sem nome lido."""
        return match.name or f"Mapa {match.number}"

    def inicio_s(self, match, n: int) -> float | None:
        """O segundo do vídeo em que o round começa (``inicio_round``); None no round de antes da gravação."""
        if self._inicios is None:
            from .inicio_round import _all_starts

            self._inicios = {(m.number, k): start for m, starts in _all_starts(self.maps) for k, start in starts.items()}
        return self._inicios.get((match.number, n))

    # --- os pontos do vídeo (a tabela de links do desenho) -----------------------------------------

    def em(self, t: float | None, antes: float = 0.0) -> Ponto:
        """Um ponto qualquer: a hora ``t`` e o link ``antes`` segundos mais cedo."""
        return Ponto(t, link(self.source, None if t is None else t - antes))

    def lance(self, t: float | None) -> Ponto:
        """``lance``: a hora de uma kill, de uma morte ou de uma linha do feed; o link abre 5 s antes."""
        return self.em(t, LANCE_ANTES_S)

    def inicio(self, r: Round) -> Ponto:
        """``round``: o começo do round."""
        return self.em(self.inicio_s(r.match, r.n))

    def fim(self, r: Round) -> Ponto:
        """``fim``: o banner do fim do round; o link abre 3 s antes. Sem banner achado, o começo do round."""
        if r.ev.placeholder or r.ev.before_recording:
            return self.inicio(r)
        return self.em(r.ev.t_start, FIM_ANTES_S)

    def plant(self, r: Round, t: float | None = None) -> Ponto:
        """``plant``: a hora do plant (``t``; sem ela, a do plant nos lances do round), com o link 10 s antes. Na
        desativação, ou sem a hora do plant, o fim do round com o link 25 s antes; sem banner, o começo do round."""
        from .momentos import PLANT
        from .objective import DEFUSE

        rk = r.rk
        if t is None and not (rk is not None and rk.objective and rk.objective[1] == DEFUSE):
            t = next((m.t for m in (getattr(rk, "moments", None) or ()) if m.kind == PLANT and m.t is not None), None)
        if t is not None:
            return self.em(t, PLANT_ANTES_S)
        if r.ev.placeholder or r.ev.before_recording:
            return self.inicio(r)
        return self.em(r.ev.t_start, DESATIVACAO_ANTES_S)

    def mapa(self, match) -> Ponto:
        """``mapa``: o começo do primeiro round do mapa que está no vídeo."""
        return next((p for r in self.rounds(match) if (p := self.inicio(r)).t is not None), Ponto())

    # --- o molde do alerta -------------------------------------------------------------------------

    def alerta(self, regra: str, r: Round | None = None, *, match=None, motivo: str, leu: str = "", jogador: str = "",
               em: Ponto | None = None, filhos=(), nivel: str | None = None, celula: str | None = None,
               campos: tuple | None = None) -> Alerta:
        """O alerta de uma regra, com o nível, as marcas e a célula da tabela.

        ``r``: o round (alerta de round); só ``match``: o alerta do mapa (round 0; os agrupados levam ``filhos``, de
        ``filho``); nenhum dos dois: o do vídeo inteiro. ``em``: o ponto do vídeo (``lance``, ``inicio``, ``fim``,
        ``plant``, ``mapa``); sem ele, o começo do round ou do mapa. ``nivel``: só para descer o nível numa situação
        (a regra que cai para SABER); subir é na tabela. A marca ``PICK`` da tabela vira a do ``jogador``."""
        modelo = REGRAS[regra]
        if r is not None:
            match = r.match
        if em is None:
            em = self.inicio(r) if r is not None else self.mapa(match) if match is not None else Ponto()
        if campos is None:
            campos = tuple(pick(jogador) if c == PICK else c for c in modelo.campos if c != PICK or jogador)
        return Alerta(regra, nivel or modelo.nivel, match.number if match is not None else 0,
                      self.nome(match) if match is not None else "", r.n if r is not None else 0,
                      CELULAS[regra] if celula is None else celula, tuple(campos), jogador, leu, motivo,
                      em.t, em.link, tuple(tuple(f) for f in filhos))

    def filho(self, r: Round, em: Ponto | None = None) -> tuple:
        """Um round de um alerta agrupado por mapa: (round, t, link); sem ``em``, o começo do round."""
        em = self.inicio(r) if em is None else em
        return (r.n, em.t, em.link)


# --------------------------------------------------------------------------
# A conferência
# --------------------------------------------------------------------------

def conferir(maps, source=None, *, kills_note: str | None = None, regras=None, estrito: bool = False,
             log=None, falhas: list | None = None) -> list[Alerta]:
    """Os alertas do vídeo, na ordem em que o analista preenche: primeiro os do vídeo inteiro, depois os mapas na ordem
    do vídeo, em cada mapa primeiro os alertas do mapa inteiro e depois os rounds de 1 a 12, e em cada round "?" antes
    de conferir antes de só para saber.

    Só lê ``maps`` (pode ser chamada mais de uma vez: dá a mesma lista). ``kills_note``: o aviso do vídeo inteiro que
    só a análise tem (``job.analyze_video``). ``regras``: só essas (os ids), para o teste e a medição. A conta que dá
    erro, ou que devolve um alerta com um campo de outro tipo (``_arrumado``), não derruba a análise: a regra dela não
    acende, ``log`` (o da análise) recebe uma linha dizendo qual foi, e ``falhas`` (uma lista de quem chamou) recebe os ids
    dela, para o veredito da live não dizer que tudo foi conferido (``veredito.dar``); e o alerta com o nível acima do da tabela desce
    para o da tabela (subir é só lá). ``estrito`` (os testes): em vez disso, o erro aparece."""
    so = None if regras is None else set(regras)
    v = Video(maps, source, kills_note)
    feitas: set[int] = set()
    achados: list[Alerta] = []
    for regra, funcao in _CONTAS.items():
        dela = {r for r, f in _CONTAS.items() if f is funcao}
        if id(funcao) in feitas or (so is not None and not dela & so):
            continue
        feitas.add(id(funcao))
        try:
            saida = [_conferido(a, dela, estrito) for a in funcao(v) or ()]
        except Exception as erro:      # noqa: BLE001 - é só um aviso a mais: a análise e os arquivos não dependem dele
            if estrito:
                raise
            if falhas is not None:
                falhas += sorted(dela, key=ORDEM.get)
            if log is not None:
                with contextlib.suppress(Exception):
                    log(f"Alertas: a conta de {_e(sorted(dela, key=ORDEM.get))} deu erro e os alertas dela não saíram "
                        f"({type(erro).__name__}: {erro}). O resto da análise não muda.")
            continue
        achados += [a for a in saida if so is None or a.regra in so]
    lugar = {m.number: i for i, m in enumerate(v.maps)}
    return sorted(achados, key=lambda a: (lugar.get(a.mapa, -1), a.round, NIVEIS.index(a.nivel), ORDEM[a.regra],
                                          a.jogador, a.t if a.t is not None else -1.0, a.motivo))


def _conferido(alerta: Alerta, regras: set[str], estrito: bool) -> Alerta:
    """O alerta como a conta o devolveu, com o que a tabela garante: a regra é uma das da conta, os campos têm o tipo
    certo (``_arrumado``), tem motivo, e o nível não está acima do da tabela."""
    if not isinstance(alerta, Alerta) or alerta.regra not in regras:
        raise ValueError(f"a conta de {sorted(regras)} devolveu {alerta!r}")
    alerta = _arrumado(alerta)
    teto = REGRAS[alerta.regra].nivel
    if alerta.nivel not in NIVEIS or NIVEIS.index(alerta.nivel) < NIVEIS.index(teto):
        if estrito:
            raise ValueError(f"{alerta.regra}: nível {alerta.nivel!r} acima do da tabela ({teto!r})")
        alerta = replace(alerta, nivel=teto)
    if estrito and not alerta.motivo.strip():
        raise ValueError(f"{alerta.regra}: alerta sem motivo")
    return alerta


def _arrumado(alerta: Alerta) -> Alerta:
    """O alerta com os números em ``int`` e ``float`` puros (a hora ou o round que vêm do numpy não entram no
    ``alertas.json``). Campo de outro tipo é erro da conta, nos dois modos: a ordem dos alertas compara mapa, round,
    jogador, hora e motivo fora da guarda de ``conferir``, e as marcas do envio (``marcas``) contam com os filhos e os
    campos inteiros."""
    def inteiro(valor) -> int:
        if isinstance(valor, bool) or not isinstance(valor, Integral):
            raise ValueError(f"{alerta.regra}: {valor!r} no lugar de um número inteiro")
        return int(valor)

    def hora(valor) -> float | None:
        if valor is None:
            return None
        if isinstance(valor, bool) or not isinstance(valor, Real) or not math.isfinite(valor):
            raise ValueError(f"{alerta.regra}: {valor!r} no lugar da hora do vídeo")
        return float(valor)

    textos = (alerta.nivel, alerta.mapa_nome, alerta.celula, alerta.jogador, alerta.leu, alerta.motivo, alerta.link)
    if not (all(isinstance(x, str) for x in textos) and isinstance(alerta.campos, tuple)
            and all(isinstance(c, str) for c in alerta.campos) and isinstance(alerta.filhos, tuple)
            and all(isinstance(f, tuple) and len(f) == 3 and isinstance(f[2], str) for f in alerta.filhos)):
        raise ValueError(f"{alerta.regra}: alerta com campo de outro tipo ({alerta!r})")
    return replace(alerta, mapa=inteiro(alerta.mapa), round=inteiro(alerta.round), t=hora(alerta.t),
                   filhos=tuple((inteiro(n), hora(t), link) for n, t, link in alerta.filhos))


def marcas(alertas) -> dict[tuple[int, int], frozenset[str]]:
    """(mapa, round) -> as marcas que vão como "?" para a oficial: os ``campos`` dos alertas de nível "?". O alerta
    agrupado por mapa (round 0, com ``filhos``) marca cada round dos filhos com os campos dele: por isso um agrupado que
    marca (os personagens) é um por jogador, nunca vários jogadores no mesmo alerta."""
    out: dict[tuple[int, int], set[str]] = {}
    for a in alertas or ():
        if a.nivel != DUVIDA or not a.campos:
            continue
        for n in ([a.round] if a.round else [f[0] for f in a.filhos]):
            out.setdefault((a.mapa, n), set()).update(a.campos)
    return {key: frozenset(found) for key, found in out.items()}


def chave(alerta: Alerta) -> str:
    """O nome do alerta para o "Já vi" (``VISTOS``): o mesmo de uma análise para a outra do mesmo vídeo."""
    return f"{alerta.regra}|{alerta.mapa}|{alerta.round}|{alerta.celula}|{alerta.jogador}"


# --------------------------------------------------------------------------
# alertas.json e o bloco do resultado.txt
# --------------------------------------------------------------------------

def gravar(pasta, alertas, source=None, veredito=None) -> Path:
    """Grava os alertas na pasta do vídeo (``ARQUIVO``), com o veredito da live (``veredito.Veredito``, 0.17.66) se houver.
    É saída pura da análise: o "Já vi" fica em outro arquivo. Do vídeo só vão o id do YouTube e o título."""
    from . import __version__

    path = Path(pasta) / ARQUIVO
    data = {"formato": FORMATO, "versao": __version__,
            "video": {"id": getattr(source, "video_id", None) or "", "titulo": getattr(source, "title", None) or ""},
            "alertas": [asdict(a) for a in alertas or ()]}
    if veredito is not None:
        from .veredito import para_json

        data["veredito"] = para_json(veredito)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".tmp")
    partial.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(partial, path)
    (Path(pasta) / SEM_GRAVAR).unlink(missing_ok=True)
    return path


def _lido(pasta) -> dict | None:
    try:
        data = json.loads((Path(pasta) / ARQUIVO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("alertas"), list) else None


def ler(pasta) -> list[Alerta] | None:
    """Os alertas gravados na pasta do vídeo, na ordem em que foram gravados; None se a pasta não tem o arquivo (rodada
    antes da 0.17.62), ele não dá para ler ou é de uma análise anterior (``SEM_GRAVAR``). Campo que esta versão não conhece é ignorado, e o que falta fica vazio."""
    data = _lido(pasta)
    if data is None or (Path(pasta) / SEM_GRAVAR).is_file():
        return None
    return [a for item in data["alertas"] if (a := _de_json(item)) is not None]


def video_gravado(pasta) -> dict:
    """O vídeo dos alertas gravados na pasta: {"id": ..., "titulo": ...}; {} sem o arquivo."""
    data = _lido(pasta)
    found = data.get("video") if data else None
    return {"id": str(found.get("id") or ""), "titulo": str(found.get("titulo") or "")} if isinstance(found, dict) else {}


def _de_json(item) -> Alerta | None:
    if not isinstance(item, dict) or not isinstance(item.get("regra"), str):
        return None
    padrao = Alerta("", CONFERIR)

    def numero(value, tipo):
        return tipo(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None

    values = {}
    for f in fields(Alerta):
        value = item.get(f.name, getattr(padrao, f.name))
        if f.name in ("mapa", "round"):
            value = numero(value, int) or 0
        elif f.name == "t":
            value = numero(value, float)
        elif f.name == "campos":
            value = tuple(str(c) for c in value) if isinstance(value, (list, tuple)) else ()
        elif f.name == "filhos":
            value = tuple((numero(c[0], int) or 0, numero(c[1], float), str(c[2] or ""))
                          for c in value if isinstance(c, (list, tuple)) and len(c) >= 3
                          ) if isinstance(value, (list, tuple)) else ()
        else:
            value = "" if value is None else str(value)
        values[f.name] = value
    if values["nivel"] not in NIVEIS:
        values["nivel"] = CONFERIR
    return Alerta(**values)


def resumo(alertas) -> str:
    """Quantos alertas de cada nível: '4 com "?", 6 para conferir, 2 só para saber' (só os níveis que têm algum)."""
    nomes = {DUVIDA: 'com "?"', CONFERIR: "para conferir", SABER: "só para saber"}
    return ", ".join(f"{n} {nomes[nivel]}" for nivel in NIVEIS if (n := sum(a.nivel == nivel for a in alertas)))


def texto(alertas) -> str:
    """O bloco "Alertas" do fim do ``resultado.txt``: uma linha por alerta, na ordem em que vieram."""
    from .video import format_time

    alertas = list(alertas or ())
    if not alertas:
        return "Alertas: nenhum."
    lines = [f"Alertas ({resumo(alertas)}):"]
    for a in alertas:
        onde = ", ".join(x for x in (a.mapa_nome, f"round {a.round}" if a.round else "", a.celula) if x)
        quando = a.link or (f"em {format_time(a.t)}" if a.t is not None else "")
        lines.append(f"  {onde} [{NOME_DO_NIVEL.get(a.nivel, a.nivel)}]: {a.motivo}" + (f"  ({quando})" if quando else ""))
    return "\n".join(lines)


# --------------------------------------------------------------------------
# O que a planilha e a conferência dizem igual: uma definição só, e é o ``report`` que usa as daqui
# --------------------------------------------------------------------------

# As observações de round que só informam, não são dúvida (``a_conferir``): o que o analista deu para a live
# (``report.apply_round_fixes`` e os outros as escrevem), o round de depois do remake e as da bomb (``bombsite.NOTE``).
NOTA_RESULTADO_FIXADO = "resultado fixado pelo analista para esta live"
NOTA_DUELO_DADO = "primeiro duelo dado pelo analista para esta live"
NOTA_OBJETIVO_DADO = "quem fez o objetivo foi dado pelo analista para esta live"
NOTA_KILLS_DADAS = "kills dadas pelo analista para esta live"
# (e a do ban, que é do mapa: ``report.apply_ban_fixes``)
NOTA_BAN_DADO = "ban dado pelo analista para esta live"

# A coluna Side das planilhas: o nosso lado no round, como na planilha do analista. A troca de lado é depois do
# round 6 (as duas metades do placar); a prorrogação fica sem lado.
NOME_DO_LADO = {"ATK": "Ataque", "DEF": "Defesa"}
METADE = 6
TIME = 5                                # os jogadores de cada time
ACAO_ATE_S = 600.0                      # comeco_da_acao: até onde, antes do banner, se procura o começo da ação do round
SOZINHO_S = 3.0                         # sozinho_na_abertura: a linha relida é a da abertura até esta distância
# Sem o lado do placar, vale o da fase de bans se pelo menos tantos bans dizem o lado (e nenhum diz o contrário). De
# junho a dezembro esse lado bateu com a coluna Side do analista em todos os mapas em que ela está preenchida, sempre
# com 6 bans ou mais.
MIN_BANS_DO_LADO = 4

# O que, no aviso da coluna "Conferir kills", faz o envio mandar as kills do round como "?": os pedaços de
# ``oficial._UNSURE_RE`` (o teste cobra que são os mesmos), cada um com a regra do grupo 1 que o explica.
KILLS_EM_DUVIDA = (
    ("kills_nao_lidas", r"kills não lidas"),
    ("kills_faltam", r"\bfaltam? \d"),
    ("kills_sobram", r"perdido por eliminação com \d"),
    ("kills_cortadas", r"o máximo é \d"),
)


def aviso_das_kills(ev) -> str:
    """O aviso da coluna "Conferir kills" (``report.kill_doubt``): o que não fecha na conta dos kills do round, o round
    ganho por eliminação com menos de 5 kills em que o TAB mostra as mortes deles sem kill nossa e o round cuja 1ª
    linha do feed é fogo amigo deles (``killfeed.round_notes``), e o que o TAB consertou nele ou mostra dele
    (``tabkd.note``); "" se fecha e o TAB não mexeu."""
    from .killfeed import START_MISSING, round_doubts, round_notes
    from .tabkd import note

    rk = getattr(ev, "kills", None)
    start = [START_MISSING] if getattr(rk, "start_missing", False) and not getattr(rk, "not_read", False) else []
    return "; ".join(round_doubts(ev) + round_notes(ev) + start + [t for t in (note(ev),) if t])


def duvidas_do_round(ev) -> list[str]:
    """As observações do round que não são só informação (``NOTA_*``, "depois do remake" e as da bomb)."""
    from .bombsite import NOTE

    informam = ("depois do remake", NOTA_RESULTADO_FIXADO, NOTA_DUELO_DADO, NOTA_OBJETIVO_DADO, NOTA_KILLS_DADAS, NOTE)
    return [n for n in ev.notes if not n.startswith(informam)]


def a_conferir(ev) -> bool:
    """O round que o relatório pinta de amarelo (``report.needs_review``): '?', conflito explícito, remake, ou
    observação que o placar não confirmou."""
    if ev.result == NAO_LIDO or any("conferir" in n or "REMAKE" in n for n in ev.notes):
        return True
    return bool(duvidas_do_round(ev)) and not ev.score_checked


def so_remake(notas) -> bool:
    """As observações do round só dizem que a partida foi recriada nele, e nenhuma pede para conferir."""
    return bool(notas) and all(n.startswith("REMAKE") and "conferir" not in n for n in notas)


_PLACAR_CONTRA = re.compile(r"linha do tempo indica [WL], mas (\d+) telas leram [WL]: conferir")


def so_placar_contra(notas) -> bool:
    """As observações do round só dizem que um placar visto de relance indicava o contrário do banner lido em 2 telas ou mais
    (``rounds.apply_timeline``), fora a de partida recriada."""
    contra = [_PLACAR_CONTRA.fullmatch(n) for n in notas if not so_remake([n])]
    return bool(contra) and all(m is not None and int(m[1]) >= 2 for m in contra)


def eliminacao(r: Round) -> str | None:
    """Quem ganhou o round pela conta das mortes: "L" com os nossos 5 mortos, "W" com os 5 deles (as kills nossas e as mortes
    deles sem kill nossa); None se nenhum time foi eliminado, se os dois foram, ou com as kills "?"."""
    rk = r.rk
    if rk is None or rk.not_read:
        return None
    nossos = len(rk.died) >= TIME
    deles = sum(rk.kills.values()) + sum(tipo == "morte" for _, tipo in rk.theirs) == TIME
    return None if nossos == deles else "L" if nossos else "W"


def votos_dos_bans(values) -> tuple[int, int]:
    """Quantos bans (na ordem dos tempos, ``MapBans.values``) dizem que começamos defendendo e quantos que começamos
    atacando: no tempo em que defendemos, os nossos bans são atacantes e os deles, defensores. "-", "?" e sigla dos
    dois lados não dizem nada."""
    from .bans import ATK as ATTACKER, operator_sides

    sides = operator_sides()
    votes = [0, 0]
    for i, value in enumerate(values):
        side = sides.get(value, set())
        if len(side) == 1:
            attackers_here = i // 3 in (0, 3)     # nossos do 1º tempo e deles do 2º, se defendemos primeiro
            votes[(ATTACKER in side) != attackers_here] += 1
    return votes[0], votes[1]


def bans_do_tempo(bans, tempo: int) -> list[str]:
    """Os títulos da planilha (``bans.SHEET_TITLES``) dos 6 bans de um tempo do mapa; [] sem saber em que lado começamos."""
    from .bans import _group_label

    if bans.we_defended_first is None:
        return []
    return [f"{_group_label(tempo, fileira, bans.we_defended_first)} {n}" for fileira in (0, 1) for n in (1, 2, 3)]


def comeco_da_acao(v: Video, r: Round) -> float:
    """O segundo do vídeo em que a ação do round pode ter começado, pelo relógio das telas (``killfeed._action_start``); 0 sem
    esse relógio, ou no round refeito (a ação que valeu é a outra)."""
    from .killfeed import _action_start

    if r.rk is None or r.rk.redone is not None or r.ev.placeholder:
        return 0.0
    desde = max([r.ev.t_start - ACAO_ATE_S] + [o.ev.t_end for o in v.rounds() if not o.ev.placeholder and o.ev.t_end < r.ev.t_start])
    comeco = _action_start(r.match.clocks, desde, r.ev.t_start)
    return comeco if comeco > desde else 0.0


def sozinho_na_abertura(r: Round, t: float) -> str | None:
    """O adversário que morreu sozinho na 1ª linha do feed (``t``): a linha relida tem um nome só (``releitura.NONE`` no lugar de
    quem matou), vista em 2 telas ou mais, e com essa morte as deles fecham em 5 no round ganho por eliminação. None senão."""
    from .killfeed import NAMES
    from .releitura import NONE

    if not r.ev.result == eliminacao(r) == "W" or sum(tipo == "morte" for _, tipo in r.rk.theirs) != 1:
        return None
    linhas = [x for x in getattr(r.rk, "reread", None) or () if x.killer == NONE and x.dead and x.seen >= 2 and abs(x.t - t) <= SOZINHO_S]
    return linhas[0].victim if len(linhas) == 1 and linhas[0].victim not in NAMES else None


def lado_pelos_bans(bans) -> str | None:
    """O lado em que começamos o mapa (ATK/DEF) pela fase de bans (``MapBans.we_defended_first``, o mesmo que põe os
    bans nas colunas da planilha); None se ela não foi lida, não decidiu, se menos de ``MIN_BANS_DO_LADO`` bans dizem
    esse lado ou se algum diz o contrário."""
    from .cause import ATK, DEF

    if bans is None or bans.we_defended_first is None:
        return None
    defended, attacked = votos_dos_bans(bans.values)
    agree, against = (defended, attacked) if bans.we_defended_first else (attacked, defended)
    if agree < MIN_BANS_DO_LADO or against:
        return None
    return DEF if bans.we_defended_first else ATK


def lados(match) -> list[str]:
    """Coluna Side de cada round do mapa (``report.side_values``): "Ataque" ou "Defesa", o nosso lado no round. Vem
    dos rótulos do placar (``cause.for_decision``: vazio quando nenhum placar deu o lado, quando só um deu, voto
    fraco, e na prorrogação); no mapa em que o placar não deu o lado, vem da fase de bans (``lado_pelos_bans``), com a
    mesma troca depois do round 6. O placar, quando deu, é o que vale. Vale para o round que não está no vídeo também:
    o lado é o da metade do mapa. Só a coluna muda: as outras decisões (mortes, Objetivo) continuam só com o lado do
    placar."""
    from .cause import for_decision, other_side

    sides = [NOME_DO_LADO.get(for_decision(ev)[1] or "", "") for ev in match.rounds]
    first = None if any(sides) else lado_pelos_bans(match.bans)
    if first is None:
        return sides
    return [NOME_DO_LADO[first if i < METADE else other_side(first)] if i < 2 * METADE else ""
            for i in range(len(match.rounds))]


def bombs_do_mapa(match) -> list[str]:
    """As bombs do mapa como a lista da planilha as escreve: a conta de ``oficial._bomb``, com as listas do
    ``bombsite``. [] no mapa sem nome lido ou fora das listas."""
    from .answers import canonical_map
    from .bombsite import SITES, labels_of

    nome = canonical_map(match.name or f"Mapa {match.number}")
    return [label for game in SITES if canonical_map(game) == nome for label in labels_of(game)]


# --------------------------------------------------------------------------
# As contas dos grupos 1 a 3 (as do grupo 4 ficam em ``conferencia_contas``)
# --------------------------------------------------------------------------
# Os textos são escritos aqui, com o que foi lido: nenhum repete as palavras do aviso da coluna "Conferir kills" que o
# envio procura (``KILLS_EM_DUVIDA``), para um alerta nunca ser lido como aquele aviso.

def _hora(t: float) -> str:
    from .video import format_time

    return format_time(t)


def _e(nomes) -> str:
    """"A", "A e B", "A, B e C"."""
    nomes = [str(n) for n in nomes]
    return ", ".join(nomes[:-1]) + (" e " if len(nomes) > 1 else "") + (nomes[-1] if nomes else "")


def _ponto(texto: str) -> str:
    """O texto com o ponto no fim."""
    texto = texto.strip()
    return texto if texto.endswith((".", "!", "?")) else texto + "."


def _frase(texto: str) -> str:
    """O texto com a primeira letra maiúscula e o ponto no fim."""
    texto = texto.strip()
    return _ponto(texto[:1].upper() + texto[1:])


def _faixas(ns) -> str:
    """Os números em faixas (de 3 seguidos para cima): [1, 2, 3, 7, 9, 10] -> "1 a 3, 7, 9 e 10"."""
    faixas: list[list[int]] = []
    for n in sorted(set(ns)):
        if faixas and n == faixas[-1][1] + 1:
            faixas[-1][1] = n
        else:
            faixas.append([n, n])
    return _e(x for a, b in faixas for x in ([f"{a} a {b}"] if b - a > 1 else [str(n) for n in range(a, b + 1)]))


def _nos_rounds(ns) -> str:
    """"no round 3", "nos rounds 3 e 7 a 9"."""
    ns = sorted(set(ns))
    return ("no round " if len(ns) == 1 else "nos rounds ") + _faixas(ns)


def _trechos(spans) -> str:
    return _e(f"de {_hora(a)} a {_hora(b)}" for a, b in spans)


def _kills_lidas(rk) -> str:
    """As kills do round por jogador, como o alerta as mostra: "Atom 2, GMZ 1"; "" sem nenhuma."""
    from .killfeed import NAMES

    return ", ".join(f"{w} {rk.kills_of(w)}" for w in NAMES if rk.kills_of(w))


def _ultima_kill(v: Video, r: Round) -> Ponto:
    """O ``lance`` da última kill lida no round; sem nenhuma, o fim do round."""
    t = max((e.t for e in r.rk.events if e.kind == "kill"), default=None)
    return v.fim(r) if t is None else v.lance(t)


# --- W/L ------------------------------------------------------------------------------------------

@conta("wl_nao_lido")
def _wl_nao_lido(v: Video):
    """O W/L que ficou "?": o envio já o manda como "?" (``oficial._round_out``)."""
    for r in v.rounds():
        if r.ev.result != NAO_LIDO:
            continue
        if not r.no_video:
            motivo = "W/L não lido: o round foi jogado antes de a gravação começar e o placar não decidiu."
        elif r.ev.placeholder:
            motivo = "W/L não lido: o banner do fim do round não foi achado e o placar não decidiu."
        else:
            motivo = "W/L não lido: o banner do fim do round foi achado, mas o resultado dele não foi lido, e o placar não decidiu."
        yield v.alerta("wl_nao_lido", r, leu=NAO_LIDO, motivo=motivo, em=v.fim(r))


@conta("wl_a_conferir")
def _wl_a_conferir(v: Video):
    """O round com o W/L lido que o relatório pinta de amarelo (``a_conferir``): a observação dele, como foi escrita.

    A que é só o aviso de que a partida foi recriada ali (``so_remake``) é só para saber (palavra do analista, 29/12), com o
    W/L confirmado pelo placar: sem ele, o banner que valeu depois do remake pode não ser o do round. E também a de que o placar
    do fim de um round, visto de relance, dizia outra coisa que o banner lido em várias telas (``so_placar_contra``), quando as
    outras duas provas do vídeo dão o W/L do banner: o placar dos rounds de perto (``score_checked``) e a eliminação
    (``eliminacao``)."""
    for r in v.rounds():
        ev = r.ev
        if ev.result == NAO_LIDO or not a_conferir(ev):
            continue
        notas = duvidas_do_round(ev) or [n for n in ev.notes if "conferir" in n or "REMAKE" in n]
        remake = ev.score_checked and so_remake(notas)
        provado = ev.score_checked and so_placar_contra(notas) and eliminacao(r) == ev.result
        yield v.alerta("wl_a_conferir", r, leu=ev.result, em=v.fim(r), nivel=SABER if remake or provado else None,
                       motivo=f"W/L lido {ev.result}" + (". " if remake or provado else ", a conferir: ")
                              + _ponto("; ".join(notas))
                              + (" O placar dos outros rounds e a eliminação confirmam o banner." if provado else ""))


# --- a bomb ---------------------------------------------------------------------------------------

@conta("bomb_nao_vista", "bomb_de_outro_mapa", "bomb_pelo_cadeado")
def _bombs(v: Video):
    """A bomb que ficou "?", a que foi lida e não é do mapa (o envio a deixava em branco, calado: agora vai "?") e a que
    saiu do cadeado. Só o que foi lido: nunca um palpite, nem a lista das que sobram."""
    from .bombsite import DOUBT, LOCK_NOTE, UNSURE_NOTE

    for m in v.maps:
        do_mapa = bombs_do_mapa(m)
        for r in v.rounds(m):
            bomb = r.ev.bomb if r.no_video else ""           # (a planilha deixa vazia a do round de antes da gravação)
            if bomb == DOUBT:
                lido = next((n[len(UNSURE_NOTE):].lstrip(": ") for n in r.ev.notes if n.startswith(UNSURE_NOTE)), "")
                motivo = _frase(f"Bomb em dúvida: {lido}") if lido else "Bomb não vista: nenhuma tela mostrou a bomb deste round."
                yield v.alerta("bomb_nao_vista", r, leu=NAO_LIDO, motivo=motivo)
            elif bomb and bomb not in do_mapa:
                yield v.alerta("bomb_de_outro_mapa", r, leu=bomb,
                               motivo=f'Bomb lida "{bomb}" não é do mapa {v.nome(m)}: vai como "?".')
            trancada = next((n[len(LOCK_NOTE):].lstrip(": ") for n in r.ev.notes if n.startswith(LOCK_NOTE)), None)
            if trancada is not None and bomb not in ("", DOUBT):
                yield v.alerta("bomb_pelo_cadeado", r, leu=bomb,
                               motivo=_frase(f'Bomb "{bomb}" pelo cadeado: {trancada or "não apareceu neste round"}'))


# --- as kills que o envio já manda como "?" -------------------------------------------------------

def _kills_nao_lidas(v: Video, r: Round, aviso: str):
    rk = r.rk
    viu = _kills_lidas(rk)
    if not rk.not_read and rk.abandoned is not None:
        return (viu or "0", "As kills do round que valeu não foram lidas: ele foi jogado de novo no jogo recriado (acabou em "
                f"{_hora(rk.abandoned)}) e o feed do refeito não foi lido. As que aparecem são as da tentativa abandonada"
                + (f": {viu}." if viu else "."), v.em(rk.abandoned, FIM_ANTES_S))
    em = v.inicio(r)
    if not rk.not_read:
        porque = "o aviso das kills do round diz que elas não foram lidas"
    elif rk.end_unseen:
        porque = "o fim do round não apareceu no vídeo (sem o banner dele), e pode faltar ou sobrar kill"
    elif rk.part_unseen:
        porque = "o fim do round 1 não apareceu no vídeo, e pode faltar também uma parte da ação deste"
    elif rk.unread:
        porque, em = f"{_trechos(rk.unread)} nenhuma tela mostrava o feed", v.em(rk.unread[0][0])
    else:
        porque = "nenhuma linha nossa apareceu no feed do round"
    if rk.not_read and rk.start_missing:
        porque += ", e o começo do round não está no vídeo"
    return NAO_LIDO, f"As kills deste round não foram lidas: {porque}." + (f" Apareceram: {viu}." if viu else ""), em


def _kills_faltam(v: Video, r: Round, aviso: str):
    from .killfeed import ROUND_KILLS

    rk = r.rk
    total, lidas = sum(rk.kills.values()), _kills_lidas(rk)
    n = int(re.search(r"\bfaltam? (\d)", aviso).group(1))
    motivo = (f"Round ganho por eliminação com {total} {'kill lida' if total == 1 else 'kills lidas'}"
              + (f" ({lidas})" if lidas else "")
              + f": eram {ROUND_KILLS} adversários, e {'1 ficou' if n == 1 else f'{n} ficaram'} sem kill nossa lida.")
    if rk.unseen:
        motivo += " " + _frase(f"{_trechos(rk.unseen)} o feed ficou sem leitura")
    motivo += conferencia_contas.quem_faltou(r, n)
    if rk.last_hint is not None and n == 1 and total == ROUND_KILLS - 1:
        motivo += f" A linha do banner tem uma candidata a última kill: {rk.last_hint[0]} às {_hora(rk.last_hint[1])}."
    return lidas or "0", motivo, _ultima_kill(v, r)


def _kills_sobram(v: Video, r: Round, aviso: str):
    from .killfeed import ROUND_KILLS

    rk = r.rk
    total, lidas = sum(rk.kills.values()), _kills_lidas(rk)
    return (lidas or "0", f"Round perdido com o nosso time eliminado e {total} kills nossas lidas ({lidas}): eram "
            f"{ROUND_KILLS} adversários, sobra kill.", _ultima_kill(v, r))


def _kills_cortadas(v: Video, r: Round, aviso: str):
    from .killfeed import ROUND_KILLS

    rk = r.rk
    total, lidas = sum(rk.kills.values()), _kills_lidas(rk)
    if not rk.over:             # (a conta de antes do corte do ``cap_kills``: uma leitura antiga)
        return lidas, f"O feed deu {total} kills do time e só há {ROUND_KILLS} adversários ({lidas}).", _ultima_kill(v, r)
    saiu = _e(quem + (f" às {_hora(t)}" if t is not None else "") for quem, t in rk.over)
    t = next((t for _, t in rk.over if t is not None), None)
    return (lidas, f"O feed deu {total + len(rk.over)} kills do time e só há {ROUND_KILLS} adversários: saiu a de prova mais "
            f"fraca ({saiu}). Ficaram: {lidas}.", _ultima_kill(v, r) if t is None else v.lance(t))


_TEXTO_DAS_KILLS = {"kills_nao_lidas": _kills_nao_lidas, "kills_faltam": _kills_faltam, "kills_sobram": _kills_sobram,
                    "kills_cortadas": _kills_cortadas}


@conta(*_TEXTO_DAS_KILLS)
def _kills_em_duvida(v: Video):
    """As kills que o envio já manda como "?": a mesma conta dele, com o mesmo aviso (``aviso_das_kills``) e os mesmos
    pedaços da regex (``KILLS_EM_DUVIDA``), para não haver duas definições. Cada pedaço que casa é uma regra."""
    for r in v.rounds():
        aviso = aviso_das_kills(r.ev)
        for regra, padrao in KILLS_EM_DUVIDA:
            if aviso and re.search(padrao, aviso):
                leu, motivo, em = _TEXTO_DAS_KILLS[regra](v, r, aviso)
                yield v.alerta(regra, r, leu=leu, motivo=motivo, em=em)


# --- o resto das kills e o 1º duelo ---------------------------------------------------------------

@conta("tab_discorda")
def _tab_discorda(v: Video):
    """O TAB do round com kills diferentes das do feed, sem ter consertado. Uma kill trocada entre dois jogadores é o
    normal do TAB (ele dá a kill a quem derrubou, o feed a quem finalizou): desce para só para saber."""
    from .killfeed import NAMES

    for r in v.rounds():
        rk = r.rk
        if rk is None or not rk.tab or rk.feed_kills is not None or rk.not_read:
            continue
        tab = {w: int(rk.tab["kills"].get(w, 0) or 0) for w in NAMES}
        feed = {w: rk.kills_of(w) for w in NAMES}
        if tab == feed:
            continue
        mostra, leu = (", ".join(f"{w} {n}" for w, n in kills.items() if n) or "nenhuma kill" for kills in (tab, feed))
        trocada = sorted(tab[w] - feed[w] for w in NAMES if tab[w] != feed[w]) == [-1, 1]
        porque = rk.tab.get("motivo") or ""
        motivo = f"O TAB do round mostra {mostra} e o feed leu {leu}" + (
            ": uma kill trocada entre dois jogadores é normal (o TAB dá a kill a quem derrubou, o feed a quem finalizou), "
            "e vale o feed." if trocada else f" ({porque})." if porque else ".")
        t = rk.tab.get("t")
        yield v.alerta("tab_discorda", r, leu=leu, motivo=motivo, em=v.fim(r) if t is None else v.em(t),
                       nivel=SABER if trocada else None)


@conta("comeco_nao_visto", "trecho_sem_leitura")
def _sem_leitura(v: Video):
    """O round com as kills lidas em que uma parte não apareceu: o começo dele, ou um trecho sem o feed."""
    for r in v.rounds():
        rk = r.rk
        if rk is None or rk.not_read:           # (no round de kills "?", quem diz é ``kills_nao_lidas``)
            continue
        if rk.start_missing:
            yield v.alerta("comeco_nao_visto", r, motivo="O começo do round não está no vídeo (a gravação começou no meio "
                           "dele): kills e 1º duelo só do que aparece.")
        elif rk.start_cut:
            yield v.alerta("comeco_nao_visto", r, motivo="O 1º duelo foi antes do começo do vídeo: o TAB mostra kills que o "
                           "feed não tem, as do começo do round.")
        # (antes do começo da ação, pelo relógio das telas, ninguém mata nem morre: é a espera ou o treino antes do round)
        acao = comeco_da_acao(v, r)
        fora, sem = ([(max(a, acao), b) for a, b in dict.fromkeys(tuple(s) for s in vazios) if b > acao]
                     for vazios in (rk.elsewhere, [*rk.unread, *rk.unseen]))
        sem = [s for s in dict.fromkeys(sem) if s not in fora]
        partes = ([f"{_trechos(fora)} a live mostrava outra coisa"] if fora else []) + (
            [f"{_trechos(sem)} nenhuma tela mostrava o feed"] if sem else [])
        if partes:
            yield v.alerta("trecho_sem_leitura", r, motivo=_frase(" e ".join(partes) + ": pode faltar kill"),
                           em=v.em(min(a for a, _ in [*fora, *sem])))


@conta("tk_deles_na_abertura")
def _tk_deles_na_abertura(v: Video):
    """A 1ª linha do feed do round foi fogo amigo deles: o 1º duelo continua o da 1ª linha com um dos nossos. A de quem morreu
    sozinho (``sozinho_na_abertura``) não é fogo amigo, e fica só para saber."""
    for r in v.rounds():
        t = getattr(r.rk, "their_teamkill", None)
        if t is None:
            continue
        sozinho = sozinho_na_abertura(r, t)
        if sozinho is not None:
            yield v.alerta("tk_deles_na_abertura", r, em=v.lance(t), nivel=SABER,
                           motivo=f"A 1ª linha do feed do round é a morte de {sozinho} sem ninguém no lugar de quem matou, em "
                                  f"{_hora(t)}: ele morreu sozinho, e as mortes deles fecham em {TIME}.")
            continue
        o_que = ("a morte de um adversário sem kill nossa (fogo amigo ou suicídio deles)"
                 if any(kind == "morte" for _, kind in r.rk.theirs) else "fogo amigo deles (um adversário matou outro)")
        yield v.alerta("tk_deles_na_abertura", r, em=v.lance(t),
                       motivo=f"A 1ª linha do feed do round é {o_que}, em {_hora(t)}: o 1º duelo é a 1ª linha com um dos nossos.")


@conta("mortes_pela_conta")
def _mortes_pela_conta(v: Video):
    """As mortes que o feed não mostrou e vieram do time eliminado (``RoundKills.wiped``)."""
    from .killfeed import WIPED_BY_PLANT

    for r in v.rounds():
        rk = r.rk
        if rk is None or not rk.wiped:
            continue
        uma = len(rk.wiped) == 1
        de_onde = {"banner": "do banner do round", WIPED_BY_PLANT: "de o round acabar antes de a bomb deles explodir"}.get(
            rk.wiped_by, "da mira do placar")
        yield v.alerta("mortes_pela_conta", r, leu=_e(rk.wiped), em=v.fim(r),
                       motivo=f"Time eliminado: {'a morte' if uma else 'as mortes'} de {_e(rk.wiped)} "
                              f"{'veio' if uma else 'vieram'} {de_onde}, sem linha no feed.")


@conta("round_refeito")
def _round_refeito(v: Video):
    """O round jogado de novo no jogo recriado: com as kills do refeito (``RoundKills.redone``), ou só com o placar
    provando que ele foi refeito (``RoundEvent.replayed``, no refeito, que fica entre os descartados)."""
    from .killfeed import _redone_rounds

    refeitos = {(n, i): v.maps[n].discarded[k] for n, i, k in _redone_rounds(v.maps)}
    for n, m in enumerate(v.maps):
        for r in v.rounds(m):
            t, refeito = getattr(r.rk, "redone", None), refeitos.get((n, r.n - 1))
            if t is not None:
                vale = "as kills, as mortes e o 1º duelo são os do refeito, e o que foi abandonado não conta"
            elif refeito is not None and refeito.replayed:
                t, vale = refeito.t_start, "do original só vale o resultado, igual nos dois"
            else:
                continue
            yield v.alerta("round_refeito", r, em=v.em(t, FIM_ANTES_S),
                           motivo=f"Round jogado de novo no jogo recriado (o refeito acabou em {_hora(t)}): {vale}.")


def tem_relogio(v: Video) -> bool:
    """Algum lance do vídeo tem a hora do relógio? A leitura de antes da 0.17.53 não tem nenhum: aí o "?" de todos é da
    leitura, não há o que conferir round a round, e os alertas da hora que falta ficam "só para saber"."""
    from .momentos import DOUBT

    return any(m.clock != DOUBT for r in v.rounds() for m in r.lances)


@conta("lance_sem_adversario", "lance_sem_hora")
def _lances(v: Video):
    """As kills e as mortes sem o nome do adversário e sem a hora do relógio: um alerta por mapa, com um filho por lance."""
    from .momentos import DEATH, DOUBT, KILL

    for m in v.maps:
        sem_nome, sem_hora, todos = [], [], 0
        for r in v.rounds(m):
            rk = r.rk
            if rk is None or rk.not_read or rk.abandoned is not None:     # (as kills desses já são "?")
                continue
            for lance in r.lances:
                if lance.kind not in (KILL, DEATH):
                    continue
                todos += 1
                filho = v.filho(r, None if lance.t is None else v.lance(lance.t))
                if (lance.opponent or DOUBT) == DOUBT:
                    sem_nome.append(filho)
                if lance.clock == DOUBT:
                    sem_hora.append(filho)
        sem_relogio = not tem_relogio(v)
        for regra, filhos, o_que in (("lance_sem_adversario", sem_nome, "o nome do adversário"),
                                     ("lance_sem_hora", sem_hora, "a hora do relógio lida")):
            if filhos:
                vezes = {n: sum(f[0] == n for f in filhos) for n in dict.fromkeys(f[0] for f in filhos)}
                onde = ", ".join(f"r{n}" + (f" ×{k}" if k > 1 else "") for n, k in vezes.items())
                motivo = (f"Nenhum dos {todos} lances do mapa tem {o_que}." if len(filhos) == todos > 1 else
                          f"{len(filhos)} lance{'s' if len(filhos) != 1 else ''} sem {o_que} ({onde}).")
                yield v.alerta(regra, match=m, leu=NAO_LIDO, em=Ponto(filhos[0][1], filhos[0][2]), filhos=filhos,
                               motivo=motivo, nivel=SABER if regra == "lance_sem_hora" and sem_relogio else None)


# --- objetivo, personagens, bans, lado e o mapa ---------------------------------------------------

@conta("objetivo_sem_autor", "objetivo_replay_discorda")
def _objetivo(v: Video):
    """O plant ou a desativação nossa sem dono (o envio já manda "?") e o que tem dono com o replay dando outro jogador."""
    from .momentos import SO_PELO_RESULTADO
    from .objective import DEFUSE, PLANT
    from .replaycard import DISAGREES

    for r in v.rounds():
        rk = r.rk
        if rk is None or not rk.objective:
            continue
        quem, tipo = rk.objective[0], rk.objective[1] if len(rk.objective) > 1 else ""
        nota = (rk.objective_note or "").strip()
        if quem is None:
            visto = {PLANT: "Plant nosso visto", DEFUSE: "Desativação nossa vista"}.get(tipo, "Plant ou desativação nossa vista")
            if nota.startswith(SO_PELO_RESULTADO):
                visto = "Plant ou desativação nossa"          # (nenhuma tela a mostrou: ela sai do plant e do resultado)
            yield v.alerta("objetivo_sem_autor", r, leu=NAO_LIDO, em=v.plant(r),
                           motivo=_frase(f"{visto}, sem dar para saber de quem" + (f": {nota}" if nota else "")))
        elif DISAGREES in nota:
            dado = {PLANT: "Plant dado", DEFUSE: "Desativação dada"}.get(tipo, "Objetivo dado")
            yield v.alerta("objetivo_replay_discorda", r, leu=quem, em=v.plant(r),
                           motivo=_frase(f"{dado} ao {quem}, mas o replay dá o {nota.split(DISAGREES, 1)[1].strip()}"))


@conta("personagem_nao_lido")
def _personagem_nao_lido(v: Video):
    """O personagem que ficou "?": um alerta por mapa e por jogador (as marcas dele valem para os rounds dos filhos)."""
    from .killfeed import NAMES

    for m in v.maps:
        for quem in NAMES:
            rs = [r for r in v.rounds(m) if (r.ev.picks or {}).get(quem) == NAO_LIDO]
            if rs:
                novo = [r.n for r in rs if quem in r.ev.picks_unread]
                yield v.alerta("personagem_nao_lido", match=m, jogador=quem, leu=NAO_LIDO, em=v.inicio(rs[0]),
                               filhos=[v.filho(r) for r in rs],
                               motivo=f"Personagem do {quem} em dúvida {_nos_rounds(r.n for r in rs)}: a tela mostrou, mas "
                                      "não deu para saber com qual ele ficou."
                                      + (f" Não deu para ler o nome no card {_nos_rounds(novo)}: pode ser um operador novo."
                                         if novo else ""))


@conta("ban_nao_lido", "ban_poucas_leituras")
def _bans(v: Video):
    """Os bans do mapa que ficaram "?" e os que foram vistos em menos da metade das leituras da vaga. Os de um tempo sem nenhum
    round no vídeo (a gravação começou depois dele, ou parou antes) foram feitos fora do vídeo: o alerta diz que não há o que olhar
    nele, mas a célula continua sem resposta, e ele continua à vista."""
    from .bans import SHEET_TITLES, UNKNOWN

    for m in v.maps:
        bans = m.bans
        if bans is None:
            continue
        valores = bans.sheet_values()
        rs = v.rounds(m)
        fora = {titulo for tempo in (1, 2) if not any(r.no_video for r in rs[METADE * (tempo - 1):METADE * tempo])
                for titulo in bans_do_tempo(bans, tempo)}
        sem = [titulo for titulo, valor in zip(SHEET_TITLES, valores) if valor == UNKNOWN]
        if sem and len(sem) == len(valores):
            motivo = (f'Bans não lidos: os {len(valores)} ficaram "?" porque não deu para saber em que lado começamos.'
                      if bans.found else f"Bans não lidos: nenhum dos {len(valores)} apareceu.")
            yield v.alerta("ban_nao_lido", match=m, leu=NAO_LIDO, motivo=motivo)
        elif sem:
            quase = [n for n in bans.notes if ", fica ?" in n]
            yield v.alerta("ban_nao_lido", match=m, leu=NAO_LIDO,
                           motivo=(f"Os bans de {_e(list(dict.fromkeys(t.rsplit(' ', 1)[0] for t in sem)))} não estão no vídeo: "
                                   "nenhum round desse tempo do mapa foi gravado. " if fora.issuperset(sem) else "") +
                                  f"Ban não lido: {len(sem)} de {len(valores)} ({_e(sem)})."
                                  + (f" {_frase('; '.join(quase))}" if quase else ""))
        poucas = [n for n in bans.notes if " em só " in n]
        if poucas:
            yield v.alerta("ban_poucas_leituras", match=m, motivo=_frase("Ban visto em poucas leituras: " + "; ".join(poucas)))


@conta("lado_nao_lido")
def _lado_nao_lido(v: Video):
    """O lado que a coluna Side não tem (``lados``), o que veio dos bans com o único placar que deu o lado dizendo o
    contrário, e os lados fora da ordem de 6 e 6: um alerta por mapa. A célula fica vazia: não há "?" de lado."""
    for m in v.maps:
        mostrados = lados(m)
        rs = v.rounds(m)[:2 * METADE]
        vazios = [r for r in rs if r.no_video and not mostrados[r.n - 1]]
        contra = [r for r in rs if r.ev.side_weak and mostrados[r.n - 1]
                  and NOME_DO_LADO.get(r.ev.side or "", mostrados[r.n - 1]) != mostrados[r.n - 1]]
        metades = [list(dict.fromkeys(s for s in mostrados[a:a + METADE] if s)) for a in (0, METADE)]
        partes = []
        if vazios:
            fraco = any(r.ev.side_weak for r in vazios)
            partes.append(f"Lado não lido {_nos_rounds(r.n for r in vazios)}"
                          + (" (só um placar deu o lado, e um só não vale)" if fraco else "") + ".")
        if contra:
            partes.append(f"O lado {_nos_rounds(r.n for r in contra)} veio da fase de bans, e o único placar que deu o lado "
                          "diz o contrário.")
        if len(metades[0]) > 1 or len(metades[1]) > 1 or set(metades[0]) & set(metades[1]):
            lidos = " | ".join(" ".join((s or "-")[:1] for s in mostrados[a:a + METADE]) for a in (0, METADE))
            partes.append(f"Os lados lidos não seguem a ordem de 6 e 6 ({lidos}).")
        if partes:
            dele = sorted({r.n for r in [*vazios, *contra]}) or [r.n for r in rs]
            filhos = [v.filho(r) for r in rs if r.n in dele]
            yield v.alerta("lado_nao_lido", match=m, motivo=" ".join(partes), filhos=filhos,
                           em=Ponto(filhos[0][1], filhos[0][2]) if filhos else None)


# As observações do round que dizem que o mapa pode não estar inteiro (``rounds``: a contagem que voltou sem o lobby
# no vídeo, e o mapa que ficou com rounds a mais ou a menos depois do remake)
NOTAS_DE_MAPA_INCOMPLETO = ("o mapa pode estar incompleto", "mapa ficou com")


@conta("mapa_incompleto")
def _mapa_incompleto(v: Video):
    """O mapa que não ficou com os 12 rounds, ou com a observação de mapa incompleto num round."""
    for m in v.maps:
        rs = v.rounds(m)
        notas = list(dict.fromkeys(n for r in rs for n in r.ev.notes if n.startswith(NOTAS_DE_MAPA_INCOMPLETO)))
        if not rs or (len(rs) == 2 * METADE and not notas):
            continue
        partes = [] if len(rs) == 2 * METADE else [
            f"{v.nome(m)} ficou com {len(rs)} round{'s' if len(rs) != 1 else ''}, e um mapa tem {2 * METADE}: pode estar "
            "incompleto."]
        partes += [_frase(n) for n in notas]
        ultimo = next((r for r in reversed(rs) if r.no_video and not r.ev.placeholder), rs[-1])
        yield v.alerta("mapa_incompleto", match=m, leu=f"{len(rs)} rounds", motivo=" ".join(partes), em=v.fim(ultimo))


# --- o vídeo inteiro ------------------------------------------------------------------------------

@conta("aviso_do_video")
def _aviso_do_video(v: Video):
    """O aviso do vídeo inteiro que a análise deu (``analyze.ScanStats.kills_note``): o vídeo abaixo de 1080p, o kill
    feed não achado, o jogador quase sem kill nem morte lida."""
    nota = (v.kills_note or "").strip()
    if nota:
        yield v.alerta("aviso_do_video", motivo=_frase(nota), em=v.mapa(v.maps[0]) if v.maps else None)


# No fim, com a tabela e o registro já definidos (o módulo importa este): as contas do grupo 4.
from . import conferencia_contas  # noqa: E402, F401
