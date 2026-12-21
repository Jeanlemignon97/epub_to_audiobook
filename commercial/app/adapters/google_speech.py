"""Google Cloud TTS via ADC. Local use always names the consuming project."""
import base64
import os
import re
from functools import lru_cache

import google.auth
import httpx
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request

from ..core.errors import Failure
from ..narration.domain import WAVENET

_ENDPOINT = "https://eu-texttospeech.googleapis.com/v1"
_LOGIN = "Connexion Google requise. Lancez gcloud auth application-default login --disable-quota-project."


def local_project() -> str | None:
    if os.getenv("MODE", "local") == "cloud":
        return None
    project = os.getenv("LISEO_WAVENET_PROJECT")
    if project is not None and not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project):
        raise Failure("invalid", "Indiquez un identifiant de projet Google Cloud valide.")
    return project


@lru_cache(maxsize=2)
def credentials(project):
    return google.auth.default(
        scopes=["https://www.googleapis.com/auth/cloud-platform"],
        quota_project_id=project,
    )[0]


def _headers(method, url):
    project = local_project()
    if not project and os.getenv("MODE", "local") != "cloud":
        raise Failure("forbidden", "Sélectionnez un projet Google Cloud pour cet essai.")
    headers = {}
    try:
        credentials(project).before_request(Request(), method, url, headers)
    except GoogleAuthError:
        raise Failure("provider", _LOGIN if project else "Connexion au service vocal impossible.") from None
    if project:
        # Never inherit a default quota project from another local application.
        headers["x-goog-user-project"] = project
    return headers


def _result(response):
    if response.status_code == 200:
        return response.json()
    message = "Synthèse Google indisponible. Réessayez plus tard."
    if response.status_code == 429:
        message = "Quota Google atteint. Vérifiez le quota avant de réessayer."
    elif local_project():
        if response.status_code == 401:
            message = _LOGIN
        elif response.status_code == 403:
            message = ("Accès Google refusé. Vérifiez le projet, la facturation, l’API "
                       "Cloud Text-to-Speech et le droit serviceusage.services.use.")
    raise Failure("provider", message)


def check_voice():
    """Only list voices. Never send text, even when retried."""
    if not local_project() and os.getenv("MODE") != "cloud":
        raise Failure("invalid", "Un projet Google Cloud est requis pour cet essai.")
    url = _ENDPOINT + "/voices?languageCode=fr-FR"
    try:
        response = httpx.get(url, headers=_headers("GET", url), timeout=12)
        voices = _result(response).get("voices", [])
        if not any(item.get("name") == WAVENET[0][0] for item in voices):
            raise Failure("provider", "Google WaveNet G est indisponible sur le service européen.")
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        raise Failure("provider", "Impossible de vérifier les voix Google. Vérifiez votre connexion.") from None


def synthesize(client, chunk, voice):
    url = _ENDPOINT + "/text:synthesize"
    payload = {"input": {"ssml": f"<speak>{chunk}</speak>"},
               "voice": {"name": voice, "languageCode": voice[:5]},
               "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": 24000}}
    try:
        response = client.post(url, headers=_headers("POST", url), json=payload)
        return base64.b64decode(_result(response)["audioContent"], validate=True)
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise Failure("provider", "Réponse audio Google indisponible. Vérifiez votre connexion.") from None


if __name__ == "__main__":
    try:
        check_voice()
    except Failure as error:
        raise SystemExit(str(error)) from None
    print("Google WaveNet G disponible en Europe. Aucun texte envoyé.")
