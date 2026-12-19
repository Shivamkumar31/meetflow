import os
import tempfile
import uuid

_tmp = tempfile.mkdtemp()
os.environ.update(DATABASE_URL=f"sqlite:///{_tmp}/test.db", INLINE_JOBS="true", MOCK_MODE="true", QDRANT_URL=":memory:",
                  GROQ_API_KEY="", JWT_SECRET="test-secret", RETRY_BASE_DELAY="0.01", REDIS_URL="")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


def signup(client, tz="Asia/Kolkata", org=None, role_user=False):
    email = f"u{uuid.uuid4().hex[:8]}@example.com"
    r = client.post("/api/auth/register", json={"org_name": org or f"Org {uuid.uuid4().hex[:4]}", "name": "Shivam Kumar", "email": email,
                                                 "password": "supersecret1", "timezone": tz})
    assert r.status_code == 200, r.text
    d = r.json()
    return {"Authorization": f"Bearer {d['token']}"}, d["user"]


@pytest.fixture()
def acct(client):
    return signup(client)
