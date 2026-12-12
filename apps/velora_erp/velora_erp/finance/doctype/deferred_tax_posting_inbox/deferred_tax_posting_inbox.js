velora.ui.form.on("Deferred Tax Posting Inbox", {
  refresh(frm) {
    if (frm.doc.posting_batch) {
      frm.add_button("View Posting Batch", () => {
        window.location.hash = `#/app/Financial Posting Batch/${encodeURIComponent(frm.doc.posting_batch)}`;
      });
    }
    if (frm.doc.source_assessment) {
      frm.add_button("View Assessment", () => {
        window.location.hash = `#/app/Deferred Tax Assessment/${encodeURIComponent(frm.doc.source_assessment)}`;
      });
    }
  }
});


// Draft preview only; server validation and posting remain authoritative.
(function(){const c=velora.calc;function preview(frm){if(!c.draft(frm,"Deferred Tax Posting Inbox")||frm.doc.posting_batch||["Approved","Rejected","Superseded","Posted"].includes(frm.doc.status)||frm.doc.approval_status==="Approved")return;const rs=c.rows(frm,"lines");const totals=k=>rs.every(r=>r[k]==null||r[k]===""||c.numeric(r[k]))?c.round(rs.reduce((s,r)=>s+c.round(c.n(r[k])),0)):null;c.set(frm,{total_debit:totals("debit"),total_credit:totals("credit")});}velora.ui.form.on("Deferred Tax Posting Inbox",{lines:preview,table_updated:preview});})();
