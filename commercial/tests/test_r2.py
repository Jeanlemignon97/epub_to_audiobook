import io
from unittest.mock import Mock

import httpx
import pytest
from botocore.exceptions import ClientError

from app import r2_pilot, storage
from app.core.errors import Failure


@pytest.fixture
def pilot(monkeypatch):
    settings = dict(MODE="local", LISEO_R2="1", LISEO_SUPABASE_AUTH="1",
                    R2_ACCOUNT_ID="a" * 32, R2_BUCKET="liseo-pilot-eu",
                    R2_ACCESS_KEY_ID="b" * 32, R2_SECRET_ACCESS_KEY="c" * 64)
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    clear = storage._client.cache_clear
    clear()
    yield settings
    clear()


def test_eu_endpoint_and_no_unintended_fallback(pilot, monkeypatch):
    client = storage._client()
    assert client.meta.endpoint_url == "https://" + "a" * 32 + ".eu.r2.cloudflarestorage.com"
    assert client.meta.config.signature_version == "s3v4"
    for key, value in [("LISEO_SUPABASE_AUTH", "0"), ("R2_BUCKET", "liseo-private-eu"),
                       ("R2_ACCOUNT_ID", "evil.example/"), ("R2_SECRET_ACCESS_KEY", ""),
                       ("LISEO_R2", "invalid")]:
        with monkeypatch.context() as m:
            m.setenv(key, value)
            with pytest.raises(RuntimeError):
                storage.validate_config()


def test_private_storage_and_partial_reads(pilot, monkeypatch):
    client = Mock()
    monkeypatch.setattr(storage, "_client", lambda: client)
    key = "user/book/chapter.mp3"
    bucket = pilot["R2_BUCKET"]
    storage.put(key, b"private", "audio/mpeg")
    client.put_object.assert_called_once_with(
        Bucket=bucket, Key=key, ContentType="audio/mpeg", Body=b"private",
        CacheControl="private, no-store")
    stream = io.BytesIO(b"iva")
    client.get_object.return_value = {"Body": stream}
    assert storage.read(key, byte_range=(2, 4)) == b"iva" and stream.closed
    client.get_object.assert_called_once_with(Bucket=bucket, Key=key, Range="bytes=2-4")
    client.get_object.return_value = {"Body": io.BytesIO(b"short")}
    with pytest.raises(Failure, match="incomplète"):
        storage.read(key, byte_range=(0, 100))
    client.get_object.side_effect = ClientError(
        {"Error": {"Code": "AccessDenied", "Message": "sensitive"}}, "GetObject")
    with pytest.raises(Failure, match="privé indisponible") as error:
        storage.read(key)
    assert "sensitive" not in str(error.value)
    with pytest.raises(ValueError):
        storage.read("../book/file.mp3")


def test_cleanup_stays_in_book_and_rejects_stalled_deletions(pilot, monkeypatch):
    client = Mock()
    monkeypatch.setattr(storage, "_client", lambda: client)
    client.list_objects_v2.return_value = {"Contents": [{"Key": "user/book2/chapter.mp3"}]}
    with pytest.raises(RuntimeError):
        storage.delete_prefix("user/book/")
    client.delete_objects.assert_not_called()
    client.list_objects_v2.return_value = {"Contents": [{"Key": "user/book/part.mp3"}]}
    client.delete_objects.return_value = {}
    with pytest.raises(RuntimeError):
        storage.delete_prefix("user/book/")
    client.delete_objects.assert_called_once()


MISSING_AUTH = b"<Error><Code>InvalidArgument</Code><Message>Authorization</Message></Error>"


@pytest.mark.parametrize("status,body,denied", [
    (200, b"private", False),
    (200, MISSING_AUTH, False),
    (206, b"partial", False),
    (302, b"", False),
    (400, MISSING_AUTH, True),
    (400, MISSING_AUTH.replace(b"Authorization", b"Range"), False),
    (400, MISSING_AUTH.replace(b"InvalidArgument", b"Other"), False),
    (400, MISSING_AUTH.replace(b"Error", b"Other"), False),
    (400, b"Authorization", False),
    (400, b"<!DOCTYPE Error>" + MISSING_AUTH, False),
    (401, b"", True),
    (403, b"", True),
    (503, b"", False),
])
def test_probe_never_leaves_a_test_object_or_accepts_public_reads(
        pilot, monkeypatch, status, body, denied):
    client = Mock()
    client.meta.endpoint_url = "https://private.example.test"
    client.list_objects_v2.return_value = {}
    monkeypatch.setattr(storage, "_client", lambda: client)
    def read(**kwargs):
        body = client.put_object.call_args.kwargs["Body"]
        return {"Body": io.BytesIO(body[7:14] if "Range" in kwargs else body)}
    client.get_object.side_effect = read
    get = Mock(return_value=httpx.Response(status, content=body))
    monkeypatch.setattr(r2_pilot.httpx, "get", get)
    if denied:
        r2_pilot.verify()
    else:
        with pytest.raises(RuntimeError, match="anonyme"):
            r2_pilot.verify()
    key = client.put_object.call_args.kwargs["Key"]
    assert key.startswith("checks/") and key.endswith("/probe.bin")
    client.delete_object.assert_called_once_with(Bucket=pilot["R2_BUCKET"], Key=key)
    get.assert_called_once_with("https://private.example.test/liseo-pilot-eu/" + key,
                                timeout=10, follow_redirects=False)


def test_setup_writes_private_config_only_after_verification(pilot, tmp_path, monkeypatch):
    path = tmp_path / ".env.r2"
    monkeypatch.setattr(r2_pilot, "CONFIG", path)
    monkeypatch.setattr(r2_pilot.sys.stdin, "isatty", lambda: True)
    credentials = [pilot[k] for k in ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY")]
    monkeypatch.setattr(r2_pilot, "getpass", Mock(side_effect=credentials * 2))
    verify = Mock(side_effect=[None, RuntimeError("offline")])
    monkeypatch.setattr(r2_pilot, "verify", verify)
    r2_pilot.configure()
    assert path.stat().st_mode & 0o777 == 0o600
    before = path.stat().st_ino
    with pytest.raises(RuntimeError, match="offline"):
        r2_pilot.configure()
    assert path.stat().st_ino == before
