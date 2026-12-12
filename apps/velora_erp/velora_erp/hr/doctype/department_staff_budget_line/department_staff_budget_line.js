
// Native draft preview; authoritative Python validation remains unchanged.
(function(){
 const c=velora.calc;
 function preview(frm,row,i){
   if(!c.draft(frm,"Department Staff Budget"))return;
   const r=c.rows(frm,"lines")[i];if(!r)return;
 const months=c.inclusiveMonths(frm.doc.from_date,frm.doc.to_date);const hc=c.n(r.budgeted_headcount),cost=c.n(r.monthly_cost_per_head);
 c.setRow(frm,"lines",i,{annual_cost:months&&hc>=0&&cost>=0?c.round(hc*cost*months):null});
 }
 velora.ui.form.on("Department Staff Budget Line",{preview:preview,budgeted_headcount:preview,monthly_cost_per_head:preview});
})();
