// Native field preview; server validation is authoritative.
(function(){const c=velora.calc;function compute(frm){if(!c.draft(frm,"Sustainability Risk"))return;const a=frm.doc,valid=v=>Number.isInteger(Number(v))&&Number(v)>=1&&Number(v)<=5;c.set(frm,{risk_score:valid(a.likelihood)&&valid(a.impact)?Number(a.likelihood)*Number(a.impact):null});}
velora.ui.form.on("Sustainability Risk",{likelihood:compute,impact:compute});})();
