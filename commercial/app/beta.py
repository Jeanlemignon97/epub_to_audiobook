"""Entry point for the private pilot on Cloud Run. No local or Stripe fallback."""
import json
import os
import re
from uuid import UUID

FIELDS = {"SUPABASE_URL", "SUPABASE_ANON_KEY", "SESSION_SECRET", "WORKER_KEY",
          "LISEO_PG_HOST", "LISEO_PG_PROJECT", "LISEO_PG_PASSWORD", "BETA_USER_IDS",
          "R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY"}


def enabled():
    return os.getenv("MODE") == "cloud" and os.getenv("LISEO_INVITE_ONLY") == "1"


def owner():
    # The pilot secret contains the sole founder UUID. Membership lives in SQL.
    return os.environ["BETA_USER_IDS"]


def validate():
    if not enabled() or os.getenv("LISEO_POSTGRES") != "1" or any(
        os.getenv(k) for k in ("ADMIN_USER_IDS", "STRIPE_SECRET_KEY", "AZURE_SPEECH_KEY",
                                "DATABASE_URL", "MAIL_API_KEY")
    ):
        raise RuntimeError("Profil bêta privée invalide")
    owners = os.getenv("BETA_USER_IDS", "").split(",")
    if len(owners) != 1 or any(not v or str(UUID(v)) != v for v in owners):
        raise RuntimeError("Comptes invités invalides")
    if not re.fullmatch(r"projects/[a-z][a-z0-9-]+/locations/europe-west9/jobs/liseo-beta-queue",
                        os.getenv("LISEO_QUEUE", "")):
        raise RuntimeError("File bêta invalide")


def configure():
    settings = json.loads(os.environ.pop("LISEO_BETA_CONFIG"))
    if set(settings) != FIELDS or not all(isinstance(v, str) and v for v in settings.values()):
        raise RuntimeError("Secret du pilote incomplet")
    os.environ.update(settings, LISEO_INVITE_ONLY="1", LISEO_POSTGRES="1", LISEO_R2="1",
                      LISEO_SUPABASE_AUTH="1", R2_BUCKET="liseo-pilot-eu")
    validate()


if __name__ == "__main__":
    import sys
    configure()
    if sys.argv[1:] == ["api"]:
        import uvicorn
        uvicorn.run("app.main:app", host="0.0.0.0", port=int(os.getenv("PORT", "8080")),
                    access_log=False)
    elif sys.argv[1:] == ["job"]:
        from .jobs import run
        run()
    elif sys.argv[1:] == ["check"]:
        from . import composition, storage
        from .adapters.google_speech import check_voice
        composition.setup()
        from .adapters.pilot import PilotStore
        with composition.stores() as store:
            pilot = PilotStore(store.session)
            if owner() not in {r["id"] for r in pilot.directory()} or not pilot.reader(owner()):
                raise RuntimeError("Compte propriétaire non initialisé")
            pilot.occupied(composition.now())
        check_voice()
        storage._client().head_bucket(Bucket=os.environ["R2_BUCKET"])
        print("PostgreSQL, R2 et voix Google vérifiés.")
    else:
        raise SystemExit("api | job | check")
