velora.ui.form.on("Fixed Asset Lease", {
  refresh(frm) {
    frm.set_intro("This release supports lessee-side IFRS 16 initial recognition, discounted lease payment schedules and controlled instalment settlement through Payment → Lease Payment. Lessor accounting and lease termination are separate capabilities.");
    if (frm.doc.right_of_use_asset) frm.add_button("Open Right-of-Use Asset", () => { window.location.hash = `#/app/Fixed Asset/${encodeURIComponent(frm.doc.right_of_use_asset)}`; });
    if (frm.doc.posting_batch) frm.add_button("View Commencement Posting", () => { window.location.hash = `#/app/Financial Posting Batch/${encodeURIComponent(frm.doc.posting_batch)}`; });
  },
});

// Local draft-only calculation; posted balances are never changed.
(function(){const c=velora.calc;function recalc(frm){if(!c.draft(frm,"Fixed Asset Lease")||frm.doc.approval_status==='Approved'||frm.doc.posting_batch)return;const p=c.leasePreview(c.rows(frm,'payments'),frm.doc.discount_rate,frm.doc.payment_frequency,frm.doc.payment_timing,frm.doc.lease_start_date,frm.doc.lease_end_date);c.set(frm,{present_value:p?.present_value??null});c.rows(frm,'payments').forEach((r,i)=>c.setRow(frm,'payments',i,p?.schedule[i]??{opening_liability:null,interest_expense:null,principal_reduction:null,closing_liability:null}));}velora.ui.form.on('Fixed Asset Lease',{payments:recalc,table_updated:recalc,discount_rate:recalc,payment_frequency:recalc,payment_timing:recalc,lease_start_date:recalc,lease_end_date:recalc});})();
