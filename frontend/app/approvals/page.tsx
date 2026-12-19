"use client";
import Link from "next/link";
import { api, fmt } from "@/lib/api";
import { Badge, Card, Empty, Err, Page, useLoad } from "@/components/ui";
import { ApprovalCard } from "@/components/Workflow";

export default function Approvals() {
  const { data, error, reload } = useLoad(() => api("/approvals"));
  const pending = (data || []).filter((a: any) => a.status === "pending");
  const done = (data || []).filter((a: any) => a.status !== "pending");
  return (
    <Page title="Approval Center" sub="Every email send and calendar change waits here for your explicit approval">
      <Err msg={error} />
      {pending.length === 0 ? <Card><Empty>Nothing waiting for approval.</Empty></Card> : pending.map((a: any) => <ApprovalCard key={a.id} a={a} onDone={reload} />)}
      <Card title="History">
        {done.length === 0 ? <Empty>No decisions yet.</Empty> : (
          <ul className="divide-y text-sm">{done.map((a: any) => (
            <li key={a.id} className="flex items-center justify-between py-2"><Link className="text-brand-600 hover:underline" href={`/workflows/${a.workflow_id}`}>{a.payload.title || a.workflow_id.slice(0, 8)}</Link>
              <span className="flex items-center gap-3 text-xs text-slate-400">{fmt(a.created_at)}<Badge>{a.status}</Badge></span></li>))}</ul>)}
      </Card>
    </Page>
  );
}
