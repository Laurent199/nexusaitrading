"use client";

import { useEffect, useState } from "react";
import { usePwaInstall } from "@/lib/pwa";

interface Health {
  status: string;
  trading_enabled: boolean;
}

export default function Topbar() {
  const [health, setHealth] = useState<Health | null>(null);
  const [clock, setClock] = useState<string>("");
  const [showIosHint, setShowIosHint] = useState(false);
  const pwa = usePwaInstall();

  useEffect(() => {
    const base = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
    fetch(`${base}/health`)
      .then((r) => r.json())
      .then(setHealth)
      .catch(() => setHealth(null));
    const tick = () =>
      setClock(new Date().toUTCString().slice(17, 25) + " UTC");
    tick();
    const id = setInterval(tick, 1000);
    return () => clearInterval(id);
  }, []);

  const onInstallClick = () => {
    if (pwa.isIOS && !pwa.installed) {
      setShowIosHint(true);
      return;
    }
    pwa.install();
  };

  return (
    <header className="flex h-12 items-center justify-between border-b border-nexus-border bg-nexus-panel px-4">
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
        {!pwa.installed && pwa.canInstall && (
          <button
            onClick={onInstallClick}
            className="rounded border border-bull/50 bg-bull/10 px-2.5 py-1 text-[10px] font-semibold uppercase tracking-widest text-bull transition hover:bg-bull/20"
          >
            ⬇ Install App
          </button>
        )}
        {pwa.installed && (
          <span className="rounded border border-bull/40 px-2 py-0.5 text-[10px] uppercase tracking-widest text-bull">
            Installed
          </span>
        )}
      </div>

      {showIosHint && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
          <div className="w-full max-w-sm rounded-lg border border-nexus-border bg-nexus-panel p-5 shadow-2xl">
            <div className="text-sm font-semibold text-nexus-text">Install NEXUS</div>
            <ol className="mt-3 list-decimal space-y-1.5 pl-5 text-xs text-nexus-muted">
              <li>Tap the <strong className="text-nexus-text">Share</strong> button in Safari</li>
              <li>Select <strong className="text-nexus-text">“Add to Home Screen”</strong></li>
              <li>Tap <strong className="text-nexus-text">Add</strong> — NEXUS launches like a native app</li>
            </ol>
            <button
              onClick={() => setShowIosHint(false)}
              className="mt-4 w-full rounded border border-nexus-border px-3 py-1.5 text-xs text-nexus-text hover:border-bull"
            >
              Got it
            </button>
          </div>
        </div>
      )}
    </header>
  );
}
