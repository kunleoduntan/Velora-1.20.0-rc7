// The parent owns header events; row logic lives with the child schema.
velora.ui.form.on("Stock Reconciliation", {
  warehouse(frm) { if(Number(frm.doc.docstatus||0)===0) frm.trigger_table?.("items", "item_code"); },
  items(frm) {
    if(Number(frm.doc.docstatus||0)!==0)return;
    const rows=frm.doc.items||[];
    for(const [target,source] of [["total_quantity_difference","adjustment_qty"],["total_value_difference","adjustment_value"]]){
      const valid=rows.length && rows.every(r=>r[source]!==null&&r[source]!==undefined&&r[source]!==""&&Number.isFinite(Number(r[source])));
      const value=valid?Number(rows.reduce((s,r)=>s+Number(r[source]),0).toFixed(target.includes("quantity")?6:2)):null;
      if(!Object.is(frm.doc[target],value))frm.set_value(target,value);
    }
  }
});
