"""Restricted, source-backed postpaid utility billing via native ERP invoices."""
from decimal import Decimal, ROUND_HALF_UP
from sqlalchemy import select
from velora import Document, db, get_doc, new_doc, throw
from velora.db.tables import get_table
from velora.meta.registry import registry
from nexestate.transactions import amount, active, lock_property
from nexestate.meter_closure import lock_meter
from nexestate.operational_closure import required, number


def linked_invoices(name):
    if not registry.exists('Sales Invoice'):
        return []
    t = get_table('Sales Invoice')
    return db.conn().execute(select(t.c.name).where(t.c.source_doctype=='Utility Bill', t.c.source_document==name, t.c.docstatus!=2)).all()


class UtilityBilling(Document):
    def validate(self):
        if not registry.exists('Sales Invoice'):
            throw('Utility billing requires VeloraERP')
        required(self, 'meter', 'meter_reading', 'lease', 'erp_revenue_account', 'billing_date', 'due_date', 'utility_charge_evidence', 'tax_review_reason')
        meter = get_doc('Utility Meter', self.meter)
        lock_property(meter.property)
        meter = lock_meter(self.meter)
        reading = get_doc('NexEstate Meter Reading', self.meter_reading)
        lease = get_doc('Lease Agreement', self.lease)
        tariff = get_doc('Utility Tariff', meter.tariff)
        if reading.docstatus != 1 or reading.meter != meter.name or meter.status!='Active':
            throw('Submitted reading for active meter required')
        if lease.docstatus != 1 or lease.landlord or lease.property != meter.property or not lease.erp_customer or not lease.ownership_evidence:
            throw('Submitted own-property lease with ERP mapping required')
        earlier = [r['reading_date'] for r in active('NexEstate Meter Reading', meter=meter.name) if r['reading_date'] < reading.reading_date]
        period_start = max(earlier) if earlier else meter.opening_date
        if not lease.lease_start_date <= period_start < reading.reading_date <= lease.lease_end_date:
            throw('Entire consumption period must belong to the selected lease')
        if self.billing_date != reading.reading_date or self.due_date < self.billing_date:
            throw('Billing date must equal reading date; due date cannot precede it')
        if tariff.billing_model != 'Flat Rate' or tariff.utility_type != meter.utility_type or number(tariff.tax_percent) or amount(self.penalty_amount) or amount(self.previous_balance):
            throw('Only reviewed no-tax flat-rate billing, without penalties or balance carry-forward, is enabled')
        customer = get_doc('Customer', lease.erp_customer)
        account = get_doc('Account', self.erp_revenue_account)
        if customer.disabled or account.root_type!='Income' or account.is_group or account.is_control_account or account.disabled:
            throw('Invalid ERP mapping')
        from velora_erp.finance.source_documents import finance_settings
        if finance_settings()['base_currency'] != 'NGN':
            throw('Only NGN base currency supported')
        self.property = meter.property
        self.utility_type = meter.utility_type
        self.erp_customer = lease.erp_customer
        self.consumption = number(reading.consumption)
        self.consumption_charge = (self.consumption * amount(tariff.flat_rate_per_unit)).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)
        self.fixed_charge = amount(tariff.fixed_charge)
        self.tax_amount = 0
        self.total_amount = self.consumption_charge + self.fixed_charge
        if self.total_amount <= 0:
            throw('Positive utility charge required')
        self.sales_invoice = None
        self.outstanding_amount = None
        self.status = 'Billing Request'
        if self.docstatus==1 and any(r['name']!=self.name for r in active(self.doctype, meter_reading=reading.name)):
            throw('Reading already billed')

    def on_submit(self):
        new_doc('Sales Invoice', party=self.erp_customer, currency='NGN', exchange_rate=1, invoice_date=self.billing_date, posting_date=self.billing_date, due_date=self.due_date, source_doctype=self.doctype, source_document=self.name, party_reference=self.name, lines=[dict(account=self.erp_revenue_account, description='Metered utility '+self.name, quantity=1, rate=self.total_amount)]).insert()

    def before_cancel(self):
        lock_property(self.property)
        lock_meter(self.meter)
        if linked_invoices(self.name):
            throw('Cancel or delete the linked ERP invoice first')
        self.status='Cancelled'


def validate_utility_invoice(doc, source):
    get_doc('Utility Bill', source.name)
    if doc.party!=source.erp_customer or doc.currency!='NGN' or amount(doc.exchange_rate)!=1 or doc.invoice_date!=source.billing_date or doc.posting_date!=source.billing_date or doc.due_date!=source.due_date or doc.party_reference!=source.name:
        throw('ERP invoice must preserve utility source identity and dates')
    if len(doc.lines)!=1 or amount(doc.grand_total)!=amount(source.total_amount) or amount(doc.tax_amount):
        throw('ERP invoice must reconcile exactly to utility source')
    line=doc.lines[0]
    if line.account!=source.erp_revenue_account or line.item_code or line.tax_code or line.tax_account or amount(line.tax_rate) or amount(line.quantity)!=1 or amount(line.rate)!=amount(source.total_amount) or amount(line.discount_percentage) or amount(line.discount_amount) or line.description!='Metered utility '+source.name:
        throw('ERP utility line differs from authorised source')
