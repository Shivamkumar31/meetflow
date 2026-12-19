"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { Badge, Btn, Card, Err, Input, Page, Select, useLoad } from "@/components/ui";

export default function Settings() {
  const { data: integ, reload } = useLoad(() => api("/integrations"));
  const { data: me } = useLoad(() => api("/auth/me"));
  const { data: users, reload: reloadUsers } = useLoad(() => api("/auth/org/users"));
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [tz, setTz] = useState("");
  const [nu, setNu] = useState({ name: "", email: "", password: "", role: "member", timezone: "UTC" });
  const wrap = async (fn: () => Promise<any>) => { setErr(""); setMsg(""); try { await fn(); } catch (e: any) { setErr(e.message); } };
  const g = integ?.google;
  return (
    <Page title="Integrations & Settings">
      <Err msg={err} />{msg && <p className="text-sm text-emerald-700">{msg}</p>}
      <Card title="Google (Gmail + Calendar)">
        <div className="flex items-center justify-between">
          <div className="text-sm">{g?.connected ? <>Connected as <b>{g.account}</b> <Badge>{g.status}</Badge></> : "Not connected"}
            {!g?.configured && <p className="text-xs text-amber-700">Server has no GOOGLE_CLIENT_ID/SECRET configured (see README).</p>}
            <p className="mt-1 text-xs text-slate-500">Scopes requested: gmail.readonly, gmail.send, calendar.events, calendar.freebusy. Tokens stay encrypted on the backend.</p></div>
          {g?.connected ? <Btn kind="danger" onClick={() => wrap(async () => { await api("/integrations/google", { method: "DELETE" }); reload(); })}>Disconnect</Btn>
            : <Btn disabled={!g?.configured} onClick={() => wrap(async () => { const r = await api("/integrations/google/auth-url"); window.location.href = r.url; })}>Connect Google</Btn>}
        </div>
        {integ?.mock_mode && !g?.connected && <p className="mt-3 rounded bg-indigo-50 px-3 py-2 text-xs text-indigo-800">Demo mode is on: without a connected account, the built-in mock mailbox/calendar is used (clearly labelled DEMO).</p>}
      </Card>
      <Card title="Microsoft Graph (Outlook)"><p className="text-sm text-slate-500">{integ?.microsoft?.note}</p></Card>
      <Card title="Profile">
        <div className="flex items-center gap-2"><Input placeholder={`Timezone (current: ${me?.timezone})`} value={tz} onChange={(e) => setTz(e.target.value)} />
          <Btn disabled={!tz} onClick={() => wrap(async () => { await api("/auth/me", { method: "PATCH", body: { timezone: tz } }); setMsg("Timezone updated"); setTz(""); })}>Save</Btn></div>
      </Card>
      <Card title="Organization members">
        <ul className="mb-3 divide-y text-sm">{users?.map((u: any) => <li key={u.id} className="flex justify-between py-1.5"><span>{u.name} <span className="text-xs text-slate-400">{u.email} · {u.timezone}</span></span><Badge kind="scheduling">{u.role}</Badge></li>)}</ul>
        {me?.role === "admin" && (
          <div className="grid gap-2 md:grid-cols-3"><Input placeholder="Name" value={nu.name} onChange={(e) => setNu({ ...nu, name: e.target.value })} /><Input placeholder="Email" value={nu.email} onChange={(e) => setNu({ ...nu, email: e.target.value })} /><Input placeholder="Temp password" type="password" value={nu.password} onChange={(e) => setNu({ ...nu, password: e.target.value })} />
            <Input placeholder="Timezone" value={nu.timezone} onChange={(e) => setNu({ ...nu, timezone: e.target.value })} /><Select value={nu.role} onChange={(e) => setNu({ ...nu, role: e.target.value })}><option>member</option><option>hr</option><option>admin</option></Select>
            <Btn onClick={() => wrap(async () => { await api("/auth/org/users", { body: nu }); setNu({ ...nu, name: "", email: "", password: "" }); reloadUsers(); })}>Add member</Btn></div>)}
      </Card>
    </Page>
  );
}
