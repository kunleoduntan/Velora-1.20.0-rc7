velora.ui.form.on("Fixed Asset Purchase", {
  refresh(frm) {
    frm.set_intro("Use Purchase Invoice for normal supplier invoice matching. This document is for controlled direct asset acquisition and creates Fixed Asset register records after its financial posting succeeds.");
    if (frm.doc.created_assets) frm.add_button("Open Fixed Asset Register", () => { window.location.hash = "#/app/Fixed Asset"; });
  },
});


// Native draft preview; authoritative Python validation remains unchanged.
(function(){
 const c=velora.calc;
 function preview(frm){if(!c.draft(frm,"Fixed Asset Purchase"))return;
 const rs=c.rows(frm,"items");c.set(frm,{total_cost:rs.every(r=>c.numeric(r.quantity)&&c.numeric(r.unit_cost)&&Number.isInteger(c.n(r.quantity))&&c.n(r.quantity)>0&&c.n(r.unit_cost)>0)?c.round(rs.reduce((s,r)=>s+c.n(r.quantity)*c.n(r.unit_cost),0)):null});
 }
 velora.ui.form.on("Fixed Asset Purchase",{items:preview,table_updated:preview});
})();
