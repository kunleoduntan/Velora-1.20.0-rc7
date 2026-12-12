
// Native draft preview; authoritative Python validation remains unchanged.
(function(){
 const c=velora.calc;
 function preview(frm,row,i){
   if(!c.draft(frm,"Expected Credit Loss Assessment"))return;
   const r=c.rows(frm,"bands")[i];if(!r)return;
 const ok=c.numeric(r.exposure)&&c.numeric(r.loss_rate)&&c.n(r.loss_rate)>=0&&c.n(r.loss_rate)<=100;c.setRow(frm,"bands",i,{expected_loss:ok?c.round(c.n(r.exposure)*c.n(r.loss_rate)/100):null});
 }
 velora.ui.form.on("Expected Credit Loss Band",{preview:preview,loss_rate:preview});
})();
