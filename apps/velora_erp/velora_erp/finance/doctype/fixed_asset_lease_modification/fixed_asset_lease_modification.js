// Native read-only draft preview; the existing controller remains authoritative.
(function(){
  const c=velora.calc;
  velora.ui.form.on("Fixed Asset Lease Modification",{refresh(frm){
    c.serverPreviewButton(frm,"Fixed Asset Lease Modification","Preview Lease Remeasurement",
      doc=>velora.api('POST','/api/erp/calculation-preview/lease-modification',Object.fromEntries(["lease", "effective_date", "modification_reason", "reason_details", "revised_lease_end_date", "discount_rate", "payments"].map(k=>[k,doc[k]]))),
      result=>{c.set(frm,result);},
      message=>velora.msgprint(message,'red'), {autoRefresh:true});
  }});
})();
