import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .db import Base, engine
from .routers import auth, documents, hr, integrations, workflows
from .services import llm

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.database_url.startswith("sqlite"):  # dev convenience; Postgres uses Alembic migrations
        Base.metadata.create_all(engine)
    yield


app = FastAPI(title="MeetFlow AI", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",")], allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])
for r in (auth.router, integrations.router, documents.router, workflows.router, hr.router):
    app.include_router(r, prefix="/api")


@app.get("/api/health")
def health():
    return {"status": "ok", "mock_mode": settings.mock_mode, "llm": "groq" if llm.available() else "rules-fallback",
            "embedding": settings.embedding_backend, "jobs": "inline" if settings.inline_jobs else "redis-rq",
            "vector_db": "memory" if settings.qdrant_url == ":memory:" else "qdrant"}
