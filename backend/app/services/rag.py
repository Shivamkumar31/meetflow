"""RAG: parse -> clean -> chunk -> embed -> Qdrant (permission-aware) -> retrieve -> rerank, with source refs."""
import hashlib
import io
import re
import uuid

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, FieldCondition, Filter, FilterSelector, MatchValue, PointStruct, VectorParams

from ..config import settings

COLLECTION = "meetflow_chunks"
_client: QdrantClient | None = None
_embedder = None
TOKEN = re.compile(r"[a-z0-9][a-z0-9+#.\-]*")


class HashEmbedder:
    """Offline feature-hashing embedder (deterministic, no model download). Lexical, not semantic — use fastembed for real semantics."""
    def __init__(self, dim): self.dim = dim

    def embed(self, texts):
        out = []
        for t in texts:
            toks = TOKEN.findall(t.lower())
            feats = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]
            v = [0.0] * self.dim
            for f in feats:
                h = int(hashlib.md5(f.encode()).hexdigest(), 16)
                v[h % self.dim] += 1.0 if (h >> 64) & 1 else -1.0
            norm = sum(x * x for x in v) ** 0.5 or 1.0
            out.append([x / norm for x in v])
        return out


class FastEmbedder:
    def __init__(self):
        from fastembed import TextEmbedding
        self.m = TextEmbedding("BAAI/bge-small-en-v1.5")
        self.dim = 384

    def embed(self, texts): return [list(map(float, v)) for v in self.m.embed(texts)]


def embedder():
    global _embedder
    if _embedder is None:
        _embedder = FastEmbedder() if settings.embedding_backend == "fastembed" else HashEmbedder(settings.embedding_dim)
    return _embedder


def client() -> QdrantClient:
    global _client
    if _client is None:
        _client = QdrantClient(":memory:") if settings.qdrant_url == ":memory:" else QdrantClient(
            url=settings.qdrant_url, api_key=settings.qdrant_api_key or None)
        if not _client.collection_exists(COLLECTION):
            _client.create_collection(COLLECTION, vectors_config=VectorParams(size=embedder().dim, distance=Distance.COSINE))
            for f in ("org_id", "owner_id", "visibility", "doc_id"):
                try: _client.create_payload_index(COLLECTION, f, "keyword")
                except Exception: pass  # local mode has no indexes
    return _client


# ---------------- parsing / chunking
def parse_file(filename: str, data: bytes) -> str:
    name = filename.lower()
    if name.endswith(".pdf"):
        from pypdf import PdfReader
        return "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(data)).pages)
    if name.endswith(".docx"):
        import docx
        d = docx.Document(io.BytesIO(data))
        parts = [p.text for p in d.paragraphs]
        for t in d.tables:
            for row in t.rows:
                parts.append(" | ".join(c.text for c in row.cells))
        return "\n".join(parts)
    if name.endswith((".txt", ".md", ".csv")):
        return data.decode("utf-8", "ignore")
    raise ValueError("Unsupported file type (use PDF, DOCX, TXT or MD)")


def clean(text: str) -> str:
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def chunk(text: str, size: int = 180, overlap: int = 35):
    words = text.split()
    if not words:
        return []
    step = size - overlap
    return [" ".join(words[i:i + size]) for i in range(0, max(len(words) - overlap, 1), step)]


# ---------------- index / search
def index_document(doc, text: str) -> int:
    chunks = chunk(clean(text))
    if not chunks:
        raise ValueError("No extractable text in document")
    vecs = embedder().embed(chunks)
    pts = [PointStruct(id=str(uuid.uuid4()), vector=v, payload={
        "org_id": doc.org_id, "owner_id": doc.owner_id, "doc_id": doc.id, "filename": doc.filename, "doc_type": doc.doc_type,
        "visibility": doc.visibility, "chunk": i, "text": c}) for i, (c, v) in enumerate(zip(chunks, vecs))]
    client().upsert(COLLECTION, pts)
    return len(pts)


def delete_document(org_id: str, doc_id: str):
    client().delete(COLLECTION, FilterSelector(filter=Filter(must=[
        FieldCondition(key="org_id", match=MatchValue(value=org_id)), FieldCondition(key="doc_id", match=MatchValue(value=doc_id))])))


def search(org_id: str, user_id: str, role: str, query: str, k: int = 5, doc_types: list[str] | None = None):
    access = [FieldCondition(key="visibility", match=MatchValue(value="org")),
              FieldCondition(key="owner_id", match=MatchValue(value=user_id))]
    if role in ("hr", "admin"):
        access.append(FieldCondition(key="visibility", match=MatchValue(value="hr")))
    must = [FieldCondition(key="org_id", match=MatchValue(value=org_id)), Filter(should=access)]
    if doc_types:
        must.append(Filter(should=[FieldCondition(key="doc_type", match=MatchValue(value=t)) for t in doc_types]))
    qv = embedder().embed([query])[0]
    pts = client().query_points(COLLECTION, query=qv, query_filter=Filter(must=must), limit=k * 3, with_payload=True).points
    q_tokens = set(TOKEN.findall(query.lower()))
    hits = []
    for p in pts:
        pl = p.payload
        overlap = len(q_tokens & set(TOKEN.findall(pl["text"].lower()))) / (len(q_tokens) or 1)
        hits.append({"text": pl["text"], "score": round(0.7 * p.score + 0.3 * overlap, 4), "source": {
            "doc_id": pl["doc_id"], "filename": pl["filename"], "doc_type": pl["doc_type"], "chunk": pl["chunk"]}})
    return sorted(hits, key=lambda h: h["score"], reverse=True)[:k]
