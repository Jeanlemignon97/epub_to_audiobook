"""Private FastAPI entry point. Production workers run separately."""
import logging
import os
from contextlib import asynccontextmanager
from threading import Event, Thread
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

from . import auth, billing, books, media, storage
from .db import MODE, init_db, now


def _local_loop(stop):
    next_maintenance = 0
    while not stop.is_set():
        try:
            if now() >= next_maintenance:
                next_maintenance = now() + 60
                billing.maintenance()
            if books.run_job():
                continue
        except Exception:
            logging.warning("Local worker interrupted, retrying")
        stop.wait(1)


def _redact(event, hint):
    # Diagnostic types and source locations only. Even exception values may contain text.
    values = event.get("exception", {}).get("values", [])
    if not values:
        return None
    safe = [{k: e[k] for k in ("type", "module") if k in e} for e in values]
    for target, source in zip(safe, values):
        target["stacktrace"] = {"frames": [
            {k: frame[k] for k in ("module", "function", "lineno") if k in frame}
            for frame in source.get("stacktrace", {}).get("frames", [])]}
    return {"event_id": event["event_id"], "level": "error", "exception": {"values": safe}}


def startup():
    auth.check_config()
    billing.check_config()
    storage.validate_config()
    media.validate_config()
    if MODE == "cloud" and os.getenv("SENTRY_DSN"):
        import sentry_sdk
        sentry_sdk.init(send_default_pii=False, traces_sample_rate=0, max_request_body_size="never",
                        include_local_variables=False, before_send=_redact)
    init_db()


@asynccontextmanager
async def lifespan(app):
    startup()
    if MODE == "cloud":
        yield
        return
    stop = Event()
    thread = Thread(target=_local_loop, args=(stop,), daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(timeout=2)


_LOCAL = {"localhost", "127.0.0.1", "::1", "testserver", "testclient"}


class Guard:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        if MODE == "local":
            try:
                allowed = (scope.get("client") and scope["client"][0] in _LOCAL
                           and urlsplit("//" + headers.get("host", "")).hostname in _LOCAL
                           and ("origin" not in headers or urlsplit(headers["origin"]).hostname in _LOCAL)
                           and headers.get("sec-fetch-site") != "cross-site")
            except ValueError:
                allowed = False
            if not allowed:
                return await JSONResponse({"detail": "Accès local uniquement."}, 403)(scope, receive, send)

        limit = (books.MAX_UPLOAD + 1024**2 if scope["path"] == "/api/v1/books" else 1024**2)
        content_length = headers.get("content-length", "0")
        if not content_length.isdecimal() or len(content_length) > 10 or int(content_length) > limit:
            return await JSONResponse({"detail": "Requête trop volumineuse."}, 413)(scope, receive, send)

        async def bounded():
            nonlocal limit
            message = await receive()
            limit -= len(message.get("body", b""))
            if limit < 0:
                raise HTTPException(413, "Requête trop volumineuse.")
            return message

        async def private(message):
            if message["type"] == "http.response.start":
                response = MutableHeaders(scope=message)
                response["Cache-Control"] = "private, no-store"
                response["X-Content-Type-Options"] = "nosniff"
                response["Cross-Origin-Resource-Policy"] = "same-origin"
            await send(message)

        return await self.app(scope, bounded, private)


app = FastAPI(title="Bibliothèque privée", version="1.0", lifespan=lifespan)
app.add_middleware(Guard)
for module in (auth, books, billing):
    app.include_router(module.router, prefix="/api/v1")


@app.get("/health")
def health() -> dict[str, bool]:
    return {"ok": True}
