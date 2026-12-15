import base64
from unittest.mock import Mock

import httpx
import pytest
from google.auth.exceptions import DefaultCredentialsError

from app import media
from app.adapters import google_speech as google, payments
from app.core.errors import Failure

VOICE = "fr-FR-Wavenet-G"
PROJECT = "liseo-trial"
EU = "https://eu-texttospeech.googleapis.com/v1"


@pytest.fixture
def trial(monkeypatch):
    monkeypatch.setenv("MODE", "local")
    monkeypatch.setenv("LISEO_WAVENET_PROJECT", PROJECT)
    monkeypatch.setenv("PERSONAL_EDGE", "1")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "a-different-project")
    google.credentials.cache_clear()
    adc = Mock(return_value=(Mock(), "different-project"))
    monkeypatch.setattr(google.google.auth, "default", adc)
    monkeypatch.setattr(httpx, "get", Mock(return_value=httpx.Response(200, json={
        "voices": [{"name": VOICE}]})))
    yield adc
    google.credentials.cache_clear()


def test_explicit_trial_only_lists_voices_and_pins_the_project(trial, monkeypatch):
    post = Mock()
    monkeypatch.setattr(httpx.Client, "post", post)
    media.validate_config()
    google.check_voice()
    assert [v["id"] for v in media.voices()] == [VOICE]
    assert not payments.azure_enabled()
    assert trial.call_args.kwargs["quota_project_id"] == PROJECT
    assert httpx.get.call_args.args == (EU + "/voices?languageCode=fr-FR",)
    assert httpx.get.call_args.kwargs["headers"]["x-goog-user-project"] == PROJECT
    post.assert_not_called()
    with pytest.raises(ValueError):
        media.synthesize("Bonjour", "fr-FR-Wavenet-F")
    post.return_value = httpx.Response(200, json={"audioContent": base64.b64encode(b"wav").decode()})
    with httpx.Client() as client:
        assert google.synthesize(client, "Bonjour", VOICE) == b"wav"
    assert post.call_args.args == (EU + "/text:synthesize",)
    assert post.call_args.kwargs["headers"]["x-goog-user-project"] == PROJECT
    assert post.call_args.kwargs["json"]["voice"] == {"languageCode": "fr-FR", "name": VOICE}
    assert post.call_args.kwargs["json"]["input"] == {"ssml": "<speak>Bonjour</speak>"}


def test_default_and_hosted_modes_are_separate(trial, monkeypatch):
    monkeypatch.delenv("LISEO_WAVENET_PROJECT")
    assert VOICE not in {v["id"] for v in media.voices()}
    with pytest.raises(Failure):
        google.check_voice()
    with pytest.raises(Failure):
        google.synthesize(Mock(), "Bonjour", VOICE)
    trial.assert_not_called()
    httpx.get.assert_not_called()
    monkeypatch.setenv("LISEO_WAVENET_PROJECT", PROJECT)
    monkeypatch.setenv("MODE", "cloud")
    media.validate_config()
    assert trial.call_args.kwargs["quota_project_id"] is None
    assert len(media.voices()) >= 3


@pytest.mark.parametrize("project", ["", "../secrets", "BAD ID", "1234567890"])
def test_invalid_project_does_not_contact_google(trial, monkeypatch, project):
    monkeypatch.setenv("LISEO_WAVENET_PROJECT", project)
    with pytest.raises(Failure, match="identifiant"):
        google.check_voice()
    trial.assert_not_called()
    httpx.get.assert_not_called()


@pytest.mark.parametrize("status,expected", [(200, "indisponible"), (401, "login"),
                                             (403, "facturation"), (429, "Quota"), (500, "indisponible")])
def test_failure_never_leaks_provider_output(trial, status, expected):
    httpx.get.return_value = httpx.Response(status, json={"error": "private text"})
    with pytest.raises(Failure, match=expected) as exc:
        google.check_voice()
    assert "private text" not in str(exc.value)
    if status != 200:
        client = Mock()
        client.post.return_value = httpx.get.return_value
        with pytest.raises(Failure, match=expected) as exc:
            google.synthesize(client, "private text", VOICE)
        assert "private text" not in str(exc.value)
        client.post.assert_called_once()


def test_missing_adc_explains_local_login(trial):
    trial.side_effect = DefaultCredentialsError("private path")
    with pytest.raises(Failure, match="gcloud auth application-default login") as exc:
        google.check_voice()
    assert "private path" not in str(exc.value)
    httpx.get.assert_not_called()
