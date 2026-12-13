"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useSyncExternalStore } from "react";
import { hasToken, setToken, subscribeToToken } from "@/lib/api";

const NAV = [
  { href: "/dashboard", label: "Dashboard" },
  { href: "/markets", label: "Markets" },
  { href: "/signals", label: "Signals" },
  { href: "/analysis", label: "Analysis" },
  { href: "/trading", label: "Trading" },
  { href: "/performance", label: "Performance" },
  { href: "/settings", label: "Settings" },
  { href: "/pricing", label: "Pricing" },
  { href: "/admin", label: "Admin" },
];

const INSTRUMENTS = ["EUR/USD", "GBP/USD", "XAU/USD"];

export default function Sidebar() {
  const pathname = usePathname();
  const router = useRouter();
  const authed = useSyncExternalStore(subscribeToToken, hasToken, () => false);

  const logout = () => {
    setToken(null);
    router.push("/login");
  };

  return (
    <aside className="hidden h-full w-60 shrink-0 flex-col border-r border-nexus-border bg-nexus-panel/85 backdrop-blur-xl md:flex">
      <div className="border-b border-nexus-border px-4 py-4">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src="/logo.webp" alt="NEXUS Trading Signals" className="h-10 w-auto" />
      </div>

      <nav className="scrollbar-none flex-1 overflow-y-auto px-2 py-3">
        {NAV.map((item) => (
          <Link
            key={item.href}
            href={item.href}
            className={`mb-0.5 flex min-h-11 items-center rounded px-3 py-2 text-sm ${
              pathname.startsWith(item.href)
                ? "bg-gradient-to-r from-indigo-500/20 to-fuchsia-500/20 text-white"
                : "text-nexus-muted hover:bg-white/5 hover:text-nexus-text"
            }`}
          >
            {item.label}
          </Link>
        ))}

        <div className="mt-4 border-t border-nexus-border px-3 pb-1 pt-3 text-[10px] uppercase tracking-widest text-nexus-muted">
          Instruments
        </div>
        {INSTRUMENTS.map((sym) => (
          <Link
            key={sym}
            href={`/markets?symbol=${encodeURIComponent(sym)}`}
            className="flex min-h-10 items-center rounded px-3 py-1.5 font-mono text-xs text-nexus-muted hover:text-nexus-text"
          >
            {sym}
          </Link>
        ))}
      </nav>

      <div className="border-t border-nexus-border p-3">
        {authed ? (
          <button
            onClick={logout}
            className="min-h-11 w-full rounded border border-nexus-border px-3 py-1.5 text-xs text-nexus-muted hover:text-nexus-text"
          >
            Sign out
          </button>
        ) : (
          <Link
            href="/login"
            className="flex min-h-11 items-center justify-center rounded border border-nexus-border px-3 py-1.5 text-xs text-nexus-muted hover:text-nexus-text"
          >
            Sign in
          </Link>
        )}
      </div>
    </aside>
  );
}
