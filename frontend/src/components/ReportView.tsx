import { useEffect, useRef, useState } from "react";
import { api, downloadBlob, errorMessage, type ReportDefinition, type ReportFilterDef, type ReportResultData } from "../api";
import Icon from "../ui/Icon";
import LinkField from "./LinkField";
import ReportSheet from "./ReportSheet";
import VisualReportChart from "./VisualReportChart";

function FilterInput({ f, value, onChange }: { f: ReportFilterDef; value: unknown; onChange: (v: unknown) => void }) {
  const v = value === undefined || value === null ? "" : String(value);
  const id = `rf_${f.fieldname}`;
  let control;
  if (f.fieldtype === "Select") {
    control = <select id={id} value={v} onChange={(e) => onChange(e.target.value || null)}><option value="">All</option>
      {(Array.isArray(f.options) ? f.options : []).map((o) => <option key={o} value={o}>{o}</option>)}</select>;
  } else if (f.fieldtype === "MultiLink" || f.multiple) {
    const selected = Array.isArray(value) ? value.map(String) : v ? [v] : [];
    control = <div className="report-multilink"><LinkField key={selected.join("|")} doctype={String(f.options)} value="" id={id} onChange={x => { if (x && !selected.includes(x) && selected.length < 200) onChange([...selected, x]); }} />
      <div className="report-filter-chips">{selected.map(x => <button key={x} type="button" className="hub-chip" onClick={() => onChange(selected.filter(s => s !== x))} aria-label={`Remove ${x}`}>{x} ×</button>)}</div>
      {selected.length > 0 && <button type="button" className="link" onClick={() => onChange([])}>Clear selection</button>}</div>;
  } else if (f.fieldtype === "Link") {
    control = <LinkField doctype={String(f.options)} value={v} onChange={(x) => onChange(x || null)} id={id} />;
  } else if (f.fieldtype === "Check") {
    // a Check that has a default sends an explicit false, otherwise "off" would fall back to the default on the server
    control = <label className="rf-check"><input id={id} type="checkbox" checked={!!value} onChange={(e) => onChange(e.target.checked ? true : f.default === undefined || f.default === null ? null : false)} /> <span>{value ? "Yes" : "No"}</span></label>;
  } else {
    const type = f.fieldtype === "Date" ? "date" : ["Int", "Float", "Currency"].includes(f.fieldtype) ? "number" : "text";
    control = <input id={id} type={type} value={v} onChange={(e) => onChange(e.target.value || null)} />;
  }
  return (
    <div className={`field rf-${f.multiple ? "multilink" : f.fieldtype.toLowerCase()}`}><label htmlFor={id}>{f.label}{f.required && <span className="req"> *</span>}</label>{control}
      {f.fieldtype === "Date" && typeof f.default === "string" && <small>Default: {f.default}</small>}</div>
  );
}

/** What each filter shows when the report opens: its default (dates keep their relative default, which the server resolves). */
function startingFilters(defs: ReportFilterDef[]): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const f of defs) {
    if (f.default === undefined || f.default === null || f.default === "" || f.fieldtype === "Date") continue;
    out[f.fieldname] = f.fieldtype === "Check" ? !!Number(f.default === true ? 1 : f.default) : f.default;
  }
  return out;
}

/** Runs any registered or ad-hoc report and shows it the way the Excel export lays it out. */
export default function ReportView({ name, initial, visualisation = false }: { name: string; initial?: Record<string, string>; visualisation?: boolean }) {
  const [def, setDef] = useState<ReportDefinition | null>(null);
  const [filters, setFilters] = useState<Record<string, unknown>>({});
  const [result, setResult] = useState<ReportResultData | null>(null);
  const [loading, setLoading] = useState(false);
  const [executedFilters, setExecutedFilters] = useState<Record<string, unknown> | null>(null);
  const [exporting, setExporting] = useState(false);
  const [visibleColumns, setVisibleColumns] = useState<string[]>([]);
  const [filtersOpen, setFiltersOpen] = useState(true);
  const [advancedOpen,setAdvancedOpen] = useState(false);
  const [error, setError] = useState("");
  const seq = useRef(0);

  const clean = (f: Record<string, unknown>) => Object.fromEntries(Object.entries(f).filter(([, v]) => v !== null && v !== undefined && v !== ""));

  async function run(f: Record<string, unknown>) {
    const mine = ++seq.current;
    const applied = clean(f);
    setLoading(true); setError(""); setExecutedFilters(null);
    try { const r = await api.runReport(name, applied); if (mine === seq.current) { setResult(r); setExecutedFilters(applied); } }
    catch (e) { if (mine === seq.current) { setError(errorMessage(e)); setResult(null); } }
    finally { if (mine === seq.current) setLoading(false); }
  }

  useEffect(() => {
    ++seq.current;
    let active = true;
    setDef(null); setResult(null); setVisibleColumns([]); setFiltersOpen(true); setAdvancedOpen(false); setExecutedFilters(null); setFilters({}); setError("");
    api.reportDef(name).then((d) => { if (!active) return; setDef(d); const known = new Set((d.filters ?? []).map((x) => x.fieldname)); const given = Object.fromEntries(Object.entries(initial ?? {}).filter(([k]) => known.has(k))); const start = { ...startingFilters(d.filters ?? []), ...given }; for (const f of d.filters ?? []) if ((f.multiple || f.fieldtype === "MultiLink") && typeof start[f.fieldname] === "string") start[f.fieldname] = [start[f.fieldname]]; setFilters(start); void run(start); }).catch((e) => { if (active) setError(errorMessage(e)); });
    return () => { active = false; ++seq.current; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [name, JSON.stringify(initial ?? {})]);

  async function exportXlsx(visibleOnly = false) {
    if (!executedFilters || loading) return;
    setExporting(true); setError("");
    try { const { blob, filename } = await api.exportReport(name, executedFilters, visibleOnly ? visibleColumns : undefined); downloadBlob(blob, filename); }
    catch (e) { setError(errorMessage(e)); }
    finally { setExporting(false); }
  }

  if (!def) return <div className="panel">{error ? <div className="error" role="alert">{error}</div> : "Loading…"}</div>;
  return (
    <div className="report-page">
      <header className="page-head"><div className="titles"><h1>{def.name}</h1>{def.description && <span className="muted">{def.description}</span>}</div></header>
      <div className="ribbon" role="toolbar" aria-label="Report actions">
        <button type="button" className="rbtn primary" disabled={loading} onClick={() => run(filters)}><Icon name="refresh" /><span>{loading ? "Running…" : "Run report"}</span></button>
        {def.can_export && <button type="button" className="rbtn" disabled={exporting || loading || !result || !executedFilters} title="Export all columns and matching rows" onClick={() => exportXlsx()}><Icon name="sheet" /><span>{exporting ? "Exporting…" : "Export to Excel"}</span></button>}
        {def.can_export && <button type="button" className="rbtn" disabled={exporting || loading || !result || !executedFilters || !visibleColumns.length} onClick={() => exportXlsx(true)}><Icon name="sheet"/><span>Excel (visible columns)</span></button>}
        {def.filters.length > 0 && <button type="button" className="rbtn" aria-expanded={filtersOpen} onClick={() => setFiltersOpen(v => !v)}>{filtersOpen ? "Hide filters" : "Show filters"}</button>}
        <button type="button" className="rbtn" disabled={loading || !result || !executedFilters} onClick={() => window.print()}><Icon name="download" /><span>Print</span></button>
      </div>
      {def.filters.length > 0 && filtersOpen && (
        <form className="report-filters report-filter-grid" onSubmit={(e) => { e.preventDefault(); void run(filters); }}>
          {def.filters.filter(f=>!f.advanced||f.required||advancedOpen).map((f) => <FilterInput key={f.fieldname} f={f} value={filters[f.fieldname]} onChange={(v) => setFilters((cur) => ({ ...cur, [f.fieldname]: v }))} />)}
          {def.filters.some(f=>f.advanced&&!f.required)&&<button type="button" className="rbtn report-advanced" aria-expanded={advancedOpen} onClick={()=>setAdvancedOpen(v=>!v)}>{advancedOpen?"Hide advanced filters":"Show advanced filters"}</button>}
        </form>
      )}
      {executedFilters && JSON.stringify(clean(filters)) !== JSON.stringify(executedFilters) && <p className="muted report-filter-notice" role="status">Filters changed. Run report to update results. Excel uses the last executed filters (all matching rows, not the row search). Print uses the displayed report.</p>}
      {error && <div className="error" role="alert">{error}</div>}
      {visualisation && result && !loading && <VisualReportChart name={name} result={result}/>}
      {result && <ReportSheet result={result} loading={loading} onVisibleColumns={setVisibleColumns} />}
    </div>
  );
}
