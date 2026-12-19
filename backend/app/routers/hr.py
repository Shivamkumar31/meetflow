from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import require_role
from ..models import Candidate, InterviewRound, User
from .auth import _email
from .workflows import create_workflow, wf_out

router = APIRouter(prefix="/hr", tags=["hr"])
hr_user = require_role("hr", "admin")
STAGES = ["applied", "screening", "interviewing", "offer", "hired", "rejected"]


class CandidateIn(BaseModel):
    name: str = Field(min_length=1)
    email: str
    role_applied: str = ""
    notes: str = ""


def c_out(c: Candidate, rounds=None):
    d = {"id": c.id, "name": c.name, "email": c.email, "role_applied": c.role_applied, "stage": c.stage, "notes": c.notes}
    if rounds is not None:
        d["rounds"] = [{"id": r.id, "round_no": r.round_no, "name": r.name, "status": r.status, "interviewer_ids": r.interviewer_ids,
                        "duration_minutes": r.duration_minutes, "slot": r.slot, "workflow_id": r.workflow_id} for r in rounds]
    return d


def _cand(db, u, cid) -> Candidate:
    c = db.scalars(select(Candidate).where(Candidate.id == cid, Candidate.org_id == u.org_id)).first()
    if not c: raise HTTPException(404, "Candidate not found")
    return c


@router.get("/candidates")
def list_c(u: User = Depends(hr_user), db: Session = Depends(get_db)):
    return [c_out(c) for c in db.scalars(select(Candidate).where(Candidate.org_id == u.org_id).order_by(Candidate.created_at.desc())).all()]


@router.post("/candidates")
def add_c(body: CandidateIn, u: User = Depends(hr_user), db: Session = Depends(get_db)):
    c = Candidate(org_id=u.org_id, name=body.name, email=_email(body.email), role_applied=body.role_applied, notes=body.notes)
    db.add(c); db.commit()
    return c_out(c)


@router.get("/candidates/{cid}")
def get_c(cid: str, u: User = Depends(hr_user), db: Session = Depends(get_db)):
    c = _cand(db, u, cid)
    rounds = db.scalars(select(InterviewRound).where(InterviewRound.candidate_id == c.id, InterviewRound.org_id == u.org_id).order_by(InterviewRound.round_no)).all()
    return c_out(c, rounds)


@router.patch("/candidates/{cid}")
def patch_c(cid: str, body: dict, u: User = Depends(hr_user), db: Session = Depends(get_db)):
    c = _cand(db, u, cid)
    if "stage" in body:
        if body["stage"] not in STAGES: raise HTTPException(422, f"stage must be one of {STAGES}")
        c.stage = body["stage"]
    if "notes" in body: c.notes = str(body["notes"])
    db.commit()
    return c_out(c)


class RoundIn(BaseModel):
    name: str = "Technical interview"
    interviewer_ids: list[str] = Field(min_length=1)
    duration_minutes: int = Field(default=45, ge=15, le=240)


@router.post("/candidates/{cid}/schedule")
def schedule_round(cid: str, body: RoundIn, u: User = Depends(hr_user), db: Session = Depends(get_db)):
    c = _cand(db, u, cid)
    interviewers = db.scalars(select(User).where(User.org_id == u.org_id, User.id.in_(body.interviewer_ids))).all()
    if len(interviewers) != len(set(body.interviewer_ids)): raise HTTPException(422, "Unknown interviewer(s) for this organization")
    n = len(db.scalars(select(InterviewRound).where(InterviewRound.candidate_id == c.id)).all()) + 1
    r = InterviewRound(org_id=u.org_id, candidate_id=c.id, round_no=n, name=body.name, interviewer_ids=body.interviewer_ids, duration_minutes=body.duration_minutes)
    db.add(r); db.flush()
    ext = {"requester_email": c.email, "requester_name": c.name.split(" ")[0], "topic": f"{body.name} — {c.role_applied or 'interview'}",
           "event_title": f"{body.name}: {c.name}", "duration_minutes": body.duration_minutes, "participants": [i.email for i in interviewers],
           "timezone": u.timezone, "proposed_times": [], "is_interview": True, "candidate_name": c.name, "role": c.role_applied}
    w = create_workflow(db, u, "hr_interview", f"{body.name}: {c.name}", {"intent": "schedule", "round_id": r.id, "extraction": ext,
                        "email": {"subject": f"Interview — {c.role_applied or 'opportunity'}", "sender": f"{c.name} <{c.email}>", "body": "", "thread_id": None}})
    r.workflow_id = w.id
    if c.stage in ("applied", "screening"): c.stage = "interviewing"
    db.commit()
    return {"round_id": r.id, "workflow": wf_out(w)}
