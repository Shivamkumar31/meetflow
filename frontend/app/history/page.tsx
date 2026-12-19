"use client";
import Link from "next/link";
import { api, fmt } from "@/lib/api";
import { Badge, Card, Empty, Err, Page, useLoad } from "@/components/ui";

export default function History() {
  const { data, error } = useLoad(() => api("/workflows"), [], (d: any[]) => d.some((w) => w.status === "running"));
  return (
    <Page title="Automation History" sub="Every agent workflow, its decisions and outcome">
      <Err msg={error} />
      <Card>
        {!data?.length ? <Empty>No workflows yet.</Empty> : (
          <table className="w-full text-sm"><thead className="text-left text-xs text-slate-500"><tr><th className="py-1">Workflow</th><th>Type</th><th>Updated</th><th>Status</th></tr></thead>
            <tbody className="divide-y">{data.map((w: any) => (
              <tr key={w.id}><td className="py-2"><Link className="text-brand-600 hover:underline" href={`/workflows/${w.id}`}>{w.title}</Link></td><td className="text-slate-500">{w.kind}</td><td className="text-slate-500">{fmt(w.updated_at)}</td><td><Badge>{w.status}</Badge></td></tr>))}</tbody></table>)}
      </Card>
    </Page>
  );
}
