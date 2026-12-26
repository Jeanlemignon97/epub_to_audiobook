"""FastAPI routes and streaming protocol. Library rules live in core/library."""
import hmac
import os
import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from .auth import current, media_reader
from .composition import MODE, get_db, library as build_library
from .core.ports import Reader as Account
from .core.library import Library
from .core import library as limits
from .http_errors import Key


def service(db=Depends(get_db)):
    return build_library(db)


router = APIRouter()
Books = Annotated[Library, Depends(service)]
Reader = Annotated[Account, Depends(current)]
MediaReader = Annotated[Account, Depends(media_reader)]


class Preferences(BaseModel):
    speed: float = Field(ge=0.5, le=3)
    font: float = Field(ge=10, le=48)
    theme: Literal["light", "dark"]


class Bookmark(BaseModel):
    chapter: int = Field(ge=0)
    position: float = Field(ge=0, allow_inf_nan=False)
    # Unicode offset into the concatenated chapter texts. Independent of audio.
    anchor: int | None = Field(default=None, ge=0, exclude_if=lambda value: value is None)
    # Legacy clients can still send an approximate page.
    # Missing means follow playback, including for bookmarks made before pagination.
    page: int | None = Field(default=None, ge=1, exclude_if=lambda value: value is None)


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


class RepairQuote(BaseModel):
    state: Literal["available", "corrected", "original", "unsafe", "unsupported", "none", "current"]
    revision: str
    count: int
    skipped: int
    characters: int


class RepairAction(BaseModel):
    action: Literal["correct", "restore", "apply"]
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")


class PrintPage(BaseModel):
    label: str
    offset: int


class Chapter(BaseModel):
    print_pages: list[PrintPage] | None = Field(default=None, exclude_if=lambda value: value is None)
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


class Cue(BaseModel):
    """Chapter-relative Unicode position and elapsed media milliseconds."""
    offset: int = Field(ge=0)
    ms: int = Field(ge=0)


class Timeline(BaseModel):
    method: Literal["words", "pauses", "estimated"]
    sentences: list[Cue]
    words: list[Cue]


class Text(BaseModel):
    text: str
    timeline: Timeline | None = Field(default=None, exclude_if=lambda value: value is None)


def _binary(mime):
    return {"content": {mime: {"schema": {"type": "string", "format": "binary"}}}}


MP3 = _binary("audio/mpeg")


@router.put("/preferences")
def preferences(data: Preferences, books: Books, user: Reader) -> Preferences:
    books.preferences(user, data.model_dump())
    return data


@router.get("/voices")
def voices(books: Books, user: Reader) -> list[Voice]:
    return books.voices()


@router.get("/books")
def library(books: Books, user: Reader) -> list[Book]:
    return books.list_books(user)


@router.get("/books/{id}")
def details(id: str, books: Books, user: Reader) -> Book:
    return books.book(user, id)


@router.post("/books")
def upload(file: UploadFile, books: Books, user: Reader, key: Key) -> Book:
    return books.upload(user, key, file.file.read(limits.MAX_UPLOAD + 1))


@router.delete("/books/{id}", status_code=204)
def remove(id: str, books: Books, user: Reader):
    books.remove(user, id)


@router.put("/books/{id}/favorite")
def set_favorite(id: str, data: Favorite, books: Books, user: Reader) -> Book:
    return books.save(user, id, data.model_dump())


@router.put("/books/{id}/state")
def save_state(id: str, data: State, books: Books, user: Reader) -> Book:
    return books.save(user, id, data.model_dump())


@router.put("/books/{id}/reading")
def save_reading(id: str, data: Reading, books: Books, user: Reader) -> Book:
    return books.save(user, id, data.model_dump())


@router.get("/books/{id}/chapters/{index}/text")
def text(id: str, index: int, books: Books, user: Reader) -> Text:
    return Text(**books.text(user, id, index))


@router.get("/books/{id}/cover", response_class=Response, responses={200: _binary("image/jpeg")})
def cover(id: str, books: Books, user: MediaReader):
    return Response(books.cover(user, id), media_type="image/jpeg")


@router.get("/books/{id}/chapters/{index}/media-object", include_in_schema=False)
def media_object(id: str, index: int, books: Books, user: MediaReader,
                 key: str = Header("", alias="X-Worker-Key")):
    secret = os.getenv("WORKER_KEY", "")
    if MODE != "cloud" or len(secret) < 32 or not hmac.compare_digest(secret.encode(), key.encode()):
        raise HTTPException(403, "Accès réservé.")
    track = books.audio(user, id, index)
    return {"key": track.key, "size": track.size}


@router.get("/books/{id}/chapters/{index}/audio", response_class=Response,
            responses={200: MP3, 206: MP3, 416: {"description": "Plage invalide"}})
def audio(id: str, index: int, books: Books, user: MediaReader,
          byte_range: str | None = Header(None, alias="Range")):
    return _stream(books.audio(user, id, index), byte_range)


def _stream(track, byte_range):
    headers = {"Accept-Ranges": "bytes"}
    if not byte_range:
        return Response(track.read(), media_type="audio/mpeg", headers=headers)
    size = track.size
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
    return Response(track.read((first, last)), 206, headers, media_type="audio/mpeg")


@router.post("/books/{id}/preview", response_class=Response, responses={200: MP3})
def preview(id: str, data: Preview, books: Books, user: Reader, key: Key):
    return Response(books.preview(user, id, key, data.voice, data.chapter), media_type="audio/mpeg")


@router.post("/books/{id}/convert")
def convert(id: str, data: Convert, books: Books, user: Reader, key: Key) -> Book:
    return books.convert(user, id, key, data.voice, data.start, data.end)

@router.get("/books/{id}/chapters/{index}/repair")
def repair_quote(id: str, index: int, books: Books, user: Reader) -> RepairQuote:
    return RepairQuote(**books.repair_quote(user, id, index))


@router.post("/books/{id}/chapters/{index}/repair")
def repair_chapter(id: str, index: int, data: RepairAction, books: Books, user: Reader, key: Key) -> Book:
    return books.repair_chapter(user, id, index, key, data.revision, data.action)


@router.get("/books/{id}/chapters/{index}/repair/{side}", response_class=Response,
            responses={200: MP3, 206: MP3, 416: {"description": "Plage invalide"}})
def repair_audio(id: str, index: int, side: Literal["before", "after"], books: Books, user: MediaReader,
                 byte_range: str | None = Header(None, alias="Range")):
    return _stream(books.repair_audio(user, id, index, side), byte_range)
