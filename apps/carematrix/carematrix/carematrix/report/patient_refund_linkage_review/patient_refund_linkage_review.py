"""Read-only healthcare source linkage exceptions; not an ERP balance or repair utility."""
from velora.reporting import Column, ReportBuilder
from carematrix import host, policy
from carematrix.erp_deposits import PURPOSES


def rows(doctype, filters, fields):
    out = host.get_list(doctype, filters=filters, fields=fields, order_by='name asc', limit_page_length=0)
    if any(any(f not in r for f in fields) for r in out):
        host.throw('Required reconciliation fields are not readable.')
    return out


def lookup(doctype, name, fields):
    if not name:
        return None
    found = rows(doctype, {'name': name}, fields)
    return found[0] if found else None


def execute(filters=None):
    if not policy.is_system_manager():
        host.throw('Only a System Manager may review refund linkage.')
    patient = (filters or {}).get('patient')
    if not isinstance(patient, str) or not patient:
        host.throw('Select one patient.')
    host.has_permission('Healthcare Patient', 'read', doc=patient, throw=True)
    host.has_permission('Patient Payment', 'read', throw=True)
    rb = ReportBuilder('Patient Refund Linkage Review', [Column('refund','Patient Refund'), Column('date','Refund Date','Date'), Column('original','Original Deposit'), Column('erp_payment','Refund Reference'), Column('receipt','Original Receipt'), Column('state','Linkage Review')])
    erp = all(host.registry.exists(dt) for dt in ('Payment','Receipt'))
    if erp:
        for dt in ('Payment','Receipt'):
            host.has_permission(dt, 'read', throw=True)
    fields = ['name','payment_date','refund_deposit','refund_reference','payment_status']
    for refund in rows('Patient Payment', {'patient':patient,'purpose':'Deposit Refund','docstatus':1}, fields):
        receipt = None
        original = lookup('Patient Payment', refund.refund_deposit, ['patient','purpose','docstatus','payment_entry','payment_status'])
        if not erp or str(refund.refund_reference or '').startswith('CMF-'):
            state = 'Standalone reference — ERP review not applicable'
        elif not refund.refund_deposit or not refund.refund_reference:
            state = 'Missing original deposit or refund reference'
        elif not original:
            state = 'Original deposit missing or not readable'
        elif original.patient != patient or original.docstatus != 1 or original.purpose not in PURPOSES or original.payment_status != 'Completed':
            state = 'Original deposit is not a completed deposit for this patient'
        else:
            receipt = original.payment_entry
            payment = lookup('Payment', refund.refund_reference, ['docstatus','purpose','source_doctype','source_document','refund_receipt'])
            source = lookup('Receipt', receipt, ['docstatus','source_doctype','source_document'])
            if not payment or not source:
                state = 'ERP reference missing or not readable'
            elif payment.source_doctype != 'Patient Payment' or payment.source_document != refund.name or payment.refund_receipt != receipt or source.source_doctype != 'Patient Payment' or source.source_document != refund.refund_deposit or payment.purpose != 'Customer Refund':
                state = 'ERP source or original receipt mismatch'
            elif payment.docstatus != 1 or source.docstatus != 1 or refund.payment_status != 'Completed':
                state = 'Not fully posted'
            else:
                state = 'References match — financial review still required'
        rb.row(dict(refund=refund.name,date=refund.payment_date,original=refund.refund_deposit,erp_payment=refund.refund_reference,receipt=receipt,state=state))
    return rb.build(filters=[('Patient',patient),('Basis','Visible healthcare refund references only. Does not certify balances or identify unrelated ERP refunds.')])
