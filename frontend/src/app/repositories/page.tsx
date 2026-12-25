"use client";
import { useCallback, useEffect, useState } from "react";
import Shell from "@/components/Shell";
import { api } from "@/lib/auth";

type Status = { configured: boolean; connected: boolean; account_login: string | null; installation_id: number | null; repository_count: number };
type Repo = { id: string; full_name: string; default_branch: string; private: boolean; description: string | null; permissions: string };
type TreeEntry = { path: string; type: string; size: number; sha: string };
type PullRequest = { number: number; title: string; state: string; url: string; head: string };

export default function RepositoriesPage() {
  const [status, setStatus] = useState<Status | null>(null);
  const [repos, setRepos] = useState<Repo[]>([]);
  const [search, setSearch] = useState("");
  const [selectedRepo, setSelectedRepo] = useState("");
  const [branches, setBranches] = useState<string[]>([]);
  const [branch, setBranch] = useState("");
  const [tree, setTree] = useState<TreeEntry[]>([]);
  const [file, setFile] = useState<{ path: string; content: string } | null>(null);
  const [pulls, setPulls] = useState<PullRequest[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const loadStatusAndRepos = useCallback(async () => {
    try {
      const [s, r] = await Promise.all([
        api<Status>("/integrations/github/status"),
        api<Repo[]>(`/github/repositories${search.trim() ? `?q=${encodeURIComponent(search.trim())}` : ""}`),
      ]);
      setStatus(s); setRepos(r);
      if (r.length > 0 && !selectedRepo) setSelectedRepo(r[0].full_name);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load GitHub data");
    }
  }, [search, selectedRepo]);

  useEffect(() => { loadStatusAndRepos(); }, [loadStatusAndRepos]);

  useEffect(() => {
    if (!selectedRepo) return;
    const [owner, repo] = selectedRepo.split("/");
    setFile(null); setTree([]); setPulls([]);
    const info = repos.find((r) => r.full_name === selectedRepo);
    const initialBranch = info?.default_branch || "main";
    setBranch(initialBranch);
    api<{ name: string }[]>(`/github/repositories/${owner}/${repo}/branches`)
      .then((list) => { const names = list.map((b) => b.name); setBranches(names); if (!names.includes(initialBranch) && names[0]) setBranch(names[0]); })
      .catch(() => setBranches([initialBranch]));
  }, [selectedRepo, repos]);

  useEffect(() => {
    if (!selectedRepo || !branch) return;
    const [owner, repo] = selectedRepo.split("/");
    api<{ entries: TreeEntry[] }>(`/github/repositories/${owner}/${repo}/tree?branch=${encodeURIComponent(branch)}`)
      .then((data) => setTree(data.entries.filter((e) => e.type === "blob")))
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load tree"));
  }, [selectedRepo, branch]);

  async function connect() {
    setBusy(true); setError(""); setNotice("");
    try {
      const data = await api<{ authorization_url: string }>("/integrations/github/connect");
      const popup = window.open(data.authorization_url, "_blank", "noopener,noreferrer");
      setNotice(popup ? "Complete the GitHub App installation in the new tab. Then press “I finished installing”." : "Popup was blocked. Open this URL in a new tab, then press “I finished installing”: " + data.authorization_url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to start GitHub connection");
    } finally { setBusy(false); }
  }

  async function sync() {
    setBusy(true); setError(""); setNotice("");
    try {
      const s = await api<Status>("/integrations/github/sync", { method: "POST" });
      setStatus(s);
      setNotice(s.connected ? `Connected to ${s.account_login} with ${s.repository_count} authorized repositories.` : "No GitHub installation is connected yet. Complete the installation first.");
      await loadStatusAndRepos();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sync failed. Complete the GitHub installation, then try again.");
    } finally { setBusy(false); }
  }

  async function disconnect() {
    if (!window.confirm("Disconnect GitHub? This deletes the stored credential and repository list. The App installation itself is managed on GitHub.")) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await api("/integrations/github/disconnect", { method: "POST" });
      setStatus({ configured: status?.configured ?? true, connected: false, account_login: null, installation_id: null, repository_count: 0 });
      setRepos([]); setSelectedRepo(""); setTree([]); setFile(null); setPulls([]);
      setNotice("GitHub disconnected.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Disconnect failed");
    } finally { setBusy(false); }
  }

  async function openFile(path: string, ref: string) {
    if (!selectedRepo) return;
    const [owner, repo] = selectedRepo.split("/");
    try {
      const data = await api<{ path: string; content: string; size: number }>(`/github/repositories/${owner}/${repo}/file?path=${encodeURIComponent(path)}&ref=${encodeURIComponent(ref)}`);
      setFile({ path: data.path, content: data.content });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to read file");
    }
  }

  async function loadPulls() {
    if (!selectedRepo) return;
    const [owner, repo] = selectedRepo.split("/");
    try {
      setPulls(await api<PullRequest[]>(`/github/repositories/${owner}/${repo}/pulls`));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load pull requests");
    }
  }

  return (
    <Shell title="GitHub Repositories">
      {error && <p className="mb-3 rounded-lg bg-red-500/10 p-3 text-sm text-red-200" role="alert">{error}</p>}
      {notice && <p className="mb-3 rounded-lg bg-violet-500/10 p-3 text-sm text-violet-100">{notice}</p>}
      <section className="rounded-2xl border border-white/10 bg-[#111a2d] p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="text-sm">
            <h2 className="font-semibold">GitHub App connection</h2>
            {status ? (
              <p className="mt-1 text-slate-400">
                {status.connected
                  ? <>Connected as <span className="text-slate-200">{status.account_login}</span> · installation {status.installation_id} · {status.repository_count} repositories</>
                  : status.configured ? "Not connected. Install the GitHub App on selected repositories only." : "GitHub App is not configured on the server. Set GITHUB_APP_ID, GITHUB_APP_SLUG and GITHUB_PRIVATE_KEY."}
              </p>
            ) : <p className="mt-1 text-slate-400">Loading…</p>}
          </div>
          <div className="flex flex-wrap gap-2">
            {!status?.connected && (
              <button onClick={connect} disabled={busy || !status?.configured} className="rounded-lg bg-violet-500 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">Connect GitHub</button>
            )}
            {status?.connected && <button onClick={sync} disabled={busy} className="rounded-lg border border-white/15 px-4 py-2 text-sm">Refresh repositories</button>}
            <button onClick={sync} disabled={busy} className="rounded-lg border border-white/15 px-4 py-2 text-sm">I finished installing</button>
            {status?.connected && <button onClick={disconnect} disabled={busy} className="rounded-lg border border-red-400/40 px-4 py-2 text-sm text-red-200">Disconnect</button>}
          </div>
        </div>
        <p className="mt-3 text-xs text-slate-400">Only repositories selected during App installation are listed. The server stores an encrypted token reference, never the raw token in the browser.</p>
      </section>

      {status?.connected && (
        <div className="mt-4 grid gap-4 lg:grid-cols-[300px_1fr]">
          <aside className="rounded-2xl border border-white/10 bg-[#111a2d] p-4">
            <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Filter repositories" aria-label="Filter repositories"
              className="mb-3 w-full rounded-lg border border-white/15 bg-black/30 px-3 py-2 text-sm" />
            <ul className="max-h-[65vh] space-y-1 overflow-y-auto">
              {repos.length === 0 && <li className="text-sm text-slate-400">No repositories authorized. Install the App on selected repositories and refresh.</li>}
              {repos.map((r) => (
                <li key={r.id}>
                  <button onClick={() => setSelectedRepo(r.full_name)} className={`w-full rounded-lg px-2 py-2 text-left text-sm ${selectedRepo === r.full_name ? "bg-violet-500/20" : "hover:bg-white/5"}`}>
                    <span className="block truncate">{r.full_name}</span>
                    <span className="text-xs text-slate-500">{r.private ? "private" : "public"} · {r.permissions || "permissions limited"}</span>
                  </button>
                </li>
              ))}
            </ul>
          </aside>
          <section className="min-w-0 space-y-4">
            <div className="rounded-2xl border border-white/10 bg-[#111a2d] p-4">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-sm">{selectedRepo || "Select a repository"}</span>
                <label className="ml-auto text-xs text-slate-400">Branch
                  <select value={branch} onChange={(e) => setBranch(e.target.value)} className="ml-2 rounded-lg border border-white/15 bg-black/30 px-2 py-1 text-sm">
                    {(branches.length ? branches : [branch || "main"]).map((b) => <option key={b} value={b}>{b}</option>)}
                  </select>
                </label>
                <button onClick={loadPulls} className="rounded-lg border border-white/15 px-3 py-1 text-xs">Show pull requests</button>
              </div>
              <div className="mt-3 grid gap-3 lg:grid-cols-[260px_1fr]">
                <ul className="max-h-[50vh] space-y-1 overflow-y-auto text-sm">
                  {tree.length === 0 && <li className="text-slate-400">No files loaded.</li>}
                  {tree.map((entry) => (
                    <li key={entry.path}>
                      <button onClick={() => openFile(entry.path, branch)} className="block w-full truncate rounded px-2 py-1 text-left text-slate-300 hover:bg-white/5" title={entry.path}>{entry.path}</button>
                    </li>
                  ))}
                </ul>
                <div className="min-w-0 rounded-lg border border-white/10 bg-black/30">
                  {file ? (
                    <>
                      <div className="flex items-center justify-between border-b border-white/10 px-3 py-2 text-xs">
                        <span className="truncate font-mono text-slate-200">{file.path}</span>
                        <button onClick={() => navigator.clipboard?.writeText(file.content)} className="rounded px-2 py-0.5 hover:bg-white/10">Copy</button>
                      </div>
                      <pre className="max-h-[50vh] overflow-auto p-3 text-xs leading-5"><code>{file.content}</code></pre>
                    </>
                  ) : <p className="p-4 text-sm text-slate-400">Select a file to read its contents. Secret and credential paths are blocked.</p>}
                </div>
              </div>
              {pulls.length > 0 && (
                <div className="mt-3">
                  <h3 className="mb-1 text-xs font-semibold text-slate-300">Open pull requests</h3>
                  <ul className="space-y-1 text-sm">
                    {pulls.map((pr) => (
                      <li key={pr.number}><a href={pr.url} target="_blank" rel="noreferrer" className="text-violet-300 underline">#{pr.number} {pr.title}</a> <span className="text-xs text-slate-500">({pr.head})</span></li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          </section>
        </div>
      )}
    </Shell>
  );
}
