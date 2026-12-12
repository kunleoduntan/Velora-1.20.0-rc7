import { useEffect, useState } from "react";
import { api, lookupContext, type HubOverviewWidget, type ListParams } from "../api";

type Bucket = { value: string | number | null; count: number };
type Result = { state: "ready"; data: number | Bucket[] | null } | { state: "unavailable" };
const isoDay = (d: Date) => d.toISOString().slice(0, 10);
export function metricFilters(w: HubOverviewWidget, from: string, to: string): NonNullable<ListParams["filters"]> {
  const filters: NonNullable<ListParams["filters"]> = [...(w.filters ?? [])];
  if (w.submitted_only) filters.push(["docstatus", "=", 1]);
  else if (w.exclude_cancelled) filters.push(["docstatus", "in", [0, 1]]);
  if (w.date_field) filters.push([w.date_field, "between", [from, to]]);
  return filters;
}
export default function HubOverview({ widgets, shortcutHref, newTab }: { widgets: HubOverviewWidget[]; shortcutHref: (href: string) => string; newTab: boolean }) {
  const [revision, setRevision] = useState(0);
  const [from, setFrom] = useState(() => isoDay(new Date(Date.now() - 29 * 86400000)));
  const [to, setTo] = useState(() => isoDay(new Date()));
  const validPeriod = !!from && !!to && from <= to;
  const hasPeriod = widgets.some(w => w.kind === "metric" && w.date_field);
  const [result, setResult] = useState<{key: string; values: Record<string, Result>}>({key: "", values: {}});
  const signature = JSON.stringify(widgets);
  const key = lookupContext() + ":" + signature + ":" + revision + ":" + from + ":" + to;
  useEffect(() => {
    let active = true;
    const definitions: HubOverviewWidget[] = JSON.parse(signature);
    setResult({key, values: {}});
    const controller = new AbortController();
    const queue = definitions.filter(w => w.kind !== "report");
    async function worker() {
      while (active && !controller.signal.aborted && queue.length) {
        const w = queue.shift()!;
        const save = (value: Result) => { if (active) setResult(old => old.key === key ? {key, values: {...old.values, [w.id]: value}} : old); };
        try {
          const signal = controller.signal;
          const data = await (w.kind === "metric"
            ? w.date_field && !validPeriod ? Promise.reject(new Error("Invalid period"))
              : w.operation === "sum" && w.field ? api.aggregate(w.target, [w.field], metricFilters(w, from, to), signal).then(data => data[w.field!] ?? null)
              : w.operation === "count" ? api.count(w.target, metricFilters(w, from, to), signal) : Promise.reject(new Error("Invalid metric"))
            : w.kind === "count" ? api.count(w.target, metricFilters(w, from, to), signal) : api.groupBy(w.target, "status", metricFilters(w, from, to), signal));
          save({state: "ready", data});
        } catch { save({state: "unavailable"}); }
      }
    }
    // Keep interactive navigation and lookups responsive even on a small database pool.
    void Promise.all([worker(), worker()]);
    return () => { active = false; controller.abort(); };
  }, [key, signature, from, to, validPeriod]);
  const attrs = newTab ? {target: "_blank", rel: "noopener noreferrer"} : {};
  return <section className="hub-overview" aria-label="Operational overview">
    <header><div><h2>Operational overview</h2><p className="muted">Accessible records · register counts are all-date, excluding cancelled submittable records · performance metrics show their scope</p></div><button className="btn" type="button" onClick={() => setRevision(n => n + 1)}>Refresh</button></header>
    {hasPeriod && <div className="hub-overview-period"><label>From (UTC dates) <input type="date" value={from} max={to || undefined} onChange={e => setFrom(e.target.value)} /></label><label>To <input type="date" value={to} min={from || undefined} onChange={e => setTo(e.target.value)} /></label>{!validPeriod && <span role="alert">Choose a valid date range.</span>}</div>}
    <div className="hub-overview-grid">{widgets.map(w => {
      const r = result.key === key ? result.values[w.id] : undefined;
      const href = shortcutHref(`#/${w.kind === "report" ? "report" : "app"}/${encodeURIComponent(w.target)}`);
      const buckets = r?.state === "ready" && Array.isArray(r.data) ? r.data : [];
      const max = Math.max(1, ...buckets.map(b => b.count));
      return <article className={`hub-overview-card hub-overview-${w.kind}`} key={w.id}>
        <h3>{w.label}</h3>
        {w.kind === "metric" && <p className="muted">{w.date_field ? "Selected period" : "All dates"}{w.submitted_only ? " · Submitted only" : w.exclude_cancelled ? " · Excludes cancelled" : ""} · {w.description}</p>}
        {w.kind === "report" ? <p className="muted">Priority operational report</p> : !r ? <p role="status">Loading…</p> : r.state === "unavailable" ? <p className="muted">Unavailable — use Refresh to retry</p> : (w.kind === "count" || w.kind === "metric") ? <><strong className="hub-overview-value">{typeof r.data === "number" ? r.data.toLocaleString(undefined, {maximumFractionDigits: 2}) : "—"}</strong>{w.kind === "metric" && <p className="muted">{typeof r.data === "number" ? w.unit : "No numeric values in scope"}</p>}</> : buckets.length ? <><p className="muted">Up to 20 status groups</p><ul>{buckets.map(b => <li key={JSON.stringify(b.value)}><span>{b.value == null || b.value === "" ? "Not set" : String(b.value)}</span><b>{b.count.toLocaleString()}</b><div className="hub-overview-track"><div style={{width: `${b.count / max * 100}%`}} /></div></li>)}</ul></> : <p className="muted">No accessible records</p>}
        <a href={href} {...attrs}>{w.kind === "report" ? "Open report" : "Open register"}{newTab ? " ↗" : ""}</a>
      </article>;
    })}</div>
  </section>;
}
