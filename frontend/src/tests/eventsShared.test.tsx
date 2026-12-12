import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { clearCaches, setAuthMode, setProfile, setSession } from "../api";
import { subscribeEvents } from "../events";

const enc = new TextEncoder();
const flush = () => new Promise((r) => setTimeout(r, 20));

/** A browser with Web Locks and BroadcastChannel, shared by two "tabs" in this test. */
function installBrowser() {
  const queues = new Map<string, { held: boolean; waiting: (() => void)[] }>();
  vi.stubGlobal("navigator", { ...navigator, locks: {
    request(name: string, opts: { signal?: AbortSignal }, cb: () => Promise<void>) {
      const q = queues.get(name) ?? { held: false, waiting: [] }; queues.set(name, q);
      return new Promise<void>((resolve, reject) => {
        const run = async () => { q.held = true; try { await cb(); } finally { q.held = false; q.waiting.shift()?.(); resolve(); } };
        opts.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")), { once: true });
        if (q.held) q.waiting.push(run); else void run();
      });
    } } });
  const members = new Map<string, Set<any>>();
  class Chan { onmessage: ((m: any) => void) | null = null; constructor(public name: string) { (members.get(name) ?? members.set(name, new Set()).get(name)!).add(this); }
    postMessage(data: any) { for (const c of members.get(this.name)!) if (c !== this) setTimeout(() => c.onmessage?.({ data }), 0); }
    close() { members.get(this.name)!.delete(this); } }
  vi.stubGlobal("BroadcastChannel", Chan);
}
function fakeFetch() {
  const streams: ReadableStreamDefaultController<Uint8Array>[] = [];
  const fn = vi.fn(async (url: string) => {
    if (!String(url).includes("/api/events")) return new Response("{}", { status: 200 });
    const body = new ReadableStream<Uint8Array>({ start(c) { streams.push(c); c.enqueue(enc.encode("event: ready\ndata: {}\n\n")); } });
    return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
  });
  vi.stubGlobal("fetch", fn);
  return { fn, streams, opened: () => fn.mock.calls.filter((c) => String(c[0]).includes("/api/events")).length };
}
beforeEach(() => { clearCaches(); localStorage.clear(); setAuthMode("developer"); setProfile(null); setSession({ user: "alice@acme.ng", roles: "Sales User" }); });
afterEach(() => vi.unstubAllGlobals());

describe("one live stream per browser, however many tabs", () => {
  it("opens a single stream for two tabs and relays events to the follower", async () => {
    installBrowser(); const f = fakeFetch();
    const a: string[] = [], b: string[] = [], bs: boolean[] = [];
    const stopA = subscribeEvents((e) => a.push(e));
    await flush();
    const stopB = subscribeEvents((e) => b.push(e), (s) => bs.push(s));
    await flush();
    expect(f.opened()).toBe(1);                                   // the second tab did not open its own connection
    f.streams[0].enqueue(enc.encode("event: notification\ndata: {}\n\n"));
    await flush();
    expect(a).toEqual(["notification"]); expect(b).toEqual(["notification"]);
    expect(bs).toContain(true);                                   // the follower is told the stream is live
    stopA(); stopB();
  });
  it("hands the stream to the other tab when the leader tab closes", async () => {
    installBrowser(); const f = fakeFetch();
    const b: string[] = [];
    const stopA = subscribeEvents(() => {});
    await flush();
    const stopB = subscribeEvents((e) => b.push(e));
    await flush();
    stopA(); await flush(); await flush();
    expect(f.opened()).toBe(2);                                   // tab B took over
    f.streams[1].enqueue(enc.encode("event: read\ndata: {}\n\n"));
    await flush();
    expect(b).toEqual(["read"]);
    stopB();
  });
});
