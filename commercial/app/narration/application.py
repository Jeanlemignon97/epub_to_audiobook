"""Conversion use case shared by every client. Caller owns the transaction."""
from dataclasses import dataclass
from typing import Protocol

from .domain import AZURE_IDS


@dataclass(frozen=True)
class Chapter:
    voice: str | None
    characters: int


class ConversionPort(Protocol):
    def reserve_and_enqueue(self, voice: str, pending: list[int], characters: int,
                            *, azure: bool) -> None: ...


class AlreadyConverting(Exception):
    pass


def start_conversion(port: ConversionPort, chapters: list[Chapter], voice: str,
                     start: int, end: int, current: tuple[str, list[int]] | None):
    if not 0 <= start <= end < len(chapters):
        raise ValueError("Choisissez une plage de chapitres valide.")
    pending = [i for i in range(start, end + 1) if chapters[i].voice != voice]
    if current:
        if current == (voice, pending):
            return
        raise AlreadyConverting
    if pending:
        total = sum(chapters[i].characters for i in pending)
        port.reserve_and_enqueue(voice, pending, total, azure=voice in AZURE_IDS)
