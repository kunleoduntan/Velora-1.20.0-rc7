// Instant line calculation; server pricing and tax calculation are authoritative.
(function(){
 function compute(frm,row,i){
   if(Number(frm.doc.docstatus||0)!==0)return;
   const current=frm.doc.lines?.[i]; if(!current)return;
   const result=velora.calc.invoiceLinePreview(current);if(!result)return;
   frm.set_table_value("lines",i,"amount",result.amount);
   if(result.tax_amount!==undefined)frm.set_table_value("lines",i,"tax_amount",result.tax_amount);
   velora.calc.invoiceTotals(frm);
 }
 velora.ui.form.on("Purchase Invoice Line",{quantity:compute,rate:compute,discount_percentage:compute,discount_amount:compute,tax_rate:compute,tax_account:compute});
})();


// Native draft preview; authoritative Python validation remains unchanged.
(function(){
 const c=velora.calc;
 function preview(frm,row,i){
   if(!c.draft(frm,"Purchase Invoice"))return;
   const r=c.rows(frm,"lines")[i];if(!r)return;
   const v=velora.calc.invoiceLinePreview(r);const ex=Number(frm.doc.exchange_rate);
   c.setRow(frm,"lines",i,{amount:v?.amount??null,tax_amount:v?.tax_amount??null,base_rate:v&&c.numeric(frm.doc.exchange_rate)&&ex>0?c.round(c.n(r.rate)*ex):null,base_amount:v&&c.numeric(frm.doc.exchange_rate)&&ex>0?c.round(v.amount*ex):null});
 }
 velora.ui.form.on("Purchase Invoice Line",{preview:preview});
})();
