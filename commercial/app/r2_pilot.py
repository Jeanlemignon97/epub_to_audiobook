"""Check one private EU test bucket without touching the reader's library."""
import os
import re
import sys
import tempfile
from getpass import getpass
from pathlib import Path
from uuid import uuid4

import httpx
from botocore.exceptions import BotoCoreError, ClientError
from defusedxml import ElementTree as XML
from defusedxml.common import DefusedXmlException

from . import storage
from .core.errors import Failure

CONFIG = Path(__file__).resolve().parents[1] / ".env.r2"


def _anonymous_read_denied(response: httpx.Response) -> bool:
    if response.status_code in (401, 403):
        return True
    # R2's EU S3 endpoint also rejects an unsigned GET as a missing
    # Authorization argument. Other 400s cannot prove the object is private.
    if response.status_code != 400 or len(response.content) > 4096:
        return False
    try:
        error = XML.fromstring(response.content, forbid_dtd=True)
    except (XML.ParseError, DefusedXmlException, LookupError, ValueError):
        return False
    return (
        error.tag == "Error"
        and error.findtext("Code") == "InvalidArgument"
        and error.findtext("Message") == "Authorization"
    )


def verify():
    if os.getenv("MODE") != "local" or os.getenv("LISEO_R2") != "1":
        raise RuntimeError("Utilisez le lanceur de l’essai R2.")
    storage.validate_config()
    bucket = os.environ["R2_BUCKET"]
    key = f"checks/{uuid4()}/probe.bin"
    payload = os.urandom(64)
    client = storage._client()
    try:
        storage.put(key, payload, "application/octet-stream")
        if storage.read(key, byte_range=(7, 13)) != payload[7:14]:
            raise RuntimeError("La lecture partielle R2 est incorrecte.")
        if storage.read(key) != payload:
            raise RuntimeError("La lecture R2 est incorrecte.")
        # This checks the S3 endpoint only. Also check custom domains and r2.dev
        # in the dashboard before issuing bucket-scoped credentials.
        url = f"{client.meta.endpoint_url}/{bucket}/{key}"
        response = httpx.get(url, timeout=10, follow_redirects=False)
        if not _anonymous_read_denied(response):
            raise RuntimeError("Refus de lecture anonyme non confirmé sur le point d’accès S3.")
    finally:
        storage.delete(key)
    if client.list_objects_v2(Bucket=bucket, Prefix=key, MaxKeys=1).get("Contents"):
        raise RuntimeError("Suppression de l’objet de test non confirmée.")


def configure():
    if not sys.stdin.isatty():
        raise RuntimeError("Lancez la configuration dans un terminal interactif.")
    print(f"Accès limité à {storage.PILOT_BUCKET} en Union européenne. Saisie masquée.")
    values = {
        "R2_ACCOUNT_ID": getpass("Identifiant du compte Cloudflare : ").strip(),
        "R2_ACCESS_KEY_ID": getpass("Access Key ID : ").strip(),
        "R2_SECRET_ACCESS_KEY": getpass("Secret Access Key : ").strip(),
    }
    if not all(re.fullmatch(r"[a-zA-Z0-9_+/=-]{16,160}", value) for value in values.values()):
        raise RuntimeError("Identifiants R2 incomplets ou incorrects.")
    os.environ.update(values)
    storage._client.cache_clear()
    verify()
    # Replace the previous configuration only after a successful round trip.
    with tempfile.NamedTemporaryFile(mode="w", dir=CONFIG.parent, prefix=".env.r2.",
                                     delete=False) as tmp:
        try:
            tmp.writelines(f"{name}={value}\n" for name, value in values.items())
            tmp.close()
            os.replace(tmp.name, CONFIG)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["configure"]:
            configure()
        elif sys.argv[1:] == ["check"]:
            verify()
        else:
            raise SystemExit("Commande attendue : configure ou check")
    except (ClientError, BotoCoreError, httpx.HTTPError, OSError, Failure):
        sys.exit("R2 indisponible. Vérifiez le réseau, la juridiction UE et les droits de lecture et d’écriture sur le compartiment pilote.")
    except RuntimeError as error:
        sys.exit(str(error))
    print("R2 UE vérifié. Écriture, lecture partielle, refus S3 anonyme et suppression confirmés.")
