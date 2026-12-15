import hmac
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
import stripe
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app import billing as b, composition, db as database
from app.adapters import payments
from app.core.errors import Failure
from app.core.ledger import DAY, Ledger, anniversary
from app.narration.domain import PRICES
from app.auth import LOCAL_ID
from app.db import Book, Cleanup


@pytest.fixture
def store(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'ledger.db'}")
    database.Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(database, "SessionLocal", factory)
    monkeypatch.setenv("MODE", "local")
    with factory() as db:
        user = database.Account(id=LOCAL_ID, email="a@example.test")
        db.add(user)
        db.commit()
        yield db, user
    engine.dispose()


def purchase(product="200"):
    return b.Purchase(product=product, request_id=uuid4())


def test_fifo_partial_refund_and_renew(store, monkeypatch):
    db, user = store
    composition.ledger(db).ensure_account(user)
    composition.ledger(db).ensure_account(user)
    order = purchase()
    b.checkout(order, user, db)
    b.checkout(order, user, db)
    b.checkout(purchase("400"), user, db)
    with pytest.raises(Failure):
        b.checkout(b.Purchase(product="400", request_id=order.request_id), user, db)
    with pytest.raises(Failure):
        composition.ledger(db).reserve(user, "too big", 1_000_001)
    assert composition.ledger(db).balance(user)["available"] == 1_000_000
    for _ in range(2):
        composition.ledger(db).reserve(user, "j", 900_000)
    assert composition.ledger(db).balance(user)["available"] == 100_000
    for _ in range(2):
        composition.ledger(db).settle(user, "j", 500_000)
    assert list(db.scalars(select(database.Credit.remaining).order_by(database.Credit.id))) == [0, 100000, 400000]
    b.portal(b.PortalAction(cancel_pending=True), uuid4(), user, db)
    assert user.cancel_pending and composition.ledger(db).balance(user)["available"] == 500000
    expires = user.expires_at
    monkeypatch.setattr(database, "now", lambda: expires)
    with pytest.raises(Failure):
        b.checkout(purchase(), user, db)
    with pytest.raises(Failure):
        composition.ledger(db).reserve(user, "paused", 10)
    assert composition.ledger(db).balance(user) == dict(monthly=0, packs=500000, available=0)
    b.checkout(purchase("essential"), user, db)
    assert not user.cancel_pending and composition.ledger(db).balance(user)["available"] == 900000
    monkeypatch.setattr(database, "now", lambda: expires + 366 * DAY)
    assert composition.ledger(db).balance(user)["packs"] == 0
    feb = datetime(2024, 2, 29, 13, tzinfo=UTC)
    assert anniversary(feb.timestamp()) == feb.replace(year=2025, day=28).timestamp()


def test_simultaneous_reservations_cannot_overspend(store):
    db, user = store
    composition.ledger(db).ensure_account(user)
    db.commit()

    def attempt(job):
        with database.SessionLocal.begin() as writer:
            account = database.lock_account(writer, LOCAL_ID)
            try:
                composition.ledger(writer).reserve(account, job, 300000)
                return 200
            except Failure as error:
                assert error.kind == "payment"
                return 402

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(attempt, ["first", "second"])) == [200, 402]
    assert composition.ledger(db).balance(user)["monthly"] == 100000


def test_reminders_and_purge(store, monkeypatch):
    db, user = store
    composition.ledger(db).ensure_account(user)
    db.commit()
    purged = []
    monkeypatch.setattr(Ledger, "purge_user", lambda self, u: purged.append(u.id))
    for day in [90, 90, 113, 120, 121]:
        monkeypatch.setattr(database, "now", lambda: user.expires_at + day * DAY)
        composition.maintenance()
    assert sorted(db.scalars(select(database.Message.kind))) == ["last", "payment", "reminder"]
    assert purged == [LOCAL_ID]
    assert db.scalar(select(database.Credit.cents)) == 1499


@pytest.mark.parametrize("count,margin", [(21, 5.94), (22, 6.01), (25, 6.19)])
def test_budget(store, monkeypatch, count, margin):
    db, user = store
    composition.ledger(db).ensure_account(user)
    for _ in range(count - 1):
        db.add(database.Account(id=str(uuid4()), email="b@example.test", expires_at=user.expires_at))
    status = b.admin(user, db)
    assert status.margin_eur == margin
    assert status.alert == (count < 22)
    assert LOCAL_ID not in str(status) and "example.test" not in str(status)
    assert status.voice_eur == round(2.2 * count, 2)
    with pytest.raises(Failure, match="Accès réservé"):
        b.admin(database.Account(id=str(uuid4())), db)


def test_azure_balances_refund_and_expiry(store, monkeypatch):
    db, user = store
    ts = database.now()
    monkeypatch.setattr(database, "now", lambda: ts)
    with pytest.raises(Failure) as error:
        b.checkout(purchase("azure"), user, db)
    assert error.value.kind == "payment"
    composition.ledger(db).grant(user, "essential", "sub1", ts, ts + DAY)
    before = b.admin(user, db)
    order = purchase("azure")
    for _ in range(2):
        b.checkout(order, user, db)
    status = b.account(user, db)
    assert status.monthly_allowance == 400_000 and status.monthly_price_cents == 1499
    assert {t.characters: t.cents for t in status.topups} == {200000: 499, 400000: 899, 800000: 1699}
    assert status.azure_available == status.azure_pack == 200_000
    assert status.azure_price_cents == 799
    assert status.available == status.monthly == 400_000 and status.packs == 0
    assert composition.ledger(db).azure_balance(database.Account(id="other"), ts) == 0
    report = b.admin(user, db)
    assert report.azure_sales == 1 and report.azure_eur == 7.99
    assert report.mrr_eur == before.mrr_eur == 14.99
    assert not report.recharges and not report.recharges_eur
    assert report.net_eur - before.net_eur == pytest.approx(7.99 * .718 - .25, abs=.01)
    with pytest.raises(Failure):
        composition.ledger(db).reserve(user, "too-big", 200001, azure=True)
    composition.ledger(db).reserve(user, "extra", 200000, azure=True)
    composition.ledger(db).settle(user, "extra", 50)
    assert b.account(user, db).azure_available == 199950
    assert composition.ledger(db).balance(user)["available"] == 400000
    ts += DAY
    assert not b.account(user, db).azure_available
    b.checkout(purchase("essential"), user, db)
    assert b.account(user, db).azure_available == 199950
    ts += 366 * DAY
    assert not b.account(user, db).azure_balance


def test_portal_delayed_retry_does_not_cancel_again(store):
    db, user = store
    composition.ledger(db).ensure_account(user)
    first, second = uuid4(), uuid4()
    b.portal(b.PortalAction(cancel_pending=True), first, user, db)
    b.portal(b.PortalAction(cancel_pending=False), second, user, db)
    b.portal(b.PortalAction(cancel_pending=True), first, user, db)
    assert not user.cancel_pending


def cloud(monkeypatch):
    for k, v in dict(MODE="cloud", AZURE_SPEECH_KEY="test", APP_URL="https://example.test",
                     MAIL_FROM="a@example.test", MAIL_PROVIDER="brevo", MAIL_API_KEY="test",
                     STRIPE_SECRET_KEY="sk_test_key", STRIPE_WEBHOOK_SECRET="whsec_key").items():
        monkeypatch.setenv(k, v)
    for product in PRICES:
        monkeypatch.setenv("STRIPE_PRICE_" + product.upper(), "price_" + product)


def test_webhook_and_checkout(store, monkeypatch):
    db, user = store
    cloud(monkeypatch)
    user.customer_id = "cus_a"
    db.commit()
    app = FastAPI()
    app.include_router(b.router)
    assert "/webhooks/stripe" not in app.openapi()["paths"]
    app.dependency_overrides[b.get_db] = lambda: db
    ts = int(time.time())
    subscription = SimpleNamespace(status="active", cancel_at_period_end=True, cancel_at=None)
    monkeypatch.setattr(stripe.Subscription, "retrieve", lambda *args, **kw: subscription)
    monkeypatch.setattr(stripe.checkout.Session, "create", lambda **kw: SimpleNamespace(
        url="https://checkout.stripe.com/test", id="cs_test_1", expires_at=ts + 86400,
        currency="eur", amount_total=1699))
    with TestClient(app) as client:
        def send(kind, obj, live=False, invalid=False):
            payload = json.dumps(dict(type=kind, created=ts, data={"object": obj}, livemode=live))
            digest = hmac.new(b"whsec_key", f"{ts}.{payload}".encode(), "sha256").hexdigest()
            return client.post("/webhooks/stripe", content=payload, headers={
                "stripe-signature": f"t={ts},v1={'bad' if invalid else digest}"}).status_code

        invoice = dict(id="in_1", customer="cus_a", currency="eur", amount_paid=1499,
                       status="paid", billing_reason="subscription_create",
                       status_transitions=dict(paid_at=ts),
                       parent={"subscription_details": {"subscription": "sub_a"}},
                       lines={"data": [{"period": {"end": ts + 30 * DAY},
                                        "pricing": {"price_details": {"price": "price_essential"}}}]})
        assert send("invoice.paid", invoice, invalid=True) == 400
        assert send("invoice.paid", invoice, live=True) == 400
        assert user.expires_at == 0
        sub = dict(id="sub_a", customer="cus_a")
        assert send("customer.subscription.updated", sub) == 200
        for _ in range(2):
            assert send("invoice.paid", invoice) == 200
        assert user.subscription_id == "sub_a" and user.cancel_pending
        subscription.cancel_at_period_end = False
        assert send("customer.subscription.updated", sub) == 200
        assert not user.cancel_pending
        subscription.cancel_at = ts + 60 * DAY
        assert send("customer.subscription.updated", sub) == 200
        assert user.cancel_pending
        renewal = json.loads(json.dumps(invoice))
        renewal.update(id="in_2", billing_reason="subscription_cycle")
        renewal["lines"]["data"][0]["period"]["end"] = ts + 60 * DAY
        assert send("invoice.paid", renewal) == 200
        assert user.cancel_pending and user.expires_at == subscription.cancel_at
        assert send("invoice.payment_failed", renewal) == 200
        assert not db.scalar(select(database.Message).where(database.Message.kind == "failed"))
        assert send("invoice.paid", invoice) == 200
        assert user.cancel_pending and user.expires_at == subscription.cancel_at
        order = purchase("800")
        assert b.checkout(order, user, db).url == b.checkout(order, user, db).url
        session = dict(id="cs_test_1", customer="cus_a", currency="eur",
                       mode="payment", payment_status="paid", amount_total=1699)
        for _ in range(2):
            assert send("checkout.session.completed", session) == 200
        assert db.scalar(select(database.Order.expires)) == 0
        monkeypatch.setattr(stripe.checkout.Session, "create", lambda **kw: SimpleNamespace(
            url="https://checkout.stripe.com/azure", id="cs_azure", expires_at=ts + 86400,
            currency="eur", amount_total=799))
        b.checkout(purchase("azure"), user, db)
        azure = dict(session, id="cs_azure", amount_total=799)
        for invalid in [dict(payment_status="unpaid"), dict(amount_total=298), dict(currency="usd"),
                        dict(id="other"), dict(customer="other")]:
            assert send("checkout.session.completed", {**azure, **invalid}) == 200
            assert not composition.ledger(db).azure_balance(user, ts)
        for _ in range(2):
            assert send("checkout.session.completed", azure) == 200
        assert composition.ledger(db).azure_balance(user, ts) == 200000
        assert len(db.scalars(select(database.Credit).filter_by(product="azure")).all()) == 1
        assert send("customer.subscription.deleted", sub) == 200
        assert user.cancel_pending and composition.ledger(db).balance(user)["available"] == 1200000
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_live_invalid")
    with pytest.raises(RuntimeError):
        payments.check_config()


@pytest.mark.parametrize("provider", ["brevo", "resend"])
def test_mail_retry(store, monkeypatch, provider):
    db, user = store
    cloud(monkeypatch)
    monkeypatch.setenv("MAIL_PROVIDER", provider)
    composition.ledger(db).notify(user, "ready", "job")
    db.commit()
    sent = []

    def post(url, **kwargs):
        sent.append(kwargs)
        return httpx.Response(503 if len(sent) == 1 else 201, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    composition.maintenance()
    composition.maintenance()
    assert len(sent) == 1
    future = database.now() + 200
    monkeypatch.setattr(database, "now", lambda: future)
    composition.maintenance()
    assert len(sent) == 2 and sent[0] == sent[1]
    assert db.scalar(select(database.Message)).due is None


@pytest.mark.parametrize("days,purged", [(119, False), (120, True), (130, True)])
def test_reactivation_before_next_cleanup(store, monkeypatch, days, purged):
    db, user = store
    composition.ledger(db).ensure_account(user)
    b.checkout(purchase(), user, db)
    composition.ledger(db).reserve(user, "pending", 405000)
    book = Book(user_id=user.id, title="Livre", author="Auteur", cover=False,
                chapters=[], size=101)
    db.add(book)
    db.commit()
    ts = user.expires_at + days * DAY
    monkeypatch.setattr(database, "now", lambda: ts)
    b.checkout(purchase("essential"), user, db)
    composition.ledger(db).settle(user, "pending", 20)
    db.commit()
    composition.maintenance()
    assert (db.get(Book, book.id) is None) is purged
    assert (db.get(Cleanup, f"{user.id}/{book.id}/") is not None) is purged
    assert composition.ledger(db).balance(user) == dict(monthly=400000, packs=200000, available=600000)


@pytest.mark.parametrize("product", ["200", "essential", "azure"])
def test_open_checkout_reused_across_concurrent_requests(store, monkeypatch, product):
    db, user = store
    cloud(monkeypatch)
    if product != "essential":
        user.customer_id = "cus_a"
        user.expires_at = database.now() + DAY
        db.commit()
    issued = []
    monkeypatch.setattr(stripe.Customer, "create", lambda **kw: SimpleNamespace(id="cus_a"))

    def issue(**kwargs):
        issued.append(kwargs)
        return SimpleNamespace(id=f"cs_test_{len(issued)}", url=f"https://example.test/{len(issued)}",
                               currency="eur", amount_total=PRICES[product],
                               expires_at=database.now() + DAY)

    monkeypatch.setattr(stripe.checkout.Session, "create", issue)

    def start(body):
        with database.SessionLocal() as writer:
            return b.checkout(body, writer.get(database.Account, LOCAL_ID), writer).url

    requests = [purchase(product), purchase(product)]
    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(start, requests)) == ["https://example.test/1"] * 2
    assert len(issued) == 1
    assert issued[0]["api_key"].startswith("sk_test_")
    if product == "azure":
        assert issued[0]["mode"] == "payment"
        assert issued[0]["line_items"] == [dict(price="price_azure", quantity=1)]
    future = database.now() + 2 * DAY
    monkeypatch.setattr(database, "now", lambda: future)
    assert [start(r) for r in requests] == ["https://example.test/1"] * 2
    assert len(issued) == 1


def test_pending_invoice_prevents_second_subscription(store, monkeypatch):
    db, user = store
    cloud(monkeypatch)
    user.customer_id = "cus_a"
    db.commit()
    monkeypatch.setattr(stripe.Subscription, "list", lambda **kw: SimpleNamespace(
        has_more=False, data=[SimpleNamespace(status="active")]))
    with pytest.raises(Failure) as exc:
        b.checkout(purchase("essential"), user, db)
    assert exc.value.kind == "conflict"
    assert not db.scalar(select(database.Order))


@pytest.mark.parametrize("amount,live", [(1, False), (499, True)])
def test_bad_checkout_never_redirects(store, monkeypatch, amount, live):
    db, user = store
    cloud(monkeypatch)
    user.customer_id = "cus_a"
    user.expires_at = database.now() + DAY
    db.commit()
    monkeypatch.setattr(stripe.checkout.Session, "create", lambda **kw: SimpleNamespace(
        currency="eur", amount_total=amount, livemode=live))
    with pytest.raises(Failure) as exc:
        b.checkout(purchase(), user, db)
    assert exc.value.kind == "provider"
    assert not db.scalar(select(database.Order))


def test_google_only_deployment_never_sells_azure(store, monkeypatch):
    db, user = store
    composition.ledger(db).ensure_account(user)
    db.commit()
    cloud(monkeypatch)
    monkeypatch.delenv("STRIPE_PRICE_AZURE")
    monkeypatch.delenv("AZURE_SPEECH_KEY")
    payments.check_config()
    assert not b.account(user, db).azure_price_cents
    with pytest.raises(Failure) as error:
        b.checkout(purchase("azure"), user, db)
    assert error.value.kind == "conflict"
