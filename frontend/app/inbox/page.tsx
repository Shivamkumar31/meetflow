"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { api, fmt } from "@/lib/api";
import { Badge, Btn, Card, Empty, Err, Page, useLoad } from "@/components/ui";

export default function Inbox() {
  const router = useRouter();
  const { data, error, reload } = useLoad(() => api("/inbox"));
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const run = async (fn: () => Promise<any>) => { setErr(""); try { await fn(); reload(); } catch (e: any) { setErr(e.message); } };
  return (
    <Page title="Inbox Intelligence" sub="Emails classified and turned into structured scheduling requests"
      action={<div className="flex gap-2">
        <Btn kind="ghost" onClick={() => run(async () => { const r = await api("/integrations/demo-seed", { method: "POST" }); setMsg(r.seeded ? "Demo data loaded" : r.detail); })}>Load demo data</Btn>
        <Btn onClick={() => run(async () => { const r = await api("/inbox/sync", { method: "POST" }); setMsg(`Synced: ${r.new} new, ${r.resumed_workflows} workflow(s) resumed (${r.mode})`); })}>Sync inbox</Btn></div>}>
      <Err msg={error || err} />{msg && <p className="text-sm text-emerald-700">{msg}</p>}
      <Card>
        {!data?.length ? <Empty>Inbox is empty. Click “Load demo data” then “Sync inbox” (demo mode) or connect Gmail in Settings.</Empty> : (
          <ul className="divide-y">{data.map((m: any) => (
            <li key={m.id} className="py-3">
              <div className="flex items-start justify-between gap-3">
                <button className="text-left" onClick={() => setOpen(open === m.id ? null : m.id)}>
                  <div className="text-sm font-medium">{m.subject} {m.is_demo && <Badge kind="running">demo</Badge>}</div>
                  <div className="text-xs text-slate-500">{m.sender} · {fmt(m.received_at)}</div>
                </button>
                <div className="flex shrink-0 items-center gap-2">
                  {m.classification && <Badge kind={m.classification.intent === "other" ? "no_action" : "scheduling"}>{m.classification.intent}</Badge>}
                  {m.workflow ? <Btn kind="ghost" onClick={() => router.push(`/workflows/${m.workflow.id}`)}>View ({m.workflow.status.replace(/_/g, " ")})</Btn>
                    : m.classification?.intent !== "other" && <Btn onClick={() => run(async () => { const w = await api(`/inbox/${m.id}/start-workflow`, { method: "POST" }); router.push(`/workflows/${w.id}`); })}>Run agent</Btn>}
                </div>
              </div>
              {m.classification && m.classification.intent !== "other" && (
                <div className="mt-1 text-xs text-slate-500">{m.classification.duration_minutes} min · {m.classification.proposed_times.length} proposed time(s) · {m.classification.is_interview ? "interview" : "meeting"} · via {m.classification.engine}</div>)}
              {open === m.id && <pre className="mt-2 whitespace-pre-wrap rounded bg-slate-50 p-3 text-xs">{m.body}</pre>}
            </li>))}</ul>)}
      </Card>
    </Page>
  );
}
