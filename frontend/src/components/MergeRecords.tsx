import { useEffect, useState } from "react";
import { errorMessage, mergeRecords } from "../api";
import type { MergeCompare, MergeGroup, MergeLog, MergePreview } from "../api";

const show = (v: unknown) => (v === null || v === undefined || v === "" ? "—" : typeof v === "object" ? JSON.stringify(v) : String(v));

/** Find duplicates, compare them side by side, choose the one to keep, see exactly what will move, then merge (and undo if needed). */
export default function MergeRecords({ initialDoctype }: { initialDoctype?: string }) {
  const [types, setTypes] = useState<{ name: string; popular: boolean }[]>([]);
  const [doctype, setDoctype] = useState(initialDoctype || "Customer");
  const [groups, setGroups] = useState<MergeGroup[] | null>(null), [meta, setMeta] = useState("");
  const [picked, setPicked] = useState<string[]>([]), [keep, setKeep] = useState("");
  const [cmp, setCmp] = useState<MergeCompare | null>(null), [pv, setPv] = useState<MergePreview | null>(null);
  const [fill, setFill] = useState(true), [confirm, setConfirm] = useState("");
  const [hist, setHist] = useState<MergeLog[]>([]), [busy, setBusy] = useState(false), [error, setError] = useState(""), [done, setDone] = useState("");
  const guard = async (fn: () => Promise<void>) => { setBusy(true); setError(""); try { await fn(); } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); } };
  const loadHistory = () => mergeRecords.history(doctype).then(setHist).catch(() => setHist([]));
  useEffect(() => { void mergeRecords.doctypes().then(setTypes).catch(e => setError(errorMessage(e))); }, []);
  useEffect(() => { setGroups(null); setPicked([]); setCmp(null); setPv(null); setDone(""); void loadHistory(); }, [doctype]); // eslint-disable-line react-hooks/exhaustive-deps
  const scan = () => guard(async () => { const r = await mergeRecords.duplicates(doctype); setGroups(r.groups); setMeta(`${r.scanned} records scanned by ${r.checked_by.join(", ").replace(/_/g, " ")}`); setDone(""); });
  const choose = (names: string[]) => guard(async () => {
    setPicked(names); setConfirm(""); setPv(null); setDone("");
    const c = await mergeRecords.compare(doctype, names); setCmp(c); setKeep(c.suggested_keep);
    setPv(await mergeRecords.preview(doctype, c.suggested_keep, names.filter(n => n !== c.suggested_keep), fill));
  });
  const pickKeep = (k: string) => guard(async () => { setKeep(k); setConfirm(""); setPv(await mergeRecords.preview(doctype, k, picked.filter(n => n !== k), fill)); });
  const toggleFill = (v: boolean) => guard(async () => { setFill(v); setPv(await mergeRecords.preview(doctype, keep, picked.filter(n => n !== keep), v)); });
  const merge = () => guard(async () => {
    const r = await mergeRecords.apply(doctype, keep, picked.filter(n => n !== keep), confirm, fill);
    setDone(`Merged into ${keep}. ${r.repointed} reference(s) moved.`); setCmp(null); setPv(null); setPicked([]);
    setGroups(g => (g || []).filter(x => !x.records.some(rec => picked.includes(rec.name)))); void loadHistory();
  });
  const undo = (id: string) => guard(async () => { const r = await mergeRecords.undo(id); setDone(`Undone: ${r.restored.join(", ")} restored.`); void loadHistory(); });
  const toggle = (n: string) => setPicked(p => p.includes(n) ? p.filter(x => x !== n) : [...p, n]);
  return (
    <div className="panel">
      <div className="page-head"><div><h1>Merge Records</h1><p className="muted">Combine duplicate customers, suppliers, accounts, items and other master records. Every document that used a duplicate is moved to the one you keep, in one step, and you can undo it.</p></div></div>
      <div className="brc-bar">
        <label>Record type<select value={doctype} onChange={e => setDoctype(e.target.value)}>{types.map(t => <option key={t.name}>{t.name}</option>)}{!types.length && <option>{doctype}</option>}</select></label>
        <button className="rbtn primary" disabled={busy} onClick={() => void scan()}>{busy && !cmp ? "Working…" : "Find duplicates"}</button>
      </div>
      {error && <div className="error" role="alert">{error}</div>}
      {done && <div className="brc-diff" role="status">{done}</div>}
      {groups && <>
        <p className="muted">{groups.length ? `${groups.length} possible group(s). ${meta}.` : `No duplicates found. ${meta}.`} You can also tick any records yourself below.</p>
        {groups.map((g, i) => (
          <div className="brc-group" key={i}>
            <header><strong>{g.records.map(r => r.label).join("  ·  ")}</strong><span className="muted">{g.reasons.join("; ")}</span></header>
            <p>{g.records.map(r => <span key={r.name} className="brc-pill" style={{ marginRight: 6 }}>{r.name}{r.disabled ? " (disabled)" : ""}</span>)}</p>
            <button className="rbtn" disabled={busy} onClick={() => void choose(g.records.map(r => r.name))}>Review and merge</button>
          </div>
        ))}
      </>}
      {cmp && <section className="admin-card">
        <h2>Choose the record to keep</h2>
        <div className="table-wrap"><table>
          <thead><tr><th>Field</th>{cmp.records.map(n => <th key={n}><label><input type="radio" name="keep" checked={keep === n} onChange={() => void pickKeep(n)} /> Keep {n}</label><br /><small className="muted">used in {cmp.used_by[n] ?? 0} place(s)</small></th>)}</tr></thead>
          <tbody>{cmp.fields.filter(f => f.differs || f.has_blank).map(f => <tr key={f.field}><td>{f.label}</td>{cmp.records.map(n => <td key={n} style={f.differs ? { background: "var(--surface-2,#eef2f7)" } : undefined}>{show(f.values[n])}</td>)}</tr>)}</tbody>
        </table></div>
        {pv && <>
          {pv.blockers.map((b, i) => <div className="error" role="alert" key={i}>{b}</div>)}
          {pv.warnings.map((w, i) => <div className="brc-diff" key={i}>{w}</div>)}
          <h3>What will change</h3>
          {pv.references.length ? <div className="table-wrap"><table><thead><tr><th>Where</th><th>Field</th><th className="num">Rows</th></tr></thead>
            <tbody>{pv.references.map((r, i) => <tr key={i}><td>{r.holder}</td><td>{r.field}</td><td className="num">{r.count}</td></tr>)}</tbody></table></div> : <p className="muted">Nothing else uses these records.</p>}
          <label><input type="checkbox" checked={fill} onChange={e => void toggleFill(e.target.checked)} /> Fill {keep}'s empty fields from the others{fill && Object.keys(pv.fill).length ? `: ${Object.values(pv.fill).map(f => f.label).join(", ")}` : ""}</label>
          <p className="muted">{pv.total_rows} row(s) will move to {keep}. The others go to the Recycle Bin. {pv.undoable === false ? "This merge is too large to undo." : "You can undo it."}</p>
          <div className="brc-bar"><label>Type <strong>{keep}</strong> to confirm<input value={confirm} onChange={e => setConfirm(e.target.value)} /></label>
            <button className="rbtn primary" disabled={busy || !pv.ok || confirm.trim().toLowerCase() !== keep.toLowerCase()} onClick={() => void merge()}>Merge {picked.length - 1} into {keep}</button></div>
        </>}
      </section>}
      {!cmp && groups && <div className="brc-bar"><button className="rbtn" disabled={busy || picked.length < 2} onClick={() => void choose(picked)}>Merge the {picked.length} records I tick</button></div>}
      <h2>Recent merges</h2>
      {hist.length === 0 ? <p className="muted">None yet.</p> : <div className="table-wrap"><table><thead><tr><th>When</th><th>Kept</th><th>Merged</th><th className="num">Rows moved</th><th>By</th><th /></tr></thead>
        <tbody>{hist.map(h => <tr key={h.id}><td>{new Date(h.created_on).toLocaleString()}</td><td>{h.keep}</td><td>{h.merged.join(", ")}</td><td className="num">{h.repointed}</td><td>{h.actor}</td>
          <td>{h.status === "Merged" ? <button className="rbtn" disabled={busy || !h.undoable} onClick={() => void undo(h.id)}>Undo</button> : <span className="muted">{h.status}</span>}</td></tr>)}</tbody></table></div>}
    </div>
  );
}
