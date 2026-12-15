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


def _cloud():
    mode = os.getenv("MODE", "local")
    if mode not in ("local", "cloud"):
        raise RuntimeError("MODE invalide")
    return mode == "cloud"


def validate_config():
    if _cloud():
        required = ("R2_BUCKET", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY")
        if not all(os.getenv(k) for k in required) or not re.fullmatch(
            r"[a-f0-9]{32}", os.getenv("R2_ACCOUNT_ID", "")
        ):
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
        config=Config(signature_version="s3v4", request_checksum_calculation="when_required"),
    )


def _check(key, *, prefix=False):
    parts = key.split("/")
    if len(parts) < (1 if prefix else 2) or not all(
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


def read(key: str) -> bytes:
    _check(key)
    if _cloud():
        body = _client().get_object(Bucket=os.environ["R2_BUCKET"], Key=key)["Body"]
        try:
            return body.read()
        finally:
            body.close()
    return _path(key).read_bytes()


def delete(key: str):
    _check(key)
    if _cloud():
        _client().delete_object(Bucket=os.environ["R2_BUCKET"], Key=key)
    else:
        _path(key).unlink(missing_ok=True)


def delete_prefix(prefix: str):
    prefix = prefix.removesuffix("/")
    _check(prefix, prefix=True)
    if not _cloud():
        path = _path(prefix)
        if path.exists():
            shutil.rmtree(path)
        return
    client, bucket = _client(), os.environ["R2_BUCKET"]
    # Re-list from the start after each batch, keeping memory bounded.
    while True:
        page = client.list_objects_v2(Bucket=bucket, Prefix=prefix + "/", MaxKeys=1000)
        objects = [{"Key": obj["Key"]} for obj in page.get("Contents", [])]
        if not objects:
            return
        reply = client.delete_objects(Bucket=bucket, Delete={"Objects": objects})
        if reply.get("Errors"):
            raise RuntimeError("Suppression R2 incomplète")


def write_texts(path, texts):
    raw = json.dumps(texts, ensure_ascii=False).encode()
    put(path + "texts.json", raw, "application/json")
    return len(raw)


def texts(path):
    return json.loads(read(path + "texts.json"))
