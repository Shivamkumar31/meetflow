from app.db import SessionLocal
from app.models import MockEvent, MockMail
from tests.conftest import signup


def setup_inbox(client):
    h, u = signup(client)
    assert client.post("/api/integrations/demo-seed", headers=h).json()["seeded"]
    assert client.post("/api/inbox/sync", headers=h).json()["new"] == 4
    mails = {m["subject"].replace("[DEMO] ", ""): m for m in client.get("/api/inbox", headers=h).json()}
    return h, u, mails


def pending(client, h):
    return client.get("/api/approvals?status=pending", headers=h).json()


def events(u):
    with SessionLocal() as db:
        return db.query(MockEvent).filter(MockEvent.user_id == u["id"]).all()


def sent(u):
    with SessionLocal() as db:
        return db.query(MockMail).filter(MockMail.user_id == u["id"], MockMail.direction == "sent").all()


def test_classification(client):
    h, u, mails = setup_inbox(client)
    assert mails["Interview scheduling — Backend Engineer"]["classification"]["intent"] == "schedule"
    assert len(mails["Interview scheduling — Backend Engineer"]["classification"]["proposed_times"]) == 2
    assert mails["Need to cancel our catch-up"]["classification"]["intent"] == "cancel"
    assert mails["Your weekly newsletter"]["classification"]["intent"] == "other"


def test_accept_free_time_skips_conflict_and_requires_approval(client):
    h, u, mails = setup_inbox(client)
    n_events = len(events(u))
    wf = client.post(f"/api/inbox/{mails['Interview scheduling — Backend Engineer']['id']}/start-workflow", headers=h).json()
    # same email again -> same workflow (duplicate guard)
    assert client.post(f"/api/inbox/{mails['Interview scheduling — Backend Engineer']['id']}/start-workflow", headers=h).json()["id"] == wf["id"]
    d = client.get(f"/api/workflows/{wf['id']}", headers=h).json()
    assert d["status"] == "awaiting_approval"
    assert len(events(u)) == n_events and not sent(u)  # nothing executed before approval
    ap = pending(client, h)[0]
    ops = {o["type"]: o for o in ap["payload"]["operations"]}
    assert d["summary"]["chosen_slot"]["start"] == ops["create_event"]["start"]
    r = client.post(f"/api/approvals/{ap['id']}/decide", headers=h, json={"approved": True, "subject": "Re: Interview — confirmed"}).json()
    assert r["status"] == "completed"
    assert len(events(u)) == n_events + 1 and len(sent(u)) == 1 and sent(u)[0].subject == "Re: Interview — confirmed"
    assert client.post(f"/api/approvals/{ap['id']}/decide", headers=h, json={"approved": True}).status_code == 409
    assert "briefing" in r["summary"] and r["summary"]["briefing"]["suggested_questions"]
    nodes = [e["node"] for e in client.get(f"/api/workflows/{wf['id']}", headers=h).json()["events"]]
    for n in ("email_intelligence", "supervisor", "rag_research", "scheduling", "negotiation", "communication", "approval", "action", "verification"):
        assert n in nodes


def test_rejection_executes_nothing(client):
    h, u, mails = setup_inbox(client)
    wf = client.post(f"/api/inbox/{mails['Quick sync next week?']['id']}/start-workflow", headers=h).json()
    ap = pending(client, h)[0]
    assert ap["payload"]["phase"] == "propose"
    r = client.post(f"/api/approvals/{ap['id']}/decide", headers=h, json={"approved": False}).json()
    assert r["status"] == "rejected" and not sent(u)


def test_negotiation_wait_resume_and_counter(client):
    h, u, mails = setup_inbox(client)
    wf = client.post(f"/api/inbox/{mails['Quick sync next week?']['id']}/start-workflow", headers=h).json()
    ap = pending(client, h)[0]
    r = client.post(f"/api/approvals/{ap['id']}/decide", headers=h, json={"approved": True}).json()
    assert r["status"] == "awaiting_reply" and len(sent(u)) == 1
    offered = r["summary"]["candidate_slots"]
    # decline -> new round with different slots, needs approval again
    sim = client.post(f"/api/workflows/{wf['id']}/simulate-reply", headers=h, json={"text": "Sorry, none of those work for me."}).json()
    assert sim["resumed_workflows"] == 1 and sim["workflow"]["status"] == "awaiting_approval"
    ap2 = [a for a in pending(client, h) if a["workflow_id"] == wf["id"]][0]
    # approving sends counter-proposal, then accept option 2 of the new set
    r2 = client.post(f"/api/approvals/{ap2['id']}/decide", headers=h, json={"approved": True}).json()
    assert r2["status"] == "awaiting_reply" and r2["summary"]["rounds"] == 1
    new = r2["summary"]["candidate_slots"]
    assert not ({s["start"] for s in offered} & {s["start"] for s in new})
    sim = client.post(f"/api/workflows/{wf['id']}/simulate-reply", headers=h, json={"text": "The second option works great!"}).json()
    ap3 = [a for a in pending(client, h) if a["workflow_id"] == wf["id"]][0]
    ops = {o["type"]: o for o in ap3["payload"]["operations"]}
    assert ops["create_event"]["start"] == new[1]["start"]
    done = client.post(f"/api/approvals/{ap3['id']}/decide", headers=h, json={"approved": True}).json()
    assert done["status"] == "completed" and len(events(u)) >= 4


def test_cancel_removes_event(client):
    h, u, mails = setup_inbox(client)
    before = len(events(u))
    client.post(f"/api/inbox/{mails['Need to cancel our catch-up']['id']}/start-workflow", headers=h)
    ap = pending(client, h)[0]
    assert [o["type"] for o in ap["payload"]["operations"]] == ["delete_event", "send_email"]
    assert client.post(f"/api/approvals/{ap['id']}/decide", headers=h, json={"approved": True}).json()["status"] == "completed"
    assert len(events(u)) == before - 1


def test_double_booking_prevented(client):
    h, u, mails = setup_inbox(client)
    client.post(f"/api/inbox/{mails['Interview scheduling — Backend Engineer']['id']}/start-workflow", headers=h)
    ap = pending(client, h)[0]
    op = [o for o in ap["payload"]["operations"] if o["type"] == "create_event"][0]
    with SessionLocal() as db:  # someone books the slot between proposal and approval
        db.add(MockEvent(org_id=u["org_id"], user_id=u["id"], title="Surprise meeting", start=op["start"], end=op["end"], attendees=[]))
        db.commit()
    n = len(events(u))
    r = client.post(f"/api/approvals/{ap['id']}/decide", headers=h, json={"approved": True}).json()
    assert len(events(u)) == n and not any(s.subject.startswith("Re: [DEMO] Interview") and "Confirmed" in s.body for s in sent(u))
    assert r["status"] == "awaiting_approval"  # re-planned: new counter-proposal awaiting approval
    assert r["summary"]["phase"] == "propose"


def test_tenant_isolation_workflows(client):
    h, u, mails = setup_inbox(client)
    wf = client.post(f"/api/inbox/{mails['Quick sync next week?']['id']}/start-workflow", headers=h).json()
    h2, _ = signup(client)
    assert client.get(f"/api/workflows/{wf['id']}", headers=h2).status_code == 404
    assert client.get("/api/workflows", headers=h2).json() == [] and pending(client, h2) == []
    assert client.post(f"/api/inbox/{mails['Quick sync next week?']['id']}/start-workflow", headers=h2).status_code == 404


def test_hr_multi_interviewer_flow(client):
    h, hr = signup(client)
    for n, e in (("Ivan Interviewer", "ivan@hrco.example"), ("Ines Interviewer", "ines@hrco.example")):
        client.post("/api/auth/org/users", headers=h, json={"name": n, "email": e, "password": "password123", "role": "member", "timezone": "Asia/Kolkata"})
    users = {x["email"]: x["id"] for x in client.get("/api/auth/org/users", headers=h).json()}
    client.post("/api/documents", headers=h, data={"doc_type": "resume", "visibility": "hr"}, files={"file": ("cv.txt", b"Candidate Carla: Python FastAPI Docker Qdrant LangGraph projects.")})
    client.post("/api/documents", headers=h, data={"doc_type": "job_description", "visibility": "hr"}, files={"file": ("jd.txt", b"Backend Engineer requirements: Python FastAPI Kubernetes Docker Postgres.")})
    c = client.post("/api/hr/candidates", headers=h, json={"name": "Carla Gomez", "email": "carla@cand.example", "role_applied": "Backend Engineer"}).json()
    r = client.post(f"/api/hr/candidates/{c['id']}/schedule", headers=h, json={"name": "Technical interview", "interviewer_ids": [users["ivan@hrco.example"], users["ines@hrco.example"]]}).json()
    assert r["workflow"]["status"] == "awaiting_approval"
    ap = pending(client, h)[0]
    assert "carla@cand.example" == ap["payload"]["operations"][0]["to"]
    client.post(f"/api/approvals/{ap['id']}/decide", headers=h, json={"approved": True})
    client.post(f"/api/workflows/{r['workflow']['id']}/reply", headers=h, json={"text": "Option 1 please"})
    ap2 = pending(client, h)[0]
    ce = [o for o in ap2["payload"]["operations"] if o["type"] == "create_event"][0]
    assert set(ce["attendees"]) == {"carla@cand.example", "ivan@hrco.example", "ines@hrco.example"}
    done = client.post(f"/api/approvals/{ap2['id']}/decide", headers=h, json={"approved": True}).json()
    assert done["status"] == "completed"
    rounds = client.get(f"/api/hr/candidates/{c['id']}", headers=h).json()["rounds"]
    assert rounds[0]["status"] == "scheduled" and rounds[0]["slot"]
    assert "matched_skills" in done["summary"]["briefing"] and "python" in done["summary"]["briefing"]["matched_skills"]
