"""Focused enterprise closure: native invoice lineage and folio reconciliation.
No payment allocation, GL posting, or inferred customer-advance balances.
"""
from decimal import Decimal
from velora import db, get_doc, get_list, new_doc, registry, throw
from velora.exceptions import PermissionDenied, DoesNotExistError
from velora.reporting.model import Column, Row, ReportResult
from pmsone.operations import rows, lock
from pmsone.hospitality import Permanent

SOURCES = ('PMS Billing Request', 'PMS Split Billing', 'PMS Walk-in Billing')
ZERO = Decimal(0)


def guard_amendment(doc):
    """Require native cancelled-invoice lineage, not an unlinked reissue.

    ERP external-source validation serializes by source and independently checks
    active duplicates and the original amount/customer/tax. Only new invoices
    are subject to the historical-lineage requirement (legacy active invoices
    remain usable). Native ERP owns cancellation/reversal and approval.
    """
    old = getattr(doc, '_old', None) or {}
    if doc.source_doctype not in SOURCES:
        return
    if doc.get('posting_batch') or (doc.get('amount_settled') or ZERO) != ZERO or doc.get('payment_status') not in (None, '', 'Unpaid'):
        throw('PMS invoice draft cannot contain an existing posting or settlement.')
    if old:
        if old.get('source_doctype') != doc.source_doctype or old.get('source_document') != doc.source_document or old.get('party') != doc.party:
            throw('PMS invoice source and payer cannot be assigned or changed on an existing draft.')
        if (old.get('amended_from') or None) != (doc.get('amended_from') or None):
            throw('PMS invoice amendment reference cannot be changed.')
        return
    previous = [r for r in rows('Sales Invoice', source_doctype=doc.source_doctype,
                                source_document=doc.source_document, party=doc.party)
                if r['docstatus'] == 2]
    parent = doc.get('amended_from')
    if previous and not parent:
        throw('Reissue a cancelled PMS invoice using PMS Invoice Reissue or a native Amend action, not a new unlinked invoice.')
    if parent:
        original = get_doc('Sales Invoice', parent)
        if original.docstatus != 2 or original.source_doctype != doc.source_doctype or original.source_document != doc.source_document or original.party != doc.party:
            throw('PMS invoice amendment must refer to the cancelled invoice for this exact source and payer.')
        if not previous or original.name not in {r['name'] for r in previous}:
            throw('No matching cancelled PMS invoice to amend.')
        # Native amendment validation ensures no second child. Reject a branch
        # off an older cancellation even if legacy invoices lacked linkage.
        if any(r['name'] != original.name and r['creation'] > original.creation for r in previous):
            throw('Amend the most recent cancelled PMS invoice for this source and payer.')



class PMSInvoiceReissue(Permanent):
    """Create a clean, exact native amendment from a cancelled PMS invoice."""
    def validate(self):
        lock(self.property)
        if not registry.exists('Sales Invoice'):
            throw('VeloraERP is required for invoice reissue.')
        original = get_doc('Sales Invoice', self.original_invoice)
        if original.docstatus != 2 or original.source_doctype not in SOURCES:
            throw('Select a cancelled invoice originating from PMSOne.')
        source = get_doc(original.source_doctype, original.source_document)
        if source.property != self.property or source.docstatus != 1:
            throw('Invoice must belong to a submitted billing source in this property.')
        if not (self.reason or '').strip():
            throw('Provide a reason for the exact invoice reissue.')
        if any(r['name'] != self.name for r in rows(self.doctype, original_invoice=original.name)):
            throw('This cancelled invoice already has a reissue request.')
        if any(r['docstatus'] != 2 for r in rows('Sales Invoice',source_doctype=original.source_doctype,source_document=original.source_document,party=original.party)):
            throw('An active invoice already exists for this source and payer.')
    def on_submit(self):
        original = get_doc('Sales Invoice', self.original_invoice)
        # Copy only business fields. Never copy the cancelled posting batch,
        # settlement amounts, approval status/identity, or computed totals.
        line_fields = ('account','description','quantity','rate','amount','tax_code','tax_account','tax_rate','tax_amount')
        values = {f: original.get(f) for f in ('party','currency','exchange_rate','invoice_date','posting_date','due_date','source_doctype','source_document','party_reference','narration')}
        new_doc('Sales Invoice', amended_from=original.name, **values,
                lines=[{f:l.get(f) for f in line_fields} for l in original.lines]).insert()

def _visible_invoice(source, payer, net, tax, currency):
    """Inspect all source/payer candidates, revealing no hidden invoice values.

    The internal count is used only to fail closed if visibility is incomplete.
    No hidden names, amounts or customer identifiers are returned.
    """
    criteria = dict(source_doctype=source.doctype, source_document=source.name, party=payer)
    actual = rows('Sales Invoice', **criteria)
    try:
        found = get_list('Sales Invoice', filters=criteria, fields=['name','docstatus','net_amount','tax_amount','grand_total','amount_settled','currency','posting_batch'], limit=1000)
    except PermissionDenied:
        return 'Restricted or incomplete', None, None, None, None
    if len(found) != len(actual):
        return 'Restricted or incomplete', None, None, None, None
    active = [r for r in found if r['docstatus'] != 2]
    if not active:
        return ('Cancelled — review amendment' if found else 'Invoice missing'), None, None, None, None
    if len(active) != 1:
        return 'Invoice exception', None, None, None, None
    r = active[0]
    if r['net_amount'] != net or (r['tax_amount'] or ZERO) != tax or r['grand_total'] != net + tax or r['currency'] != currency:
        return 'Invoice exception', r['name'], None, None, None
    if r['docstatus'] == 0:
        return 'Draft invoice', r['name'], None, None, None
    settled = r['amount_settled'] or ZERO
    if r['docstatus'] != 1 or not r['posting_batch'] or settled < ZERO or settled > r['grand_total']:
        return 'Invoice exception', r['name'], None, None, None
    return ('Posted — outstanding' if settled < r['grand_total'] else 'Posted — settled'), r['name'], r['grand_total'], settled, r['grand_total']-settled


def folio_settlement(filters):
    prop = filters['property']; p = get_doc('Hospitality Property', prop)
    booking = get_doc('Reservation', filters['reservation'])
    if booking.property != prop or booking.docstatus == 2:
        throw('Select an active reservation belonging to the selected property.')
    # Explicitly honor fields used by the derived report. Internal source charge
    # records are the operational folio owned by the visible reservation.
    from velora.permissions import field_access
    for dt, fields in [('Reservation', ('property','currency')), ('PMS Billing Request', ('property','reservation','charge_reference','amount','tax_amount','erp_customer','currency')), ('PMS Split Billing', ('property','reservation','charge_reference','guest_amount','corporate_amount','guest_tax','corporate_tax','erp_guest_customer','corporate_customer','currency'))]:
        if any(field_access(dt, f) == 'hidden' for f in fields):
            raise PermissionDenied('Folio reconciliation fields are restricted.')
    cols = [Column('charge','Source Charge'), Column('date','Charge Date','Date'), Column('description','Description'), Column('net','Operational Net','Currency'), Column('payer','Payer'), Column('tax','Reviewed Tax','Currency'), Column('invoice','ERP Invoice'), Column('state','Billing Evidence'), Column('posted','Posted Gross','Currency'), Column('settled','ERP Settled','Currency'), Column('outstanding','ERP Outstanding','Currency')]
    output = []
    with db.transaction():
        cs = sorted(rows('PMS Folio Charge', property=prop,reservation=booking.name),key=lambda x:(x['charge_date'],x['name']))
        corrected = {x['charge_reference'] for x in rows('PMS Charge Correction', property=prop,reservation=booking.name,docstatus=1)}
        for c in cs:
            def add(net, state, payer=None, tax=None, invoice=None, posted=None, settled=None, outstanding=None):
                links = {'invoice':{'doctype':'Sales Invoice','name':invoice}} if invoice else {}
                output.append(Row(values=dict(charge=c['name'],date=c['charge_date'],description=c['description'],net=net,payer=payer,tax=tax,invoice=invoice,state=state,posted=posted,settled=settled,outstanding=outstanding),links=links))
            if c['source_type']=='PMS Charge Correction' or c['name'] in corrected:
                add(c['amount'],'Operational reversal' if c['source_type']=='PMS Charge Correction' else 'Operationally reversed'); continue
            refs = [(dt,r) for dt in SOURCES[:2] for r in rows(dt,charge_reference=c['name']) if r['docstatus'] != 2]
            if not refs:
                add(c['amount'],'Unbilled'); continue
            if len(refs) != 1:
                add(c['amount'],'Billing source exception'); continue
            dt, ref = refs[0]
            try:
                source = get_doc(dt,ref['name'])
            except (PermissionDenied, DoesNotExistError):
                add(c['amount'],'Restricted or incomplete'); continue
            if source.property != prop or source.reservation != booking.name or source.currency != c['currency']:
                add(c['amount'],'Billing source exception'); continue
            if source.docstatus == 0:
                add(c['amount'],'Draft billing request'); continue
            shares = [(source.erp_customer,source.amount,source.tax_amount or ZERO)] if dt==SOURCES[0] else [(source.erp_guest_customer,source.guest_amount,source.guest_tax or ZERO),(source.corporate_customer,source.corporate_amount,source.corporate_tax or ZERO)]
            if sum((s[1] for s in shares),ZERO)!=c['amount']:
                add(c['amount'],'Billing source exception'); continue
            for payer,net,tax in shares:
                if not registry.exists('Sales Invoice'):
                    add(net,'ERP unavailable'); continue
                state,invoice,posted,settled,outstanding = _visible_invoice(source,payer,net,tax,c['currency'])
                add(net,state,payer,tax,invoice,posted,settled,outstanding)
    notes = ['Operational net and ERP posted gross are different measures; split shares sum to the original net charge. Blank ERP values are not zero. This is not a checkout approval or receivables ledger.', 'Only generated charges are included; future and unaudited room nights are excluded. Review room-night completeness and all service orders separately.']
    notes.append('Review PMS Deposit Evidence for separately recorded advance applications and refunds on the corrected ERP baseline. ERP invoice outstanding already reflects posted applications; do not subtract the deposit again.')
    return ReportResult('PMS Guest Folio Settlement',cols,output,currency=p.currency,notes=notes)
