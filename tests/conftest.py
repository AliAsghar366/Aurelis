import os
import tempfile
import pytest

_tmp = tempfile.mkdtemp()
os.environ["AURELIS_DB_URL"] = os.environ.get("AURELIS_TEST_DB_URL") or f"sqlite:///{_tmp}/test.db"
os.environ["AURELIS_TODAY"] = "2027-01-04"
os.environ.pop("AURELIS_AWS_ENABLED", None)

from fastapi.testclient import TestClient  # noqa: E402
from backend.app.main import app  # noqa: E402
from backend.app.seed import seed_database  # noqa: E402
from backend.app.db import SessionLocal  # noqa: E402
from backend.app import models as m  # noqa: E402

PERSONA = {"founder": 1, "ops": 2, "ai_lead": 3, "researcher": 4, "hr": 5, "finance": 6, "growth": 7, "cs": 8}


@pytest.fixture(autouse=True)
def fresh_db():
    seed_database(reset=True)
    yield


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def as_(client):
    def call(role, method, url, **kw):
        h = kw.pop("headers", {})
        h["X-Persona"] = str(PERSONA[role])
        return client.request(method, url, headers=h, **kw)
    return call


@pytest.fixture()
def db():
    s = SessionLocal()
    yield s
    s.close()
