import { useEffect, useState } from "react";
import { chartPacks, errorMessage } from "../api";
import type { ChartPackCard, ChartPackPreview } from "../api";
import { downloadCsv } from "../csv";
import Progress from "./Progress";

const STATUS: Record<string, { label: string; colour: string }> = {
  new: { label: "Will be added", colour: "var(--brand)" }, exists: { label: "Already there", colour: "#2e7d32" },
  conflict: { label: "Code in use", colour: "#b26a00" }, blocked: { label: "Parent missing", colour: "#b3261e" },
};

/** Industry chart-of-accounts packs from the installed apps. Shown to the administrator only; applied on purpose from here, never at installation. */
export default function ChartPacks() {
  const [allowed, setAllowed] = useState(false);
  const [hasChart, setHasChart] = useState(true);
  const [cards, setCards] = useState<ChartPackCard[]>([]);
  const [open, setOpen] = useState<ChartPackPreview | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const [sure, setSure] = useState(false);

  const load = () => chartPacks.list().then((r) => { setAllowed(true); setCards(r.packs); setHasChart(r.has_chart); }).catch(() => setAllowed(false));
  useEffect(() => { load(); }, []);
  if (!allowed || !cards.length) return null;

  async function run(label: string, fn: () => Promise<void>) {
    setBusy(label); setError(""); setDone("");
    try { await fn(); } catch (e) { setError(errorMessage(e)); } finally { setBusy(""); }
  }
  const view = (id: string) => run(id, async () => { setOpen(await chartPacks.preview(id)); setSure(false); });
  const apply = () => open && run("apply", async () => {
    const r = await chartPacks.apply(open.id);
    setDone(`Added ${r.created} account${r.created === 1 ? "" : "s"}.${r.failed.length ? ` ${r.failed.length} could not be added: ${r.failed.slice(0, 3).map((f) => `${f.code} (${f.reason})`).join("; ")}.` : ""}`);
    setOpen(await chartPacks.preview(open.id)); setSure(false); await load();
  });

  return (
    <section className="panel" aria-label="Industry chart of accounts packs" style={{ marginTop: 16 }}>
      <h3>Industry chart of accounts packs <small>(administrator only)</small></h3>
      <p>Each business app brings the accounts it needs, such as rent and service-charge income for estates or fee income for schools. Preview a pack, then add it. Packs only <b>add</b> accounts: nothing you already have is changed, renamed or removed, and a code that is already in use is skipped.</p>
      {!hasChart && <p role="alert">Load the standard chart of accounts first (the tools above), then come back to add an industry pack.</p>}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill,minmax(250px,1fr))", gap: 12, margin: "10px 0" }}>
        {cards.map((c) => (
          <article key={c.id} className="panel" style={{ borderColor: open?.id === c.id ? "var(--brand)" : undefined, display: "flex", flexDirection: "column", gap: 6 }}>
            <b>{c.title}</b>
            <small style={{ flex: 1 }}>{c.description}</small>
            <small>{c.accounts} accounts · {c.complete ? <span style={{ color: "#2e7d32" }}>fully added</span> : `${c.summary.new} to add`}{c.summary.conflict ? ` · ${c.summary.conflict} code(s) in use` : ""}</small>
            <button type="button" className="rbtn" disabled={!!busy} onClick={() => view(c.id)}>{busy === c.id ? "Opening…" : open?.id === c.id ? "Refresh preview" : "Preview"}</button>
          </article>))}
      </div>
      {busy && <Progress label={busy === "apply" ? "Adding accounts to the chart…" : "Reading the chart…"} />}
      {error && <p role="alert" style={{ color: "#b3261e" }}>{error}</p>}
      {done && <p role="status" style={{ color: "#2e7d32" }}>{done}</p>}
      {open && (
        <div>
          <h4>{open.title}</h4>
          <p><small>{open.summary.new} to add · {open.summary.exists} already there · {open.summary.conflict} code in use · {open.summary.blocked} blocked</small></p>
          <button type="button" className="mc-btn ghost" onClick={() => downloadCsv(`${open.title.replace(/[^A-Za-z0-9]+/g, "-")}-plan.csv`, ["Code", "Account", "Under", "Status", "Detail"], open.accounts.map((a) => [a.code, a.name, a.parent, STATUS[a.status].label, a.detail]))}>Download this plan (CSV)</button>
          <div style={{ maxHeight: 340, overflow: "auto", border: "1px solid var(--line)", borderRadius: "var(--radius)" }}>
            <table style={{ width: "100%", borderCollapse: "collapse" }}>
              <thead><tr><th style={{ textAlign: "left", padding: 6 }}>Code</th><th style={{ textAlign: "left", padding: 6 }}>Account</th><th style={{ textAlign: "left", padding: 6 }}>Under</th><th style={{ textAlign: "left", padding: 6 }}>Status</th></tr></thead>
              <tbody>{open.accounts.map((a) => (
                <tr key={a.code} title={a.detail || undefined}>
                  <td style={{ padding: "3px 6px", fontFamily: "monospace" }}>{a.code}</td>
                  <td style={{ padding: "3px 6px", fontWeight: a.is_group ? 700 : 400, paddingLeft: a.is_group ? 6 : 22 }}>{a.name}</td>
                  <td style={{ padding: "3px 6px" }}>{a.parent}</td>
                  <td style={{ padding: "3px 6px", color: STATUS[a.status].colour }}>{STATUS[a.status].label}{a.detail ? ` – ${a.detail}` : ""}</td>
                </tr>))}</tbody>
            </table>
          </div>
          <label style={{ display: "block", margin: "10px 0" }}><input type="checkbox" checked={sure} onChange={(e) => setSure(e.target.checked)} disabled={!!busy || !open.summary.new} /> I have reviewed this list and want to add the {open.summary.new} new account{open.summary.new === 1 ? "" : "s"} to this company's chart.</label>
          <button type="button" className="rbtn primary" disabled={!sure || !!busy || !open.summary.new || !hasChart} onClick={apply}>Add {open.summary.new} account{open.summary.new === 1 ? "" : "s"} to my chart</button>
        </div>)}
    </section>
  );
}
