from velora_erp.finance.batch_documents import validate_origin, prevent_generated_delete
from velora import Document, throw
from velora_erp.finance.cash_transactions import validate_cash_document, submit_cash_document, ensure_approved

class Payment(Document):
    # Cancelling this document unlinks or removes these by itself (see finance/cancellation.py), so they do not block it.
    ignore_linked_doctypes = ("Recognition Schedule", "Schedule Recognition")

    def validate(self):
        validate_cash_document(self, "Payment")
        validate_origin(self)
        from velora_erp.finance.external_cash_sources import validate as external_source
        external_source(self, "Payment")
        from velora_erp.finance.receipt_refunds import validate_receipt_refund
        validate_receipt_refund(self)
    def before_submit(self):
        ensure_approved(self, required=True)
        validate_origin(self, submitting=True)
        from velora_erp.finance.external_cash_sources import validate as external_source
        external_source(self, "Payment", "submit")
        from velora_erp.finance.receipt_refunds import validate_receipt_refund
        validate_receipt_refund(self, lock=True)
    def on_submit(self):
        submit_cash_document(self, "Payment")
    def before_cancel(self):
        from velora_erp.finance.external_cash_sources import validate as external_source
        external_source(self, "Payment", "cancel")
        old=self._old
        if old.get('purpose') == 'Customer Refund' and old.get('refund_receipt'):
            if any(getattr(self,k)!=old[k] for k in ('purpose','refund_receipt','posting_batch','posting_date','total_amount','currency','cash_account')):
                throw('Receipt-specific refund cancellation source fields have changed.')
            from sqlalchemy import select
            from velora import db, get_doc
            from velora.db.tables import get_table
            from velora_erp.finance.engine import _resolve_period
            _resolve_period(self.posting_date)
            t=get_table('Receipt')
            db.conn().execute(select(t.c.name).where(t.c.name==self.refund_receipt).with_for_update()).first()
            original = get_doc('Receipt', self.refund_receipt)
            if original.purpose == 'Customer Advance':
                if original.docstatus!=1:
                    throw('Advance refund cancellation source fields have changed.')
                from velora_erp.finance.advance_reversal import reverse_utilisation
                reverse_utilisation(self)
    def before_delete(self):
        prevent_generated_delete(self)
        if self.docstatus == 1:
            throw("A submitted Payment cannot be deleted.")
