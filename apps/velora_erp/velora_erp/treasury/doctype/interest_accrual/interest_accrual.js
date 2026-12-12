// Native read-only draft preview; the existing controller remains authoritative.
(function(){
  const c=velora.calc;
  velora.ui.form.on("Interest Accrual",{refresh(frm){
    c.serverPreviewButton(frm,"Interest Accrual","Preview Interest Accrual",
      doc=>velora.api('POST','/api/erp/calculation-preview/interest-accrual',Object.fromEntries(["accrual_date", "currency", "facility"].map(k=>[k,doc[k]]))),
      result=>{frm.set_value('lines',result.lines);c.set(frm,{total_interest:result.total_interest});},
      message=>velora.msgprint(message,'red'), {autoRefresh:true});
  }});
})();
