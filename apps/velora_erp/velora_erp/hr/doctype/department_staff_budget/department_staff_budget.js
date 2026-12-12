
// Native draft preview; authoritative Python validation remains unchanged.
(function(){
 const c=velora.calc;
 function preview(frm){if(!c.draft(frm,"Department Staff Budget"))return;
 const rs=c.rows(frm,"lines");c.set(frm,{total_budgeted_headcount:c.sum(rs,"budgeted_headcount"),total_annual_cost:c.complete(rs,"annual_cost")?c.round(c.sum(rs,"annual_cost")):null});
 }
 velora.ui.form.on("Department Staff Budget",{lines:preview,table_updated:preview});
})();


// Native draft preview; authoritative Python validation remains unchanged.
(function(){
 const c=velora.calc;
 velora.ui.form.on("Department Staff Budget",{from_date(frm){if(c.draft(frm,"Department Staff Budget"))frm.trigger_table?.("lines","preview");},to_date(frm){if(c.draft(frm,"Department Staff Budget"))frm.trigger_table?.("lines","preview");}});
})();
