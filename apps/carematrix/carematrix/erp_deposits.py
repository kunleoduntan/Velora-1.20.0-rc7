"""Bridge to ERP's existing Unapplied Settlement. No ledger posting here.
Legacy refunds without verified receipt attribution remain blocked.
"""
from decimal import Decimal
from sqlalchemy import select
from velora import db, get_doc, new_doc
from velora.db.tables import get_table
from velora.meta.registry import registry
from velora.permissions import has_permission
from . import host, standalone
from .ledger import money

PURPOSES = ('Advance Payment', 'Appointment Deposit', 'Admission Deposit')


def deposit_receipts(patient):
    return host.get_all('Patient Payment', filters={'patient':patient,'purpose':['in',list(PURPOSES)],'docstatus':1,'payment_status':'Completed'},
                        fields=['name','payment_entry','payment_amount'], order_by='payment_date asc, name asc')


def has_refund_history(customer):
    """Unattributed legacy refunds remain blocked, even when posted by CareMatrix."""
    p,l=get_table('Payment'),get_table('Payment Line')
    rows=db.conn().execute(select(p.c.name,p.c.source_doctype,p.c.source_document,p.c.refund_receipt).join(l,l.c.parent==p.c.name).where(p.c.purpose=='Customer Refund',p.c.docstatus!=2,l.c.party_type=='Customer',l.c.party==customer)).mappings()
    for row in rows:
        if row['source_doctype']!='Patient Payment' or not row['source_document'] or not row['refund_receipt']:
            return True
        pay=host.db.get_value('Patient Payment',row['source_document'],['refund_deposit','refund_reference','patient','docstatus','purpose'],as_dict=True)
        dep=host.db.get_value('Patient Payment',pay.refund_deposit,['payment_entry','patient','docstatus','purpose'],as_dict=True) if pay and pay.refund_deposit else None
        if not pay or not dep or pay.docstatus!=1 or pay.purpose!='Deposit Refund' or pay.refund_reference!=row['name'] or dep.docstatus!=1 or dep.purpose not in PURPOSES or dep.patient!=pay.patient or dep.payment_entry!=row['refund_receipt'] or host.db.get_value('Healthcare Patient',pay.patient,'customer')!=customer:
            return True
    return False


def verify_deposit_receipt(receipt, payment, customer):
    """Do not spend a receipt whose financial or clinical provenance is inconsistent."""
    if (receipt.docstatus != 1 or receipt.source_doctype != 'Patient Payment'
            or receipt.source_document != payment or receipt.purpose != 'Customer Receipt'
            or not receipt.posting_batch or receipt.currency != host.settings_value('default_currency')
            or Decimal(str(receipt.exchange_rate or 0)) != Decimal(1) or len(receipt.lines) != 1):
        host.throw('Healthcare deposit receipt source does not match the original patient payment; reconcile before use.')
    line = receipt.lines[0]
    original = host.db.get_value('Patient Payment', payment, ['patient','payment_entry','payment_amount','purpose','docstatus','payment_status'], as_dict=True)
    if (not original or original.docstatus != 1 or original.payment_status != 'Completed'
            or original.purpose not in PURPOSES or original.payment_entry != receipt.name
            or host.db.get_value('Healthcare Patient', original.patient, 'customer') != customer
            or line.party_type != 'Customer' or line.party != customer or line.entry_side != 'Credit'
            or line.invoice_reference or money(line.allocation_amount) != 0
            or money(line.amount) != money(original.payment_amount) or money(receipt.total_amount) != money(line.amount)):
        host.throw('Healthcare deposit receipt amount or customer differs from the original patient payment; reconcile before use.')


def select_refund_deposit(pay):
    customer=host.db.get_value('Healthcare Patient',pay.patient,'customer')
    if has_refund_history(customer):
        host.throw('Unreconciled legacy refund; review original receipts.')
    candidates=[]
    for dep in deposit_receipts(pay.patient):
        if pay.refund_deposit and dep.name!=pay.refund_deposit: continue
        if pay.admission and host.db.get_value('Patient Payment',dep.name,'admission')!=pay.admission: continue
        if not dep.payment_entry: continue
        receipt=get_doc('Receipt',dep.payment_entry,ignore_permissions=True)
        verify_deposit_receipt(receipt, dep.name, customer)
        if available(receipt)>=money(pay.payment_amount):
            candidates.append(dep.name)
    if len(candidates)!=1:
        host.throw('Select one original patient deposit with sufficient available balance.')
    return candidates[0]


def available(receipt):
    t = get_table('Unapplied Settlement')
    from sqlalchemy import func
    used = db.conn().execute(select(func.sum(t.c.amount)).where(t.c.receipt==receipt.name,t.c.docstatus==1)).scalar()
    allocated = sum((money(l.allocation_amount) for l in receipt.lines), Decimal(0))
    from velora_erp.finance.receipt_refunds import reserved_refunds
    return sum((money(l.amount) for l in receipt.lines if l.party_type=='Customer' and l.entry_side=='Credit'), Decimal(0)) - allocated - money(used) - reserved_refunds(receipt.name)


def allocate(*, customer, invoice, amount, on, source=None, **kw):
    if not source or source[0]!='Patient Invoice' or not registry.exists('Unapplied Settlement'):
        return None, False
    # A cashier must not silently become a finance approver. The native document
    # and its workflow enforce their own create/read/submit permissions.
    meta=registry.get('Unapplied Settlement')
    if not all(has_permission(meta,p) for p in ('create','submit')):
        return None, False
    if not all(has_permission(registry.get(t),'read') for t in ('Receipt','Sales Invoice')):
        return None, False
    with db.transaction():
        standalone.party_lock(customer)
        inv=host.get_doc('Patient Invoice',source[1])
        if has_refund_history(customer):
            return None, False
        # Pending native allocations are handled by finance; never duplicate a draft.
        if host.db.exists('Unapplied Settlement',{'sales_invoice':invoice,'docstatus':0}):
            return None, False
        remainder=money(amount)
        last=None
        for pay in deposit_receipts(inv.patient):
            if remainder<=0: break
            if not pay.payment_entry: continue
            receipt=get_doc('Receipt',pay.payment_entry)
            verify_deposit_receipt(receipt, pay.name, customer)
            free=available(receipt)
            part=min(free,remainder)
            if part<=0: continue
            doc=new_doc('Unapplied Settlement',receipt=receipt.name,sales_invoice=invoice,
                settlement_date=max(host.getdate(on),receipt.posting_date),amount=part,
                narration=f'Apply patient deposit {pay.name} to healthcare invoice {inv.name}')
            doc.insert()
            last=doc.name
            from velora_erp.finance.source_documents import approval_required, approval_gap
            if approval_required(doc.doctype) or approval_gap(doc.doctype):
                return last, False
            doc.submit()
            remainder-=part
        return last, remainder==0


def guard_settlement(doc):
    if not doc.receipt or not doc.sales_invoice: return
    matches=host.get_all('Patient Payment',filters={'payment_entry':doc.receipt,'docstatus':1,'purpose':['in',list(PURPOSES)]},fields=['patient','name'])
    if not matches: return
    if len(matches)!=1: host.throw('Ambiguous healthcare deposit source; reconcile before allocation.')
    # Current party_lock uses one hospital-wide settings row; lock before source checks.
    standalone.party_lock(matches[0].patient)
    receipt=host.get_doc('Receipt',doc.receipt)
    verify_deposit_receipt(receipt, matches[0].name, host.db.get_value('Healthcare Patient', matches[0].patient, 'customer'))
    si=host.get_doc('Sales Invoice',doc.sales_invoice)
    if si.source_doctype!='Patient Invoice': host.throw('CareMatrix deposits must settle the same patient healthcare invoice.')
    inv=host.get_doc('Patient Invoice',si.source_document)
    if inv.docstatus!=1 or inv.patient!=matches[0].patient or host.db.get_value('Healthcare Patient',inv.patient,'customer')!=si.party:
        host.throw('CareMatrix deposit cannot be allocated to another patient or insurer.')
    if has_refund_history(si.party):
        host.throw('Customer refund history requires reconciliation before allocating healthcare deposits.')


def allocated_to(invoice):
    if not invoice or not registry.exists('Unapplied Settlement'): return Decimal(0)
    total=Decimal(0)
    for x in host.get_all('Unapplied Settlement',filters={'sales_invoice':invoice,'docstatus':1},fields=['receipt','amount']):
        if x.receipt and host.db.exists('Patient Payment',{'payment_entry':x.receipt,'docstatus':1,'purpose':['in',list(PURPOSES)]}):
            total+=money(x.amount)
    return total


def on_settlement_change(doc):
    if not doc.sales_invoice: return
    from .utils.billing import sync_invoice_payment
    si=host.get_doc('Sales Invoice',doc.sales_invoice)
    if si.source_doctype=='Patient Invoice' and si.source_document:
        sync_invoice_payment(si.source_document)


def guard_refund(doc):
    """Prevent ERP-side refunds from consuming a healthcare deposit behind its source.

    Existing unrelated refund history is deliberately not inferred or allocated.
    """
    if doc.purpose != 'Customer Refund':
        return
    parties = {l.party for l in doc.lines if l.party_type == 'Customer' and l.entry_side == 'Debit' and l.party}
    for customer in parties:
        patients = host.get_all('Healthcare Patient', filters={'customer':customer}, pluck='name')
        if not patients:
            continue
        standalone.party_lock(customer)
        if not any(deposit_receipts(p) for p in patients):
            continue
        if len(patients)!=1 or doc.get('source_doctype')!='Patient Payment' or not doc.get('source_document'):
            host.throw('Refund healthcare deposits from the original patient payment process; reconcile any legacy refund first.')
        pay=host.get_doc('Patient Payment',doc.source_document)
        if (pay.patient!=patients[0] or pay.docstatus!=1 or pay.purpose!='Deposit Refund'
                or (pay.refund_reference and pay.refund_reference!=doc.name) or len(doc.lines)!=1
                or money(doc.lines[0].amount)!=money(pay.payment_amount)
                or doc.currency!=host.settings_value('default_currency') or not pay.refund_deposit or not doc.refund_receipt
                or host.db.get_value('Patient Payment',pay.refund_deposit,'payment_entry')!=doc.refund_receipt):
            host.throw('ERP refund differs from the submitted healthcare refund source.')
        p,l=get_table('Payment'),get_table('Payment Line')
        prior=db.conn().execute(select(p.c.name,p.c.source_doctype,p.c.source_document).join(l,l.c.parent==p.c.name).where(
            p.c.purpose=='Customer Refund',p.c.docstatus==1,l.c.party_type=='Customer',l.c.party==customer,p.c.name!=doc.name)).mappings()
        for row in prior:
            source=host.db.get_value('Patient Payment',row['source_document'],['patient','purpose','refund_reference','docstatus','payment_status'],as_dict=True) if row['source_doctype']=='Patient Payment' and row['source_document'] else None
            if not source or source.patient!=pay.patient or source.purpose!='Deposit Refund' or source.refund_reference!=row['name'] or source.docstatus!=1 or source.payment_status!='Completed':
                host.throw('Unreconciled legacy customer refund; further healthcare refunds are blocked.')
        from .utils.billing import deposits_held
        taken, refunded, used=deposits_held(pay.patient)
        others=sum((money(x.payment_amount) for x in host.get_all('Patient Payment',filters={'patient':pay.patient,'purpose':'Deposit Refund','docstatus':1,'payment_status':'Pending','name':['!=',pay.name]},fields=['payment_amount'])),Decimal(0))
        # Source status may be Completed while being posted initially; exclude that current amount.
        if pay.payment_status=='Completed': refunded-=float(pay.payment_amount)
        if money(pay.payment_amount)>money(taken)-money(refunded)-money(used)-others:
            host.throw('Refund exceeds the reconciled healthcare deposit balance.')
