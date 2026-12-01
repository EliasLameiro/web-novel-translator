import os
import tempfile

_data_dir = tempfile.mkdtemp(prefix="novelas-tests-")
os.environ["DATA_DIR"] = _data_dir
os.environ["DISABLE_WORKERS"] = "true"
os.environ["ALLOW_PRIVATE_SOURCES"] = "true"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import models  # noqa: E402,F401
from app.db import Base, engine  # noqa: E402
from app.jobs import queue  # noqa: E402
from app.jobs.worker import run_job  # noqa: E402
from app.main import app  # noqa: E402
from app.translation import pipeline  # noqa: E402
from app.translation.engines.base import TranslationEngine  # noqa: E402


class FakeEngine(TranslationEngine):
    """Motor falso: traduce añadiendo `ES:` y registra lo que recibe."""

    def __init__(self) -> None:
        super().__init__(name="falso", model="falso-1")
        self.calls: list[list[int]] = []
        self.contexts = []
        self.fail_with: Exception | None = None
        self.on_call = None
        self.terms: list[dict[str, str]] = []

    def complete_json(self, system, user, schema):
        raise NotImplementedError

    def health(self):
        return {"ok": True, "detail": "falso"}

    def translate(self, items, context):
        self.calls.append([item.id for item in items])
        self.contexts.append(context)
        if self.on_call:
            self.on_call(len(self.calls))
        if self.fail_with:
            raise self.fail_with
        return {item.id: f"ES: {item.text}" for item in items}

    def extract_terms(self, text, existing, source_lang, target_lang):
        return self.terms


@pytest.fixture()
def fake_engine(monkeypatch):
    engine_instance = FakeEngine()
    monkeypatch.setattr(pipeline, "build_engine", lambda profile: engine_instance)
    return engine_instance


@pytest.fixture()
def client():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def run_queue():
    """Procesa la cola de un carril hasta dejarla vacía."""

    def _run(lane: str = "llm", limit: int = 50) -> int:
        processed = 0
        while processed < limit:
            job_id = queue.claim_next(lane)
            if job_id is None:
                break
            run_job(job_id)
            processed += 1
        return processed

    return _run
