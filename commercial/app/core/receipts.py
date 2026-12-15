"""Private, account-scoped command receipts. Call under lock_account.

A result is an opaque reference. Responses still go through account and book
access checks. Never store file contents, text or bearer credentials here.
"""
import hashlib
import json

from .errors import Failure
from .ports import Transaction

TTL = 86400


def claim(store: Transaction, ts: int, user, key, action, payload):
    """Return a receipt and whether the operation is a replay."""
    data = payload if isinstance(payload, bytes) else json.dumps(payload, sort_keys=True).encode()
    digest = hashlib.sha256(action.encode() + b"\0" + data).hexdigest()
    row = store.receipt(user.id, str(key))
    if row and row.expires > ts:
        if row.fingerprint != digest:
            raise Failure("conflict", "Cette clé correspond à une autre demande.")
        if row.result is None:
            if row.expires - TTL + 900 <= ts:
                raise Failure("conflict", "Cette tentative a été interrompue. Demandez un nouvel extrait.")
            raise Failure("conflict", "Demande en cours. Réessayez avec la même clé.",
                          retry_after=2)
        return row, True
    if row is None:
        row = store.create_receipt(user.id, str(key))
    row.fingerprint, row.expires, row.result = digest, ts + TTL, None
    return row, False
