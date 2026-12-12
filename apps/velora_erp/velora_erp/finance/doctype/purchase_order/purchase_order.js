
// Native draft preview; authoritative Python validation remains unchanged.
(function(){
 const c=velora.calc;
 function preview(frm){if(!c.draft(frm,"Purchase Order"))return;
 const rs=c.rows(frm,"lines"), ok=c.complete(rs,"amount"), total=ok?c.sum(rs,"amount"):null;
 const v={total_amount:total};
 v.base_total_amount=ok&&c.numeric(frm.doc.exchange_rate)&&Number(frm.doc.exchange_rate)>0?c.round(total*Number(frm.doc.exchange_rate)):null;
 const tax=ok?c.round(rs.reduce((s,r)=>s+(r.tax_account?c.n(r.amount)*c.n(r.tax_rate)/100:0),0)):null;v.tax_amount=tax;v.grand_total=ok?c.round(total+tax):null;
 c.set(frm,v);
 }
 velora.ui.form.on("Purchase Order",{lines:preview,table_updated:preview});
})();


// Native draft preview; authoritative Python validation remains unchanged.
(function(){
 const c=velora.calc;
 velora.ui.form.on("Purchase Order",{exchange_rate(frm){if(c.draft(frm,"Purchase Order"))frm.trigger_table?.("lines","preview");}});
})();
