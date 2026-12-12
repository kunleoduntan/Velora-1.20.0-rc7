from velora_erp.finance.batch_documents import validate_origin, prevent_generated_delete
from velora import Document
from velora_erp.finance.cash_transactions import validate_cash_document, submit_cash_document, ensure_approved
from velora_erp.finance.source_documents import validate_approval_transition
from velora import throw

class Receipt(Document):
    # Cancelling this document unlinks or removes these by itself (see finance/cancellation.py), so they do not block it.
    ignore_linked_doctypes = ("Recognition Schedule", "Schedule Recognition")

    def validate(self):
        validate_cash_document(self, "Receipt")
        validate_origin(self)
        from velora_erp.finance.external_cash_sources import validate as external_source
        external_source(self, "Receipt")
    def before_submit(self):
        ensure_approved(self, required=True)
        validate_origin(self, submitting=True)
        from velora_erp.finance.external_cash_sources import validate as external_source
        external_source(self, "Receipt", "submit")
    def on_submit(self):
        submit_cash_document(self, "Receipt")
    def before_cancel(self):
        from velora_erp.finance.external_cash_sources import validate as external_source
        external_source(self, "Receipt", "cancel")
        from sqlalchemy import select
        from velora import db
        from velora.db.tables import get_table
        p = get_table('Payment')
        if db.conn().execute(select(p.c.name).where(p.c.refund_receipt==self.name,p.c.docstatus==1).limit(1)).first():
            throw('Cancel the linked submitted customer refund before cancelling its original receipt.')
        if self.purpose=='Customer Advance' and db.conn().execute(select(p.c.name).where(p.c.refund_receipt==self.name,p.c.docstatus==2,p.c.posting_batch.isnot(None)).limit(1)).first():
            throw('Original source of reversed advance refund requires ERP-wide immutable cancellation.')
    def before_delete(self):
        prevent_generated_delete(self)
        if self.docstatus == 1:
            throw("A submitted Receipt cannot be deleted.")
