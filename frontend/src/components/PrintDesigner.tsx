import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, errorMessage } from "../api";
import type { Letterhead, PrintDesignerCatalogue, PrintFormatSettings, PrintGalleryItem, PrintPreviewResult } from "../api";
import type { Field, Meta } from "../types";
import { printUrl } from "./PrintDialog";

type SavedFormat = { id: string; name: string; doctype: string; template: string; settings: PrintFormatSettings | null };
type Draft = { id?: string; name: string; doctype: string; template: string; settings: PrintFormatSettings };
type Pane = "html" | "css" | "page" | "help";

const BLANK_TEMPLATE = `<div class="doc-title">
  <h1>{{ doc.doctype or "Document" }} {{ doc.name }}</h1>
</div>

<table>
  <tbody>
    <tr><th>Date</th><td>{{ doc.posting_date }}</td></tr>
  </tbody>
</table>
`;

const SNIPPETS: { label: string; code: string }[] = [
  { label: "Company header (brand)", code: "{{ brand.header }}\n" },
  { label: "Logo", code: "{{ brand.logo_html }}" },
  { label: "Two-column details", code: '<div style="display:flex;gap:16px">\n  <div style="flex:1"><b>Customer</b><br>{{ doc.customer_name or doc.customer }}</div>\n  <div style="flex:1;text-align:right"><b>{{ doc.name }}</b><br>{{ doc.posting_date }}</div>\n</div>\n' },
  { label: "Line items table", code: '<table>\n  <thead><tr><th>#</th><th>Item</th><th style="text-align:right">Qty</th><th style="text-align:right">Rate</th><th style="text-align:right">Amount</th></tr></thead>\n  <tbody>\n  {% for row in doc.items %}\n    <tr><td>{{ loop.index }}</td><td>{{ row.item_name or row.description or row.item_code }}</td><td style="text-align:right">{{ row.qty }}</td><td style="text-align:right">{{ row.get_formatted("rate") }}</td><td style="text-align:right">{{ row.get_formatted("amount") }}</td></tr>\n  {% else %}\n    <tr><td colspan="5">No lines</td></tr>\n  {% endfor %}\n  </tbody>\n</table>\n' },
  { label: "Totals box", code: '<table style="width:45%;margin-left:auto">\n  <tr><td>Net total</td><td style="text-align:right">{{ doc.get_formatted("net_total") }}</td></tr>\n  <tr><td>Tax</td><td style="text-align:right">{{ doc.get_formatted("total_taxes_and_charges") }}</td></tr>\n  <tr><th>Total</th><th style="text-align:right">{{ doc.get_formatted("grand_total") }}</th></tr>\n</table>\n' },
  { label: "Amount in words", code: '{% if doc.grand_total %}<p><b>In words:</b> {{ frappe.utils.money_in_words(doc.grand_total, doc.currency) }}</p>{% endif %}\n' },
  { label: "Status badge", code: '<span class="badge badge-{{ (doc.status or "draft")|lower|replace(" ", "-") }}">{{ doc.status or "Draft" }}</span>' },
  { label: "Signature blocks", code: '<div style="display:flex;gap:24px;margin-top:40px">\n  <div style="flex:1;border-top:1px solid #777;text-align:center;padding-top:4px">Prepared by</div>\n  <div style="flex:1;border-top:1px solid #777;text-align:center;padding-top:4px">Approved by</div>\n  <div style="flex:1;border-top:1px solid #777;text-align:center;padding-top:4px">Received by</div>\n</div>\n' },
  { label: "If / else", code: "{% if doc.status == 'Paid' %}\n  \n{% else %}\n  \n{% endif %}\n" },
  { label: "Page break", code: '<div style="page-break-after:always"></div>\n' },
  { label: "Footer line", code: "{{ brand.footer }}\n" },
];

const CSS_STARTER = `/* Your own styles for this format. Brand colours are available on the page as the letterhead's colours; use them or your own. */
table { border-collapse: collapse; width: 100%; }
th, td { border: 1px solid #d8dee6; padding: 6px 8px; }
th { background: #f3f6fa; text-align: left; }
.badge { padding: 2px 10px; border-radius: 99px; background: #eef; font-size: 11px; text-transform: uppercase; }
`;

const HELP = [
  ["{{ doc.field }}", "A field of the document. A missing field prints nothing instead of failing."],
  ["{{ doc.get_formatted('grand_total') }}", "The value formatted the way the Desk shows it (money with thousands separators, dates as dd-MM-yyyy)."],
  ["{% for row in doc.items %} … {% endfor %}", "Repeat for each line of the first table. Use {% else %} for the empty case; row.get_formatted('rate') works on lines."],
  ["{{ doc.taxes }}", "The tax summary rows (account_head, rate, tax_amount) worked out from the lines."],
  ["{{ brand.company_name }}  {{ brand.primary }}", "The company's print branding (Settings → Branding): name, address, phone, email, tax id, colours, font, logo, tagline."],
  ["{{ brand.header }}  {{ brand.footer }}  {{ brand.logo_html }}", "Ready-made letterhead pieces from the branding settings."],
  ["{{ frappe.utils.money_in_words(doc.grand_total, doc.currency) }}", "Amount in words. Also: formatdate, get_today, now_datetime, flt, cint, rounded, add_days, date_diff, cstr."],
  ["{{ value|money }}  {{ date|date('dd-MM-yyyy') }}", "Filters for money and dates, plus all the standard Jinja filters (default, round, replace, upper, lower, join, length…)."],
  ["{% set total = doc.items|sum(attribute='amount') %}", "Compute values. Variables set inside a loop do not leak out of it (Jinja rule): use sum(attribute=…) or a namespace."],
];

const PAPER_PX: Record<string, [number, number]> = { A4: [794, 1123], A5: [559, 794], A3: [1123, 1587], Letter: [816, 1056], Legal: [816, 1344] };

export default function PrintDesigner() {
  const [view, setView] = useState<"formats" | "letterheads">("formats");
  const [formats, setFormats] = useState<SavedFormat[]>([]);
  const [cat, setCat] = useState<PrintDesignerCatalogue | null>(null);
  const [gallery, setGallery] = useState<PrintGalleryItem[]>([]);
  const [letterheads, setLetterheads] = useState<Letterhead[]>([]);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [pristine, setPristine] = useState("");
  const [pane, setPane] = useState<Pane>("html");
  const [search, setSearch] = useState("");
  const [meta, setMeta] = useState<Meta | null>(null);
  const [records, setRecords] = useState<string[]>([]);
  const [record, setRecord] = useState("");
  const [preview, setPreview] = useState<PrintPreviewResult | null>(null);
  const [zoom, setZoom] = useState(0.7);
  const [showGallery, setShowGallery] = useState(false);
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const editor = useRef<HTMLTextAreaElement>(null);
  const seq = useRef(0);

  const load = useCallback(async () => {
    const [f, c, g, l] = await Promise.all([api.printFormats(), api.printDesignerCatalogue(), api.printDesignerGallery(), api.printLetterheads()]);
    setFormats(f as SavedFormat[]); setCat(c); setGallery(g); setLetterheads(l);
  }, []);
  useEffect(() => { load().catch((e) => setError(errorMessage(e))); }, [load]);

  const dirty = !!draft && JSON.stringify(draft) !== pristine;
  const open = (d: Draft) => { setDraft(d); setPristine(JSON.stringify(d)); setPreview(null); setNote(""); setError(""); setRecord(""); };
  const guard = () => !dirty || window.confirm("Discard the unsaved changes to this format?");
  const edit = (f: SavedFormat) => { if (guard()) open({ id: f.id, name: f.name, doctype: f.doctype, template: f.template, settings: { ...(f.settings ?? {}) } }); };
  const fresh = (from?: PrintGalleryItem) => { if (guard()) open({ name: from ? from.title : "", doctype: draft?.doctype ?? "", template: from ? from.template : BLANK_TEMPLATE, settings: { ...(from?.settings ?? {}) } }); setShowGallery(false); };

  // The fields of the chosen document type feed the palette and the record picker.
  const doctype = draft?.doctype ?? "";
  useEffect(() => {
    setMeta(null); setRecords([]);
    if (!doctype || !cat?.doctypes.includes(doctype)) return;
    let live = true;
    api.meta(doctype).then((m) => { if (live) setMeta(m); }).catch(() => undefined);
    api.list(doctype, { limit: 25, order_by: "modified desc" } as never).then((rows) => { if (live) setRecords(rows.map((r) => String((r as { name?: string }).name ?? "")).filter(Boolean)); }).catch(() => undefined);
    return () => { live = false; };
  }, [doctype, cat]);

  // Live preview: the server renders it (the same code a real print runs), so what is seen here is what prints.
  const watch = draft ? JSON.stringify([draft.doctype, draft.template, draft.settings, record]) : "";
  useEffect(() => {
    if (!draft || !draft.doctype || !draft.template || !cat?.doctypes.includes(draft.doctype)) { setPreview(null); return; }
    const mine = ++seq.current;
    const t = setTimeout(() => {
      api.printDesignerPreview({ doctype: draft.doctype, template: draft.template, settings: draft.settings, name: record || undefined })
        .then((r) => { if (mine === seq.current) setPreview(r); })
        .catch((e) => { if (mine === seq.current) setPreview({ ok: false, error: errorMessage(e), line: null, source: "" }); });
    }, 450);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [watch, cat]);

  const insert = (code: string) => {
    const el = editor.current;
    if (!el || !draft) return;
    el.focus();
    const start = el.selectionStart, end = el.selectionEnd;
    el.setRangeText(code, start, end, "end");
    const value = el.value;
    setDraft(pane === "css" ? { ...draft, settings: { ...draft.settings, css: value } } : { ...draft, template: value });
  };
  const fieldCode = (f: Field) => `{{ doc.${f.fieldname} }}`;
  const tableCode = (f: Field) => `{% for row in doc.${f.fieldname} %}\n  <div>{{ loop.index }}. {{ row.item_code or row.name }}</div>\n{% endfor %}\n`;

  async function save() {
    if (!draft) return;
    if (!draft.name.trim() || !draft.doctype.trim()) { setError("Give the format a name and choose its document type."); return; }
    setBusy("save"); setError(""); setNote("");
    try {
      const saved = await api.savePrintFormat({ id: draft.id, name: draft.name.trim(), doctype: draft.doctype, template: draft.template, settings: draft.settings });
      await load();
      open({ ...draft, id: saved.id });
      setNote("Saved. It now appears in the Print button of every " + draft.doctype + ".");
    } catch (e) { setError(errorMessage(e)); } finally { setBusy(""); }
  }
  async function remove() {
    if (!draft?.id || !window.confirm(`Delete the print format "${draft.name}"?`)) return;
    setBusy("delete"); setError("");
    try { await api.deletePrintFormat(draft.id); await load(); setDraft(null); setPristine(""); } catch (e) { setError(errorMessage(e)); } finally { setBusy(""); }
  }
  const duplicate = () => { if (draft) open({ name: `${draft.name} (copy)`, doctype: draft.doctype, template: draft.template, settings: { ...draft.settings, default: false, bundled: false } }); };
  const testPrint = () => { if (draft?.id && record) window.open(printUrl(draft.id, draft.doctype, [record], false), "_blank", "noopener"); };

  const grouped = useMemo(() => {
    const q = search.trim().toLowerCase();
    const map = new Map<string, SavedFormat[]>();
    for (const f of formats) if (!q || f.name.toLowerCase().includes(q) || f.doctype.toLowerCase().includes(q)) map.set(f.doctype, [...(map.get(f.doctype) ?? []), f]);
    return [...map.entries()].sort(([a], [b]) => a.localeCompare(b));
  }, [formats, search]);

  const page = draft?.settings.page ?? { size: "A4", orientation: "portrait" as const, margin_mm: 12 };
  const [pw, ph] = PAPER_PX[page.size] ?? PAPER_PX.A4;
  const width = page.orientation === "landscape" ? ph : pw, height = page.orientation === "landscape" ? pw : ph;
  const setPage = (patch: Partial<typeof page>) => draft && setDraft({ ...draft, settings: { ...draft.settings, page: { ...page, ...patch } } });

  return (
    <div className="pd">
      <style>{CSS}</style>
      <div className="pd-tabs" role="tablist">
        <button role="tab" aria-selected={view === "formats"} className={view === "formats" ? "active" : ""} onClick={() => setView("formats")}>Print formats</button>
        <button role="tab" aria-selected={view === "letterheads"} className={view === "letterheads" ? "active" : ""} onClick={() => setView("letterheads")}>Letterheads</button>
      </div>
      {error && <div className="error" role="alert">{error}</div>}
      {note && <div role="status" className="pd-note">{note}</div>}

      {view === "letterheads" ? <Letterheads items={letterheads} onSaved={(l) => { setLetterheads(l); setNote("Letterheads saved."); }} doctype={cat?.doctypes[0] ?? ""} onError={setError} /> : (
        <div className="pd-grid">
          <aside className="pd-list">
            <div className="pd-actions"><button className="rbtn primary" onClick={() => fresh()}>New format</button><button className="rbtn" onClick={() => setShowGallery(true)}>From a starter design</button></div>
            <input aria-label="Search print formats" placeholder="Search formats…" value={search} onChange={(e) => setSearch(e.target.value)} />
            {grouped.map(([dt, list]) => <div key={dt}><h4>{dt}</h4>{list.map((f) => (
              <button key={f.id} className={`pd-item${draft?.id === f.id ? " on" : ""}`} onClick={() => edit(f)}>
                <span>{f.name}</span>{f.settings?.default && <em>default</em>}{f.settings?.bundled && <em>shipped</em>}
              </button>))}</div>)}
            {!grouped.length && <p className="muted">No print formats yet. Start from a starter design.</p>}
          </aside>

          {!draft ? <section className="pd-empty"><h2>Design your own print formats</h2><p>Write HTML with Jinja and CSS, give it a letterhead and page setup, and watch the result update beside the code. Choose a format on the left, or start from one of the starter designs.</p><button className="rbtn primary" onClick={() => setShowGallery(true)}>Browse starter designs</button></section> : (
            <>
              <section className="pd-editor">
                <div className="pd-bar">
                  <input aria-label="Format name" placeholder="Format name" value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
                  <input aria-label="Document type" list="pd-doctypes" placeholder="Document type" value={draft.doctype} onChange={(e) => setDraft({ ...draft, doctype: e.target.value })} />
                  <datalist id="pd-doctypes">{cat?.doctypes.map((d) => <option key={d} value={d} />)}</datalist>
                  <select aria-label="Letterhead" value={draft.settings.letterhead ?? "default"} onChange={(e) => setDraft({ ...draft, settings: { ...draft.settings, letterhead: e.target.value } })}>
                    <option value="default">Default letterhead</option><option value="none">No letterhead</option>
                    {letterheads.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
                  </select>
                  <label className="pd-check"><input type="checkbox" checked={!!draft.settings.default} onChange={(e) => setDraft({ ...draft, settings: { ...draft.settings, default: e.target.checked } })} /> Default for this type</label>
                </div>
                <div className="pd-bar">
                  <button className="rbtn primary" disabled={!!busy || !dirty && !!draft.id} onClick={save}>{busy === "save" ? "Saving…" : "Save"}</button>
                  <button className="rbtn" onClick={duplicate} disabled={!draft.template}>Duplicate</button>
                  <button className="rbtn" onClick={testPrint} disabled={!draft.id || !record || dirty} title={!record ? "Choose a record to print" : dirty ? "Save first" : ""}>Print this record</button>
                  {draft.id && <button className="rbtn" onClick={remove} disabled={!!busy || !!draft.settings.bundled} title={draft.settings.bundled ? "Shipped with an application: duplicate it to make your own" : ""}>Delete</button>}
                  {dirty && <small className="muted">Unsaved changes</small>}
                </div>
                <div className="pd-tabs small" role="tablist">
                  {(["html", "css", "page", "help"] as Pane[]).map((p) => <button key={p} role="tab" aria-selected={pane === p} className={pane === p ? "active" : ""} onClick={() => setPane(p)}>{{ html: "HTML + Jinja", css: "CSS", page: "Page setup", help: "Cheat sheet" }[p]}</button>)}
                </div>
                {(pane === "html" || pane === "css") && (
                  <div className="pd-code">
                    <textarea ref={editor} aria-label={pane === "html" ? "HTML template" : "CSS"} spellCheck={false} wrap="off"
                      value={pane === "html" ? draft.template : draft.settings.css ?? ""}
                      placeholder={pane === "css" ? CSS_STARTER : ""}
                      onKeyDown={(e) => { if (e.key === "Tab") { e.preventDefault(); insert("  "); } }}
                      onChange={(e) => setDraft(pane === "html" ? { ...draft, template: e.target.value } : { ...draft, settings: { ...draft.settings, css: e.target.value } })} />
                    <div className="pd-palette">
                      {pane === "html" && <>
                        <h4>Insert</h4>
                        <select aria-label="Insert a block" value="" onChange={(e) => { const s = SNIPPETS[Number(e.target.value)]; if (s) insert(s.code); }}>
                          <option value="">Building blocks…</option>{SNIPPETS.map((s, i) => <option key={s.label} value={i}>{s.label}</option>)}
                        </select>
                        <h4>Fields of {draft.doctype || "the document"}</h4>
                        <div className="pd-fields">
                          {!meta && <small className="muted">Choose a document type to list its fields.</small>}
                          {meta?.fields.filter((f) => !["Section Break", "Column Break", "Tab Break"].includes(f.fieldtype as string)).map((f) =>
                            <button key={f.fieldname} title={f.fieldtype as string} onClick={() => insert((f.fieldtype as string) === "Table" ? tableCode(f) : fieldCode(f))}>{f.label || f.fieldname}{(f.fieldtype as string) === "Table" ? " ▤" : ""}</button>)}
                        </div>
                      </>}
                      {pane === "css" && <><h4>CSS tips</h4><small className="muted">Styles apply to this format only. Use <code>@media print</code> for print-only rules. The page size and margins come from Page setup.</small>
                        <button className="rbtn" onClick={() => insert(CSS_STARTER)}>Insert starter styles</button></>}
                    </div>
                  </div>
                )}
                {pane === "page" && (
                  <div className="pd-page">
                    <label>Paper <select value={page.size} onChange={(e) => setPage({ size: e.target.value })}>{(cat?.page_sizes ?? Object.keys(PAPER_PX)).map((s) => <option key={s}>{s}</option>)}</select></label>
                    <label>Orientation <select value={page.orientation} onChange={(e) => setPage({ orientation: e.target.value as "portrait" | "landscape" })}><option value="portrait">Portrait</option><option value="landscape">Landscape</option></select></label>
                    <label>Margin (mm) <input type="number" min={0} max={40} value={page.margin_mm} onChange={(e) => setPage({ margin_mm: Math.max(0, Math.min(40, Number(e.target.value) || 0)) })} /></label>
                    <p className="muted">Applies when the page is printed or saved as PDF from the browser. The letterhead is chosen at the top of the editor.</p>
                  </div>
                )}
                {pane === "help" && <div className="pd-help"><table><tbody>{HELP.map(([c, d]) => <tr key={c}><td><code>{c}</code></td><td>{d}</td></tr>)}</tbody></table></div>}
              </section>

              <section className="pd-preview" aria-label="Live preview">
                <div className="pd-bar">
                  <select aria-label="Preview with" value={record} onChange={(e) => setRecord(e.target.value)}>
                    <option value="">Sample data</option>{records.map((r) => <option key={r} value={r}>{r}</option>)}
                  </select>
                  <label className="pd-check">Zoom <input type="range" min={0.3} max={1.2} step={0.05} value={zoom} onChange={(e) => setZoom(Number(e.target.value))} /> {Math.round(zoom * 100)}%</label>
                </div>
                {preview && !preview.ok && <div className="error" role="alert">{preview.line ? `Line ${preview.line}: ` : ""}{preview.error}</div>}
                <div className="pd-paper" style={{ width: width * zoom, height: height * zoom }}>
                  {preview?.ok
                    ? <iframe title="Print preview" sandbox="" srcDoc={preview.html} style={{ width, height, transform: `scale(${zoom})`, transformOrigin: "0 0" }} />
                    : <p className="muted" style={{ padding: 16 }}>{draft.doctype ? "Type or choose a template and the preview appears here." : "Choose a document type to see a preview."}</p>}
                </div>
                <small className="muted">{preview?.ok ? (preview.source === "sample" ? "Showing generated sample data." : `Showing ${preview.source}.`) : ""}</small>
              </section>
            </>
          )}
        </div>
      )}

      {showGallery && (
        <div className="pd-modal" role="dialog" aria-label="Starter designs" onClick={() => setShowGallery(false)}>
          <div onClick={(e) => e.stopPropagation()}>
            <h3>Starter designs</h3><p className="muted">Pick one, then adjust it. Colours, logo and company details come from your print branding.</p>
            <div className="pd-cards">{gallery.map((g) => <button key={g.id} className="pd-card" onClick={() => fresh(g)}><b>{g.title}</b><span>{g.description}</span></button>)}
              <button className="pd-card" onClick={() => fresh()}><b>Blank</b><span>Start from an empty page.</span></button></div>
            <button className="rbtn" onClick={() => setShowGallery(false)}>Close</button>
          </div>
        </div>
      )}
    </div>
  );
}

/** Letterheads: a header and footer (HTML with Jinja, plus CSS) that formats can share. */
function Letterheads({ items, onSaved, doctype, onError }: { items: Letterhead[]; onSaved: (l: Letterhead[]) => void; doctype: string; onError: (m: string) => void }) {
  const [list, setList] = useState<Letterhead[]>(items);
  const [sel, setSel] = useState(items[0]?.id ?? "");
  const [html, setHtml] = useState("");
  const [err, setErr] = useState("");
  useEffect(() => { setList(items); setSel((s) => s || items[0]?.id || ""); }, [items]);
  const cur = list.find((l) => l.id === sel);
  const patch = (p: Partial<Letterhead>) => setList(list.map((l) => (l.id === sel ? { ...l, ...p } : l)));
  useEffect(() => {
    if (!cur || !doctype) { setHtml(""); return; }
    const t = setTimeout(() => {
      api.printDesignerPreview({ doctype, template: "<p style='margin:30px 0;color:#667'>The document body appears here, between the header and the footer.</p>", letterhead_inline: { header_html: cur.header_html, footer_html: cur.footer_html, css: cur.css } })
        .then((r) => { if (r.ok) { setHtml(r.html); setErr(""); } else setErr(r.error); }).catch((e) => setErr(errorMessage(e)));
    }, 450);
    return () => clearTimeout(t);
  }, [cur?.header_html, cur?.footer_html, cur?.css, doctype]); // eslint-disable-line react-hooks/exhaustive-deps
  const add = () => { const id = Math.random().toString(16).slice(2, 12); setList([...list, { id, name: "New letterhead", default: list.length === 0, header_html: "{{ brand.header }}", footer_html: "{{ brand.footer }}", css: "" }]); setSel(id); };
  const save = async () => { try { onSaved(await api.savePrintLetterheads(list)); } catch (e) { onError(errorMessage(e)); } };
  return (
    <div className="pd-grid letter">
      <aside className="pd-list">
        <button className="rbtn primary" onClick={add}>New letterhead</button>
        {list.map((l) => <button key={l.id} className={`pd-item${l.id === sel ? " on" : ""}`} onClick={() => setSel(l.id)}><span>{l.name}</span>{l.default && <em>default</em>}</button>)}
        {!list.length && <p className="muted">No letterheads yet. Without one, every print gets the automatic header and footer from your print branding.</p>}
        <button className="rbtn" onClick={save}>Save letterheads</button>
      </aside>
      {cur ? <>
        <section className="pd-editor">
          <div className="pd-bar"><input aria-label="Letterhead name" value={cur.name} onChange={(e) => patch({ name: e.target.value })} />
            <label className="pd-check"><input type="checkbox" checked={cur.default} onChange={(e) => setList(list.map((l) => ({ ...l, default: l.id === sel ? e.target.checked : false })))} /> Use for every format that does not choose one</label>
            <button className="rbtn" onClick={() => { if (window.confirm(`Remove the letterhead "${cur.name}"?`)) { const rest = list.filter((l) => l.id !== sel); setList(rest); setSel(rest[0]?.id ?? ""); } }}>Remove</button></div>
          <label>Header (HTML + Jinja)<textarea aria-label="Letterhead header" rows={7} spellCheck={false} value={cur.header_html} onChange={(e) => patch({ header_html: e.target.value })} /></label>
          <label>Footer (HTML + Jinja)<textarea aria-label="Letterhead footer" rows={4} spellCheck={false} value={cur.footer_html} onChange={(e) => patch({ footer_html: e.target.value })} /></label>
          <label>CSS<textarea aria-label="Letterhead CSS" rows={6} spellCheck={false} value={cur.css} onChange={(e) => patch({ css: e.target.value })} /></label>
          <small className="muted">Use <code>{"{{ brand.header }}"}</code> for the automatic header from your branding, or write your own with <code>{"{{ brand.company_name }}"}</code>, <code>{"{{ brand.logo_html }}"}</code>, <code>{"{{ brand.primary }}"}</code>, <code>{"{{ doc.name }}"}</code> …</small>
        </section>
        <section className="pd-preview"><div className="pd-paper" style={{ width: 560, height: 420 }}>
          {err ? <div className="error" role="alert" style={{ margin: 8 }}>{err}</div> : html ? <iframe title="Letterhead preview" sandbox="" srcDoc={html} style={{ width: 794, height: 600, transform: "scale(0.7)", transformOrigin: "0 0" }} /> : <p className="muted" style={{ padding: 12 }}>Preview appears here.</p>}
        </div></section>
      </> : <section className="pd-empty"><h2>Letterheads</h2><p>A letterhead is the header and footer printed on a document. Make one (or several, for example one per branch) and choose it per print format.</p></section>}
    </div>
  );
}

const CSS = `
.pd{display:flex;flex-direction:column;gap:10px}
.pd-tabs{display:flex;gap:4px;border-bottom:1px solid var(--border,#d8dee6)}
.pd-tabs button{border:0;background:none;padding:8px 14px;cursor:pointer;border-bottom:3px solid transparent;font-weight:600;color:inherit}
.pd-tabs button.active{border-color:var(--brand,#1f4e79)}
.pd-tabs.small button{padding:5px 10px;font-weight:500}
.pd-grid{display:grid;grid-template-columns:240px minmax(320px,1fr) minmax(320px,1fr);gap:14px;align-items:start}
.pd-grid.letter{grid-template-columns:240px minmax(320px,1fr) minmax(320px,1fr)}
.pd-list{display:flex;flex-direction:column;gap:6px;max-height:80vh;overflow:auto}
.pd-list h4{margin:10px 0 2px;font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:#667}
.pd-actions{display:flex;flex-direction:column;gap:6px}
.pd-item{display:flex;justify-content:space-between;gap:6px;text-align:left;padding:6px 9px;border:1px solid transparent;border-radius:7px;background:none;cursor:pointer;color:inherit}
.pd-item:hover,.pd-item.on{background:rgba(31,78,121,.09);border-color:rgba(31,78,121,.25)}
.pd-item em{font-size:10px;font-style:normal;background:#e8eef6;border-radius:99px;padding:1px 7px;color:#35506b}
.pd-bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.pd-bar input,.pd-bar select{min-width:140px}
.pd-check{display:flex;gap:6px;align-items:center;font-size:12px}
.pd-code{display:grid;grid-template-columns:1fr 190px;gap:8px}
.pd-code textarea{width:100%;min-height:62vh;font:12.5px/1.5 ui-monospace,Menlo,Consolas,monospace;tab-size:2;resize:vertical;white-space:pre}
.pd-palette{display:flex;flex-direction:column;gap:6px;max-height:62vh;overflow:auto}
.pd-palette h4{margin:6px 0 0;font-size:11px;text-transform:uppercase;color:#667}
.pd-fields{display:flex;flex-direction:column;gap:3px}
.pd-fields button{text-align:left;font-size:12px;padding:3px 7px;border:1px solid #d8dee6;border-radius:6px;background:#fff;cursor:pointer}
.pd-fields button:hover{background:#eef4fb}
.pd-page{display:flex;flex-direction:column;gap:10px;max-width:320px}
.pd-help table{border-collapse:collapse;font-size:12px}.pd-help td{border-bottom:1px solid #e5e9ee;padding:6px;vertical-align:top}
.pd-paper{position:relative;overflow:hidden;background:#fff;border:1px solid #cfd6df;box-shadow:0 2px 12px rgba(0,30,60,.12);max-width:100%}
.pd-paper iframe{border:0;background:#fff}
.pd-preview{display:flex;flex-direction:column;gap:8px;overflow:auto}
.pd-empty{grid-column:2 / -1;padding:30px;border:1px dashed #b9c4d0;border-radius:12px;text-align:center}
.pd-note{background:#e8f6ee;border:1px solid #b6e0c8;padding:6px 10px;border-radius:8px}
.pd-modal{position:fixed;inset:0;background:rgba(10,20,35,.45);display:flex;align-items:center;justify-content:center;z-index:50}
.pd-modal>div{background:#fff;color:#1f2933;border-radius:14px;padding:20px;max-width:760px;width:92%;max-height:84vh;overflow:auto}
.pd-cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:10px;margin:12px 0}
.pd-card{text-align:left;display:flex;flex-direction:column;gap:6px;border:1px solid #d8dee6;border-radius:10px;padding:12px;background:#fff;cursor:pointer;color:#1f2933}
.pd-card:hover{border-color:#1f4e79;box-shadow:0 2px 10px rgba(31,78,121,.15)}
.pd-card span{font-size:12px;color:#52606d}
@media(max-width:1100px){.pd-grid,.pd-grid.letter{grid-template-columns:1fr}.pd-empty{grid-column:1}.pd-code{grid-template-columns:1fr}}
`;
