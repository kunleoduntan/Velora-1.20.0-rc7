from velora_governmentone.authority import AuthorityDraft
from velora_governmentone.erp_integration import validate_commitment, authorise_commitment
from velora_governmentone.ledger import lock_year
from velora import get_doc, throw

class Commitment(AuthorityDraft):
    def validate(self):
        super().validate()
        validate_commitment(self)

    def before_submit(self):
        # PO row first, then the year lock, matching PO submission order.
        if self.purchase_order_reference:
            from sqlalchemy import select
            from velora.db import conn
            from velora.db.tables import get_table
            t=get_table('Purchase Order')
            conn().execute(select(t.c.name).where(t.c.name==self.purchase_order_reference).with_for_update()).first()
        super().before_submit()
        authorise_commitment(self)

    def before_cancel(self):
        lock_year(self.fiscal_year)
        if self.purchase_order_reference and get_doc('Purchase Order',self.purchase_order_reference,ignore_permissions=True).docstatus==1:
            throw('Cancel the linked Purchase Order before cancelling its commitment.')
        super().before_cancel()
