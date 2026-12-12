from velora import Document, get_doc, throw
class PermitToWork(Document):
    def validate(self):
        get_doc("Operational Facility", self.operational_facility, ignore_permissions=True)
        if self.end_datetime and self.start_datetime and self.end_datetime < self.start_datetime:
            throw("Permit end must be after permit start.")
        if self.status == "Issued":
            if not (self.hazard_assessment or "").strip() or not (self.precautions or "").strip():
                throw("Issued permits require hazard assessment and precautions.")
            if self.permit_type in ("Hot Work", "Confined Space", "Electrical Isolation") and not self.isolation_confirmation:
                throw("This permit type requires isolation confirmation.")
            if self.gas_test_required and not (self.gas_test_result or "").strip():
                throw("Required gas test result/reference is missing.")
        if self.status == "Completed" and not (self.completion_notes or "").strip():
            throw("Completed permits require completion notes.")
    def before_submit(self):
        if self.status not in ("Completed", "Cancelled"):
            throw("Only completed or cancelled permits may be submitted.")
