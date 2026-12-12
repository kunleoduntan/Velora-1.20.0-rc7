
// Native draft preview; authoritative Python validation remains unchanged.
(function(){
 const c=velora.calc;
 function preview(frm){if(!c.draft(frm,"Sales Quotation"))return;
 const rs=c.rows(frm,"lines"), ok=c.complete(rs,"amount"), total=ok?c.sum(rs,"amount"):null;
 const v={total_amount:total};
 v.base_total_amount=ok&&c.numeric(frm.doc.exchange_rate)&&Number(frm.doc.exchange_rate)>0?c.round(total*Number(frm.doc.exchange_rate)):null;
 c.set(frm,v);
 }
 velora.ui.form.on("Sales Quotation",{lines:preview,table_updated:preview});
})();


// Native draft preview; authoritative Python validation remains unchanged.
(function(){
 const c=velora.calc;
 velora.ui.form.on("Sales Quotation",{exchange_rate(frm){if(c.draft(frm,"Sales Quotation"))frm.trigger_table?.("lines","preview");}});
})();
