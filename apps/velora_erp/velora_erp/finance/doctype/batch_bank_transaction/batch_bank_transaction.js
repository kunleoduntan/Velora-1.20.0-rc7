velora.ui.form.on("Batch Bank Transaction", {
  refresh(frm) {
    frm.set_intro("One bank account per batch. Receipts debit the bank and credit the offset account; payments debit the offset account and credit the bank. Submission creates a Payment or Receipt for each line. Children post only when permitted by their own workflow and user permissions.");
    if (frm.doc.posting_batch) frm.add_button("View Posting Batch", () => { window.location.hash = `#/app/Financial Posting Batch/${encodeURIComponent(frm.doc.posting_batch)}`; });
  },
});


// Native draft preview; authoritative Python validation remains unchanged.
(function(){
 const c=velora.calc;
 function preview(frm){if(!c.draft(frm,"Batch Bank Transaction"))return;
 const rs=c.rows(frm,"transactions");const receipts=c.sum(rs.filter(r=>r.direction==="Receipt"),"amount"),payments=c.sum(rs.filter(r=>r.direction==="Payment"),"amount");
 c.set(frm,{total_receipts:c.round(receipts),total_payments:c.round(payments),net_movement:c.round(receipts-payments)});
 }
 velora.ui.form.on("Batch Bank Transaction",{transactions:preview,table_updated:preview});
})();
