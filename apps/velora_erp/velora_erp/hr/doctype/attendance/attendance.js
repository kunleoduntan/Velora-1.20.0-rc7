
// Draft preview only; server validation and posting remain authoritative.
(function(){const c=velora.calc;function preview(frm){if(!c.draft(frm,"Attendance")||["Approved","Rejected"].includes(frm.doc.approval_status))return;const d=frm.doc;const hours=c.elapsedHours(d.check_in,d.check_out);c.set(frm,{worked_hours:["Absent","On Leave","Holiday","Weekly Off"].includes(d.status)?null:hours});}velora.ui.form.on("Attendance",{check_in:preview,check_out:preview,status:preview});})();
