
// Native draft preview; authoritative Python validation remains unchanged.
(function(){
 const c=velora.calc;
 function preview(frm){if(!c.draft(frm,"Expense Batch"))return;
 const rs=c.rows(frm,"lines");const gross=c.sum(rs,"amount");
 const wht=rs.reduce((s,r)=>s+(c.round(c.n(r.amount)*c.n(r.wht_rate)/100)||0),0);
 c.set(frm,{total_expenses:c.round(gross),total_wht:c.round(wht),net_cash:c.round(gross-wht)});
 }
 velora.ui.form.on("Expense Batch",{lines:preview,table_updated:preview});
})();
