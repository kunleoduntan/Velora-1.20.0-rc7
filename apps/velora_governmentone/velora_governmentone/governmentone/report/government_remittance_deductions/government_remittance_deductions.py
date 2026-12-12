from decimal import Decimal
from velora import get_doc
from velora.db import transaction
from velora.permissions import get_session
from velora.exceptions import PermissionDenied
from velora.reporting import Column,ReportBuilder
from velora_governmentone.ledger import lock_year,position_map
from velora_governmentone.revenue_treasury import revenue_activity


def execute(filters):
    if get_session().user!='Administrator': raise PermissionDenied('Government Remittance Deductions is Administrator-only during alpha.')
    year=filters['fiscal_year']; mda=filters.get('mda'); get_doc('Financial Year',year)
    rb=ReportBuilder('Government Remittance Deductions',[Column('remittance','Remittance'),Column('receipt','Native Receipt'),Column('mda','MDA'),Column('fund','Fund'),Column('programme','Programme'),Column('account','Expense account'),Column('deduction','Actual deduction','Currency'),Column('budget_remaining','Current budget available','Currency',total='none'),Column('status','Budget status')])
    with transaction():
        lock_year(year); positions=position_map(year)
        for b,receipt,_,deductions in revenue_activity(year):
            if mda and b.mda!=mda: continue
            for a,v in deductions.items():
                p=positions[(b.mda,b.fund or '',b.programme or '',a)]
                rb.row(dict(remittance=b.name,receipt=receipt.name,mda=b.mda,fund=b.fund,programme=b.programme,account=a,deduction=v,budget_remaining=p.available,status='Budget breach' if p.available<0 else 'Within authority'),links={'receipt':{'doctype':'Receipt','name':receipt.name},'remittance':{'doctype':b.doctype,'name':b.name}})
    if rb.rows: rb.total()
    return rb.build(notes=['Actual deductions are reconciled to native GL, included in current budget consumption and never hidden to make revenue appear compliant.'])
