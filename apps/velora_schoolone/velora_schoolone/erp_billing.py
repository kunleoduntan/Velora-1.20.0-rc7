"""Native ERP handoff for reviewed, full-term, no-tax school bills.
No independent ledger, assumed tax exemption or FX. Approved concessions use preserved net lines.
"""
from datetime import date
from decimal import Decimal
from sqlalchemy import select
from velora import db, get_doc, new_doc, registry, throw
from velora.db.tables import get_table
from .academics import num

def erp_available():
    return 'velora_erp' in registry.apps and all(registry.exists(dt) for dt in ('Customer','Account','Sales Invoice','Finance Settings'))

def mapping_snapshot(bill):
    return (bill.erp_customer,bill.currency,[(r.erp_revenue_account,r.billing_description) for r in bill.items or []])

def populate_mapping(bill,sf,term):
    # Expose mappings in the draft for review, but only the native ERP validates them at submit.
    bill.erp_customer=sf.erp_customer_reference or None
    bill.currency=get_doc('School',bill.school).default_currency.upper()
    for r in bill.items:
        cat=get_doc('Fee Category',r.fee_category)
        if cat.school!=bill.school:throw('Cross-school fee category.')
        r.erp_revenue_account=cat.erp_revenue_account or None
        r.billing_description=f'{cat.category_name} — {term.term_name}'

def prepare_submission(bill,sf,term):
    if not erp_available():throw('Install VeloraERP before submitting an integrated fee bill. Standalone bills remain drafts.')
    from velora.workflows import managed_state_fields
    for field in managed_state_fields(bill.doctype):
        if bill._old.get(field)!=bill.get(field):throw('Use native workflow actions before submitting the bill.')
    if not bill.invoice_date or not bill.due_date or not term.start_date<=bill.invoice_date<=term.end_date or bill.invoice_date>date.today() or bill.due_date<bill.invoice_date:throw('Provide a valid invoice date within the term and a due date on or after it.')
    if not (bill.tax_review_reason or '').strip():throw('Document the reviewed no-tax treatment before invoice creation.')
    concessions=get_table('Fee Concession')
    if db.conn().execute(select(concessions.c.name).where(concessions.c.school_fee_bill==bill.name,concessions.c.docstatus==0)).first():throw('Resolve the draft concession before posting.')
    if num(bill.net_amount)==0:
        if not bill.approved_concession or num(bill.concession_amount)!=num(bill.total_amount) or any(num(r.net_amount)!=0 for r in bill.items):throw('A fully waived bill requires an approved full concession.')
        # No consideration, invoice or accounting entry under the supported net-fee policy.
        return
    if num(bill.net_amount)<0 or any(num(r.net_amount)<=0 for r in bill.items):throw('Zero-net individual lines require separate financial treatment.')
    if not sf.erp_customer_reference:throw('Map an existing ERP customer to the student fee structure.')
    customer=get_doc('Customer',sf.erp_customer_reference)
    if customer.disabled:throw('Select an active ERP Customer.')
    from velora_erp.finance.source_documents import finance_settings
    currency=get_doc('School',bill.school).default_currency.upper()
    if currency!=finance_settings()['base_currency']:throw('Only ERP base-currency billing is qualified.')
    bill.erp_customer=customer.name;bill.currency=currency
    for r in bill.items:
        cat=get_doc('Fee Category',r.fee_category)
        if cat.school!=bill.school:throw('Cross-school fee category is not eligible for ERP billing.')
        if not cat.erp_revenue_account:throw('Map an ERP revenue account for every fee category.')
        account=get_doc('Account',cat.erp_revenue_account)
        if account.root_type!='Income' or account.disabled or account.is_group:throw('Fee revenue account must be an active posting income account.')
        r.erp_revenue_account=account.name;r.billing_description=f'{cat.category_name} — {term.term_name}'

def create_draft_invoice(bill):
    if num(bill.net_amount)==0:return
    new_doc('Sales Invoice',party=bill.erp_customer,currency=bill.currency,exchange_rate=1,invoice_date=bill.invoice_date,posting_date=bill.invoice_date,due_date=bill.due_date,source_doctype=bill.doctype,source_document=bill.name,party_reference=bill.name,narration=f'School fees {bill.name}',lines=[dict(account=r.erp_revenue_account,description=r.billing_description,amount=r.net_amount,quantity=1,rate=r.net_amount,tax_rate=0,tax_amount=0) for r in bill.items]).insert()

def validate_invoice(doc,source):
    # Recheck ordinary source-document permissions; ERP already holds the source row lock.
    source=get_doc('School Fee Bill',source.name)
    if source.approved_concession and num(source.net_amount)==0:throw('Fully waived school bills cannot generate an ERP invoice.')
    if source.approved_concession:
        concession=get_doc('Fee Concession',source.approved_concession)
        if concession.docstatus!=1 or concession.school_fee_bill!=source.name or num(concession.requested_amount)!=num(source.concession_amount):throw('School fee concession is no longer valid for invoicing.')
    if not source.erp_customer or not source.tax_review_reason or not source.currency:throw('Incomplete submitted fee bill evidence.')
    if doc.party!=source.erp_customer or doc.currency!=source.currency or num(doc.exchange_rate)!=1 or doc.invoice_date!=source.invoice_date or doc.posting_date!=source.invoice_date or doc.due_date!=source.due_date or doc.party_reference!=source.name:throw('Invoice must preserve school fee customer, currency, dates and reference.')
    net=num(source.net_amount or source.total_amount)
    if num(doc.net_amount)!=net or num(doc.grand_total)!=net or num(doc.tax_amount)!=0 or len(doc.lines)!=len(source.items):throw('Invoice must reconcile exactly to the submitted school fee bill.')
    expected=sorted((r.erp_revenue_account,r.billing_description,num(r.net_amount or r.amount)) for r in source.items)
    actual=[]
    for line in doc.lines:
        if line.item_code or line.get('tax_code') or line.get('tax_account') or num(line.tax_rate or 0) or num(line.tax_amount or 0) or num(line.quantity)!=1 or num(line.discount_percentage or 0) or num(line.discount_amount or 0) or num(line.rate)!=num(line.amount):throw('School fee invoice must preserve source price and reviewed no-tax treatment without stock or discounts.')
        actual.append((line.account,line.description,num(line.amount)))
    if sorted(actual)!=expected:throw('Invoice lines must reconcile exactly to school fee source accounts, amounts and descriptions.')

def guard_invoice_source(doc):
    old=getattr(doc,'_old',None) or {}
    if old.get('source_doctype')=='School Fee Bill' and (doc.source_doctype!='School Fee Bill' or doc.source_document!=old.get('source_document')):throw('Cannot detach or replace the submitted school fee source.')

def guard_bill_cancellation(bill):
    if not erp_available():throw('Restore ERP access before cancelling an integrated fee bill.')
    t=get_table('Sales Invoice')
    if db.conn().execute(select(t.c.name).where(t.c.source_doctype==bill.doctype,t.c.source_document==bill.name,t.c.docstatus!=2)).first():throw('Cancel or remove the linked ERP invoice through its native lifecycle before cancelling this bill.')
