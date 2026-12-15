"""Commercial rules. No imports from HTTP, persistence, or speech adapters."""
from typing import Literal

Product = Literal["essential", "azure", "200", "400", "800"]
PRICES = {"essential": 1499, "azure": 799, "200": 499, "400": 899, "800": 1699}
MONTHLY = 400_000
AZURE_PACK = 200_000
TOPUPS = {"200": 200_000, "400": 400_000, "800": 800_000}
WAVENET = (
    ("fr-FR-Wavenet-G", "Google WaveNet G", "fr-FR"),
    ("en-US-Wavenet-C", "Google WaveNet C", "en-US"),
    ("en-US-Wavenet-D", "Google WaveNet D", "en-US"),
)
AZURE = (
    ("fr-FR-HenriNeural", "Azure Henri", "fr-FR"),
    ("fr-FR-DeniseNeural", "Azure Denise", "fr-FR"),
    ("en-US-GuyNeural", "Azure Guy", "en-US"),
    ("en-US-JennyNeural", "Azure Jenny", "en-US"),
)
AZURE_IDS = frozenset(row[0] for row in AZURE)


def voice_budget(active: bool, characters: int, azure: int) -> float:
    """Prudent allowances before invoice reconciliation. No free tier assumed."""
    standard = max(MONTHLY if active else 0, characters - azure)
    return (5.50 * standard + 16 * azure) / 1_000_000


def allocate(characters: int, balances: list[tuple[int, int]]) -> list[list[int]]:
    """Allocate in priority order, without mutating balances on failure."""
    parts = []
    for key, available in balances:
        take = min(characters, available)
        if take:
            parts.append([key, take])
            characters -= take
        if not characters:
            return parts
    raise InsufficientCredit


class InsufficientCredit(Exception):
    pass


def count_preview(history: list[int], now: int) -> list[int]:
    """Bound unmetered samples even for readers who exceed their quota."""
    recent = [t for t in history if t > now - 30 * 86400]
    if sum(t > now - 3600 for t in recent) >= 10:
        raise ValueError("Limite de dix extraits par heure atteinte.")
    if len(recent) >= 30:
        raise ValueError("Limite de 30 nouveaux extraits sur 30 jours atteinte.")
    return recent + [now]
