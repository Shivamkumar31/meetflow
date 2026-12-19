from datetime import datetime, timezone

from ..db import SessionLocal
from ..models import User, WorkflowEvent


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def load_user(user_id: str) -> User:
    with SessionLocal() as db:
        return db.get(User, user_id)


def log(state, node: str, message: str, data: dict | None = None):
    with SessionLocal() as db:
        db.add(WorkflowEvent(org_id=state["org_id"], workflow_id=state["workflow_id"], node=node, message=message, data=data or {}))
        db.commit()
