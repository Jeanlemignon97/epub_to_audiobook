import shutil
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier

import pytest

from audiobook_generator.queue.models import JobStatus
from audiobook_generator.queue.service import QueueService
from audiobook_generator.queue.store import InvalidTransition


EXAMPLE = Path("examples/The_Life_and_Adventures_of_Robinson_Crusoe.epub")


class IdleRunner:
    def __init__(self, store, **kwargs):
        self.store = store
        self.started = False

    def start(self):
        self.started = True

    def pause(self, job_id):
        self.store.transition(job_id, JobStatus.PAUSED)

    def retry(self, job_id):
        self.store.transition(job_id, JobStatus.PENDING)

    def stop(self):
        pass


def test_service_imports_multiple_epubs_into_private_directories(tmp_path: Path):
    service = QueueService(tmp_path / "data", runner_factory=IdleRunner)
    revised = tmp_path / "revised.epub"
    revised.write_bytes(EXAMPLE.read_bytes() + b"revision")

    jobs = service.add_books(
        [EXAMPLE, revised], provider="edge", model="", voice="fr-FR-DeniseNeural"
    )

    assert len(jobs) == 2
    assert jobs[0].id != jobs[1].id
    assert all(Path(job.source_path).is_file() for job in jobs)
    assert all(job.analysis.title.replace(" ", "_").split("_")[0] in Path(job.source_path).parent.name for job in jobs)
    assert all(job.status is JobStatus.PENDING for job in jobs)
    assert len(service.list_jobs()) == 2


def test_service_retry_starts_runner(tmp_path: Path):
    service = QueueService(tmp_path / "data", runner_factory=IdleRunner)
    job = service.add_books([EXAMPLE], "edge", "", "fr-FR-DeniseNeural")[0]
    service.store.transition(job.id, JobStatus.FAILED, error="Erreur")

    service.retry(job.id)

    assert service.store.get(job.id).status is JobStatus.PENDING
    assert service.runner.started


def test_service_limits_each_import_to_three_books(tmp_path: Path):
    service = QueueService(tmp_path / "data", runner_factory=IdleRunner)

    with pytest.raises(ValueError, match="maximum 3 EPUB"):
        service.add_books([EXAMPLE] * 4, "edge", "", "fr-FR-DeniseNeural")


def test_service_records_destination_and_keeps_api_key_in_memory(tmp_path: Path):
    service = QueueService(tmp_path / "data", runner_factory=IdleRunner)
    destination = tmp_path / "exports"

    service.set_openai_api_key("temporary-key")
    job = service.add_books(
        [EXAMPLE], "openai", "gpt-4o-mini-tts", "alloy",
        destination_dir=destination,
    )[0]

    assert Path(job.destination_dir) == destination.resolve()
    assert service.runner.environ["OPENAI_API_KEY"] == "temporary-key"
    assert "temporary-key" not in (tmp_path / "data" / "queue.sqlite3").read_bytes().decode(
        "utf-8", errors="ignore"
    )


def legacy_copies(service):
    original, = service.add_books([EXAMPLE], "edge", "", "fr-FR-HenriNeural")
    copies = []
    for name in ("copy1", "copy2"):
        directory = service.jobs_dir / name
        shutil.copytree(Path(original.source_path).parent, directory)
        copies.append(service.store.add(replace(
            original, id=name, source_path=str(directory / "source.epub"),
            output_dir=str(directory / "chapters"),
        )))
    return [original, *copies]


def test_remove_duplicates_keeps_active_book_and_different_voice(tmp_path: Path):
    service = QueueService(tmp_path / "data", runner_factory=IdleRunner)
    originals = legacy_copies(service)
    other_voice = service.add_books(
        [EXAMPLE], "edge", "", "fr-FR-DeniseNeural"
    )[0]
    service.store.transition(originals[0].id, JobStatus.CONVERTING)
    duplicate_paths = [Path(job.source_path) for job in originals[1:]]

    removed = service.remove_duplicates()

    assert removed == 2
    assert {job.id for job in service.list_jobs()} == {originals[0].id, other_voice.id}
    assert Path(originals[0].source_path).is_file()
    assert Path(other_voice.source_path).is_file()
    assert all(not path.exists() for path in duplicate_paths)
    assert EXAMPLE.is_file()


def test_duplicate_renamed_in_batch_and_across_restarts(tmp_path):
    copy = tmp_path / "renamed.epub"
    shutil.copyfile(EXAMPLE, copy)
    service = QueueService(tmp_path, runner_factory=IdleRunner)
    reused = []
    original, = service.add_books([EXAMPLE, copy], "edge", "", "Henri", reused=reused)
    assert reused == [original]
    service.pause(original.id)
    service.close()
    service = QueueService(tmp_path, runner_factory=IdleRunner)
    paused, = service.add_books([copy], "edge", "", "Henri")
    assert paused.id == original.id and paused.status is JobStatus.PAUSED
    service.resume(original.id)
    for status in (JobStatus.CONVERTING, JobStatus.FAILED, JobStatus.PENDING,
                   JobStatus.CONVERTING, JobStatus.COMPLETED):
        service.store.transition(original.id, status)
        assert service.add_books([copy], "edge", "", "Henri")[0].id == original.id
    assert len(service.list_jobs()) == 1
    for args in [("edge", "", "Denise"), ("other", "", "Henri"), ("edge", "other", "Henri")]:
        assert service.add_books([copy], *args)[0].id != original.id
    assert service.add_books([copy], "edge", "", "Henri", destination_dir=tmp_path)[0].id != original.id
    assert len(service.list_jobs()) == 5


def test_concurrent_import_across_connections_creates_one_copy(tmp_path, monkeypatch):
    services = [QueueService(tmp_path, runner_factory=IdleRunner) for _ in range(2)]
    barrier = Barrier(2)
    def submit(service):
        insert = service.store.add
        def simultaneous_insert(*args, **kwargs):
            barrier.wait(timeout=15)
            return insert(*args, **kwargs)
        monkeypatch.setattr(service.store, "add", simultaneous_insert)
        return service.add_books([EXAMPLE], "edge", "", "Henri")[0]
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.map(submit, services)
    assert first.id == second.id
    assert len(services[0].list_jobs()) == 1
    assert list(services[0].jobs_dir.iterdir()) == [Path(first.source_path).parent]


def test_legacy_duplicates_are_paused_and_cannot_restart_alongside_original(tmp_path):
    service = QueueService(tmp_path, runner_factory=IdleRunner)
    first, second, third = legacy_copies(service)
    service.store.transition(first.id, JobStatus.CONVERTING, completed_chapters=3)
    service.close()
    service = QueueService(tmp_path, runner_factory=IdleRunner)
    assert len(service.list_jobs()) == 3
    assert all(job.status is JobStatus.PAUSED for job in service.list_jobs())
    assert "Doublon" in service.store.get(second.id).error
    with pytest.raises(InvalidTransition):
        service.resume(second.id)
    service.resume(first.id)
    assert service.store.next_pending().id == first.id
    with pytest.raises(InvalidTransition):
        service.resume(third.id)
    assert service.store.get(first.id).completed_chapters == 3


@pytest.mark.parametrize("internal", [False, True])
def test_removal_preserves_finished_audio_and_allows_explicit_reimport(tmp_path, internal):
    service = QueueService(tmp_path, runner_factory=IdleRunner)
    first, = service.add_books([EXAMPLE], "edge", "", "Henri")
    service.store.transition(first.id, JobStatus.CONVERTING)
    with pytest.raises(InvalidTransition):
        service.delete(first.id)
    path = (Path(first.source_path).parent if internal else tmp_path) / "finished.m4b"
    path.write_bytes(b"finished")
    service.store.transition(first.id, JobStatus.COMPLETED, final_path=str(path))
    service.delete(first.id)
    service.delete(first.id)
    assert service.list_jobs() == []
    assert path.read_bytes() == b"finished" and EXAMPLE.is_file()
    assert service.add_books([EXAMPLE], "edge", "", "Henri")[0].id != first.id
