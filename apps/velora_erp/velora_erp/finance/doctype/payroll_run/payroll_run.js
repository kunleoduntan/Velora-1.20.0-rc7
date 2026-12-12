// Recalculate only the saved draft. Never overwrite entered payroll inputs or allocations.
(function(){const c=velora.calc;velora.ui.form.on("Payroll Run",{refresh(frm){
 if(frm.is_new()||!frm.doc.name||frm.doc.approval_status==="Rejected")return;
 c.serverPreviewButton(frm,"Payroll Run","Preview Saved Payroll (Administrator)",doc=>velora.api('POST','/api/erp/calculation-preview/payroll-run',{name:doc.name}),r=>{
 const lines=r.employees.map(x=>`${x.employee}: net ${x.net_pay}; loan recovery ${x.loan_repayments}; tax ${(x.tax_computation||[]).map(t=>`${t.component_code}: ${t.period_tax}`).join(', ')||'none'}`);
 velora.msgprint(`Saved draft only — gross ${r.total_gross}; deductions ${r.total_deductions}; net ${r.total_net_pay}. ${lines.join(' | ')}. No records updated.`,'green');
 },message=>velora.msgprint(message,'red'),{readOnly:true});
}});})();
