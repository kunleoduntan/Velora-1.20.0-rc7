(function(){
 const c=velora.calc;
 function preview(frm){
  if(!c.draft(frm,'Pharmacy Dispensing'))return;
  let subtotal=0;
  const rows=c.rows(frm,'dispensed_items');
  for(const [i,r] of rows.entries()){
   const amount=c.numeric(r.dispensed_quantity)&&c.numeric(r.unit_price)?c.round(c.n(r.dispensed_quantity)*c.n(r.unit_price)):null;
   c.setRow(frm,'dispensed_items',i,{amount});subtotal+=c.n(amount);
  }
  const free=c.n(frm.doc.free_of_charge)===1||frm.doc.free_of_charge===true;
  const tax=free?0:c.round(subtotal*c.n(frm.doc.tax_percent)/100);
  c.set(frm,{subtotal:c.round(subtotal),tax_amount:tax,total_amount:free?0:c.round(subtotal+tax-c.n(frm.doc.discount_amount)),item_count:rows.length});
 }
 velora.ui.form.on('Pharmacy Dispensing Item',{preview,dispensed_quantity:preview,unit_price:preview});
 velora.ui.form.on('Pharmacy Dispensing',{preview,tax_percent:preview,discount_amount:preview,free_of_charge:preview});
})();
