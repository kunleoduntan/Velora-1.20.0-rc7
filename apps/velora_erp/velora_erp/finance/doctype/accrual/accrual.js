velora.ui.form.on("Accrual", {
  refresh(frm) {
    frm.set_intro("Period-end accruals are posted through the central ledger. When automatic reversal is enabled, a scheduled process reverses the original posting on the selected date.");
    if (frm.doc.posting_batch) frm.add_button("View Posting Batch", () => { window.location.hash = `#/app/Financial Posting Batch/${encodeURIComponent(frm.doc.posting_batch)}`; });
    if (frm.doc.reversal_batch) frm.add_button("View Reversal", () => { window.location.hash = `#/app/Financial Posting Batch/${encodeURIComponent(frm.doc.reversal_batch)}`; });
  },
});

// Local draft preview; Python validates all source records and posting.
(function(){const c=velora.calc;function preview(frm){if(!c.draft(frm,"Accrual"))return;const rs=c.rows(frm,"lines"),ok=rs.every(r=>c.numeric(r.amount)&&c.n(r.amount)>0);c.set(frm,{total_accrual:ok?c.round(rs.reduce((s,r)=>s+(c.round(c.n(r.amount))||0),0)):null});}velora.ui.form.on("Accrual",{lines:preview,table_updated:preview});})();
