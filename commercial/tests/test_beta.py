import json
from uuid import uuid4

import pytest

from app import beta


def test_private_profile_rejects_mixed_secrets(monkeypatch):
    monkeypatch.setenv("MODE", "cloud")
    monkeypatch.setenv("LISEO_QUEUE", "projects/liseo-test/locations/europe-west9/jobs/liseo-beta-queue")
    config = dict.fromkeys(beta.FIELDS, "dummy")
    config["BETA_USER_IDS"] = str(uuid4())
    monkeypatch.setattr(beta.os, "environ", dict(beta.os.environ))
    for k in ("ADMIN_USER_IDS", "STRIPE_SECRET_KEY", "DATABASE_URL", "AZURE_SPEECH_KEY", "MAIL_API_KEY"):
        beta.os.environ.pop(k, None)
    beta.os.environ["LISEO_BETA_CONFIG"] = json.dumps({**config, "MODE": "local"})
    with pytest.raises(RuntimeError):
        beta.configure()
    beta.os.environ["LISEO_BETA_CONFIG"] = json.dumps(config)
    beta.configure()
    for key, value in (("MODE", "local"), ("BETA_USER_IDS", ""), ("LISEO_QUEUE", "../job"),
                       ("LISEO_POSTGRES", "0"), ("ADMIN_USER_IDS", "someone"),
                       ("STRIPE_SECRET_KEY", "sk_test_x")):
        old = beta.os.environ.get(key, "")
        beta.os.environ[key] = value
        with pytest.raises(RuntimeError):
            beta.validate()
        beta.os.environ[key] = old
