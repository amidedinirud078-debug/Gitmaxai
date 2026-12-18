"use client";
import { useState } from "react";

const api = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "").replace(/\/$/, "");

export default function Home() {
  const [result, setResult] = useState("Your engineering workspace is ready. The API backend will connect when its deployment is configured.");
  const [busy, setBusy] = useState(false);

  async function checkHealth() {
    if (!api) {
      setResult("FastAPI backend is not connected yet. Set NEXT_PUBLIC_API_BASE_URL after the backend is deployed.");
      return;
    }
    setBusy(true);
    try {
      const response = await fetch(api + "/api/v1/system/health");
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      setResult(JSON.stringify(await response.json()));
    } catch {
      setResult("API unavailable. Verify the FastAPI deployment and NEXT_PUBLIC_API_BASE_URL.");
    } finally {
      setBusy(false);
    }
  }

  return <main className="min-h-screen px-5 py-8 md:px-12">
    <nav className="mx-auto flex max-w-6xl items-center justify-between border-b border-white/10 pb-5"><div className="font-bold tracking-wide">◈ OPBRAIN <span className="text-violet-300">AI</span></div><span className="text-xs text-slate-400">ENGINEERING WORKSPACE · PREVIEW</span></nav>
    <section className="mx-auto grid max-w-6xl gap-10 py-16 md:grid-cols-[1.2fr_.8fr]">
      <div><p className="mb-4 text-sm uppercase tracking-[.25em] text-violet-300">Build · Understand · Improve</p><h1 className="max-w-3xl text-5xl font-semibold leading-tight md:text-7xl">Your AI engineering partner.</h1><p className="mt-6 max-w-xl text-lg leading-8 text-slate-400">Analyze repositories, plan software changes, debug issues and coordinate engineering workflows from one secure workspace.</p><div className="mt-9 flex flex-wrap gap-3"><button onClick={checkHealth} disabled={busy} className="rounded-xl bg-violet-500 px-5 py-3 font-semibold text-white disabled:opacity-50">{busy ? "Checking…" : "Check API status"}</button>{api ? <a href={api + "/docs"} className="rounded-xl border border-white/15 px-5 py-3">API documentation ↗</a> : <span className="rounded-xl border border-white/10 px-5 py-3 text-slate-400">Backend connection pending</span>}</div></div>
      <div className="rounded-3xl border border-white/10 bg-[#111a2d] p-6 shadow-2xl"><div className="mb-5 flex items-center justify-between"><h2 className="font-semibold">Workspace status</h2><span className="rounded-full bg-amber-400/10 px-3 py-1 text-xs text-amber-200">Foundation</span></div><div className="space-y-3 text-sm text-slate-300">{["Project workspace","Tenant-aware API foundation","Repository metadata inspector","AI provider adapter","Agent planning interface"].map(x=><div key={x} className="flex items-center gap-3 rounded-xl bg-white/[.04] p-3"><span className="text-emerald-300">✓</span>{x}</div>)}</div><div className="mt-5 rounded-xl bg-black/25 p-4 text-xs leading-6 text-slate-300">{result}</div></div>
    </section>
    <section className="mx-auto max-w-6xl border-t border-white/10 py-8 text-xs text-slate-500">Security-first · Free-tier-first · No arbitrary code execution on the API server</section>
  </main>;
}
