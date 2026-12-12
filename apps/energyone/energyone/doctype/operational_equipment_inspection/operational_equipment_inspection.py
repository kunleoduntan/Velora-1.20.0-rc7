from velora import Document, get_doc, throw
class OperationalEquipmentInspection(Document):
    def validate(self):
        get_doc("Operational Facility", self.operational_facility, ignore_permissions=True)
        if self.inspection_result in ("Fail", "Pass with Actions") and not (self.defects_found or self.inspection_checklist or "").strip():
            throw("Failed or action-required inspections need findings documented.")
        if self.action_required and not self.maintenance_work_order and not (self.follow_up_due or "").strip():
            throw("Follow-up requires a work order or due date.")
        if self.status == "Closed" and not (self.closure_notes or "").strip():
            throw("Closed inspection records require closure notes.")
