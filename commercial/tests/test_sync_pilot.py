from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db, sync_pilot


def test_transfer_rolls_back_replays_and_keeps_new_progress(tmp_path):
    source = create_engine("sqlite:///" + str(tmp_path / "library.db"))
    target = create_engine("sqlite://")
    for engine in (source, target):
        db.Base.metadata.create_all(engine)
    owner = str(uuid4())
    with Session(source) as s, s.begin():
        s.add(db.Account(id=owner, email="sample@example.test"))
        s.add(db.Credit(id=47, receipt="receipt", user_id=owner, product="monthly",
                        cents=0, expires=300, purchased=1, remaining=8))
        s.add(db.Reservation(user_id=owner, job_id="job", parts=[[47, 2]], used=2))
        s.add(db.Book(user_id=owner, title="Livre", author="Auteur", size=64,
                      cover=False, chapters=[{"title": "Le départ"}],
                      state={"favorite": True, "page": 9, "chapter": 0, "position": 25,
                             "bookmarks": [{"chapter": 0, "page": 4, "position": 1.2}]}))
    readonly = sync_pilot.local_database(tmp_path)
    rows = sync_pilot.snapshot(readonly)
    readonly.dispose()
    with pytest.raises(IntegrityError):
        sync_pilot.import_rows({**rows, "books": rows["books"] * 2}, target)
    with Session(target) as s:
        assert s.scalar(select(func.count()).select_from(db.Account)) == 0
    assert sync_pilot.import_rows(rows, target)
    assert not sync_pilot.import_rows(rows, target)
    with Session(target) as s, s.begin():
        assert s.scalar(select(db.Reservation)).parts == [[s.scalar(select(db.Credit.id)), 2]]
        book = s.scalar(select(db.Book))
        assert book.state["bookmarks"][0]["page"] == 4
        book.state = {**book.state, "page": 15}
    with pytest.raises(RuntimeError, match="divergent"):
        sync_pilot.import_rows(rows, target)
    assert sync_pilot.snapshot(source)["books"][0]["state"]["page"] == 9
    assert sync_pilot.snapshot(target)["books"][0]["state"]["page"] == 15
    source.dispose()
    target.dispose()


def test_pilot_never_uses_another_project_or_the_commercial_schema(monkeypatch):
    project = "x" * 20
    settings = dict(LISEO_POSTGRES="1", LISEO_PG_HOST="aws-1-eu-west-3.pooler.supabase.com",
                    LISEO_PG_PROJECT=project, LISEO_PG_PASSWORD="a" * 45, DATABASE_URL="",
                    LISEO_SUPABASE_AUTH="1", LISEO_R2="1", R2_BUCKET="liseo-pilot-eu",
                    SUPABASE_URL=f"https://{project}.supabase.co")
    for key, value in settings.items():
        monkeypatch.setenv(key, value)
    engine = db._engine()
    assert engine.url.username == f"liseo_pilot_api.{project}"
    assert engine.url.database == "postgres"
    engine.dispose()
    for key, value in [("LISEO_SUPABASE_AUTH", "0"), ("LISEO_R2", "0"),
                       ("R2_BUCKET", "liseo-private-eu"), ("LISEO_PG_HOST", "test.invalid"),
                       ("LISEO_PG_PROJECT", "z" * 20), ("DATABASE_URL", "postgresql://test")]:
        with monkeypatch.context() as m, pytest.raises(RuntimeError):
            m.setenv(key, value)
            db._engine()
