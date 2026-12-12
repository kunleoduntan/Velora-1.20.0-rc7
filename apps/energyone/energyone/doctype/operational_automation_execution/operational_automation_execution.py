from velora import Document, throw
class OperationalAutomationExecution(Document):
 def validate(self):
  if self.attempt_number is not None and self.attempt_number < 1: throw("Attempt number must be positive.")
  if self.finished_at and self.started_at and self.finished_at < self.started_at: throw("Execution finish cannot precede start.")
  if self.execution_status == "Succeeded" and self.error_summary: throw("Successful execution cannot have an error summary.")
  if self.execution_status == "Failed" and not (self.error_summary or self.action_result_json): throw("Failed execution requires an error or result record.")
