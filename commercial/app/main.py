"""Private FastAPI entry point. Production workers run separately."""
import logging
from pathlib import Path
from contextlib import asynccontextmanager
from threading import Event, Thread
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.staticfiles import StaticFiles

from . import auth, beta, billing, books, composition, invitations
from .core import library
from .core.errors import Failure
from .http_errors import failure_response
from .composition import MODE, now


def _local_loop(stop):
    next_maintenance = 0
    while not stop.is_set():
        try:
            if now() >= next_maintenance:
                next_maintenance = now() + 60
                composition.maintenance()
            if composition.worker().run():
                continue
        except Exception:
            logging.warning("Local worker interrupted, retrying")
        stop.wait(1)


@asynccontextmanager
async def lifespan(app):
    auth.check_config()
    composition.setup()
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

        limit = (library.MAX_UPLOAD + 1024**2 if scope["path"] == "/api/v1/books" else 1024**2)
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
                if beta.enabled():
                    if (scope["path"].startswith(("/assets/", "/demo/"))
                            and message["status"] in (200, 206, 304)):
                        response["Cache-Control"] = "public, max-age=3600"
                    response["Referrer-Policy"] = "no-referrer"
                    response["Permissions-Policy"] = "microphone=(), camera=(), geolocation=()"
                    response["X-Robots-Tag"] = "noindex, nofollow"
                    response["Content-Security-Policy"] = (
                        "default-src 'self'; connect-src 'self' https://*.supabase.co wss://*.supabase.co; "
                        "style-src 'self' 'unsafe-inline'; media-src 'self' blob:; img-src 'self' data:; "
                        "frame-ancestors 'none'; base-uri 'self'; object-src 'none'"
                    )
            await send(message)

        return await self.app(scope, bounded, private)


app = FastAPI(title="Bibliothèque privée", version="1.0", lifespan=lifespan,
              openapi_url=None if beta.enabled() else "/openapi.json")
app.add_middleware(Guard)
app.add_exception_handler(Failure, failure_response)
for module in (auth, books, billing, invitations):
    app.include_router(module.router, prefix="/api/v1")


@app.get("/health")
def health() -> dict[str, bool]:
    return {"ok": True}


if beta.enabled():
    app.mount("/", StaticFiles(directory=Path(__file__).resolve().parents[1] / "static", html=True))
