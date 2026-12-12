// Native field preview; server validation is authoritative.
(function(){const c=velora.calc;function compute(frm){if(!c.draft(frm,"Project Timesheet"))return;const rs=c.rows(frm,"entries");if(rs.some(r=>!c.numeric(r.hours)||c.n(r.hours)<=0||c.n(r.hours)>24)){c.set(frm,{total_hours:null,billable_hours:null});return;}c.set(frm,{total_hours:c.round(c.sum(rs,'hours'),6),billable_hours:c.round(c.sum(rs.filter(r=>r.billable===true||Number(r.billable)===1),'hours'),6)});}
velora.ui.form.on("Project Timesheet",{entries:compute,table_updated:compute});})();
