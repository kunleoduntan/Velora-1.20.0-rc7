import { useEffect, useState } from "react";
import { errorMessage, standardChart } from "../api";
import Progress from "./Progress";
import type { ChartCompare, ChartRealign, ChartReset } from "../api";

type Choice = "align" | "add_missing" | "overwrite";
const sameName = (a: string, b: string) => a.split(/\s+/).join(" ").trim().toLowerCase() === b.split(/\s+/).join(" ").trim().toLowerCase();

/** What could not be added or corrected, why, and what to do about it. */
function SkippedList({ items }: { items?: { kind: string; key: string; action: string; reason: string; fix: string }[] }) {
  if (!items?.length) return null;
  return (
    <div role="alert" className="error">
      <b>{items.length} record(s) cannot be {items[0].action === "add" ? "added" : "changed"} yet:</b>
      <ul style={{ maxHeight: 200, overflow: "auto" }}>{items.slice(0, 100).map((i) => <li key={`${i.kind}-${i.key}`}><b>{i.kind} {i.key}</b>: {i.reason}{i.fix ? ` — ${i.fix}` : ""}</li>)}</ul>
    </div>
  );
}

const CHOICES: { id: Choice; title: string; text: string }[] = [
  { id: "align", title: "Align with the standard (recommended)", text: "Adds what is missing and corrects what differs, matching by code. Your own extra accounts are kept and nothing is deleted. Works even after posting." },
  { id: "add_missing", title: "Add what is missing only", text: "Adds the standard groups, accounts and statement rows you lack. Everything you already have stays exactly as it is." },
  { id: "overwrite", title: "Overwrite with the standard", text: "Deletes the chart and loads the standard one. Only possible while nothing has been posted, and you must type the company name to confirm." },
];

/** Compare / Align / Overwrite a company's chart of accounts with the standard IFRS chart. Shown to the administrator only: the server refuses everyone else, and this panel hides itself. */
export default function StandardChartTools() {
  const [allowed, setAllowed] = useState(false);
  const [postings, setPostings] = useState(false);
  const [choice, setChoice] = useState<Choice>("align");
  const [cmp, setCmp] = useState<ChartCompare | null>(null);
  const [realign, setRealign] = useState<ChartRealign | null>(null);
  const [reset, setReset] = useState<ChartReset | null>(null);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [done, setDone] = useState("");

  useEffect(() => { standardChart.status().then((s) => { setAllowed(true); setPostings(s.has_postings); }).catch(() => setAllowed(false)); }, []);
  if (!allowed) return null;

  async function run(label: string, fn: () => Promise<void>) {
    setBusy(label); setError(""); setDone("");
    try { await fn(); } catch (e) { setError(errorMessage(e)); } finally { setBusy(""); }
  }
  const total = (m: Record<string, number>) => Object.values(m).reduce((a, b) => a + b, 0);
  const pick = (c: Choice) => { setChoice(c); setRealign(null); setReset(null); setTyped(""); };
  const mode = choice === "add_missing" ? "add_missing" : "align";
  const lines = realign?.details ? Object.entries(realign.details).flatMap(([kind, d]) => [
    ...d.missing.map((m) => `Add ${kind}: ${m.label}`),
    ...(choice === "add_missing" ? [] : d.changed.map((c) => `Correct ${kind}: ${c.key} (${Object.keys(c.differences).join(", ")})`)),
  ]) : [];

  return (
    <section className="panel" aria-label="Standard chart of accounts">
      <h3>Standard chart of accounts <small>(administrator only)</small></h3>
      <p>Check this company's chart against the standard IFRS chart, then choose what should happen. Nothing changes until you confirm, and a backup of the current chart is saved to Finance Settings first.</p>
      <fieldset className="chart-choices" style={{ border: 0, padding: 0, margin: "8px 0" }}>
        <legend>What should happen?</legend>
        {CHOICES.map((c) => {
          const off = c.id === "overwrite" && postings;
          return (
            <label key={c.id} style={{ display: "block", margin: "6px 0", opacity: off ? .55 : 1 }}>
              <input type="radio" name="chart-choice" checked={choice === c.id} disabled={off || !!busy} onChange={() => pick(c.id)} /> <b>{c.title}</b>
              <small style={{ display: "block", marginLeft: 22 }}>{c.text}{off ? " Not available: transactions are already posted to this chart." : ""}</small>
            </label>
          );
        })}
      </fieldset>
      <div className="rbtns">
        <button type="button" className="rbtn" disabled={!!busy} onClick={() => run("compare", async () => { setCmp(await standardChart.compare()); setRealign(null); setReset(null); })}>Compare with standard</button>
        {choice !== "overwrite"
          ? <button type="button" className="rbtn" disabled={!!busy} onClick={() => run("preview", async () => { setRealign(await standardChart.realign(false, mode)); setReset(null); })}>Preview changes</button>
          : <button type="button" className="rbtn" disabled={!!busy || postings} onClick={() => run("resetpreview", async () => { setReset(await standardChart.reset(false)); setRealign(null); })}>Preview overwrite</button>}
      </div>
      {busy && <Progress label={busy === "realign" || busy === "reset" ? "Applying to the chart of accounts. Please keep this page open." : "Comparing with the standard chart…"} />}
      {error && <p role="alert" className="error">{error}</p>}
      {done && <p role="status">{done}</p>}
      {cmp && (
        <table aria-label="Comparison with the standard chart"><thead><tr><th>Kind</th><th>Missing</th><th>Different</th><th>Not in standard (kept)</th></tr></thead>
          <tbody>{Object.entries(cmp.summary).map(([k, v]) => <tr key={k}><td>{k}</td><td>{v.missing}</td><td>{v.changed}</td><td>{v.extra}</td></tr>)}</tbody></table>
      )}
      {realign && !realign.applied && (
        <div>
          <p>This would add <b>{total(realign.added)}</b>{choice === "add_missing" ? "" : <> and correct <b>{total(realign.corrected)}</b></>}; it keeps <b>{total(realign.left_alone)}</b> record(s) the standard does not know and deletes nothing.</p>
          {lines.length > 0 && <details><summary>What will change ({lines.length})</summary><ul style={{ maxHeight: 220, overflow: "auto" }}>{lines.slice(0, 300).map((l) => <li key={l}>{l}</li>)}</ul>{lines.length > 300 && <p><small>…and {lines.length - 300} more.</small></p>}</details>}
          <SkippedList items={realign.skipped} />
          {realign.protected.length > 0 && <ul>{realign.protected.map((p) => <li key={p.key}><b>{p.key}</b>: {p.reason}</li>)}</ul>}
          <button type="button" className="rbtn" disabled={!!busy || total(realign.added) + (choice === "add_missing" ? 0 : total(realign.corrected)) === 0} onClick={() => run("realign", async () => { const r = await standardChart.realign(true, mode); setRealign(null); setCmp(null); setDone(`Done: added ${total(r.added)}${choice === "add_missing" ? "" : `, corrected ${total(r.corrected)}`}${r.skipped?.length ? `; ${r.skipped.length} could not be done (listed below)` : ""}. Backup saved as ${r.backup}.`); setRealign(r.skipped?.length ? { ...r, applied: false } : null); })}>{choice === "add_missing" ? "Add the missing records" : "Apply alignment"}</button>
          {total(realign.added) + (choice === "add_missing" ? 0 : total(realign.corrected)) === 0 && <p role="status">The chart already matches the standard for this option.</p>}
        </div>
      )}
      {reset && !reset.applied && (
        <div>
          <p>Overwrite would <b>delete</b> {total(reset.will_delete)} record(s) and load {total(reset.will_load)} from the standard. Type the company name <b>{reset.confirm_with}</b> to confirm.</p>
          <input aria-label="Type the company name to confirm" value={typed} onChange={(e) => setTyped(e.target.value)} />
          <button type="button" className="rbtn" disabled={!!busy || !sameName(typed, reset.confirm_with)} onClick={() => run("reset", async () => { const r = await standardChart.reset(true, typed.trim()); setReset(null); setTyped(""); setDone(`Chart overwritten with the standard. Backup saved as ${r.backup}.`); })}>Overwrite the chart</button>
        </div>
      )}
    </section>
  );
}
