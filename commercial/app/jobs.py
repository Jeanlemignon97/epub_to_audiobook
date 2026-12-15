"""Cloud Run Jobs entry point. Jobs use the same credentials and ledger as the API."""
import time
from . import composition


def run():
    composition.setup()
    composition.maintenance()
    # Finish the current book before yielding. Concurrent runs use DB leases.
    deadline = time.monotonic() + 40 * 60
    while time.monotonic() < deadline and composition.worker().run():
        composition.maintenance()


if __name__ == "__main__":
    run()
