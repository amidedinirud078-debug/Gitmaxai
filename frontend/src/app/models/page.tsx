"use client";
import { useEffect, useState } from "react";
import Shell from "@/components/Shell";
import { api } from "@/lib/auth";

type Models = {
  models: { id: string; label: string; provider: string; is_default: boolean }[];
  default_model: string;
  provider_configured: boolean;
  provider: string;
};

export default function ModelsPage() {
  const [data, setData] = useState<Models | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<Models>("/models").then(setData).catch((err) => setError(err instanceof Error ? err.message : "Failed to load models"));
  }, []);

  return (
    <Shell title="Models">
      {error && <p className="rounded-lg bg-red-500/10 p-3 text-sm text-red-200">{error}</p>}
      {data && (
        <div className="space-y-5">
          <section className="rounded-2xl border border-white/10 bg-[#111a2d] p-5 text-sm">
            <p><span className="text-slate-400">Provider:</span> {data.provider}</p>
            <p className="mt-1"><span className="text-slate-400">Status:</span>{" "}
              <span className={data.provider_configured ? "text-emerald-300" : "text-amber-300"}>
                {data.provider_configured ? "Configured" : "Not configured on the server"}
              </span>
            </p>
            <p className="mt-1"><span className="text-slate-400">Default model:</span> {data.default_model || "none"}</p>
            <p className="mt-3 text-xs text-slate-400">Model list, endpoint and API key are configured only in server environment variables. The browser never receives provider secrets.</p>
          </section>
          <section className="rounded-2xl border border-white/10 bg-[#111a2d] p-5">
            <h2 className="mb-3 font-semibold">Allowed models</h2>
            {data.models.length === 0 ? (
              <p className="text-sm text-slate-400">No models configured. Set AI_GATEWAY_MODEL and AI_GATEWAY_API_KEY on the server.</p>
            ) : (
              <ul className="space-y-2">
                {data.models.map((m) => (
                  <li key={m.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-white/[.04] px-3 py-2 text-sm">
                    <span><span className="font-medium">{m.label}</span> <span className="text-slate-500">({m.id})</span></span>
                    {m.is_default && <span className="rounded-full bg-violet-500/20 px-2 py-0.5 text-xs text-violet-200">default</span>}
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      )}
    </Shell>
  );
}
