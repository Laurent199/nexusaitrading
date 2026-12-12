"use client";

import { useEffect, useState } from "react";
import { usePathname } from "next/navigation";
import { usePwaInstall } from "@/lib/pwa";

const DISMISSED_KEY = "nexus-install-dismissed";
const PAGE_VIEWS_KEY = "nexus-install-page-views";

export default function PwaInstallButton() {
  const [showInstallDialog, setShowInstallDialog] = useState(false);
  const pwa = usePwaInstall();
  const pathname = usePathname();

  useEffect(() => {
    if (pwa.installed) return;

    try {
      if (window.localStorage.getItem(DISMISSED_KEY) === "true") return;
      const previousViews = Number(window.localStorage.getItem(PAGE_VIEWS_KEY) ?? 0);
      const pageViews = (Number.isFinite(previousViews) ? previousViews : 0) + 1;
      window.localStorage.setItem(PAGE_VIEWS_KEY, String(pageViews));
      const delay = pageViews >= 2 ? 3000 : 30000;
      const timer = window.setTimeout(() => setShowInstallDialog(true), delay);
      return () => window.clearTimeout(timer);
    } catch {
      const timer = window.setTimeout(() => setShowInstallDialog(true), 30000);
      return () => window.clearTimeout(timer);
    }
  }, [pathname, pwa.installed]);

  useEffect(() => {
    if (!showInstallDialog) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setShowInstallDialog(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [showInstallDialog]);

  const dismiss = () => {
    try {
      window.localStorage.setItem(DISMISSED_KEY, "true");
    } catch {
      // The dialog can still be dismissed when storage is unavailable.
    }
    setShowInstallDialog(false);
  };

  const install = async () => {
    try {
      await pwa.install();
      setShowInstallDialog(false);
    } catch {
      setShowInstallDialog(false);
    }
  };

  return (
    <>
      {!pwa.installed ? (
        <button
          onClick={() => setShowInstallDialog(true)}
          aria-label="Install NEXUS app"
          className="min-h-11 rounded border border-bull/50 bg-bull/10 px-3 text-[10px] font-semibold uppercase tracking-widest text-bull transition hover:bg-bull/20"
        >
          Install App
        </button>
      ) : (
        <span className="rounded border border-bull/40 px-2 py-0.5 text-[10px] uppercase tracking-widest text-bull">
          Installed
        </span>
      )}

      {showInstallDialog && !pwa.installed && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
          onClick={dismiss}
        >
          <section
            role="dialog"
            aria-modal="true"
            aria-labelledby="install-title"
            className="w-full max-w-sm rounded-lg border border-nexus-border bg-nexus-panel p-5 shadow-2xl"
            onClick={(event) => event.stopPropagation()}
          >
            <h2 id="install-title" className="text-base font-semibold text-nexus-text">
              Install Nexus App
            </h2>
            {pwa.isIOS ? (
              <ol className="mt-3 list-decimal space-y-1.5 pl-5 text-xs text-nexus-muted">
                <li>In Safari, tap the Share icon at the bottom of the screen</li>
                <li>Select <strong className="text-nexus-text">Add to Home Screen</strong></li>
                <li>Tap <strong className="text-nexus-text">Add</strong></li>
              </ol>
            ) : pwa.isAndroid ? (
              <ol className="mt-3 list-decimal space-y-1.5 pl-5 text-xs text-nexus-muted">
                <li>Open the browser menu</li>
                <li>
                  Select <strong className="text-nexus-text">Install app</strong> or{" "}
                  <strong className="text-nexus-text">Add to Home screen</strong>
                </li>
                <li>Confirm to add NEXUS to your device</li>
              </ol>
            ) : (
              <ol className="mt-3 list-decimal space-y-1.5 pl-5 text-xs text-nexus-muted">
                <li>In Chrome or Edge, select the install icon in the address bar or open the browser menu</li>
                <li>Select <strong className="text-nexus-text">Install NEXUS</strong></li>
                <li>Confirm to open NEXUS in its own app window</li>
              </ol>
            )}
            <p className="mt-4 text-xs leading-5 text-nexus-muted">
              Install directly from this website. No app store download is needed.
            </p>
            <div className="mt-5 flex gap-2">
              {pwa.canInstall && (
                <button
                  onClick={() => void install()}
                  className="min-h-11 flex-1 rounded bg-bull px-4 text-sm font-semibold text-white transition hover:bg-bull/90"
                >
                  Install
                </button>
              )}
              <button
                onClick={dismiss}
                className="min-h-11 flex-1 rounded border border-nexus-border px-4 text-sm text-nexus-text transition hover:border-bull"
              >
                Not Now
              </button>
            </div>
          </section>
        </div>
      )}
    </>
  );
}