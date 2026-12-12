from velora import Document, throw
from energyone.services.erp_adapter import make_idempotency_key, validate_outbox_payload

class ERPIntegrationOutbox(Document):
    def validate(self):
        if not self.flags.ignore_permissions:
            throw("Integration queue records are maintained by the operational integration engine.")
        try:
            self.payload_json = validate_outbox_payload(self.payload_json)
            expected = make_idempotency_key(self.source_doctype, self.source_name, self.integration_event)
        except ValueError as exc:
            throw(str(exc))
        if not self.idempotency_key:
            self.idempotency_key = expected
        if int(self.attempt_count or 0) < 0:
            throw("Attempt Count cannot be negative.")
        if int(self.max_attempts or 0) < 1:
            throw("Maximum Attempts must be at least 1.")
        if self.status in ("Posted", "Draft Created") and not self.target_name:
            throw("Posted integration records must have an ERP Target Record.")
        if self.status == "Posted" and not self.posted_at:
            throw("Posted integration records must have Posted At.")
        if self.status == "Processing" and not self.last_attempt_at:
            throw("Processing records must record Last Attempt At.")
    def before_delete(self):
        if self.target_name or self.status in ("Processing", "Source Cancelled"):
            throw("Integration lineage and cancelled source evidence cannot be deleted.")
