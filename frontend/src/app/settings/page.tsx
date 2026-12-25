"use client";
import { useEffect, useState } from "react";
import Shell from "@/components/Shell";
import { api, authenticatedFetch, AuthUser } from "@/lib/auth";

type Settings = { language: "en" | "bn"; theme: "dark" | "light"; email_notifications: boolean };
type ApiKey = { id: string; name: string; prefix: string; scopes: string; expires_at: string | null; revoked_at: string | null; last_used_at: string | null; rate_limit_per_minute: number; created_at: string };
type Session = { id: string; created_at: string; expires_at: string; is_current: boolean };

export default function SettingsPage() {
  const [profile, setProfile] = useState<AuthUser | null>(null);
  const [displayName, setDisplayName] = useState("");
  const [settings, setSettings] = useState<Settings>({ language: "en", theme: "dark", email_notifications: false });
  const [keys, setKeys] = useState<ApiKey[]>([]);
  const [keysEnabled, setKeysEnabled] = useState(true);
  const [sessions, setSessions] = useState<Session[]>([]);
  const [newKeyName, setNewKeyName] = useState("");
  const [createdKey, setCreatedKey] = useState("");
  const [deletePassword, setDeletePassword] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function loadAll() {
    try {
      const [p, s, sess] = await Promise.all([
        api<AuthUser>("/profile"),
        api<Settings>("/settings"),
        api<Session[]>("/auth/sessions"),
      ]);
      setProfile(p); setDisplayName(p.display_name ?? ""); setSettings(s); setSessions(sess);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load settings");
    }
    try {
      setKeys(await api<ApiKey[]>("/api-keys"));
      setKeysEnabled(true);
    } catch {
      setKeysEnabled(false);
    }
  }

  useEffect(() => { loadAll(); }, []);

  async function saveProfile() {
    setBusy(true); setError(""); setMessage("");
    try {
      const updated = await api<AuthUser>("/profile", { method: "PATCH", body: { display_name: displayName } });
      setProfile(updated); setMessage("Profile saved.");
    } catch (err) { setError(err instanceof Error ? err.message : "Save failed"); } finally { setBusy(false); }
  }

  async function saveSettings() {
    setBusy(true); setError(""); setMessage("");
    try {
      const updated = await api<Settings>("/settings", { method: "PATCH", body: settings });
      setSettings(updated);
      window.localStorage.setItem("opbrain_language", updated.language);
      setMessage("Settings saved.");
    } catch (err) { setError(err instanceof Error ? err.message : "Save failed"); } finally { setBusy(false); }
  }

  async function createKey(event: React.FormEvent) {
    event.preventDefault();
    if (!newKeyName.trim()) return;
    setBusy(true); setError(""); setMessage(""); setCreatedKey("");
    try {
      const created = await api<ApiKey & { plaintext_key: string }>("/api-keys", {
        method: "POST", body: { name: newKeyName.trim(), scopes: ["chat:read", "chat:write"], expires_in_days: 90 },
      });
      setCreatedKey(created.plaintext_key);
      setNewKeyName("");
      setKeys(await api<ApiKey[]>("/api-keys"));
    } catch (err) { setError(err instanceof Error ? err.message : "Unable to create key"); } finally { setBusy(false); }
  }

  async function revokeKey(id: string) {
    if (!window.confirm("Revoke this API key? Requests using it will fail immediately.")) return;
    try {
      await api(`/api-keys/${id}`, { method: "DELETE" });
      setKeys(await api<ApiKey[]>("/api-keys"));
    } catch (err) { setError(err instanceof Error ? err.message : "Revoke failed"); }
  }

  async function revokeSession(id: string) {
    try {
      await api(`/auth/sessions/${id}`, { method: "DELETE" });
      setSessions(await api<Session[]>("/auth/sessions"));
    } catch (err) { setError(err instanceof Error ? err.message : "Session revoke failed"); }
  }

  async function exportAccount() {
    try {
      const data = await authenticatedFetch<Record<string, unknown>>("/account/export");
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url; link.download = "opbrain-account-export.json"; link.click();
      URL.revokeObjectURL(url);
    } catch (err) { setError(err instanceof Error ? err.message : "Export failed"); }
  }

  async function deleteAccount() {
    if (!deletePassword) { setError("Enter your password to delete the account."); return; }
    if (!window.confirm("Delete your account and all chats, tasks and settings? This cannot be undone.")) return;
    setBusy(true); setError("");
    try {
      await api("/account/delete", { method: "POST", body: { password: deletePassword } });
      window.location.href = "/";
    } catch (err) { setError(err instanceof Error ? err.message : "Account deletion failed"); } finally { setBusy(false); }
  }

  return (
    <Shell title="Settings">
      {error && <p className="mb-3 rounded-lg bg-red-500/10 p-3 text-sm text-red-200" role="alert">{error}</p>}
      {message && <p className="mb-3 rounded-lg bg-emerald-500/10 p-3 text-sm text-emerald-200">{message}</p>}
      <div className="grid gap-4 lg:grid-cols-2">
        <section className="rounded-2xl border border-white/10 bg-[#111a2d] p-5">
          <h2 className="font-semibold">Profile</h2>
          <p className="mt-1 text-xs text-slate-400">{profile?.email} · role {profile?.role}</p>
          <label className="mt-4 block text-sm">
            <span className="text-slate-400">Display name</span>
            <input value={displayName} onChange={(e) => setDisplayName(e.target.value)} maxLength={120}
              className="mt-1 w-full rounded-lg border border-white/15 bg-black/30 px-3 py-2" />
          </label>
          <button onClick={saveProfile} disabled={busy} className="mt-3 rounded-lg bg-violet-500 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">Save profile</button>
        </section>

        <section className="rounded-2xl border border-white/10 bg-[#111a2d] p-5">
          <h2 className="font-semibold">Preferences</h2>
          <div className="mt-4 space-y-3 text-sm">
            <label className="block">
              <span className="text-slate-400">Language</span>
              <select value={settings.language} onChange={(e) => setSettings({ ...settings, language: e.target.value as "en" | "bn" })}
                className="mt-1 w-full rounded-lg border border-white/15 bg-black/30 px-3 py-2">
                <option value="en">English</option>
                <option value="bn">বাংলা</option>
              </select>
            </label>
            <label className="block">
              <span className="text-slate-400">Theme</span>
              <select value={settings.theme} onChange={(e) => setSettings({ ...settings, theme: e.target.value as "dark" | "light" })}
                className="mt-1 w-full rounded-lg border border-white/15 bg-black/30 px-3 py-2">
                <option value="dark">Dark</option>
                <option value="light">Light</option>
              </select>
            </label>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={settings.email_notifications} onChange={(e) => setSettings({ ...settings, email_notifications: e.target.checked })} />
              Email notifications (when an email provider is configured)
            </label>
          </div>
          <button onClick={saveSettings} disabled={busy} className="mt-3 rounded-lg bg-violet-500 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">Save preferences</button>
        </section>

        <section className="rounded-2xl border border-white/10 bg-[#111a2d] p-5">
          <h2 className="font-semibold">Active sessions</h2>
          <ul className="mt-3 space-y-2 text-sm">
            {sessions.map((s) => (
              <li key={s.id} className="flex items-center justify-between gap-2 rounded-lg bg-white/[.04] px-3 py-2">
                <div>
                  <div>{new Date(s.created_at).toLocaleString()} {s.is_current && <span className="ml-1 rounded bg-violet-500/20 px-1.5 py-0.5 text-xs text-violet-200">current</span>}</div>
                  <div className="text-xs text-slate-500">expires {new Date(s.expires_at).toLocaleString()}</div>
                </div>
                {!s.is_current && <button onClick={() => revokeSession(s.id)} className="rounded-lg border border-red-400/40 px-3 py-1 text-xs text-red-200">Revoke</button>}
              </li>
            ))}
          </ul>
        </section>

        <section className="rounded-2xl border border-white/10 bg-[#111a2d] p-5">
          <h2 className="font-semibold">Platform API keys</h2>
          {!keysEnabled ? (
            <p className="mt-2 text-sm text-slate-400">User API keys are disabled by server configuration (ENABLE_USER_API_KEYS).</p>
          ) : (
            <>
              <form onSubmit={createKey} className="mt-3 flex gap-2">
                <input value={newKeyName} onChange={(e) => setNewKeyName(e.target.value)} placeholder="Key name" maxLength={120}
                  className="min-w-0 flex-1 rounded-lg border border-white/15 bg-black/30 px-3 py-2 text-sm" />
                <button disabled={busy || !newKeyName.trim()} className="rounded-lg bg-violet-500 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">Create key</button>
              </form>
              {createdKey && (
                <div className="mt-3 rounded-lg bg-amber-400/10 p-3 text-xs">
                  <p className="text-amber-200">Copy this key now. It is shown only once.</p>
                  <code className="mt-1 block break-all rounded bg-black/40 p-2 text-slate-100">{createdKey}</code>
                </div>
              )}
              <ul className="mt-3 space-y-2 text-sm">
                {keys.map((k) => (
                  <li key={k.id} className="flex items-center justify-between gap-2 rounded-lg bg-white/[.04] px-3 py-2">
                    <div>
                      <div>{k.name} <span className="font-mono text-xs text-slate-400">{k.prefix}…</span></div>
                      <div className="text-xs text-slate-500">{k.scopes} · {k.revoked_at ? "revoked" : k.expires_at ? `expires ${new Date(k.expires_at).toLocaleDateString()}` : "no expiry"} · {k.last_used_at ? `last used ${new Date(k.last_used_at).toLocaleString()}` : "never used"}</div>
                    </div>
                    {!k.revoked_at && <button onClick={() => revokeKey(k.id)} className="rounded-lg border border-red-400/40 px-3 py-1 text-xs text-red-200">Revoke</button>}
                  </li>
                ))}
                {keys.length === 0 && <li className="text-slate-400">No API keys yet.</li>}
              </ul>
            </>
          )}
          <p className="mt-3 text-xs text-slate-400">Send keys in the <code>X-API-Key</code> header. Only a hash is stored on the server.</p>
        </section>

        <section className="rounded-2xl border border-white/10 bg-[#111a2d] p-5 lg:col-span-2">
          <h2 className="font-semibold text-red-200">Account data and deletion</h2>
          <div className="mt-3 flex flex-wrap items-end gap-3">
            <button onClick={exportAccount} className="rounded-lg border border-white/15 px-4 py-2 text-sm">Export my data (JSON)</button>
            <label className="text-sm">
              <span className="block text-slate-400">Confirm password to delete</span>
              <input type="password" value={deletePassword} onChange={(e) => setDeletePassword(e.target.value)} autoComplete="current-password"
                className="mt-1 rounded-lg border border-white/15 bg-black/30 px-3 py-2" />
            </label>
            <button onClick={deleteAccount} disabled={busy} className="rounded-lg bg-red-500/80 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">Delete account</button>
          </div>
          <p className="mt-2 text-xs text-slate-400">Deletion removes your chats, tasks, API keys and settings. Exports never include tokens or credentials.</p>
        </section>
      </div>
    </Shell>
  );
}
