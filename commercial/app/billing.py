"""Entitlements, test payments, transactional mail and monthly management report.

Callers lock the account before changing its balance. Only routes and
maintenance own transaction boundaries. All amounts in the ledger are cents.
"""

import calendar
import hashlib
import logging
import os
import time
from datetime import UTC, datetime
from urllib.parse import urlparse
from uuid import UUID

import httpx
import stripe
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import JSON, BigInteger, ForeignKey, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from . import receipts
from .narration.domain import (AZURE_PACK, MONTHLY, PRICES, TOPUPS, InsufficientCredit,
                               Product, allocate, voice_budget)
from .auth import current, is_admin
from .db import Account, Base, SessionLocal, get_db, lock_account

router = APIRouter()
logger = logging.getLogger(__name__)
DAY = 86400


class Credit(Base):
    """One immutable receipt per payment, with a mutable spending balance."""
    __tablename__ = "billing_credits"
    id: Mapped[int] = mapped_column(primary_key=True)
    receipt: Mapped[str] = mapped_column(unique=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), index=True)
    product: Mapped[str]
    cents: Mapped[int]
    purchased: Mapped[int] = mapped_column(BigInteger, index=True)
    expires: Mapped[int] = mapped_column(BigInteger, index=True)
    remaining: Mapped[int]
    purged: Mapped[bool] = mapped_column(default=False)


class Reservation(Base):
    __tablename__ = "billing_reservations"
    user_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), primary_key=True)
    job_id: Mapped[str] = mapped_column(primary_key=True)
    parts: Mapped[list] = mapped_column(JSON)
    used: Mapped[int | None]


class Order(Base):
    __tablename__ = "billing_orders"
    user_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), primary_key=True)
    request_id: Mapped[str] = mapped_column(primary_key=True)
    product: Mapped[str]
    session_id: Mapped[str | None] = mapped_column(unique=True)
    url: Mapped[str]
    expires: Mapped[int] = mapped_column(BigInteger)


class Message(Base):
    __tablename__ = "billing_outbox"
    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), index=True)
    kind: Mapped[str]
    key: Mapped[str]
    attempts: Mapped[int] = mapped_column(default=0)
    due: Mapped[int | None] = mapped_column(BigInteger, index=True)


def now():
    return int(time.time())


def local():
    return os.getenv("MODE", "local") == "local"


def azure_enabled():
    return local() or bool(os.getenv("AZURE_SPEECH_KEY", "").strip()
                           and os.getenv("STRIPE_PRICE_AZURE"))


def check_config():
    if local():
        return
    url = urlparse(os.getenv("APP_URL", ""))
    if os.getenv("STRIPE_PRICE_AZURE") and not azure_enabled():
        raise RuntimeError("Configurer la voix Azure avant de vendre ses crédits.")
    products = [p for p in PRICES if p != "azure" or azure_enabled()]
    prices = {os.getenv("STRIPE_PRICE_" + p.upper(), "") for p in products}
    if not (
        os.getenv("MODE") == "cloud"
        and url.scheme == "https" and url.hostname
        and len(prices) == len(products) and all(p.startswith("price_") for p in prices)
        and os.getenv("STRIPE_SECRET_KEY", "").startswith("sk_test_")
        and os.getenv("STRIPE_WEBHOOK_SECRET", "").startswith("whsec_")
        and os.getenv("MAIL_PROVIDER") in ("brevo", "resend")
        and "@" in os.getenv("MAIL_FROM", "") and os.getenv("MAIL_API_KEY")
    ):
        raise RuntimeError("Configurer APP_URL HTTPS, Stripe test et la messagerie.")


def anniversary(ts):
    dt = datetime.fromtimestamp(ts, UTC)
    last = calendar.monthrange(dt.year + 1, dt.month)[1]
    return int(dt.replace(year=dt.year + 1, day=min(dt.day, last)).timestamp())


def notify(db, user, kind, key):
    key = str(key)
    digest = hashlib.sha256(f"{user.id}:{kind}:{key}".encode()).hexdigest()
    if not db.get(Message, digest):
        db.add(Message(id=digest, user_id=user.id, kind=kind, key=key, due=now()))
        db.flush()


def purge_if_due(db, user, ts):
    from .books import purge_user

    if user.expires_at and ts >= user.expires_at + 120 * DAY:
        term = db.scalar(select(Credit).filter_by(
            user_id=user.id, product="essential", expires=user.expires_at))
        if not term or not term.purged:
            purge_user(db, user)
        if term:
            term.purged = True


def grant(db, user, product, receipt, purchased, period_end=None, *, cancel_pending=False):
    if db.scalar(select(Credit.id).where(Credit.receipt == receipt)):
        return
    if product == "essential":
        if not period_end or period_end <= purchased:
            raise ValueError("Période de facturation invalide.")
        if period_end > user.expires_at:
            purge_if_due(db, user, purchased)
            user.expires_at = period_end
            user.cancel_pending = cancel_pending
        # A second receipt for the same term must not double the quota.
        same_period = db.scalar(select(Credit.id).filter_by(
            user_id=user.id, product="essential", expires=period_end))
        amount = 0 if same_period else MONTHLY
    else:
        period_end = anniversary(purchased)
        amount = AZURE_PACK if product == "azure" else TOPUPS[product]
    db.add(Credit(receipt=receipt, user_id=user.id, product=product,
                  cents=PRICES[product], purchased=purchased,
                  expires=period_end, remaining=amount))
    db.flush()
    notify(db, user, "payment", receipt)


def ensure_account(db, user):
    if local() and not user.expires_at:
        ts = now()
        grant(db, user, "essential", "initial:" + user.id, ts, ts + 30 * DAY)


def credits(db, user, ts, *, azure=False):
    return db.scalars(select(Credit).where(
        Credit.user_id == user.id, Credit.expires > ts, Credit.remaining > 0,
        Credit.product == "azure" if azure else Credit.product.in_(("essential", *TOPUPS)),
        (Credit.product != "essential") | (Credit.expires == user.expires_at)
    ).order_by((Credit.product == "essential").desc(), Credit.purchased, Credit.id)).all()


def azure_balance(db, user, ts):
    return sum(c.remaining for c in credits(db, user, ts, azure=True))


def balance(db, user):
    ts = now()
    rows = credits(db, user, ts)
    monthly = sum(r.remaining for r in rows if r.product == "essential")
    packs = sum(r.remaining for r in rows if r.product != "essential")
    return dict(monthly=monthly, packs=packs,
                available=monthly + packs if user.expires_at > ts else 0)


def reserve(db, user, job_id, characters, *, azure=False):
    if characters <= 0:
        raise ValueError("Quantité invalide.")
    previous = db.get(Reservation, (user.id, job_id))
    if previous:
        if previous.used is not None or sum(n for _, n in previous.parts) != characters:
            raise HTTPException(409, "Réservation déjà traitée.")
        return
    ts = now()
    if user.expires_at <= ts:
        raise HTTPException(402, "Abonnement inactif.")
    rows = credits(db, user, ts, azure=azure)
    by_id = {c.id: c for c in rows}
    try:
        parts = allocate(characters, [(c.id, c.remaining) for c in rows])
    except InsufficientCredit:
        raise HTTPException(402, "Solde Azure insuffisant." if azure else
                            "Solde de caractères insuffisant.") from None
    for ident, amount in parts:
        by_id[ident].remaining -= amount
    db.add(Reservation(user_id=user.id, job_id=job_id, parts=parts))
    db.flush()


def settle(db, user, job_id, used):
    r = db.get(Reservation, (user.id, job_id))
    if not r or not 0 <= used <= sum(n for _, n in r.parts):
        raise ValueError("Réservation ou consommation invalide.")
    if r.used is not None:
        if r.used != used:
            raise ValueError("Réservation déjà soldée.")
        return
    r.used = used
    for credit_id, n in r.parts:
        spent = min(n, used)
        used -= spent
        if n > spent:
            db.get(Credit, credit_id).remaining += n - spent
    db.flush()


class TopUp(BaseModel):
    product: str
    characters: int
    cents: int


class Status(BaseModel):
    monthly_allowance: int
    monthly_price_cents: int
    topups: list[TopUp]
    email: str
    admin: bool
    expires_at: int
    azure_available: int
    azure_price_cents: int
    azure_pack: int
    azure_balance: int
    cancel_pending: bool
    monthly: int
    packs: int
    available: int
    prefs: dict
    local: bool


class Purchase(BaseModel):
    product: Product
    request_id: UUID


class Redirect(BaseModel):
    url: str


@router.get("/account")
def account(user: Account = Depends(current), db: Session = Depends(get_db)) -> Status:
    ts = now()
    azure = azure_balance(db, user, ts)
    return Status(email=user.email, admin=is_admin(user), expires_at=user.expires_at,
                  monthly_allowance=MONTHLY, monthly_price_cents=PRICES["essential"],
                  topups=[TopUp(product=p, characters=n, cents=PRICES[p]) for p, n in TOPUPS.items()],
                  azure_balance=azure, azure_available=azure if ts < user.expires_at else 0,
                  azure_price_cents=PRICES["azure"] if azure_enabled() else 0, azure_pack=AZURE_PACK,
                  cancel_pending=user.cancel_pending, prefs=user.prefs,
                  local=local(), **balance(db, user))


def stripe_call(fn, *args, **kwargs):
    key = os.getenv("STRIPE_SECRET_KEY", "")
    if local() or not key.startswith("sk_test_"):
        raise HTTPException(503, "Paiement test indisponible.")
    check_config()
    try:
        result = fn(*args, api_key=key, **kwargs)
    except stripe.StripeError as error:
        raise HTTPException(502, "Stripe indisponible. Réessayez.") from error
    if getattr(result, "livemode", False):
        raise HTTPException(502, "Réponse Stripe hors mode test.")
    return result


def return_url():
    return os.environ["APP_URL"].rstrip("/") + "/"


@router.post("/checkout")
def checkout(body: Purchase, user: Account = Depends(current),
             db: Session = Depends(get_db)) -> Redirect:
    user = lock_account(db, user.id)
    product = body.product
    request_id = str(body.request_id)
    order = db.get(Order, (user.id, request_id))
    if order:
        if order.product != product:
            raise HTTPException(409, "Identifiant déjà utilisé.")
        return Redirect(url=order.url)
    ts = now()
    subscription = product == "essential"
    if subscription and user.expires_at > ts:
        raise HTTPException(409, "Abonnement déjà actif.")
    if not subscription and user.expires_at <= ts:
        raise HTTPException(402, "Un abonnement actif est nécessaire pour cet achat.")
    if product == "azure" and not azure_enabled():
        raise HTTPException(409, "Les voix Azure sont indisponibles.")
    key = f"{user.id}:{request_id}"
    order = Order(user_id=user.id, request_id=request_id, product=product, url="", expires=ts)
    if local():
        grant(db, user, product, key, ts, ts + 30 * DAY if subscription else None)
    else:
        pending = db.scalar(select(Order).where(
            Order.user_id == user.id, Order.product == product, Order.expires > ts))
        if pending:
            # A second click can have a different UUID. Bind it to the same URL
            # for retries but only the original row tracks the open session.
            order.url = pending.url
            db.add(order)
            db.commit()
            return Redirect(url=order.url)
        if subscription and user.customer_id:
            # A payment may already exist even if its invoice webhook is late.
            previous = stripe_call(stripe.Subscription.list, customer=user.customer_id, limit=100)
            if previous.has_more or any(s.status not in {"canceled", "incomplete_expired"}
                                        for s in previous.data):
                raise HTTPException(409, "Consultez votre abonnement dans le portail.")
        if not user.customer_id:
            user.customer_id = stripe_call(
                stripe.Customer.create, email=user.email,
                idempotency_key="customer:" + user.id).id
        session = stripe_call(
            stripe.checkout.Session.create, customer=user.customer_id,
            mode="subscription" if subscription else "payment",
            payment_method_types=["card"], idempotency_key=key,
            adaptive_pricing={"enabled": False},
            line_items=[dict(price=os.environ["STRIPE_PRICE_" + product.upper()], quantity=1)],
            success_url=return_url() + "#account", cancel_url=return_url() + "#account")
        if session.currency != "eur" or session.amount_total != PRICES[product]:
            raise HTTPException(502, "Tarif Stripe invalide.")
        order.session_id = session.id
        order.url = session.url
        order.expires = session.expires_at
    db.add(order)
    db.commit()
    return Redirect(url=order.url)


class PortalAction(BaseModel):
    cancel_pending: bool


@router.post("/portal")
def portal(body: PortalAction, key: receipts.Key, user: Account = Depends(current),
           db: Session = Depends(get_db)) -> Redirect:
    user = lock_account(db, user.id)
    if local():
        receipt, replay = receipts.claim(db, user, key, "portal", body.model_dump())
        if not replay:
            if user.expires_at <= now():
                raise HTTPException(409, "Abonnement terminé.")
            user.cancel_pending = body.cancel_pending
            receipt.result = "ok"
            db.commit()
        return Redirect(url="")
    if not user.customer_id:
        raise HTTPException(409, "Aucun compte de paiement.")
    session = stripe_call(stripe.billing_portal.Session.create, customer=user.customer_id,
                          return_url=return_url(), idempotency_key=f"portal:{user.id}:{key}")
    return Redirect(url=session.url)


def cancellation_status(sub_id):
    subscription = stripe_call(stripe.Subscription.retrieve, sub_id)
    return bool(subscription.cancel_at_period_end or subscription.cancel_at
                or subscription.status == "canceled")


def process_event(db, event):
    obj = event["data"]["object"]
    kind = event["type"]
    customer = obj.get("customer")
    if not customer:
        return
    uid = db.scalar(select(Account.id).where(Account.customer_id == customer))
    if not uid:
        return
    user = lock_account(db, uid)
    if kind == "checkout.session.completed" and obj["mode"] == "payment":
        order = db.scalar(select(Order).where(Order.session_id == obj["id"],
                                              Order.user_id == uid))
        if (order and order.product in PRICES and order.product != "essential"
                and obj["payment_status"] == "paid"
                and obj["amount_total"] == PRICES[order.product] and obj["currency"] == "eur"):
            grant(db, user, order.product, obj["id"], event["created"])
            order.expires = 0
    elif kind == "invoice.paid":
        lines = obj["lines"]["data"]
        if (len(lines) != 1 or obj["currency"] != "eur" or obj["status"] != "paid"
                or obj["amount_paid"] != PRICES["essential"]
                or obj["billing_reason"] not in {"subscription_create", "subscription_cycle"}):
            return
        line = lines[0]
        if line["pricing"]["price_details"]["price"] != os.environ["STRIPE_PRICE_ESSENTIAL"]:
            return
        sub = obj["parent"]["subscription_details"]["subscription"]
        end = line["period"]["end"]
        advancing = end > user.expires_at
        # The update/deletion webhook can precede even the first invoice.
        pending = cancellation_status(sub) if advancing else False
        grant(db, user, "essential", obj["id"], obj["status_transitions"]["paid_at"],
              end, cancel_pending=pending)
        if advancing:
            user.subscription_id = sub
    elif kind == "invoice.payment_failed":
        sub = ((obj.get("parent") or {}).get("subscription_details") or {}).get("subscription")
        if (sub and sub == user.subscription_id
                and not db.scalar(select(Credit.id).filter_by(receipt=obj["id"]))):
            notify(db, user, "failed", obj["id"])
    elif (kind in {"customer.subscription.updated", "customer.subscription.deleted"}
          and obj["id"] == user.subscription_id):
        # Updates can arrive out of order. Always read the current cancellation state.
        if kind == "customer.subscription.deleted":
            user.cancel_pending = True
        else:
            user.cancel_pending = cancellation_status(obj["id"])
    db.commit()


@router.post("/webhooks/stripe", include_in_schema=False)
async def webhook(request: Request, db: Session = Depends(get_db)) -> dict[str, bool]:
    import json
    from starlette.concurrency import run_in_threadpool

    if local():
        raise HTTPException(404)
    check_config()
    payload = await request.body()
    try:
        stripe.Webhook.construct_event(payload, request.headers.get("stripe-signature", ""),
                                       os.environ["STRIPE_WEBHOOK_SECRET"])
    except (ValueError, stripe.SignatureVerificationError) as error:
        raise HTTPException(400, "Signature Stripe invalide.") from error
    event = json.loads(payload)
    if event.get("livemode") is not False:
        raise HTTPException(400, "Événement de test requis.")
    await run_in_threadpool(process_event, db, event)
    return {"ok": True}


MAIL = {
    "payment": "Paiement de test confirmé",
    "failed": "Échec de paiement. Vérifiez votre moyen de paiement dans le portail.",
    "ready": "Votre livre audio est prêt",
    "incident": "Conversion interrompue. Consultez votre bibliothèque.",
    "reminder": "Votre bibliothèque sera bientôt supprimée",
    "last": "Dernier rappel avant suppression de votre bibliothèque",
}


def send_mail(user, message):
    if local():
        return
    subject = MAIL[message.kind]
    text = subject
    if message.kind in ("reminder", "last"):
        cutoff = int(message.key) + 120 * DAY
        if (user.expires_at != int(message.key) or now() >= cutoff or
                (message.kind == "reminder" and now() >= cutoff - 7 * DAY)):
            return
        deadline = datetime.fromtimestamp(cutoff, UTC).strftime("%d/%m/%Y à %H:%M UTC")
        text += f". Réactivez votre abonnement avant le {deadline} pour conserver vos livres."
    text += "\n" + return_url()
    sender, token = os.environ["MAIL_FROM"], os.environ["MAIL_API_KEY"]
    if os.environ["MAIL_PROVIDER"] == "brevo":
        url = "https://api.brevo.com/v3/smtp/email"
        headers = {"api-key": token}
        body = {"sender": {"email": sender}, "to": [{"email": user.email}],
                "textContent": text, "headers": {"IdempotencyKey": message.id}}
    else:
        url = "https://api.resend.com/emails"
        headers = {"Authorization": f"Bearer {token}", "Idempotency-Key": message.id}
        body = {"from": sender, "to": [user.email], "text": text}
    httpx.post(url, json=dict(body, subject=subject), headers=headers, timeout=8).raise_for_status()


def maintenance():
    ts = now()
    with SessionLocal() as db:
        receipts.prune(db, ts)
        db.commit()
        expired = db.scalars(select(Account.id).where(
            Account.expires_at > 0, Account.expires_at <= ts - 90 * DAY)).all()
    for uid in expired:
        with SessionLocal.begin() as db:
            user = lock_account(db, uid)
            days = (ts - user.expires_at) // DAY
            if days >= 120:
                purge_if_due(db, user, ts)
            elif days >= 90:
                notify(db, user, "last" if days >= 113 else "reminder", user.expires_at)

    for _ in range(50):
        with SessionLocal.begin() as db:
            message = db.scalar(select(Message).where(Message.due <= ts)
                                .order_by(Message.due).limit(1).with_for_update(skip_locked=True))
            if not message:
                break
            try:
                send_mail(db.get(Account, message.user_id), message)
                message.due = None
            except httpx.HTTPError:
                message.attempts += 1
                message.due = ts + min(DAY, 60 * 2 ** min(11, message.attempts))
                logger.warning("Échec du courriel transactionnel, nouvel essai prévu.")


class ReaderUsage(BaseModel):
    id: str
    characters: int
    bytes: int
    voice_eur: float
    estimated: bool


class Report(BaseModel):
    month: str
    active: int
    mrr_eur: float
    churn: int
    churn_rate: float
    recharges: int
    recharges_eur: float
    azure_sales: int
    azure_eur: float
    characters: int
    bytes: int
    voice_eur: float
    stripe_eur: float
    social_eur: float
    fixed_eur: float
    infra_eur: float
    incidents_eur: float
    costs_eur: float
    net_eur: float
    margin_eur: float
    budget_eur: float
    alert: bool
    users: list[ReaderUsage]


@router.get("/admin")
def admin(user: Account = Depends(current), db: Session = Depends(get_db)) -> Report:
    if not is_admin(user):
        raise HTTPException(403, "Accès réservé.")
    from .books import usage

    ts = now()
    month = datetime.fromtimestamp(ts, UTC).replace(day=1, hour=0, minute=0, second=0)
    start = int(month.timestamp())
    active = set(db.scalars(select(Account.id).where(Account.expires_at > ts)))
    opening = set(db.scalars(select(Credit.user_id).where(
        Credit.product == "essential", Credit.purchased < start, Credit.expires >= start)))
    churn = len(opening - active)
    extras = db.execute(select(Credit.product, Credit.cents).where(
        Credit.product != "essential", Credit.purchased >= start, Credit.purchased <= ts)).all()
    packs = [cents for product, cents in extras if product in TOPUPS]
    azure = [cents for product, cents in extras if product == "azure"]
    records = {row["user_id"]: row for row in usage(db, start)}
    users = []
    voice = 0.0
    for uid in sorted(active | records.keys()):
        row = records.get(uid, {})
        chars = row.get("characters", 0)
        cost = row.get("cost_eur")
        estimate = cost is None
        if estimate:
            cost = voice_budget(uid in active, chars, row.get("azure_characters", 0))
        voice += cost
        users.append(ReaderUsage(id=hashlib.sha256(uid.encode()).hexdigest()[:12],
                                 characters=chars, bytes=row.get("bytes", 0),
                                 voice_eur=round(cost, 2), estimated=estimate))
    count = len(active)
    mrr = count * PRICES["essential"] / 100
    sales = mrr + (sum(packs) + sum(azure)) / 100
    stripe_fee = sales * .022 + (count + len(packs) + len(azure)) * .25
    social = sales * .26
    infra = count * .50
    incidents = count * .30
    fixed = 33
    costs = voice + stripe_fee + social + infra + incidents + fixed
    net = sales - costs
    budget = net - count * 6
    return Report(
        month=month.strftime("%Y-%m"), active=count, mrr_eur=mrr,
        churn=churn, churn_rate=churn / len(opening) if opening else 0,
        recharges=len(packs), recharges_eur=sum(packs) / 100,
        azure_sales=len(azure), azure_eur=sum(azure) / 100,
        characters=sum(u.characters for u in users), bytes=sum(u.bytes for u in users),
        voice_eur=round(voice, 2), stripe_eur=round(stripe_fee, 2),
        social_eur=round(social, 2), fixed_eur=fixed, infra_eur=infra,
        incidents_eur=round(incidents, 2), costs_eur=round(costs, 2),
        net_eur=round(net, 2), margin_eur=round(net / count, 2) if count else 0,
        budget_eur=round(budget, 2), alert=budget < 0, users=users)
