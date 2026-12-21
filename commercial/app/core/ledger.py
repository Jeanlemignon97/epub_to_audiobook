"""Transactional credits shared by checkout, library deletion and conversion jobs."""
import calendar
import hashlib
from datetime import UTC, datetime

from ..narration.domain import AZURE_PACK, MONTHLY, PRICES, TOPUPS, InsufficientCredit, allocate
from .errors import Failure
from .ports import Store

DAY = 86400


def anniversary(ts):
    dt = datetime.fromtimestamp(ts, UTC)
    last = calendar.monthrange(dt.year + 1, dt.month)[1]
    return int(dt.replace(year=dt.year + 1, day=min(dt.day, last)).timestamp())


class Ledger:
    def __init__(self, store: Store, clock):
        self.store = store
        self.clock = clock

    def notify(self, user, kind, key):
        digest = hashlib.sha256(f"{user.id}:{kind}:{key}".encode()).hexdigest()
        self.store.notification(id=digest, user_id=user.id, kind=kind, key=str(key), due=self.clock())

    def remove(self, user, book):
        job = self.store.job(book.id)
        if job:
            self.settle(user, job.id, job.used)
            self.store.remove_job(job)
        self.store.stage(f"{user.id}/{book.id}/", self.clock())
        self.store.remove_book(book)

    def purge_user(self, user):
        for book in self.store.library(user.id):
            self.remove(user, book)

    def purge_if_due(self, user, ts):
        if user.expires_at and ts >= user.expires_at + 120 * DAY:
            term = self.store.term(user.id, user.expires_at)
            if not term or not term.purged:
                self.purge_user(user)
            if term:
                term.purged = True

    def grant(self, user, product, receipt, purchased, period_end=None, *, cancel_pending=False):
        if self.store.paid(receipt):
            return
        if product == "essential":
            if not period_end or period_end <= purchased:
                raise ValueError("Période de facturation invalide.")
            if period_end > user.expires_at:
                self.purge_if_due(user, purchased)
                user.expires_at = period_end
                user.cancel_pending = cancel_pending
            amount = 0 if self.store.term(user.id, period_end) else MONTHLY
        else:
            period_end = anniversary(purchased)
            amount = AZURE_PACK if product == "azure" else TOPUPS[product]
        self.store.record_credit(receipt=receipt, user_id=user.id, product=product,
                                 cents=PRICES[product], purchased=purchased,
                                 expires=period_end, remaining=amount)
        self.notify(user, "payment", receipt)

    def invite(self, user):
        """One free period for an invited reader. Never renew on sign-in."""
        receipt = "invite:" + user.id
        if not user.expires_at and not self.store.paid(receipt):
            ts = self.clock()
            user.expires_at = ts + 30 * DAY
            self.store.record_credit(receipt=receipt, user_id=user.id, product="essential",
                                     cents=0, purchased=ts, expires=user.expires_at, remaining=MONTHLY)

    def ensure_account(self, user):
        if not user.expires_at:
            ts = self.clock()
            self.grant(user, "essential", "initial:" + user.id, ts, ts + 30 * DAY)

    def azure_balance(self, user, ts):
        return sum(c.remaining for c in self.store.credits(user, ts, True))

    def balance(self, user):
        ts = self.clock()
        rows = self.store.credits(user, ts, False)
        monthly = sum(r.remaining for r in rows if r.product == "essential")
        packs = sum(r.remaining for r in rows if r.product != "essential")
        return dict(monthly=monthly, packs=packs,
                    available=monthly + packs if user.expires_at > ts else 0)

    def reserve(self, user, job_id, characters, *, azure=False):
        if characters <= 0:
            raise ValueError("Quantité invalide.")
        previous = self.store.reservation(user.id, job_id)
        if previous:
            if previous.used is not None or sum(n for _, n in previous.parts) != characters:
                raise Failure("conflict", "Réservation déjà traitée.")
            return
        ts = self.clock()
        if user.expires_at <= ts:
            raise Failure("payment", "Abonnement inactif.")
        rows = self.store.credits(user, ts, azure)
        by_id = {c.id: c for c in rows}
        try:
            parts = allocate(characters, [(c.id, c.remaining) for c in rows])
        except InsufficientCredit:
            raise Failure("payment", "Solde Azure insuffisant." if azure else
                          "Solde de caractères insuffisant.") from None
        for ident, amount in parts:
            by_id[ident].remaining -= amount
        self.store.reserve(user_id=user.id, job_id=job_id, parts=parts)

    def settle(self, user, job_id, used):
        r = self.store.reservation(user.id, job_id)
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
                self.store.refund(credit_id, n - spent)
