"client";

import { useEffect, useRef, useState } from "react";
import { getToken } from "./api";

const WS_BASE =
  (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1").replace(
    /^http/,
    "ws",
  ).replace(/\/api\/v1$/, "");

/**
 * Subscribe to a NEXUS WebSocket channel.
 * Returns the latest parsed message payload, or null until first message.
 * Auto-reconnects with backoff; falls back silently (caller keeps polling).
 */
export function useWsChannel<T = unknown>(channel: string, enabled = true): T | null {
  const [data, setData] = useState<T | null>(null);
  const retryRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (!enabled) return;
    let ws: WebSocket | null = null;
    let closed = false;
    let attempt = 0;

    const connect = () => {
      if (closed) return;
      const token = getToken();
      const auth =
        channel === "trading" || channel === "notifications"
          ? `?token=${encodeURIComponent(token ?? "")}`
          : "";
      ws = new WebSocket(`${WS_BASE}/ws/${channel}${auth}`);

      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data);
          if (msg.type === "ping") return;
          // messages look like { type, data } — unwrap to data
          setData((msg.data ?? msg) as T);
        } catch {
          /* ignore malformed frames */
        }
      };
      ws.onopen = () => {
        attempt = 0;
      };
      ws.onclose = () => {
        if (closed) return;
        attempt += 1;
        const delay = Math.min(1000 * 2 ** attempt, 15000);
        retryRef.current = setTimeout(connect, delay);
      };
      ws.onerror = () => ws?.close();
    };

    connect();
    return () => {
      closed = true;
      if (retryRef.current) clearTimeout(retryRef.current);
      ws?.close();
    };
  }, [channel, enabled]);

  return data;
}
