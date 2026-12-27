"""Pilot admissions. All changes serialize on the same owner row, across API replicas."""
from .errors import Failure
from .ledger import Ledger, DAY
from .receipts import claim
from ..narration.domain import voice_budget

LIMIT = 10


def status(entry, now):
    if entry is None:
        return "discovery"
    if entry.status == "active" and entry.valid_until <= now:
        return "expired"
    return entry.status


class Invitations:
    def __init__(self, store, owner, now):
        self.store, self.owner, self.now = store, owner, now

    def request(self, uid, submit):
        if uid == self.owner:
            return "owner"
        if submit:
            self.store.lock(self.owner)
        entry = self.store.access(uid)
        if submit and not entry:
            entry = self.store.enroll(uid, "pending", self.now)
        state = status(entry, self.now)
        if submit:
            self.store.commit()
        return state

    def dashboard(self):
        records = self.store.directory()
        seats, balances = self.store.seats(), self.store.balances()
        readers = []
        for record in records:
            uid = record["id"]
            entry = seats.get(uid)
            readers.append(dict(**record,
                status="owner" if uid == self.owner else status(entry, self.now),
                requested=entry.requested if entry else None,
                valid_until=entry.valid_until if entry else 0,
                revision=entry.revision if entry else 0, remaining=balances.get(uid, 0)))
        books, chars, azure = self.store.totals()
        active = sum(row["status"] == "active" for row in readers)
        return dict(readers=readers, active=active, limit=LIMIT, books=books,
                    characters=chars, estimated_eur=voice_budget(False, chars, azure))

    def change(self, uid, key, payload):
        if uid == self.owner:
            raise Failure("forbidden", "Le compte propriétaire est protégé.")
        store, now = self.store, self.now
        owner = store.lock(self.owner)
        receipt, replay = claim(store, now, owner, key, "admit/" + uid, payload)
        if replay:
            return
        record = next((r for r in store.directory() if r["id"] == uid), None)
        if not record:
            raise Failure("missing", "Ce compte confirmé est introuvable.")
        entry = store.access(uid)
        old = status(entry, now)
        action = payload["action"]
        if (entry.revision if entry else 0) != payload["revision"]:
            raise Failure("conflict", "L’accès a changé. Actualisez la liste.")
        if action == "approve":
            allowed = old in ("discovery", "pending")
        elif action == "resume":
            allowed = old == "suspended" and entry.valid_until > now
        elif action == "suspend":
            allowed = old == "active"
        elif action == "extend":
            allowed = old in ("active", "expired", "suspended")
        else:
            allowed = action == "balance" and old == "active"
        if not allowed:
            raise Failure("conflict", "Action indisponible. Actualisez la liste.")
        if old != "active" and store.occupied(now) >= LIMIT:
            raise Failure("conflict", "Les dix places sont occupées. Libérez une place avant de continuer.")
        account = store.member(uid, record["email"])
        if store.running(uid):
            raise Failure("conflict", "Une conversion est en cours. Réessayez à sa fin.")
        ledger = Ledger(store, lambda: now)
        if action == "approve":
            ledger.invite(account)
            if account.expires_at <= now:
                raise Failure("conflict", "Cet essai a déjà été attribué.")
        else:
            term = store.term(uid, account.expires_at)
            if not term:
                raise Failure("conflict", "Période introuvable. Vérifiez le compte.")
            if action == "balance":
                if term.remaining != payload["previous"]:
                    raise Failure("conflict", "Le solde a changé. Actualisez la liste.")
                term.remaining = payload["remaining"]
            elif action == "extend":
                ledger.purge_if_due(account, now)
                term.purged = False
                term.expires = account.expires_at = max(now, entry.valid_until) + payload["days"] * DAY
            elif action == "suspend":
                term.expires = account.expires_at = now
            elif action == "resume":
                term.expires = account.expires_at = entry.valid_until
        if entry:
            entry.revision += 1
        else:
            entry = store.enroll(uid, "active")
        entry.status = "suspended" if action == "suspend" else "active"
        if entry.status == "active":
            entry.valid_until = account.expires_at
        receipt.result = uid
        store.commit()
