"""Cloud Run Jobs entry point. Jobs use the same credentials and ledger as the API."""
import time
from . import billing, books
from .main import startup


def run():
    startup()
    billing.maintenance()
    # Finish the current book before yielding. Concurrent runs use DB leases.
    deadline = time.monotonic() + 40 * 60
    while time.monotonic() < deadline and books.run_job():
        billing.maintenance()


if __name__ == "__main__":
    run()
