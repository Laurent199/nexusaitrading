"use client";

import { useEffect, useState } from "react";
import { api, getToken } from "@/lib/api";

interface Overview {
  instruments: number;
  data_sources: { name: string; type: string; enabled: boolean }[];
  ai_models: { name: string; version: string; status: string }[];
}

export default function AdminClient() {
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!getToken()) {
      setError("Sign in required");
      return;
    }
    api<Overview>("/admin/overview")
      .then(setData)
      .catch((e) => setError(e.message));
  }, []);

  if (error) return <p className="text-sm text-bear">{error}</p>;
  if (!data) return <p className="text-sm text-nexus-muted">Loading…</p>;

  return (
    <div className="space-y-4">
      <h1 className="text-sm font-semibold uppercase tracking-widest text-nexus-muted">Admin</h1>
      <div className="grid gap-4 sm:grid-cols-3">
        <div className="rounded border border-nexus-border bg-nexus-panel p-4">
          <div className="text-[10px] uppercase tracking-widest text-nexus-muted">Instruments</div>
          <div className="mt-1 font-mono text-2xl">{data.instruments}</div>
        </div>
        <div className="rounded border border-nexus-border bg-nexus-panel p-4">
          <div className="text-[10px] uppercase tracking-widest text-nexus-muted">Data Sources</div>
          <ul className="mt-1 space-y-1 text-sm">
            {data.data_sources.map((s) => (
              <li key={s.name} className="font-mono text-xs">
                {s.name} <span className="text-nexus-muted">({s.type})</span>{" "}
                <span className={s.enabled ? "text-bull" : "text-bear"}>
                  {s.enabled ? "on" : "off"}
                </span>
              </li>
            ))}
          </ul>
        </div>
        <div className="rounded border border-nexus-border bg-nexus-panel p-4">
          <div className="text-[10px] uppercase tracking-widest text-nexus-muted">AI Models</div>
          {data.ai_models.length === 0 ? (
            <p className="mt-1 text-xs text-nexus-muted">None registered yet.</p>
          ) : (
            <ul className="mt-1 space-y-1 text-sm">
              {data.ai_models.map((m) => (
                <li key={m.name + m.version} className="font-mono text-xs">
                  {m.name} v{m.version} <span className="text-nexus-muted">({m.status})</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}
