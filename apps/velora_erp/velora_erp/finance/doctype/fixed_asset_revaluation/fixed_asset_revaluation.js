velora.ui.form.on("Fixed Asset Revaluation", {
  refresh(frm) {
    frm.set_intro("Revaluation uses carrying amount movement. Increases first reverse prior revaluation losses through income, then credit revaluation surplus; decreases first release existing surplus, then charge the residual loss to P&L.");
    if (frm.doc.posting_batch) frm.add_button("View Posting Batch", () => { window.location.hash = `#/app/Financial Posting Batch/${encodeURIComponent(frm.doc.posting_batch)}`; });
  },
});

// Native read-only draft preview; the existing controller remains authoritative.
(function(){
  const c=velora.calc;
  velora.ui.form.on("Fixed Asset Revaluation",{refresh(frm){
    c.serverPreviewButton(frm,"Fixed Asset Revaluation","Preview Revaluation",
      doc=>velora.api('POST','/api/erp/calculation-preview/asset-revaluation',Object.fromEntries(["asset", "revaluation_date", "new_carrying_amount"].map(k=>[k,doc[k]]))),
      result=>{c.set(frm,result);},
      message=>velora.msgprint(message,'red'), {autoRefresh:true});
  }});
})();
