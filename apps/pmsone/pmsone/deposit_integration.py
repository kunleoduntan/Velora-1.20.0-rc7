"""Stage 1 correction: reservation-scoped use of existing ERP advance vouchers.
No financial writes, new settlement documents or independent balance ledger.
"""
from decimal import Decimal
from sqlalchemy import select
from velora import db, get_doc, get_list, registry, throw
from velora.db.tables import get_table
from velora.exceptions import PermissionDenied, DoesNotExistError, ValidationError
from velora.permissions import field_access, has_permission
from pmsone.operations import rows

ZERO = Decimal(0)

def corrected_erp():
    return registry.exists('Unapplied Settlement') and all(registry.get('Unapplied Settlement').get_field(f) for f in ('advance_account','posting_batch'))

def _invoice_matches(deposit, invoice):
    # Trusted validation only; no data returned to the caller. ERP remains
    # responsible for checking the initiating user's source access and amounts.
    i = get_doc('Sales Invoice', invoice, ignore_permissions=True)
    if i.source_doctype not in ('PMS Billing Request','PMS Split Billing') or not i.source_document:
        throw('A linked PMS deposit may only settle an invoice for its own reservation.')
    s = get_doc(i.source_doctype, i.source_document, ignore_permissions=True)
    if (s.docstatus != 1 or s.property != deposit['property'] or s.reservation != deposit['reservation']
            or i.party != deposit['erp_customer'] or i.docstatus != 1 or not i.posting_batch):
        throw('A linked PMS deposit may only settle an invoice for its own reservation and guest payer.')


def guard_application(doc):
    if not doc.receipt:
        return
    deposits = rows('PMS Guest Deposit', erp_receipt=doc.receipt, docstatus=1)
    if not deposits:
        return
    if len(deposits)!=1 or not doc.sales_invoice or doc.payment or doc.purchase_invoice:
        throw('Invalid linked PMS deposit settlement; review the original receipt.')
    _invoice_matches(deposits[0], doc.sales_invoice)


def guard_original_receipt(doc):
    if rows('PMS Guest Deposit', erp_receipt=doc.name, docstatus=1):
        throw('A linked PMS deposit receipt cannot be cancelled through the legacy destructive path.')


def lock_receipt(ref):
    # Same source row lock as ERP utilisation, before verifying the receipt.
    t = get_table('Receipt')
    db.conn().execute(select(t.c.name).where(t.c.name==ref).with_for_update()).first()

def check_deposit_link(doc):
    if not corrected_erp():
        return
    d = {'property':doc.property,'reservation':doc.reservation,'erp_customer':doc.erp_customer}
    for s in rows('Unapplied Settlement', receipt=doc.erp_receipt):
        if s['docstatus'] in (1,2):
            if not s['sales_invoice']:
                throw('Prior deposit utilisation cannot be reconciled to this reservation.')
            _invoice_matches(d, s['sales_invoice'])


def utilisation(deposit, rec):
    """Derive current posted usage from source evidence, never spendable capacity.
    Suppress the whole derived result if any contributing records are restricted.
    Draft refunds are shown separately. Cancelled vouchers must have verified pairs.
    """
    if not corrected_erp():
        return {}, 'ERP advance correction unavailable'
    from velora_erp.finance.advance_reversal import _evidence, verify_pair
    from velora_erp.finance.receipt_refunds import validate_advance_evidence
    from datetime import date
    try:
        for dt, fields in [('Receipt',('docstatus','posting_batch','purpose','total_amount','posting_date','currency','exchange_rate','cash_account','lines')),
                           ('Receipt Line',('account','party','party_type','entry_side','amount','invoice_reference','allocation_amount')),
                           ('Unapplied Settlement',('receipt','sales_invoice','docstatus','amount','advance_account','posting_batch','party')),
                           ('Payment',('refund_receipt','purpose','docstatus','total_amount','posting_batch'))]:
            if any(field_access(dt,f)=='hidden' for f in fields):
                raise PermissionDenied('Restricted deposit evidence')
        for dt in ('Unapplied Settlement','Payment'):
            if not has_permission(registry.get(dt),'read'):
                raise PermissionDenied('Restricted deposit evidence')
        if (rec.docstatus!=1 or rec.purpose!='Customer Advance' or not rec.posting_batch or len(rec.lines)!=1
            or rec.total_amount!=deposit.deposit_amount or rec.lines[0].party!=deposit.erp_customer):
            throw('Deposit receipt no longer reconciles.')
        validate_advance_evidence(rec,rec.lines[0],ZERO,max(date.today(),rec.posting_date))
        applied=refunded=pending=ZERO
        for dt, criteria in [('Unapplied Settlement',{'receipt':rec.name}),('Payment',{'refund_receipt':rec.name,'purpose':'Customer Refund'})]:
            source=rows(dt,**criteria)
            # Permission-aware list prevents reporting even a partial total under row restrictions.
            visible=set(); offset=0
            while True:
                page=get_list(dt,filters=criteria,fields=['name'],order_by='name asc',limit=500,offset=offset)
                visible.update(x['name'] for x in page)
                if len(page)<500:break
                offset+=len(page)
            if visible!={x['name'] for x in source}:
                raise PermissionDenied('Restricted deposit evidence')
            for x in source:
                if x['docstatus']==0:
                    if dt=='Payment':pending+=x['total_amount'] or ZERO
                    continue
                if dt=='Unapplied Settlement':
                    # Require visible invoice and billing source before exposing allocation totals.
                    i=get_doc('Sales Invoice',x['sales_invoice'])
                    if any(field_access('Sales Invoice',f)=='hidden' for f in ('source_doctype','source_document','party','docstatus','posting_batch')):
                        raise PermissionDenied('Restricted invoice evidence')
                    if i.source_doctype not in ('PMS Billing Request','PMS Split Billing') or not i.source_document:
                        throw('Settlement invoice source mismatch.')
                    get_doc(i.source_doctype,i.source_document)
                    if any(field_access(i.source_doctype,f)=='hidden' for f in ('property','reservation','docstatus')):
                        raise PermissionDenied('Restricted billing evidence')
                    _invoice_matches({'property':deposit.property,'reservation':deposit.reservation,'erp_customer':deposit.erp_customer},x['sales_invoice'])
                    if x['advance_account']!=rec.lines[0].account or x['party']!=deposit.erp_customer:throw('Settlement evidence mismatch.')
                amount=x['amount'] if dt=='Unapplied Settlement' else x['total_amount']
                if not x['posting_batch'] or amount is None or amount<=0:throw('Missing advance utilisation evidence.')
                if x['docstatus']==2:
                    verify_pair(dt,x['name'],x['posting_batch']);continue
                if x['docstatus']!=1:throw('Unknown utilisation status.')
                batch,_=_evidence(x['posting_batch'],dt,x['name'])
                liability=[l for l in batch.lines if l.account==rec.lines[0].account and l.party_type=='Customer' and l.party==deposit.erp_customer and l.debit==amount and not l.credit]
                if len(liability)!=1:throw('Advance utilisation amount does not reconcile.')
                if dt=='Unapplied Settlement':applied+=amount
                else:refunded+=amount
        residual=deposit.deposit_amount-applied-refunded
        if residual<ZERO or pending>residual:throw('Advance utilisation exceeds original receipt.')
        return dict(applied=applied,refunded=refunded,pending_refunds=pending,residual=residual),'Posted'
    except PermissionDenied:
        return {},'Restricted utilisation evidence'
    except (ValidationError,DoesNotExistError):
        return {},'Exception — review ERP utilisation'
