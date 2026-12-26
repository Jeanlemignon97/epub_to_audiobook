"""One job at a time, short transactions around long speech calls."""
import logging
from dataclasses import dataclass
from functools import partial
from typing import Callable

from ..narration.domain import AZURE_IDS
from ..narration.progress import estimate
from . import repair
from .errors import Failure, LeaseLost
from .ledger import Ledger
from .timing import by_pause
from .library import LEASE, prefix, uid
from .ports import Factory, Objects, Speech

log = logging.getLogger(__name__)


@dataclass
class Worker:
    factory: Factory
    objects: Objects
    speech: Speech
    clock: Callable

    def clean(self):
        with self.factory() as store:
            for task in store.due_objects(self.clock()):
                try:
                    if task.key.endswith("/"):
                        self.objects.delete_prefix(task.key)
                    else:
                        self.objects.delete(task.key)
                except Exception:
                    task.due = self.clock() + 60
                    log.warning("Storage removal delayed")
                else:
                    store.cleaned(task)
            store.commit()

    def claim(self):
        with self.factory() as store:
            for key, owner in store.due_jobs(self.clock()):
                store.lock(owner)
                job = store.job_by_id(key)
                if job and job.expires <= self.clock():
                    book = store.find(owner, job.book_id)
                    job.lease, job.expires = uid(), self.clock() + LEASE
                    book.status = "running"
                    # A new worker can only resume from published chapters.
                    book.progress, book.eta = job.used * 100 // job.total, None
                    store.commit()
                    return job, book
                store.rollback()
        return None

    def finish(self, store, user, job, book, error=None):
        ledger = Ledger(store, self.clock)
        ledger.settle(user, job.id, job.used)
        book.status = "failed" if error else "ready"
        book.progress = job.used * 100 // job.total
        book.error, book.eta = error, None
        ledger.notify(user, "incident" if error else "ready", job.id)
        store.remove_job(job)

    def chapter_done(self, claim, index, audio, duration, started, previous, timeline=None):
        filename = uid() + ".mp3"
        key = f"{claim.user_id}/{claim.book_id}/{filename}"
        with self.factory() as store:
            store.stage(key, self.clock() + LEASE)
            store.commit()
            try:
                self.objects.put(key, audio, "audio/mpeg")
            except Exception:
                store.discard(key)
                store.commit()
                raise
            user = store.lock(claim.user_id)
            job = store.job_by_id(claim.id)
            if not self.owns_chapter(job, claim, index):
                store.discard(key)
                store.commit()
                return False
            book = store.find(user.id, job.book_id)
            old = dict(book.chapters[index])
            if info := old.pop("repair", None):
                for item in ("other", "before", "after"):
                    store.stage(prefix(book) + info[item]["file"], self.clock())
                    book.size -= info[item]["size"]
            if old.get("file"):
                store.stage(prefix(book) + old["file"], self.clock())
            chapters = list(book.chapters)
            chapters[index] = dict(old, ready=True, file=filename, size=len(audio), pronunciation=1,
                                   duration=duration, voice=book.voice, timeline=timeline)
            book.chapters = chapters
            book.size += len(audio) - old.get("size", 0)
            store.publish(key, self.clock())
            store.generation(user.id, old["characters"], book.voice in AZURE_IDS)
            job.used += old["characters"]
            job.pending = job.pending[1:]
            job.expires = self.clock() + LEASE
            if not job.pending:
                self.finish(store, user, job, book)
            else:
                book.progress, book.eta = estimate(job.used, job.total, previous, self.clock() - started)
            store.commit()
            return True

    def owns_chapter(self, job, claim, index):
        return (job is not None and job.lease == claim.lease and job.expires > self.clock()
                and bool(job.pending) and job.pending[0] == index)

    def progress(self, claim, index, started, done, total):
        with self.factory() as store:
            store.lock(claim.user_id)
            job = store.job_by_id(claim.id)
            if not self.owns_chapter(job, claim, index):
                raise LeaseLost
            job.expires = self.clock() + LEASE
            if done:
                # Only chapter_done changes the reservation or publishes a track.
                book = store.find(claim.user_id, claim.book_id)
                amount = job.total if isinstance(index, dict) else book.chapters[index]["characters"]
                partial_chars = amount * done // total
                book.progress, book.eta = estimate(
                    job.used + partial_chars, job.total, claim.used, self.clock() - started)
            store.commit()

    def repair_chapter(self, claim, book, task, texts, started):
        index = task["chapter"]
        part = book.chapters[index]
        cuts = [repair.Cut(*row) for row in task["cuts"]]
        text, voice = texts[index], part["voice"]
        unique = repair.snippets(text, cuts)
        if (not cuts or repair.signature(part, cuts) != task["revision"]
                or sum(map(len, unique)) != claim.total):
            raise Failure("conflict", "La piste a changé. Relancez l’analyse.")
        original = self.objects.read(prefix(book) + part["file"])
        clips = {}
        done = 0
        for line in unique:
            self.progress(claim, task, started, done, claim.total + 1)
            clips[line] = self.speech.synthesize(line, voice)
            done += len(line)
        self.progress(claim, task, started, done, claim.total + 1)
        edits = ((cut, clips[text[cut.start:cut.end]]) for cut in cuts)
        audio, before, after, spans = self.speech.splice(original, edits)
        duration = self.speech.duration(audio)
        predicted = part["duration"] + (spans[-1][3] - spans[-1][1]) / 1000
        if abs(predicted - duration) > .1:
            raise Failure("invalid", "Durée incohérente. La piste d’origine a été conservée.")
        timeline = repair.retime(part["timeline"], spans, cuts)
        files = {k: dict(file=uid()+".mp3", size=len(data)) for k, data in
                 (("full", audio), ("before", before), ("after", after))}
        with self.factory() as store:
            for item in files.values():
                store.stage(prefix(book) + item["file"], self.clock()+LEASE)
            store.commit()
            for name, data in (("full", audio), ("before", before), ("after", after)):
                self.objects.put(prefix(book) + files[name]["file"], data, "audio/mpeg")
            user = store.lock(claim.user_id)
            job = store.job_by_id(claim.id)
            if not self.owns_chapter(job, claim, task):
                raise LeaseLost
            current = store.find(user.id, job.book_id)
            parts = list(current.chapters)
            if parts[index]["file"] != part["file"]:
                raise Failure("conflict", "Piste modifiée pendant la correction.")
            info = dict(corrected=True, other=part, spans=spans, count=sum(c.count for c in cuts),
                        skipped=task["skipped"], before=files["before"], after=files["after"])
            parts[index] = dict(part, **files["full"], timeline=timeline, duration=duration, repair=info)
            current.chapters = parts
            repair.update_positions(current, index, spans)
            for item in files.values():
                store.publish(prefix(book) + item["file"], self.clock())
                current.size += item["size"]
            job.used = job.total
            store.generation(user.id, job.used, voice in AZURE_IDS)
            self.finish(store, user, job, current)
            store.commit()

    def run(self):
        self.clean()
        claimed = self.claim()
        if not claimed:
            return False
        claim, book = claimed
        started = self.clock()
        try:
            texts = self.objects.texts(prefix(book))
            for index in claim.pending:
                if isinstance(index, dict):
                    self.repair_chapter(claim, book, index, texts, started)
                    break
                data = self.speech.synthesize(texts[index], book.voice,
                                              on_progress=partial(self.progress, claim, index, started))
                duration = self.speech.duration(data)
                try:
                    timeline = by_pause(texts[index], duration, self.speech.pauses(data),
                                        voice=book.voice)
                except Exception:
                    # Optional analysis must never cause a paid synthesis to be retried.
                    log.warning("Chapter timings unavailable, using estimated positions")
                    timeline = None
                if not self.chapter_done(claim, index, data, duration, started, claim.used, timeline):
                    break
        except LeaseLost:
            pass
        except Exception as exc:
            log.warning("Chapter conversion interrupted")
            detail = str(exc) if isinstance(exc, Failure) else "Conversion interrompue. Réessayez les chapitres manquants."
            if isinstance(claim.pending[0], dict) and not isinstance(exc, Failure):
                detail = "Correction interrompue. La piste d’origine a été conservée."
            with self.factory() as store:
                user = store.lock(claim.user_id)
                job = store.job_by_id(claim.id)
                if job and job.lease == claim.lease:
                    self.finish(store, user, job, store.find(user.id, job.book_id), detail)
                    store.commit()
        self.clean()
        return True
