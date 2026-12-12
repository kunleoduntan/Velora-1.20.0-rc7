import { getCompany, raw } from "./api";

export type LiveEvent = "notification" | "read" | "resync";
const KNOWN = new Set<string>(["notification", "read", "resync"]);

/** Parse a server-sent-events byte stream into (event, data) pairs. Handles events split across chunks, CRLF line ends, comments and unknown fields. */
export function createParser(onMessage: (event: string, data: string) => void) {
  let buf = "";
  return (chunk: string) => {
    buf += chunk.replace(/\r\n/g, "\n");
    let i: number;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const block = buf.slice(0, i); buf = buf.slice(i + 2);
      let event = "message"; const data: string[] = [];
      for (const line of block.split("\n")) {
        if (!line || line.startsWith(":")) continue;                         // a comment (the server's keep-alive ping)
        const c = line.indexOf(":");
        const field = c < 0 ? line : line.slice(0, c);
        const value = c < 0 ? "" : line.slice(c + 1).replace(/^ /, "");
        if (field === "event") event = value; else if (field === "data") data.push(value);
      }
      if (event !== "message" || data.length) onMessage(event, data.join("\n"));
    }
  };
}

export interface SubscribeOptions { retryMs?: number; maxRetryMs?: number; onRetry?: (delayMs: number) => void }

/**
 * ONE stream to /api/events, with automatic reconnection (1 s, 2 s, 4 s ... up to 30 s). `onState(true)` once the stream is ready, `onState(false)` when it drops.
 * It gives up for good on 401 (signed out), 403 and 404 (notifications not installed); on 429 and network errors it keeps trying slowly. Returns the function that stops it.
 * Uses fetch (not EventSource) so the Desk's normal authentication headers are sent.
 */
function streamEvents(onEvent: (e: LiveEvent) => void, onState: (connected: boolean) => void = () => {}, opts: SubscribeOptions = {}): () => void {
  const ctl = new AbortController();
  const base = opts.retryMs ?? 1000, max = opts.maxRetryMs ?? 30000;
  let stopped = false;

  const wait = (ms: number) => new Promise<void>((resolve) => { const t = setTimeout(resolve, ms); ctl.signal.addEventListener("abort", () => { clearTimeout(t); resolve(); }, { once: true }); });

  (async () => {
    let delay = base;
    while (!stopped) {
      let ready = false;
      try {
        const res = await raw("GET", "/api/events", undefined, ctl.signal);
        if (res.status === 401 || res.status === 403 || res.status === 404) { onState(false); return; }
        if (res.ok && res.body) {
          const parse = createParser((event, data) => {
            if (event === "ready") { ready = true; delay = base; onState(true); }
            else if (KNOWN.has(event) && !stopped) onEvent(event as LiveEvent);
            void data;
          });
          const reader = res.body.getReader(); const dec = new TextDecoder();
          for (;;) {
            const { done, value } = await reader.read();
            if (done) break;
            parse(dec.decode(value, { stream: true }));
          }
        }
      } catch { /* network error or abort: fall through to the retry logic */ }
      if (stopped) return;
      if (ready) onState(false);                                             // we had a live stream and lost it
      opts.onRetry?.(delay);
      await wait(delay);
      delay = Math.min(delay * 2, max);
    }
  })();

  return () => { stopped = true; ctl.abort(); };
}

/**
 * Live events for this tab, but with ONE stream per browser (per company) however many tabs are open.
 * Browsers allow only about six connections per address over plain HTTP, shared by every tab. A stream held open by each tab used up that
 * allowance, so a new tab queued behind them and sat on "Restoring session...". Now the tabs elect one leader (Web Locks); the leader holds the
 * stream and relays what it hears to the others (BroadcastChannel). When the leader tab closes, the next tab takes over by itself.
 * Where the browser has no Web Locks or BroadcastChannel, every tab opens its own stream, as before.
 */
export function subscribeEvents(onEvent: (e: LiveEvent) => void, onState: (connected: boolean) => void = () => {}, opts: SubscribeOptions = {}): () => void {
  const locks = typeof navigator !== "undefined" ? (navigator as any).locks : undefined;
  if (!locks || typeof BroadcastChannel === "undefined") return streamEvents(onEvent, onState, opts);
  const name = `velora-events:${getCompany() || ""}`;
  const chan = new BroadcastChannel(name);
  const ctl = new AbortController();
  let stopped = false, up = false, stopStream = () => {};
  chan.onmessage = (m: MessageEvent) => {                                  // while this tab is a follower
    const d = m.data;
    if (stopped || !d) return;
    if (d.t === "event" && KNOWN.has(d.e)) onEvent(d.e as LiveEvent);
    else if (d.t === "state") { up = !!d.up; onState(up); }
  };
  try { chan.postMessage({ t: "hello" }); } catch { /* the leader will announce itself anyway */ }
  Promise.resolve(locks.request(name, { signal: ctl.signal }, () => new Promise<void>((release) => {
    if (stopped) { release(); return; }
    const stopLeader = streamEvents(
      (e) => { onEvent(e); try { chan.postMessage({ t: "event", e }); } catch { /* channel closed */ } },
      (s) => { up = s; onState(s); try { chan.postMessage({ t: "state", up: s }); } catch { /* channel closed */ } },
      opts);
    chan.onmessage = (m: MessageEvent) => { if (m.data?.t === "hello") { try { chan.postMessage({ t: "state", up }); } catch { /* closed */ } } };
    stopStream = () => { stopLeader(); release(); };
  }))).catch(() => { /* stopped before becoming leader */ });
  return () => { stopped = true; ctl.abort(); stopStream(); try { chan.close(); } catch { /* already closed */ } };
}
