from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app import auth, billing, books, db, main, media, storage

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
    session = sessionmaker(bind=engine, expire_on_commit=False)
    for module in (db, books, billing):
        monkeypatch.setattr(module, "SessionLocal", session)
    monkeypatch.setattr(media, "parse_epub", lambda _: dict(
        title="Livre", author="Auteur", cover=b"jpeg",
        chapters=[dict(title=str(i), text=t) for i, t in enumerate(TEXTS)]))
    monkeypatch.setattr(media, "synthesize", lambda text, voice, **kwargs: text.encode() + b"audio")
    monkeypatch.setattr(media, "duration", lambda _: 10)
    # No lifespan here. Advance the worker explicitly between assertions.
    c = TestClient(main.app, base_url="https://testserver")
    yield c
    c.close()
    engine.dispose()


def upload(c):
    response = c.post(LIB, files={"file": ("sample.epub", b"sample")})
    assert response.status_code == 200, response.text
    return LIB + "/" + response.json()["id"]


def available(c):
    return c.get(API + "/account").json()["available"]


def test_order_resume_dedup_range_state(client):
    c = client
    book = upload(c)
    with ThreadPoolExecutor(2) as pool:
        orders = list(pool.map(lambda _: c.post(book + "/convert", json=ORDER), [0, 1]))
    assert [o.status_code for o in orders] == [200, 200]
    assert available(c) == 399497
    claimed, _ = books._claim()
    assert not books.run_job()
    with db.SessionLocal.begin() as s:
        s.get(db.Job, claimed.id).expires = 0
    assert books.run_job()
    assert not books.run_job()
    assert not books._chapter_done(claimed, 0, b"stale", 1, db.now(), 0)
    detail = c.post(book + "/convert", json=ORDER).json()
    assert detail["progress"] == 100 and detail["status"] == "ready"
    assert detail["chapters"][0]["voice"] == ORDER["voice"]
    assert "file" not in detail["chapters"][0]
    assert not books.run_job() and available(c) == 399497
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
        assert books.run_job()
    detail = c.get(book).json()
    assert detail["status"] == "failed" and "private" not in detail["error"]
    assert detail["chapters"][0]["ready"] and available(c) == 399500
    c.post(book + "/convert", json=ORDER)
    assert available(c) == 399497
    assert c.delete(book).status_code == 204
    assert not books.run_job() and available(c) == 399500
    assert not list(tmp_path.rglob("*.mp3"))


def test_isolation_and_expiry(client, monkeypatch):
    c = client
    book = upload(c)
    c.post(book + "/convert", json=ORDER)
    books.run_job()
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
    monkeypatch.setattr(books, "MAX_UPLOAD", 1)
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


def test_wave_option_gates_generation_but_never_replay(client, monkeypatch):
    # Keep isolated local storage, simulated checkout and the fake TTS worker.
    with monkeypatch.context() as m:
        m.setenv("MODE", "cloud")
        catalog = media.voices()
    monkeypatch.setattr(media, "voices", lambda: catalog)
    book = upload(client)
    voices = client.get(API + "/voices").json()
    assert voices[0]["id"] == "fr-FR-HenriNeural" and not voices[0]["requires_wave"]
    wave = dict(voice="fr-FR-Wavenet-G", start=0, end=0)
    sample = dict(voice=wave["voice"], chapter=0)
    assert client.post(book + "/preview", json=sample).status_code == 402
    for v in voices:
        if v["requires_wave"]:
            assert client.post(book + "/convert", json=dict(wave, voice=v["id"])).status_code == 402
    assert available(client) == 400_000 and not books.run_job()
    assert client.post(book + "/convert", json=dict(wave, voice=voices[0]["id"])).is_success
    assert books.run_job() and available(client) == 399_500
    pay = dict(product="wave", request_id=str(uuid4()))
    assert client.post(API + "/checkout", json=pay).is_success
    assert client.post(book + "/preview", json=sample).is_success
    assert available(client) == 399_500
    assert client.post(book + "/convert", json=wave).is_success
    assert available(client) == 399_000
    with db.SessionLocal.begin() as s:
        receipt = s.query(billing.Credit).filter_by(product="wave").one()
        receipt.expires = db.now()
    assert books.run_job()
    assert client.get(book + "/chapters/0/audio").is_success
    assert client.post(book + "/preview", json=sample).status_code == 402
    assert client.post(book + "/convert", json=dict(wave, end=1)).status_code == 402
    assert available(client) == 399_000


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

    monkeypatch.setattr(auth.httpx, "get", get)
    assert c.get(book + "/cover").status_code == 401
    assert c.post(API + "/session", headers={"Authorization": "Bearer fake"}).status_code == 401
    monkeypatch.setenv("BETA_USER_IDS", "")
    monkeypatch.setenv("ADMIN_USER_IDS", "")
    assert c.post(API + "/session", headers={"Authorization": "Bearer valid"}).status_code == 403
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
    assert books.run_job()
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
    monkeypatch.setattr(books, "now", lambda: clock)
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
    monkeypatch.setattr(books, "now", lambda: clock)
    calls = []

    def synthesize(text, voice, *, before_chunk):
        nonlocal clock
        for i in range(20):
            before_chunk()
            calls.append(i)
            clock += 75
            assert books._claim() is None
            if reclaimed and i == 13:
                clock += books.LEASE
                assert books._claim()
        return b"audio"

    monkeypatch.setattr(media, "synthesize", synthesize)
    assert books.run_job()
    assert len(calls) == (14 if reclaimed else 20)
    assert client.get(book).json()["status"] == ("running" if reclaimed else "ready")
