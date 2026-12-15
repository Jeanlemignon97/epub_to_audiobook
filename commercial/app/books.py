"""Private library and account-serialized, per-chapter conversion queue."""
import hmac
import json
import logging
import os
import re
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, delete, func, select
from sqlalchemy.orm import Session

from . import billing, media, receipts, storage
from .narration.application import AlreadyConverting, Chapter as ChapterInput, start_conversion
from .narration.domain import AZURE_IDS, count_preview
from .narration.sql import ConversionWriter
from .auth import current, media_reader
from .db import (MODE, Account, Book as Record, Cleanup, Generation, Job, SessionLocal,
                 VoiceCost, get_db, lock_account, now, uid)

router = APIRouter()
DB = Annotated[Session, Depends(get_db)]
Reader = Annotated[Account, Depends(current)]
MediaReader = Annotated[Account, Depends(media_reader)]
MAX_UPLOAD = 32 * 1024 * 1024
LEASE = 900
log = logging.getLogger(__name__)


class Preferences(BaseModel):
    speed: float = Field(ge=0.5, le=3)
    font: float = Field(ge=10, le=48)
    theme: Literal["light", "dark"]


class Bookmark(BaseModel):
    chapter: int = Field(ge=0)
    position: float = Field(ge=0, allow_inf_nan=False)


class Reading(Bookmark):
    bookmarks: list[Bookmark] = Field(max_length=1000)


class Favorite(BaseModel):
    favorite: bool


class State(Reading):
    favorite: bool


class Voice(BaseModel):
    id: str
    label: str
    lang: str
    requires_azure: bool


class Preview(BaseModel):
    chapter: int = Field(ge=0)
    voice: str


class Convert(BaseModel):
    voice: str
    start: int = Field(ge=0)
    end: int = Field(ge=0)


class Chapter(BaseModel):
    title: str
    characters: int
    duration: float
    ready: bool
    voice: str | None = None


class Book(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    title: str
    author: str
    cover: bool
    status: Literal["draft", "queued", "running", "ready", "failed"]
    error: str | None
    progress: int
    eta: int | None
    voice: str | None
    chapters: list[Chapter]
    state: State


class Text(BaseModel):
    text: str


def _binary(mime):
    return {"content": {mime: {"schema": {"type": "string", "format": "binary"}}}}


MP3 = _binary("audio/mpeg")


def _active(user):
    if user.expires_at <= now():
        raise HTTPException(402, "Abonnement inactif.")


def _book(db, user, id):
    book = db.scalar(select(Record).filter_by(id=id, user_id=user.id))
    if not book:
        raise HTTPException(404, "Livre introuvable.")
    return book


def _chapter(book, index):
    if not 0 <= index < len(book.chapters):
        raise HTTPException(404, "Chapitre introuvable.")
    return book.chapters[index]


def _prefix(book):
    return f"{book.user_id}/{book.id}/"


def _texts(book):
    return json.loads(storage.read(_prefix(book) + "texts.json"))


def _check_voice(voice):
    if not any(item["id"] == voice for item in media.voices()):
        raise HTTPException(422, "Voix indisponible.")


def _clean():
    # Object names are unique and never reused. Committed removals are retryable.
    with SessionLocal() as db:
        tasks = db.scalars(select(Cleanup).where(Cleanup.due <= now())
                           .order_by(Cleanup.due).limit(50).with_for_update(skip_locked=True))
        for task in tasks:
            try:
                if task.key.endswith("/"):
                    storage.delete_prefix(task.key)
                else:
                    storage.delete(task.key)
            except Exception:
                task.due = now() + 60
                log.warning("Storage removal delayed")
            else:
                db.delete(task)
        db.commit()


def _publish(db, staged):
    # A worker may have reclaimed an expired staging record while the PUT was in flight.
    claimed = db.execute(delete(Cleanup).where(Cleanup.key == staged.key,
                                                Cleanup.due > now()))
    if claimed.rowcount != 1:
        raise HTTPException(503, "Enregistrement expiré.")


@router.put("/preferences")
def preferences(data: Preferences, db: DB, user: Reader) -> Preferences:
    lock_account(db, user.id).prefs = data.model_dump()
    db.commit()
    return data


@router.get("/voices")
def voices(user: Reader) -> list[Voice]:
    return media.voices()


@router.get("/books")
def library(db: DB, user: Reader) -> list[Book]:
    return db.scalars(select(Record).filter_by(user_id=user.id)
                      .order_by(Record.last_read.desc(), Record.id)).all()


@router.get("/books/{id}")
def details(id: str, db: DB, user: Reader) -> Book:
    return _book(db, user, id)


@router.post("/books")
def upload(file: UploadFile, db: DB, user: Reader, key: receipts.Key) -> Book:
    _active(user)
    data = file.file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "Le fichier dépasse 32 Mio.")
    # Fast replay before parsing. The authoritative check happens under lock
    # at publication because storage writes are intentionally outside the lock.
    if db.get(receipts.Receipt, (user.id, str(key))):
        user = lock_account(db, user.id)
        receipt, replay = receipts.claim(db, user, key, "upload", data)
        if replay:
            return _book(db, user, receipt.result)
        db.rollback()
    try:
        parsed = media.parse_epub(data)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    chapters = parsed["chapters"]
    raw = json.dumps([c["text"] for c in chapters], ensure_ascii=False).encode()
    cover = parsed["cover"]
    book = Record(id=uid(), user_id=user.id, title=parsed["title"], author=parsed["author"],
                  size=len(raw) + len(cover or b""), cover=bool(cover), chapters=[
                      dict(title=c["title"], characters=len(c["text"]), duration=0, ready=False)
                      for c in chapters])
    prefix = _prefix(book)
    staged = Cleanup(key=prefix, due=now() + LEASE)
    db.add(staged)
    db.commit()
    try:
        storage.put(prefix + "texts.json", raw, "application/json")
        if cover:
            storage.put(prefix + "cover.jpg", cover, "image/jpeg")
        user = lock_account(db, user.id)
        _active(user)
        receipt, replay = receipts.claim(db, user, key, "upload", data)
        if replay:
            staged.due = now()
            db.commit()
            _clean()
            return _book(db, user, receipt.result)
        receipt.result = book.id
        db.add(book)
        _publish(db, staged)
        db.commit()
    except Exception as exc:
        db.rollback()
        pending = db.get(Cleanup, prefix)
        if pending:
            pending.due = now()
            db.commit()
            _clean()
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(503, "Enregistrement impossible.") from None
    return book


def _remove(db, user, book):
    job = db.scalar(select(Job).filter_by(book_id=book.id))
    if job:
        billing.settle(db, user, job.id, job.used)
        db.delete(job)
        db.flush()
    db.add(Cleanup(key=_prefix(book)))
    db.delete(book)


def purge_user(db, user):
    for book in db.scalars(select(Record).filter_by(user_id=user.id)).all():
        _remove(db, user, book)


@router.delete("/books/{id}", status_code=204)
def remove(id: str, db: DB, user: Reader):
    user = lock_account(db, user.id)
    _remove(db, user, _book(db, user, id))
    db.commit()
    _clean()


@router.put("/books/{id}/favorite")
def set_favorite(id: str, data: Favorite, db: DB, user: Reader) -> Book:
    user = lock_account(db, user.id)
    _active(user)
    book = _book(db, user, id)
    book.state = {**book.state, "favorite": data.favorite}
    db.commit()
    return book


@router.put("/books/{id}/state")
def save_state(id: str, data: State, db: DB, user: Reader) -> Book:
    return save_reading(id, data, db, user)


@router.put("/books/{id}/reading")
def save_reading(id: str, data: Reading, db: DB, user: Reader) -> Book:
    user = lock_account(db, user.id)
    _active(user)
    book = _book(db, user, id)
    for position in [data, *data.bookmarks]:
        _chapter(book, position.chapter)
    updated = {**book.state, **data.model_dump()}
    if updated != book.state:
        book.last_read = now()
        book.state = updated
    db.commit()
    return book


@router.get("/books/{id}/chapters/{index}/text")
def text(id: str, index: int, db: DB, user: Reader) -> Text:
    _active(user)
    book = _book(db, user, id)
    _chapter(book, index)
    return Text(text=_texts(book)[index])


@router.get("/books/{id}/cover", response_class=Response, responses={200: _binary("image/jpeg")})
def cover(id: str, db: DB, user: MediaReader):
    _active(user)
    book = _book(db, user, id)
    if not book.cover:
        raise HTTPException(404, "Couverture absente.")
    return Response(storage.read(_prefix(book) + "cover.jpg"), media_type="image/jpeg")


def _audio_object(db, user, id, index):
    _active(user)
    book = _book(db, user, id)
    chapter = _chapter(book, index)
    if not chapter["ready"]:
        raise HTTPException(404, "Audio indisponible.")
    return {"key": _prefix(book) + chapter["file"], "size": chapter["size"]}


@router.get("/books/{id}/chapters/{index}/media-object", include_in_schema=False)
def media_object(id: str, index: int, db: DB, user: MediaReader,
                 key: str = Header("", alias="X-Worker-Key")):
    secret = os.getenv("WORKER_KEY", "")
    if MODE != "cloud" or len(secret) < 32 or not hmac.compare_digest(secret.encode(), key.encode()):
        raise HTTPException(403, "Accès réservé.")
    return _audio_object(db, user, id, index)


@router.get("/books/{id}/chapters/{index}/audio", response_class=Response,
            responses={200: MP3, 206: MP3, 416: {"description": "Plage invalide"}})
def audio(id: str, index: int, db: DB, user: MediaReader,
          byte_range: str | None = Header(None, alias="Range")):
    raw = storage.read(_audio_object(db, user, id, index)["key"])
    headers = {"Accept-Ranges": "bytes"}
    if not byte_range:
        return Response(raw, media_type="audio/mpeg", headers=headers)
    size = len(raw)
    match = re.fullmatch(r"bytes=([0-9]{0,20})-([0-9]{0,20})", byte_range)
    start, end = match.groups() if match else ("", "")
    if start:
        first, last = int(start), min(int(end) if end else size - 1, size - 1)
    else:
        first, last = max(0, size - int(end or 0)), size - 1
    if first > last:
        headers["Content-Range"] = f"bytes */{size}"
        return Response(status_code=416, headers=headers)
    headers["Content-Range"] = f"bytes {first}-{last}/{size}"
    return Response(raw[first:last + 1], 206, headers, media_type="audio/mpeg")


def _preview_error(voice):
    detail = ("Microsoft Edge est indisponible. Vérifiez Internet et réessayez."
              if voice.startswith("edge-") else "Extrait indisponible. Demandez un nouvel extrait.")
    return HTTPException(503, detail, headers={"Idempotency-Status": "failed"})


@router.post("/books/{id}/preview", response_class=Response, responses={200: MP3})
def preview(id: str, data: Preview, db: DB, user: Reader, key: receipts.Key):
    user = lock_account(db, user.id)
    _active(user)
    book = _book(db, user, id)
    receipt, replay = receipts.claim(db, user, key, "preview/" + id, data.model_dump())
    if replay:
        if receipt.result == "failed":
            raise _preview_error(data.voice)
        return Response(storage.read(_prefix(book) + receipt.result), media_type="audio/mpeg")
    _check_voice(data.voice)
    _chapter(book, data.chapter)
    azure = data.voice in AZURE_IDS
    ts = now()
    if azure and not billing.azure_balance(db, user, ts):
        raise HTTPException(402, "Un solde Azure est nécessaire pour cet extrait.")
    try:
        user.previews = count_preview(user.previews, ts)
    except ValueError as exc:
        raise HTTPException(429, str(exc)) from None
    filename = "sample-" + uid() + ".mp3"
    path = _prefix(book) + filename
    # Claim before calling TTS. Release the account lock during synthesis.
    db.add(Cleanup(key=path, due=receipt.expires))
    db.commit()
    try:
        excerpt = _texts(book)[data.chapter][:430]
        raw = media.synthesize(excerpt, data.voice)
        storage.put(path, raw, "audio/mpeg")
    except Exception:
        receipt.result = "failed"
        db.commit()
        raise _preview_error(data.voice) from None
    user = lock_account(db, user.id)
    receipt.result = filename
    db.add(Generation(user_id=user.id, characters=len(excerpt), azure=azure))
    # A deletion may have overtaken the upload. Remove the orphan promptly.
    if not db.scalar(select(Record.id).filter_by(id=id, user_id=user.id)):
        db.get(Cleanup, path).due = now()
        db.commit()
        _clean()
        raise HTTPException(404, "Livre introuvable.")
    db.commit()
    _active(user)
    return Response(raw, media_type="audio/mpeg")


@router.post("/books/{id}/convert")
def convert(id: str, data: Convert, db: DB, user: Reader, key: receipts.Key) -> Book:
    user = lock_account(db, user.id)
    _active(user)
    book = _book(db, user, id)
    receipt, replay = receipts.claim(db, user, key, "convert/" + id, data.model_dump())
    if replay:
        return book
    _check_voice(data.voice)
    job = db.scalar(select(Job).filter_by(book_id=id))
    try:
        start_conversion(
            ConversionWriter(db, user, book),
            [ChapterInput(c.get("voice"), c["characters"]) for c in book.chapters],
            data.voice, data.start, data.end, (book.voice, job.pending) if job else None,
        )
    except AlreadyConverting:
        raise HTTPException(409, "Conversion déjà en cours.") from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    receipt.result = book.id
    db.commit()
    return book


def usage(db, since: int):
    generated = db.execute(select(
        Generation.user_id, func.sum(Generation.characters),
        func.sum(case((Generation.azure, Generation.characters), else_=0)),
    ).where(Generation.created >= since).group_by(Generation.user_id)).all()
    chars = {owner: total for owner, total, _ in generated}
    azure = {owner: n for owner, _, n in generated}
    sizes = dict(db.execute(select(Record.user_id, func.sum(Record.size))
                            .group_by(Record.user_id)).all())
    month = datetime.fromtimestamp(since, UTC).strftime("%Y-%m")
    costs = {owner: micros / 1_000_000 for owner, micros in db.execute(
        select(VoiceCost.user_id, VoiceCost.micros).filter_by(month=month))}
    return [dict(user_id=k, characters=int(chars.get(k, 0)), azure_characters=int(azure.get(k, 0)),
                 bytes=int(sizes.get(k, 0)),
                 cost_eur=costs.get(k)) for k in chars.keys() | sizes.keys() | costs.keys()]


def _claim():
    with SessionLocal() as db:
        candidates = db.execute(select(Job.id, Job.user_id).where(Job.expires <= now())
                                .order_by(Job.created).limit(10)).all()
        for key, owner in candidates:
            lock_account(db, owner)
            job = db.get(Job, key)
            if job and job.expires <= now():
                book = db.get(Record, job.book_id)
                job.lease, job.expires = uid(), now() + LEASE
                book.status = "running"
                db.commit()
                return job, book
            db.rollback()
    return None


def _finish(db, user, job, book, success):
    billing.settle(db, user, job.id, job.used)
    book.status = "ready" if success else "failed"
    book.error = None if success else "Conversion interrompue. Réessayez les chapitres manquants."
    book.eta = None
    billing.notify(db, user, "ready" if success else "incident", job.id)
    db.delete(job)


def _chapter_done(claim, index, audio, duration, started, previous):
    # Stage output under a unique name. Stale workers cannot overwrite a retry.
    filename = uid() + ".mp3"
    key = f"{claim.user_id}/{claim.book_id}/{filename}"
    with SessionLocal() as db:
        staged = Cleanup(key=key, due=now() + LEASE)
        db.add(staged)
        db.commit()
        try:
            storage.put(key, audio, "audio/mpeg")
        except Exception:
            staged.due = now()
            db.commit()
            raise
        user = lock_account(db, claim.user_id)
        job = db.get(Job, claim.id)
        if not job or job.lease != claim.lease or not job.pending or job.pending[0] != index:
            staged.due = now()
            db.commit()
            return False
        book = db.get(Record, job.book_id)
        old = book.chapters[index]
        if old.get("file"):
            db.add(Cleanup(key=_prefix(book) + old["file"]))
        chapters = list(book.chapters)
        chapters[index] = dict(old, ready=True, file=filename, size=len(audio),
                               duration=duration, voice=book.voice)
        book.chapters = chapters
        book.size += len(audio) - old.get("size", 0)
        _publish(db, staged)
        db.add(Generation(user_id=user.id, characters=old["characters"], azure=book.voice in AZURE_IDS))
        job.used += old["characters"]
        job.pending = job.pending[1:]
        job.expires = now() + LEASE
        book.progress = job.used * 100 // job.total
        if not job.pending:
            _finish(db, user, job, book, True)
        else:
            book.eta = max(1, (now() - started) * (job.total - job.used) // (job.used - previous))
        db.commit()
        return True


class LeaseLost(Exception):
    pass


def _renew(claim):
    # Recheck ownership before each bounded speech request, including the first.
    with SessionLocal.begin() as db:
        lock_account(db, claim.user_id)
        job = db.get(Job, claim.id)
        if not job or job.lease != claim.lease or job.expires <= now():
            raise LeaseLost
        job.expires = now() + LEASE


def run_job() -> bool:
    _clean()
    claimed = _claim()
    if not claimed:
        return False
    claim, book = claimed
    started = now()
    try:
        texts = _texts(book)
        for index in claim.pending:
            data = media.synthesize(texts[index], book.voice, before_chunk=lambda: _renew(claim))
            if not _chapter_done(claim, index, data, media.duration(data), started, claim.used):
                break
    except LeaseLost:
        pass  # The current owner is responsible for settlement.
    except Exception:
        log.warning("Chapter conversion interrupted")
        with SessionLocal() as db:
            user = lock_account(db, claim.user_id)
            job = db.get(Job, claim.id)
            if job and job.lease == claim.lease:
                _finish(db, user, job, db.get(Record, job.book_id), False)
                db.commit()
    _clean()
    return True
