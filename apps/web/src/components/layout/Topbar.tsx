"use client";

import { useEffect, useState } from "react";
import PwaInstallButton from "./PwaInstallButton";

interface Health {
  status: string;
  trading_enabled: boolean;
}

export default function Topbar() {
  const [health, setHealth] = useState<Health | null>(null);
  const [clock, setClock] = useState<string>("");

  useEffect(() => {
    const apiBase =
      process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";
    fetch(new URL("/health", apiBase))
      .then((r) => r.json())
      .then(setHealth)
      .catch(() => setHealth(null));
    const tick = () =>
      setClock(new Date().toUTCString().slice(17, 25) + " UTC");
    tick();
    const id = setInterval(tick, 1000);
    return () => clearInterval(id);
  }, []);

  return (
    <header className="flex min-h-12 items-center justify-between border-b border-nexus-border bg-nexus-panel/80 px-3 pt-[env(safe-area-inset-top)] backdrop-blur-xl sm:px-4">
      <div className="flex items-center gap-4 text-xs text-nexus-muted">
        <span className="flex items-center gap-1.5">
          <span
            className={`inline-block h-2 w-2 rounded-full ${
              health ? "bg-bull" : "bg-bear"
            }`}
          />
          {health ? "API connected" : "API offline"}
        </span>
        <span className="hidden sm:inline">
          Automation: {health?.trading_enabled ? "ENABLED" : "DISABLED"}
        </span>
      </div>
      <div className="flex items-center gap-4">
        <span className="font-mono text-xs text-nexus-muted">{clock}</span>
        <span className="hidden rounded border border-nexus-border px-2 py-0.5 text-[10px] uppercase tracking-widest text-nexus-muted sm:inline">
          Forex · XAU/USD
        </span>
        <PwaInstallButton />
      </div>
    </header>
  );
}
