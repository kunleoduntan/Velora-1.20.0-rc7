
// Native draft preview; authoritative Python validation remains unchanged.
(function(){
 const c=velora.calc;
 function preview(frm){if(!c.draft(frm,"Expected Credit Loss Assessment"))return;
 const rs=c.rows(frm,"bands"),ok=rs.length>0&&c.complete(rs,"expected_loss"),required=ok?c.round(c.sum(rs,"expected_loss")):null;c.set(frm,{required_allowance:required,adjustment:ok&&c.numeric(frm.doc.existing_allowance)?c.round(required-c.n(frm.doc.existing_allowance)):null});
 }
 velora.ui.form.on("Expected Credit Loss Assessment",{bands:preview,table_updated:preview});
})();
