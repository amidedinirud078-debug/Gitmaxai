"use client";
import { useCallback, useEffect, useState } from "react";
import Shell from "@/components/Shell";
import { api, AuthUser } from "@/lib/auth";

type Overview = {
  user_count: number; conversations: number; messages: number;
  users: { total: number; active: number };
  agent_tasks: { total: number; awaiting_approval: number };
  usage_7d: { requests: number; input_tokens: number; output_tokens: number; errors: number };
  system: { app: string; database: string; ai_provider: string; github_app: string };
  flags: Record<string, boolean>;
};
type AdminUser = AuthUser & { status: string; display_name: string; created_at: string | null };
type Audit = { id: number; actor_id: number | null; action: string; resource_type: string; resource_id: string; details: string; created_at: string };
type ProviderInfo = { provider: string; configured: boolean; default_model: string; models: string[]; github_app_configured: boolean; github_webhook_configured: boolean; secrets_present: Record<string, boolean> };
type Flags = { enable_github_write: boolean; enable_agent_execution: boolean; enable_user_api_keys: boolean; limits: Record<string, number>; note: string };
type AgentTask = { id: string; owner_email: string; repository: string; branch: string; status: string; task_type: string; tests_run: boolean; commit_sha: string | null; pull_request_url: string | null; created_at: string };

export default function AdminPage() {
  const [overview, setOverview] = useState<Overview | null>(null);
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [audit, setAudit] = useState<Audit[]>([]);
  const [providers, setProviders] = useState<ProviderInfo | null>(null);
  const [flags, setFlags] = useState<Flags | null>(null);
  const [tasks, setTasks] = useState<AgentTask[]>([]);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  const loadAll = useCallback(async () => {
    setError("");
    try {
      const [o, u, a, p, f, t] = await Promise.all([
        api<Overview>("/admin/overview"), api<AdminUser[]>("/admin/users"), api<Audit[]>("/admin/audit?limit=50"),
        api<ProviderInfo>("/admin/providers"), api<Flags>("/admin/flags"), api<AgentTask[]>("/admin/agent-tasks?limit=30"),
      ]);
      setOverview(o); setUsers(u); setAudit(a); setProviders(p); setFlags(f); setTasks(t);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Admin access required");
    }
  }, []);

  useEffect(() => { loadAll(); }, [loadAll]);

  async function act(fn: () => Promise<unknown>, ok?: string) {
    setBusy(true); setError(""); setMessage("");
    try { await fn(); if (ok) setMessage(ok); await loadAll(); }
    catch (err) { setError(err instanceof Error ? err.message : "Action failed"); }
    finally { setBusy(false); }
  }

  function changeRole(user: AdminUser, role: string) {
    if (!window.confirm(`Change role of ${user.email} to ${role}?`)) return;
    act(() => api(`/admin/users/${user.id}/role`, { method: "PATCH", body: { role } }), "Role updated.");
  }

  function toggleStatus(user: AdminUser) {
    const status = user.status === "active" ? "suspended" : "active";
    if (!window.confirm(`Set ${user.email} to ${status}?`)) return;
    act(() => api(`/admin/users/${user.id}/status`, { method: "PATCH", body: { status } }), "User status updated.");
  }

  function toggleFlag(key: "enable_github_write" | "enable_agent_execution" | "enable_user_api_keys") {
    if (!flags) return;
    const next = !flags[key];
    if (key === "enable_github_write" && !next && !window.confirm("Disable all GitHub commit/PR writes for this process?")) return;
    act(() => api("/admin/flags", { method: "PATCH", body: { [key]: next } }), "Feature flag updated for this process.");
  }

  return (
    <Shell title="Admin">
      {error && <p className="mb-3 rounded-lg bg-red-500/10 p-3 text-sm text-red-200" role="alert">{error}</p>}
      {message && <p className="mb-3 rounded-lg bg-emerald-500/10 p-3 text-sm text-emerald-200">{message}</p>}
      {overview && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[
            ["Users", `${overview.users.active} active / ${overview.users.total} total`],
            ["Chats", `${overview.conversations} conversations · ${overview.messages} messages`],
            ["Agent tasks", `${overview.agent_tasks.total} total · ${overview.agent_tasks.awaiting_approval} awaiting approval`],
            ["7-day usage", `${overview.usage_7d.requests} requests · ${overview.usage_7d.errors} errors`],
          ].map(([label, value]) => (
            <div key={String(label)} className="rounded-2xl border border-white/10 bg-[#111a2d] p-4">
              <div className="text-xs text-slate-400">{label}</div>
              <div className="mt-1 text-sm font-semibold">{value}</div>
            </div>
          ))}
        </div>
      )}

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <section className="rounded-2xl border border-white/10 bg-[#111a2d] p-5 text-sm">
          <h2 className="mb-3 font-semibold">System health</h2>
          {overview && (
            <ul className="space-y-1">
              {Object.entries(overview.system).map(([key, value]) => (
                <li key={key} className="flex justify-between rounded-lg bg-white/[.04] px-3 py-1.5">
                  <span className="text-slate-400">{key.replace("_", " ")}</span>
                  <span className={value === "ok" || value === "configured" ? "text-emerald-300" : "text-amber-300"}>{value.replace("_", " ")}</span>
                </li>
              ))}
            </ul>
          )}
          {providers && (
            <div className="mt-4 text-xs text-slate-400">
              <p>Provider: <span className="text-slate-200">{providers.provider}</span> · default model: <span className="text-slate-200">{providers.default_model || "none"}</span></p>
              <p className="mt-1">Models: {providers.models.join(", ") || "none"}</p>
              <p className="mt-1">Secrets configured: {Object.entries(providers.secrets_present).map(([k, v]) => `${k}=${v ? "yes" : "no"}`).join(" · ")}</p>
            </div>
          )}
        </section>

        <section className="rounded-2xl border border-white/10 bg-[#111a2d] p-5 text-sm">
          <h2 className="mb-3 font-semibold">Feature flags</h2>
          {flags && (
            <>
              {(["enable_github_write", "enable_agent_execution", "enable_user_api_keys"] as const).map((key) => (
                <div key={key} className="mb-2 flex items-center justify-between gap-3 rounded-lg bg-white/[.04] px-3 py-2">
                  <span>{key.replaceAll("_", " ")}</span>
                  <button disabled={busy} onClick={() => toggleFlag(key)}
                    className={`rounded-full px-3 py-1 text-xs ${flags[key] ? "bg-emerald-500/20 text-emerald-200" : "bg-red-500/20 text-red-200"}`}>
                    {flags[key] ? "Enabled" : "Disabled"}
                  </button>
                </div>
              ))}
              <p className="mt-2 text-xs text-slate-400">{flags.note}</p>
              <p className="mt-1 text-xs text-slate-500">Limits: {Object.entries(flags.limits).map(([k, v]) => `${k}=${v}`).join(" · ")}</p>
            </>
          )}
        </section>
      </div>

      <section className="mt-4 overflow-x-auto rounded-2xl border border-white/10 bg-[#111a2d] p-5">
        <h2 className="mb-3 font-semibold">Users</h2>
        <table className="w-full text-left text-sm">
          <thead className="text-xs uppercase text-slate-400">
            <tr><th className="pb-2">Email</th><th className="pb-2">Name</th><th className="pb-2">Role</th><th className="pb-2">Status</th><th className="pb-2">Actions</th></tr>
          </thead>
          <tbody>
            {users.map((user) => (
              <tr key={user.id} className="border-t border-white/5">
                <td className="py-2 pr-3">{user.email}</td>
                <td className="py-2 pr-3 text-slate-400">{user.display_name || "—"}</td>
                <td className="py-2 pr-3">
                  <select disabled={busy} value={user.role} onChange={(e) => changeRole(user, e.target.value)}
                    className="rounded border border-white/15 bg-black/30 px-2 py-1 text-xs">
                    <option value="user">user</option>
                    <option value="super_admin">super_admin</option>
                  </select>
                </td>
                <td className="py-2 pr-3"><span className={user.status === "active" ? "text-emerald-300" : "text-red-300"}>{user.status}</span></td>
                <td className="py-2 pr-3">
                  <button disabled={busy} onClick={() => toggleStatus(user)} className="rounded border border-white/15 px-2 py-1 text-xs">
                    {user.status === "active" ? "Suspend" : "Activate"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <section className="rounded-2xl border border-white/10 bg-[#111a2d] p-5">
          <h2 className="mb-3 font-semibold">Recent agent tasks</h2>
          <ul className="max-h-80 space-y-2 overflow-y-auto text-xs">
            {tasks.map((t) => (
              <li key={t.id} className="rounded-lg bg-white/[.04] p-2">
                <div className="flex justify-between gap-2"><span className="truncate font-mono">{t.repository}@{t.branch}</span><span>{t.status}</span></div>
                <div className="mt-1 text-slate-400">{t.owner_email} · {t.task_type} · tests {t.tests_run ? "ran" : "not run"}{t.pull_request_url ? " · PR created" : ""}</div>
              </li>
            ))}
            {tasks.length === 0 && <li className="text-slate-400">No agent tasks.</li>}
          </ul>
        </section>
        <section className="rounded-2xl border border-white/10 bg-[#111a2d] p-5">
          <h2 className="mb-3 font-semibold">Audit log (latest 50)</h2>
          <ul className="max-h-80 space-y-2 overflow-y-auto text-xs">
            {audit.map((a) => (
              <li key={a.id} className="rounded-lg bg-white/[.04] p-2">
                <div className="flex justify-between gap-2"><span>{a.action}</span><span className="text-slate-500">{new Date(a.created_at).toLocaleString()}</span></div>
                <div className="mt-1 text-slate-400">actor {a.actor_id ?? "system"} · {a.resource_type} {a.resource_id} · {a.details}</div>
              </li>
            ))}
            {audit.length === 0 && <li className="text-slate-400">No audit events.</li>}
          </ul>
        </section>
      </div>
    </Shell>
  );
}
