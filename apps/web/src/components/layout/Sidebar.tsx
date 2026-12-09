"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { getToken, setToken } from "@/lib/api";

const NAV = [
  { href: "/dashboard", label: "Dashboard" },
  { href: "/markets", label: "Markets" },
  { href: "/signals", label: "Signals" },
  { href: "/analysis", label: "Analysis" },
  { href: "/trading", label: "Trading" },
  { href: "/performance", label: "Performance" },
  { href: "/settings", label: "Settings" },
  { href: "/admin", label: "Admin" },
];

const INSTRUMENTS = ["EUR/USD", "GBP/USD", "XAU/USD"];

export default function Sidebar() {
  const pathname = usePathname();
  const router = useRouter();
  const [authed, setAuthed] = useState<boolean | null>(null);

  useEffect(() => {
    setAuthed(Boolean(getToken()));
  }, [pathname]);

  const logout = () => {
    setToken(null);
    router.push("/login");
  };

  return (
    <aside className="flex h-full w-60 flex-col border-r border-nexus-border bg-nexus-panel">
      <div className="flex items-center gap-3 border-b border-nexus-border px-4 py-4">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src="/icons/icon-192.png" alt="NEXUS" className="h-9 w-9 rounded-lg" />
        <div>
          <div className="text-lg font-bold tracking-widest text-nexus-text">NEXUS</div>
          <div className="text-[10px] uppercase tracking-[0.2em] text-nexus-muted">
            Institutional Market Intelligence
          </div>
        </div>
      </div>

      <nav className="flex-1 overflow-y-auto px-2 py-3">
        {NAV.map((item) => (
          <Link
            key={item.href}
            href={item.href}
            className={`mb-0.5 block rounded px-3 py-2 text-sm ${
              pathname.startsWith(item.href)
                ? "bg-nexus-border/60 text-nexus-text"
                : "text-nexus-muted hover:bg-nexus-border/30 hover:text-nexus-text"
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
            className="block rounded px-3 py-1.5 font-mono text-xs text-nexus-muted hover:text-nexus-text"
          >
            {sym}
          </Link>
        ))}
      </nav>

      <div className="border-t border-nexus-border p-3">
        {authed ? (
          <button
            onClick={logout}
            className="w-full rounded border border-nexus-border px-3 py-1.5 text-xs text-nexus-muted hover:text-nexus-text"
          >
            Sign out
          </button>
        ) : (
          <Link
            href="/login"
            className="block rounded border border-nexus-border px-3 py-1.5 text-center text-xs text-nexus-muted hover:text-nexus-text"
          >
            Sign in
          </Link>
        )}
      </div>
    </aside>
  );
}
