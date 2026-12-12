
// Native draft preview; authoritative Python validation remains unchanged.
(function(){
 const c=velora.calc;
 function preview(frm){if(!c.draft(frm,"Stock Revaluation"))return;
 const rs=c.rows(frm,"items");c.set(frm,{total_value_difference:c.complete(rs,"value_difference")?c.round(c.sum(rs,"value_difference")):null});
 }
 velora.ui.form.on("Stock Revaluation",{items:preview,table_updated:preview});
})();

// Read current posted stock quantities and values, without posting an adjustment.
(function(){const c=velora.calc;velora.ui.form.on("Stock Revaluation",{refresh(frm){
  c.serverPreviewButton(frm,"Stock Revaluation","Preview Stock Valuation",doc=>velora.api('POST','/api/erp/calculation-preview/stock-revaluation',{posting_date:doc.posting_date,items:doc.items}),result=>{
    frm.set_value('items',c.rows(frm,'items').map((row,i)=>({...row,...result.rows[i]})));
    c.set(frm,{total_value_difference:result.total_value_difference});
  },message=>velora.msgprint(message,'red'));
}});})();
