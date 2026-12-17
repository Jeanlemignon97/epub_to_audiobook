"""Private book objects. Callers must authorize each opaque key."""
import json
import os
import re
import shutil
import tempfile
from functools import lru_cache
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from .core.errors import Failure

PILOT_BUCKET = "liseo-pilot-eu"


def _cloud():
    mode = os.getenv("MODE", "local")
    if mode not in ("local", "cloud"):
        raise RuntimeError("MODE invalide")
    if mode == "cloud":
        return True
    flag = os.getenv("LISEO_R2", "0")
    if flag not in {"0", "1"}:
        raise RuntimeError("LISEO_R2 doit valoir 0 ou 1")
    if flag == "1":
        if os.getenv("LISEO_SUPABASE_AUTH") != "1" or os.getenv("R2_BUCKET") != PILOT_BUCKET:
            raise RuntimeError("L’essai R2 exige Supabase et le compartiment privé dédié")
        return True
    return False


def validate_config():
    if _cloud():
        required = ("R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY")
        if not all(os.getenv(k, "").strip() for k in required) or not re.fullmatch(
            r"[a-f0-9]{32}", os.getenv("R2_ACCOUNT_ID", "")
        ) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", os.getenv("R2_BUCKET", "")):
            raise RuntimeError("Configuration R2 EU incomplète")


@lru_cache(maxsize=1)
def _client():
    validate_config()
    account = os.environ["R2_ACCOUNT_ID"]
    return boto3.client(
        "s3", region_name="auto",
        endpoint_url=f"https://{account}.eu.r2.cloudflarestorage.com",
        aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
        config=Config(signature_version="s3v4", request_checksum_calculation="when_required",
                      s3={"addressing_style": "path"}, connect_timeout=5, read_timeout=30,
                      retries={"mode": "standard", "total_max_attempts": 3}),
    )


def _check(key):
    parts = key.split("/")
    if len(parts) < 2 or not all(
        re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,199}", part)
        for part in parts
    ):
        raise ValueError("Clé de stockage invalide")


def _path(key):
    path = Path(os.getenv("DATA_DIR") or Path(__file__).resolve().parents[1] / "data")
    for segment in ["objects", *key.split("/")]:
        path /= segment
        if path.is_symlink():
            raise ValueError("Lien de stockage invalide")
    return path


def put(key: str, data: bytes, content_type: str):
    _check(key)
    if _cloud():
        _client().put_object(Bucket=os.environ["R2_BUCKET"], Key=key, Body=data,
                             ContentType=content_type, CacheControl="private, no-store")
        return
    path = _path(key)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(data)
            tmp.close()
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def read(key: str, *, byte_range: tuple[int, int] | None = None) -> bytes:
    """Inclusive byte offsets. Never download a complete chapter for a seek."""
    _check(key)
    if byte_range is not None:
        first, last = byte_range
        if not 0 <= first <= last:
            raise ValueError("Plage invalide")
    if _cloud():
        options = {"Range": f"bytes={first}-{last}"} if byte_range is not None else {}
        try:
            body = _client().get_object(Bucket=os.environ["R2_BUCKET"], Key=key, **options)["Body"]
            try:
                data = body.read()
            finally:
                body.close()
        except (BotoCoreError, ClientError, OSError):
            raise Failure("unavailable", "Fichier privé indisponible. Réessayez plus tard.") from None
    else:
        with _path(key).open("rb") as stream:
            if byte_range is None:
                return stream.read()
            stream.seek(first)
            data = stream.read(last - first + 1)
    if byte_range is not None and len(data) != last - first + 1:
        raise Failure("unavailable", "Lecture audio incomplète.")
    return data


def delete(key: str):
    _check(key)
    if _cloud():
        _client().delete_object(Bucket=os.environ["R2_BUCKET"], Key=key)
    else:
        _path(key).unlink(missing_ok=True)


def delete_prefix(prefix: str):
    prefix = prefix.removesuffix("/")
    _check(prefix)
    if not _cloud():
        path = _path(prefix)
        if path.exists():
            shutil.rmtree(path)
        return
    client, bucket = _client(), os.environ["R2_BUCKET"]
    # Re-list from the start after each batch, keeping memory bounded.
    previous = None
    while True:
        page = client.list_objects_v2(Bucket=bucket, Prefix=prefix + "/", MaxKeys=1000)
        objects = [{"Key": obj["Key"]} for obj in page.get("Contents", [])]
        if not objects:
            return
        if previous == objects[0]["Key"] or any(
                not item["Key"].startswith(prefix + "/") for item in objects):
            raise RuntimeError("Suppression R2 interrompue")
        previous = objects[0]["Key"]
        reply = client.delete_objects(Bucket=bucket, Delete={"Objects": objects})
        if reply.get("Errors"):
            raise RuntimeError("Suppression R2 incomplète")


def write_texts(path, texts):
    raw = json.dumps(texts, ensure_ascii=False).encode()
    put(path + "texts.json", raw, "application/json")
    return len(raw)


def texts(path):
    return json.loads(read(path + "texts.json"))
