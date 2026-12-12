import { useEffect, useMemo, useState } from "react";
import { downloadBlob, errorMessage, migrationCentre } from "../api";
import type { MigrationApp, MigrationCatalogue } from "../api";
import StandardChartTools from "./StandardChartTools";
import ChartPacks from "./ChartPacks";
import Icon from "../ui/Icon";

/** Download a starter package for a new company: one import file per master DocType (headings, Instructions, sample lines), in the order to load them. */
export default function MigrationCentre() {
  const [cat, setCat] = useState<MigrationCatalogue | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [samples, setSamples] = useState(5);
  const [format, setFormat] = useState<"xlsx" | "csv">("xlsx");
  const [withTx, setWithTx] = useState(false);
  const [standard, setStandard] = useState(true);
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState<string>("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [note, setNote] = useState("");

  useEffect(() => { migrationCentre.catalogue().then((c) => { setCat(c); setSamples(c.samples_default); }).catch((e) => setError(errorMessage(e))); }, []);

  const q = search.trim().toLowerCase();
  const visible = (a: MigrationApp) => a.modules.map((m) => ({ ...m, doctypes: m.doctypes.filter((d) => (withTx || d.kind === "master") && (!q || d.name.toLowerCase().includes(q))) })).filter((m) => m.doctypes.length);
  const namesOf = (a: MigrationApp) => visible(a).flatMap((m) => m.doctypes.map((d) => d.name));
  const apps = useMemo(() => (cat?.apps ?? []).filter((a) => !q || namesOf(a).length), [cat, q, withTx]); // eslint-disable-line react-hooks/exhaustive-deps

  function toggle(names: string[], on: boolean) { setPicked((p) => { const n = new Set(p); names.forEach((x) => (on ? n.add(x) : n.delete(x))); return n; }); }

  async function download(label: string, body: { apps?: string[]; doctypes?: string[] }) {
    setBusy(label); setError(""); setNote("");
    try {
      const r = await migrationCentre.download({ ...body, samples, format, masters_only: !withTx, standard_sets: standard });
      downloadBlob(r.blob, r.filename);
      setNote(`${r.filename} downloaded: ${r.files} import file${r.files === 1 ? "" : "s"}${r.skipped ? `, ${r.skipped} not included (the START-HERE page inside says why)` : ""}.`);
    } catch (e) { setError(errorMessage(e)); } finally { setBusy(""); }
  }

  if (!cat) return <div className="panel"><h1>Migration Package Centre</h1>{error ? <div className="error" role="alert">{error}</div> : <p className="muted">Loading…</p>}</div>;
  return (
    <div className="panel">
      <div className="page-head"><div className="titles"><h1>Migration Package Centre</h1>
        <span className="muted">Download the files you need to load a new company: one Excel file per master (customers, suppliers, items, the chart of accounts and so on), each with its headings, instructions and sample lines, and a LOAD-ORDER.csv that says which to load first.</span></div></div>
      {error && <div className="error" role="alert">{error}</div>}
      {note && <div className="success" role="status">{note}</div>}
      <div className="banner" role="note"><b>The sample lines are fictional.</b> They show what a correct line looks like. Delete them, add your own data, then load each file with <i>Import</i> on its DocType. Press <i>Check file</i> first: it saves nothing.</div>

      <div className="admin-card" style={{ display: "flex", gap: 18, flexWrap: "wrap", alignItems: "end", margin: "12px 0" }}>
        <label>Sample lines per file<br /><input type="number" min={0} max={cat.samples_max} value={samples} aria-label="Sample lines per file" onChange={(e) => setSamples(Math.max(0, Math.min(cat.samples_max, Number(e.target.value) || 0)))} style={{ width: 80 }} /></label>
        <label>File type<br /><select value={format} aria-label="File type" onChange={(e) => setFormat(e.target.value as "xlsx" | "csv")}><option value="xlsx">Excel (.xlsx, with instructions)</option><option value="csv">CSV (.csv)</option></select></label>
        <label><input type="checkbox" checked={withTx} onChange={(e) => setWithTx(e.target.checked)} /> Also list transactions (invoices, orders)</label>
        <label title="The complete IFRS chart of accounts, account groups, statement rows and statement mapping, instead of five sample lines"><input type="checkbox" checked={standard} onChange={(e) => setStandard(e.target.checked)} /> Include the complete standard chart of accounts and statement mapping</label>
        <label style={{ flex: 1, minWidth: 200 }}>Find a DocType<br /><input type="search" value={search} placeholder="for example Customer or Account" aria-label="Find a DocType" onChange={(e) => setSearch(e.target.value)} style={{ width: "100%" }} /></label>
      </div>

      {apps.map((a) => {
        const names = namesOf(a); const chosen = names.filter((n) => picked.has(n)).length;
        return (
          <section className="admin-card" key={a.app} style={{ marginBottom: 12 }}>
            <div style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
              <h2 style={{ margin: 0, flex: 1 }}>{a.title} <span className="mc-chip">{a.masters} masters{withTx ? ` · ${a.total} DocTypes` : ""}</span></h2>
              <button type="button" className="mc-btn primary" disabled={!!busy || !names.length} onClick={() => download(a.app, { apps: [a.app] })}><Icon name="download" size={15} />{busy === a.app ? "Preparing…" : `Download all ${names.length} masters`}</button>
              <button type="button" className="mc-btn ghost" onClick={() => setOpen(open === a.app ? "" : a.app)} aria-expanded={open === a.app}><Icon name="sheet" size={15} />{open === a.app ? "Hide list" : "Choose DocTypes"}</button>
            </div>
            {open === a.app && <div style={{ marginTop: 10 }}>
              <div style={{ display: "flex", gap: 10, marginBottom: 6 }}><button type="button" className="mc-btn small ghost" onClick={() => toggle(names, true)}>Select all</button><button type="button" className="mc-btn small ghost" onClick={() => toggle(names, false)}>Select none</button><span className="muted">{chosen} of {names.length} selected</span></div>
              {visible(a).map((m) => <details key={m.module} open><summary><b>{m.module}</b> <span className="muted">({m.doctypes.length})</span></summary>
                <ul style={{ listStyle: "none", paddingLeft: 12, columns: "2 280px" }}>{m.doctypes.map((d) =>
                  <li key={d.name}><label title={d.links.length ? `Needs: ${d.links.join(", ")}` : undefined}><input type="checkbox" disabled={!d.can_create} checked={picked.has(d.name)} onChange={(e) => toggle([d.name], e.target.checked)} /> {d.name}
                    {d.curated && <span className="muted"> · ready-made samples</span>}{d.kind === "transaction" && <span className="muted"> · transaction</span>}{!d.can_create && <span className="muted"> · you may not create these</span>}</label></li>)}</ul></details>)}
            </div>}
          </section>);
      })}
      {!apps.length && <p className="muted">Nothing matches “{search}”.</p>}

      <div className="mc-dock">
        <span>{picked.size ? <><b>{picked.size}</b> DocType{picked.size === 1 ? "" : "s"} selected</> : "Choose DocTypes above, or use a one-click button on an app"}</span>
        <span className="mc-dock-actions">{picked.size > 0 && <button type="button" className="mc-btn ghost" onClick={() => setPicked(new Set())}>Clear</button>}
        <button type="button" className="mc-btn primary" disabled={!picked.size || !!busy} onClick={() => download("selected", { doctypes: [...picked] })}><Icon name="download" size={15} />{busy === "selected" ? "Preparing…" : "Download selected package"}</button></span>
      </div>
      <StandardChartTools />
      <ChartPacks />
    </div>
  );
}
