"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { login } from "@/lib/auth";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      await login(email, password);
      router.push("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign in failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center px-5 py-12">
      <Link href="/" className="mb-8 font-bold tracking-wide">◈ OPBRAIN <span className="text-violet-300">AI</span></Link>
      <h1 className="text-3xl font-semibold">Sign in</h1>
      <p className="mt-2 text-sm text-slate-400">Use your account to open the workspace.</p>
      <form onSubmit={submit} className="mt-8 space-y-4 rounded-2xl border border-white/10 bg-[#111a2d] p-6">
        <label className="block text-sm">
          <span className="text-slate-300">Email</span>
          <input type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)}
            className="mt-1 w-full rounded-lg border border-white/15 bg-black/30 px-3 py-2" />
        </label>
        <label className="block text-sm">
          <span className="text-slate-300">Password</span>
          <input type="password" required autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)}
            className="mt-1 w-full rounded-lg border border-white/15 bg-black/30 px-3 py-2" />
        </label>
        {error && <p className="rounded-lg bg-red-500/10 p-3 text-sm text-red-200" role="alert">{error}</p>}
        <button disabled={busy} className="w-full rounded-lg bg-violet-500 px-4 py-2.5 font-semibold text-white disabled:opacity-50">
          {busy ? "Signing in…" : "Sign in"}
        </button>
        <p className="text-center text-sm text-slate-400">No account? <Link href="/signup" className="text-violet-300 underline">Sign up</Link></p>
      </form>
    </main>
  );
}
