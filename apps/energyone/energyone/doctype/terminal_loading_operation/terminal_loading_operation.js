// Local draft calculation; native metadata fetches and server validation remain authoritative.
(function(){const c=velora.calc;function compute(frm){if(!c.draft(frm,"Terminal Loading Operation"))return;const a=frm.doc; const x=c.n(a.start_meter_reading),y=c.n(a.end_meter_reading); c.set(frm,{measured_volume:c.numeric(a.start_meter_reading)&&c.numeric(a.end_meter_reading)&&x>=0&&y>=x?c.round(y-x,3):null});}
velora.ui.form.on("Terminal Loading Operation",{start_meter_reading:compute,end_meter_reading:compute});})();
