
// Native draft preview; authoritative Python validation remains unchanged.
(function(){
 const c=velora.calc;
 function preview(frm){if(!c.draft(frm,"Receipt"))return;
 const rs=c.rows(frm,"lines");
 const single=Boolean(Number(frm.doc.single_line||0))&&rs.length===1&&!rs[0].invoice_reference&&!c.n(rs[0].allocation_amount);
 if(!rs.length||single){const a=c.numeric(frm.doc.amount)?c.round(c.n(frm.doc.amount)):null;c.set(frm,{total_amount:a,total_accounting_amount:a});return;}
 const primary=c.sum(rs.filter(r=>(r.entry_side||"Credit")==="Credit"),"amount"),offset=c.sum(rs.filter(r=>r.entry_side==="Debit"),"amount");
 const cash=c.round(primary-offset);c.set(frm,{amount:cash,total_amount:cash,total_accounting_amount:c.round(primary)});
 }
 velora.ui.form.on("Receipt",{lines:preview,table_updated:preview,amount:preview});
})();

velora.ui.form.on("Receipt", {refresh(frm) {
 if (Number(frm.doc.docstatus)!==1 || frm.doc.transaction_type!=="Internal Bank Transfer") return;
 frm.add_button("Prepare Payment Draft", async () => {
   try { const r=await velora.api("POST","/api/erp/internal-transfer/counterpart",{doctype:"Receipt",name:frm.doc.name});
     if(r.name) {velora.navigate(r.doctype,r.name);return;}
     velora.new_doc(r.doctype,r.values);
     velora.msgprint("Select the other bank and enter its actual currency, amount and exchange rate. Clearing value in base currency: "+r.base_value,"info");
   } catch(e){velora.msgprint(e.message||String(e),"red");}
 });
}});
