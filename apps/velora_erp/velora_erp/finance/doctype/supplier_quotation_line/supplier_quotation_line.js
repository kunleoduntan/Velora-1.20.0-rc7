
// Native draft preview; authoritative Python validation remains unchanged.
(function(){
 const c=velora.calc;
 function preview(frm,row,i){
   if(!c.draft(frm,"Supplier Quotation"))return;
   const r=c.rows(frm,"lines")[i];if(!r)return;
   const v=c.orderLine(r,frm.doc.exchange_rate,false);
   c.setRow(frm,"lines",i,{amount:v.amount});
 }
 velora.ui.form.on("Supplier Quotation Line",{preview:preview,quantity:preview,rate:preview});
})();
