"""Validate a bearer with Supabase without persisting it locally."""
import os
from uuid import UUID

import httpx

from ..core.errors import Failure


def verify(token: str) -> tuple[str, str] | None:
    try:
        response = httpx.get(os.environ["SUPABASE_URL"].rstrip("/") + "/auth/v1/user",
                             headers={"apikey": os.environ["SUPABASE_ANON_KEY"],
                                      "Authorization": f"Bearer {token}"}, timeout=6)
        if response.status_code in {400, 401, 403, 404, 422}:
            return None
        response.raise_for_status()
        data = response.json()
        if data.get("is_anonymous") or not data.get("email_confirmed_at") or not data.get("email"):
            return None
        uid = str(UUID(data["id"]))
        return uid, data["email"]
    except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError):
        raise Failure("unavailable", "Authentification indisponible.") from None
