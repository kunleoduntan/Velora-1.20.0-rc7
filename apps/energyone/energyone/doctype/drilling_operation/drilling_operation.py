from velora import Document, get_doc, throw
class DrillingOperation(Document):
    def validate(self):
        get_doc("Well Operational Profile", self.well, ignore_permissions=True)
        start=float(self.start_depth or 0); end=float(self.end_depth or 0); planned=float(self.planned_depth or 0)
        if min(start,end,planned) < 0: throw("Depth values cannot be negative.")
        if self.end_depth is not None and self.start_depth is not None and end < start: throw("End depth cannot be below start depth.")
        if planned and end > planned: throw("End depth cannot exceed planned depth.")
        if self.end_time and self.start_time and self.end_time < self.start_time: throw("End time must be after start time.")
        if self.operation_status == "In Progress" and not self.start_time: throw("In-progress operation requires start date/time.")
        if self.operation_status == "Completed" and not (self.end_time and self.completion_notes or self.operation_summary): throw("Completed operation requires end time and completion details.")
        if self.operation_status == "On Hold" and not (self.safety_controls or self.completion_notes or "").strip(): throw("On-hold operation requires notes or safety controls.")
    def before_submit(self):
        if self.operation_status not in ("Completed", "Cancelled"): throw("Only completed or cancelled drilling operations may be submitted.")
