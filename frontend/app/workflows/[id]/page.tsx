"use client";
import { useParams } from "next/navigation";
import { useState } from "react";
import { api, fmt } from "@/lib/api";
import { Badge, Btn, Card, Err, Page, Textarea, useLoad } from "@/components/ui";
import { ApprovalCard, Trace } from "@/components/Workflow";

export default function WorkflowPage() {
  const { id } = useParams<{ id: string }>();
  const { data: w, error, reload } = useLoad(() => api(`/workflows/${id}`), [id], (d: any) => d.status === "running");
  const { data: aps, reload: reloadAps } = useLoad(() => api("/approvals?status=pending"), [id, w?.status]);
  const { data: health } = useLoad(() => api("/dashboard"));
  const [reply, setReply] = useState("");
  const [err, setErr] = useState("");
  const s = w?.summary || {};
  const tz = s.timezone;
  const send = async (path: string) => { setErr(""); try { await api(`/workflows/${id}/${path}`, { body: { text: reply } }); setReply(""); reload(); } catch (e: any) { setErr(e.message); } };
  const refresh = () => { reload(); reloadAps(); };
  const mine = (aps || []).filter((a: any) => a.workflow_id === id);
  const b = s.briefing;
  return (
    <Page title={w?.title || "Workflow"} sub={`Workflow ${id.slice(0, 8)} · ${w?.kind || ""}`} action={w && <Badge>{w.status}</Badge>}>
      <Err msg={error || err || w?.error} />
      {mine.map((a: any) => <ApprovalCard key={a.id} a={a} onDone={refresh} />)}
      {w?.status === "awaiting_reply" && (
        <Card title="Waiting for a reply">
          <p className="mb-2 text-sm text-slate-600">This workflow is paused (state saved). It resumes automatically when a reply arrives in the thread (Sync inbox), or you can paste the reply here.</p>
          <Textarea rows={3} value={reply} onChange={(e) => setReply(e.target.value)} placeholder='e.g. "Option 2 works for me" or "None of those work"' />
          <div className="mt-2 flex gap-2"><Btn disabled={!reply} onClick={() => send("reply")}>Submit reply to agent</Btn>
            {health?.provider_mode === "mock" && <Btn kind="ghost" disabled={!reply} onClick={() => send("simulate-reply")}>Simulate inbound email (demo)</Btn>}</div>
        </Card>)}
      <div className="grid gap-5 md:grid-cols-2">
        <Card title="Agent decisions">{w?.events?.length ? <Trace events={w.events} /> : <p className="text-sm text-slate-400">Starting…</p>}</Card>
        <div className="space-y-5">
          {s.chosen_slot && <Card title="Selected slot"><div className="text-sm">{fmt(s.chosen_slot.start, tz)} → {fmt(s.chosen_slot.end, tz)}</div></Card>}
          {s.candidate_slots?.length > 0 && <Card title="Available slots (live calendar)"><ul className="space-y-1 text-sm">{s.candidate_slots.map((x: any, i: number) => <li key={i}>{i + 1}. {fmt(x.start, tz)}</li>)}</ul>
            {s.unchecked_participants?.length > 0 && <p className="mt-2 text-xs text-amber-700">Calendars not checked: {s.unchecked_participants.join(", ")}</p>}</Card>}
          {s.sources?.length > 0 && <Card title="Retrieved sources (RAG)"><ul className="space-y-1 text-xs">{s.sources.map((x: any, i: number) => <li key={i}>📄 {x.filename} <span className="text-slate-400">· {x.doc_type} · chunk {x.chunk}</span></li>)}</ul></Card>}
          {s.results?.length > 0 && <Card title="Execution results"><ul className="space-y-1 text-sm">{s.results.map((r: any, i: number) => <li key={i}>{r.ok ? "✅" : "❌"} {r.op}{r.deduplicated ? " (duplicate skipped)" : ""}{r.error ? ` — ${r.error}` : ""} <span className="text-xs text-slate-400">{r.mode}</span></li>)}</ul></Card>}
        </div>
      </div>
      {b && (
        <Card title={`Interview briefing${b.candidate ? ` — ${b.candidate}` : ""}`}>
          {b.summary && <p className="mb-2 text-sm">{b.summary}</p>}
          <div className="grid gap-4 text-sm md:grid-cols-2">
            <div><div className="font-medium">Matched skills</div><p className="text-slate-600">{b.matched_skills?.join(", ") || "—"}</p><div className="mt-2 font-medium">Possible gaps</div><p className="text-slate-600">{b.possible_gaps?.join(", ") || "—"}</p></div>
            <div><div className="font-medium">Suggested questions</div><ul className="list-disc pl-5 text-slate-600">{b.suggested_questions?.map((q: string, i: number) => <li key={i}>{q}</li>)}</ul></div>
          </div>
          {b.note && <p className="mt-2 text-xs text-slate-400">{b.note}</p>}
          <div className="mt-3 text-xs text-slate-500">Sources: {[...(b.resume_excerpts || []), ...(b.role_excerpts || []), ...(b.policy_excerpts || [])].map((h: any) => h.source.filename).filter((v: string, i: number, a: string[]) => a.indexOf(v) === i).join(", ") || "none found — upload a resume/JD in Knowledge Base"}</div>
        </Card>)}
    </Page>
  );
}
