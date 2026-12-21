"""Wake the existing DB-backed queue. No book data or user tokens leave the API."""
import os

import google.auth
import httpx
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request

from ..core.errors import Failure


def dispatch():
    url = "https://run.googleapis.com/v2/" + os.environ["LISEO_QUEUE"] + ":run"
    try:
        credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        headers = {}
        credentials.before_request(Request(), "POST", url, headers)
        httpx.post(url, headers=headers, json={}, timeout=10).raise_for_status()
    except (httpx.HTTPError, GoogleAuthError):
        raise Failure("unavailable", "Démarrage différé. Réessayez la même conversion.") from None
