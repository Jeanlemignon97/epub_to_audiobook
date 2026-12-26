"""Private service tables. All mutations that affect one reader lock that account first."""
import os
import re
import time
from pathlib import Path
from uuid import uuid4

from sqlalchemy import JSON, BigInteger, ForeignKey, Index, String, create_engine, event, inspect, select, text, update
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from . import beta


def now() -> int:
    return int(time.time())


def uid() -> str:
    return str(uuid4())


MODE = os.getenv("MODE", "local")
if MODE not in {"local", "cloud"}:
    raise RuntimeError("MODE must be local or cloud")


def _pilot_engine():
    """The pilot API can access only its dedicated Supabase schema."""
    project = os.getenv("LISEO_PG_PROJECT", "")
    host = os.getenv("LISEO_PG_HOST", "")
    password = os.getenv("LISEO_PG_PASSWORD", "")
    if not (
        (MODE == "local" or beta.enabled()) and not os.getenv("DATABASE_URL")
        and os.getenv("LISEO_SUPABASE_AUTH") == os.getenv("LISEO_R2") == "1"
        and os.getenv("R2_BUCKET") == "liseo-pilot-eu"
        and re.fullmatch(r"[a-z0-9]{20}", project)
        and os.getenv("SUPABASE_URL") == f"https://{project}.supabase.co"
        and re.fullmatch(r"aws-\d+-eu-west-3\.pooler\.supabase\.com", host)
        and re.fullmatch(r"[a-zA-Z0-9_-]{32,100}", password)
    ):
        raise RuntimeError("Configuration PostgreSQL du pilote invalide")
    dsn = URL.create("postgresql+psycopg", username=f"liseo_pilot_api.{project}",
                     password=password, host=host, port=5432, database="postgres")
    engine = create_engine(dsn, pool_pre_ping=True, pool_size=4, max_overflow=1,
                           pool_timeout=12, pool_recycle=900, hide_parameters=True,
                           connect_args={"prepare_threshold": None, "sslmode": "verify-full",
                                         "sslrootcert": str(Path(__file__).resolve().parents[1] / ".env.pg.crt"), "connect_timeout": 8})

    @event.listens_for(engine, "begin")
    def private_path(conn):
        conn.exec_driver_sql("SET LOCAL search_path TO liseo_pilot")

    return engine


def _engine():
    if os.getenv("LISEO_POSTGRES", "0") not in {"0", "1"}:
        raise RuntimeError("LISEO_POSTGRES doit valoir 0 ou 1")
    if os.getenv("LISEO_POSTGRES") == "1":
        return _pilot_engine()
    url = os.getenv("DATABASE_URL")
    if MODE == "cloud":
        if not url or make_url(url).get_backend_name() not in ("postgresql", "postgres"):
            raise RuntimeError("PostgreSQL DATABASE_URL required")
        dsn = make_url(url).set(drivername="postgresql+psycopg")
        sslmode = dsn.query.get("sslmode")
        if sslmode not in ("verify-ca", "verify-full"):
            sslmode = "require"
        return create_engine(dsn, pool_pre_ping=True, hide_parameters=True,
                             connect_args={"prepare_threshold": None, "sslmode": sslmode})
    if not url:
        directory = Path(os.getenv("DATA_DIR") or Path(__file__).resolve().parents[1] / "data")
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        url = f"sqlite:///{directory}/library.db"
    if make_url(url).get_backend_name() != "sqlite":
        raise RuntimeError("Local demo requires SQLite")
    engine = create_engine(url, hide_parameters=True, connect_args={
        "check_same_thread": False, "timeout": 30})

    @event.listens_for(engine, "connect")
    def sqlite_setup(connection, _):
        connection.execute("PRAGMA foreign_keys = ON")
    return engine


engine = _engine()
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class Account(Base):
    __tablename__ = "accounts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    email: Mapped[str]
    expires_at: Mapped[int] = mapped_column(BigInteger, default=0)
    cancel_pending: Mapped[bool] = mapped_column(default=False)
    customer_id: Mapped[str | None] = mapped_column(unique=True)
    subscription_id: Mapped[str | None] = mapped_column(unique=True)
    prefs: Mapped[dict] = mapped_column(JSON, default=lambda: {
        "speed": 1.0, "font": 18, "theme": "dark"})
    previews: Mapped[list] = mapped_column(JSON, default=list)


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


class Book(Base):
    __tablename__ = "books"
    __table_args__ = (Index("uq_books_reader_source", "user_id", "source_sha256", unique=True),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), index=True)
    source_sha256: Mapped[str | None] = mapped_column(String(64))
    # Starts at import time and advances with each saved reading position.
    last_read: Mapped[int] = mapped_column("created", BigInteger, default=now)
    title: Mapped[str]
    author: Mapped[str]
    cover: Mapped[bool]
    chapters: Mapped[list] = mapped_column(JSON)
    state: Mapped[dict] = mapped_column(JSON, default=lambda: {
        "chapter": 0, "position": 0, "favorite": False, "bookmarks": []})
    status: Mapped[str] = mapped_column(default="draft")
    progress: Mapped[int] = mapped_column(default=0)
    eta: Mapped[int | None]
    voice: Mapped[str | None]
    error: Mapped[str | None]
    size: Mapped[int] = mapped_column(BigInteger)


class Job(Base):
    """One active conversion per book. Successful chapters persist independently."""
    __tablename__ = "jobs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), index=True)
    book_id: Mapped[str] = mapped_column(ForeignKey("books.id"), unique=True)
    created: Mapped[int] = mapped_column(BigInteger, default=now)
    pending: Mapped[list] = mapped_column(JSON)  # Chapter indices or a single repair plan
    total: Mapped[int]
    used: Mapped[int] = mapped_column(default=0)
    lease: Mapped[str | None]
    expires: Mapped[int] = mapped_column(BigInteger, index=True, default=0)


class Cleanup(Base):
    """Retry storage deletion across process or network failures."""
    __tablename__ = "cleanup"
    key: Mapped[str] = mapped_column(primary_key=True)
    due: Mapped[int] = mapped_column(BigInteger, index=True, default=now)


class VoiceCost(Base):
    """Actual monthly totals supplied by the operator, stored in millionths of a euro."""
    __tablename__ = "voice_costs"
    user_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), primary_key=True)
    month: Mapped[str] = mapped_column(String(7), primary_key=True, index=True)
    micros: Mapped[int] = mapped_column(BigInteger)


class Generation(Base):
    """Only numeric usage survives book deletion."""
    __tablename__ = "generations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), index=True)
    created: Mapped[int] = mapped_column(BigInteger, index=True, default=now)
    characters: Mapped[int]
    azure: Mapped[bool] = mapped_column(default=False, server_default=text("false"))


class Receipt(Base):
    __tablename__ = "request_receipts"
    user_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), primary_key=True)
    request_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    result: Mapped[str | None]
    expires: Mapped[int] = mapped_column(BigInteger, index=True)


def lock_account(db: Session, uid: str) -> Account:
    if db.get_bind().dialect.name == "sqlite":
        # SQLite ignores FOR UPDATE. Acquire the write lock before reading balances.
        db.execute(update(Account).where(Account.id == uid).values(expires_at=Account.expires_at))
    return db.execute(select(Account).filter_by(id=uid).with_for_update()
                      .execution_options(populate_existing=True)).scalar_one()


def init_db():
    if engine.dialect.name == "sqlite":
        Base.metadata.create_all(engine)
        # Existing personal libraries predate the optional Azure balance.
        with engine.begin() as conn:
            if "azure" not in {c["name"] for c in inspect(conn).get_columns("generations")}:
                conn.execute(text("ALTER TABLE generations ADD COLUMN azure BOOLEAN NOT NULL DEFAULT false"))
            if "source_sha256" not in {c["name"] for c in inspect(conn).get_columns("books")}:
                conn.execute(text("ALTER TABLE books ADD COLUMN source_sha256 VARCHAR(64)"))
            conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_books_reader_source "
                              "ON books(user_id, source_sha256)"))
    else:
        # Migrations, including RLS and revokes, must be applied before startup.
        with engine.connect() as conn:
            schema = "liseo_pilot" if MODE == "local" or beta.enabled() else "public"
            if schema == "liseo_pilot" and not conn.scalar(text("""
                SELECT current_user = 'liseo_pilot_api' AND current_schema() = 'liseo_pilot'
                AND NOT has_table_privilege(current_user, 'public.books', 'SELECT')
                AND NOT (SELECT rolbypassrls FROM pg_roles WHERE rolname = current_user)
            """)):
                raise RuntimeError("Rôle PostgreSQL ou schéma du pilote invalide")
            private = set(conn.scalars(text("""
                SELECT relname FROM pg_class
                WHERE relnamespace = to_regnamespace(:schema) AND relrowsecurity
                AND NOT has_table_privilege('authenticated', oid, 'SELECT,INSERT,UPDATE,DELETE')
                AND NOT has_table_privilege('anon', oid, 'SELECT,INSERT,UPDATE,DELETE')
            """), {"schema": schema}))
            if set(Base.metadata.tables) - private:
                raise RuntimeError("Missing or exposed private tables. Apply Supabase migrations.")
            for table in Base.metadata.sorted_tables:
                conn.execute(select(table).limit(0))
