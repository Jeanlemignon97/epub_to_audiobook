"""Persistence and database locking. No HTTP, provider or use-case imports."""
from datetime import UTC, datetime

from sqlalchemy import case, delete, func, select, update
from sqlalchemy.exc import IntegrityError

from .. import db
from ..core.errors import Failure
from ..db import (Account, Book as Record, Cleanup, Credit, Generation, Job,
                  Message, Order, Receipt, Reservation, VoiceCost)
from ..narration.domain import TOPUPS


class SqlStore:
    def __init__(self, session):
        self.session = session

    def commit(self):
        self.session.commit()

    def rollback(self):
        self.session.rollback()

    def lock(self, owner):
        return db.lock_account(self.session, owner)

    def reader(self, owner):
        return self.session.get(Account, owner)

    def create_reader(self, owner, email):
        user = Account(id=owner, email=email)
        self.session.add(user)
        try:
            self.session.flush()
            return user, True
        except IntegrityError:
            self.rollback()
            return self.lock(owner), False

    def exists(self, user, key):
        return self.session.get(Receipt, (user.id, str(key))) is not None

    def receipt(self, owner, key):
        return self.session.get(Receipt, (owner, key), populate_existing=True)

    def create_receipt(self, owner, key):
        row = Receipt(user_id=owner, request_id=key)
        self.session.add(row)
        return row

    def prune(self, ts):
        self.session.execute(delete(Receipt).where(Receipt.expires <= ts))

    def notification(self, **values):
        if not self.session.get(Message, values["id"]):
            self.session.add(Message(**values))
            self.session.flush()

    def message(self, ts):
        return self.session.scalar(select(Message).where(Message.due <= ts)
            .order_by(Message.due).limit(1).with_for_update(skip_locked=True))

    def inactive(self, cutoff):
        return self.session.scalars(select(Account.id).where(
            Account.expires_at > 0, Account.expires_at <= cutoff)).all()

    def term(self, owner, expires):
        return self.session.scalar(select(Credit).filter_by(
            user_id=owner, product="essential", expires=expires))

    def paid(self, receipt):
        return self.session.scalar(select(Credit.id).filter_by(receipt=receipt)) is not None

    def record_credit(self, **values):
        self.session.add(Credit(**values))
        self.session.flush()

    def credits(self, reader, ts, azure):
        return self.session.scalars(select(Credit).where(
            Credit.user_id == reader.id, Credit.expires > ts, Credit.remaining > 0,
            Credit.product == "azure" if azure else Credit.product.in_(("essential", *TOPUPS)),
            (Credit.product != "essential") | (Credit.expires == reader.expires_at)
        ).order_by((Credit.product == "essential").desc(), Credit.purchased, Credit.id)).all()

    def reservation(self, owner, job):
        return self.session.get(Reservation, (owner, job))

    def reserve(self, **values):
        self.session.add(Reservation(**values))
        self.session.flush()

    def refund(self, credit, count):
        self.session.get(Credit, credit).remaining += count

    def order(self, owner, key):
        return self.session.get(Order, (owner, key))

    def pending(self, owner, product, ts):
        return self.session.scalar(select(Order).where(
            Order.user_id == owner, Order.product == product, Order.expires > ts))

    def record_order(self, **values):
        self.session.add(Order(**values))

    def customer_owner(self, customer):
        return self.session.scalar(select(Account.id).filter_by(customer_id=customer))

    def session_order(self, owner, reference):
        return self.session.scalar(select(Order).filter_by(session_id=reference, user_id=owner))

    def activity(self, start, ts):
        active = set(self.session.scalars(select(Account.id).where(Account.expires_at > ts)))
        opening = set(self.session.scalars(select(Credit.user_id).where(
            Credit.product == "essential", Credit.purchased < start, Credit.expires >= start)))
        extras = self.session.execute(select(Credit.product, Credit.cents).where(
            Credit.product != "essential", Credit.purchased >= start, Credit.purchased <= ts)).all()
        return active, opening, extras

    def find(self, owner, ident):
        return self.session.scalar(select(Record).filter_by(id=ident, user_id=owner))

    def imported(self, owner, digest):
        return self.session.scalar(select(Record).filter_by(user_id=owner, source_sha256=digest)
                                   .execution_options(populate_existing=True))

    def unindexed(self, owner, title, author):
        return self.session.scalars(select(Record).filter_by(
            user_id=owner, source_sha256=None, title=title, author=author)
            .order_by(Record.last_read.desc(), Record.id)).all()

    def library(self, owner):
        return self.session.scalars(select(Record).filter_by(user_id=owner)
            .order_by(Record.last_read.desc(), Record.id)).all()

    def add_book(self, **values):
        book = Record(**values)
        self.session.add(book)
        return book

    def remove_book(self, book):
        self.session.delete(book)

    def stage(self, path, expires):
        self.session.add(Cleanup(key=path, due=expires))

    def discard(self, path):
        item = self.session.get(Cleanup, path)
        if item:
            item.due = 0

    def publish(self, path, ts):
        # A concurrent cleanup can reclaim expired staged objects.
        deleted = self.session.execute(delete(Cleanup).where(
            Cleanup.key == path, Cleanup.due > ts))
        if deleted.rowcount != 1:
            raise Failure("unavailable", "Enregistrement expiré.")

    def due_objects(self, ts):
        return self.session.scalars(select(Cleanup).where(Cleanup.due <= ts)
            .order_by(Cleanup.due).limit(50).with_for_update(skip_locked=True)).all()

    def cleaned(self, item):
        self.session.delete(item)

    def generation(self, owner, count, azure):
        self.session.add(Generation(user_id=owner, characters=count, azure=azure))

    def job(self, book_id):
        return self.session.scalar(select(Job).filter_by(book_id=book_id))

    def enqueue(self, **values):
        self.session.add(Job(**values))

    def remove_job(self, job):
        self.session.delete(job)
        self.session.flush()

    def job_by_id(self, ident):
        return self.session.get(Job, ident)

    def claim_dispatch(self, owner, ts):
        # Keep the job immediately claimable by the worker. The atomic update
        # deduplicates API retries and polls until the worker has its own lease.
        changed = self.session.execute(update(Job).where(
            Job.user_id == owner, Job.expires <= ts - 125
        ).values(expires=ts - 5).execution_options(synchronize_session=False))
        self.commit()
        return changed.rowcount > 0

    def due_jobs(self, ts):
        return self.session.execute(select(Job.id, Job.user_id).where(
            Job.expires <= ts).order_by(Job.created).limit(10)).all()

    def usage(self, since: int):
        db = self.session
        generated = db.execute(select(
            Generation.user_id, func.sum(Generation.characters),
            func.sum(case((Generation.azure, Generation.characters), else_=0)),
        ).where(Generation.created >= since).group_by(Generation.user_id)).all()
        chars = {owner: total for owner, total, _ in generated}
        azure = {owner: n for owner, _, n in generated}
        sizes = dict(db.execute(select(Record.user_id, func.sum(Record.size))
                                .group_by(Record.user_id)).all())
        month = datetime.fromtimestamp(since, UTC).strftime("%Y-%m")
        costs = {owner: micros / 1_000_000 for owner, micros in db.execute(
            select(VoiceCost.user_id, VoiceCost.micros).filter_by(month=month))}
        return [dict(user_id=k, characters=int(chars.get(k, 0)), azure_characters=int(azure.get(k, 0)),
                     bytes=int(sizes.get(k, 0)),
                     cost_eur=costs.get(k)) for k in chars.keys() | sizes.keys() | costs.keys()]
