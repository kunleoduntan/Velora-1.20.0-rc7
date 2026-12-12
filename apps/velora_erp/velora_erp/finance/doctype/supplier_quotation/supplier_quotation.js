
// Native draft preview; authoritative Python validation remains unchanged.
(function(){
 const c=velora.calc;
 function preview(frm){if(!c.draft(frm,"Supplier Quotation"))return;
 const rs=c.rows(frm,"lines"), ok=c.complete(rs,"amount"), total=ok?c.sum(rs,"amount"):null;
 const v={total_amount:total};
 c.set(frm,v);
 }
 velora.ui.form.on("Supplier Quotation",{lines:preview,table_updated:preview});
})();
