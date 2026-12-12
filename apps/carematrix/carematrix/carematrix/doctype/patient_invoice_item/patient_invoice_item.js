(function(){
 const c=velora.calc;
 function preview(frm){
  if(!c.draft(frm,'Patient Invoice'))return;
  let gross=0,disc=0,tax=0,total=0;
  for(const [i,r] of c.rows(frm,'invoice_items').entries()){
   const live=(r.is_billable==null||c.n(r.is_billable)===1||r.is_billable===true)&&!c.n(r.is_cancelled)&&r.is_cancelled!==true;
   const g=live?c.round(Math.max(0,c.n(r.qty)*c.n(r.rate))):0;
   const d=live?Math.min(g,Math.max(0,c.round(g*c.n(r.discount_percentage)/100)+c.round(c.n(r.discount_amount)))):0;
   const net=c.round(g-d),t=(r.taxable===true||c.n(r.taxable)===1)?c.round(net*c.n(r.tax_rate)/100):0;
   c.setRow(frm,'invoice_items',i,{amount:net,tax_amount:t,total_amount:c.round(net+t)});
   gross+=g;disc+=d;tax+=t;total+=net+t;
  }
  c.set(frm,{subtotal:c.round(gross),discount_amount:c.round(disc),tax_amount:c.round(tax),total_amount:c.round(total)});
 }
 velora.ui.form.on('Patient Invoice Item',{preview,qty:preview,rate:preview,discount_percentage:preview,discount_amount:preview,tax_rate:preview,taxable:preview,is_billable:preview,is_cancelled:preview});
 velora.ui.form.on('Patient Invoice',{preview});
})();
