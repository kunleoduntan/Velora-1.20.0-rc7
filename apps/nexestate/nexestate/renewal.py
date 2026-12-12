"""Lease renewal: confirming a renewal drafts the next lease term for review and marks the current lease Renewed."""
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from sqlalchemy import update
from velora import Document, db, get_doc, new_doc, throw
from velora.db.tables import get_table
from nexestate.transactions import amount, lock_property, active

CENT = Decimal('.01')


class LeaseRenewal(Document):
    def validate(self):
        lease = get_doc('Lease Agreement', self.lease)
        lock_property(lease.property)
        lease = get_doc('Lease Agreement', self.lease)
        if lease.docstatus != 1 or lease.status != 'Active':
            throw('Only an active submitted lease can be renewed')
        if not self.new_end_date or self.new_end_date <= lease.lease_end_date:
            throw('The new end date must be after the current lease end')
        new_rent = amount(self.new_rent_amount)
        if new_rent <= 0:
            throw('A positive renewal rent is required')
        if self.renewal_date and self.renewal_date > lease.lease_end_date:
            throw('Renewal must be agreed on or before the current lease end')
        self.previous_end_date, self.previous_rent_amount = lease.lease_end_date, lease.rent_amount
        self.escalation_applied_percent = float(((new_rent - amount(lease.rent_amount)) / amount(lease.rent_amount) * 100).quantize(CENT, ROUND_HALF_UP))
        self.status = 'Confirmed' if self.docstatus == 1 else 'Draft'
        if self.docstatus == 1 and any(r['name'] != self.name for r in active('Lease Renewal', lease=self.lease)):
            throw('This lease has already been renewed')

    def on_submit(self):
        old = get_doc('Lease Agreement', self.lease)
        keep = ('property', 'tenant', 'landlord', 'billing_cycle', 'custom_cycle_months', 'erp_customer', 'erp_revenue_account', 'ownership_evidence', 'tax_review_reason', 'security_deposit_amount')
        new = new_doc('Lease Agreement', lease_start_date=old.lease_end_date + timedelta(days=1), lease_end_date=self.new_end_date, rent_amount=self.new_rent_amount,
                      **{k: old.get(k) for k in keep if old.get(k) is not None}).insert()
        t, r = get_table('Lease Agreement'), get_table('Lease Renewal')
        db.conn().execute(update(t).where(t.c.name == old.name).values(status='Renewed'))
        db.conn().execute(update(r).where(r.c.name == self.name).values(new_lease=new.name))

    def before_cancel(self):
        lock_property(get_doc('Lease Agreement', self.lease).property)
        nl = get_doc('Lease Renewal', self.name).new_lease
        if nl and get_doc('Lease Agreement', nl).docstatus != 0:
            throw('Cancel the renewed lease first')
        t = get_table('Lease Agreement')
        db.conn().execute(update(t).where(t.c.name == self.lease).values(status='Active'))
