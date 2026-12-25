"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import Shell from "@/components/Shell";
import { api } from "@/lib/auth";

type Models = { models: { id: string }[]; default_model: string; provider_configured: boolean; provider: string };
type GitHubStatus = { configured: boolean; connected: boolean; account_login: string | null; repository_count: number };
type Usage = { requests: number; input_tokens: number; output_tokens: number; errors: number; avg_latency_ms: number };
type Conversation = { id: string; title: string; updated_at: string };

export default function DashboardPage() {
  const [models, setModels] = useState<Models | null>(null);
  const [github, setGithub] = useState<GitHubStatus | null>(null);
  const [usage, setUsage] = useState<Usage | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    (async () => {
      try {
        const [m, g, u, c] = await Promise.all([
          api<Models>("/models"),
          api<GitHubStatus>("/integrations/github/status"),
          api<Usage>("/usage"),
          api<Conversation[]>("/conversations?limit=5"),
        ]);
        setModels(m); setGithub(g); setUsage(u); setConversations(c);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Unable to load dashboard");
      }
    })();
  }, []);

  return (
    <Shell title="Dashboard">
      {error && <p className="mb-4 rounded-lg bg-red-500/10 p-3 text-sm text-red-200">{error}</p>}
      <div className="grid gap-4 md:grid-cols-3">
        <section className="rounded-2xl border border-white/10 bg-[#111a2d] p-5">
          <h2 className="text-sm text-slate-400">AI provider</h2>
          <p className="mt-2 text-2xl font-semibold">{models ? (models.provider_configured ? "Configured" : "Not configured") : "…"}</p>
          <p className="mt-1 text-xs text-slate-400">
            {models ? `${models.provider} · ${models.models.length} model(s) · default ${models.default_model || "none"}` : ""}
          </p>
          <Link href="/chat" className="mt-4 inline-block rounded-lg bg-violet-500 px-4 py-2 text-sm font-semibold text-white">Open chat</Link>
        </section>
        <section className="rounded-2xl border border-white/10 bg-[#111a2d] p-5">
          <h2 className="text-sm text-slate-400">GitHub</h2>
          <p className="mt-2 text-2xl font-semibold">{github ? (github.connected ? "Connected" : "Not connected") : "…"}</p>
          <p className="mt-1 text-xs text-slate-400">
            {github?.connected ? `${github.account_login} · ${github.repository_count} repository(ies)` : github && !github.configured ? "GitHub App is not configured on the server" : "Connect from the Repositories page"}
          </p>
          <Link href="/repositories" className="mt-4 inline-block rounded-lg border border-white/15 px-4 py-2 text-sm">Manage repositories</Link>
        </section>
        <section className="rounded-2xl border border-white/10 bg-[#111a2d] p-5">
          <h2 className="text-sm text-slate-400">Usage (30 days)</h2>
          <p className="mt-2 text-2xl font-semibold">{usage ? `${usage.requests} request(s)` : "…"}</p>
          <p className="mt-1 text-xs text-slate-400">
            {usage ? `${usage.input_tokens} input / ${usage.output_tokens} output tokens · ${usage.avg_latency_ms} ms avg · ${usage.errors} error(s)` : ""}
          </p>
          <Link href="/usage" className="mt-4 inline-block rounded-lg border border-white/15 px-4 py-2 text-sm">View usage</Link>
        </section>
      </div>
      <section className="mt-6 rounded-2xl border border-white/10 bg-[#111a2d] p-5">
        <div className="flex items-center justify-between">
          <h2 className="font-semibold">Recent chats</h2>
          <Link href="/chat" className="text-sm text-violet-300 underline">New chat</Link>
        </div>
        {conversations.length === 0 ? (
          <p className="mt-4 text-sm text-slate-400">No conversations yet.</p>
        ) : (
          <ul className="mt-4 space-y-2">
            {conversations.map((c) => (
              <li key={c.id} className="flex items-center justify-between rounded-lg bg-white/[.04] px-3 py-2 text-sm">
                <Link href={`/chat?c=${c.id}`} className="truncate text-slate-200 hover:underline">{c.title}</Link>
                <span className="ml-3 shrink-0 text-xs text-slate-500">{new Date(c.updated_at).toLocaleString()}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
      <section className="mt-6 grid gap-4 md:grid-cols-2">
        <Link href="/agent" className="rounded-2xl border border-white/10 bg-[#111a2d] p-5 hover:border-violet-400/40">
          <h2 className="font-semibold">Coding Agent →</h2>
          <p className="mt-1 text-sm text-slate-400">Inspect a repository, review a proposed diff and approve changes before commit or PR.</p>
        </Link>
        <Link href="/settings" className="rounded-2xl border border-white/10 bg-[#111a2d] p-5 hover:border-violet-400/40">
          <h2 className="font-semibold">Settings →</h2>
          <p className="mt-1 text-sm text-slate-400">Profile, language, notifications, API keys and account data.</p>
        </Link>
      </section>
    </Shell>
  );
}
