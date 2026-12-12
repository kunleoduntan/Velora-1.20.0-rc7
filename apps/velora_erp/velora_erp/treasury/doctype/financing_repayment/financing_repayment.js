
// Native draft preview; authoritative Python validation remains unchanged.
(function(){
 const c=velora.calc;
 function preview(frm){if(!c.draft(frm,"Financing Repayment"))return;
 const total=c.round(c.n(frm.doc.principal_amount)+c.n(frm.doc.interest_amount)+c.n(frm.doc.fees_amount));
 // Effective WHT rule and accrued interest clearance depend on the server. Do not guess net cash.
 c.set(frm,{total_cost:total,net_paid:Number(frm.doc.wht_exempt||0)?total:null});
 }
 velora.ui.form.on("Financing Repayment",{principal_amount:preview,interest_amount:preview,fees_amount:preview,wht_exempt:preview});
})();
