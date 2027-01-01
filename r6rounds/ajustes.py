"""O ``ajustes.txt``: a lista de modelos da IA do Google que o analista pode trocar sem mexer no programa (0.17.75).

Fica na pasta de configuração deste PC e é aberto pelo botão "Ajustar modelos..." (``gui_ia``). Nasce com ``modelos = padrão``: a lista
é a do programa, e continua sendo quando uma atualização a troca. Sem o arquivo, também.

Arquivo com erro nunca para nada: vale a lista do programa inteira, e ``Ajustes.problema`` diz o que corrigir. O programa nunca escreve
por cima de um arquivo que já existe.
"""

from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

ARQUIVO = "ajustes.txt"
PADRAO = "padrão"
MAXIMO = 8                               # modelos na lista (cada um que falha pode custar um pedido)
GRANDE = 100_000                         # bytes: daí para cima não é o arquivo de ajustes

MODELO = """# Ajustes do R6 Rounds neste PC.
# As linhas que começam com # são só explicação: o programa não lê.
#
# MODELOS DA IA DO GOOGLE
# "modelos = padrão" usa a lista do próprio programa. Deixe assim enquanto estiver funcionando.
# Lista do programa na versão em que este arquivo nasceu ({versao}):
#   {lista}
#
# Para trocar ou mudar a ordem, escreva os nomes separados por vírgula. O primeiro é o preferido:
#   modelos = gemini-nome-novo, gemini-outro-nome
# Para pôr um na frente e manter os do programa depois:
#   modelos = gemini-nome-novo, padrão
#
# Depois de mudar: salve (Ctrl+S), volte ao programa e clique em "Testar chave". Ele confere os nomes, sem gastar a cota.
# Vale a partir da próxima análise. Se houver erro aqui, o programa avisa e usa a lista dele.
# Nunca ligue o faturamento ("billing") no Google: sem ele não há como cobrar.

modelos = padrão
"""


@dataclass(frozen=True)
class Ajustes:
    modelos: tuple[str, ...]
    problema: str = ""                   # o que está errado no arquivo, pronto para mostrar (e a lista é a do programa)


def caminho() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    return Path(base) / "R6 Rounds" / ARQUIVO


def _texto(dados: bytes) -> str:
    """O Bloco de Notas salva em UTF-8 (com ou sem a marca do começo), ANSI ou UTF-16."""
    if dados[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return dados.decode("utf-16")
    try:
        return dados.decode("utf-8-sig")
    except UnicodeDecodeError:
        return dados.decode("cp1252", "replace")


def _limpo(texto: str) -> str:
    """Sem o que vem junto ao copiar de um site e não se vê (espaço sem largura, hífen especial, acento separado da letra)."""
    return re.sub(r"[\u2010-\u2015\u2212]", "-", re.sub(r"[\u00ad\u200b-\u200f\u2060\ufeff]", "", unicodedata.normalize("NFC", texto)))


def _nomes(texto: str) -> list[str] | None:
    """O que está escrito em "modelos", também em várias linhas; None sem essa linha. ``ValueError`` com a frase do erro."""
    achado = None
    for numero, linha in enumerate(texto.splitlines(), start=1):
        linha = linha.split("#", 1)[0].strip()
        if not linha:
            continue
        nome, igual, valor = linha.partition("=")
        if igual:
            if nome.strip().casefold() not in ("modelos", "modelo"):
                raise ValueError(f'não conheço "{nome.strip()[:40]}" (linha {numero}); a linha certa começa com "modelos ="')
            if achado is not None:
                raise ValueError(f'há duas linhas "modelos =" (a segunda é a linha {numero}); deixe só uma')
            achado = []
        elif achado is None:
            raise ValueError(f'a linha {numero} não tem "modelos ="')
        else:
            valor = linha                # (a lista continua na linha de baixo)
        achado += [p for p in re.split(r"[,;]", valor) if p.strip()]
    return achado


def entender(texto: str, padrao: tuple[str, ...], recusados=frozenset()) -> Ajustes:
    """A lista escrita em ``texto``; com qualquer erro, ``padrao`` inteira e o que corrigir."""
    try:
        lista: list[str] = []
        for escrito in _nomes(_limpo(texto)) or [PADRAO]:
            if re.match(r"[\s\"'“”‘’]*(AIza|AQ\.)", escrito):       # (a frase do erro vai para o registro e a planilha: sem a chave)
                raise ValueError("há uma chave do Google no lugar do nome de um modelo; apague ela daí e cole na caixinha do programa")
            nome = escrito.strip().strip("\"'“”‘’").strip().lower().removeprefix("models/")
            if nome in (PADRAO, "padrao"):
                lista += padrao
            elif not re.fullmatch(r"[a-z][a-z0-9]*(?:[-.][a-z0-9]+)+", nome) or len(nome) > 80:
                raise ValueError(f'"{escrito.strip()[:60]}" não parece nome de modelo (ex.: {padrao[0]}), ou faltou uma vírgula')
            elif nome in recusados:
                raise ValueError(f'o modelo "{nome}" já foi medido e erra demais: tire ele da lista')
            else:
                lista.append(nome)
        lista = list(dict.fromkeys(lista))
        if len(lista) > MAXIMO:
            raise ValueError(f"há {len(lista)} modelos, e o máximo é {MAXIMO}")
        return Ajustes(tuple(lista))
    except ValueError as erro:
        # (a frase vai para a planilha: um caractere de controle copiado do arquivo a deixaria sem abrir)
        frase = "".join(c if c.isprintable() else "?" for c in str(erro))
        return Ajustes(tuple(padrao), f"O {ARQUIVO} tem um erro: {frase}. Até corrigir, vale a lista do programa.")


def ler(padrao: tuple[str, ...], recusados=frozenset()) -> Ajustes:
    """Os ajustes deste PC. Nunca levanta."""
    try:
        with caminho().open("rb") as aberto:
            dados = aberto.read(GRANDE + 1)
        if len(dados) > GRANDE:
            return Ajustes(tuple(padrao), f"O {ARQUIVO} está grande demais para ser o arquivo certo. Até corrigir, vale a lista do programa.")
        texto = _texto(dados)
    except FileNotFoundError:
        return Ajustes(tuple(padrao))
    except (OSError, UnicodeError):
        return Ajustes(tuple(padrao), f"Não consegui ler o {ARQUIVO} agora. Por enquanto vale a lista do programa.")
    return entender(texto, padrao, recusados)


def criar(padrao: tuple[str, ...], versao: str) -> Path:
    """O arquivo, criado com a explicação se ainda não existe (o que já existe não muda). ``OSError`` se não deu."""
    arquivo = caminho()
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    try:
        # (com a marca do começo e a quebra de linha do Windows: qualquer Bloco de Notas mostra os acentos certos)
        with arquivo.open("x", encoding="utf-8-sig", newline="\r\n") as novo:
            novo.write(MODELO.format(versao=versao, lista=", ".join(padrao)))
    except FileExistsError:
        pass
    return arquivo
