"""Import a monthly cost CSV from the operator's terminal, replacing only supplied totals.

Usage: python -m app.voice_costs costs.csv
CSV header: month,id,voice_eur
Example: 2026-12,abc123def456,1.235
Use the UTC month and pseudonymous reader ID from the admin report.
"""
import argparse
import csv
import hashlib
import re
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select

from .db import Account, SessionLocal, VoiceCost, init_db, lock_account


def import_totals(db, stream):
    readers = {}
    for owner in db.scalars(select(Account.id)):
        short_id = hashlib.sha256(owner.encode()).hexdigest()[:12]
        if short_id in readers:
            raise ValueError("Identifiants de rapport ambigus.")
        readers[short_id] = owner

    rows = csv.reader(stream, strict=True)
    if next(rows, []) != ["month", "id", "voice_eur"]:
        raise ValueError("En-tête attendu month,id,voice_eur")
    totals = {}
    for row in rows:
        if len(row) != 3:
            raise ValueError(f"Ligne {rows.line_num} invalide.")
        month, reader, amount = row
        if not (re.fullmatch(r"[1-9][0-9]{3}-(0[1-9]|1[0-2])", month)
                and reader in readers and re.fullmatch(r"[0-9]{1,12}(\.[0-9]{1,6})?", amount)):
            raise ValueError(f"Mois, identifiant ou montant invalide ligne {rows.line_num}.")
        pair = readers[reader], month
        if pair in totals:
            raise ValueError(f"Doublon ligne {rows.line_num}.")
        totals[pair] = int(Decimal(amount) * 1_000_000)
    if not totals:
        raise ValueError("Aucun montant à importer.")
    for (owner, month), micros in sorted(totals.items()):
        lock_account(db, owner)
        db.merge(VoiceCost(user_id=owner, month=month, micros=micros))
    return len(totals)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("csv", type=Path)
    args = parser.parse_args()
    init_db()
    try:
        with args.csv.open(encoding="utf-8-sig", newline="") as stream, SessionLocal.begin() as db:
            count = import_totals(db, stream)
    except (ValueError, OSError, csv.Error) as exc:
        parser.error(str(exc))
    print(f"Totaux mensuels enregistrés — {count}")


if __name__ == "__main__":
    main()
