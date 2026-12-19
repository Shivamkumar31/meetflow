"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api } from "@/lib/api";
import { Badge, Btn, Card, Empty, Err, Input, Page, Select, useLoad } from "@/components/ui";

const STAGES = ["applied", "screening", "interviewing", "offer", "hired", "rejected"];

export default function HR() {
  const router = useRouter();
  const { data: me } = useLoad(() => api("/auth/me"));
  const isHR = me && ["hr", "admin"].includes(me.role);
  const { data: cands, error, reload } = useLoad(() => (isHR ? api("/hr/candidates") : Promise.resolve([])), [isHR]);
  const { data: users } = useLoad(() => api("/auth/org/users"));
  const [sel, setSel] = useState<string | null>(null);
  const { data: cand, reload: reloadCand } = useLoad(() => (sel ? api(`/hr/candidates/${sel}`) : Promise.resolve(null)), [sel]);
  const [nc, setNc] = useState({ name: "", email: "", role_applied: "" });
  const [round, setRound] = useState({ name: "Technical interview", duration_minutes: 45, interviewer_ids: [] as string[] });
  const [err, setErr] = useState("");
  const wrap = async (fn: () => Promise<any>) => { setErr(""); try { await fn(); } catch (e: any) { setErr(e.message); } };
  if (me && !isHR) return <Page title="HR & Candidates"><Card><Empty>This workspace is for HR and admin roles.</Empty></Card></Page>;
  return (
    <Page title="HR & Candidate Workspace" sub="Multi-round, multi-interviewer scheduling with live calendars">
      <Err msg={error || err} />
      <div className="grid gap-5 md:grid-cols-2">
        <div className="space-y-5">
          <Card title="Add candidate">
            <div className="space-y-2"><Input placeholder="Name" value={nc.name} onChange={(e) => setNc({ ...nc, name: e.target.value })} /><Input placeholder="Email" value={nc.email} onChange={(e) => setNc({ ...nc, email: e.target.value })} /><Input placeholder="Role applied for" value={nc.role_applied} onChange={(e) => setNc({ ...nc, role_applied: e.target.value })} />
              <Btn disabled={!nc.name || !nc.email} onClick={() => wrap(async () => { await api("/hr/candidates", { body: nc }); setNc({ name: "", email: "", role_applied: "" }); reload(); })}>Add</Btn></div>
          </Card>
          <Card title="Candidates">
            {!cands?.length ? <Empty>No candidates yet.</Empty> : <ul className="divide-y text-sm">{cands.map((c: any) => (
              <li key={c.id}><button onClick={() => setSel(c.id)} className={`flex w-full items-center justify-between py-2 text-left ${sel === c.id ? "font-medium text-brand-700" : ""}`}><span>{c.name} <span className="text-xs text-slate-400">{c.role_applied}</span></span><Badge kind="scheduling">{c.stage}</Badge></button></li>))}</ul>}
          </Card>
        </div>
        {cand && (
          <div className="space-y-5">
            <Card title={cand.name} action={<Select value={cand.stage} onChange={(e) => wrap(async () => { await api(`/hr/candidates/${cand.id}`, { method: "PATCH", body: { stage: e.target.value } }); reloadCand(); reload(); })}>{STAGES.map((s) => <option key={s}>{s}</option>)}</Select>}>
              <p className="text-sm text-slate-500">{cand.email} · {cand.role_applied}</p>
              <div className="mt-3 space-y-2">{cand.rounds.length === 0 && <p className="text-sm text-slate-400">No interview rounds yet.</p>}
                {cand.rounds.map((r: any) => (<div key={r.id} className="flex items-center justify-between rounded bg-slate-50 px-3 py-2 text-sm"><span>Round {r.round_no}: {r.name}</span><span className="flex items-center gap-2"><Badge>{r.status}</Badge>{r.workflow_id && <button className="text-xs text-brand-600" onClick={() => router.push(`/workflows/${r.workflow_id}`)}>open</button>}</span></div>))}</div>
              <div className="mt-3"><Btn kind="ghost" onClick={() => wrap(async () => { const w = await api("/workflows/prep", { body: { candidate_name: cand.name, role: cand.role_applied } }); router.push(`/workflows/${w.id}`); })}>Prepare interview briefing (RAG)</Btn></div>
            </Card>
            <Card title="Schedule next round">
              <div className="space-y-2">
                <Input value={round.name} onChange={(e) => setRound({ ...round, name: e.target.value })} />
                <Input type="number" value={round.duration_minutes} onChange={(e) => setRound({ ...round, duration_minutes: +e.target.value })} />
                <div className="text-xs font-medium text-slate-500">Interviewers</div>
                {users?.map((u: any) => (<label key={u.id} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={round.interviewer_ids.includes(u.id)} onChange={(e) => setRound({ ...round, interviewer_ids: e.target.checked ? [...round.interviewer_ids, u.id] : round.interviewer_ids.filter((x) => x !== u.id) })} />{u.name} <span className="text-xs text-slate-400">{u.email}</span></label>))}
                <Btn disabled={!round.interviewer_ids.length} onClick={() => wrap(async () => { const r = await api(`/hr/candidates/${cand.id}/schedule`, { body: round }); router.push(`/workflows/${r.workflow.id}`); })}>Start scheduling agent</Btn>
              </div>
            </Card>
          </div>)}
      </div>
    </Page>
  );
}
