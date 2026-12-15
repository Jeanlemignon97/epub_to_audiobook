import logging
from datetime import UTC, datetime

from .errors import DeliveryFailed
from .ledger import DAY, Ledger
from .ports import Factory

logger = logging.getLogger(__name__)

MAIL = {
    "payment": "Paiement de test confirmé",
    "failed": "Échec de paiement. Vérifiez votre moyen de paiement dans le portail.",
    "ready": "Votre livre audio est prêt",
    "incident": "Conversion interrompue. Consultez votre bibliothèque.",
    "reminder": "Votre bibliothèque sera bientôt supprimée",
    "last": "Dernier rappel avant suppression de votre bibliothèque",
}


def deliver(user, message, ts, send):
    subject = MAIL[message.kind]
    text = subject
    if message.kind in ("reminder", "last"):
        cutoff = int(message.key) + 120 * DAY
        if (user.expires_at != int(message.key) or ts >= cutoff or
                (message.kind == "reminder" and ts >= cutoff - 7 * DAY)):
            return
        deadline = datetime.fromtimestamp(cutoff, UTC).strftime("%d/%m/%Y à %H:%M UTC")
        text += f". Réactivez votre abonnement avant le {deadline} pour conserver vos livres."
    send(user, message, subject, text)


def maintain(factory: Factory, clock, send):
    ts = clock()
    with factory() as store:
        store.prune(ts)
        expired = store.inactive(ts - 90 * DAY)
        store.commit()
    for owner in expired:
        with factory() as store:
            user = store.lock(owner)
            ledger = Ledger(store, clock)
            days = (ts - user.expires_at) // DAY
            if days >= 120:
                ledger.purge_if_due(user, ts)
            elif days >= 90:
                ledger.notify(user, "last" if days >= 113 else "reminder", user.expires_at)
            store.commit()
    for _ in range(50):
        with factory() as store:
            message = store.message(ts)
            if not message:
                break
            try:
                deliver(store.reader(message.user_id), message, ts, send)
                message.due = None
            except DeliveryFailed:
                message.attempts += 1
                message.due = ts + min(DAY, 60 * 2 ** min(11, message.attempts))
                logger.warning("Échec du courriel transactionnel, nouvel essai prévu.")
            store.commit()
