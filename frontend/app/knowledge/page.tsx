"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { Badge, Btn, Card, Empty, Err, Input, Page, Select, useLoad } from "@/components/ui";

export default function Knowledge() {
  const { data: me } = useLoad(() => api("/auth/me"));
  const { data: docs, error, reload } = useLoad(() => api("/documents"), [], (d: any[]) => d.some((x) => x.status === "processing"));
  const [file, setFile] = useState<File | null>(null);
  const [docType, setDocType] = useState("resume");
  const [vis, setVis] = useState("private");
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<any[] | null>(null);
  const [err, setErr] = useState("");
  const canShare = me && ["hr", "admin"].includes(me.role);
  const upload = async () => {
    if (!file) return; setErr("");
    const form = new FormData(); form.append("file", file); form.append("doc_type", docType); form.append("visibility", vis);
    try { await api("/documents", { form }); setFile(null); reload(); } catch (e: any) { setErr(e.message); }
  };
  return (
    <Page title="Knowledge Base" sub="Resumes, job descriptions, policies — permission-aware RAG with source references">
      <Err msg={error || err} />
      <Card title="Upload document (PDF, DOCX, TXT, MD)">
        <div className="flex flex-wrap items-center gap-2">
          <input type="file" accept=".pdf,.docx,.txt,.md" onChange={(e) => setFile(e.target.files?.[0] || null)} className="text-sm" />
          <Select value={docType} onChange={(e) => setDocType(e.target.value)}>{["resume", "job_description", "policy", "guideline", "profile", "other"].map((t) => <option key={t}>{t}</option>)}</Select>
          <Select value={vis} onChange={(e) => setVis(e.target.value)}>
            <option value="private">Only me</option>{canShare && <><option value="hr">HR & admins</option><option value="org">Whole organization</option></>}</Select>
          <Btn disabled={!file} onClick={upload}>Upload</Btn>
        </div>
      </Card>
      <Card title="Documents">
        {!docs?.length ? <Empty>No documents yet.</Empty> : (
          <ul className="divide-y text-sm">{docs.map((d: any) => (
            <li key={d.id} className="flex items-center justify-between py-2"><div>{d.filename} <span className="text-xs text-slate-400">· {d.doc_type} · {d.visibility} · {d.n_chunks} chunks</span>{d.error && <div className="text-xs text-red-600">{d.error}</div>}</div>
              <span className="flex items-center gap-2"><Badge>{d.status}</Badge><button className="text-xs text-red-600" onClick={async () => { await api(`/documents/${d.id}`, { method: "DELETE" }); reload(); }}>delete</button></span></li>))}</ul>)}
      </Card>
      <Card title="Test retrieval">
        <div className="flex gap-2"><Input placeholder="Ask something about your documents…" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && api("/documents/search", { body: { query: q } }).then(setHits).catch((x) => setErr(x.message))} />
          <Btn onClick={() => api("/documents/search", { body: { query: q } }).then(setHits).catch((x) => setErr(x.message))}>Search</Btn></div>
        {hits && (hits.length === 0 ? <Empty>No results visible to you.</Empty> : (
          <ul className="mt-3 space-y-3">{hits.map((h, i) => <li key={i} className="rounded bg-slate-50 p-3 text-sm"><div className="mb-1 text-xs text-slate-500">📄 {h.source.filename} · {h.source.doc_type} · chunk {h.source.chunk} · score {h.score}</div>{h.text.slice(0, 400)}…</li>)}</ul>))}
      </Card>
    </Page>
  );
}
