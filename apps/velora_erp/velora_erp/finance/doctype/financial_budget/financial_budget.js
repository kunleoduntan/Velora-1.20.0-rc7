
// Native draft preview; authoritative Python validation remains unchanged.
(function(){
 const c=velora.calc;
 function preview(frm){if(!c.draft(frm,"Financial Budget"))return;
 const plan=c.rows(frm,"account_budgets"),lines=c.rows(frm,"lines");c.set(frm,{total_budget_amount:c.round(plan.length?c.sum(plan,"total"):c.sum(lines,"budget_amount"))});
 }
 velora.ui.form.on("Financial Budget",{account_budgets:preview,lines:preview,table_updated:preview});
})();
