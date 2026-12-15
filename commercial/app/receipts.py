"""Private, account-scoped command receipts. Call under lock_account.

A result is an opaque reference. Responses still go through account and book
access checks. Never store file contents, text or bearer credentials here.
"""
import hashlib
import json
from typing import Annotated
from uuid import UUID

from fastapi import Header, HTTPException
from sqlalchemy import delete

from .db import Receipt, now

Key = Annotated[UUID, Header(alias="Idempotency-Key", description=(
    "UUID par action. Réutiliser la même clé et les mêmes données lors des nouvelles tentatives "
    "pendant 24 h. Une clé réutilisée avec une autre demande renvoie 409."))]
TTL = 86400


def claim(db, user, key, action, payload):
    """Return a receipt and whether the operation is a replay."""
    data = payload if isinstance(payload, bytes) else json.dumps(payload, sort_keys=True).encode()
    digest = hashlib.sha256(action.encode() + b"\0" + data).hexdigest()
    row = db.get(Receipt, (user.id, str(key)), populate_existing=True)
    if row and row.expires > now():
        if row.fingerprint != digest:
            raise HTTPException(409, "Cette clé correspond à une autre demande.")
        if row.result is None:
            if row.expires - TTL + 900 <= now():
                raise HTTPException(409, "Cette tentative a été interrompue. Demandez un nouvel extrait.")
            raise HTTPException(409, "Demande en cours. Réessayez avec la même clé.",
                                headers={"Retry-After": "2"})
        return row, True
    if row is None:
        row = Receipt(user_id=user.id, request_id=str(key))
        db.add(row)
    row.fingerprint, row.expires, row.result = digest, now() + TTL, None
    return row, False


def prune(db, ts):
    db.execute(delete(Receipt).where(Receipt.expires <= ts))
