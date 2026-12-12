
// Native draft preview; authoritative Python validation remains unchanged.
(function(){
 const c=velora.calc;
 function preview(frm,row,i){
   if(!c.draft(frm,"Cycle Count"))return;
   const r=c.rows(frm,"lines")[i];if(!r)return;
 if(frm.doc.status==="Posted")return;c.setRow(frm,"lines",i,{variance:c.numeric(r.counted_qty)&&c.n(r.counted_qty)>=0?c.round(c.n(r.counted_qty)-c.n(r.system_qty),6):null});
 }
 velora.ui.form.on("Cycle Count Line",{preview:preview,counted_qty:preview});
})();
