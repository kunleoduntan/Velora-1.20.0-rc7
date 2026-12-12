// Local draft calculation; native metadata fetches and server validation remain authoritative.
(function(){const c=velora.calc;function compute(frm){if(!c.draft(frm,"Meter Reading"))return;const a=frm.doc; const start=c.n(a.opening_meter),end=c.n(a.closing_meter),test=c.n(a.test_volume); c.set(frm,{volume_dispensed:c.numeric(a.opening_meter)&&c.numeric(a.closing_meter)&&start>=0&&test>=0&&end-start>=test?c.round(end-start-test,3):null});}
velora.ui.form.on("Meter Reading",{opening_meter:compute,closing_meter:compute,test_volume:compute});})();
