import { useEffect, useState } from "react";
import { errorMessage, printBranding } from "../api";
import type { PrintBranding, PrintBrandingState } from "../api";

const STYLES: { id: string; title: string; text: string }[] = [
  { id: "classic", title: "Classic", text: "Name left, logo right, brand-coloured rule below." },
  { id: "band", title: "Colour band", text: "A solid band of your brand colour behind the name." },
  { id: "minimal", title: "Minimal", text: "Plain name with a thin grey line." },
];
const FONTS: Record<string, string> = { sans: "Arial, Helvetica, sans-serif", serif: "Georgia, 'Times New Roman', serif", mono: "'Courier New', monospace" };
const MAX_LOGO = 150 * 1024;

/** Company letterhead for every printed document and PDF: logo, colours, contact lines, footer. Only a System Manager can change it. */
export default function PrintBrandingSettings() {
  const [state, setState] = useState<PrintBrandingState | null>(null);
  const [v, setV] = useState<PrintBranding | null>(null);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  useEffect(() => { printBranding.get().then((s) => { setState(s); setV(s.branding); }).catch((e) => setError(errorMessage(e))); }, []);
  if (!state || !v) return error ? <p role="alert">{error}</p> : null;
  const can = state.can_edit;
  const set = <K extends keyof PrintBranding>(k: K, val: PrintBranding[K]) => { setV({ ...v, [k]: val }); setMsg(""); };
  const brand = v.primary_color || state.effective.primary;
  const accent = v.accent_color || state.effective.accent;
  const name = v.company_name || state.effective.company_name;
  const logo = v.logo_url || state.effective.logo_url;

  function pickLogo(file?: File) {
    if (!file) return;
    if (!/^image\/(png|jpeg|webp|gif)$/.test(file.type)) { setError("Use a PNG, JPEG, WebP or GIF image."); return; }
    if (file.size > MAX_LOGO) { setError("The logo is larger than 150 KB. Please use a smaller image (a 400 px wide PNG is plenty)."); return; }
    const r = new FileReader(); r.onload = () => { setError(""); set("logo_url", String(r.result)); }; r.readAsDataURL(file);
  }
  async function save() {
    setError(""); setMsg("");
    try { await printBranding.save(v!); setMsg("Saved. Every invoice, receipt, letter and PDF now uses this letterhead."); } catch (e) { setError(errorMessage(e)); }
  }
  const head: React.CSSProperties = v.header_style === "band" ? { background: brand, color: "#fff", padding: "12px 16px", borderRadius: 6 } : { borderBottom: v.header_style === "classic" ? `3px solid ${brand}` : "1px solid #ddd", paddingBottom: 8 };
  const meta = [v.address, [v.phone, v.email, v.website].filter(Boolean).join(" · "), [v.tax_id && `TIN ${v.tax_id}`, v.registration_no && `RC ${v.registration_no}`].filter(Boolean).join(" · ")].filter(Boolean);

  return (
    <section className="admin-card wide" aria-labelledby="print-brand" style={{ marginTop: 16 }}>
      <h2 id="print-brand">Print letterhead and colours</h2>
      <p className="muted">Your logo, brand colour and contact details appear at the top of every printed document and PDF, and your footer at the bottom. Anything left empty falls back to the application name, logo and theme colour above.</p>
      <div style={{ display: "grid", gridTemplateColumns: "minmax(280px,1fr) minmax(300px,1fr)", gap: 20 }}>
        <div style={{ display: "grid", gap: 8, alignContent: "start" }}>
          <label>Company name<input value={v.company_name} maxLength={120} disabled={!can} onChange={(e) => set("company_name", e.target.value)} placeholder={state.effective.company_name} /></label>
          <label>Tagline<input value={v.tagline} maxLength={120} disabled={!can} onChange={(e) => set("tagline", e.target.value)} /></label>
          <label>Address<textarea rows={2} value={v.address} maxLength={400} disabled={!can} onChange={(e) => set("address", e.target.value)} /></label>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
            <label>Phone<input value={v.phone} maxLength={60} disabled={!can} onChange={(e) => set("phone", e.target.value)} /></label>
            <label>Email<input value={v.email} maxLength={120} disabled={!can} onChange={(e) => set("email", e.target.value)} /></label>
            <label>Website<input value={v.website} maxLength={120} disabled={!can} onChange={(e) => set("website", e.target.value)} /></label>
            <label>Tax ID (TIN)<input value={v.tax_id} maxLength={60} disabled={!can} onChange={(e) => set("tax_id", e.target.value)} /></label>
            <label>Registration no. (RC)<input value={v.registration_no} maxLength={60} disabled={!can} onChange={(e) => set("registration_no", e.target.value)} /></label>
            <label>Watermark (optional)<input value={v.watermark_text} maxLength={30} disabled={!can} onChange={(e) => set("watermark_text", e.target.value)} placeholder="e.g. DRAFT" /></label>
          </div>
          <label>Logo (PNG, JPEG, WebP or GIF, up to 150 KB)<input type="file" accept="image/png,image/jpeg,image/webp,image/gif" disabled={!can} onChange={(e) => pickLogo(e.target.files?.[0])} /></label>
          {v.logo_url && <button type="button" className="rbtn" disabled={!can} onClick={() => set("logo_url", "")}>Remove logo</button>}
          <div style={{ display: "flex", gap: 14, alignItems: "end" }}>
            <label>Brand colour<input type="color" aria-label="Brand colour" value={brand} disabled={!can} onChange={(e) => set("primary_color", e.target.value)} /></label>
            <label>Accent colour<input type="color" aria-label="Accent colour" value={accent} disabled={!can} onChange={(e) => set("accent_color", e.target.value)} /></label>
            <button type="button" className="rbtn" disabled={!can} onClick={() => { set("primary_color", ""); }}>Use theme colour</button>
          </div>
          <fieldset style={{ border: 0, padding: 0 }}><legend>Header style</legend>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>{STYLES.map((s) => (
              <label key={s.id} className="panel" style={{ flex: "1 1 120px", borderColor: v.header_style === s.id ? brand : undefined, cursor: can ? "pointer" : "default" }}>
                <input type="radio" name="hdr" checked={v.header_style === s.id} disabled={!can} onChange={() => set("header_style", s.id)} /> <b>{s.title}</b><small style={{ display: "block" }}>{s.text}</small></label>))}</div></fieldset>
          <label>Font<select value={v.font} disabled={!can} onChange={(e) => set("font", e.target.value)}>{state.fonts.map((f) => <option key={f} value={f}>{f === "sans" ? "Clean (sans-serif)" : f === "serif" ? "Formal (serif)" : "Typewriter (mono)"}</option>)}</select></label>
          <label>Footer text<textarea rows={2} value={v.footer_text} maxLength={300} disabled={!can} onChange={(e) => set("footer_text", e.target.value)} placeholder="Thank you for your business. Bank: … Account: …" /></label>
          <label><input type="checkbox" checked={v.show_logo} disabled={!can} onChange={(e) => set("show_logo", e.target.checked)} /> Show the logo</label>
          <label><input type="checkbox" checked={v.show_footer} disabled={!can} onChange={(e) => set("show_footer", e.target.checked)} /> Show the footer</label>
        </div>
        <div aria-label="Letterhead preview" style={{ background: "#fff", color: "#222", border: "1px solid var(--line)", borderRadius: 8, padding: 18, fontFamily: FONTS[v.font] || FONTS.sans, alignSelf: "start", boxShadow: "0 2px 10px rgba(0,0,0,.08)" }}>
          <div style={head}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12 }}>
              <div><div style={{ fontSize: 20, fontWeight: 700, color: v.header_style === "band" ? "#fff" : brand }}>{name}</div>
                {v.tagline && <div style={{ fontSize: 11, color: v.header_style === "band" ? "#fff" : accent, textTransform: "uppercase", letterSpacing: ".04em" }}>{v.tagline}</div>}
                <div style={{ fontSize: 11, color: v.header_style === "band" ? "#fff" : "#555", whiteSpace: "pre-line" }}>{meta.join("\n")}</div></div>
              {v.show_logo && logo ? <img src={logo} alt="" style={{ maxHeight: 60, maxWidth: 160, objectFit: "contain" }} /> : null}
            </div></div>
          <div style={{ display: "flex", justifyContent: "space-between", margin: "16px 0 8px" }}><b style={{ fontSize: 18, letterSpacing: ".04em" }}>INVOICE</b><span style={{ fontSize: 12 }}>No. INV-0001<br />Date: 11-12-2026</span></div>
          <h4 style={{ margin: "10px 0 4px", color: brand, borderLeft: `4px solid ${brand}`, paddingLeft: 8, fontSize: 12, textTransform: "uppercase" }}>Items</h4>
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 12 }}>
            <thead><tr style={{ background: state.effective.soft, color: brand }}><th style={{ textAlign: "left", padding: 5 }}>Description</th><th style={{ textAlign: "right", padding: 5 }}>Amount</th></tr></thead>
            <tbody><tr><td style={{ padding: 5, borderBottom: "1px solid #eee" }}>Sample line item</td><td style={{ padding: 5, textAlign: "right", borderBottom: "1px solid #eee" }}>25,000.00</td></tr></tbody></table>
          <div style={{ background: state.effective.soft, fontWeight: 700, padding: "6px 10px", marginTop: 8, display: "flex", justifyContent: "space-between", borderRadius: 4 }}><span>Total</span><span>25,000.00</span></div>
          {v.show_footer && v.footer_text && <div style={{ marginTop: 18, borderTop: "1px solid #ddd", paddingTop: 6, fontSize: 10.5, color: "#666", textAlign: "center", whiteSpace: "pre-line" }}>{v.footer_text}</div>}
        </div>
      </div>
      {error && <p role="alert" style={{ color: "#b3261e" }}>{error}</p>}
      {msg && <p role="status" style={{ color: "#2e7d32" }}>{msg}</p>}
      <div style={{ marginTop: 10 }}><button type="button" className="rbtn primary" disabled={!can} onClick={save}>Save letterhead</button>{!can && <small> Only a System Manager can change this.</small>}</div>
    </section>
  );
}
