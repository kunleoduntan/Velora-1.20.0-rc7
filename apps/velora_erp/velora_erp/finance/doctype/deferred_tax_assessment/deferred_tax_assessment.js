velora.ui.form.on("Deferred Tax Assessment", {
  refresh(frm) {
    if (frm.doc.posting_inbox) {
      frm.add_button("Open Deferred Tax Posting Inbox", () => {
        window.location.hash = `#/app/Deferred Tax Posting Inbox/${encodeURIComponent(frm.doc.posting_inbox)}`;
      });
    }
  }
});


// Draft preview only; server validation and posting remain authoritative.
(function(){const c=velora.calc;function preview(frm){if(!c.draft(frm,"Deferred Tax Assessment")||frm.doc.auto_populate_fixed_asset_books||frm.doc.posting_inbox||![undefined,null,"","Draft"].includes(frm.doc.status))return;const rs=c.rows(frm,"lines"),vs=rs.map(c.deferredTaxLine),valid=vs.every(v=>v!==null);if(!valid){c.set(frm,{taxable_temporary_differences:null,deductible_temporary_differences:null,deferred_tax_asset:null,deferred_tax_liability:null,net_deferred_tax_liability:null,movement:null});return;}let taxable=0,deductible=0,dta=0,dtl=0;for(const v of vs){if(v.difference_type==="Taxable"){taxable+=v.temporary_difference;dtl+=v.recognised_deferred_tax;}else if(v.difference_type==="Deductible"){deductible-=v.temporary_difference;dta+=v.recognised_deferred_tax;}}c.set(frm,{taxable_temporary_differences:c.round(taxable),deductible_temporary_differences:c.round(deductible),deferred_tax_asset:c.round(dta),deferred_tax_liability:c.round(dtl),net_deferred_tax_liability:c.round(dtl-dta),movement:null});}velora.ui.form.on("Deferred Tax Assessment",{lines:preview,table_updated:preview});})();
