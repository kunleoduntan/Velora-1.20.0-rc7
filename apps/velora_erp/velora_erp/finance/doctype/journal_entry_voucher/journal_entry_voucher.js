(function(){
 const c=velora.calc;
 function preview(frm){if(!c.draft(frm,"Journal Entry Voucher"))return;
 const total=c.round(c.sum(c.rows(frm,"lines"),"amount"));c.set(frm,{total_debit:total,total_credit:total,difference:0});}
 velora.ui.form.on("Journal Entry Voucher",{refresh(frm){frm.set_intro("Each row generates one balanced General Journal. Generated journals follow their own approval policy.");},lines:preview,table_updated:preview});
})();
