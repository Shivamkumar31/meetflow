"use client";
import { ReactNode, useEffect, useState } from "react";

export const Card = ({ title, action, children, className = "" }: { title?: string; action?: ReactNode; children: ReactNode; className?: string }) => (
  <section className={`rounded-xl border border-slate-200 bg-white p-5 shadow-sm ${className}`}>
    {(title || action) && (
      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-sm font-semibold text-slate-900">{title}</h2>
        {action}
      </div>
    )}
    {children}
  </section>
);

const tone: Record<string, string> = {
  completed: "bg-emerald-100 text-emerald-700", ready: "bg-emerald-100 text-emerald-700", approved: "bg-emerald-100 text-emerald-700",
  awaiting_approval: "bg-amber-100 text-amber-800", pending: "bg-amber-100 text-amber-800", awaiting_reply: "bg-sky-100 text-sky-700",
  running: "bg-indigo-100 text-indigo-700", processing: "bg-indigo-100 text-indigo-700",
  failed: "bg-red-100 text-red-700", rejected: "bg-slate-200 text-slate-700", needs_human: "bg-red-100 text-red-700", no_action: "bg-slate-100 text-slate-600",
  needs_attention: "bg-red-100 text-red-700", scheduled: "bg-emerald-100 text-emerald-700", scheduling: "bg-sky-100 text-sky-700",
};
export const Badge = ({ children, kind }: { children: ReactNode; kind?: string }) => (
  <span className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium ${tone[kind || String(children)] || "bg-slate-100 text-slate-700"}`}>
    {String(children).replace(/_/g, " ")}
  </span>
);

export const Btn = ({ children, onClick, kind = "primary", disabled, type = "button" }: { children: ReactNode; onClick?: () => void; kind?: "primary" | "ghost" | "danger"; disabled?: boolean; type?: "button" | "submit" }) => (
  <button type={type} disabled={disabled} onClick={onClick}
    className={`rounded-lg px-3 py-1.5 text-sm font-medium transition disabled:opacity-50 ${
      kind === "primary" ? "bg-brand-600 text-white hover:bg-brand-700" : kind === "danger" ? "bg-red-600 text-white hover:bg-red-700" : "border border-slate-300 bg-white text-slate-700 hover:bg-slate-50"}`}>
    {children}
  </button>
);

export const Input = (p: React.InputHTMLAttributes<HTMLInputElement>) => (
  <input {...p} className={`w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm outline-none focus:border-brand-500 ${p.className || ""}`} />
);
export const Textarea = (p: React.TextareaHTMLAttributes<HTMLTextAreaElement>) => (
  <textarea {...p} className={`w-full rounded-lg border border-slate-300 px-3 py-2 text-sm outline-none focus:border-brand-500 ${p.className || ""}`} />
);
export const Select = (p: React.SelectHTMLAttributes<HTMLSelectElement>) => (
  <select {...p} className={`rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm ${p.className || ""}`} />
);

export const Page = ({ title, sub, action, children }: { title: string; sub?: string; action?: ReactNode; children: ReactNode }) => (
  <div className="space-y-5">
    <div className="flex items-start justify-between gap-3">
      <div><h1 className="text-xl font-semibold text-slate-900">{title}</h1>{sub && <p className="text-sm text-slate-500">{sub}</p>}</div>
      {action}
    </div>
    {children}
  </div>
);

export const Err = ({ msg }: { msg: string }) => (msg ? <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{msg}</p> : null);
export const Empty = ({ children }: { children: ReactNode }) => <p className="py-6 text-center text-sm text-slate-400">{children}</p>;

/** Poll a loader while any item is "running" (background worker finishing). */
export function useLoad<T>(fn: () => Promise<T>, deps: any[] = [], poll?: (d: T) => boolean) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let alive = true, timer: any;
    const run = () => fn().then((d) => { if (!alive) return; setData(d); setError(""); if (poll && poll(d)) timer = setTimeout(run, 1500); }).catch((e) => alive && setError(e.message));
    run();
    return () => { alive = false; clearTimeout(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tick, ...deps]);
  return { data, error, reload: () => setTick((t) => t + 1) };
}
