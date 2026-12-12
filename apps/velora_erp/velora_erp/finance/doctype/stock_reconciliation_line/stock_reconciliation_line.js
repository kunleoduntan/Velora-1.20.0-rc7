// Instant preview. Actual stock and FIFO valuation are recalculated by Python on save/submit.
(function () {
  const pending = new WeakMap();
  const numeric = v => v !== null && v !== undefined && v !== "" && Number.isFinite(Number(v));
  const round = (v, n) => Number(v.toFixed(n));
  function totals(frm) {
    const rows = frm.doc.items || [];
    for (const [target, source] of [["total_quantity_difference", "adjustment_qty"], ["total_value_difference", "adjustment_value"]]) {
      const value = rows.length && rows.every(r => numeric(r[source])) ? round(rows.reduce((s,r)=>s+Number(r[source]),0), target.includes("quantity") ? 6 : 2) : null;
      if (!Object.is(frm.doc[target],value)) frm.set_value(target,value);
    }
  }
  function compute(frm, i, method) {
    const row = frm.doc.items?.[i]; if (!row || Number(frm.doc.docstatus || 0) !== 0) return;
    const delta = numeric(row.system_qty) && numeric(row.physical_qty) ? round(Number(row.physical_qty)-Number(row.system_qty),6) : null;
    let value = null;
    if (delta === 0) value = 0;
    else if (delta > 0 && numeric(row.proposed_rate) && Number(row.proposed_rate)>0) value = round(delta*Number(row.proposed_rate),2);
    else if (delta < 0 && method && method !== "FIFO" && numeric(row.current_cost)) value = round(delta*Number(row.current_cost),2);
    frm.set_table_value("items",i,"adjustment_qty",delta);
    frm.set_table_value("items",i,"adjustment_value",value);
    totals(frm);
  }
  function key(frm,row) { return JSON.stringify([frm.doc.name || "",frm.doc.warehouse,row?.item_code,row?.batch,row?.serial_number]); }
  async function refreshBalance(frm, row, i) {
    if (frm.meta.name !== "Stock Reconciliation" || Number(frm.doc.docstatus || 0) !== 0 || !frm.doc.items?.[i]) return;
    const k = key(frm, row), token = {}; let state = pending.get(frm); if (!state) {state = new Map(); pending.set(frm,state);}
    state.set(i,{token,key:k,method:null});
    for (const field of ["system_qty","current_cost","current_stock_value","adjustment_qty","adjustment_value"]) frm.set_table_value("items",i,field,null);
    totals(frm);
    if (!row.item_code || !frm.doc.warehouse) return;
    const path = "/api/stock/reconciliation-preview?item_code="+encodeURIComponent(row.item_code)+"&warehouse="+encodeURIComponent(frm.doc.warehouse)+"&batch="+encodeURIComponent(row.batch||"")+"&serial_number="+encodeURIComponent(row.serial_number||"");
    try {
      const b = await velora.api("GET",path);
      const current = frm.doc.items?.[i]; if (frm.meta.name !== "Stock Reconciliation" || !current || Number(frm.doc.docstatus || 0)!==0 || state.get(i)?.token !== token || key(frm,current)!==k) return;
      state.get(i).method=b.valuation_method;
      for (const [field,v] of [["system_qty",b.qty],["current_cost",b.rate],["current_stock_value",b.value]]) frm.set_table_value("items",i,field,Number(v));
      compute(frm,i,b.valuation_method);
      if (b.valuation_method === "FIFO") frm.set_intro("FIFO shortage valuation is determined on the server from the actual cost layers. Quantity difference is shown immediately.");
    } catch(e) { if (state.get(i)?.token===token && key(frm,frm.doc.items?.[i])===k) frm.set_intro(e?.message || "Stock preview unavailable. Select item, warehouse and required tracking fields."); }
  }
  function changed(frm,row,i) { const s=pending.get(frm)?.get(i); if(s && s.key===key(frm,row) && s.method) compute(frm,i,s.method); else refreshBalance(frm,row,i); }
  velora.ui.form.on("Stock Reconciliation Line", {item_code:refreshBalance,batch:refreshBalance,serial_number:refreshBalance,physical_qty:changed,proposed_rate:changed});

})();
