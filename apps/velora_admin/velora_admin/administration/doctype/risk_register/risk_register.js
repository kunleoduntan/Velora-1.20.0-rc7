// Native field preview; server validation is authoritative.
(function(){const c=velora.calc;function compute(frm){if(!c.draft(frm,"Risk Register"))return;const levels={Low:1,Medium:2,High:3,Critical:4},s=levels[frm.doc.probability]*levels[frm.doc.impact];c.set(frm,{risk_score:Number.isFinite(s)?s:null,risk_level:Number.isFinite(s)?s>=12?'Critical':s>=8?'High':s>=4?'Medium':'Low':null});}
velora.ui.form.on("Risk Register",{probability:compute,impact:compute});})();
