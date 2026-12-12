velora.ui.form.on("Fixed Asset Request", {
  refresh(frm) {
    frm.set_intro("Capital expenditure requests are approval-controlled and do not affect the ledger. An approved request can be referenced by a Fixed Asset Purchase.");
    if (frm.doc.converted_purchase) frm.add_button("Open Purchase", () => { window.location.hash = `#/app/Fixed Asset Purchase/${encodeURIComponent(frm.doc.converted_purchase)}`; });
  },
});


// Draft preview only; server validation and posting remain authoritative.
(function(){const c=velora.calc;function preview(frm){if(!c.draft(frm,"Fixed Asset Request")||frm.doc.approval_status==="Approved"||frm.doc.converted_purchase)return;const rs=c.rows(frm,"items");c.set(frm,{estimated_total:rs.every(r=>c.numeric(r.quantity)&&Number.isInteger(c.n(r.quantity))&&c.n(r.quantity)>0&&c.numeric(r.estimated_unit_cost)&&c.n(r.estimated_unit_cost)>0)?c.round(rs.reduce((s,r)=>s+c.n(r.quantity)*c.n(r.estimated_unit_cost),0)):null});}velora.ui.form.on("Fixed Asset Request",{items:preview,table_updated:preview});})();
