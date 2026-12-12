
// Native draft preview; authoritative Python validation remains unchanged.
(function(){
 const c=velora.calc;
 function preview(frm,row,i){
   if(!c.draft(frm,"Financial Budget"))return;
   const r=c.rows(frm,"account_budgets")[i];if(!r)return;
 const months=["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];c.setRow(frm,"account_budgets",i,{total:c.round(months.reduce((s,m)=>s+c.n(r[m]),0))});
 }
 velora.ui.form.on("Financial Budget Account",{preview:preview,jan:preview,feb:preview,mar:preview,apr:preview,may:preview,jun:preview,jul:preview,aug:preview,sep:preview,oct:preview,nov:preview,dec:preview});
})();
