
// Draft preview only; server validation and posting remain authoritative.
(function(){const c=velora.calc;function preview(frm){if(!c.draft(frm,"Budget Adjustment")||frm.doc.approval_status==="Approved")return;const rs=c.rows(frm,"lines");c.set(frm,{net_change:c.complete(rs,"change_amount")?c.round(c.sum(rs,"change_amount")):null});}velora.ui.form.on("Budget Adjustment",{lines:preview,table_updated:preview});})();
