"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, useSyncExternalStore } from "react";
import { hasToken, setToken, subscribeToToken } from "@/lib/api";

const TABS = [
  { href: "/dashboard", label: "Home" },
  { href: "/markets", label: "Markets" },
  { href: "/signals", label: "Signals" },
  { href: "/trading", label: "Trading" },
];

const MORE_LINKS = [
  { href: "/analysis", label: "Analysis" },
  { href: "/performance", label: "Performance" },
  { href: "/settings", label: "Settings" },
  { href: "/admin", label: "Admin" },
];

export default function MobileNav() {
  const pathname = usePathname();
  const router = useRouter();
  const [moreOpen, setMoreOpen] = useState(false);
  const authed = useSyncExternalStore(subscribeToToken, hasToken, () => false);

  const signOut = () => {
    setToken(null);
    setMoreOpen(false);
    router.push("/login");
  };

  return (
    <>
      {moreOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/55 md:hidden"
          onClick={() => setMoreOpen(false)}
        >
          <section
            role="dialog"
            aria-modal="true"
            aria-label="More navigation"
            className="absolute inset-x-3 bottom-[calc(5rem+env(safe-area-inset-bottom))] rounded-lg border border-nexus-border bg-nexus-panel/95 p-2 shadow-2xl backdrop-blur-xl"
            onClick={(event) => event.stopPropagation()}
          >
            <nav className="grid grid-cols-2 gap-1" aria-label="More pages">
              {MORE_LINKS.map((item) => (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={() => setMoreOpen(false)}
                  aria-current={pathname.startsWith(item.href) ? "page" : undefined}
                  className={`flex min-h-11 items-center rounded px-3 text-sm ${
                    pathname.startsWith(item.href)
                      ? "bg-nexus-border text-nexus-text"
                      : "text-nexus-muted hover:bg-nexus-border/40 hover:text-nexus-text"
                  }`}
                >
                  {item.label}
                </Link>
              ))}
            </nav>
            <div className="mt-2 border-t border-nexus-border pt-2">
              {authed ? (
                <button
                  onClick={signOut}
                  className="min-h-11 w-full rounded px-3 text-left text-sm text-nexus-muted hover:bg-nexus-border/40 hover:text-nexus-text"
                >
                  Sign out
                </button>
              ) : (
                <Link
                  href="/login"
                  onClick={() => setMoreOpen(false)}
                  className="flex min-h-11 items-center rounded px-3 text-sm text-nexus-muted hover:bg-nexus-border/40 hover:text-nexus-text"
                >
                  Sign in
                </Link>
              )}
            </div>
          </section>
        </div>
      )}

      <nav
        aria-label="Primary navigation"
        className="mobile-tabbar fixed inset-x-0 bottom-0 z-50 grid grid-cols-5 border-t border-nexus-border bg-nexus-panel/95 backdrop-blur md:hidden"
      >
        {TABS.map((item) => {
          const active = pathname.startsWith(item.href);
          return (
            <Link
              key={item.href}
              href={item.href}
              aria-current={active ? "page" : undefined}
              className={`flex min-h-14 flex-col items-center justify-center px-1 text-[11px] ${
                active ? "text-bull" : "text-nexus-muted"
              }`}
            >
              <span className="mb-0.5 h-1 w-5 rounded-full" aria-hidden="true">
                {active && <span className="block h-full rounded-full bg-bull" />}
              </span>
              {item.label}
            </Link>
          );
        })}
        <button
          type="button"
          aria-expanded={moreOpen}
          aria-haspopup="dialog"
          onClick={() => setMoreOpen((open) => !open)}
          className={`flex min-h-14 flex-col items-center justify-center px-1 text-[11px] ${
            moreOpen || MORE_LINKS.some((item) => pathname.startsWith(item.href))
              ? "text-bull"
              : "text-nexus-muted"
          }`}
        >
          <span className="mb-0.5 h-1 w-5 rounded-full" aria-hidden="true">
            {(moreOpen || MORE_LINKS.some((item) => pathname.startsWith(item.href))) && (
              <span className="block h-full rounded-full bg-bull" />
            )}
          </span>
          More
        </button>
      </nav>
    </>
  );
}