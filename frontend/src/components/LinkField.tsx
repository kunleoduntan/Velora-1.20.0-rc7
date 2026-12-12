import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api, errorMessage, getCompany, lookupContext, userKey } from "../api";
import { CREATED_CHANNEL, openInNewTab } from "../router";
import { matchesLinkReturn, type LinkReturnTicket } from "../linkReturn";

interface Props {
  doctype: string;
  value: string;
  onChange: (v: string) => void;
  readOnly?: boolean;
  allowCreate?: boolean;
  invalid?: boolean;
  id?: string;
  placeholder?: string;
  ariaLabel?: string;
  filters?: [string, string, unknown][];
  /** Replaces the default lookup (e.g. the batches of the row's item). `scope` keeps its cached answers apart from other lookups of the same DocType. */
  fetcher?: (txt: string, signal: AbortSignal) => Promise<LinkItem[]>;
  scope?: string;
}
export interface LinkItem { name: string; title?: string }

/** Permission-aware, keyboard-accessible autocomplete for linked DocType records. */
/** Lookups already fetched (kept for 20 seconds): reopening a field, retyping or going back a character is instant. */
const LOOKUP_CACHE = new Map<string, { at: number; items: { name: string; title?: string }[] }>();
const LOOKUP_TTL = 20_000;
const cacheKey = (dt: string, text: string, filters: unknown, scope = "") => JSON.stringify([lookupContext(), dt, scope, filters ?? [], text]);

export default function LinkField({ doctype, value, onChange, readOnly, invalid, id, placeholder, ariaLabel, filters, fetcher, scope, allowCreate = false }: Props) {
  const listboxId = useId();
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<LinkItem[]>([]);
  const [text, setText] = useState(value);
  const [active, setActive] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [returnError, setReturnError] = useState("");
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const sequence = useRef(0);
  const controller = useRef<AbortController | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const skipBlurCommit = useRef(false);
  const context = lookupContext();
  const searchScope = JSON.stringify([context, doctype, filters ?? [], scope]);
  const scopeRef = useRef(searchScope);
  scopeRef.current = searchScope;
  const awaitingNew = useRef<LinkReturnTicket | null>(null);
  const onChangeRef = useRef(onChange); onChangeRef.current = onChange;
  const returnController = useRef<AbortController | null>(null);
  function cancelReturn() { awaitingNew.current = null; returnController.current?.abort(); }
  const valueRef = useRef(value); valueRef.current = value;
  const anchorRef = useRef<HTMLDivElement | null>(null);
  const [box, setBox] = useState<{ left: number; top: number; width: number; up: boolean; max: number } | null>(null);

  useEffect(() => { setText(value); }, [value]);
  useEffect(() => { cancelSearch(); setOpen(false); setItems([]); setError(""); setReturnError(""); cancelReturn(); }, [searchScope, readOnly]);
  // A record created in the tab opened by the + button: forget stale lookups and, if this field is waiting for it, fill it in.
  useEffect(() => {
    if (readOnly || typeof BroadcastChannel === "undefined") return;
    const channel = new BroadcastChannel(CREATED_CHANNEL);
    channel.onmessage = (e: MessageEvent) => {
      const m = e.data as { doctype?: string; name?: string; company?: string | null; user?: string; ticket?: string };
      if (m?.doctype !== doctype || !m.name || m.company !== getCompany() || m.user !== userKey()) return;
      LOOKUP_CACHE.clear();
      const pending = awaitingNew.current;
      if (!matchesLinkReturn(pending, m, valueRef.current, readOnly ?? false)) return;
      const selectedScope = scopeRef.current, abort = new AbortController();
      returnController.current?.abort(); returnController.current = abort;
      const name = m.name;
      const valid = () => !abort.signal.aborted && awaitingNew.current === pending && scopeRef.current === selectedScope && lookupContext() === context && valueRef.current === pending.original;
      void (fetcher ? fetcher(name, abort.signal) : api.searchLink(doctype, name, (filters?.length ?? 0) < 30 ? [...(filters ?? []), ["name", "=", name]] : (filters ?? []), 1, abort.signal)).then(found => {
        if (!valid()) return;
        cancelReturn();
        if (found.some(r => r.name === name)) { cancelSearch(); setOpen(false); setItems([]); setText(name); onChangeRef.current(name); }
        else setReturnError("The new record is saved but does not match this field's allowed records. Select an eligible record.");
      }).catch(err => { if (valid()) { cancelReturn(); setReturnError(errorMessage(err)); } });
    };
    return () => channel.close();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [doctype, value, searchScope, readOnly]);
  useEffect(() => () => {
    if (timer.current) clearTimeout(timer.current);
    controller.current?.abort();
    returnController.current?.abort();
    awaitingNew.current = null;
    sequence.current++;
  }, []);

  // The list is drawn on the page itself (not inside the field), so a scrolling grid or a dialog can never clip it.
  const showing = open;
  useLayoutEffect(() => {
    if (!showing) { setBox(null); return; }
    const place = () => {
      const el = anchorRef.current;
      if (!el) return;
      const r = el.getBoundingClientRect(), below = window.innerHeight - r.bottom - 8, above = r.top - 8;
      const up = below < 160 && above > below;
      setBox({ left: r.left, top: up ? r.top : r.bottom, width: Math.max(r.width, 240), up, max: Math.max(120, Math.min(260, up ? above : below)) });
    };
    place();
    window.addEventListener("scroll", place, true);
    window.addEventListener("resize", place);
    return () => { window.removeEventListener("scroll", place, true); window.removeEventListener("resize", place); };
  }, [showing, items.length, loading]);

  function cancelSearch() {
    if (timer.current) clearTimeout(timer.current);
    controller.current?.abort();
    sequence.current++;
    setLoading(false);
  }

  function search(q: string, retry = false) {
    cancelSearch();
    const current = sequence.current;
    const startedScope = scopeRef.current;
    const normalized = q.trim();
    const abort = new AbortController();
    controller.current = abort;
    const key = cacheKey(doctype, normalized, filters, scope);
    const hit = LOOKUP_CACHE.get(key);
    setError("");
    setActive(0);
    if (!retry && hit && Date.now() - hit.at < LOOKUP_TTL) { setItems(hit.items); setLoading(false); return; }
    setItems([]);
    setLoading(true);
    timer.current = setTimeout(async () => {
      try {
        if (doctype === "DocType") {
          const all = await api.doctypes(abort.signal);
          if (current !== sequence.current || abort.signal.aborted || startedScope !== scopeRef.current || context !== lookupContext()) return;
          const needle = q.trim().toLowerCase();
          setItems(all.filter((d) => !needle || d.name.toLowerCase().includes(needle) || d.module.toLowerCase().includes(needle))
            .slice(0, 25).map((d) => ({ name: d.name, title: d.module })));
          return;
        }
        const mapped = fetcher ? await fetcher(normalized, abort.signal)
          : (await api.searchLink(doctype, normalized, filters ?? [], 10, abort.signal)).map((r) => ({ name: r.name, title: r.description || r.title || undefined }));
        if (current !== sequence.current || abort.signal.aborted || startedScope !== scopeRef.current || context !== lookupContext()) return;
        if (LOOKUP_CACHE.size >= 256) LOOKUP_CACHE.delete(LOOKUP_CACHE.keys().next().value!);
        LOOKUP_CACHE.set(key, { at: Date.now(), items: mapped });
        setItems(mapped);
      } catch (err) {
        if (current === sequence.current && !abort.signal.aborted && startedScope === scopeRef.current && context === lookupContext()) { setItems([]); setError(errorMessage(err)); }
      } finally {
        if (current === sequence.current) setLoading(false);
      }
    }, normalized ? 100 : 0);
  }

  function choose(item: LinkItem) {
    if (readOnly || context !== lookupContext() || searchScope !== scopeRef.current) { cancelSearch(); setItems([]); setOpen(false); setText(value); return; }
    cancelReturn();
    setReturnError("");
    cancelSearch();
    setText(item.name);
    onChange(item.name);
    setItems([]);
    setOpen(false);
    setLoading(false);
    if (document.activeElement === inputRef.current) { skipBlurCommit.current = true; inputRef.current?.blur(); }
  }

  function commit() {
    const needle = text.trim().toLocaleLowerCase();
    if (!needle) { onChange(""); setText(""); return; }
    const exact = context === lookupContext() && items.find((item) => item.name.toLocaleLowerCase() === needle);
    if (exact) { choose(exact); return; }
    // A Link must point to an actual record. Do not silently store arbitrary text on blur.
    setText(value);
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === "ArrowDown" && !open) { e.preventDefault(); setOpen(true); search(text); } else if (e.key === "ArrowDown" && open && items.length) {
      e.preventDefault(); setActive((n) => Math.min(items.length - 1, n + 1));
    } else if (e.key === "ArrowUp" && open && items.length) {
      e.preventDefault(); setActive((n) => Math.max(0, n - 1));
    } else if (e.key === "Enter" && open && items.length) {
      e.preventDefault(); choose(items[active] ?? items[0]);
    } else if (e.key === "Escape") {
      e.preventDefault(); cancelSearch(); setOpen(false); setItems([]); setText(value);
    }
  }

  if (readOnly) return <input id={id} type="text" readOnly value={value} />;
  return (
    <div className="link-field" ref={anchorRef}>
      <div className="link-field-control">
        <input
          ref={inputRef} id={id} type="text" autoComplete="off" role="combobox" aria-autocomplete="list"
          aria-expanded={open} aria-busy={loading} aria-controls={listboxId} aria-activedescendant={open && items[active] ? `${listboxId}-${active}` : undefined}
          placeholder={placeholder} aria-label={ariaLabel} aria-invalid={invalid || undefined}
          className={invalid ? "invalid" : ""} value={text}
          onFocus={() => { setOpen(true); search(text); }}
          onBlur={() => {
            cancelSearch(); setOpen(false);
            if (awaitingNew.current) { setText(valueRef.current); return; }
            if (skipBlurCommit.current) { skipBlurCommit.current = false; return; }
            commit();
          }}
          onKeyDown={onKeyDown}
          onChange={(e) => { cancelReturn(); setReturnError(""); setText(e.target.value); setOpen(true); search(e.target.value); }}
        />
        {allowCreate && doctype !== "DocType" && <button type="button" className="link-create" title={`Create new ${doctype} (opens in a new tab)`} aria-label={`Create new ${doctype}`} onMouseDown={(e) => e.preventDefault()} onClick={() => { cancelReturn(); setReturnError(""); const ticket = Array.from(crypto.getRandomValues(new Uint32Array(4)), n => n.toString(16).padStart(8,"0")).join(""); awaitingNew.current = {ticket, original: valueRef.current}; openInNewTab(doctype, "new", {link_return: ticket}); }}><span aria-hidden="true">＋</span></button>}
      </div>
      {returnError && <small className="error" role="alert">{returnError}</small>}
      {showing && box && createPortal(
        <ul id={listboxId} role="listbox" aria-label={`${doctype} results`} className="link-menu"
          style={{ position: "fixed", left: box.left, width: box.width, maxHeight: box.max, ...(box.up ? { bottom: window.innerHeight - box.top + 2 } : { top: box.top + 2 }) }}>
          {loading && !items.length && <li className="link-loading" role="presentation">Searching…</li>}
          {items.map((it, index) => (
            <li key={it.name} id={`${listboxId}-${index}`} role="option" aria-selected={index === active}
              className={index === active ? "active" : ""}
              onMouseEnter={() => setActive(index)}
              onMouseDown={(e) => { e.preventDefault(); choose(it); }}>
              <strong>{it.name}</strong>{it.title && <span> {it.title}</span>}
            </li>
          ))}
          {!loading && !items.length && error && <li className="link-empty" role="alert">{error} <button type="button" onMouseDown={e => e.preventDefault()} onClick={() => search(text, true)}>Retry</button></li>}
          {!loading && !items.length && !error && <li className="link-empty" role="presentation">No matching {doctype.toLowerCase()} found</li>}
        </ul>, document.body)}
    </div>
  );
}
