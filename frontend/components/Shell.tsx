"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ReactNode, useEffect, useState } from "react";
import { api, token } from "@/lib/api";

const NAV = [
  ["/", "Dashboard"], ["/inbox", "Inbox Intelligence"], ["/scheduler", "Meeting Scheduler"], ["/meetings", "Upcoming Meetings"],
  ["/hr", "HR & Candidates"], ["/knowledge", "Knowledge Base"], ["/history", "Automation History"], ["/approvals", "Approval Center"], ["/settings", "Integrations & Settings"],
];

export default function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const [me, setMe] = useState<any>(null);
  const [open, setOpen] = useState(false);
  const [pending, setPending] = useState(0);

  useEffect(() => {
    if (!token()) { router.replace("/login"); return; }
    api("/auth/me").then(setMe).catch(() => {});
    api("/dashboard").then((d) => setPending(d.pending_approvals)).catch(() => {});
  }, [path, router]);

  if (path === "/login") return <>{children}</>;
  if (!me) return <div className="p-10 text-sm text-slate-400">Loading…</div>;
  return (
    <div className="flex min-h-screen">
      <aside className={`${open ? "block" : "hidden"} fixed inset-y-0 left-0 z-20 w-60 border-r border-slate-200 bg-white p-4 md:static md:block`}>
        <div className="mb-6 text-lg font-bold text-brand-600">MeetFlow AI</div>
        <nav className="space-y-1">
          {NAV.map(([href, label]) => (
            <Link key={href} href={href} onClick={() => setOpen(false)}
              className={`flex items-center justify-between rounded-lg px-3 py-2 text-sm ${path === href ? "bg-brand-50 font-medium text-brand-700" : "text-slate-600 hover:bg-slate-100"}`}>
              {label}
              {href === "/approvals" && pending > 0 && <span className="rounded-full bg-amber-500 px-2 text-xs text-white">{pending}</span>}
            </Link>
          ))}
        </nav>
        <div className="absolute inset-x-4 bottom-4 text-xs text-slate-500">
          <div className="font-medium text-slate-700">{me.name}</div>
          <div>{me.email} · {me.role}</div>
          <button className="mt-2 text-brand-600 hover:underline" onClick={() => { localStorage.removeItem("mf_token"); router.replace("/login"); }}>Sign out</button>
        </div>
      </aside>
      <main className="flex-1 p-4 md:p-8">
        <button className="mb-3 rounded border px-2 py-1 text-sm md:hidden" onClick={() => setOpen(!open)}>☰ Menu</button>
        <div className="mx-auto max-w-5xl">{children}</div>
      </main>
    </div>
  );
}
