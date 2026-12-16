from __future__ import annotations

import os
import shutil
import uuid
from pathlib import Path

from audiobook_generator.queue.analyzer import analyze_epub
from audiobook_generator.queue.models import BookJob, JobStatus
from audiobook_generator.queue.naming import safe_book_name
from audiobook_generator.queue.runner import QueueRunner
from audiobook_generator.queue.store import JobStore, source_digest


class QueueService:
    MAX_FILES_PER_IMPORT = 3

    def __init__(self, data_dir: str | Path = "audiobook_data", runner_factory=QueueRunner):
        self.data_dir = Path(data_dir).resolve()
        self.jobs_dir = self.data_dir / "jobs"
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self.store = JobStore(self.data_dir / "queue.sqlite3")
        self.runner = runner_factory(self.store)
        self._closed = False

    def add_books(
        self,
        files,
        provider: str,
        model: str,
        voice: str,
        max_cost: float | None = None,
        destination_dir: str | Path = "",
        *,
        reused: list[BookJob] | None = None,
    ) -> list[BookJob]:
        files = list(files or [])
        if len(files) > self.MAX_FILES_PER_IMPORT:
            raise ValueError(
                f"Vous pouvez ajouter au maximum {self.MAX_FILES_PER_IMPORT} EPUB à la fois."
            )
        destination = (
            str(Path(destination_dir).expanduser().resolve()) if destination_dir else ""
        )
        if destination:
            Path(destination).mkdir(parents=True, exist_ok=True)
        jobs = {}
        for uploaded in files:
            source = Path(uploaded if isinstance(uploaded, (str, os.PathLike)) else uploaded.name)
            digest = source_digest(source)
            existing = self.store.find_identical(digest, provider, model, voice, destination)
            if existing:
                jobs[existing.id] = existing
                if reused is not None:
                    reused.append(existing)
                continue
            job_id = str(uuid.uuid4())
            analysis = analyze_epub(source, provider, model)
            job_dir = self.jobs_dir / f"{safe_book_name(analysis.title)}-{job_id[:8]}"
            job_dir.mkdir(parents=True, exist_ok=False)
            private_source = job_dir / "source.epub"
            try:
                shutil.copy2(source, private_source)
                if source_digest(private_source) != digest:
                    raise ValueError("Le fichier a changé pendant l’import. Sélectionnez-le de nouveau.")
                job = BookJob(
                    id=job_id, source_path=str(private_source),
                    output_dir=str(job_dir / "chapters"), original_name=source.name,
                    provider=provider, model=model, voice=voice,
                    analysis=analysis, max_cost=max_cost,
                    destination_dir=destination,
                )
                saved = self.store.add(job, source_sha256=digest)
            except Exception:
                shutil.rmtree(job_dir, ignore_errors=True)
                raise
            if saved.id != job_id:
                shutil.rmtree(job_dir, ignore_errors=True)
                if reused is not None:
                    reused.append(saved)
            jobs[saved.id] = saved
        return list(jobs.values())

    def set_openai_api_key(self, api_key: str) -> None:
        key = (api_key or "").strip()
        if not key:
            return
        if not hasattr(self.runner, "environ"):
            self.runner.environ = {}
        self.runner.environ["OPENAI_API_KEY"] = key

    def has_openai_api_key(self) -> bool:
        return bool(getattr(self.runner, "environ", {}).get("OPENAI_API_KEY", "").strip())

    def list_jobs(self):
        return self.store.list_jobs()

    def start(self) -> None:
        self.runner.start()

    def pause(self, job_id: str) -> None:
        self.runner.pause(job_id)

    def resume(self, job_id: str) -> None:
        self.runner.retry(job_id)
        self.runner.start()

    def retry(self, job_id: str) -> None:
        self.runner.retry(job_id)
        self.runner.start()

    def delete(self, job_id: str, *, only_unstarted: bool = False) -> bool:
        job = self.store.delete(job_id, only_unstarted=only_unstarted)
        if job:
            self._remove_work_files(job)
        return job is not None

    def _remove_work_files(self, job: BookJob) -> None:
        directory = Path(job.output_dir).parent.resolve()
        if directory.parent != self.jobs_dir or Path(job.source_path) != directory / "source.epub":
            return
        # A legacy M4B may live inside the job directory itself.
        if job.final_path and Path(job.final_path).resolve().is_relative_to(directory):
            return
        if (directory / "chapters").is_dir():
            shutil.rmtree(directory / "chapters", ignore_errors=True)
        try:
            (directory / "source.epub").unlink(missing_ok=True)
            directory.rmdir()  # Leave unrelated files and older exports untouched.
        except OSError:
            pass

    def remove_duplicates(self) -> int:
        groups: dict[tuple[str, str, str, str, str], list[BookJob]] = {}
        for job in self.store.list_jobs():
            if job.status is JobStatus.FAILED:
                continue
            try:
                digest = source_digest(Path(job.source_path))
            except OSError:
                continue
            key = (digest, job.provider, job.model, job.voice, job.destination_dir)
            groups.setdefault(key, []).append(job)

        removed = 0
        for jobs in groups.values():
            keeper = next(
                (job for job in jobs if job.status is JobStatus.CONVERTING),
                next((job for job in jobs if job.status is JobStatus.COMPLETED), jobs[0]),
            )
            for job in jobs:
                if job.id == keeper.id:
                    continue
                if self.delete(job.id, only_unstarted=True):
                    removed += 1
        return removed

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.runner.stop()
        self.store.close()
