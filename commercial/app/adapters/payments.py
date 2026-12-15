"""Stripe test adapter. Reject live events before reading business fields."""
import json
import os
from urllib.parse import urlparse

import stripe

from ..core.errors import Failure
from ..core.ports import PaymentEvent, PaymentLink
from ..narration.domain import PRICES


def local():
    return os.getenv("MODE", "local") == "local"


def azure_enabled():
    if local():
        return not os.getenv("LISEO_WAVENET_PROJECT")
    return bool(os.getenv("AZURE_SPEECH_KEY", "").strip() and os.getenv("STRIPE_PRICE_AZURE"))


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


def stripe_call(fn, *args, **kwargs):
    key = os.getenv("STRIPE_SECRET_KEY", "")
    if local() or not key.startswith("sk_test_"):
        raise Failure("unavailable", "Paiement test indisponible.")
    check_config()
    try:
        result = fn(*args, api_key=key, **kwargs)
    except stripe.StripeError as error:
        raise Failure("provider", "Stripe indisponible. Réessayez.") from error
    if getattr(result, "livemode", False):
        raise Failure("provider", "Réponse Stripe hors mode test.")
    return result


def return_url():
    return os.environ["APP_URL"].rstrip("/") + "/"


class StripePayments:
    def subscribed(self, customer):
        previous = stripe_call(stripe.Subscription.list, customer=customer, limit=100)
        return previous.has_more or any(s.status not in {"canceled", "incomplete_expired"}
                                        for s in previous.data)

    def customer(self, user):
        return stripe_call(stripe.Customer.create, email=user.email,
                           idempotency_key="customer:" + user.id).id

    def checkout(self, customer, product, key):
        session = stripe_call(
            stripe.checkout.Session.create, customer=customer,
            mode="subscription" if product == "essential" else "payment",
            payment_method_types=["card"], idempotency_key=key,
            adaptive_pricing={"enabled": False},
            line_items=[dict(price=os.environ["STRIPE_PRICE_" + product.upper()], quantity=1)],
            success_url=return_url() + "#account", cancel_url=return_url() + "#account")
        if session.currency != "eur" or session.amount_total != PRICES[product]:
            raise Failure("provider", "Tarif Stripe invalide.")
        return PaymentLink(session.id, session.url, session.expires_at)

    def portal(self, customer, key):
        return stripe_call(stripe.billing_portal.Session.create, customer=customer,
                           return_url=return_url(), idempotency_key=key).url

    def cancelling(self, subscription):
        sub = stripe_call(stripe.Subscription.retrieve, subscription)
        return bool(sub.cancel_at_period_end or sub.cancel_at or sub.status == "canceled")


def decode_event(payload, signature):
    check_config()
    try:
        stripe.Webhook.construct_event(payload, signature, os.environ["STRIPE_WEBHOOK_SECRET"])
    except (ValueError, stripe.SignatureVerificationError) as error:
        raise ValueError("Signature Stripe invalide.") from error
    event = json.loads(payload)
    if event.get("livemode") is not False:
        raise ValueError("Événement de test requis.")
    obj = event["data"]["object"]
    kind = event["type"]
    customer = obj.get("customer")
    if not customer:
        return None
    ref = obj["id"]
    if kind == "checkout.session.completed":
        if obj["mode"] == "payment" and obj["payment_status"] == "paid" and obj["currency"] == "eur":
            return PaymentEvent("purchase", customer, ref, event["created"], obj["amount_total"])
    elif kind == "invoice.paid":
        lines = obj["lines"]["data"]
        if (len(lines) == 1 and obj["currency"] == "eur" and obj["status"] == "paid"
                and obj["billing_reason"] in {"subscription_create", "subscription_cycle"}
                and lines[0]["pricing"]["price_details"]["price"] == os.environ["STRIPE_PRICE_ESSENTIAL"]):
            return PaymentEvent("renewal", customer, ref, obj["status_transitions"]["paid_at"],
                                obj["amount_paid"], obj["parent"]["subscription_details"]["subscription"],
                                lines[0]["period"]["end"])
    elif kind == "invoice.payment_failed":
        sub = ((obj.get("parent") or {}).get("subscription_details") or {}).get("subscription")
        return PaymentEvent("failed", customer, ref, subscription=sub)
    elif kind in {"customer.subscription.updated", "customer.subscription.deleted"}:
        return PaymentEvent("ended" if kind.endswith("deleted") else "updated", customer, ref)
    return None
