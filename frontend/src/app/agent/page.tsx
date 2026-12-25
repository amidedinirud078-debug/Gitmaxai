"use client";
import { useCallback, useEffect, useState } from "react";
import Shell from "@/components/Shell";
import { api } from "@/lib/auth";

type Repository = { id: string; full_name: string; default_branch: string; private: boolean; permissions: string };
type ModelsResponse = { models: { id: string; label: string }[]; default_model: string; provider_configured: boolean };
type Task = {
  id: string; repository_full_name: string; base_branch: string; task_type: string; prompt: string; model: string;
  status: string; plan: string; summary: string; error: string | null; work_branch: string | null;
  commit_sha: string | null; pull_request_url: string | null; pull_request_number: number | null;
  approved_at: string | null; cancel_requested: boolean; tool_calls: number; tests_run: boolean;
  tests_summary: string; created_at: string;
};
type TaskDetail = Task & {
  events: { id: number; event_type: string; message: string; details: string; created_at: string }[];
  file_changes: { id: number; path: string; change_type: string; diff: string; additions: number; deletions: number; status: string }[];
};

function newKey() {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return `key-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export default function AgentPage() {
  const [repos, setRepos] = useState<Repository[]>([]);
  const [branches, setBranches] = useState<string[]>([]);
  const [models, setModels] = useState<ModelsResponse | null>(null);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [selected, setSelected] = useState<TaskDetail | null>(null);
  const [repository, setRepository] = useState("");
  const [branch, setBranch] = useState("");
  const [taskType, setTaskType] = useState<"edit" | "inspect">("edit");
  const [prompt, setPrompt] = useState("");
  const [model, setModel] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const loadTasks = useCallback(async () => {
    const list = await api<Task[]>("/agent/tasks?limit=30");
    setTasks(list);
  }, []);

  useEffect(() => {
    api<Repository[]>("/github/repositories").then((list) => {
      setRepos(list);
      if (list.length > 0) setRepository(list[0].full_name);
    }).catch(() => undefined);
    api<ModelsResponse>("/models").then((data) => {
      setModels(data);
      setModel(data.default_model || data.models[0]?.id || "");
    }).catch(() => undefined);
    loadTasks().catch(() => undefined);
  }, [loadTasks]);

  useEffect(() => {
    if (!repository) return;
    setBranches([]);
    const [owner, repo] = repository.split("/");
    api<{ name: string }[]>(`/github/repositories/${owner}/${repo}/branches`)
      .then((list) => {
        setBranches(list.map((b) => b.name));
        const repoInfo = repos.find((r) => r.full_name === repository);
        setBranch(repoInfo?.default_branch ?? list[0]?.name ?? "main");
      })
      .catch(() => undefined);
  }, [repository, repos]);

  async function openTask(id: string) {
    try {
      const detail = await api<TaskDetail>(`/agent/tasks/${id}`);
      setSelected(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load task");
    }
  }

  async function submitTask(event: React.FormEvent) {
    event.preventDefault();
    if (!repository || !prompt.trim() || busy) return;
    setBusy(true); setError(""); setMessage("");
    try {
      const created = await api<TaskDetail>("/agent/tasks", {
        method: "POST",
        body: { repository, branch, prompt: prompt.trim(), task_type: taskType, model: model || null },
      });
      setSelected(created);
      setPrompt("");
      await loadTasks();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Task creation failed");
    } finally {
      setBusy(false);
    }
  }

  async function act(path: string, body?: unknown, okMessage?: string) {
    if (!selected || busy) return;
    setBusy(true); setError(""); setMessage("");
    try {
      await api(`/agent/tasks/${selected.id}/${path}`, { method: "POST", body: body ?? {} });
      await openTask(selected.id);
      await loadTasks();
      if (okMessage) setMessage(okMessage);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Action failed");
      await openTask(selected.id).catch(() => undefined);
    } finally {
      setBusy(false);
    }
  }

  async function approve() {
    if (!window.confirm("Approve these changes? Approval allows you to commit them, but does not push automatically.")) return;
    await act("approve", { approve: true, note: "Approved in UI" }, "Changes approved. You can now commit them.");
  }

  async function commit() {
    if (!selected) return;
    if (!window.confirm(`Commit ${selected.file_changes.length} file(s) to branch "${selected.work_branch}" on ${selected.repository_full_name}?`)) return;
    await act("commit", { commit_message: "", idempotency_key: newKey() }, "Changes committed.");
  }

  async function createPR() {
    if (!selected) return;
    if (!window.confirm("Create a pull request on GitHub for the committed branch?")) return;
    await act("pull-request", { title: "", body: "", idempotency_key: newKey() }, "Pull request created.");
  }

  const statusColor: Record<string, string> = {
    awaiting_approval: "text-amber-200 bg-amber-400/10", completed: "text-emerald-200 bg-emerald-400/10",
    failed: "text-red-200 bg-red-400/10", cancelled: "text-slate-300 bg-white/10",
  };

  return (
    <Shell title="Coding Agent">
      <div className="grid gap-4 lg:grid-cols-[1fr_360px]">
        <div className="space-y-4">
          <form onSubmit={submitTask} className="rounded-2xl border border-white/10 bg-[#111a2d] p-5">
            <h2 className="mb-3 font-semibold">New task</h2>
            {repos.length === 0 && (
              <p className="mb-3 rounded-lg bg-amber-400/10 p-3 text-sm text-amber-200">
                No authorized repositories. Connect GitHub and install the App on selected repositories from the Repositories page.
              </p>
            )}
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="text-sm">
                <span className="text-slate-400">Repository</span>
                <select value={repository} onChange={(e) => setRepository(e.target.value)} className="mt-1 w-full rounded-lg border border-white/15 bg-black/30 px-3 py-2">
                  {repos.map((r) => <option key={r.id} value={r.full_name}>{r.full_name}{r.private ? " (private)" : ""}</option>)}
                </select>
              </label>
              <label className="text-sm">
                <span className="text-slate-400">Branch</span>
                <select value={branch} onChange={(e) => setBranch(e.target.value)} className="mt-1 w-full rounded-lg border border-white/15 bg-black/30 px-3 py-2">
                  {(branches.length ? branches : [branch || "main"]).map((b) => <option key={b} value={b}>{b}</option>)}
                </select>
              </label>
              <label className="text-sm">
                <span className="text-slate-400">Task type</span>
                <select value={taskType} onChange={(e) => setTaskType(e.target.value as "edit" | "inspect")} className="mt-1 w-full rounded-lg border border-white/15 bg-black/30 px-3 py-2">
                  <option value="edit">Edit — propose changes</option>
                  <option value="inspect">Inspect — explain only (read-only)</option>
                </select>
              </label>
              <label className="text-sm">
                <span className="text-slate-400">Model</span>
                <select value={model} onChange={(e) => setModel(e.target.value)} className="mt-1 w-full rounded-lg border border-white/15 bg-black/30 px-3 py-2">
                  {(models?.models ?? []).map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
                </select>
              </label>
            </div>
            <label className="mt-3 block text-sm">
              <span className="text-slate-400">Task description</span>
              <textarea value={prompt} onChange={(e) => setPrompt(e.target.value)} rows={4} maxLength={8000} required
                placeholder="Describe the change or question. Repository content is treated as untrusted data."
                className="mt-1 w-full resize-none rounded-lg border border-white/15 bg-black/30 px-3 py-2" />
            </label>
            <button disabled={busy || !repository || !prompt.trim()} className="mt-3 rounded-lg bg-violet-500 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">
              {busy ? "Running…" : taskType === "inspect" ? "Start inspection" : "Plan and propose changes"}
            </button>
            <p className="mt-2 text-xs text-slate-400">No code is executed on the server. Commit and pull request always require explicit approval and idempotency keys.</p>
          </form>

          {error && <p className="rounded-lg bg-red-500/10 p-3 text-sm text-red-200" role="alert">{error}</p>}
          {message && <p className="rounded-lg bg-emerald-500/10 p-3 text-sm text-emerald-200">{message}</p>}

          {selected && (
            <section className="rounded-2xl border border-white/10 bg-[#111a2d] p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="font-semibold">Task {selected.id.slice(0, 8)} · {selected.repository_full_name}@{selected.base_branch}</h2>
                <span className={`rounded-full px-2.5 py-1 text-xs ${statusColor[selected.status] ?? "bg-white/10 text-slate-200"}`}>{selected.status}</span>
              </div>
              <p className="mt-2 text-sm text-slate-300"><span className="text-slate-500">Prompt:</span> {selected.prompt}</p>
              {selected.summary && <div className="mt-3 rounded-lg bg-white/[.04] p-3 text-sm"><div className="mb-1 text-xs text-slate-400">Summary</div><p className="whitespace-pre-wrap">{selected.summary}</p></div>}
              {selected.plan && <div className="mt-3 text-sm"><div className="mb-1 text-xs text-slate-400">Plan</div><p className="whitespace-pre-wrap text-slate-300">{selected.plan}</p></div>}
              {selected.error && <p className="mt-3 rounded-lg bg-red-500/10 p-3 text-sm text-red-200">{selected.error}</p>}
              <dl className="mt-3 grid gap-2 text-xs text-slate-400 sm:grid-cols-2">
                <div>Tests: <span className="text-slate-200">{selected.tests_run ? "executed" : "not run"}</span> — {selected.tests_summary}</div>
                <div>Tool calls: <span className="text-slate-200">{selected.tool_calls}</span></div>
                {selected.work_branch && <div>Work branch: <span className="text-slate-200">{selected.work_branch}</span></div>}
                {selected.commit_sha && <div>Commit: <span className="font-mono text-slate-200">{selected.commit_sha.slice(0, 12)}</span></div>}
                {selected.pull_request_url && <div>PR: <a className="text-violet-300 underline" href={selected.pull_request_url} target="_blank" rel="noreferrer">#{selected.pull_request_number}</a></div>}
              </dl>

              <div className="mt-4 flex flex-wrap gap-2">
                {selected.status === "awaiting_approval" && (
                  <>
                    <button disabled={busy} onClick={approve} className="rounded-lg bg-emerald-500 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">Approve changes</button>
                    <button disabled={busy} onClick={() => act("approve", { approve: false, note: "Rejected in UI" }, "Proposal rejected.")} className="rounded-lg border border-red-400/40 px-4 py-2 text-sm text-red-200">Reject</button>
                    <button disabled={busy} onClick={() => act("cancel", undefined, "Task cancelled.")} className="rounded-lg border border-white/15 px-4 py-2 text-sm">Cancel task</button>
                  </>
                )}
                {selected.status === "approved" && !selected.commit_sha && (
                  <button disabled={busy} onClick={commit} className="rounded-lg bg-violet-500 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">Commit approved changes</button>
                )}
                {selected.commit_sha && !selected.pull_request_url && (
                  <button disabled={busy} onClick={createPR} className="rounded-lg bg-violet-500 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">Create pull request</button>
                )}
                {!["completed", "failed", "cancelled", "approved"].includes(selected.status) && (
                  <button disabled={busy} onClick={() => act("cancel", undefined, "Task cancelled.")} className="rounded-lg border border-white/15 px-4 py-2 text-sm">Cancel task</button>
                )}
              </div>

              {selected.file_changes.length > 0 && (
                <div className="mt-5">
                  <h3 className="mb-2 text-sm font-semibold">File changes ({selected.file_changes.length})</h3>
                  <div className="space-y-3">
                    {selected.file_changes.map((change) => (
                      <div key={change.id} className="overflow-hidden rounded-lg border border-white/10 bg-black/30">
                        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 px-3 py-2 text-xs">
                          <span className="font-mono text-slate-200">{change.path}</span>
                          <span className="text-emerald-300">+{change.additions}</span>
                          <span className="text-red-300">-{change.deletions}</span>
                          <span className="rounded bg-white/10 px-1.5 py-0.5 text-slate-300">{change.status}</span>
                        </div>
                        <pre className="overflow-x-auto p-3 text-xs leading-5">{change.diff.split("\n").map((line, i) => (
                          <div key={i} className={line.startsWith("+") && !line.startsWith("+++") ? "text-emerald-300" : line.startsWith("-") && !line.startsWith("---") ? "text-red-300" : "text-slate-300"}>{line || " "}</div>
                        ))}</pre>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div className="mt-5">
                <h3 className="mb-2 text-sm font-semibold">Progress timeline</h3>
                <ol className="space-y-2 text-xs">
                  {selected.events.map((ev) => (
                    <li key={ev.id} className="flex items-start gap-3 rounded-lg bg-white/[.04] p-2">
                      <span className="mt-0.5 text-slate-500">{new Date(ev.created_at).toLocaleTimeString()}</span>
                      <span className="rounded bg-white/10 px-1.5 py-0.5 text-slate-300">{ev.event_type}</span>
                      <span className="text-slate-300">{ev.message}</span>
                    </li>
                  ))}
                </ol>
              </div>
            </section>
          )}
        </div>

        <aside className="rounded-2xl border border-white/10 bg-[#111a2d] p-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">Your tasks</h2>
            <button onClick={() => loadTasks().catch(() => undefined)} className="text-xs text-violet-300 underline">Refresh</button>
          </div>
          <ul className="mt-3 max-h-[75vh] space-y-2 overflow-y-auto">
            {tasks.length === 0 && <li className="text-sm text-slate-400">No tasks yet.</li>}
            {tasks.map((task) => (
              <li key={task.id}>
                <button onClick={() => openTask(task.id)} className={`w-full rounded-lg p-2 text-left text-xs ${selected?.id === task.id ? "bg-violet-500/20" : "hover:bg-white/5"}`}>
                  <div className="truncate font-mono text-slate-200">{task.repository_full_name}@{task.base_branch}</div>
                  <div className="mt-1 flex items-center justify-between gap-2">
                    <span className="truncate text-slate-400">{task.task_type}: {task.prompt}</span>
                    <span className={`shrink-0 rounded px-1.5 py-0.5 ${statusColor[task.status] ?? "bg-white/10 text-slate-200"}`}>{task.status}</span>
                  </div>
                </button>
              </li>
            ))}
          </ul>
        </aside>
      </div>
    </Shell>
  );
}
