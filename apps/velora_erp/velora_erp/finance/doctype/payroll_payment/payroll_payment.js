
// Local draft preview; Python validates all source records and posting.
(function(){const c=velora.calc;function preview(frm){if(!c.draft(frm,"Payroll Payment"))return;const rs=c.rows(frm,"lines"),ok=rs.every(r=>c.numeric(r.amount)&&c.n(r.amount)>0);c.set(frm,{total_amount:ok?c.round(rs.reduce((s,r)=>s+(c.round(c.n(r.amount))||0),0)):null});}velora.ui.form.on("Payroll Payment",{lines:preview,table_updated:preview});})();
