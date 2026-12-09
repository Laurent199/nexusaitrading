"use client";

import { useEffect, useState } from "react";
import { api, getToken } from "@/lib/api";

interface Me {
  id: string;
  email: string;
  full_name: string | null;
  role: string;
}

export default function SettingsClient() {
  const [me, setMe] = useState<Me | null>(null);
  const [fullName, setFullName] = useState("");
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!getToken()) return;
    api<Me>("/users/me")
      .then((u) => {
        setMe(u);
        setFullName(u.full_name ?? "");
      })
      .catch((e) => setError(e.message));
  }, []);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSaved(false);
    try {
      await api("/users/me", {
        method: "PATCH",
        body: JSON.stringify({ full_name: fullName }),
      });
      setSaved(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Save failed");
    }
  };

  return (
    <div className="max-w-md space-y-4">
      <h1 className="text-sm font-semibold uppercase tracking-widest text-nexus-muted">Settings</h1>
      {!me && !error && <p className="text-sm text-nexus-muted">Loading…</p>}
      {error && <p className="text-sm text-bear">{error}</p>}
      {me && (
        <form onSubmit={save} className="space-y-4 rounded border border-nexus-border bg-nexus-panel p-4">
          <div>
            <label className="text-[10px] uppercase tracking-widest text-nexus-muted">Email</label>
            <div className="mt-1 font-mono text-sm text-nexus-text">{me.email}</div>
          </div>
          <div>
            <label className="text-[10px] uppercase tracking-widest text-nexus-muted">Role</label>
            <div className="mt-1 font-mono text-sm text-nexus-text">{me.role}</div>
          </div>
          <div>
            <label className="text-[10px] uppercase tracking-widest text-nexus-muted">Full name</label>
            <input
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="mt-1 w-full rounded border border-nexus-border bg-nexus-bg px-3 py-2 text-sm text-nexus-text outline-none focus:border-nexus-muted"
            />
          </div>
          {saved && <p className="text-xs text-bull">Saved.</p>}
          <button
            type="submit"
            className="w-full rounded bg-nexus-text py-2 text-sm font-semibold text-nexus-bg hover:opacity-90"
          >
            Save
          </button>
        </form>
      )}
      <div className="rounded border border-warn/40 bg-nexus-panel p-4 text-xs text-nexus-muted">
        Risk settings (max risk %, daily loss limit, max open positions,
        confirmation mode) are managed per trading account under Trading →
        account settings.
      </div>
    </div>
  );
}
