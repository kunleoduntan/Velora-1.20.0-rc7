from collections import defaultdict
from decimal import Decimal
from sqlalchemy import select,func
from velora import db,get_doc,throw
from velora.db.tables import get_table
from velora.reporting import Column,ReportBuilder
from velora_erp.finance.reconciliation_history import require_admin
from velora_erp.finance.reconciliation_monitor import read


def compare(name):
    require_admin()
    run=get_doc('Payroll Run',name)
    if run.docstatus!=1: throw('Select a submitted Payroll Run.')
    slips=read('Salary Slip',['name','net_pay','payroll_payable_account','tax_computation','currency'],payroll_run=name,docstatus=1)
    if not slips: throw('No submitted salary slips found for the run.')
    expected=defaultdict(Decimal); expected_refunds=defaultdict(Decimal); incomplete=set(); missing=[]
    with db.transaction() as conn:
        t=get_table('Salary Slip Line')
        # Join submitted source slips; do not count drafts or other periods.
        s=get_table('Salary Slip')
        lines=conn.execute(select(t.c.component_type,t.c.credit_account,t.c.amount,t.c.component_code).select_from(t.join(s,t.c.parent==s.c.name)).where(s.c.payroll_run==name,s.c.docstatus==1,t.c.component_type.in_(['Deduction','Employer Contribution','Loan Repayment','Loan Interest Recovery','Advance Recovery'])).limit(100001)).all()
        if len(lines)>100000: throw('Payroll run exceeds comparison capacity.')
        for kind,account,amount,code in lines:
            if not account: missing.append(code); continue
            expected[account]+=Decimal(str(amount or 0))
        for slip in slips:
            if not slip['payroll_payable_account']: missing.append(slip['name']); continue
            expected[slip['payroll_payable_account']]+=Decimal(str(slip['net_pay'] or 0))
            for tax in slip['tax_computation'] or []:
                credit=Decimal(str(tax.get('approved_credit_amount') or 0))
                if credit:
                    account=tax.get('tax_liability_account')
                    if not account: missing.append(slip['name']+' PAYE refund'); continue
                    expected_refunds[account]+=credit; expected.setdefault(account,Decimal(0))
        g=get_table('Account Ledger Record')
        actual={a:(Decimal(str(c or 0)),Decimal(str(d or 0))) for a,c,d in conn.execute(select(g.c.account,func.sum(g.c.credit),func.sum(g.c.debit)).where(g.c.source_doctype=='Payroll Run',g.c.source_name==name).group_by(g.c.account))}
    rows=[]
    for account in sorted(expected):
        e=expected[account]; refund=expected_refunds[account]; c,d=actual.get(account,(Decimal(0),Decimal(0)))
        status='Reconciled' if e==c and refund==d else 'Exception'
        rows.append(dict(account=account,expected=e,actual=c,refund=refund,actual_debit=d,difference=(e-refund)-(c-d),status=status,detail='Payroll source credits and approved refund debits only. Shared debit accounts require review.' if status=='Exception' else ''))
    for item in missing: rows.append(dict(status='Incomplete',detail='Missing slip account mapping: '+str(item)))
    return rows


def execute(filters=None):
    name=(filters or {}).get('payroll_run')
    if not name: throw('Select a payroll run.')
    rb=ReportBuilder('Payroll Liability Posting Audit',[Column('account','Liability / Recovery Account'),Column('expected','Expected Credit','Currency'),Column('actual','Posted Credit','Currency'),Column('refund','Expected PAYE Refund Debit','Currency'),Column('actual_debit','Posted Debit','Currency'),Column('difference','Net Difference','Currency'),Column('status','Status'),Column('detail','Details')])
    for r in compare(name): rb.row(r)
    return rb.build(filters=[('Payroll Run',name)],notes=['Compares submitted salary slip deductions, contributions and net pay to GL entries from the selected payroll run. Includes approved PAYE refund credits. Not a remittance balance or current statutory tax liability certification; no independent tax payment or opening balance comparison.'])
