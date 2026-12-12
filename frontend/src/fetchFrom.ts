import { api, lookupContext, withTimeout } from "./api";
import type { Doc, Field, Meta } from "./types";

/** Fields of `meta` that copy a value from the document picked in link field `linkField` (ERPNext-style "fetch from"). */
export function dependents(meta: Pick<Meta, "fields"> | undefined, linkField: string): { field: Field; target: string }[] {
  return (meta?.fields ?? [])
    .filter((f) => f.fetch_from && f.fetch_from.split(".")[0] === linkField)
    .map((f) => ({ field: f, target: f.fetch_from!.split(".").slice(1).join(".") }));
}

// Coalesce only concurrent reads; avoid stale master values and permanently cached failures.
const cache = new Map<string, Promise<Doc | null>>();
const read = (doctype: string, name: string) => {
  const k = JSON.stringify([lookupContext(), doctype, name]);
  const existing = cache.get(k);
  if (existing) return existing;
  const pending = withTimeout(signal => api.get(doctype, name, signal), undefined, 8000).catch(() => null).finally(() => {
    if (cache.get(k) === pending) cache.delete(k);
  });
  if (cache.size < 256) cache.set(k, pending);
  return pending;
};
export const clearFetchCache = () => cache.clear();
export function clearedDependents(meta: Pick<Meta, "fields"> | undefined, field: string) {
  return Object.fromEntries(dependents(meta, field).map(d => [d.field.fieldname, null]));
}

/**
 * The values to copy after `linkField` was set to `value`. Fetched fields are replaced when the link changes
 * (clearing the link clears them), exactly like ERPNext, so a stale item name never stays next to a new item.
 */
export async function fetchedValues(meta: Pick<Meta, "fields"> | undefined, linkField: string, value: unknown): Promise<Record<string, unknown>> {
  const deps = dependents(meta, linkField);
  if (!deps.length) return {};
  const link = meta!.fields.find((f) => f.fieldname === linkField);
  const out: Record<string, unknown> = {};
  if (!value || !link?.options) { for (const d of deps) out[d.field.fieldname] = null; return out; }
  const context = lookupContext();
  const doc = await read(String(link.options), String(value));
  if (!doc || context !== lookupContext()) return {};
  for (const d of deps) out[d.field.fieldname] = doc[d.target] ?? null;
  return out;
}
