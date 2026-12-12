// Native stock cost preview: the ledger is authoritative and no stock is reserved.
(function(){const c=velora.calc;velora.ui.form.on("Stock Entry",{refresh(frm){
 c.serverPreviewButton(frm,"Stock Entry","Preview Stock Cost",doc=>velora.api('POST','/api/erp/calculation-preview/stock-entry-cost',{stock_entry_type:doc.stock_entry_type,posting_date:doc.posting_date,warehouse:doc.warehouse,lines:doc.lines}),r=>{
 const lines=r.rows.map(x=>`${x.item_code}: ${x.stock_quantity} stock units × ${Number(x.unit_cost).toLocaleString(undefined,{maximumFractionDigits:6})} = ${x.estimated_value} (${x.valuation_method})`);
 velora.msgprint(`Estimated stock value: ${r.total_value}. ${lines.join(' | ')}. ${r.basis}`,'info');
 },message=>velora.msgprint(message,'red'),{readOnly:true});
}});})();
