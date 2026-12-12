
// Native draft preview; authoritative Python validation remains unchanged.
(function(){
 const c=velora.calc;
 function preview(frm){if(!c.draft(frm,"Opening Stock Entry"))return;
 const rs=c.rows(frm,"items");c.set(frm,{total_quantity:c.complete(rs,"quantity")?c.round(c.sum(rs,"quantity"),6):null,total_value:c.complete(rs,"amount")?c.round(c.sum(rs,"amount")):null});
 }
 velora.ui.form.on("Opening Stock Entry",{items:preview,table_updated:preview});
})();
