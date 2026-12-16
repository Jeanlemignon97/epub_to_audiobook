from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path
from threading import RLock

from audiobook_generator.queue.models import BookAnalysis, BookJob, JobStatus, utc_now


class InvalidTransition(ValueError):
    pass


DUPLICATE_PAUSED = "Doublon en pause. Vous pouvez retirer cette copie de la file."


def source_digest(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


ALLOWED_TRANSITIONS = {
    JobStatus.ANALYZING: {JobStatus.PENDING, JobStatus.FAILED},
    JobStatus.PENDING: {JobStatus.CONVERTING, JobStatus.PAUSED, JobStatus.FAILED},
    JobStatus.CONVERTING: {JobStatus.COMPLETED, JobStatus.PAUSED, JobStatus.FAILED},
    JobStatus.PAUSED: {JobStatus.PENDING},
    JobStatus.FAILED: {JobStatus.PENDING},
    JobStatus.COMPLETED: set(),
}


class JobStore:
    def __init__(self, database_path: str | Path):
        self.path = Path(database_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = RLock()
        self._connection = sqlite3.connect(self.path, check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        self._create_schema()
        self._index_legacy_jobs()
        self._recover_interrupted_jobs()

    def _create_schema(self) -> None:
        with self._connection:
            self._connection.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    id TEXT NOT NULL UNIQUE,
                    source_path TEXT NOT NULL,
                    output_dir TEXT NOT NULL,
                    original_name TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    voice TEXT NOT NULL,
                    destination_dir TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL,
                    author TEXT NOT NULL,
                    chapter_count INTEGER NOT NULL,
                    total_characters INTEGER NOT NULL,
                    estimated_hours REAL NOT NULL,
                    estimated_cost REAL NOT NULL,
                    status TEXT NOT NULL,
                    progress REAL NOT NULL,
                    completed_chapters INTEGER NOT NULL,
                    error TEXT NOT NULL,
                    final_path TEXT NOT NULL,
                    max_cost REAL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            columns = {
                row[1] for row in self._connection.execute("PRAGMA table_info(jobs)")
            }
            if "destination_dir" not in columns:
                self._connection.execute(
                    "ALTER TABLE jobs ADD COLUMN destination_dir TEXT NOT NULL DEFAULT ''"
                )
            if "source_sha256" not in columns:
                self._connection.execute("ALTER TABLE jobs ADD COLUMN source_sha256 TEXT")
            self._connection.execute("""
                CREATE INDEX IF NOT EXISTS conversion_lookup
                ON jobs(source_sha256, provider, model, voice, destination_dir)
            """)

    def _index_legacy_jobs(self) -> None:
        # Older installations may already have multiple copies in the queue.
        rows = self._connection.execute(
            "SELECT id, source_path FROM jobs WHERE source_sha256 IS NULL"
        ).fetchall()
        hashes = []
        for row in rows:
            try:
                hashes.append((source_digest(Path(row["source_path"])), row["id"]))
            except OSError:
                continue  # Never infer identity from a filename or title.
        with self._connection:
            self._connection.executemany(
                "UPDATE jobs SET source_sha256 = ? WHERE id = ?", hashes
            )
            self._connection.execute("""
                UPDATE jobs AS copy SET status = 'paused', error = ?, updated_at = ?
                WHERE copy.status = 'pending' AND copy.completed_chapters = 0
                  AND EXISTS (
                    SELECT 1 FROM jobs AS original
                    WHERE original.source_sha256 = copy.source_sha256
                      AND original.provider = copy.provider AND original.model = copy.model
                      AND original.voice = copy.voice AND original.destination_dir = copy.destination_dir
                      AND (original.status IN ('completed', 'converting')
                           OR (original.sequence < copy.sequence AND original.status IN ('paused','pending')))
                  )
            """, (DUPLICATE_PAUSED, utc_now()))

    def _recover_interrupted_jobs(self) -> None:
        with self._connection:
            self._connection.execute(
                """
                UPDATE jobs
                SET status = ?, error = ?, updated_at = ?
                WHERE status = ?
                """,
                (
                    JobStatus.PAUSED.value,
                    "Conversion interrompue lors du dernier arrêt.",
                    utc_now(),
                    JobStatus.CONVERTING.value,
                ),
            )

    def find_identical(self, digest, provider, model, voice, destination_dir) -> BookJob | None:
        with self._lock:
            row = self._connection.execute("""
                SELECT * FROM jobs WHERE source_sha256 = ? AND provider = ?
                  AND model = ? AND voice = ? AND destination_dir = ?
                ORDER BY (error = ?), CASE status WHEN 'converting' THEN 0 WHEN 'completed' THEN 1
                    WHEN 'pending' THEN 2 WHEN 'failed' THEN 4 ELSE 3 END,
                    completed_chapters DESC, sequence LIMIT 1
            """, (digest, provider, model, voice, destination_dir, DUPLICATE_PAUSED)).fetchone()
        return self._row_to_job(row) if row else None

    def add(self, job: BookJob, *, source_sha256: str | None = None) -> BookJob:
        values = (
            job.id, job.source_path, job.output_dir, job.original_name,
            job.provider, job.model, job.voice, job.destination_dir, job.analysis.title,
            job.analysis.author, job.analysis.chapter_count,
            job.analysis.total_characters, job.analysis.estimated_hours,
            job.analysis.estimated_cost, job.status.value, job.progress,
            job.completed_chapters, job.error, job.final_path, job.max_cost,
            job.created_at, job.updated_at, source_sha256,
        )
        with self._lock, self._connection:
            if source_sha256:
                # Reserve the write lock before checking, including across connections.
                self._connection.execute("BEGIN IMMEDIATE")
                existing = self.find_identical(
                    source_sha256, job.provider, job.model, job.voice, job.destination_dir
                )
                if existing:
                    return existing
            self._connection.execute(
                """
                INSERT INTO jobs (
                    id, source_path, output_dir, original_name, provider, model,
                    voice, destination_dir, title, author, chapter_count, total_characters,
                    estimated_hours, estimated_cost, status, progress,
                    completed_chapters, error, final_path, max_cost, created_at,
                    updated_at, source_sha256
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                values,
            )
        return job

    @staticmethod
    def _row_to_job(row: sqlite3.Row) -> BookJob:
        return BookJob(
            id=row["id"], source_path=row["source_path"],
            output_dir=row["output_dir"], original_name=row["original_name"],
            provider=row["provider"], model=row["model"], voice=row["voice"],
            destination_dir=row["destination_dir"],
            analysis=BookAnalysis(
                title=row["title"], author=row["author"],
                chapter_count=row["chapter_count"],
                total_characters=row["total_characters"],
                estimated_hours=row["estimated_hours"],
                estimated_cost=row["estimated_cost"],
            ),
            status=JobStatus(row["status"]), progress=row["progress"],
            completed_chapters=row["completed_chapters"], error=row["error"],
            final_path=row["final_path"], max_cost=row["max_cost"],
            created_at=row["created_at"], updated_at=row["updated_at"],
        )

    def get(self, job_id: str) -> BookJob:
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM jobs WHERE id = ?", (job_id,)
            ).fetchone()
        if row is None:
            raise KeyError(job_id)
        return self._row_to_job(row)

    def list_jobs(self) -> list[BookJob]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM jobs ORDER BY sequence"
            ).fetchall()
        return [self._row_to_job(row) for row in rows]

    def next_pending(self) -> BookJob | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM jobs WHERE status = ? ORDER BY sequence LIMIT 1",
                (JobStatus.PENDING.value,),
            ).fetchone()
        return self._row_to_job(row) if row else None

    def transition(self, job_id: str, status: JobStatus, error: str = "", **changes) -> BookJob:
        with self._lock, self._connection:
            self._connection.execute("BEGIN IMMEDIATE")
            current = self.get(job_id)
            if status not in ALLOWED_TRANSITIONS[current.status]:
                raise InvalidTransition(f"{current.status.value} -> {status.value}")
            if status is JobStatus.PENDING:
                digest = self._connection.execute(
                    "SELECT source_sha256 FROM jobs WHERE id = ?", (job_id,)
                ).fetchone()[0]
                existing = self.find_identical(
                    digest, current.provider, current.model, current.voice, current.destination_dir
                )
                if existing and existing.id != job_id:
                    raise InvalidTransition("Cette conversion existe déjà. Utilisez la fiche d’origine.")
            return self.update(job_id, status=status, error=error, **changes)

    def update(self, job_id: str, **changes) -> BookJob:
        if "status" in changes and isinstance(changes["status"], JobStatus):
            changes["status"] = changes["status"].value
        allowed = {
            "status", "progress", "completed_chapters", "error", "final_path",
            "max_cost", "voice", "model", "provider",
        }
        unknown = set(changes) - allowed
        if unknown:
            raise ValueError(f"Unsupported fields: {sorted(unknown)}")
        changes["updated_at"] = utc_now()
        assignments = ", ".join(f"{key} = ?" for key in changes)
        values = list(changes.values()) + [job_id]
        with self._lock, self._connection:
            self._connection.execute(
                f"UPDATE jobs SET {assignments} WHERE id = ?", values
            )
            return self.get(job_id)

    def delete(self, job_id: str, *, only_unstarted: bool = False) -> BookJob | None:
        with self._lock, self._connection:
            self._connection.execute("BEGIN IMMEDIATE")
            try:
                current = self.get(job_id)
            except KeyError:
                return None
            if only_unstarted and (
                current.status not in {JobStatus.PENDING, JobStatus.PAUSED}
                or current.completed_chapters or current.final_path
            ):
                return None
            if current.status is JobStatus.CONVERTING:
                raise InvalidTransition("Arrêtez la conversion avant de retirer ce livre.")
            self._connection.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
            return current

    def close(self) -> None:
        with self._lock:
            self._connection.close()
