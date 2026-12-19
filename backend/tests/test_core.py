from datetime import datetime, timedelta, timezone

from app.services import rag
from app.services.slots import generate_slots, in_working_hours, is_free, merge_busy
from tests.conftest import signup


def test_slots_respect_busy_and_hours():
    start = datetime(2027, 1, 4, 0, 0, tzinfo=timezone.utc)  # Monday
    busy = [(datetime(2027, 1, 4, 3, 30, tzinfo=timezone.utc), datetime(2027, 1, 4, 5, 30, tzinfo=timezone.utc))]  # 09:00-11:00 IST
    slots = generate_slots(busy, "Asia/Kolkata", 60, start, days=2, limit=4)
    assert slots
    for s in slots:
        a, b = datetime.fromisoformat(s["start"]), datetime.fromisoformat(s["end"])
        assert is_free(busy, a, b) and in_working_hours(a, b, "Asia/Kolkata")
    assert merge_busy([(start, start + timedelta(hours=1)), (start + timedelta(minutes=30), start + timedelta(hours=2))]) == [(start, start + timedelta(hours=2))]


def test_auth_and_roles(client):
    h, u = signup(client)
    assert client.get("/api/auth/me", headers=h).json()["role"] == "admin"
    assert client.get("/api/auth/me").status_code == 401
    r = client.post("/api/auth/org/users", headers=h, json={"name": "Hana HR", "email": "hana@x.example", "password": "password123", "role": "hr"})
    assert r.status_code == 200
    login = client.post("/api/auth/login", json={"email": "hana@x.example", "password": "password123"}).json()
    hh = {"Authorization": f"Bearer {login['token']}"}
    assert client.post("/api/auth/org/users", headers=hh, json={"name": "x", "email": "y@x.example", "password": "password123"}).status_code == 403
    assert client.post("/api/auth/login", json={"email": "hana@x.example", "password": "wrong"}).status_code == 401


def test_rag_permissions_and_tenant_isolation(client):
    h, admin = signup(client, org="Acme")
    client.post("/api/auth/org/users", headers=h, json={"name": "Mia Member", "email": "mia@acme.example", "password": "password123", "role": "member"})
    mh = {"Authorization": "Bearer " + client.post("/api/auth/login", json={"email": "mia@acme.example", "password": "password123"}).json()["token"]}
    up = lambda hd, name, text, t, v: client.post("/api/documents", headers=hd, files={"file": (name, text.encode())}, data={"doc_type": t, "visibility": v})
    assert up(h, "policy.txt", "Interview policy: every interview needs two interviewers and a scorecard.", "policy", "org").json()["status"] == "ready"
    assert up(h, "hr.txt", "Confidential salary band for backend engineers is secret-band-42.", "guideline", "hr").status_code == 200
    assert up(mh, "mine.txt", "My resume: Python FastAPI LangGraph expert.", "resume", "private").status_code == 200
    assert up(mh, "bad.txt", "x y z", "policy", "org").status_code == 403  # member cannot publish org docs
    s = lambda hd, q: client.post("/api/documents/search", headers=hd, json={"query": q}).json()
    assert any("scorecard" in x["text"] for x in s(mh, "interview scorecard"))               # org doc visible to member
    assert not any("secret-band-42" in x["text"] for x in s(mh, "salary band backend"))      # hr-only hidden from member
    assert any("secret-band-42" in x["text"] for x in s(h, "salary band backend"))           # visible to admin
    assert not any("LangGraph expert" in x["text"] for x in s(h, "Python FastAPI LangGraph"))  # private to owner
    assert s(mh, "Python FastAPI LangGraph")[0]["source"]["filename"] == "mine.txt"
    h2, _ = signup(client, org="Other Co")                                                   # another tenant sees nothing
    assert s(h2, "interview scorecard") == [] and client.get("/api/documents", headers=h2).json() == []
