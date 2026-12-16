"""Progress for a bounded chapter. No provider text or audio leaves the adapter."""
from collections.abc import Callable, Iterable, Iterator

Progress = Callable[[int, int], None]


def track_parts(parts: Iterable[str], notify: Progress | None) -> Iterator[str]:
    if notify is None:
        yield from parts
        return
    # Each chapter is limited to 60,000 input characters. Weight uneven requests
    # by their length. Resume after yield only once the adapter accepted the audio.
    chunks = list(parts)
    total = sum(map(len, chunks))
    if not total:
        raise ValueError("Aucun texte à convertir.")
    done = 0
    notify(done, total)
    for chunk in chunks:
        yield chunk
        done += len(chunk)
        notify(done, total)


def estimate(completed: int, total: int, previous: int, elapsed: int) -> tuple[int, int | None]:
    """Reserve 100% for published audio. A zero ETA signals final encoding/storage."""
    percent = min(99, completed * 100 // total)
    if completed == total:
        return percent, 0
    if completed <= previous or elapsed <= 0:
        return percent, None
    return percent, max(1, elapsed * (total - completed) // (completed - previous))
