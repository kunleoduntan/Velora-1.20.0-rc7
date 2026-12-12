from velora import Document, throw
class EmergencyResponseDrill(Document):
 def validate(self):
  if self.actual_end and self.actual_start and self.actual_end < self.actual_start: throw("Drill end cannot precede start.")
  if self.participants_count is not None and self.participants_count < 0: throw("Participant count cannot be negative.")
  if self.drill_status == "Completed" and not (self.actual_end and (self.observations or self.lessons_learned)): throw("Completed drill requires end time and observations or lessons learned.")
  if self.drill_status == "Completed" and self.drill_rating == "Needs Improvement" and not self.corrective_actions_reference: throw("Needs-improvement drill requires corrective action reference.")
