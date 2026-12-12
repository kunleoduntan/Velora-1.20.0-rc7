from velora import Document, get_doc, throw
class LPGCylinderInspection(Document):
 def validate(self):
  cyl=get_doc("LPG Cylinder Operational Profile",self.cylinder,ignore_permissions=True)
  if self.result=="Failed" and self.disposition=="In Service": throw("Failed cylinder cannot be returned to service.")
  if self.result=="Passed" and self.disposition=="Quarantine": throw("Passed cylinder requires disposition review.")
  if self.next_due_date and self.inspection_date and self.next_due_date<self.inspection_date: throw("Next due date cannot precede inspection.")
  cyl.last_inspection_date=self.inspection_date; cyl.next_inspection_date=self.next_due_date; cyl.cylinder_status={"In Service":"In Service","Quarantine":"Quarantined","Repair":"Quarantined","Retire":"Retired"}.get(self.disposition,"Inspection Due")
  cyl.save(ignore_permissions=True)
