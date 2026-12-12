from velora import Document, throw


class FinancialControlSnapshot(Document):
    def before_insert(self):
        if not getattr(self.flags, "trusted_reconciliation", False):
            throw("Written only by the reconciliation scheduler.")

    def validate(self):
        if self._old:
            throw("Reconciliation snapshots are immutable.")

    def before_delete(self):
        throw("Reconciliation evidence cannot be deleted.")
