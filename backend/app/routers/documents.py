import base64

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import current_user
from ..jobs import enqueue
from ..models import Document, User
from ..services import rag

router = APIRouter(prefix="/documents", tags=["rag"])
TYPES = {"resume", "job_description", "policy", "guideline", "profile", "other"}


def out(d: Document):
    return {"id": d.id, "filename": d.filename, "doc_type": d.doc_type, "visibility": d.visibility, "status": d.status,
            "n_chunks": d.n_chunks, "error": d.error, "owner_id": d.owner_id, "created_at": d.created_at.isoformat()}


def _visible(u: User):
    conds = [Document.owner_id == u.id, Document.visibility == "org"]
    if u.role in ("hr", "admin"): conds.append(Document.visibility == "hr")
    return (Document.org_id == u.org_id) & or_(*conds)


@router.post("")
async def upload(file: UploadFile = File(...), doc_type: str = Form("other"), visibility: str = Form("private"),
                 u: User = Depends(current_user), db: Session = Depends(get_db)):
    if doc_type not in TYPES or visibility not in ("private", "hr", "org"):
        raise HTTPException(422, "Invalid doc_type or visibility")
    if visibility in ("hr", "org") and u.role not in ("hr", "admin"):
        raise HTTPException(403, "Only HR/admin can upload org-wide or HR-only documents")
    data = await file.read()
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"File larger than {settings.max_upload_mb} MB")
    d = Document(org_id=u.org_id, owner_id=u.id, filename=file.filename or "upload", doc_type=doc_type, visibility=visibility)
    db.add(d); db.commit()
    enqueue("app.jobs.ingest_document_job", d.id, d.filename, base64.b64encode(data).decode())
    db.refresh(d)
    return out(d)


@router.get("")
def list_docs(u: User = Depends(current_user), db: Session = Depends(get_db)):
    return [out(d) for d in db.scalars(select(Document).where(_visible(u)).order_by(Document.created_at.desc())).all()]


@router.delete("/{doc_id}")
def delete(doc_id: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    d = db.scalars(select(Document).where(Document.id == doc_id, _visible(u))).first()
    if not d: raise HTTPException(404, "Not found")
    if d.owner_id != u.id and u.role != "admin": raise HTTPException(403, "Only the owner or an admin can delete")
    rag.delete_document(u.org_id, d.id)
    db.delete(d); db.commit()
    return {"ok": True}


class SearchIn(BaseModel):
    query: str
    k: int = 5
    doc_types: list[str] | None = None


@router.post("/search")
def search(body: SearchIn, u: User = Depends(current_user)):
    return rag.search(u.org_id, u.id, u.role, body.query, k=min(body.k, 10), doc_types=body.doc_types)
