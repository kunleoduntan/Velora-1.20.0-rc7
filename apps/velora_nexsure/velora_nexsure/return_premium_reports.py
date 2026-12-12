"""Permission-aware operational registers. No invented estimates or tax balances."""
from decimal import Decimal
from velora import throw
from velora.reporting.model import Column, ReportBuilder
from .operational_reports import submitted_rows
from .return_premium import RETURN


def verified_rows(filters):
    fields=['name','policy_contract','policyholder','transaction_date','original_receipt','original_gross','retained_commission','original_vat','vat_adjustment','refund_amount','paid_amount','outstanding_amount','payment_status','erp_payment','posting_batch','unexpired_days']
    for r in submitted_rows(RETURN,fields,filters):
        vals=[Decimal(str(r[k] or 0)) for k in ('refund_amount','paid_amount','outstanding_amount')]
        if not r['posting_batch'] or vals[0] != vals[1]+vals[2] or min(vals)<0:
            throw('Return premium balance or posting reference requires reconciliation')
        if vals[1] and (r['payment_status']!='Posted' or not r['erp_payment']):
            throw('Paid amount has no posted payment reference')
        yield r


def register(filters):
    cols=[Column('name','Return Premium'),Column('policy_contract','Policy'),Column('policyholder','Policyholder'),Column('transaction_date','Termination Date','Date'),Column('original_receipt','Original Receipt'),Column('unexpired_days','Unexpired Days','Int',total='none'),Column('original_gross','Original Gross Premium','Currency'),Column('retained_commission','Retained Commission','Currency'),Column('original_vat','Original VAT','Currency'),Column('vat_adjustment','VAT Adjustment','Currency'),Column('refund_amount','Approved Refund','Currency'),Column('paid_amount','Posted Refund','Currency'),Column('outstanding_amount','Outstanding','Currency'),Column('payment_status','Status'),Column('erp_payment','ERP Payment'),Column('posting_batch','Payable Posting Batch')]
    rb=ReportBuilder('Return Premium Register',cols,currency='NGN')
    for r in verified_rows(filters):
        rb.row(r,links={'name':{'doctype':RETURN,'name':r['name']},'policy_contract':{'doctype':'Policy Contract','name':r['policy_contract']}})
    rb.total()
    return rb.build(notes=['Submitted current operational records only. Original VAT and retained commission are zero in the currently supported direct advance route. Dates select termination date, not historic as-of balances. Posting references and current settlement state, not independent GL or bank reconciliation.'])


def summary(filters):
    cols=[Column('state','Settlement Status'),Column('records','Transactions','Int'),Column('refund_amount','Approved Refund','Currency'),Column('paid_amount','Posted Refund','Currency'),Column('outstanding_amount','Outstanding','Currency')]
    groups={}
    for r in verified_rows(filters):
        g=groups.setdefault(r['payment_status'],dict(state=r['payment_status'],records=0,refund_amount=Decimal(0),paid_amount=Decimal(0),outstanding_amount=Decimal(0)))
        g['records']+=1
        for k in ('refund_amount','paid_amount','outstanding_amount'):
            g[k]+=Decimal(str(r[k] or 0))
    rb=ReportBuilder('Return Premium Settlement Summary',cols,currency='NGN')
    for state in sorted(groups): rb.row(groups[state])
    rb.total()
    return rb.build(notes=['Current submitted NGN return premium balances, grouped by native Payment posting status. Cancellation of an erroneous Payment restores the outstanding amount but does not reactivate the policy.'])
