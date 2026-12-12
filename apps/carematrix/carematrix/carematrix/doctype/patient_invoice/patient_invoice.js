(function(){
 velora.ui.form.on('Patient Invoice',{refresh:function(frm){
  if(velora.calc.draft(frm,'Patient Invoice'))frm.set_intro('Draft preview only. Tax defaults, HMO coverage, capitation and approval are recalculated and checked on the server.');
 }});
})();
