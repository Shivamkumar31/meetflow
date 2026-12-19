"use client";
import Link from "next/link";
import { api, fmt } from "@/lib/api";
import { Badge, Card, Empty, Err, Page, useLoad } from "@/components/ui";

export default function Dashboard() {
  const { data: d, error } = useLoad(() => api("/dashboard"));
  const { data: wfs } = useLoad(() => api("/workflows"));
  const stat = (label: string, v: any, href: string) => (
    <Link href={href}><Card className="transition hover:border-brand-500"><div className="text-2xl font-semibold">{v ?? "–"}</div><div className="text-xs text-slate-500">{label}</div></Card></Link>
  );
  const active = d ? (d.workflows.running || 0) + (d.workflows.awaiting_approval || 0) + (d.workflows.awaiting_reply || 0) : 0;
  return (
    <Page title="Dashboard" sub="Your agents at a glance">
      <Err msg={error} />
      {d?.provider_mode === "mock" && <p className="rounded-lg bg-indigo-50 px-3 py-2 text-sm text-indigo-800">Demo mode: using the built-in mock mailbox & calendar. Connect Google in Settings for real data.</p>}
      {d?.provider_mode === "disconnected" && <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800">No calendar/mail account connected. Go to Settings.</p>}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {stat("Pending approvals", d?.pending_approvals, "/approvals")}
        {stat("Active workflows", d ? active : undefined, "/history")}
        {stat("Unprocessed emails", d?.unprocessed_emails, "/inbox")}
        {stat("Meetings next 7 days", d?.meetings_next_7_days, "/meetings")}
      </div>
      <p className="text-xs text-slate-500">LLM: {d?.llm} · Knowledge docs: {d?.documents} · Provider: {d?.provider_mode}</p>
      <Card title="Recent automation">
        {!wfs?.length ? <Empty>No workflows yet. Open the Inbox and run an agent on an email.</Empty> : (
          <ul className="divide-y">{wfs.slice(0, 8).map((w: any) => (
            <li key={w.id} className="flex items-center justify-between py-2 text-sm">
              <Link href={`/workflows/${w.id}`} className="text-brand-600 hover:underline">{w.title}</Link>
              <span className="flex items-center gap-3 text-xs text-slate-400">{fmt(w.updated_at)}<Badge>{w.status}</Badge></span>
            </li>))}</ul>)}
      </Card>
    </Page>
  );
}
