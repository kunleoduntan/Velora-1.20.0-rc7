"""Only exact, owned hand-offs can be reversed by a healthcare source."""
from . import host


def managed_cancel_dependency(doctype, name, childtype, childname):
    mapping = {('Patient Invoice','Sales Invoice'): ('sales_invoice','insurer_sales_invoice'),
               ('HMO Capitation Run','Sales Invoice'): ('sales_invoice',),
               ('Patient Payment','Receipt'): ('payment_entry',),
               ('Patient Payment','Payment'): ('refund_reference',)}
    fields = mapping.get((doctype,childtype))
    if not fields or not host.registry.exists(childtype): return False
    if childname not in [host.db.get_value(doctype,name,f) for f in fields]: return False
    row=host.db.get_value(childtype,childname,['source_doctype','source_document'],as_dict=True)
    return bool(row and row.source_doctype==doctype and row.source_document==name)


def active_remittance_owners(receipt):
    if not receipt or not host.registry.exists('HMO Remittance Item'): return set()
    return {r.parent for r in host.get_all('HMO Remittance Item', filters={'payment_entry':receipt,'parenttype':'HMO Remittance'}, fields=['parent'])
            if host.db.get_value('HMO Remittance',r.parent,'docstatus')==1}


def guard_direct_cancellation(doc):
    if doc.doctype=='Receipt' and active_remittance_owners(doc.name):
        host.throw('Cancel the original HMO Remittance first; its ERP receipt must remain reconciled.')
    if doc.get('source_doctype') not in ('Patient Invoice','HMO Capitation Run','Patient Payment'): return
    dt, name=doc.source_doctype,doc.source_document
    if managed_cancel_dependency(dt,name,doc.doctype,doc.name) and host.db.get_value(dt,name,'docstatus')==1:
        host.throw('Reverse the healthcare source document first; its ERP hand-off is managed by CareMatrix.')
