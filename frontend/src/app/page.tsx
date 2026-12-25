"use client";
import Link from "next/link";
import { useState } from "react";
const api = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export default function Home() {
  const [status, setStatus] = useState("Check the API status before signing in.");
  const [busy, setBusy] = useState(false);

  async function checkHealth() {
    setBusy(true);
    try {
      const response = await fetch(api + "/api/v1/health");
      const data = await response.json();
      setStatus(`${data.status ?? "unknown"} · database: ${data.database ?? "unknown"} · AI provider: ${data.ai_provider ?? "unknown"} · GitHub: ${data.github_app ?? "unknown"}`);
    } catch {
      setStatus("API unavailable. Check NEXT_PUBLIC_API_BASE_URL.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="min-h-screen px-5 py-8 md:px-12">
      <nav className="mx-auto flex max-w-6xl items-center justify-between border-b border-white/10 pb-5">
        <div className="font-bold tracking-wide">◈ OPBRAIN <span className="text-violet-300">AI</span></div>
        <div className="flex items-center gap-2 text-sm">
          <Link href="/login" className="rounded-lg border border-white/15 px-4 py-2">Sign in</Link>
          <Link href="/signup" className="rounded-lg bg-violet-500 px-4 py-2 font-semibold text-white">Sign up</Link>
        </div>
      </nav>
      <section className="mx-auto grid max-w-6xl gap-10 py-14 md:grid-cols-[1.2fr_.8fr]">
        <div>
          <p className="mb-4 text-sm uppercase tracking-[.25em] text-violet-300">Build · Understand · Improve</p>
          <h1 className="max-w-3xl text-5xl font-semibold leading-tight md:text-6xl">Your AI engineering partner.</h1>
          <p className="mt-6 max-w-xl text-lg leading-8 text-slate-400">
            Chat with server-configured AI models, connect your GitHub account with least-privilege access, and let the coding agent inspect repositories and propose reviewed changes.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link href="/signup" className="rounded-xl bg-violet-500 px-5 py-3 font-semibold text-white">Create an account</Link>
            <button onClick={checkHealth} disabled={busy} className="rounded-xl border border-white/15 px-5 py-3 disabled:opacity-50">
              {busy ? "Checking…" : "Check API status"}
            </button>
          </div>
          <div className="mt-5 rounded-xl border border-white/10 bg-white/[.03] p-4 text-sm text-slate-300">{status}</div>
        </div>
        <div className="rounded-3xl border border-white/10 bg-[#111a2d] p-6 shadow-2xl">
          <h2 className="mb-4 font-semibold">What you get</h2>
          <ul className="space-y-3 text-sm text-slate-300">
            {["Persistent AI chat with streaming answers", "Model selector controlled by the server", "GitHub App with selected-repository access", "Coding agent with diff preview", "Explicit approval before any commit or pull request", "Usage, audit log and admin controls"].map((item) => (
              <li key={item} className="flex items-start gap-3 rounded-xl bg-white/[.04] p-3"><span className="text-emerald-300">✓</span>{item}</li>
            ))}
          </ul>
          <p className="mt-5 text-xs leading-6 text-slate-400">Secrets stay in server environment variables. Repository code is not executed on the web server.</p>
        </div>
      </section>
      <footer className="mx-auto max-w-6xl border-t border-white/10 py-8 text-xs text-slate-500">
        Security-first · Secrets never reach the browser · Approval-gated GitHub writes
      </footer>
    </main>
  );
}
