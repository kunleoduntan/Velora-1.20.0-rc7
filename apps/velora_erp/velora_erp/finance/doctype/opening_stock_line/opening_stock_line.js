
// Native draft preview; authoritative Python validation remains unchanged.
(function(){
 const c=velora.calc;
 function preview(frm,row,i){
   if(!c.draft(frm,"Opening Stock Entry"))return;
   const r=c.rows(frm,"items")[i];if(!r)return;
 c.setRow(frm,"items",i,{amount:c.numeric(r.quantity)&&c.numeric(r.valuation_rate)&&c.n(r.quantity)>0&&c.n(r.valuation_rate)>0?c.round(c.n(r.quantity)*c.n(r.valuation_rate)):null});
 }
 velora.ui.form.on("Opening Stock Line",{preview:preview,quantity:preview,valuation_rate:preview});
})();
