"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { Btn, Card, Empty, Err, Input, Page } from "@/components/ui";

export default function Scheduler() {
  const [duration, setDuration] = useState(30);
  const [people, setPeople] = useState("");
  const [res, setRes] = useState<any>(null);
  const [err, setErr] = useState("");
  const find = async () => {
    setErr("");
    try { setRes(await api("/scheduler/slots", { body: { duration_minutes: duration, participants: people.split(",").map((s) => s.trim()).filter(Boolean) } })); }
    catch (e: any) { setErr(e.message); }
  };
  return (
    <Page title="Meeting Scheduler" sub="Deterministic availability from live calendars — no LLM guesses">
      <Card>
        <div className="grid gap-3 md:grid-cols-[120px_1fr_auto]">
          <Input type="number" min={10} max={480} value={duration} onChange={(e) => setDuration(+e.target.value)} />
          <Input placeholder="Participant emails from your organization, comma separated (optional)" value={people} onChange={(e) => setPeople(e.target.value)} />
          <Btn onClick={find}>Find slots</Btn>
        </div>
        <Err msg={err} />
      </Card>
      {res && (
        <Card title={`Free for everyone checked (${res.timezone})`}>
          {res.slots.length === 0 ? <Empty>No common free slots found.</Empty> : <ul className="space-y-1 text-sm">{res.slots.map((s: any) => <li key={s.start}>🗓 {s.label}</li>)}</ul>}
          <p className="mt-3 text-xs text-slate-500">Calendars checked: {res.checked.join(", ")}</p>
          {res.unchecked.length > 0 && <p className="text-xs text-amber-700">Not checked (external or no calendar connected): {res.unchecked.join(", ")}</p>}
        </Card>)}
    </Page>
  );
}
