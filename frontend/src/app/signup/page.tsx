"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { login, signup } from "@/lib/auth";

export default function SignupPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    if (password.length < 12) {
      setError("Password must contain at least 12 characters.");
      return;
    }
    setBusy(true);
    try {
      await signup(email, password);
      await login(email, password);
      router.push("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign up failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center px-5 py-12">
      <Link href="/" className="mb-8 font-bold tracking-wide">◈ OPBRAIN <span className="text-violet-300">AI</span></Link>
      <h1 className="text-3xl font-semibold">Create your account</h1>
      <p className="mt-2 text-sm text-slate-400">New accounts start with the standard user role.</p>
      <form onSubmit={submit} className="mt-8 space-y-4 rounded-2xl border border-white/10 bg-[#111a2d] p-6">
        <label className="block text-sm">
          <span className="text-slate-300">Email</span>
          <input type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)}
            className="mt-1 w-full rounded-lg border border-white/15 bg-black/30 px-3 py-2" />
        </label>
        <label className="block text-sm">
          <span className="text-slate-300">Password (12–128 characters)</span>
          <input type="password" required minLength={12} autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)}
            className="mt-1 w-full rounded-lg border border-white/15 bg-black/30 px-3 py-2" />
        </label>
        {error && <p className="rounded-lg bg-red-500/10 p-3 text-sm text-red-200" role="alert">{error}</p>}
        <button disabled={busy} className="w-full rounded-lg bg-violet-500 px-4 py-2.5 font-semibold text-white disabled:opacity-50">
          {busy ? "Creating account…" : "Sign up"}
        </button>
        <p className="text-center text-sm text-slate-400">Have an account? <Link href="/login" className="text-violet-300 underline">Sign in</Link></p>
      </form>
    </main>
  );
}
