"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { Btn, Card, Err, Input } from "@/components/ui";

export default function Login() {
  const router = useRouter();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [f, setF] = useState({ org_name: "", name: "", email: "", password: "", timezone: Intl.DateTimeFormat().resolvedOptions().timeZone });
  const [err, setErr] = useState("");
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value });
  const submit = async () => {
    setErr("");
    try {
      const r = await api(mode === "login" ? "/auth/login" : "/auth/register", { body: mode === "login" ? { email: f.email, password: f.password } : f });
      localStorage.setItem("mf_token", r.token);
      router.replace("/");
    } catch (e: any) { setErr(e.message); }
  };
  return (
    <div className="flex min-h-screen items-center justify-center p-4">
      <div className="w-full max-w-sm space-y-4">
        <h1 className="text-center text-2xl font-bold text-brand-600">MeetFlow AI</h1>
        <Card>
          <div className="space-y-3">
            {mode === "register" && (<><Input placeholder="Organization name" value={f.org_name} onChange={set("org_name")} /><Input placeholder="Your name" value={f.name} onChange={set("name")} /><Input placeholder="Timezone (e.g. Asia/Kolkata)" value={f.timezone} onChange={set("timezone")} /></>)}
            <Input placeholder="Email" type="email" value={f.email} onChange={set("email")} />
            <Input placeholder="Password (min 8 chars)" type="password" value={f.password} onChange={set("password")} onKeyDown={(e) => e.key === "Enter" && submit()} />
            <Err msg={err} />
            <Btn onClick={submit}>{mode === "login" ? "Sign in" : "Create organization"}</Btn>
            <button className="block text-xs text-brand-600" onClick={() => setMode(mode === "login" ? "register" : "login")}>
              {mode === "login" ? "New here? Create an organization" : "Have an account? Sign in"}
            </button>
          </div>
        </Card>
      </div>
    </div>
  );
}
