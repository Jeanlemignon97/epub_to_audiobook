"""One job at a time, short transactions around long speech calls."""
import logging
from dataclasses import dataclass
from typing import Callable

from ..narration.domain import AZURE_IDS
from .errors import Failure, LeaseLost
from .ledger import Ledger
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
                    store.commit()
                    return job, book
                store.rollback()
        return None

    def finish(self, store, user, job, book, error=None):
        ledger = Ledger(store, self.clock)
        ledger.settle(user, job.id, job.used)
        book.status = "failed" if error else "ready"
        book.error, book.eta = error, None
        ledger.notify(user, "incident" if error else "ready", job.id)
        store.remove_job(job)

    def chapter_done(self, claim, index, audio, duration, started, previous):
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
            if not job or job.lease != claim.lease or not job.pending or job.pending[0] != index:
                store.discard(key)
                store.commit()
                return False
            book = store.find(user.id, job.book_id)
            old = book.chapters[index]
            if old.get("file"):
                store.stage(prefix(book) + old["file"], self.clock())
            chapters = list(book.chapters)
            chapters[index] = dict(old, ready=True, file=filename, size=len(audio),
                                   duration=duration, voice=book.voice)
            book.chapters = chapters
            book.size += len(audio) - old.get("size", 0)
            store.publish(key, self.clock())
            store.generation(user.id, old["characters"], book.voice in AZURE_IDS)
            job.used += old["characters"]
            job.pending = job.pending[1:]
            job.expires = self.clock() + LEASE
            book.progress = job.used * 100 // job.total
            if not job.pending:
                self.finish(store, user, job, book)
            else:
                book.eta = max(1, (self.clock() - started) * (job.total - job.used) // (job.used - previous))
            store.commit()
            return True

    def renew(self, claim):
        with self.factory() as store:
            store.lock(claim.user_id)
            job = store.job_by_id(claim.id)
            if not job or job.lease != claim.lease or job.expires <= self.clock():
                raise LeaseLost
            job.expires = self.clock() + LEASE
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
                data = self.speech.synthesize(texts[index], book.voice, before_chunk=lambda: self.renew(claim))
                if not self.chapter_done(claim, index, data, self.speech.duration(data), started, claim.used):
                    break
        except LeaseLost:
            pass
        except Exception as exc:
            log.warning("Chapter conversion interrupted")
            detail = str(exc) if isinstance(exc, Failure) else "Conversion interrompue. Réessayez les chapitres manquants."
            with self.factory() as store:
                user = store.lock(claim.user_id)
                job = store.job_by_id(claim.id)
                if job and job.lease == claim.lease:
                    self.finish(store, user, job, store.find(user.id, job.book_id), detail)
                    store.commit()
        self.clean()
        return True
