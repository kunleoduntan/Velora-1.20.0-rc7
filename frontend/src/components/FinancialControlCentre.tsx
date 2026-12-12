import { useEffect, useRef, useState } from "react";
import { financialControl, errorMessage, getCompany, lookupContext, type FinancialControlSummary } from "../api";
import { reportHash } from "../router";

function reportUrl(name: string, filters: Record<string,string> = {}) {
  const params = new URLSearchParams(window.location.search);
  const company = getCompany();
  if (company) params.set("hub_company", company);
  const q = new URLSearchParams(filters).toString();
  return window.location.pathname + (params.size ? "?" + params.toString() : "") + reportHash(name) + (q ? "?" + q : "");
}

/** Native Desk centre; all calculations and evidence are owned by the ERP server. */
export default function FinancialControlCentre() {
  const [data, setData] = useState<FinancialControlSummary | null>(null);
  const [busy, setBusy] = useState(true), [error, setError] = useState("");
  const mounted = useRef(false);
  const context = useRef(lookupContext());
  const valid = () => mounted.current && context.current === lookupContext();
  useEffect(() => {
    mounted.current = true;
    const controller = new AbortController();
    financialControl.summary(controller.signal).then(r => { if (valid() && !controller.signal.aborted) setData(r); })
      .catch(e => { if (valid() && !controller.signal.aborted) setError(errorMessage(e)); })
      .finally(() => { if (valid() && !controller.signal.aborted) setBusy(false); });
    return () => { mounted.current = false; controller.abort(); };
  }, []);
  async function run() {
    if (busy || !data || !valid()) return;
    setBusy(true); setError("");
    try { const result = await financialControl.run(); if (valid()) setData(result); }
    catch (e) { if (valid()) setError(errorMessage(e)); }
    finally { if (valid()) setBusy(false); }
  }
  const s = data?.latest;
  const captured = (status: string) => reportUrl("Financial Control Snapshot History", {snapshot:s!.name,status});
  const links = [
    ["Financial Control Reconciliation", "Live reconciliation and source details"],
    ["Financial Control Exception Register", "Persistent discrepancies"],
    ["Financial Control Readiness", "Advisory closing checks"],
    ["Batch Posting Monitor", "Batch to ledger traceability"],
    ["Internal Bank Transfer Reconciliation", "Unmatched transfer legs"],
  ];
  return <div className="panel">
    <div className="page-head"><div><h1>Financial Control Centre</h1><p className="muted">Run a fresh company reconciliation, review exceptions and print or export captured evidence. No accounting entries are created.</p></div></div>
    <div className="ribbon" role="toolbar" aria-label="Financial control actions">
      <button className="rbtn primary" disabled={busy || !data} onClick={() => void run()}>{busy ? "Working…" : "Run reconciliation now"}</button>
      {s && <a className="rbtn" href={reportUrl("Financial Control Snapshot History", {snapshot:s.name})} target="_blank" rel="noopener">Open captured report · Print / Excel</a>}
    </div>
    {error && <div className="error" role="alert">{error}</div>}
    {data && !s && <p className="muted">No reconciliation evidence captured yet. Run reconciliation now to begin.</p>}
    {s && <><p className="muted">Latest captured evidence: {s.captured_at} UTC · {s.scan_mode || "Scheduled (legacy)"} · {s.name}. Current-state evidence, not reconstructed historical closing balances.</p>
      <div className="brc-kpis">
        <div className="brc-kpi"><span>Reconciled comparisons</span><strong className="brc-ok">{s.reconciled_count}</strong><a href={captured("Reconciled")} target="_blank" rel="noopener">View ↗</a></div>
        <div className="brc-kpi"><span>Exceptions</span><strong className={s.exception_count ? "brc-bad" : "brc-ok"}>{s.exception_count}</strong><a href={captured("Exception")} target="_blank" rel="noopener">View ↗</a></div>
        <div className="brc-kpi"><span>Review required</span><strong>{s.review_count}</strong><a href={captured("Review")} target="_blank" rel="noopener">View ↗</a></div>
        <div className="brc-kpi"><span>Coverage gaps</span><strong>{s.coverage_gap_count}</strong><a href={captured("Needs attention")} target="_blank" rel="noopener">View all gaps and issues ↗</a></div>
        <div className="brc-kpi"><span>Unresolved cases</span><strong>{(data?.cases.Open || 0)+(data?.cases["Not Observed"] || 0)}</strong></div>
      </div></>}
    {data && <section className="admin-card"><h2>Reconciliation reports</h2><p className="muted">Open in a new tab; use the native report Print or Export to Excel action.</p><div className="table-wrap"><table><thead><tr><th>Report</th><th>Purpose</th></tr></thead><tbody>{links.map(([name,description]) => <tr key={name}><td><a href={reportUrl(name)} target="_blank" rel="noopener">{name} ↗</a></td><td>{description}</td></tr>)}</tbody></table></div></section>}
  </div>;
}
