"""A marca "scrim nova" de um vídeo (0.17.62): a caixinha da fila, guardada na pasta de resultados dele.

Pedido do analista (28/12): na frente de cada link, uma caixinha que ele marca se a partida ainda não está na planilha;
marcada, o envio para a oficial também põe os mapas na Homepage e, se preciso, usa um espaço novo na Dados das Taticas.

A marca fica num lugar só, um arquivo pequeno na pasta do vídeo (existe = marcada): o "Enviar uma pasta" não passa pela
fila, e o envio com a fila aberta também parte da pasta. Não é coluna da planilha do vídeo nem chave da configuração.
"""

from __future__ import annotations

from pathlib import Path

ARQUIVO = "scrim_nova.txt"
TEXTO = "scrim nova\n"                   # o arquivo só precisa existir; o texto é para quem o abrir


def gravar(pasta, marcada: bool) -> None:
    """Marca ou desmarca o vídeo dessa pasta de resultados. Desmarcar apaga o arquivo; pasta que não existe (o vídeo
    ainda não ficou pronto) não é criada para desmarcar."""
    path = Path(pasta) / ARQUIVO
    if marcada:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(TEXTO, encoding="utf-8")
    else:
        path.unlink(missing_ok=True)


def ler(pasta) -> bool:
    """O vídeo dessa pasta está marcado como scrim nova? Sem pasta (None) ou sem o arquivo, não."""
    return pasta is not None and (Path(pasta) / ARQUIVO).is_file()
