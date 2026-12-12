from velora import Document, get_doc, throw
from velora_governmentone.budget import amount
from velora_governmentone.ledger import lock_year, position_map

class CommitmentRelease(Document):
    def validate(self):
        c=get_doc('Commitment',self.commitment)
        if c.purchase_order_reference: throw('Linked procurement obligations and releases must be controlled by the native ERP lifecycle.')
        y=get_doc('Financial Year',self.fiscal_year)
        if c.docstatus!=1 or c.fiscal_year!=self.fiscal_year:
            throw('Submitted commitment in same financial year required.')
        if not self.release_date or not str(c.commitment_date)<=str(self.release_date)<=str(y.end_date):
            throw('Release date must follow commitment and be within financial year.')
        if not self.reason or not self.reason.strip(): throw('Release reason required.')
        amount(self.amount)
    def before_submit(self):
        lock_year(self.fiscal_year)
        position_map(self.fiscal_year,candidate=self)
    def before_cancel(self):
        lock_year(self.fiscal_year)
        position_map(self.fiscal_year,exclude=(self.doctype,self.name))
