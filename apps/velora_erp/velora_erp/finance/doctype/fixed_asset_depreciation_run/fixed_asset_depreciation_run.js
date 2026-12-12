velora.ui.form.on("Fixed Asset Depreciation Run", {
  refresh(frm) {
    frm.set_intro("Build a controlled period depreciation run for active owned assets and right-of-use assets. Review calculated amounts and approve before posting. The run updates the asset subledger only after the central ledger posting succeeds.");
    if (frm.doc.posting_batch) frm.add_button("View Posting Batch", () => { window.location.hash = `#/app/Financial Posting Batch/${encodeURIComponent(frm.doc.posting_batch)}`; });
  },
});

// Read-only server calculation. No automatic save, approval or posting.
(function(){const c=velora.calc;velora.ui.form.on("Fixed Asset Depreciation Run",{refresh(frm){c.serverPreviewButton(frm,"Fixed Asset Depreciation Run","Preview Depreciation",doc=>velora.api('POST','/api/erp/calculation-preview/depreciation',Object.fromEntries(["depreciation_book", "period_start", "period_end", "posting_date", "lines", "component_lines"].map(k=>[k,doc[k]]))),result=>{const rows=c.rows(frm,'lines').map((row,i)=>({...row,...result.rows[i]}));frm.set_value('lines',rows);frm.set_value('component_lines',result.component_rows);c.set(frm,{total_depreciation:result.total_depreciation});velora.msgprint('Draft depreciation preview. Save performs full account, book and asset validation.','info');},message=>velora.msgprint(message,'red'));}});})();

// Populate assets: choose categories / location, see how many are due, then add them here or draft runs for all of them in batches.
(function () {
  const URL = "/api/erp/depreciation/";
  const esc = (t) => String(t == null ? "" : t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const CAP = 500;
  function openDialog(frm) {
    const d = frm.doc;
    if (!d.period_start || !d.period_end) return velora.msgprint("Enter the Period Start and Period End first.", "red");
    const base = () => ({ depreciation_book: d.depreciation_book, period_start: d.period_start, period_end: d.period_end, posting_date: d.posting_date || d.period_end });
    const wrap = document.createElement("div");
    wrap.setAttribute("role", "dialog"); wrap.setAttribute("aria-modal", "true"); wrap.setAttribute("aria-label", "Populate assets");
    wrap.style.cssText = "position:fixed;inset:0;background:rgba(0,0,0,.45);z-index:9999;display:flex;align-items:center;justify-content:center;padding:16px";
    wrap.innerHTML = `<div style="background:var(--surface,#fff);color:inherit;max-width:560px;width:100%;max-height:90vh;overflow:auto;border-radius:10px;padding:18px;box-shadow:0 10px 40px rgba(0,0,0,.3)">
      <h3 style="margin:0 0 6px">Populate assets</h3>
      <p style="margin:0 0 10px;font-size:13px">Pick which assets to depreciate for <b>${esc(d.period_start)}</b> to <b>${esc(d.period_end)}</b>. Only assets that are due are counted, and assets already in another run for this period are left out.</p>
      <div id="dp-cats" aria-live="polite" style="margin:8px 0">Loading…</div>
      <label style="display:block;margin:6px 0">Location contains / equals <input id="dp-loc" style="width:100%"></label>
      <label style="display:block;margin:6px 0">Cost centre <input id="dp-cc" style="width:100%" placeholder="optional"></label>
      <p id="dp-sum" role="status" style="font-weight:600;margin:10px 0"></p><p id="dp-err" role="alert" style="color:#b00020;margin:4px 0"></p>
      <div style="display:flex;gap:8px;flex-wrap:wrap;justify-content:flex-end">
        <button type="button" id="dp-check">Count due assets</button>
        <button type="button" id="dp-add">Add to this run</button>
        <button type="button" id="dp-all">Create draft runs for all (batches of ${CAP})</button>
        <button type="button" id="dp-close">Close</button></div></div>`;
    document.body.appendChild(wrap);
    const q = (s) => wrap.querySelector(s);
    const close = () => wrap.remove();
    wrap.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
    q("#dp-close").onclick = close;
    let total = 0, shown = [];
    const filters = () => {
      const f = {}; const cats = [...wrap.querySelectorAll("input[data-cat]:checked")].map((x) => x.dataset.cat);
      if (cats.length) f.asset_category = cats;
      if (q("#dp-loc").value.trim()) f.location = q("#dp-loc").value.trim();
      if (q("#dp-cc").value.trim()) f.cost_centre = q("#dp-cc").value.trim();
      return f;
    };
    const busy = (b) => wrap.querySelectorAll("button").forEach((x) => { if (x.id !== "dp-close") x.disabled = b; });
    const fail = (e) => { q("#dp-err").textContent = (e && e.message) || String(e); busy(false); };
    function refresh(first) {
      q("#dp-err").textContent = ""; busy(true);
      const checked = new Set([...wrap.querySelectorAll("input[data-cat]:checked")].map((x) => x.dataset.cat));
      const f = filters(); const catsOnly = { ...f }; delete catsOnly.asset_category;
      velora.api("POST", URL + "eligible", { ...base(), filters: first ? {} : catsOnly, exclude_run: d.name }).then((all) => {
        if (first || !q("#dp-cats").children.length || !q("#dp-cats").querySelector("input")) {
          q("#dp-cats").innerHTML = all.categories.length ? "<b>Asset category / class</b> (leave empty for all)<br>" + all.categories.map((c) => `<label style="display:inline-block;margin:3px 12px 3px 0"><input type="checkbox" data-cat="${esc(c.asset_category)}"> ${esc(c.asset_category)} (${c.count})</label>`).join("") : "<i>No assets are due for this period.</i>";
          wrap.querySelectorAll("input[data-cat]").forEach((x) => { x.onchange = () => refresh(false); });
        }
        return velora.api("POST", URL + "eligible", { ...base(), filters: f, exclude_run: d.name, with_names: true });
      }).then((r) => {
        total = r.count; shown = r.assets; const sk = Object.entries(r.skipped).map(([k, v]) => `${v} ${k.toLowerCase()}`).join("; ");
        q("#dp-sum").textContent = `${r.count} asset(s) due` + (sk ? ` · left out: ${sk}` : "");
        q("#dp-add").disabled = !r.count || r.count > CAP; q("#dp-add").title = r.count > CAP ? `Too many for one form (${CAP} max). Use Create draft runs for all.` : "";
        q("#dp-all").disabled = !r.count; busy(false); q("#dp-add").disabled = !r.count || r.count > CAP; q("#dp-all").disabled = !r.count;
      }).catch(fail);
    }
    q("#dp-check").onclick = () => refresh(false);
    q("#dp-add").onclick = () => {
      const have = new Set((d.lines || []).map((l) => l.asset)); const rows = (d.lines || []).filter((l) => l.asset).concat(shown.filter((a) => !have.has(a)).map((asset) => ({ asset })));
      frm.set_value("lines", rows); velora.msgprint(`${rows.length} asset(s) on this run. Use Preview Depreciation (up to 100 assets) or Save to calculate.`, "info"); close();
    };
    q("#dp-all").onclick = () => {
      if (!confirm(`Create draft depreciation runs for all ${total} asset(s), ${CAP} per run? Nothing is posted until you submit each run.`)) return;
      busy(true); q("#dp-sum").textContent = "Creating runs…";
      velora.api("POST", URL + "create-runs", { ...base(), filters: filters(), batch_size: CAP }).then((r) => {
        const bad = r.failed.length ? ` ${r.failed.length} asset(s) could not be included: ${r.failed.slice(0, 5).map((f) => f.asset + " – " + f.reason).join("; ")}.` : "";
        velora.msgprint(`Created ${r.runs.length} draft run(s) covering ${r.assets} asset(s): ${r.runs.join(", ")}.${bad}`, r.failed.length ? "orange" : "green"); close();
      }).catch(fail);
    };
    refresh(true); q("#dp-close").focus();
  }
  velora.ui.form.on("Fixed Asset Depreciation Run", { refresh(frm) { if (frm.doc.docstatus === 0) frm.add_button("Populate assets", () => openDialog(frm)); } });
})();
