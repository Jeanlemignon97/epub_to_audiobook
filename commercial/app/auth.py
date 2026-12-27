"""Supabase identities for the beta and local pilot. Only the personal demo bypasses login."""
import os
from urllib.parse import urlsplit

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from . import beta
from .adapters.pilot import PilotStore
from .core.invitations import status
from .composition import MODE, existing_reader, get_db, now, reader, verify
from .core.ports import Reader as Account

LOCAL_ID = "00000000-0000-4000-8000-000000000001"
bearer = HTTPBearer(auto_error=False)


def _authenticated() -> bool:
    return MODE == "cloud" or os.getenv("LISEO_SUPABASE_AUTH") == "1"


def check_config():
    if os.getenv("LISEO_SUPABASE_AUTH", "0") not in {"0", "1"}:
        raise RuntimeError("LISEO_SUPABASE_AUTH must be 0 or 1")
    if _authenticated():
        if len(os.getenv("SESSION_SECRET", "")) < 32:
            raise RuntimeError("SESSION_SECRET must contain at least 32 random bytes")
        url = urlsplit(os.getenv("SUPABASE_URL", ""))
        dev_url = MODE == "local" and url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1")
        if (not url.hostname or (url.scheme != "https" and not dev_url)
                or url.username or url.password or url.query or url.fragment or url.path.strip("/")
                or not os.getenv("SUPABASE_ANON_KEY")):
            raise RuntimeError("HTTPS SUPABASE_URL and SUPABASE_ANON_KEY required")
    if MODE == "cloud":
        worker_key = os.getenv("WORKER_KEY", "")
        if len(worker_key) < 32 or not worker_key.isascii() or not worker_key.isprintable():
            raise RuntimeError("WORKER_KEY must contain at least 32 random ASCII characters")


def _invited(uid: str, db) -> bool:
    if beta.enabled():
        return uid == beta.owner() or status(PilotStore(db).access(uid), now()) == "active"
    # The loopback pilot only provisions simulated plans in a separate database.
    if MODE == "local":
        return uid != LOCAL_ID
    # Test cards are public. Keep paid speech restricted to the private cohort.
    return any(uid in {s.strip() for s in os.getenv(name, "").split(",")}
               for name in ("ADMIN_USER_IDS", "BETA_USER_IDS"))


def is_admin(user: Account) -> bool:
    if beta.enabled():
        return user.id == beta.owner()
    if MODE == "local":
        return not _authenticated() and user.id == LOCAL_ID
    return user.id in {v.strip() for v in os.getenv("ADMIN_USER_IDS", "").split(",") if v.strip()}


def identity(credentials: HTTPAuthorizationCredentials | None) -> tuple[str, str]:
    if not _authenticated():
        return LOCAL_ID, "demo@example.test"
    unauthorized = HTTPException(401, "Session invalide ou expirée.",
                                 headers={"WWW-Authenticate": "Bearer"})
    if not credentials:
        raise unauthorized
    verified = verify(credentials.credentials)
    if not verified:
        raise unauthorized
    return verified


def current(db=Depends(get_db),
            credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> Account:
    key, email = identity(credentials)
    if _authenticated() and not _invited(key, db):
        raise HTTPException(403, "La bêta privée est réservée aux comptes invités.",
                            headers={"X-Liseo-Access": "discovery"})
    return reader(db, key, email, demo=MODE == "local")


def media_reader(request: Request, db=Depends(get_db),
                 credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> Account:
    if not _authenticated() or "authorization" in request.headers:
        return current(db, credentials)
    try:
        claims = jwt.decode(request.cookies.get("library_media", ""), os.environ["SESSION_SECRET"],
                            algorithms=["HS256"], audience="library-media",
                            options={"require": ["exp", "sub"]})
        user = existing_reader(db, claims["sub"])
        if user and _invited(user.id, db):
            return user
    except jwt.InvalidTokenError:
        pass
    raise HTTPException(401, "Session multimédia expirée.")


router = APIRouter()
_COOKIE_PATH = "/api/v1/books"


@router.post("/session", status_code=204)
def open_media(response: Response, user: Account = Depends(current)):
    if _authenticated():
        token = jwt.encode({"sub": user.id, "aud": "library-media", "exp": now() + 3600},
                           os.environ["SESSION_SECRET"], algorithm="HS256")
        response.set_cookie("library_media", token, max_age=3600, httponly=True,
                            secure=MODE == "cloud", samesite="strict", path=_COOKIE_PATH)


@router.delete("/session", status_code=204)
def close_media(response: Response):
    response.delete_cookie("library_media", path=_COOKIE_PATH, secure=MODE == "cloud",
                           httponly=True, samesite="strict")
