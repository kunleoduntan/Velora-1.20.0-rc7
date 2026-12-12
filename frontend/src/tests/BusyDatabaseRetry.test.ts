import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api";

const busy = () => new Response(JSON.stringify({ error: "DatabaseBusy", message: "busy" }), { status: 503, headers: { "Retry-After": "0", "Content-Type": "application/json" } });
const ok = () => new Response(JSON.stringify({ data: [] }), { status: 200, headers: { "Content-Type": "application/json" } });
afterEach(() => { vi.restoreAllMocks(); vi.useRealTimers(); });

describe("a busy database", () => {
  it("is retried quietly for a read and the person never sees the error", async () => {
    vi.useFakeTimers();
    const f = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(busy()).mockResolvedValueOnce(busy()).mockResolvedValueOnce(ok());
    const p = api.printFormats();
    await vi.advanceTimersByTimeAsync(10000);
    await expect(p).resolves.toEqual([]);
    expect(f).toHaveBeenCalledTimes(3);
  });
  it("is reported (not retried) for a write, which might otherwise be saved twice", async () => {
    const f = vi.spyOn(globalThis, "fetch").mockResolvedValue(busy());
    await expect(api.deletePrintFormat("x")).rejects.toMatchObject({ status: 503 });
    expect(f).toHaveBeenCalledTimes(1);
  });
});
