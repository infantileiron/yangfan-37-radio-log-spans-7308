import os
import tempfile

_TMP = tempfile.mkdtemp(prefix="yangfan-test-")
os.environ["DATABASE_URL"] = f"sqlite+pysqlite:///{_TMP}/test.db?timeout=30"
os.environ["REDIS_URL"] = "redis://127.0.0.1:6390/0"
os.environ["JWT_SECRET"] = "test-secret-test-secret-test-secret"
os.environ["JWT_ISSUER"] = "yangfan-test"
os.environ["SEED_DEMO"] = "false"
os.environ["ARTIFACTS_DIR"] = _TMP

from uuid import uuid4

import pytest

PASSWORD = "Yangfan-test-2026"


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from src.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def accounts(client):
    from src.config.settings import Session
    from src.models.account import Account
    from src.utils.passwords import hash_password

    with Session.begin() as db:
        for role in ("analyst", "reviewer", "viewer"):
            db.add(Account(email=f"{role}@demo.local", role=role, password_hash=hash_password(PASSWORD)))
    return PASSWORD


def login(client, role):
    response = client.post("/api/auth/login", json={"email": f"{role}@demo.local", "password": PASSWORD})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['token']}"}


@pytest.fixture()
def analyst(client, accounts):
    return login(client, "analyst")


@pytest.fixture()
def viewer(client, accounts):
    return login(client, "viewer")


@pytest.fixture(autouse=True)
def clean_tables(client):
    yield
    from sqlalchemy import delete

    from src.config.settings import Session
    from src.models.audit import Event
    from src.models.comparison import Comparison
    from src.models.dataset import Dataset
    from src.models.measurement import Measurement
    from src.models.review import Review
    from src.models.run import Run

    with Session.begin() as db:
        for model in (Comparison, Measurement, Review, Run, Dataset, Event):
            db.execute(delete(model))


@pytest.fixture()
def make_run(client):
    def create(label, finished_at, estimates, status="succeeded"):
        from src.config.settings import Session
        from src.models.dataset import Dataset
        from src.models.run import Run

        rows = [
            {"sample_id": sid, "band": "31 米", "estimated": est, "floor": est, "missing": 0.0, "decision": "可成档"}
            for sid, est in estimates.items()
        ]
        with Session.begin() as db:
            dataset = Dataset(name=label, checksum=str(uuid4()), rows=[], author="test")
            db.add(dataset)
            db.flush()
            result = {"rows": rows, "summary": "", "metrics": [], "notes": []} if status == "succeeded" else None
            run = Run(
                dataset_id=dataset.id, label=label, parameter=20, actor="analyst@demo.local",
                status=status, result=result, started_at=finished_at, finished_at=finished_at,
            )
            db.add(run)
            db.flush()
            return run.id

    return create


@pytest.fixture()
def make_measurement(client):
    def create(sample_id, value, created_at, kind="initial"):
        from src.config.settings import Session
        from src.models.measurement import Measurement

        with Session.begin() as db:
            event = Measurement(
                sample_id=sample_id, value=value, kind=kind, note="",
                actor="analyst@demo.local", created_at=created_at,
            )
            db.add(event)
            db.flush()
            return event.id

    return create
