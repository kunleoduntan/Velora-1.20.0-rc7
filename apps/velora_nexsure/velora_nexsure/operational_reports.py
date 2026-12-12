"""Current operational registers using native permission-aware reads and Excel engine."""
from decimal import Decimal
from velora import get_list, throw
from velora.reporting.model import Column, ReportBuilder


def submitted_rows(dt, fields, filters, extra=None):
    f = {'docstatus': 1, 'currency': 'NGN', **(extra or {})}
    if filters.get('from_date'):
        f['transaction_date'] = ['>=', filters['from_date']]
    if filters.get('to_date'):
        if filters.get('from_date') and filters['from_date'] > filters['to_date']:
            throw('From date must not exceed to date')
        # Use explicit list filters to support both date boundaries.
        f = [[k, '=', v] if not isinstance(v, list) else [k, *v] for k, v in f.items()]
        f.append(['transaction_date', '<=', filters['to_date']])
    offset = 0
    while True:
        page = get_list(dt, filters=f, fields=fields, order_by='transaction_date asc, name asc', limit=1000, offset=offset)
        yield from page
        if len(page) < 1000:
            return
        offset += len(page)


def val(v):
    return Decimal(str(v or 0))


def claim_balances(filters):
    dt = 'Claim Admission'
    fields = ['name','loss_claim','policy_contract','transaction_date','admitted_amount','settled_amount','outstanding_amount','settlement_status','posting_batch']
    cols = [Column('name','Admission'),Column('loss_claim','Loss Claim'),Column('policy_contract','Policy'),Column('transaction_date','Admission Date','Date'),Column('admitted_amount','Initial Liability','Currency'),Column('recognised','Current Recognised Liability','Currency'),Column('settled_amount','Posted Settlements','Currency'),Column('outstanding_amount','Outstanding Liability','Currency'),Column('settlement_status','Settlement Status'),Column('posting_batch','Initial Posting Batch')]
    rb = ReportBuilder('Admitted Claim Balance Register', cols, currency='NGN', subtitle='Current operational balances (not historical as-of)')
    for row in submitted_rows(dt, fields, filters):
        if not row['posting_batch']:
            throw('Submitted claim lacks posting evidence; investigate before reporting')
        row['recognised'] = val(row['settled_amount']) + val(row['outstanding_amount'])
        rb.row(row, links={'name':{'doctype':dt,'name':row['name']}})
    rb.total('Total')
    return rb.build(notes=['Only submitted admissions; cancelled records excluded. Current maintained operational balances, not an independent GL reconciliation or historical valuation. Dates, if selected, filter admission date, not as-of balances.'])


def reserve_movements(filters):
    dt = 'Claim Reserve Movement'
    fields = ['name','claim_admission','revised_assessment','transaction_date','previous_reserve','revised_reserve','movement_amount','posting_batch']
    cols = [Column('name','Movement'),Column('claim_admission','Admission'),Column('revised_assessment','Assessment'),Column('transaction_date','Date','Date'),Column('previous_reserve','Previous Recognised Amount','Currency',total='none'),Column('revised_reserve','Revised Recognised Amount','Currency',total='none'),Column('movement_amount','Signed Movement','Currency'),Column('posting_batch','Posting Batch')]
    rb = ReportBuilder('Posted Claim Reserve Movement Register', cols, currency='NGN')
    for row in submitted_rows(dt, fields, filters):
        if not row['posting_batch']:
            throw('Submitted reserve movement lacks posting evidence')
        rb.row(row, links={'name':{'doctype':dt,'name':row['name']}})
    rb.total('Net reserve movements')
    return rb.build(notes=['Positive movements increase recognised claim liabilities; negative movements release liabilities. Current active postings only; not a historical ledger or IFRS 17 measurement.'])


def posted_payments(filters, dt, title, amount, source_field):
    fields=['name',source_field,'transaction_date',amount,'erp_payment','payment_status','payment_reference']
    cols=[Column('name','Authorisation'),Column(source_field,'Source'),Column('transaction_date','Date','Date'),Column(amount,'Posted Amount','Currency'),Column('erp_payment','ERP Payment'),Column('payment_reference','Bank Reference')]
    rb=ReportBuilder(title,cols,currency='NGN')
    for row in submitted_rows(dt,fields,filters,{'payment_status':'Posted'}):
        if not row['erp_payment']:
            throw('Posted authorisation lacks ERP payment reference')
        rb.row(row,links={'name':{'doctype':dt,'name':row['name']}})
    rb.total('Total')
    return rb.build(notes=['Only submitted authorisations marked posted by the native payment hooks. Draft and cancelled payments excluded; no external bank transfer or bank reconciliation is implied.'])
