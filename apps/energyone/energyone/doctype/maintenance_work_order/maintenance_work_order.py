from velora import Document, get_doc, throw
class MaintenanceWorkOrder(Document):
    def validate(self):
        get_doc("Operational Facility", self.operational_facility, ignore_permissions=True)
        if self.planned_end and self.planned_start and self.planned_end < self.planned_start:
            throw("Planned end must be after planned start.")
        if self.actual_end and self.actual_start and self.actual_end < self.actual_start:
            throw("Actual end must be after actual start.")
        if int(self.downtime_minutes or 0) < 0:
            throw("Operational downtime minutes cannot be negative.")
        if self.status == "In Progress" and not self.actual_start:
            throw("In-progress work orders require actual start.")
        if self.status == "Completed":
            if not self.actual_end or not (self.work_performed or "").strip():
                throw("Completed work orders require actual end and work-performed details.")
            if not (self.test_result or "").strip():
                throw("Completed work orders require test or return-to-service result.")
        if self.status == "On Hold" and not (self.completion_notes or self.isolation_requirements or "").strip():
            throw("On-hold work orders require notes or safety/isolation details.")
    def before_submit(self):
        if self.status not in ("Completed", "Cancelled"):
            throw("Only completed or cancelled maintenance work orders may be submitted.")
