"""Only a verified identity may reach this account provisioning use case."""
from .ledger import Ledger


def provision(ledger: Ledger, owner: str, email: str, *, demo: bool, invited: bool = False):
    store = ledger.store
    user = store.reader(owner)
    if user is None:
        user, created = store.create_reader(owner, email)
        if created and invited:
            ledger.invite(user)
        elif created and demo:
            ledger.ensure_account(user)
        store.commit()
    elif user.email != email:
        user = store.lock(owner)
        user.email = email
        store.commit()
    return user
