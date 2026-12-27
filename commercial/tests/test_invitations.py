from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from app import auth, beta, db, invitations
from app.adapters.pilot import PilotStore
from test_books import client, API

PANEL = API + "/admin/beta"
ASK = API + "/beta/request"
OWNER = str(uuid4())
READERS = [str(uuid4()) for _ in range(12)]
NOW = 1820000000


def headers(uid, key=None):
    return {"Authorization": "Bearer " + uid, "Idempotency-Key": key or str(uuid4())}


@pytest.fixture
def pilot(client, monkeypatch):
    users = {u: dict(id=u, email=f"person{i}@example.test", joined=NOW)
             for i, u in enumerate([OWNER] + READERS)}
    monkeypatch.setattr(auth, "MODE", "cloud")
    monkeypatch.setattr(auth, "verify", lambda u: (u, users[u]["email"]) if u in users else None)
    monkeypatch.setattr(PilotStore, "directory", lambda _s: list(users.values()))
    monkeypatch.setattr(beta, "enabled", lambda: True)
    monkeypatch.setenv("BETA_USER_IDS", OWNER)
    monkeypatch.setenv("SESSION_SECRET", "s"*32)
    monkeypatch.setattr(invitations, "now", lambda: NOW)
    monkeypatch.setattr(auth, "now", lambda: NOW)
    with db.SessionLocal.begin() as s:
        s.add(db.Account(id=OWNER, email=users[OWNER]["email"]))
    return client


def change(c, uid, op="approve", version=0, key=None, **extra):
    return c.post(PANEL + "/" + uid, json=dict(action=op, revision=version, **extra),
                  headers=headers(OWNER, key))


def panel(c):
    r = c.get(PANEL, headers=headers(OWNER))
    assert r.status_code == 200, r.text
    return r.json()


def test_approval_and_revocation(pilot, monkeypatch):
    c = pilot
    who = READERS[0]
    assert c.get(PANEL).status_code == 401
    assert c.get(PANEL, headers=headers(who)).status_code == 403
    assert c.post(PANEL+"/"+who, headers=headers(who),
                  json=dict(action="approve", revision=0)).status_code == 403
    assert change(c, OWNER).status_code == 403
    assert c.get(ASK, headers=headers(who)).json()["status"] == "discovery"
    for _ in range(2):
        assert c.post(ASK, headers=headers(who)).json()["status"] == "pending"
    assert panel(c)["readers"][1]["revision"] == 1
    assert change(c, who).status_code == 409
    key = str(uuid4())
    for _ in range(2):
        assert change(c, who, version=1, key=key).status_code == 204
    assert c.post(API+"/session", headers=headers(who)).status_code == 204
    assert c.get(API+"/account", headers=headers(who)).json()["admin"] is False
    assert c.get(API+"/account", headers=headers(OWNER)).json()["admin"] is True
    assert c.get(PANEL, headers=headers(who)).status_code == 403
    person = panel(c)["readers"][1]
    assert person["valid_until"] == NOW + 30*86400 and person["remaining"] == 400000
    assert change(c, who, "balance", 2, previous=4, remaining=123).status_code == 409
    assert change(c, who, "balance", 2, previous=400000, remaining=-1).status_code == 422
    assert change(c, who, "balance", 2, previous=400000, remaining=123).status_code == 204
    key = str(uuid4())
    for _ in range(2):
        assert change(c, who, "extend", 3, key, days=4).status_code == 204
    assert panel(c)["readers"][1]["valid_until"] == NOW + 34*86400
    assert change(c, who, "suspend", 4).status_code == 204
    assert c.get(API+"/books", headers=headers(who)).status_code == 403
    assert c.get(API+"/books/test/chapters/0/audio").status_code == 401
    assert panel(c)["active"] == 0
    assert c.post(ASK, headers=headers(who)).json()["status"] == "suspended"
    assert change(c, who, "resume", 5).status_code == 204
    assert panel(c)["readers"][1]["remaining"] == 123
    monkeypatch.setattr(invitations, "now", lambda: NOW + 35*86400)
    assert panel(c)["active"] == 0
    assert change(c, who, "extend", 6, days=1).status_code == 204
    person = panel(c)["readers"][1]
    assert person["remaining"] == 123 and person["valid_until"] == NOW + 36*86400


def test_last_seat_race(pilot):
    c = pilot
    for uid in READERS[:9]:
        assert change(c, uid).status_code == 204
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda u: change(c, u).status_code, READERS[9:11]))
    assert sorted(results) == [204, 409]
    assert panel(c)["active"] == 10
    assert change(c, READERS[0], "suspend", 1).status_code == 204
    assert change(c, READERS[11]).status_code == 204
    assert change(c, READERS[0], "resume", 2).status_code == 409
    assert panel(c)["active"] == 10
