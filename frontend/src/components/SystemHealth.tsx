import { useEffect, useState } from "react";
import { errorMessage, systemHealth } from "../api";
import type { HealthCheck, HealthReport } from "../api";

const LABEL = { ok: "Healthy", warning: "Needs attention", error: "Problem" } as const;

function Check({ c }: { c: HealthCheck }) {
  const [open, setOpen] = useState(c.status === "error");
  const has = c.items.length > 0 || !!c.fix;
  return (
    <section className={`admin-card cc-card cc-${c.status === "ok" ? "clear" : c.status === "error" ? "error" : "warning"}`}>
      <button className="cc-head" aria-expanded={open} onClick={() => has && setOpen(o => !o)}>
        <span className="cc-dot" aria-hidden="true" /><strong>{c.title}</strong>
        <span className="pill">{LABEL[c.status]}</span><span className="muted">{c.area}</span>
      </button>
      <p className="muted">{c.detail}</p>
      {open && <>
        {c.items.length > 0 && <ul>{c.items.map((i, k) => <li key={k}>{i}</li>)}</ul>}
        {c.fix && <div className="brc-diff"><strong>What to do: </strong>{c.fix}</div>}
      </>}
    </section>
  );
}

/** One read-only run of every check; nothing is changed. */
export default function SystemHealth() {
  const [res, setRes] = useState<HealthReport | null>(null), [busy, setBusy] = useState(false), [error, setError] = useState("");
  async function run() { setBusy(true); setError(""); try { setRes(await systemHealth.run()); } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); } }
  useEffect(() => { void run(); }, []);
  return (
    <div className="panel">
      <div className="page-head"><div><h1>System Health</h1><p className="muted">Checks the database, data links, background jobs, disk space and each application's own rules. It only reads.</p></div>
        <button className="rbtn primary" disabled={busy} onClick={() => void run()}>{busy ? "Checking…" : "Check again"}</button></div>
      {error && <div className="error" role="alert">{error}</div>}
      {res && <>
        <div className="brc-kpis">
          <div className="brc-kpi"><span>Overall</span><strong className={res.overall === "ok" ? "brc-ok" : "brc-bad"}>{LABEL[res.overall]}</strong></div>
          <div className="brc-kpi"><span>Problems</span><strong className={res.counts.error ? "brc-bad" : "brc-ok"}>{res.counts.error}</strong></div>
          <div className="brc-kpi"><span>Need attention</span><strong>{res.counts.warning}</strong></div>
          <div className="brc-kpi"><span>Healthy</span><strong className="brc-ok">{res.counts.ok}</strong></div>
        </div>
        <p className="muted">Checked in {res.seconds}s · {new Date(res.ran_at).toLocaleString()}</p>
        {res.checks.map(c => <Check key={c.id} c={c} />)}
      </>}
    </div>
  );
}
