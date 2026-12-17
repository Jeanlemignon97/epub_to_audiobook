"""Add optional word timings to an existing local recording without synthesis."""
import argparse
import json
import os
import subprocess
from pathlib import Path
from uuid import UUID

import imageio_ffmpeg

from . import db, storage
from .adapters.audio_timing import pauses
from .core.library import chapter, prefix
from .core.timing import by_word


def enrich(book_id, index, recognize):
    if (db.MODE != "local" or os.getenv("LISEO_POSTGRES") == "1"
            or os.getenv("LISEO_R2") == "1" or os.getenv("LISEO_SUPABASE_AUTH") == "1"):
        raise ValueError("Commande réservée à la bibliothèque personnelle locale.")
    with db.SessionLocal() as session:
        book = session.get(db.Book, book_id)
        if not book or not 0 <= index < len(book.chapters) or not book.chapters[index]["ready"]:
            raise ValueError("Piste introuvable.")
        part = chapter(book, index)
        if (part.get("timeline") or {}).get("method") == "words":
            return
        owner, folder = book.user_id, prefix(book)
    # No lock held during decoding or recognition. The original book and
    # narration are immutable, with a different filename for each new track.
    text = storage.texts(folder)[index]
    data = storage.read(folder + part["file"])
    voice = part.get("voice") or ""
    lang = "en" if "en-" in voice or voice == "local-en" else "fr"
    alignment = by_word(text, part["duration"], pauses(data), recognize(data, lang))
    with db.SessionLocal() as session:
        db.lock_account(session, owner)
        book = session.get(db.Book, book_id)
        if (not book or book.user_id != owner or index >= len(book.chapters)
                or book.chapters[index].get("file") != part["file"]):
            raise ValueError("La piste a changé pendant l’analyse.")
        chapters = list(book.chapters)
        chapters[index] = dict(chapters[index], timeline=alignment)
        book.chapters = chapters
        session.commit()
    return len(alignment["sentences"]), len(alignment["words"])


def transcribe(interpreter, data, lang):
    # Whisper runs in its own optional environment. No file or transcript is
    # retained and the helper receives no application or provider credentials.
    process = subprocess.run(
        [interpreter, str(Path(__file__).parent / "adapters" / "whisper_local.py"),
         imageio_ffmpeg.get_ffmpeg_exe(), lang], input=data, capture_output=True,
        env={k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR", "SYSTEMROOT") if k in os.environ},
        timeout=3600)
    if process.returncode:
        raise ValueError("Vérifiez l’installation locale de Whisper et le modèle multilingue base.")
    return json.loads(process.stdout)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("book", type=UUID)
    cli.add_argument("chapter", type=int, help="Premier chapitre = 1")
    cli.add_argument("--python", type=Path, required=True, help="Python avec openai-whisper")
    args = cli.parse_args()
    result = enrich(str(args.book), args.chapter - 1, lambda data, lang: transcribe(args.python, data, lang))
    print(f"{result[0]} phrases et titres, {result[1]} mots alignés." if result else "Piste déjà synchronisée.")
