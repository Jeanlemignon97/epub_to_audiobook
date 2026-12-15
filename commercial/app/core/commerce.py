"""Provider-independent subscriptions, payments and account details."""
from ..narration.domain import AZURE_PACK, MONTHLY, PRICES, TOPUPS
from .errors import Failure
from .receipts import claim
from .ledger import DAY, Ledger
from .ports import PaymentEvent, Payments, Reader


class Commerce:
    def __init__(self, ledger: Ledger, payments: Payments | None, azure_enabled: bool):
        self.ledger = ledger
        self.store = ledger.store
        self.payments = payments
        self.azure_enabled = azure_enabled

    def account(self, user: Reader, admin: bool):
        ts = self.ledger.clock()
        azure = self.ledger.azure_balance(user, ts)
        return dict(email=user.email, admin=admin, expires_at=user.expires_at,
                    monthly_allowance=MONTHLY, monthly_price_cents=PRICES["essential"],
                    topups=[dict(product=p, characters=n, cents=PRICES[p]) for p, n in TOPUPS.items()],
                    azure_balance=azure, azure_available=azure if ts < user.expires_at else 0,
                    azure_price_cents=PRICES["azure"] if self.azure_enabled else 0, azure_pack=AZURE_PACK,
                    cancel_pending=user.cancel_pending, prefs=user.prefs,
                    local=self.payments is None, **self.ledger.balance(user))

    def checkout(self, owner, product, request_id):
        user = self.store.lock(owner)
        order = self.store.order(owner, request_id)
        if order:
            if order.product != product:
                raise Failure("conflict", "Identifiant déjà utilisé.")
            return order.url
        ts = self.ledger.clock()
        subscription = product == "essential"
        if subscription and user.expires_at > ts:
            raise Failure("conflict", "Abonnement déjà actif.")
        if not subscription and user.expires_at <= ts:
            raise Failure("payment", "Un abonnement actif est nécessaire pour cet achat.")
        if product == "azure" and not self.azure_enabled:
            raise Failure("conflict", "Les voix Azure sont indisponibles.")
        key = f"{owner}:{request_id}"
        values = dict(user_id=owner, request_id=request_id, product=product, url="", expires=ts)
        if self.payments is None:
            self.ledger.grant(user, product, key, ts, ts + 30 * DAY if subscription else None)
        elif pending := self.store.pending(owner, product, ts):
            values["url"] = pending.url
        else:
            if subscription and user.customer_id and self.payments.subscribed(user.customer_id):
                raise Failure("conflict", "Consultez votre abonnement dans le portail.")
            if not user.customer_id:
                user.customer_id = self.payments.customer(user)
            link = self.payments.checkout(user.customer_id, product, key)
            values.update(session_id=link.reference, url=link.url, expires=link.expires)
        self.store.record_order(**values)
        self.store.commit()
        return values["url"]

    def portal(self, owner, key, cancel_pending):
        user = self.store.lock(owner)
        if self.payments is None:
            receipt, replay = claim(self.store, self.ledger.clock(), user, key, "portal",
                                    {"cancel_pending": cancel_pending})
            if not replay:
                if user.expires_at <= self.ledger.clock():
                    raise Failure("conflict", "Abonnement terminé.")
                user.cancel_pending = cancel_pending
                receipt.result = "ok"
                self.store.commit()
            return ""
        if not user.customer_id:
            raise Failure("conflict", "Aucun compte de paiement.")
        return self.payments.portal(user.customer_id, f"portal:{owner}:{key}")

    def receive(self, event: PaymentEvent):
        if self.payments is None:
            raise Failure("missing", "Paiement indisponible.")
        owner = self.store.customer_owner(event.customer)
        if not owner:
            return
        user = self.store.lock(owner)
        ref = event.reference
        if event.kind == "purchase":
            order = self.store.session_order(owner, ref)
            if (order and order.product in PRICES and order.product != "essential"
                    and event.cents == PRICES[order.product]):
                self.ledger.grant(user, order.product, ref, event.paid_at)
                order.expires = 0
        elif event.kind == "renewal":
            if not event.period_end or not event.subscription or event.cents != PRICES["essential"]:
                return
            advancing = event.period_end > user.expires_at
            pending = self.payments.cancelling(event.subscription) if advancing else False
            self.ledger.grant(user, "essential", ref, event.paid_at, event.period_end,
                              cancel_pending=pending)
            if advancing:
                user.subscription_id = event.subscription
        elif event.kind == "failed":
            if event.subscription and event.subscription == user.subscription_id and not self.store.paid(ref):
                self.ledger.notify(user, "failed", ref)
        elif event.kind in ("ended", "updated") and ref == user.subscription_id:
            user.cancel_pending = event.kind == "ended" or self.payments.cancelling(ref)
        self.store.commit()
