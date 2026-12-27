from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app import auth, books, composition, db, main, media, storage
from app.adapters.sql import SqlStore
from app.core import library

API = "/api/v1"
LIB = API + "/books"
ORDER = dict(voice="local-fr", start=0, end=1)
TEXTS = ["a" * 500, "fin"]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    engine = db._engine()
    db.Base.metadata.create_all(engine)
    from app.adapters.pilot import Access
    Access.__table__.create(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(db, "SessionLocal", session)
    monkeypatch.setattr(media, "parse_epub", lambda _: dict(
        title="Livre", author="Auteur", cover=b"jpeg",
        chapters=[dict(title=str(i), text=t) for i, t in enumerate(TEXTS)]))
    monkeypatch.setattr(media, "synthesize", lambda text, voice, **kwargs: text.encode() + b"audio")
    monkeypatch.setattr(media, "duration", lambda _: 10)
    # No lifespan here. Advance the worker explicitly between assertions.
    c = TestClient(main.app, base_url="https://testserver")
    def identify(request):
        if request.method == "POST" and request.url.path.startswith(LIB):
            request.headers.setdefault("Idempotency-Key", str(uuid4()))
    c.event_hooks["request"].append(identify)
    yield c
    c.close()
    engine.dispose()


def upload(c):
    response = c.post(LIB, files={"file": ("sample.epub", b"sample")})
    assert response.status_code == 200, response.text
    return LIB + "/" + response.json()["id"]


def available(c):
    return c.get(API + "/account").json()["available"]


def test_pinned_page_preserves_the_audio_point_and_survives_reload(client):
    book = upload(client)
    point = dict(chapter=0, position=2.5, page=2)
    reading = {**point, "bookmarks": [point]}
    assert client.put(book + "/reading", json=reading).status_code == 200
    expected = {**reading, "favorite": False}
    assert client.get(LIB).json()[0]["state"] == expected
    for bad in [{"page": 3}, {"page": 0}, {"bookmarks": [{**point, "page": 3}]}]:
        assert client.put(book + "/reading", json={**reading, **bad}).status_code in (400, 422)
        assert client.get(LIB).json()[0]["state"] == expected
    resume = client.put(book + "/reading", json={**reading, "page": None}).json()["state"]
    assert "page" not in resume and resume["bookmarks"] == [point]


def test_order_resume_dedup_range_state(client):
    c = client
    book = upload(c)
    with ThreadPoolExecutor(2) as pool:
        orders = list(pool.map(lambda _: c.post(book + "/convert", json=ORDER), [0, 1]))
    assert [o.status_code for o in orders] == [200, 200]
    assert available(c) == 399497
    claimed, _ = composition.worker().claim()
    assert not composition.worker().run()
    with db.SessionLocal.begin() as s:
        s.get(db.Job, claimed.id).expires = 0
    assert composition.worker().run()
    assert not composition.worker().run()
    assert not composition.worker().chapter_done(claimed, 0, b"stale", 1, db.now(), 0)
    detail = c.post(book + "/convert", json=ORDER).json()
    assert detail["progress"] == 100 and detail["status"] == "ready"
    assert detail["chapters"][0]["voice"] == ORDER["voice"]
    assert "file" not in detail["chapters"][0]
    assert not composition.worker().run() and available(c) == 399497
    url = book + "/chapters/1/audio"
    for r, expected in [("0-2", b"fin"), ("3-", b"audio"), ("-2", b"io"), ("0-90", b"finaudio")]:
        res = c.get(url, headers={"Range": "bytes=" + r})
        assert res.status_code == 206 and res.content == expected
        assert "no-store" in res.headers["cache-control"]
    for r in ("8-", "5-3", "-0", "1-2,3-4"):
        assert c.get(url, headers={"Range": "bytes=" + r}).status_code == 416
    state = dict(chapter=1, position=4, favorite=True, bookmarks=[dict(chapter=0, position=5)])
    assert c.put(book + "/state", json=state).status_code == 200
    assert c.get(LIB).json()[0]["state"] == state
    prefs = dict(speed=1.5, theme="light", font=22)
    assert c.put(API + "/preferences", json=prefs).json() == prefs
    assert c.get(API + "/account").json()["prefs"] == prefs
    assert c.get(API + "/admin").json()["characters"] == 503


def test_partial_refund_and_deletion(client, monkeypatch, tmp_path):
    c = client
    book = upload(c)
    c.post(book + "/convert", json=ORDER)
    with monkeypatch.context() as m:
        m.setattr(media, "synthesize", Mock(side_effect=[b"done", ValueError("private")]))
        assert composition.worker().run()
    detail = c.get(book).json()
    assert detail["status"] == "failed" and "private" not in detail["error"]
    assert detail["chapters"][0]["ready"] and available(c) == 399500
    c.post(book + "/convert", json=ORDER)
    assert available(c) == 399497
    assert c.delete(book).status_code == 204
    assert not composition.worker().run() and available(c) == 399500
    assert not list(tmp_path.rglob("*.mp3"))


def test_isolation_and_expiry(client, monkeypatch):
    c = client
    book = upload(c)
    c.post(book + "/convert", json=ORDER)
    composition.worker().run()
    with monkeypatch.context() as m:
        m.setattr(auth, "identity", lambda _: (db.uid(), "second@example.test"))
        assert c.get(LIB).json() == []
        for suffix in ("", "/chapters/1/text", "/chapters/1/audio", "/cover"):
            assert c.get(book + suffix).status_code == 404
        assert c.post(book + "/convert", json=ORDER).status_code == 404
        assert c.delete(book).status_code == 404
        assert c.get(API + "/admin").status_code == 403
    with db.SessionLocal.begin() as s:
        s.get(db.Account, auth.LOCAL_ID).expires_at = 1
    assert c.get(book).status_code == 200
    for suffix in ("/chapters/1/text", "/chapters/1/audio", "/cover"):
        assert c.get(book + suffix).status_code == 402
    assert c.delete(book).status_code == 204


def test_upload_rollback_and_limits(client, monkeypatch, tmp_path):
    c = client
    real = storage.put

    def fail(key, data, kind):
        if kind == "image/jpeg":
            raise IOError()
        real(key, data, kind)

    with monkeypatch.context() as m:
        m.setattr(storage, "put", fail)
        assert c.post(LIB, files={"file": ("x.epub", b"x")}).status_code == 503
    assert not list(tmp_path.rglob("texts.json")) and c.get(LIB).json() == []
    monkeypatch.setattr(library, "MAX_UPLOAD", 1)
    assert c.post(LIB, files={"file": ("x.epub", b"xx")}).status_code == 413
    assert c.get(LIB, headers={"origin": "https://external.test"}).status_code == 403
    assert c.get(LIB, headers={"host": "external.test"}).status_code == 403


def test_preview_budget(client):
    c = client
    book = upload(c)
    for _ in range(10):
        res = c.post(book + "/preview", json=dict(voice="local-fr", chapter=0))
        assert res.content == b"a" * 430 + b"audio"
    assert c.post(book + "/preview", json=dict(voice="local-fr", chapter=1)).status_code == 429
    assert available(c) == 400000


def test_azure_pack_gates_generation_but_never_replay(client, monkeypatch):
    # Keep isolated local storage, simulated checkout and the fake TTS worker.
    with monkeypatch.context() as m:
        m.setenv("MODE", "cloud")
        m.setenv("STRIPE_PRICE_AZURE", "price_azure")
        m.setenv("AZURE_SPEECH_KEY", "example")
        catalog = media.voices()
    monkeypatch.setattr(media, "voices", lambda: catalog)
    book = upload(client)
    voices = client.get(API + "/voices").json()
    assert voices[0]["id"] == "fr-FR-Wavenet-G" and not voices[0]["requires_azure"]
    azure = dict(voice="fr-FR-HenriNeural", start=0, end=0)
    sample = dict(voice=azure["voice"], chapter=0)
    assert client.post(book + "/preview", json=sample).status_code == 402
    for v in voices:
        if v["requires_azure"]:
            assert client.post(book + "/convert", json=dict(azure, voice=v["id"])).status_code == 402
    assert available(client) == 400_000 and not composition.worker().run()
    assert client.post(book + "/convert", json=dict(azure, voice=voices[0]["id"])).is_success
    assert composition.worker().run() and available(client) == 399_500
    pay = dict(product="azure", request_id=str(uuid4()))
    assert client.post(API + "/checkout", json=pay).is_success
    assert client.post(book + "/preview", json=sample).is_success
    assert available(client) == 399_500
    assert client.post(book + "/convert", json=azure).is_success
    assert available(client) == 399_500
    assert client.get(API + "/account").json()["azure_available"] == 199_500
    with db.SessionLocal.begin() as s:
        receipt = s.query(db.Credit).filter_by(product="azure").one()
        receipt.expires = db.now()
    assert composition.worker().run()
    assert client.get(book + "/chapters/0/audio").is_success
    assert client.post(book + "/preview", json=sample).status_code == 402
    assert client.post(book + "/convert", json=dict(azure, end=1)).status_code == 402
    assert available(client) == 399_500


def test_supabase_pilot_isolates_accounts_and_media(client, monkeypatch):
    monkeypatch.setenv("LISEO_SUPABASE_AUTH", "1")
    monkeypatch.setenv("SESSION_SECRET", "s" * 32)
    identities = {name: (str(uuid4()), name + "@example.test") for name in ("alice", "bob")}
    monkeypatch.setattr(auth, "verify", identities.get)
    c = client
    assert c.get(LIB).status_code == 401
    for name in ("alice", "bob"):
        c.headers["Authorization"] = "Bearer " + name
        for _ in range(2):
            res = c.post(API + "/session")
            assert res.status_code == 204
            assert "HttpOnly" in res.headers["set-cookie"]
        account = c.get(API + "/account").json()
        assert account["available"] == 400_000 and account["local"]
        assert account["email"] == identities[name][1] and not account["admin"]
        assert c.get(API + "/admin").status_code == 403
        assert c.get(LIB).json() == []
        if name == "alice":
            book = upload(c)
            assert c.post(book + "/convert", json=ORDER).is_success
            assert composition.worker().run()
        else:
            assert c.get(book + "/chapters/0/text").status_code == 404
            assert c.delete(book).status_code == 404
        del c.headers["Authorization"]
        assert c.get(LIB).status_code == 401
        for path in ("/cover", "/chapters/0/audio"):
            assert c.get(book + path).status_code == (200 if name == "alice" else 404)
        assert c.delete(API + "/session").is_success
        assert c.get(book + "/cover").status_code == 401
    c.headers["Authorization"] = "Bearer alice"
    assert available(c) == 399_497
    assert c.get(LIB).json()[0]["id"] == book.split("/")[-1]


def test_authorize_and_validate_range_before_storage(client, monkeypatch):
    c = client
    book = upload(c)
    assert c.post(book + "/convert", json=ORDER).is_success
    assert composition.worker().run()
    url = book + "/chapters/0/audio"
    read = Mock(wraps=storage.read)
    monkeypatch.setattr(storage, "read", read)
    assert c.get(url, headers={"Range": "bytes=510-"}).status_code == 416
    with monkeypatch.context() as m:
        m.setenv("LISEO_SUPABASE_AUTH", "1")
        m.setenv("SESSION_SECRET", "s" * 32)
        m.setattr(auth, "verify", lambda _: (str(uuid4()), "other@example.test"))
        assert c.get(url).status_code == 401
        assert c.get(url, headers={"Authorization": "Bearer other"}).status_code == 404
    read.assert_not_called()
    res = c.get(url, headers={"Range": "bytes=-5"})
    assert res.status_code == 206 and res.content == b"audio"
    assert res.headers["Content-Range"] == "bytes 500-504/505"
    assert read.call_args.kwargs == {"byte_range": (500, 504)}


def test_auth_trial_fails_closed(monkeypatch):
    monkeypatch.setenv("LISEO_SUPABASE_AUTH", "1")
    monkeypatch.setenv("SUPABASE_URL", "http://outside.example")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "public")
    monkeypatch.setenv("SESSION_SECRET", "x" * 32)
    with pytest.raises(RuntimeError, match="SUPABASE_URL"):
        auth.check_config()
    monkeypatch.setenv("SUPABASE_URL", "http://127.0.0.1:54321")
    auth.check_config()
    monkeypatch.setattr(auth, "MODE", "cloud")
    with pytest.raises(RuntimeError, match="SUPABASE_URL"):
        auth.check_config()


@pytest.mark.parametrize("data", [
    {"email_confirmed_at": None}, {"is_anonymous": True}, {"email": ""},
])
def test_unverified_supabase_account_is_rejected(client, monkeypatch, data):
    monkeypatch.setenv("LISEO_SUPABASE_AUTH", "1")
    monkeypatch.setenv("SUPABASE_URL", "https://project.example")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "public")
    user = dict(id=str(uuid4()), email="unverified@example.test", email_confirmed_at="2026-01-01")
    monkeypatch.setattr(httpx, "get", lambda url, **_: httpx.Response(
        200, request=httpx.Request("GET", url), json={**user, **data}))
    assert client.get(LIB, headers={"Authorization": "Bearer token"}).status_code == 401
    with db.SessionLocal() as s:
        assert s.get(db.Account, user["id"]) is None


def test_remote_session(client, monkeypatch):
    c = client
    book = upload(c)
    monkeypatch.setattr(auth, "MODE", "cloud")
    monkeypatch.setenv("SESSION_SECRET", "s" * 32)
    monkeypatch.setenv("SUPABASE_URL", "https://project.example")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "public")

    def get(url, headers, timeout):
        assert url == "https://project.example/auth/v1/user" and headers["apikey"] == "public"
        ok = headers["Authorization"] == "Bearer valid"
        return httpx.Response(200 if ok else 401, request=httpx.Request("GET", url), json=dict(
            id=auth.LOCAL_ID, email="verified@example.test", email_confirmed_at="2025-01-02"))

    monkeypatch.setattr(httpx, "get", get)
    assert c.get(book + "/cover").status_code == 401
    assert c.post(API + "/session", headers={"Authorization": "Bearer fake"}).status_code == 401
    monkeypatch.setenv("BETA_USER_IDS", "")
    monkeypatch.setenv("ADMIN_USER_IDS", "")
    guest = c.post(API + "/session", headers={"Authorization": "Bearer valid"})
    assert guest.status_code == 403 and guest.headers["X-Liseo-Access"] == "discovery"
    assert "set-cookie" not in guest.headers
    for suffix in ("/audio", "/repair", "/repair/before"):
        assert c.get(book + "/chapters/0" + suffix,
                     headers={"Authorization": "Bearer valid"}).status_code == 403
    monkeypatch.setenv("BETA_USER_IDS", auth.LOCAL_ID)
    res = c.post(API + "/session", headers={"Authorization": "Bearer valid"})
    assert res.status_code == 204 and "HttpOnly" in res.headers["set-cookie"]
    assert c.get(book + "/cover").content == b"jpeg"
    assert c.get(book + "/chapters/0/text").status_code == 401
    assert c.get(book + "/cover", headers={"Authorization": "Bearer fake"}).status_code == 401
    assert c.delete(API + "/session").status_code == 204
    assert c.get(book + "/cover").status_code == 401


def test_private_media_metadata(client, monkeypatch):
    c = client
    book = upload(c)
    url = book + "/chapters/0/media-object"
    headers = {"X-Worker-Key": "x" * 36}
    monkeypatch.setenv("WORKER_KEY", headers["X-Worker-Key"])
    assert "media-object" not in str(main.app.openapi())
    assert c.get(url, headers=headers).status_code == 403
    monkeypatch.setattr(books, "MODE", "cloud")
    assert c.get(url, headers=headers).status_code == 404
    c.post(book + "/convert", json=ORDER)
    assert composition.worker().run()
    assert c.get(url).status_code == 403
    assert c.get(url, headers={"X-Worker-Key": "y" * 36}).status_code == 403
    with monkeypatch.context() as m:
        m.setattr(auth, "identity", lambda _: (db.uid(), "second@example.test"))
        assert c.get(url, headers=headers).status_code == 404
    with monkeypatch.context() as m:
        m.setattr(auth, "MODE", "cloud")
        m.setenv("SESSION_SECRET", "s" * 36)
        assert c.get(url, headers=headers).status_code == 401
    result = c.get(url, headers=headers).json()
    assert result["size"] == len(storage.read(result["key"])) == 505
    with db.SessionLocal.begin() as s:
        s.get(db.Account, auth.LOCAL_ID).expires_at = 1
    assert c.get(url, headers=headers).status_code == 402


def test_monthly_cost_import(client):
    from io import StringIO
    from app.voice_costs import import_totals

    def report():
        return client.get(API + "/admin").json()

    user = report()["users"][0]
    assert user["estimated"]
    prefix = f"{report()['month']},{user['id']},"
    header = "month,id,voice_eur\n"

    def load(rows):
        with db.SessionLocal.begin() as s:
            return import_totals(s, StringIO(header + rows))

    assert load(prefix + "0.00") == 1
    assert report()["voice_eur"] == 0 and not report()["users"][0]["estimated"]
    assert load(prefix + "1.236\n" + f"2000-01,{user['id']},12") == 2
    assert load(prefix + "1.236") == 1
    assert report()["voice_eur"] == 1.24
    for invalid in [prefix + "1", prefix + "-1", "2000-01,unknown,1", prefix + "nan"]:
        with pytest.raises(ValueError):
            load(prefix + "5\n" + invalid)
        assert report()["voice_eur"] == 1.24


def test_stale_library_and_reader_tabs(client, monkeypatch):
    book = upload(client)
    original = client.get(book).json()["state"]
    reading = dict(chapter=1, position=4, bookmarks=[dict(chapter=0, position=5)])
    clock = db.now()
    monkeypatch.setattr(db, "now", lambda: clock)
    assert client.put(book + "/reading", json=reading).status_code == 200
    clock += 100
    favorite = {"favorite": not original["favorite"]}
    assert client.put(book + "/favorite", json=favorite).json()["state"] == {**reading, **favorite}
    with db.SessionLocal() as s:
        assert s.get(db.Book, book.split("/")[-1]).last_read == clock - 100
    reading["position"] = 9
    assert client.put(book + "/reading", json=reading).json()["state"] == {**reading, **favorite}


@pytest.mark.parametrize("reclaimed", [False, True])
def test_long_chapter_lease(client, monkeypatch, reclaimed):
    book = upload(client)
    client.post(book + "/convert", json={**ORDER, "end": 0})
    clock = db.now()
    monkeypatch.setattr(db, "now", lambda: clock)
    calls = []

    def synthesize(text, voice, *, on_progress):
        nonlocal clock
        on_progress(0, 20)
        for i in range(20):
            calls.append(i)
            clock += 75
            assert composition.worker().claim() is None
            if reclaimed and i == 13:
                clock += library.LEASE
                assert composition.worker().claim()
            on_progress(i + 1, 20)
        return b"audio"

    monkeypatch.setattr(media, "synthesize", synthesize)
    assert composition.worker().run()
    assert len(calls) == (14 if reclaimed else 20)
    result = client.get(book).json()
    assert result["status"] == ("running" if reclaimed else "ready")
    assert result["progress"] == (0 if reclaimed else 100)
    assert result["eta"] is None


def test_progress_within_one_chapter_does_not_publish_or_charge_twice(client, monkeypatch):
    book = upload(client)
    selection = {**ORDER, "end": 0}
    client.post(book + "/convert", json=selection).raise_for_status()
    clock = db.now()
    monkeypatch.setattr(db, "now", lambda: clock)
    seen = []

    def synthesize(text, voice, *, on_progress):
        nonlocal clock
        for done, elapsed in [(0, 0), (25, 10), (75, 20), (100, 10)]:
            clock += elapsed
            on_progress(done, 100)
            detail = client.get(book).json()
            seen.append((detail["progress"], detail["eta"]))
            assert detail["status"] == "running" and not detail["chapters"][0]["ready"]
            assert client.post(book + "/convert", json=selection).is_success
            assert available(client) == 399500
            with db.SessionLocal() as s:
                assert s.query(db.Job).one().used == 0
                assert s.query(db.Generation).count() == 0
        return b"audio"

    monkeypatch.setattr(media, "synthesize", synthesize)
    assert composition.worker().run()
    assert seen == [(0, None), (25, 30), (75, 10), (99, 0)]
    result = client.get(book).json()
    assert result["progress"] == 100 and result["status"] == "ready"
    assert result["eta"] is None and available(client) == 399500
    with db.SessionLocal() as s:
        assert s.query(db.Generation).one().characters == 500
    assert not composition.worker().run()


def test_partial_chapter_failure_resets_progress_to_saved_audio(client, monkeypatch):
    monkeypatch.setattr(media, "parse_epub", lambda _: dict(
        title="Livre", author="Auteur", cover=None,
        chapters=[dict(title="I", text="a" * 500), dict(title="II", text="b" * 500)]))
    book = upload(client)
    client.post(book + "/convert", json=ORDER).raise_for_status()
    seen = []

    def synthesize(text, voice, *, on_progress):
        if text == TEXTS[0]:
            on_progress(1, 2)
            seen.append(client.get(book).json()["progress"])
            return b"audio"
        on_progress(1, 2)
        seen.append(client.get(book).json()["progress"])
        raise RuntimeError("interrupted")

    monkeypatch.setattr(media, "synthesize", synthesize)
    assert composition.worker().run()
    assert seen == [25, 75]
    result = client.get(book).json()
    assert result["status"] == "failed" and result["progress"] == 50
    assert result["eta"] is None and available(client) == 399500


def test_no_charge_for_unpublished_audio_after_last_chunk(client, monkeypatch):
    book = upload(client)
    client.post(book + "/convert", json={**ORDER, "end": 0}).raise_for_status()

    def synthesize(text, voice, *, on_progress):
        on_progress(1, 1)
        return b"audio"

    monkeypatch.setattr(media, "synthesize", synthesize)
    write = Mock(side_effect=OSError())
    monkeypatch.setattr(storage, "put", write)
    assert composition.worker().run()
    write.assert_called_once()
    result = client.get(book).json()
    assert result["progress"] == 0 and result["eta"] is None and result["status"] == "failed"
    assert not result["chapters"][0]["ready"] and available(client) == 400000


def test_upload_concurrent_replay_and_conflict(client):
    key = {"Idempotency-Key": str(uuid4())}

    def send(payload):
        return client.post(LIB, files={"file": ("sample.epub", payload)}, headers=key)

    available(client)
    with ThreadPoolExecutor(2) as pool:
        first, retry = pool.map(send, [b"abc", b"abc"])
    assert first.is_success and first.json()["id"] == retry.json()["id"]
    assert len(client.get(LIB).json()) == 1
    assert send(b"different").status_code == 409
    with db.SessionLocal() as s:
        assert s.query(db.Receipt).count() == 1
    assert client.delete(LIB + "/" + first.json()["id"]).is_success
    assert send(b"abc").status_code == 404
    assert not client.get(LIB).json()


def test_same_epub_in_two_tabs_reuses_audio_and_balance(client, tmp_path, monkeypatch):
    available(client)
    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(upload, [client, client])
    assert first == second and len(client.get(LIB).json()) == 1
    assert len(list(tmp_path.rglob("texts.json"))) == 1
    assert client.post(first + "/convert", json=ORDER).is_success
    assert composition.worker().run()
    assert client.put(first + "/favorite", json={"favorite": True}).is_success
    with db.SessionLocal.begin() as s:
        s.query(db.Receipt).delete()
    with monkeypatch.context() as m:
        m.setattr(media, "parse_epub", Mock(side_effect=AssertionError("Already imported")))
        m.setattr(storage, "put", Mock(side_effect=AssertionError("Already stored")))
        replay = client.post(LIB, files={"file": ("renamed.epub", b"sample")})
        assert replay.is_success and LIB + "/" + replay.json()["id"] == first
        assert replay.json()["state"]["favorite"] and replay.json()["status"] == "ready"
        assert "source_sha256" not in replay.json()
    assert client.post(first + "/convert", json=ORDER).is_success
    assert not composition.worker().run() and available(client) == 399497
    other = client.post(LIB, files={"file": ("sample.epub", b"revised")})
    assert other.is_success and LIB + "/" + other.json()["id"] != first
    assert client.delete(first).is_success
    assert upload(client) != first


def test_import_identity_is_private_and_bound_to_each_request(client, monkeypatch):
    original = upload(client)
    key = {"Idempotency-Key": str(uuid4())}
    def send(payload):
        return client.post(LIB, files={"file": ("book.epub", payload)}, headers=key)
    assert LIB + "/" + send(b"sample").json()["id"] == original
    assert send(b"different").status_code == 409
    other_id = db.uid()
    monkeypatch.setattr(auth, "identity", lambda _: (other_id, "another@example.test"))
    assert LIB + "/" + send(b"sample").json()["id"] != original
    assert len(client.get(LIB).json()) == 1


def test_legacy_import_checks_text_and_cover_before_reusing_book(client, tmp_path):
    original = upload(client)
    with db.SessionLocal.begin() as s:
        s.query(db.Book).one().source_sha256 = None
    assert upload(client) == original
    with db.SessionLocal.begin() as s:
        book = s.query(db.Book).one()
        assert book.source_sha256
        book.source_sha256 = None
    next(tmp_path.rglob("cover.jpg")).write_bytes(b"edited")
    assert upload(client) != original


def test_preview_once_even_while_pending(client, monkeypatch):
    from threading import Event
    url = upload(client) + "/preview"
    headers = {"Idempotency-Key": str(uuid4())}
    started, release = Event(), Event()

    def synth(*args):
        started.set()
        assert release.wait(5)
        return b"sample"

    fake = Mock(side_effect=synth)
    monkeypatch.setattr(media, "synthesize", fake)

    def send(chapter=0):
        return client.post(url, json=dict(voice="local-fr", chapter=chapter), headers=headers)

    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(send)
        assert started.wait(5)
        try:
            assert send().status_code == 409
        finally:
            release.set()
        assert first.result().content == b"sample"
    assert send().content == b"sample"
    assert send(1).status_code == 409
    assert fake.call_count == 1
    with db.SessionLocal() as s:
        assert s.query(db.Generation).count() == 1
        assert len(s.get(db.Account, auth.LOCAL_ID).previews) == 1


def test_old_conversion_retry_cannot_overwrite_a_new_voice(client):
    url = upload(client) + "/convert"
    key = {"Idempotency-Key": str(uuid4())}
    assert client.post(url, json=ORDER, headers=key).is_success
    assert composition.worker().run()
    other = dict(ORDER, voice="local-en")
    assert client.post(url, json=other, headers=key).status_code == 409
    assert client.post(url, json=other).is_success
    assert composition.worker().run()
    balance = available(client)
    retry = client.post(url, json=ORDER, headers=key)
    assert retry.json()["voice"] == "local-en"
    assert not composition.worker().run() and available(client) == balance
    client.event_hooks["request"].clear()
    assert client.post(url, json=ORDER).status_code == 422


def test_preview_failure_is_terminal_for_one_key(client, monkeypatch):
    book = upload(client)
    fake = Mock(side_effect=[OSError(), b"second attempt"])
    monkeypatch.setattr(media, "synthesize", fake)
    data = dict(voice="local-fr", chapter=0)
    key = {"Idempotency-Key": str(uuid4())}
    for _ in range(2):
        response = client.post(book + "/preview", headers=key, json=data)
        assert response.status_code == 503
        assert response.headers["Idempotency-Status"] == "failed"
    assert client.post(book + "/preview", json=data).content == b"second attempt"
    assert fake.call_count == 2


def test_receipts_scoped_to_account_and_pruned(client, monkeypatch):
    headers = {"Idempotency-Key": str(uuid4())}
    def send():
        return client.post(LIB, headers=headers, files={"file": ("sample.epub", b"sample")}).json()["id"]
    first = send()
    with monkeypatch.context() as m:
        m.setattr(auth, "identity", lambda _: ("another-reader", "other@example.test"))
        assert first != send()
    assert send() == first
    with db.SessionLocal.begin() as s:
        assert s.query(db.Receipt).count() == 2
        SqlStore(s).prune(db.now() + 86401)
        assert s.query(db.Receipt).count() == 0


def test_text_anchors_and_print_labels_survive_without_moving_audio(client, monkeypatch):
    labels = [dict(offset=0, label="xiv"), dict(offset=94, label="15")]
    monkeypatch.setattr(media, "parse_epub", lambda _: dict(
        title="Livre", author="Auteur", cover=None, chapters=[
            dict(title="Intro", text="🕊" * 500, print_pages=labels), dict(title="Fin", text="fin")]))
    book = upload(client)
    state = dict(chapter=0, position=4.5, anchor=501, bookmarks=[
        dict(chapter=0, position=0, anchor=0), dict(chapter=0, position=4.5, anchor=94)])
    assert client.put(book + "/reading", json=state).status_code == 200
    retrieved = client.get(LIB).json()[0]
    assert retrieved["chapters"][0]["print_pages"] == labels
    assert retrieved["state"] == {**state, "favorite": False}
    for bad in [{"anchor": -1}, {"anchor": 503}, {"bookmarks": [{**state["bookmarks"][0], "anchor": 503}]}]:
        assert client.put(book + "/reading", json={**state, **bad}).status_code in (400, 422)
    resume = client.put(book + "/reading", json={**state, "anchor": None}).json()["state"]
    assert "anchor" not in resume and resume["position"] == 4.5
    assert resume["bookmarks"] == state["bookmarks"]


def test_reimport_upgrades_legacy_book_only_if_retained_text_matches(client, monkeypatch):
    path = upload(client)
    with db.SessionLocal() as db_session:
        existing = db_session.get(db.Book, path.split("/")[-1])
        existing.chapters = [{k: v for k, v in c.items() if k != "print_pages"} for c in existing.chapters]
        db_session.commit()
    labels = [dict(offset=3, label="33")]
    for matches in [False, True]:
        monkeypatch.setattr(media, "parse_epub", lambda _: dict(
            title="Livre", author="Auteur", cover=b"jpeg",
            chapters=[dict(title=str(i), text=t if matches else t + "!", print_pages=labels if not i else [])
                      for i, t in enumerate(TEXTS)]))
        assert upload(client) == path
        shelf = client.get(LIB).json()
        assert len(shelf) == 1
        assert shelf[0]["chapters"][0].get("print_pages") == (labels if matches else None)


def test_timeline_only_in_authorized_chapter_text_and_replaced_on_voice_change(client, monkeypatch):
    from app.align_local import enrich
    text = "La mer est calme. Le jour se lève."
    monkeypatch.setattr(media, "parse_epub", lambda _: dict(
        title="Livre", author="Auteur", cover=None, chapters=[dict(title="Port", text=text)]))
    path = upload(client)
    url = path + "/chapters/0/text"
    assert client.get(url).json() == {"text": text}
    monkeypatch.setattr(media, "pauses", lambda _: [(5110, 390)])
    assert client.post(path + "/convert", json={**ORDER, "end": 0}).status_code == 200
    assert composition.worker().run()
    assert "timeline" not in client.get(path).json()["chapters"][0]
    content = client.get(url).json()
    assert content["timeline"]["method"] == "pauses"
    assert content["timeline"]["sentences"][1] == dict(offset=18, ms=5110)
    quota = available(client)
    ident = path.split("/")[-1]
    audio = client.get(path + "/chapters/0/audio").content
    words = [dict(word=w, start=i*1.25) for i, w in enumerate(text.split())]
    recognize = Mock(return_value=words)
    assert enrich(ident, 0, recognize)[0] == 2
    assert enrich(ident, 0, recognize) is None
    recognize.assert_called_once_with(audio, "fr")
    assert client.get(url).json()["timeline"]["method"] == "words"
    assert client.get(path + "/chapters/0/audio").content == audio
    assert available(client) == quota
    monkeypatch.setattr(media, "pauses", Mock(side_effect=RuntimeError()))
    assert client.post(path + "/convert", json=dict(voice="local-en", start=0, end=0)).status_code == 200
    assert composition.worker().run()
    assert client.get(path).json()["status"] == "ready"
    assert client.get(url).json()["timeline"]["method"] == "estimated"
    assert available(client) == quota - len(text)


def test_invite_only_grants_once_blocks_purchases_and_deduplicates_wake(client, monkeypatch):
    owner = str(uuid4())
    clock = [1_800_000_000]
    monkeypatch.setattr(db, "now", lambda: clock[0])
    monkeypatch.setattr(composition, "now", db.now)
    monkeypatch.setenv("MODE", "cloud")
    monkeypatch.setenv("BETA_USER_IDS", owner)
    monkeypatch.setenv("LISEO_INVITE_ONLY", "1")
    monkeypatch.setattr(auth, "MODE", "cloud")
    monkeypatch.setattr(auth, "verify", lambda token: (token, "reader@example.test"))
    monkeypatch.setattr(storage, "_cloud", lambda: False)
    start = Mock()
    monkeypatch.setattr(composition.cloud_jobs, "dispatch", start)

    assert client.get(LIB).status_code == 401
    client.headers["authorization"] = "Bearer " + str(uuid4())
    assert client.get(LIB).status_code == 403
    client.headers["authorization"] = "Bearer " + owner
    status = client.get(API + "/account").json()
    assert status["available"] == 400_000 and status["monthly_price_cents"] == 0
    assert status["topups"] == [] and not status["local"] and status["admin"]
    assert client.post(API + "/checkout", json=dict(product="200", request_id=str(uuid4()))).status_code == 404
    assert client.post(API + "/portal", headers={"Idempotency-Key": str(uuid4())},
                       json={"cancel_pending": True}).status_code == 404
    assert client.post(API + "/webhooks/stripe").status_code == 404

    ident = upload(client)
    order = dict(voice="fr-FR-Wavenet-G", start=0, end=0)
    key = {"Idempotency-Key": str(uuid4())}
    for headers in (key, key, {}):
        assert client.post(ident + "/convert", json=order, headers=headers).status_code == 200
    assert available(client) == 399_500
    assert client.get(LIB).json()[0]["status"] == "queued"
    start.assert_called_once_with()
    clock[0] += 121
    client.get(LIB)
    assert start.call_count == 2  # recover a missing launch without charging again
    assert composition.worker().run()
    assert client.get(LIB).json()[0]["status"] == "ready"
    assert available(client) == 399_500
    clock[0] = status["expires_at"] + 1
    assert available(client) == 0
    with db.SessionLocal() as session:
        credit = session.query(db.Credit).one()
        assert credit.cents == 0 and credit.remaining == 399_500


def old_recording(client, monkeypatch):
    line = "Jean 3:16"
    text = line + "\n\n" + line
    monkeypatch.setattr(media, "parse_epub", lambda _: dict(
        title="Essai", author="Auteur", cover=None, chapters=[dict(title="I", text=text)]))
    monkeypatch.setattr(media, "pauses", lambda _: [(2000, 500)])
    monkeypatch.setattr(media, "duration", lambda data: 5 if data == b"fixed" else 4)
    path = upload(client)
    assert client.post(path + "/convert", json=dict(ORDER, end=0)).status_code == 200
    assert composition.worker().run()
    root = path + "/chapters/0"
    assert client.get(root + "/repair").json()["state"] == "current"
    with db.SessionLocal.begin() as s:
        book = s.get(db.Book, path.split("/")[-1])
        part = dict(book.chapters[0])
        part.pop("pronunciation")
        part["timeline"] = dict(method="pauses", words=[], sentences=[
            dict(ms=0, offset=0), dict(ms=2000, offset=11)])
        book.chapters = [part]
    return root


def test_repair_deduplicates_charge_and_reversibly_moves_bookmarks(client, monkeypatch):
    c = client
    root = old_recording(c, monkeypatch)
    original = c.get(root + "/audio").content
    url = root + "/repair"
    point = dict(chapter=0, position=3)
    assert c.put(root.split("/chapters")[0]+"/reading",
                 json=dict(point, bookmarks=[point])).status_code == 200
    quote = c.get(url).json()
    assert (quote["state"], quote["count"], quote["characters"]) == ("available", 2, 9)
    synth = Mock(return_value=b"replacement")
    monkeypatch.setattr(media, "synthesize", synth)
    def splice(audio, edits):
        assert audio == original and len(list(edits)) == 2
        return b"fixed", b"before", b"after", [[0, 1750, 0, 2250], [1750, 4000, 2250, 5000]]
    monkeypatch.setattr(media, "splice", splice)
    before = available(c)
    data = dict(action="correct", revision=quote["revision"])
    key = {"Idempotency-Key": str(uuid4())}
    assert c.post(url, json=dict(data, revision="a"*64)).status_code == 409
    for headers in [key, key, {}]:
        assert c.post(url, json=data, headers=headers).status_code == 200
    assert composition.worker().run() and not composition.worker().run()
    synth.assert_called_once_with("Jean 3:16", "local-fr")
    assert available(c) == before - 9
    assert c.post(url, json=data, headers=key).status_code == 200
    assert c.get(root + "/audio").content == b"fixed"
    assert c.get(url + "/before", headers={"Range":"bytes=0-2"}).content == b"bef"
    assert c.get(url + "/after").content == b"after"
    state = c.get(LIB).json()[0]["state"]
    assert state["position"] > 3 and state["position"] == state["bookmarks"][0]["position"]
    for action, expected in [("restore", original), ("apply", b"fixed")]:
        revision = c.get(url).json()["revision"]
        assert c.post(url, json=dict(action=action, revision=revision)).status_code == 200
        assert c.get(root + "/audio").content == expected
        if action == "restore":
            assert c.get(LIB).json()[0]["state"]["position"] == 3
    assert available(c) == before - 9 and not composition.worker().run()


def test_repair_skips_unreliable_cuts_and_keeps_original_on_error(client, monkeypatch):
    root = old_recording(client, monkeypatch)
    url = root + "/repair"
    old = client.get(root + "/audio").content
    before = available(client)
    with monkeypatch.context() as m:
        m.setattr(media, "pauses", lambda _: [])
        assert client.get(url).json()["state"] == "unsafe"
        assert client.post(url, json=dict(action="correct", revision="a"*64)).status_code == 409
        assert available(client) == before
    quote = client.get(url).json()
    monkeypatch.setattr(media, "splice", Mock(side_effect=ValueError("truncated")))
    assert client.post(url, json=dict(action="correct", revision=quote["revision"])).status_code == 200
    assert composition.worker().run()
    assert client.get(root + "/audio").content == old
    assert client.get(url + "/after").status_code == 404
    assert available(client) == before


def test_discovery_does_not_create_paid_rights_for_300_verified_users(client, monkeypatch):
    # Simulate the identity provider only. No emails, external accounts or real conversions.
    monkeypatch.setattr(auth, "MODE", "cloud")
    monkeypatch.setenv("BETA_USER_IDS", str(uuid4()))
    monkeypatch.setenv("ADMIN_USER_IDS", "")
    users = {str(uuid4()): (str(uuid4()), f"guest{n}@example.test") for n in range(300)}
    monkeypatch.setattr(auth, "verify", users.get)

    def visit(token):
        response = client.post(API + "/session", headers={"Authorization": "Bearer " + token})
        assert response.status_code == 403
        assert response.headers["X-Liseo-Access"] == "discovery"
        assert "set-cookie" not in response.headers

    with ThreadPoolExecutor(max_workers=10) as pool:
        list(pool.map(visit, users))
    with db.SessionLocal() as s:
        assert s.query(db.Account).count() == 0
        assert s.query(db.Job).count() == 0
