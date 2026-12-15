"""Single-reader loopback demo or remotely verified Supabase session."""
import os
from urllib.parse import urlsplit

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .composition import MODE, existing_reader, get_db, now, reader, verify
from .core.ports import Reader as Account

LOCAL_ID = "00000000-0000-4000-8000-000000000001"
bearer = HTTPBearer(auto_error=False)


def check_config():
    if MODE == "cloud":
        if len(os.getenv("SESSION_SECRET", "")) < 32:
            raise RuntimeError("SESSION_SECRET must contain at least 32 random bytes")
        worker_key = os.getenv("WORKER_KEY", "")
        if len(worker_key) < 32 or not worker_key.isascii() or not worker_key.isprintable():
            raise RuntimeError("WORKER_KEY must contain at least 32 random ASCII characters")
        url = urlsplit(os.getenv("SUPABASE_URL", ""))
        if url.scheme != "https" or not url.hostname or not os.getenv("SUPABASE_ANON_KEY"):
            raise RuntimeError("HTTPS SUPABASE_URL and SUPABASE_ANON_KEY required")


def _invited(uid: str) -> bool:
    # Test cards are public. Keep paid speech restricted to the private cohort.
    return any(uid in {s.strip() for s in os.getenv(name, "").split(",")}
               for name in ("ADMIN_USER_IDS", "BETA_USER_IDS"))


def is_admin(user: Account) -> bool:
    if MODE == "local":
        return user.id == LOCAL_ID
    return user.id in {v.strip() for v in os.getenv("ADMIN_USER_IDS", "").split(",") if v.strip()}


def identity(credentials: HTTPAuthorizationCredentials | None) -> tuple[str, str]:
    if MODE == "local":
        return LOCAL_ID, "demo@example.test"
    unauthorized = HTTPException(401, "Session invalide ou expirée.",
                                 headers={"WWW-Authenticate": "Bearer"})
    if not credentials:
        raise unauthorized
    verified = verify(credentials.credentials)
    if not verified:
        raise unauthorized
    if not _invited(verified[0]):
        raise HTTPException(403, "La bêta privée est réservée aux comptes invités.")
    return verified


def current(db=Depends(get_db),
            credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> Account:
    key, email = identity(credentials)
    return reader(db, key, email, demo=MODE == "local")


def media_reader(request: Request, db=Depends(get_db),
                 credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> Account:
    if MODE == "local" or "authorization" in request.headers:
        return current(db, credentials)
    try:
        claims = jwt.decode(request.cookies.get("library_media", ""), os.environ["SESSION_SECRET"],
                            algorithms=["HS256"], audience="library-media",
                            options={"require": ["exp", "sub"]})
        user = existing_reader(db, claims["sub"])
        if user and _invited(user.id):
            return user
    except jwt.InvalidTokenError:
        pass
    raise HTTPException(401, "Session multimédia expirée.")


router = APIRouter()
_COOKIE_PATH = "/api/v1/books"


@router.post("/session", status_code=204)
def open_media(response: Response, user: Account = Depends(current)):
    if MODE == "cloud":
        token = jwt.encode({"sub": user.id, "aud": "library-media", "exp": now() + 3600},
                           os.environ["SESSION_SECRET"], algorithm="HS256")
        response.set_cookie("library_media", token, max_age=3600, httponly=True,
                            secure=True, samesite="strict", path=_COOKIE_PATH)


@router.delete("/session", status_code=204)
def close_media(response: Response):
    response.delete_cookie("library_media", path=_COOKIE_PATH, secure=True,
                           httponly=True, samesite="strict")
