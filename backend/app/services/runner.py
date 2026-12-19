"""Runs / resumes LangGraph workflows and mirrors their state into Postgres for the UI."""
import logging

from langgraph.types import Command
from sqlalchemy import select

from ..db import SessionLocal
from ..models import Approval, InterviewRound, Workflow, WorkflowEvent, now
from ..agents.graph import get_graph

log = logging.getLogger("meetflow.runner")
STATUS_FROM_STATE = {"completed", "rejected", "failed", "needs_human", "no_action", "awaiting_reply"}


def _cfg(wf: Workflow):
    return {"configurable": {"thread_id": wf.id}, "recursion_limit": 60}


def run_workflow(workflow_id: str, resume: dict | None = None):
    graph = get_graph()
    with SessionLocal() as db:
        wf = db.get(Workflow, workflow_id)
        cfg = _cfg(wf)
        try:
            if resume is None:
                graph.invoke({**wf.input, "workflow_id": wf.id, "org_id": wf.org_id, "user_id": wf.user_id}, cfg)
            else:
                graph.invoke(Command(resume=resume), cfg)
            wf.error = ""
        except Exception as e:  # noqa: BLE001
            log.exception("workflow %s crashed", workflow_id)
            wf.error = f"{type(e).__name__}: {e}"[:500]
            db.add(WorkflowEvent(org_id=wf.org_id, workflow_id=wf.id, node="system", message=f"Workflow error: {wf.error}"))
            wf.status = "failed"
            db.commit()
            return
        sync_workflow(db, wf)


def _interrupts(snapshot):
    return [i.value for t in snapshot.tasks for i in t.interrupts]


def sync_workflow(db, wf: Workflow):
    snap = get_graph().get_state(_cfg(wf))
    v = snap.values or {}
    ints = _interrupts(snap)
    ext = v.get("extraction", {})
    wf.summary = {"intent": v.get("intent"), "phase": v.get("phase"), "requester": ext.get("requester_email"), "topic": ext.get("topic"),
                  "chosen_slot": v.get("chosen_slot"), "candidate_slots": v.get("candidate_slots"), "draft": v.get("draft"),
                  "sources": [h["source"] for h in v.get("context", [])], "briefing": v.get("briefing"),
                  "verdict": v.get("verdict"), "rounds": v.get("rounds", 0), "timezone": ext.get("timezone"),
                  "unchecked_participants": ext.get("_unchecked", []), "results": v.get("results", [])}
    pending = [i for i in ints if i.get("type") == "approval"]
    waiting = [i for i in ints if i.get("type") == "await_reply"]
    if pending:
        wf.status = "awaiting_approval"
        ap = db.scalars(select(Approval).where(Approval.workflow_id == wf.id, Approval.status == "pending")).first()
        if not ap:
            ap = Approval(org_id=wf.org_id, user_id=wf.user_id, workflow_id=wf.id)
            db.add(ap)
        ap.payload = {**pending[0], "timezone": ext.get("timezone"), "title": wf.title}
    elif waiting:
        wf.status = "awaiting_reply"
        sends = [r for r in v.get("last_results", []) if r.get("op") == "send_email" and r.get("ok")]
        if sends and sends[-1]["result"].get("thread_id"):
            wf.mail_thread_id = sends[-1]["result"]["thread_id"]
    else:
        st = v.get("status", "completed")
        wf.status = st if st in STATUS_FROM_STATE else "completed"
        if wf.status == "awaiting_reply":
            wf.status = "completed"
    if wf.email_id and not wf.mail_thread_id:
        wf.mail_thread_id = v.get("email", {}).get("thread_id", "") or ""
    # HR multi-round bookkeeping
    rid = wf.input.get("round_id")
    if rid:
        r = db.get(InterviewRound, rid)
        if r:
            created = [x for x in v.get("results", []) if x.get("op") == "create_event" and x.get("ok")]
            if created and wf.status == "completed":
                r.status, r.slot = "scheduled", v.get("chosen_slot")
            elif wf.status in ("failed", "rejected", "needs_human"):
                r.status = "needs_attention"
            else:
                r.status = "scheduling"
    wf.updated_at = now()
    db.commit()
