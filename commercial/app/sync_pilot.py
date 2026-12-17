"""One-way, transactional import from the authenticated R2 pilot only."""
import json
import os
import sqlite3
import sys
from pathlib import Path
from uuid import UUID

from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import SQLAlchemyError

from . import db, storage


def local_database(directory):
    source = directory / "library.db"
    if not source.is_file() or source.is_symlink():
        raise RuntimeError("Base locale du pilote R2 introuvable.")
    return create_engine("sqlite://", creator=lambda: sqlite3.connect(
        source.resolve().as_uri() + "?mode=ro", uri=True), hide_parameters=True)


def snapshot(source):
    tables = db.Base.metadata.sorted_tables
    with source.connect() as conn:
        conn.exec_driver_sql("BEGIN")
        if conn.exec_driver_sql("PRAGMA quick_check").scalar() != "ok":
            raise RuntimeError("La base SQLite est endommagée.")
        rows = {table.name: [dict(row) for row in conn.execute(select(table)).mappings()]
                for table in tables}
    if rows["jobs"] or rows["cleanup"]:
        raise RuntimeError("Terminez les conversions et le nettoyage du pilote avant le transfert.")
    if not rows["accounts"]:
        raise RuntimeError("Aucun compte à transférer.")
    for user in rows["accounts"]:
        if str(UUID(user["id"])) != user["id"] or user["customer_id"] or user["subscription_id"]:
            raise RuntimeError("Source incompatible avec le pilote.")
    return rows


def verify_files(rows):
    # Reuse R2 objects in place. Do not copy, alter or delete a single book.
    for book in rows["books"]:
        prefix = book["user_id"] + "/" + book["id"] + "/"
        keys = ["texts.json"] + [c["file"] for c in book["chapters"] if c.get("ready")]
        if book["cover"]:
            keys.append("cover.jpg")
        for suffix in keys:
            storage._check(prefix + suffix)
            storage._client().head_object(Bucket=storage.PILOT_BUCKET, Key=prefix + suffix)


def import_rows(rows, target):
    tables = db.Base.metadata.sorted_tables
    # PostgreSQL allocates credit IDs. Translate reservation references by
    # immutable receipt so even a SQLite sequence with gaps is preserved.
    def comparable(name, row):
        return {key: value for key, value in row.items()
                if not (name == "billing_credits" and key == "id")}

    def canonical(name, data):
        return sorted(json.dumps(comparable(name, row), sort_keys=True) for row in data)

    with target.begin() as conn:
        if conn.dialect.name == "postgresql":
            conn.exec_driver_sql("SET LOCAL lock_timeout = '5s'")
            conn.exec_driver_sql("LOCK TABLE liseo_pilot.accounts IN EXCLUSIVE MODE")
        empty = not any(conn.scalar(select(func.count()).select_from(table)) for table in tables)
        credit_ids = {}
        for table in tables:
            name = table.name
            data = rows[name]
            if name == "billing_reservations":
                try:
                    data = [{**row, "parts": [[credit_ids[c], n] for c, n in row["parts"]]}
                            for row in data]
                except KeyError:
                    raise RuntimeError("Réservation sans crédit associé.") from None
            if empty and data:
                conn.execute(table.insert(), [comparable(name, row) for row in data])
            actual = conn.execute(select(table)).mappings().all()
            if canonical(name, actual) != canonical(name, data):
                raise RuntimeError("Les bibliothèques divergent. Aucun écrasement effectué.")
            if name == "billing_credits":
                by_receipt = {r["receipt"]: r["id"] for r in actual}
                credit_ids = {r["id"]: by_receipt[r["receipt"]] for r in data}
    return empty


def run(action):
    if os.getenv("LISEO_POSTGRES") != "1" or db.MODE != "local":
        raise RuntimeError("Utilisez le lanceur du pilote synchronisé.")
    storage.validate_config()
    db.init_db()
    directory = Path(os.environ["DATA_DIR"])
    marker = directory / ".synced"
    if action == "migrate":
        if marker.is_file():
            print("Pilote déjà synchronisé. Aucune nouvelle copie.")
            return
        source = local_database(directory)
        try:
            rows = snapshot(source)
        finally:
            source.dispose()
        verify_files(rows)
        import_rows(rows, db.engine)
        marker.write_text(os.environ["LISEO_PG_PROJECT"] + "\n")
        print("Copie contrôlée et validée. La base SQLite d’origine reste intacte.")
    elif action == "start":
        if (directory / "library.db").exists() and not marker.exists():
            raise RuntimeError("Arrêtez le pilote R2 local et lancez ./dev --migrate-r2.")
        if marker.exists() and marker.read_text().strip() != os.environ["LISEO_PG_PROJECT"]:
            raise RuntimeError("Projet différent du pilote migré.")
    elif action != "check":
        raise RuntimeError("Commande inconnue.")
    with db.engine.connect() as conn:
        count = conn.scalar(select(func.count()).select_from(db.Book))
        print(f"PostgreSQL du pilote vérifié. Livres enregistrés — {count}.")


if __name__ == "__main__":
    try:
        run(sys.argv[1])
    except RuntimeError as exc:
        sys.exit(str(exc))
    except (SQLAlchemyError, OSError, ValueError, storage.BotoCoreError, storage.ClientError) as exc:
        sys.exit(f"Contrôle du pilote interrompu ({type(exc).__name__}). Vérifiez PostgreSQL et R2.")
