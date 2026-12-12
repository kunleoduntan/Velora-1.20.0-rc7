from velora import Document, throw
from velora.permissions import check_permission


class FinancialControlException(Document):
    def before_insert(self):
        if not getattr(self.flags, "trusted_reconciliation", False):
            throw("Written only by the reconciliation scheduler.")

    def validate(self):
        if getattr(self.flags, "trusted_reconciliation", False):
            return
        # Default remains administrator-only; explicit native role grants may delegate investigation.
        if not getattr(self, "_old", None):
            throw("Only existing reconciliation cases may be investigated.")
        check_permission(self.meta, "read")
        check_permission(self.meta, "write")
        editable = {"investigation_owner", "investigation_notes", "investigation_state"}
        for field in self.meta.value_fields:
            key = field.fieldname
            if key not in editable and getattr(self, key) != self._old.get(key):
                throw(f"Reconciliation evidence is immutable: {key}.")
        state = self.investigation_state or "Unassigned"
        if state not in ("Unassigned", "Assigned", "Investigating", "Awaiting Evidence"):
            throw("Invalid investigation state.")
        if state != "Unassigned" and not (self.investigation_owner or "").strip():
            throw("Specify an investigation owner.")
        if state in ("Investigating", "Awaiting Evidence") and not (self.investigation_notes or "").strip():
            throw("Record investigation notes.")

    def before_delete(self):
        throw("Reconciliation evidence cannot be deleted.")
