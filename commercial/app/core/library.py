"""Private library use cases. HTTP and worker callers use the same rights and ledger."""
from dataclasses import dataclass
from hashlib import sha256
from typing import Callable
from uuid import uuid4

from ..narration.application import AlreadyConverting, Chapter, start_conversion
from ..narration.domain import AZURE_IDS, count_preview
from .errors import Failure
from .receipts import claim
from .ledger import Ledger
from .timing import estimate
from . import repair
from .scripture import french, preview_text, references
from .ports import Book, Objects, Reader, Speech, Store

MAX_UPLOAD = 32 * 1024 * 1024
LEASE = 900
PAGE_CHARACTERS = 720  # Legacy reading positions only. See web/src/pages.ts.


def uid():
    return str(uuid4())


def prefix(book):
    return f"{book.user_id}/{book.id}/"


def chapter(book, index):
    if not 0 <= index < len(book.chapters):
        raise Failure("missing", "Chapitre introuvable.")
    return book.chapters[index]


@dataclass(frozen=True)
class AudioTrack:
    objects: Objects
    key: str
    size: int

    def read(self, byte_range: tuple[int, int] | None = None) -> bytes:
        return self.objects.read(self.key, byte_range=byte_range)


@dataclass
class ConversionWriter:
    ledger: Ledger
    user: Reader
    book: Book

    def reserve_and_enqueue(self, voice, pending, characters, *, azure):
        job_id = uid()
        self.ledger.reserve(self.user, job_id, characters, azure=azure)
        self.ledger.store.enqueue(id=job_id, book_id=self.book.id, user_id=self.user.id,
                                  pending=pending, total=characters)
        self.book.voice, self.book.status, self.book.progress = voice, "queued", 0
        self.book.eta = self.book.error = None


@dataclass
class Library:
    store: Store
    objects: Objects
    speech: Speech
    parse: Callable
    clock: Callable
    clean: Callable
    wake: Callable | None = None

    def wake_pending(self, owner, books):
        if self.wake and any(b.status in {"queued", "running"} for b in books):
            self.wake(owner)

    def active(self, user):
        if user.expires_at <= self.clock():
            raise Failure("payment", "Abonnement inactif.")

    def book(self, user, ident):
        book = self.store.find(user.id, ident)
        if not book:
            raise Failure("missing", "Livre introuvable.")
        return book

    def voices(self):
        return self.speech.voices()

    def check_voice(self, voice):
        if not any(item["id"] == voice for item in self.voices()):
            raise Failure("invalid", "Voix indisponible.")

    def preferences(self, user, values):
        self.store.lock(user.id).prefs = values
        self.store.commit()

    def list_books(self, user):
        books = self.store.library(user.id)
        self.wake_pending(user.id, books)
        return books

    def _legacy_match(self, user, parsed):
        # Older books have no EPUB on disk. Check all retained content before
        # associating a source hash. Never merge by title or filename alone.
        candidates = self.store.unindexed(user.id, parsed["title"], parsed["author"])
        for book in candidates:
            if book.cover != bool(parsed["cover"]):
                continue
            if [c["title"] for c in book.chapters] != [c["title"] for c in parsed["chapters"]]:
                continue
            try:
                if self.objects.texts(prefix(book)) != [c["text"] for c in parsed["chapters"]]:
                    continue
                if book.cover and self.objects.read(prefix(book) + "cover.jpg") != parsed["cover"]:
                    continue
            except Exception:
                raise Failure("unavailable", "Impossible de vérifier le livre existant.") from None
            return book.id
        return None

    def _reuse_upload(self, user, key, data, digest, legacy_id=None):
        user = self.store.lock(user.id)
        self.active(user)
        receipt, replay = claim(self.store, self.clock(), user, key, "upload", data)
        if replay:
            return self.book(user, receipt.result)
        book = self.store.imported(user.id, digest)
        if not book and legacy_id:
            candidate = self.store.find(user.id, legacy_id)
            if candidate and candidate.source_sha256 is None:
                candidate.source_sha256 = digest
                book = candidate
        if not book:
            self.store.rollback()
            return None
        # Re-import of the same EPUB can enrich old records without creating a
        # second book or invalidating the audio. Check the exact text first.
        if any("print_pages" not in c for c in book.chapters):
            try:
                source = self.parse(data)["chapters"]
                if self.objects.texts(prefix(book)) == [c["text"] for c in source]:
                    book.chapters = [dict(old, print_pages=new.get("print_pages", []))
                                     for old, new in zip(book.chapters, source, strict=True)]
            except (ValueError, Failure, OSError):
                pass  # A failed optional upgrade must not break an existing read.
        receipt.result = book.id
        self.store.commit()
        return book

    def upload(self, user, key, data):
        self.active(user)
        if len(data) > MAX_UPLOAD:
            raise Failure("large", "Le fichier dépasse 32 Mio.")
        # The definitive check is under lock at publication. Parsing and object
        # storage run without holding a database write lock.
        digest = sha256(data).hexdigest()
        if self.store.exists(user, key) or self.store.imported(user.id, digest):
            existing = self._reuse_upload(user, key, data, digest)
            if existing:
                return existing
        try:
            parsed = self.parse(data)
        except ValueError as exc:
            raise Failure("invalid", str(exc)) from None
        legacy_id = self._legacy_match(user, parsed)
        if legacy_id:
            self.store.rollback()  # Re-read the candidate under the account lock.
            existing = self._reuse_upload(user, key, data, digest, legacy_id)
            if existing:
                return existing
        ident = uid()
        path = f"{user.id}/{ident}/"
        self.store.stage(path, self.clock() + LEASE)
        self.store.commit()
        try:
            size = self.objects.write_texts(path, [c["text"] for c in parsed["chapters"]])
            cover = parsed["cover"]
            if cover:
                self.objects.put(path + "cover.jpg", cover, "image/jpeg")
            user = self.store.lock(user.id)
            self.active(user)
            receipt, replay = claim(self.store, self.clock(), user, key, "upload", data)
            # Two tabs or devices can send the same EPUB with different keys.
            existing = self.book(user, receipt.result) if replay else self.store.imported(user.id, digest)
            if existing:
                receipt.result = existing.id
                self.store.discard(path)
                self.store.commit()
                self.clean()
                return existing
            receipt.result = ident
            book = self.store.add_book(
                id=ident, user_id=user.id, source_sha256=digest,
                title=parsed["title"], author=parsed["author"],
                size=size + len(cover or b""), cover=bool(cover), chapters=[
                    dict(title=c["title"], characters=len(c["text"]), duration=0, ready=False,
                         print_pages=c.get("print_pages", []))
                    for c in parsed["chapters"]])
            self.store.publish(path, self.clock())
            self.store.commit()
            return book
        except Exception as exc:
            self.store.rollback()
            self.store.discard(path)
            self.store.commit()
            self.clean()
            if isinstance(exc, Failure):
                raise
            raise Failure("unavailable", "Enregistrement impossible.") from None

    def remove(self, user, ident):
        user = self.store.lock(user.id)
        Ledger(self.store, self.clock).remove(user, self.book(user, ident))
        self.store.commit()
        self.clean()

    def save(self, user, ident, changes):
        user = self.store.lock(user.id)
        self.active(user)
        book = self.book(user, ident)
        reading = "chapter" in changes
        if reading:
            pages = sum(max(1, (c["characters"] + PAGE_CHARACTERS - 1) // PAGE_CHARACTERS)
                        for c in book.chapters)
            length = sum(c["characters"] for c in book.chapters)
            for position in [changes, *changes["bookmarks"]]:
                if position.get("anchor", 0) >= length:
                    raise Failure("invalid", "Passage hors du livre.")
                chapter(book, position["chapter"])
                if position.get("page", 1) > pages:
                    raise Failure("invalid", "Page hors du livre.")
        updated = {**book.state, **changes}
        if reading and "page" not in changes:
            updated.pop("page", None)
        if reading and "anchor" not in changes:
            updated.pop("anchor", None)
        if updated != book.state:
            if reading:
                book.last_read = self.clock()
            book.state = updated
        self.store.commit()
        return book

    def text(self, user, ident, index):
        self.active(user)
        book = self.book(user, ident)
        part = chapter(book, index)
        text = self.objects.texts(prefix(book))[index]
        if not part["ready"]:
            return {"text": text}
        timeline = part.get("timeline") or estimate(text, part["duration"])
        return {"text": text, "timeline": timeline}

    def cover(self, user, ident):
        self.active(user)
        book = self.book(user, ident)
        if not book.cover:
            raise Failure("missing", "Couverture absente.")
        return self.objects.read(prefix(book) + "cover.jpg")

    def audio(self, user, ident, index) -> AudioTrack:
        self.active(user)
        book = self.book(user, ident)
        part = chapter(book, index)
        if not part["ready"]:
            raise Failure("missing", "Audio indisponible.")
        return AudioTrack(self.objects, prefix(book) + part["file"], part["size"])

    def preview(self, user, ident, key, voice, index):
        user = self.store.lock(user.id)
        self.active(user)
        book = self.book(user, ident)
        receipt, replay = claim(self.store, self.clock(), user, key, "preview/" + ident,
                                dict(chapter=index, voice=voice))
        if replay:
            if receipt.result == "failed":
                raise Failure("preview", "Extrait indisponible. Demandez un nouvel extrait.")
            return self.objects.read(prefix(book) + receipt.result)
        self.check_voice(voice)
        chapter(book, index)
        azure = voice in AZURE_IDS
        ts = self.clock()
        if azure and not Ledger(self.store, self.clock).azure_balance(user, ts):
            raise Failure("payment", "Un solde Azure est nécessaire pour cet extrait.")
        try:
            user.previews = count_preview(user.previews, ts)
        except ValueError as exc:
            raise Failure("limited", str(exc)) from None
        filename = "sample-" + uid() + ".mp3"
        path = prefix(book) + filename
        self.store.stage(path, receipt.expires)
        self.store.commit()
        try:
            excerpt = preview_text(self.objects.texts(prefix(book))[index], voice)
            raw = self.speech.synthesize(excerpt, voice)
            self.objects.put(path, raw, "audio/mpeg")
        except Exception as exc:
            receipt.result = "failed"
            self.store.commit()
            detail = str(exc) if isinstance(exc, Failure) else "Extrait indisponible. Demandez un nouvel extrait."
            raise Failure("preview", detail) from None
        user = self.store.lock(user.id)
        receipt.result = filename
        self.store.generation(user.id, len(excerpt), azure)
        if not self.store.find(user.id, ident):
            self.store.discard(path)
            self.store.commit()
            self.clean()
            raise Failure("missing", "Livre introuvable.")
        self.store.commit()
        self.active(user)
        return raw

    def convert(self, user, ident, key, voice, start, end):
        user = self.store.lock(user.id)
        self.active(user)
        book = self.book(user, ident)
        receipt, replay = claim(self.store, self.clock(), user, key, "convert/" + ident,
                                dict(voice=voice, start=start, end=end))
        if replay:
            self.wake_pending(user.id, [book])
            return book
        self.check_voice(voice)
        job = self.store.job(ident)
        try:
            start_conversion(
                ConversionWriter(Ledger(self.store, self.clock), user, book),
                [Chapter(c.get("voice"), c["characters"]) for c in book.chapters],
                voice, start, end, (book.voice, job.pending) if job else None,
            )
        except AlreadyConverting:
            raise Failure("conflict", "Conversion déjà en cours.") from None
        except ValueError as exc:
            raise Failure("invalid", str(exc)) from None
        receipt.result = book.id
        self.store.commit()
        self.wake_pending(user.id, [book])
        return book

    def _repair_plan(self, book, index):
        part = chapter(book, index)
        if not part["ready"]:
            raise Failure("missing", "Ce chapitre n’a pas encore de piste.")
        info = part.get("repair")
        if info:
            state = "corrected" if info["corrected"] else "original"
            return dict(state=state, revision=repair.signature(part, []),
                        count=info["count"], skipped=info["skipped"], characters=0), []
        voice = part.get("voice") or ""
        summary = dict(state="unsupported", revision="", count=0, skipped=0, characters=0)
        if not french(voice) or voice not in {v["id"] for v in self.voices()}:
            return summary, []
        if part.get("pronunciation"):
            return dict(summary, state="current"), []
        text = self.objects.texts(prefix(book))[index]
        total = sum(1 for _ in references(text))
        if not total:
            return dict(summary, state="none"), []
        if (part.get("timeline") or {}).get("method") not in {"words", "pauses"}:
            return dict(summary, state="unsafe", skipped=total), []
        audio = self.objects.read(prefix(book) + part["file"])
        cuts = repair.plan(text, part, self.speech.pauses(audio))
        count = sum(c.count for c in cuts)
        return dict(state="available" if cuts else "unsafe", revision=repair.signature(part, cuts),
                    count=count, skipped=total-count,
                    characters=sum(map(len, repair.snippets(text, cuts)))), cuts

    def repair_quote(self, user, ident, index):
        self.active(user)
        return self._repair_plan(self.book(user, ident), index)[0]

    def repair_audio(self, user, ident, index, side):
        self.active(user)
        book = self.book(user, ident)
        info = chapter(book, index).get("repair")
        if not info or side not in ("before", "after"):
            raise Failure("missing", "Comparaison indisponible.")
        fragment = info[side]
        return AudioTrack(self.objects, prefix(book) + fragment["file"], fragment["size"])

    def repair_chapter(self, user, ident, index, key, revision, action):
        user = self.store.lock(user.id)
        self.active(user)
        book = self.book(user, ident)
        part = chapter(book, index)
        receipt, replay = claim(self.store, self.clock(), user, key, "repair/" + ident,
                                dict(index=index, revision=revision, action=action))
        if replay:
            self.wake_pending(user.id, [book])
            return book
        job = self.store.job(ident)
        if job:
            pending = job.pending[0]
            if not (action == "correct" and isinstance(pending, dict)
                    and pending["chapter"] == index and pending["revision"] == revision):
                raise Failure("conflict", "Un traitement est déjà en cours pour ce livre.")
        elif action in ("restore", "apply"):
            info = part.get("repair")
            if not info or repair.signature(part, []) != revision:
                raise Failure("conflict", "La piste a changé. Actualisez la comparaison.")
            if info["corrected"] != (action == "apply"):
                repair.swap(book, index)
        elif action == "correct":
            quote, cuts = self._repair_plan(book, index)
            if not cuts or revision != quote["revision"]:
                raise Failure("conflict", "La piste a changé. Relancez l’analyse.")
            job_id, amount = uid(), quote["characters"]
            Ledger(self.store, self.clock).reserve(user, job_id, amount, azure=part["voice"] in AZURE_IDS)
            task = dict(chapter=index, revision=revision, cuts=cuts, skipped=quote["skipped"])
            self.store.enqueue(id=job_id, book_id=ident, user_id=user.id, total=amount, pending=[task])
            book.status, book.progress, book.error, book.eta = "queued", 0, None, None
        else:
            raise Failure("invalid", "Action inconnue.")
        receipt.result = book.id
        self.store.commit()
        self.wake_pending(user.id, [book])
        return book
