
// Native draft preview; authoritative Python validation remains unchanged.
(function(){
 const c=velora.calc;
 function preview(frm,row,i){
   if(!c.draft(frm,"Stock Revaluation"))return;
   const r=c.rows(frm,"items")[i];if(!r)return;
 const ok=c.numeric(r.current_qty)&&c.n(r.current_qty)>0&&c.numeric(r.current_value)&&c.numeric(r.proposed_rate)&&c.n(r.proposed_rate)>=0;
 const target=ok?c.round(c.n(r.current_qty)*c.n(r.proposed_rate)):null;c.setRow(frm,"items",i,{proposed_value:target,value_difference:ok?c.round(target-c.n(r.current_value)):null});
 }
 function invalidate(frm,row,i){
   if(!c.draft(frm,"Stock Revaluation"))return;
   c.setRow(frm,"items",i,{current_qty:null,current_value:null,current_rate:null,proposed_value:null,value_difference:null});
 }
 velora.ui.form.on("Stock Revaluation Line",{preview:preview,proposed_rate:preview,item_code:invalidate,warehouse:invalidate,batch:invalidate,serial_number:invalidate});
})();
