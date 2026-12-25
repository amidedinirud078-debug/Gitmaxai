"use client";
import { useEffect, useState } from "react";
import Shell from "@/components/Shell";
import { api } from "@/lib/auth";

type Usage = {
  requests: number;
  input_tokens: number;
  output_tokens: number;
  errors: number;
  avg_latency_ms: number;
  by_model: { model: string; requests: number; input_tokens: number; output_tokens: number; errors: number }[];
};

export default function UsagePage() {
  const [days, setDays] = useState(30);
  const [usage, setUsage] = useState<Usage | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<Usage>(`/usage?days=${days}`).then(setUsage).catch((err) => setError(err instanceof Error ? err.message : "Failed to load usage"));
  }, [days]);

  return (
    <Shell title="Usage">
      {error && <p className="rounded-lg bg-red-500/10 p-3 text-sm text-red-200">{error}</p>}
      <div className="mb-4 flex items-center gap-2 text-sm">
        <span className="text-slate-400">Window:</span>
        {[7, 30, 90].map((d) => (
          <button key={d} onClick={() => setDays(d)}
            className={`rounded-lg px-3 py-1 ${days === d ? "bg-violet-500 text-white" : "border border-white/15"}`}>{d} days</button>
        ))}
      </div>
      {usage && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            {[
              ["Requests", usage.requests],
              ["Input tokens", usage.input_tokens],
              ["Output tokens", usage.output_tokens],
              ["Errors", usage.errors],
              ["Avg latency (ms)", usage.avg_latency_ms],
            ].map(([label, value]) => (
              <div key={String(label)} className="rounded-2xl border border-white/10 bg-[#111a2d] p-4">
                <div className="text-xs text-slate-400">{label}</div>
                <div className="mt-1 text-2xl font-semibold">{String(value)}</div>
              </div>
            ))}
          </div>
          <section className="mt-6 overflow-x-auto rounded-2xl border border-white/10 bg-[#111a2d] p-5">
            <h2 className="mb-3 font-semibold">By model</h2>
            {usage.by_model.length === 0 ? (
              <p className="text-sm text-slate-400">No usage recorded in this period.</p>
            ) : (
              <table className="w-full text-left text-sm">
                <thead className="text-xs uppercase text-slate-400">
                  <tr><th className="pb-2">Model</th><th className="pb-2">Requests</th><th className="pb-2">Input tokens</th><th className="pb-2">Output tokens</th><th className="pb-2">Errors</th></tr>
                </thead>
                <tbody>
                  {usage.by_model.map((row) => (
                    <tr key={row.model} className="border-t border-white/5">
                      <td className="py-2 pr-4">{row.model}</td><td className="py-2 pr-4">{row.requests}</td>
                      <td className="py-2 pr-4">{row.input_tokens}</td><td className="py-2 pr-4">{row.output_tokens}</td>
                      <td className="py-2 pr-4">{row.errors}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>
        </>
      )}
    </Shell>
  );
}
