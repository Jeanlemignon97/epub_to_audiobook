"""Protect the API boundary shared by web, Dart and background jobs."""
import ast
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.core.errors import Failure
from app.core.library import Library
from app.core.receipts import TTL, claim

APP = Path(__file__).resolve().parents[1] / "app"


def test_core_does_not_depend_on_frameworks_or_adapters():
    for package in ("core", "narration"):
        for path in (APP / package).rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.ImportFrom):
                    if node.level == 1:
                        continue
                    if node.level:
                        assert (package == "core" and node.level == 2 and
                                node.module in {"narration.domain", "narration.application",
                                                "narration.progress"}), path
                        continue
                    names = [node.module]
                elif isinstance(node, ast.Import):
                    names = [item.name for item in node.names]
                else:
                    continue
                for name in names:
                    root = name.split(".")[0]
                    assert root in sys.stdlib_module_names, (path, name)
                    assert root not in {"os", "subprocess", "sqlite3", "socket", "http"}, (path, name)


def test_http_handlers_have_no_sql_or_speech_dependency():
    for name in ("auth", "books", "billing", "main"):
        tree = ast.parse((APP / (name + ".py")).read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                imports = [node.module] if node.module else [item.name for item in node.names]
            elif isinstance(node, ast.Import):
                imports = [item.name for item in node.names]
            else:
                continue
            for module in imports:
                module = module.removeprefix("app.")
                assert module.split(".")[0] not in {"db", "sqlalchemy", "media", "storage", "google", "httpx"}
                assert module != "adapters.sql"


def test_job_process_does_not_load_the_web_server(tmp_path):
    subprocess.run([sys.executable, "-c",
                    "import sys, app.jobs; assert 'fastapi' not in sys.modules"],
                   check=True, cwd=APP.parent,
                   env={"MODE": "local", "DATA_DIR": str(tmp_path)})


def test_receipt_key_and_expiry_without_database():
    store = Mock()
    user = SimpleNamespace(id="u")
    key = uuid4()
    store.receipt.return_value = None
    row, replay = claim(store, 10, user, key, "preview/1", {"chapter": 3, "voice": "g"})
    assert not replay
    store.create_receipt.assert_called_once_with("u", str(key))
    store.receipt.return_value = row
    with pytest.raises(Failure) as err:
        claim(store, 11, user, key, "preview/1", {"voice": "g", "chapter": 3})
    assert err.value.kind == "conflict" and err.value.retry_after == 2
    row.result = "audio.mp3"
    assert claim(store, 12, user, key, "preview/1", {"voice": "g", "chapter": 3}) == (row, True)
    with pytest.raises(Failure, match="autre demande"):
        claim(store, 14, user, key, "preview/2", {"voice": "g", "chapter": 3})
    refreshed, replay = claim(store, 10 + TTL, user, key, "preview/2", {"chapter": 2})
    assert not replay and refreshed.result is None


def test_preview_replay_never_synthesizes_again():
    store, objects, speech = Mock(), Mock(), Mock()
    library = Library(store, objects, speech, Mock(), lambda: 10, Mock())
    user = store.lock.return_value = SimpleNamespace(id="u", expires_at=50, previews=[])
    store.find.return_value = SimpleNamespace(user_id="u", id="b", chapters=[{}])
    store.receipt.return_value = None
    speech.voices.return_value = [{"id": "test"}]
    objects.texts.return_value = ["a" * 510]
    key = uuid4()
    speech.synthesize.return_value = objects.read.return_value = b"audio"
    assert library.preview(user, "b", key, "test", 0) == b"audio"
    store.receipt.return_value = store.create_receipt.return_value
    assert library.preview(user, "b", key, "test", 0) == b"audio"
    speech.synthesize.assert_called_once_with("a" * 430, "test")
    store.generation.assert_called_once_with("u", 430, False)
    objects.read.assert_called_once_with("u/b/" + store.receipt.return_value.result)
