"""Composition root for API requests and background jobs."""
import os
from contextlib import contextmanager

from . import beta, db, media, storage
from .adapters import cloud_jobs, mail, payments, supabase
from .adapters.sql import SqlStore
from .core.commerce import Commerce
from .core.identity import provision
from .core.ledger import Ledger
from .core.library import Library
from .core.maintenance import maintain
from .core.reporting import report
from .core.worker import Worker

MODE = db.MODE
now = db.now


def get_db():
    with db.SessionLocal() as session:
        yield session


@contextmanager
def stores():
    with db.SessionLocal() as session:
        yield SqlStore(session)


def ledger(session):
    return Ledger(SqlStore(session), db.now)


def existing_reader(session, owner):
    return SqlStore(session).reader(owner)


def verify(token):
    return supabase.verify(token)


def reader(session, owner, email, demo):
    return provision(ledger(session), owner, email, demo=demo, invited=beta.enabled())


def commerce(session):
    gateway = None if payments.local() else payments.StripePayments()
    return Commerce(ledger(session), gateway, payments.azure_enabled())


def management(session, admin):
    return report(SqlStore(session), db.now(), admin=admin)


def worker():
    return Worker(stores, storage, media, db.now)


def library(session):
    store = SqlStore(session)

    def wake(owner):
        if store.claim_dispatch(owner, now()):
            cloud_jobs.dispatch()

    return Library(store, storage, media, media.parse_epub, db.now, worker().clean,
                   wake=wake if beta.enabled() else None)


def maintenance():
    maintain(stores, db.now, mail.send_mail)


def _redact(event, hint):
    # Diagnostic types and source locations only. Even exception values may contain text.
    values = event.get("exception", {}).get("values", [])
    if not values:
        return None
    safe = [{k: e[k] for k in ("type", "module") if k in e} for e in values]
    for target, source in zip(safe, values):
        target["stacktrace"] = {"frames": [
            {k: frame[k] for k in ("module", "function", "lineno") if k in frame}
            for frame in source.get("stacktrace", {}).get("frames", [])]}
    return {"event_id": event["event_id"], "level": "error", "exception": {"values": safe}}


def setup():
    if beta.enabled():
        beta.validate()
    else:
        payments.check_config()
    storage.validate_config()
    media.validate_config()
    db.init_db()
    if db.MODE == "cloud" and os.getenv("SENTRY_DSN"):
        import sentry_sdk
        sentry_sdk.init(send_default_pii=False, traces_sample_rate=0, max_request_body_size="never",
                        include_local_variables=False, before_send=_redact)
