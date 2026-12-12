// Native field preview; server validation is authoritative.
(function(){const c=velora.calc;function compute(frm){if(!c.draft(frm,"Project Risk"))return;const a=frm.doc,valid=v=>Number.isInteger(Number(v))&&Number(v)>=1&&Number(v)<=5;c.set(frm,{risk_score:valid(a.probability)&&valid(a.impact)?Number(a.probability)*Number(a.impact):null});}
velora.ui.form.on("Project Risk",{probability:compute,impact:compute});})();
