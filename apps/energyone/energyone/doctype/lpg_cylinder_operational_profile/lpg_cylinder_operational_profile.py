from velora import Document, throw
class LPGCylinderOperationalProfile(Document):
 def validate(self):
  if (self.nominal_capacity or 0)<=0: throw("Cylinder nominal capacity must be positive.")
  if self.next_inspection_date and self.last_inspection_date and self.next_inspection_date<self.last_inspection_date: throw("Next inspection cannot precede last inspection.")
