
// Local draft preview; Python validates all source records and posting.
(function(){const c=velora.calc;function preview(frm){if(!c.draft(frm,"Material Request"))return;const rs=c.rows(frm,"lines"),ok=rs.every(r=>c.numeric(r.quantity)&&c.n(r.quantity)>0);c.set(frm,{total_quantity:ok?c.round(c.sum(rs,"quantity"),6):null,estimated_total:ok?c.round(rs.reduce((s,r)=>s+c.n(r.quantity)*c.n(r.estimated_rate),0)):null});}velora.ui.form.on("Material Request",{lines:preview,table_updated:preview});})();
