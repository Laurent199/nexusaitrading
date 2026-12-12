/* NEXUS Trading Signals — minimal service worker.
 * Caches the app shell for offline launch; API/WS traffic always goes
 * to the network (market data must never be served stale). */
const CACHE = "nexus-shell-v3";
const SHELL = [
  "/",
  "/dashboard",
  "/manifest.json",
  "/manifest.webmanifest",
  "/logo.webp",
  "/icons/favicon-16.png",
  "/icons/favicon-32.png",
  "/icons/apple-touch-icon.png",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/icons/icon-maskable-512.png",
];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))),
    ).then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (url.pathname.startsWith("/api/")) {
    if (e.request.method !== "GET") return;
    e.respondWith(
      fetch(e.request).catch(
        () =>
          new Response(JSON.stringify({ detail: "Network unavailable" }), {
            status: 503,
            headers: { "Content-Type": "application/json" },
          }),
      ),
    );
    return;
  }

  if (
    url.origin !== location.origin ||
    url.pathname.startsWith("/ws") ||
    e.request.method !== "GET"
  ) {
    return;
  }

  e.respondWith(
    caches.match(e.request).then((hit) => {
      const net = fetch(e.request).then((res) => {
        if (res.ok) {
          const clone = res.clone();
          caches.open(CACHE).then((c) => c.put(e.request, clone));
        }
        return res;
      }).catch(async () => hit || await caches.match("/"));
      return hit || net;
    }),
  );
});
