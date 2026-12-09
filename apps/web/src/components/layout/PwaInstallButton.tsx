"use client";

import { useState } from "react";
import { usePwaInstall } from "@/lib/pwa";

export default function PwaInstallButton() {
  const [showInstallHelp, setShowInstallHelp] = useState(false);
  const pwa = usePwaInstall();

  const onInstallClick = () => {
    if (!pwa.canInstall) {
      setShowInstallHelp(true);
      return;
    }
    pwa.install().catch(() => setShowInstallHelp(true));
  };

  return (
    <>
      {!pwa.installed ? (
        <button
          onClick={onInstallClick}
          aria-label="Install NEXUS app"
          className="rounded border border-bull/50 bg-bull/10 px-2.5 py-1 text-[10px] font-semibold uppercase tracking-widest text-bull transition hover:bg-bull/20"
        >
          Install App
        </button>
      ) : (
        <span className="rounded border border-bull/40 px-2 py-0.5 text-[10px] uppercase tracking-widest text-bull">
          Installed
        </span>
      )}

      {showInstallHelp && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
          onClick={() => setShowInstallHelp(false)}
        >
          <section
            role="dialog"
            aria-modal="true"
            aria-labelledby="install-title"
            className="w-full max-w-sm rounded-lg border border-nexus-border bg-nexus-panel p-5 shadow-2xl"
            onClick={(event) => event.stopPropagation()}
          >
            <h2 id="install-title" className="text-sm font-semibold text-nexus-text">
              Install NEXUS
            </h2>
            {pwa.isIOS ? (
              <ol className="mt-3 list-decimal space-y-1.5 pl-5 text-xs text-nexus-muted">
                <li>Open this page in Safari and tap the Share button</li>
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
            <p className="mt-3 text-xs text-nexus-muted">
              Installs directly from this website; no app store download is needed.
            </p>
            <button
              onClick={() => setShowInstallHelp(false)}
              className="mt-4 w-full rounded border border-nexus-border px-3 py-1.5 text-xs text-nexus-text hover:border-bull"
            >
              Close
            </button>
          </section>
        </div>
      )}
    </>
  );
}