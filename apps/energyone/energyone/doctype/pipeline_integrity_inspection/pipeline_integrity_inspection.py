from velora import Document, get_doc, throw
class PipelineIntegrityInspection(Document):
    def validate(self):
        get_doc("Pipeline Segment Operational Profile", self.pipeline_segment, ignore_permissions=True)
        if self.action_required and not (self.action_reference or self.next_due_date): throw("Action-required inspections need action reference or next due date.")
        if self.status == "Closed" and not (self.closure_notes or "").strip(): throw("Closed inspections require closure notes.")
        if self.severity in ("High", "Critical") and self.status == "Recorded" and not self.action_required: throw("High or critical findings require action.")
