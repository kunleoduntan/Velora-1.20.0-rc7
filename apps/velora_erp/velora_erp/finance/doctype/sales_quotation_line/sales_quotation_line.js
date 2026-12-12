
// Native draft preview; authoritative Python validation remains unchanged.
(function(){
 const c=velora.calc;
 function preview(frm,row,i){
   if(!c.draft(frm,"Sales Quotation"))return;
   const r=c.rows(frm,"lines")[i];if(!r)return;
   const v=c.orderLine(r,frm.doc.exchange_rate,true);
   c.setRow(frm,"lines",i,{amount:v.amount,base_rate:v.base_rate,base_amount:v.base_amount});
 }
 velora.ui.form.on("Sales Quotation Line",{preview:preview,quantity:preview,rate:preview,discount_percentage:preview,discount_amount:preview});
})();
