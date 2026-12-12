
// Draft preview only; server validation and posting remain authoritative.
(function(){const c=velora.calc;function preview(frm,row,i){if(!c.draft(frm,"Quality Inspection"))return;const r=c.rows(frm,"readings")[i];if(r)c.setRow(frm,"readings",i,{outcome:c.qualityOutcome(r)});}velora.ui.form.on("Quality Reading Row",{preview,kind:preview,passed:preview,reading:preview,min_value:preview,max_value:preview});})();
