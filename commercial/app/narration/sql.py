"""SQLAlchemy adapter. The caller has already locked this account."""
from dataclasses import dataclass

from sqlalchemy.orm import Session

from .. import billing
from ..db import Account, Book, Job, uid


@dataclass
class ConversionWriter:
    db: Session
    user: Account
    book: Book

    def reserve_and_enqueue(self, voice, pending, characters, *, azure):
        job = Job(id=uid(), book_id=self.book.id, user_id=self.user.id,
                  pending=pending, total=characters)
        billing.reserve(self.db, self.user, job.id, characters, azure=azure)
        self.db.add(job)
        self.book.voice, self.book.status, self.book.progress = voice, "queued", 0
        self.book.eta = self.book.error = None
