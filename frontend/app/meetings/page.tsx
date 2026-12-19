"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, fmt } from "@/lib/api";
import { Btn, Card, Empty, Err, Input, Page, Textarea, useLoad } from "@/components/ui";

export default function Meetings() {
  const router = useRouter();
  const { data, error } = useLoad(() => api("/meetings/upcoming"));
  const [err, setErr] = useState("");
  const [f, setF] = useState({ title: "", recipient_email: "", transcript: "" });
  const cancel = async (e: any) => {
    const to = e.attendees?.[0];
    if (!to) { setErr("This event has no attendee to notify."); return; }
    if (!confirm(`Draft a cancellation for “${e.title}” to ${to}? (You'll approve before anything happens.)`)) return;
    try { const w = await api("/workflows/cancel-meeting", { body: { event_id: e.id, attendee_email: to, title: e.title } }); router.push(`/workflows/${w.id}`); } catch (x: any) { setErr(x.message); }
  };
  const followUp = async () => {
    setErr("");
    try { const r = await api("/workflows/follow-up", { body: f }); router.push(`/workflows/${r.workflow.id}`); } catch (x: any) { setErr(x.message); }
  };
  return (
    <Page title="Upcoming Meetings" sub={data ? `Next 30 days · source: ${data.mode}` : ""}>
      <Err msg={error || err} />
      <Card>
        {!data?.events.length ? <Empty>No upcoming events.</Empty> : (
          <ul className="divide-y">{data.events.map((e: any) => (
            <li key={e.id} className="flex items-center justify-between gap-3 py-2.5 text-sm">
              <div><div className="font-medium">{e.title}</div><div className="text-xs text-slate-500">{fmt(e.start)} → {fmt(e.end)} {e.attendees?.length ? `· ${e.attendees.join(", ")}` : ""}</div></div>
              <Btn kind="ghost" onClick={() => cancel(e)}>Cancel…</Btn></li>))}</ul>)}
      </Card>
      <Card title="Meeting summary & follow-up draft">
        <div className="space-y-2">
          <Input placeholder="Meeting title" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
          <Input placeholder="Recipient email" value={f.recipient_email} onChange={(e) => setF({ ...f, recipient_email: e.target.value })} />
          <Textarea rows={6} placeholder="Paste the transcript or notes…" value={f.transcript} onChange={(e) => setF({ ...f, transcript: e.target.value })} />
          <Btn disabled={!f.title || !f.recipient_email || f.transcript.length < 20} onClick={followUp}>Summarize & draft follow-up</Btn>
        </div>
      </Card>
    </Page>
  );
}
