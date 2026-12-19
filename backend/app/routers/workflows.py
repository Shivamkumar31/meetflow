import re
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..agents import nodes
from ..db import get_db
from ..deps import current_user
from ..jobs import enqueue
from ..models import Approval, Document, EmailMessage, MockMail, User, Workflow, WorkflowEvent, now
from ..services import llm
from ..services.providers import ProviderError, get_provider, sender_email
from ..services.slots import generate_slots, iso, label, merge_busy
from ..agents.runtime import utcnow

router = APIRouter(tags=["workflows"])
ACTIVE = ("running", "awaiting_approval", "awaiting_reply")


def wf_out(w: Workflow, events=None):
    d = {"id": w.id, "kind": w.kind, "title": w.title, "status": w.status, "summary": w.summary, "error": w.error,
         "email_id": w.email_id, "created_at": w.created_at.isoformat(), "updated_at": w.updated_at.isoformat()}
    if events is not None:
        d["events"] = [{"node": e.node, "message": e.message, "data": e.data, "at": e.created_at.isoformat()} for e in events]
    return d


def _wf(db, u, wf_id) -> Workflow:
    w = db.scalars(select(Workflow).where(Workflow.id == wf_id, Workflow.org_id == u.org_id, Workflow.user_id == u.id)).first()
    if not w: raise HTTPException(404, "Workflow not found")
    return w


def create_workflow(db, u, kind, title, input_, email_id=None) -> Workflow:
    w = Workflow(org_id=u.org_id, user_id=u.id, kind=kind, title=title[:300], input=input_, email_id=email_id, status="running")
    db.add(w); db.commit()
    enqueue("app.jobs.run_workflow_job", w.id, None)
    db.refresh(w)
    return w


# ------------------------------------------------------------------ inbox
def email_out(m: EmailMessage):
    return {"id": m.id, "thread_id": m.thread_id, "sender": m.sender, "subject": m.subject, "body": m.body, "received_at": m.received_at,
            "classification": m.classification, "is_demo": m.is_demo, "processed": m.processed}


def sync_inbox(db: Session, u: User) -> dict:
    try:
        prov = get_provider(u.id)
        remote = prov.list_inbox()
    except ProviderError as e:
        raise HTTPException(400, str(e))
    new, resumed = 0, 0
    for r in remote:
        if sender_email(r["sender"]) == u.email.lower():
            continue
        if db.scalars(select(EmailMessage).where(EmailMessage.user_id == u.id, EmailMessage.external_id == r["external_id"])).first():
            continue
        m = EmailMessage(org_id=u.org_id, user_id=u.id, **r)
        a = nodes.llm_analyze(r, u.timezone, u.email) or nodes.heuristic_analyze(r, u.timezone, u.email)
        m.classification = {"intent": a["intent"], "is_interview": a["is_interview"], "duration_minutes": a["duration_minutes"],
                            "proposed_times": a["proposed_times"], "engine": "llm" if llm.available() else "rules"}
        db.add(m); new += 1
        # event-driven resume: a reply in a thread we are waiting on wakes the paused workflow
        w = db.scalars(select(Workflow).where(Workflow.user_id == u.id, Workflow.status == "awaiting_reply",
                                              Workflow.mail_thread_id == r["thread_id"])).first() if r["thread_id"] else None
        if w:
            m.processed = True
            db.commit()
            w.status = "running"; db.commit()
            enqueue("app.jobs.run_workflow_job", w.id, {"text": r["body"], "from": r["sender"]})
            resumed += 1
    db.commit()
    return {"new": new, "resumed_workflows": resumed, "mode": prov.mode}


@router.get("/inbox")
def inbox(u: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(EmailMessage).where(EmailMessage.org_id == u.org_id, EmailMessage.user_id == u.id)
                      .order_by(EmailMessage.received_at.desc()).limit(100)).all()
    active = {w.email_id: w for w in db.scalars(select(Workflow).where(Workflow.user_id == u.id, Workflow.email_id.is_not(None))).all()}
    return [{**email_out(m), "workflow": ({"id": active[m.id].id, "status": active[m.id].status} if m.id in active else None)} for m in rows]


@router.post("/inbox/sync")
def inbox_sync(u: User = Depends(current_user), db: Session = Depends(get_db)):
    return sync_inbox(db, u)


@router.post("/inbox/{email_id}/start-workflow")
def start_from_email(email_id: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    m = db.scalars(select(EmailMessage).where(EmailMessage.id == email_id, EmailMessage.org_id == u.org_id, EmailMessage.user_id == u.id)).first()
    if not m: raise HTTPException(404, "Email not found")
    existing = db.scalars(select(Workflow).where(Workflow.email_id == m.id, Workflow.status.in_(ACTIVE))).first()
    if existing:
        return wf_out(existing)  # duplicate-operation guard
    m.processed = True
    w = create_workflow(db, u, "email", m.subject or "(no subject)", {"email": {
        "sender": m.sender, "recipients": m.recipients, "subject": m.subject, "body": m.body, "thread_id": m.thread_id}}, m.id)
    return wf_out(w)


# ------------------------------------------------------------------ workflows
@router.get("/workflows")
def list_workflows(u: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Workflow).where(Workflow.org_id == u.org_id, Workflow.user_id == u.id).order_by(Workflow.created_at.desc()).limit(100)).all()
    return [wf_out(w) for w in rows]


@router.get("/workflows/{wf_id}")
def get_workflow(wf_id: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    w = _wf(db, u, wf_id)
    ev = db.scalars(select(WorkflowEvent).where(WorkflowEvent.workflow_id == w.id, WorkflowEvent.org_id == u.org_id).order_by(WorkflowEvent.id)).all()
    return wf_out(w, ev)


class ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=5000)


@router.post("/workflows/{wf_id}/reply")
def reply(wf_id: str, body: ReplyIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    w = _wf(db, u, wf_id)
    if w.status != "awaiting_reply": raise HTTPException(409, f"Workflow is {w.status}, not awaiting a reply")
    w.status = "running"; db.commit()
    enqueue("app.jobs.run_workflow_job", w.id, {"text": body.text, "from": w.summary.get("requester")})
    db.refresh(w)
    return wf_out(w)


@router.post("/workflows/{wf_id}/simulate-reply")
def simulate_reply(wf_id: str, body: ReplyIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    """MOCK MODE ONLY: drops an inbound email into the mock mailbox, then runs a normal inbox sync (the real event path)."""
    w = _wf(db, u, wf_id)
    if get_provider(u.id).mode != "mock": raise HTTPException(400, "Only available with the mock provider")
    if w.status != "awaiting_reply": raise HTTPException(409, f"Workflow is {w.status}, not awaiting a reply")
    db.add(MockMail(org_id=u.org_id, user_id=u.id, direction="inbound", thread_id=w.mail_thread_id, sender=w.summary.get("requester") or "guest@example.com",
                    recipients=u.email, subject="Re: scheduling", body=body.text, received_at=iso(utcnow()), is_demo=True))
    db.commit()
    r = sync_inbox(db, u)
    db.refresh(w)
    return {**r, "workflow": wf_out(w)}


class PrepIn(BaseModel):
    candidate_name: str = ""
    role: str = ""
    query: str = ""


@router.post("/workflows/prep")
def prep(body: PrepIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    ext = {"candidate_name": body.candidate_name, "role": body.role, "query": body.query, "topic": body.role, "participants": [], "is_interview": True}
    w = create_workflow(db, u, "prep", f"Briefing: {body.candidate_name or body.role or body.query}",
                        {"intent": "prep", "email": {"subject": body.role, "sender": "", "body": ""}, "extraction": ext})
    return wf_out(w)


class CancelIn(BaseModel):
    event_id: str | None = None
    attendee_email: str
    title: str = ""
    reason: str = ""


@router.post("/workflows/cancel-meeting")
def cancel_meeting(body: CancelIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    ext = {"event_id": body.event_id, "event_title": body.title, "reason": body.reason, "requester_email": body.attendee_email,
           "requester_name": body.attendee_email.split("@")[0], "topic": body.title, "participants": []}
    w = create_workflow(db, u, "cancel", f"Cancel: {body.title or body.attendee_email}",
                        {"intent": "cancel", "email": {"subject": body.title, "sender": body.attendee_email, "body": ""}, "extraction": ext})
    return wf_out(w)


class FollowUpIn(BaseModel):
    title: str
    transcript: str = Field(min_length=20)
    recipient_email: str


def summarize(title: str, transcript: str) -> dict:
    raw = llm.chat_json("Summarise a meeting transcript. JSON {summary: str, decisions: [str], action_items: [str]} using only the transcript.",
                        transcript[:12000]) if llm.available() else None
    if raw and isinstance(raw.get("summary"), str):
        return {"summary": raw["summary"], "decisions": [str(x) for x in raw.get("decisions", [])], "action_items": [str(x) for x in raw.get("action_items", [])]}
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n", transcript) if s.strip()]
    return {"summary": " ".join(sents[:3]),
            "decisions": [s for s in sents if re.search(r"\b(decided|agreed|approved)\b", s, re.I)][:6],
            "action_items": [s for s in sents if re.search(r"\b(will|to-?do|action|by (mon|tue|wed|thu|fri|next|end))\b", s, re.I)][:8]}


@router.post("/workflows/follow-up")
def follow_up(body: FollowUpIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    s = summarize(body.title, body.transcript)
    lines = [f"Hi,\n\nThank you for your time today. Here is a summary of {body.title}:\n", s["summary"]]
    if s["decisions"]: lines += ["\nDecisions:"] + [f"- {x}" for x in s["decisions"]]
    if s["action_items"]: lines += ["\nAction items:"] + [f"- {x}" for x in s["action_items"]]
    lines.append(f"\nBest regards,\n{u.name.split(' ')[0]}")
    ext = {"requester_email": body.recipient_email, "requester_name": "there", "subject": f"Follow-up: {body.title}",
           "body": "\n".join(lines), "topic": body.title, "participants": []}
    w = create_workflow(db, u, "followup", f"Follow-up: {body.title}", {"intent": "followup", "email": {"subject": body.title, "sender": "", "body": ""}, "extraction": ext})
    return {"workflow": wf_out(w), "summary": s}


# ------------------------------------------------------------------ approvals
@router.get("/approvals")
def approvals(status: str | None = None, u: User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(Approval).where(Approval.org_id == u.org_id, Approval.user_id == u.id)
    if status: q = q.where(Approval.status == status)
    return [{"id": a.id, "workflow_id": a.workflow_id, "status": a.status, "payload": a.payload, "created_at": a.created_at.isoformat()}
            for a in db.scalars(q.order_by(Approval.created_at.desc()).limit(100)).all()]


class DecisionIn(BaseModel):
    approved: bool
    subject: str | None = None
    body: str | None = None


@router.post("/approvals/{ap_id}/decide")
def decide(ap_id: str, body: DecisionIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    a = db.scalars(select(Approval).where(Approval.id == ap_id, Approval.org_id == u.org_id, Approval.user_id == u.id)).first()
    if not a: raise HTTPException(404, "Approval not found")
    if a.status != "pending": raise HTTPException(409, f"Already {a.status}")  # prevents double execution
    a.status, a.decided_at = ("approved" if body.approved else "rejected"), now()
    w = db.get(Workflow, a.workflow_id); w.status = "running"; db.commit()
    edits = {k: v for k, v in {"subject": body.subject, "body": body.body}.items() if v}
    enqueue("app.jobs.run_workflow_job", w.id, {"approved": body.approved, "edits": edits})
    db.refresh(w)
    return wf_out(w)


# ------------------------------------------------------------------ calendar / scheduler / dashboard
@router.get("/meetings/upcoming")
def upcoming(u: User = Depends(current_user)):
    try:
        prov = get_provider(u.id)
        return {"mode": prov.mode, "events": prov.list_events(utcnow(), utcnow() + timedelta(days=30))}
    except ProviderError as e:
        raise HTTPException(400, str(e))


class SlotsIn(BaseModel):
    duration_minutes: int = Field(default=30, ge=10, le=480)
    participants: list[str] = []
    days: int = Field(default=10, ge=1, le=30)
    limit: int = Field(default=6, ge=1, le=12)


@router.post("/scheduler/slots")
def slots(body: SlotsIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    emails = {e.lower() for e in body.participants}
    people = [u] + [x for x in db.scalars(select(User).where(User.org_id == u.org_id, User.id != u.id)).all() if x.email.lower() in emails]
    busy, checked, errors = [], [], []
    for p in people:
        try:
            busy += get_provider(p.id).freebusy(utcnow(), utcnow() + timedelta(days=body.days + 2)); checked.append(p.email)
        except ProviderError as e:
            errors.append(f"{p.email}: {e}")
    sl = generate_slots(merge_busy(busy), u.timezone, body.duration_minutes, utcnow() + timedelta(hours=12), days=body.days, limit=body.limit)
    return {"slots": [{**s, "label": label(s["start"], u.timezone)} for s in sl], "checked": checked,
            "unchecked": [e for e in emails if e not in {p.email.lower() for p in people}] + errors, "timezone": u.timezone}


@router.get("/dashboard")
def dashboard(u: User = Depends(current_user), db: Session = Depends(get_db)):
    wf = dict(db.execute(select(Workflow.status, func.count()).where(Workflow.org_id == u.org_id, Workflow.user_id == u.id).group_by(Workflow.status)).all())
    pending = db.scalar(select(func.count()).select_from(Approval).where(Approval.org_id == u.org_id, Approval.user_id == u.id, Approval.status == "pending"))
    unread = db.scalar(select(func.count()).select_from(EmailMessage).where(EmailMessage.org_id == u.org_id, EmailMessage.user_id == u.id, EmailMessage.processed == False))  # noqa: E712
    docs = db.scalar(select(func.count()).select_from(Document).where(Document.org_id == u.org_id))
    try:
        prov = get_provider(u.id); up = len(prov.list_events(utcnow(), utcnow() + timedelta(days=7))); mode = prov.mode
    except ProviderError:
        up, mode = 0, "disconnected"
    return {"workflows": wf, "pending_approvals": pending, "unprocessed_emails": unread, "documents": docs, "meetings_next_7_days": up,
            "provider_mode": mode, "llm": "groq" if llm.available() else "rules-fallback"}
