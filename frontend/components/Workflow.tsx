"use client";
import { useState } from "react";
import { api, fmt } from "@/lib/api";
import { Badge, Btn, Err, Input, Textarea } from "./ui";

export function ApprovalCard({ a, onDone }: { a: any; onDone: (wfId: string) => void }) {
  const ops: any[] = a.payload.operations || [];
  const mail = ops.find((o) => o.type === "send_email");
  const [subject, setSubject] = useState(mail?.subject || "");
  const [body, setBody] = useState(mail?.body || "");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const tz = a.payload.timezone;
  const decide = async (approved: boolean) => {
    setBusy(true); setErr("");
    try {
      const edited = mail && (subject !== mail.subject || body !== mail.body);
      await api(`/approvals/${a.id}/decide`, { body: { approved, ...(approved && edited ? { subject, body } : {}) } });
      onDone(a.workflow_id);
    } catch (e: any) { setErr(e.message); setBusy(false); }
  };
  return (
    <div className="space-y-3 rounded-lg border border-amber-200 bg-amber-50/50 p-4">
      <div className="flex items-center gap-2"><Badge kind="pending">approval needed</Badge><span className="text-sm font-medium">{a.payload.title}</span></div>
      <p className="text-xs text-slate-500">Nothing is sent or booked until you approve.</p>
      {ops.map((o, i) => (
        <div key={i} className="rounded-md bg-white p-3 text-sm shadow-sm">
          {o.type === "create_event" && (<div><b>Create calendar event:</b> {o.title}<br />{fmt(o.start, tz)} → {fmt(o.end, tz)} <br /><span className="text-slate-500">Attendees: {o.attendees.join(", ") || "—"}</span></div>)}
          {o.type === "delete_event" && <div><b>Delete calendar event</b> <code className="text-xs">{o.event_id}</code></div>}
          {o.type === "send_email" && (
            <div className="space-y-2"><b>Send email to {o.to}</b> <span className="text-xs text-slate-400">(editable)</span>
              <Input value={subject} onChange={(e) => setSubject(e.target.value)} />
              <Textarea rows={9} value={body} onChange={(e) => setBody(e.target.value)} /></div>)}
        </div>
      ))}
      <Err msg={err} />
      <div className="flex gap-2"><Btn disabled={busy} onClick={() => decide(true)}>Approve & execute</Btn><Btn kind="ghost" disabled={busy} onClick={() => decide(false)}>Reject</Btn></div>
    </div>
  );
}

const NODE_COLOR: Record<string, string> = { email_intelligence: "bg-violet-500", supervisor: "bg-slate-500", rag_research: "bg-teal-500", scheduling: "bg-blue-500", negotiation: "bg-orange-500", communication: "bg-pink-500", approval: "bg-amber-500", action: "bg-emerald-600", verification: "bg-green-700", interview_prep: "bg-cyan-600", system: "bg-red-600" };

export function Trace({ events }: { events: any[] }) {
  return (
    <ol className="space-y-2">
      {events.map((e, i) => (
        <li key={i} className="flex gap-3 text-sm">
          <span className={`mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full ${NODE_COLOR[e.node] || "bg-slate-400"}`} />
          <div><span className="font-mono text-xs text-slate-500">{e.node}</span><div>{e.message}</div></div>
        </li>
      ))}
    </ol>
  );
}
