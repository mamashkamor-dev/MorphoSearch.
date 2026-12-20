import json
import os
import tempfile
from pathlib import Path

import pytest

TEST_DB = os.environ.get("MS_TEST_DATABASE_URL", "postgresql+psycopg://morpho:morpho@db:5432/morphosearch_test")
if not TEST_DB.rsplit("/", 1)[-1].endswith("_test"):
    raise RuntimeError("Тесты запускаются только на базе, имя которой оканчивается на _test")

DATA_DIR = Path(os.environ.get("MS_TEST_DATA_DIR", Path(__file__).resolve().parents[2] / "data"))
os.environ["MS_DATABASE_URL"] = TEST_DB
os.environ["MS_STORAGE_DIR"] = tempfile.mkdtemp(prefix="ms-storage-")
os.environ["MS_RESULTS_DIR"] = tempfile.mkdtemp(prefix="ms-results-")
os.environ["MS_DATA_DIR"] = str(DATA_DIR)
os.environ["MS_SEED_DEMO_ON_START"] = "false"

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

from app.models import Base  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _ensure_database() -> None:
    from sqlalchemy.engine import make_url

    url = make_url(TEST_DB)
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.execute(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": url.database}).scalar()
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()


@pytest.fixture(scope="session", autouse=True)
def migrated_database():
    _ensure_database()
    engine = create_engine(TEST_DB)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    engine.dispose()
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.attributes["database_url"] = TEST_DB
    config.attributes["configure_logging"] = False
    command.upgrade(config, "head")
    yield


@pytest.fixture(autouse=True)
def clean_tables(migrated_database):
    from app.db.session import engine
    from app.services.morphology import get_morphology

    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    get_morphology().set_overrides({})
    yield


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


def upload_json(client, records: list[dict], name: str = "batch.json"):
    payload = json.dumps({"documents": records}, ensure_ascii=False).encode("utf-8")
    response = client.post("/api/documents/import", files=[("files", (name, payload, "application/json"))])
    assert response.status_code == 200, response.text
    return response.json()["results"][0]


def search(client, query: str, **params):
    response = client.post("/api/search", json={"query": query, "record_history": False, **params})
    assert response.status_code == 200, response.text
    return response.json()


def wait_job(client, job_id: str, timeout: float = 600):
    import time

    deadline = time.time() + timeout
    while time.time() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] != "running":
            return job
        time.sleep(0.2)
    raise TimeoutError(job_id)
