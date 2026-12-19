"""Background jobs. INLINE_JOBS=true runs synchronously (dev/tests); otherwise enqueues to Redis for the RQ worker."""
from .config import settings


def enqueue(fn_name: str, *args):
    if settings.inline_jobs or not settings.redis_url:
        import importlib
        mod, fn = fn_name.rsplit(".", 1)
        return getattr(importlib.import_module(mod), fn)(*args)
    from redis import Redis
    from rq import Queue
    return Queue(connection=Redis.from_url(settings.redis_url)).enqueue(fn_name, *args, job_timeout=300)


def ingest_document_job(doc_id: str, filename: str, data_b64: str):
    import base64
    from .db import SessionLocal
    from .models import Document
    from .services import rag
    with SessionLocal() as db:
        doc = db.get(Document, doc_id)
        try:
            text = rag.parse_file(filename, base64.b64decode(data_b64))
            doc.n_chunks = rag.index_document(doc, text)
            doc.status = "ready"
        except Exception as e:  # noqa: BLE001
            doc.status, doc.error = "failed", str(e)[:300]
        db.commit()


def run_workflow_job(workflow_id: str, resume: dict | None = None):
    from .services.runner import run_workflow
    run_workflow(workflow_id, resume)
