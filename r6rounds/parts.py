"""Subpastas do conjunto, de 4 em 4 vídeos (pedido do analista, 0.17.16).

A cada 4 vídeos prontos, uma pasta nova dentro da do conjunto (``junho/junho_parte_1``,
``junho_parte_2``...): ele manda cada uma assim que fica pronta, sem escolher vídeo por vídeo
numa pasta grande. Módulo leve (a janela usa sem carregar a análise)."""

from __future__ import annotations

import re
import shutil
import threading
from dataclasses import dataclass
from pathlib import Path

PART_SIZE = 4


def part_folder_name(set_name: str, number: int) -> str:
    """'junho', 2 -> 'junho_parte_2' (com o nome do conjunto: o zip da subpasta diz de onde veio)."""
    return f"{set_name}_parte_{number}"


def _part_number(set_name: str, folder_name: str) -> int | None:
    m = re.fullmatch(re.escape(f"{set_name}_parte_") + r"(\d+)", folder_name, re.I)
    return int(m.group(1)) if m else None


def without_part_folders(path: Path) -> Path:
    """O caminho sem as subpastas de conjunto (``junho/junho_parte_2/v`` -> ``junho/v``).

    A planilha geral põe os vídeos do mesmo dia na ordem desse caminho: a mesma ordem de
    antes das subpastas (pelo nome do vídeo), e não a ordem em que os vídeos ficaram prontos."""
    names = path.parts
    kept = names[:1] + tuple(name for parent, name in zip(names, names[1:]) if _part_number(parent, name) is None)
    return type(path)(*kept)


@dataclass(frozen=True)
class PartReady:
    """Uma subpasta do conjunto que ficou pronta (todos os vídeos dela terminaram)."""

    number: int
    folder: Path
    videos: int
    again: bool = False     # já tinha sido avisada; um vídeo dela foi analisado de novo


class SetParts:
    """As subpastas do conjunto, de ``PART_SIZE`` em ``PART_SIZE`` vídeos: ``<conjunto>_parte_1``, ``_parte_2``...

    O vídeo entra numa parte quando a análise dele termina (``place``, antes de gravar os
    arquivos), na ordem em que os vídeos ficam prontos e não na da fila: com dois vídeos
    analisados ao mesmo tempo, a parte 1 tem os 4 primeiros que terminarem. Vídeo que não chega
    a gravar os arquivos não ocupa lugar (``forget``: a pasta dele sai e a vaga vai para o
    próximo vídeo que ficar pronto, mesmo numa parte anterior à da vez). A parte fica pronta
    (``finished`` devolve ``PartReady`` uma vez só) quando os 4 vídeos dela terminaram, com
    gabarito e planilhas. No fim da fila (``close``) a última parte, mesmo com menos vídeos,
    também fica pronta, e a próxima fila do mesmo conjunto começa outra.

    O mesmo vídeo analisado de novo no conjunto volta para a pasta em que já estava; a parte
    dele, se já tinha sido avisada, é avisada de novo no fim da fila (``again``), com os
    vídeos todos terminados. Pode ser chamado por várias análises ao mesmo tempo."""

    def __init__(self, folder: Path, size: int = PART_SIZE):
        self.folder = Path(folder)
        self.size = max(1, size)
        self._lock = threading.Lock()
        self._number = self._last_on_disk()     # maior parte usada (0 = nenhuma ainda)
        self._members: dict[int, list[str]] = {}
        self._finished: dict[int, set[str]] = {}
        self._announced: set[int] = set()
        self._this_queue: set[int] = set()      # partes abertas nesta fila: recebem vídeo novo
        self._again: set[int] = set()           # partes já avisadas com vídeo analisado de novo
        self._redo: set[str] = set()            # vídeos já terminados sendo analisados de novo

    def part_dir(self, number: int) -> Path:
        return self.folder / part_folder_name(self.folder.name, number)

    def _last_on_disk(self) -> int:
        """Maior número de parte que já existe na pasta (para não misturar com uma parte antiga)."""
        found = [0]
        if self.folder.is_dir():
            for p in self.folder.iterdir():
                number = _part_number(self.folder.name, p.name)
                if number is not None and p.is_dir():
                    found.append(number)
        return max(found)

    def _find(self, video_folder: str) -> tuple[int, str] | None:
        """(parte, nome gravado) do vídeo, sem diferença de maiúsculas (como no Windows)."""
        key = video_folder.casefold()
        for number, names in self._members.items():
            for name in names:
                if name.casefold() == key:
                    return number, name
        return None

    def place(self, video_folder: str) -> Path:
        """A pasta do vídeo (``<conjunto>/<conjunto>_parte_N/<vídeo>``), já criada."""
        with self._lock:
            found = self._find(video_folder)
            if found is not None:
                number, video_folder = found
                new_part = False
            else:
                # a primeira parte desta fila com vaga (a vaga de um vídeo que deu erro é
                # ocupada pelo próximo que ficar pronto); sem vaga, uma parte nova
                open_parts = [n for n in sorted(self._this_queue)
                              if n not in self._announced and len(self._members.get(n, [])) < self.size]
                new_part = not open_parts
                number = self._number + 1 if new_part else open_parts[0]
            out = self.part_dir(number) / video_folder
            try:
                out.mkdir(parents=True, exist_ok=True)
            except BaseException:
                if new_part:
                    self._remove_if_empty(self.part_dir(number))
                raise
            if found is not None:
                key = video_folder.casefold()
                if key in self._finished.get(number, set()):
                    self._finished[number].discard(key)
                    self._redo.add(key)
                if number in self._announced:
                    self._announced.discard(number)
                    self._again.add(number)
            else:
                if new_part:
                    self._number = number
                    self._this_queue.add(number)
                self._members.setdefault(number, []).append(video_folder)
            return out

    def forget(self, out_dir: Path) -> None:
        """O vídeo deu erro ao gravar os arquivos: a pasta dele sai (com o que chegou a ser
        gravado) e o lugar dele fica livre. Vídeo que já tinha terminado antes (analisado de
        novo) continua na parte, com a pasta como ficou; a parte espera ele terminar."""
        with self._lock:
            found = self._find(out_dir.name)
            if found is None:
                return
            number, name = found
            key = name.casefold()
            if key in self._finished.get(number, set()) or key in self._redo:
                return
            self._members[number] = [x for x in self._members[number] if x.casefold() != key]
            if name.strip(". "):
                shutil.rmtree(self.part_dir(number) / name, ignore_errors=True)
            if not self._members[number]:
                self._remove_if_empty(self.part_dir(number))
                if number == self._number and number in self._this_queue:
                    # a parte nova ficou vazia: o número volta a ser o da próxima
                    del self._members[number]
                    self._this_queue.discard(number)
                    self._number -= 1

    def finished(self, out_dir: Path) -> PartReady | None:
        """O vídeo terminou (arquivos, gabarito, planilhas; ou deu erro depois de gravar os
        arquivos). Se a parte dele ficou completa, ela."""
        with self._lock:
            found = self._find(out_dir.name)
            if found is None:
                return None
            number, name = found
            self._finished.setdefault(number, set()).add(name.casefold())
            self._redo.discard(name.casefold())
            if number in self._again or len(self._members[number]) < self.size:
                return None
            return self._ready(number)

    def close(self) -> list[PartReady]:
        """Fim da fila: as partes que ainda não foram avisadas e têm todos os vídeos terminados
        (a última, com menos de ``size``; as já avisadas com vídeo analisado de novo) ficam
        prontas agora. A próxima fila começa uma parte nova."""
        with self._lock:
            ready = [r for n in sorted(self._members) if (r := self._ready(n)) is not None]
            self._this_queue.clear()
            return ready

    def _ready(self, number: int) -> PartReady | None:
        names = {x.casefold() for x in self._members.get(number, [])}
        if not names or number in self._announced or not names <= self._finished.get(number, set()):
            return None
        again = number in self._again
        self._announced.add(number)
        self._again.discard(number)
        return PartReady(number, self.part_dir(number), len(names), again)

    @staticmethod
    def _remove_if_empty(folder: Path) -> None:
        try:
            folder.rmdir()
        except OSError:
            pass
