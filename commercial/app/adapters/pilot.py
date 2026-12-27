"""The non-public pilot schema only. Never copy Auth credentials or book metadata."""
from sqlalchemy import BigInteger, Column, Integer, String, Uuid, func, select, text
from sqlalchemy.orm import declarative_base

from .. import db
from .sql import SqlStore


class Access(declarative_base()):
    __tablename__ = "beta_access"
    user_id = Column(Uuid(as_uuid=False), primary_key=True)
    status = Column(String, nullable=False)
    requested = Column(BigInteger)
    valid_until = Column(BigInteger, nullable=False, default=0)
    revision = Column(Integer, nullable=False, default=1)


class PilotStore(SqlStore):
    def directory(self):
        return self.session.execute(text(
            "SELECT id, email, joined FROM liseo_pilot.confirmed_readers() ORDER BY joined DESC"
        )).mappings().all()

    def access(self, uid):
        return self.session.get(Access, uid, populate_existing=True)

    def enroll(self, uid, status, requested=None):
        entry = Access(user_id=uid, status=status, requested=requested, valid_until=0, revision=1)
        self.session.add(entry)
        return entry

    def occupied(self, ts):
        return self.session.scalar(select(func.count()).select_from(Access).where(
            Access.status == "active", Access.valid_until > ts))

    def seats(self):
        return {r.user_id: r for r in self.session.scalars(select(Access))}

    def member(self, uid, email):
        if self.reader(uid):
            return self.lock(uid)
        account = db.Account(id=uid, email=email)
        self.session.add(account)
        self.session.flush()
        return account

    def balances(self):
        return dict(self.session.execute(select(db.Account.id, db.Credit.remaining)
                    .join(db.Credit, db.Account.id == db.Credit.user_id)
                    .where(db.Credit.product == "essential",
                           db.Credit.expires == db.Account.expires_at)).all())

    def running(self, uid):
        return self.session.scalar(select(db.Job.id).filter_by(user_id=uid).limit(1)) is not None

    def totals(self):
        # A book counts once when at least one chapter is playable. Do not fetch
        # chapter JSON (which also includes potentially large word timelines).
        if self.session.get_bind().dialect.name == "postgresql":
            playable = "jsonb_path_exists(chapters::jsonb, '$[*] ? (@.ready == true)')"
        else:
            playable = "exists (select 1 from json_each(chapters) where json_extract(value,'$.ready')=1)"
        books = self.session.scalar(text("select count(*) from books where " + playable))
        costs = dict(self.session.execute(select(db.Generation.azure, func.sum(db.Generation.characters))
                     .group_by(db.Generation.azure)).all())
        return books, sum(costs.values()), costs.get(True, 0)
