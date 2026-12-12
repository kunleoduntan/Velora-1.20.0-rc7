(function(){
 const c=velora.calc;
 function preview(frm){if(!c.draft(frm,'Insurance Claim'))return;let total=0;
 for(const [i,r] of c.rows(frm,'claim_items').entries()){
  const q=c.n(r.quantity)||1,rate=c.n(r.unit_price);
  const amount=q>0&&rate>=0?c.round(q*rate):null;
  c.setRow(frm,'claim_items',i,{amount});total+=c.n(amount);
 }
 c.set(frm,{total_billed_amount:c.round(total),expected_coverage:c.round(total)});
 }
 velora.ui.form.on('Insurance Claim Item',{preview,quantity:preview,unit_price:preview});
 velora.ui.form.on('Insurance Claim',{preview});
})();
