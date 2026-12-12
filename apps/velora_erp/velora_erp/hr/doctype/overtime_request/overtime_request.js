
// Local draft preview; Python validates all source records and posting.
(function(){const c=velora.calc;function preview(frm){if(!c.draft(frm,"Overtime Request"))return;if(frm.doc.payroll_input||["Accepted as Payroll Input","Not Payable"].includes(frm.doc.payroll_review_status))return;const a=Date.parse(frm.doc.start_time),b=Date.parse(frm.doc.end_time),hours=(b-a)/3600000;c.set(frm,{hours:Number.isFinite(hours)&&hours>0&&hours<=24?c.round(hours):null});}velora.ui.form.on("Overtime Request",{start_time:preview,end_time:preview});})();
