from velora.reporting import Column, ReportBuilder
from velora_erp.finance.reconciliation_monitor import run


def execute(filters=None):
    f=filters or {}; scope=f.get('scope') or 'All'
    rb=ReportBuilder('Financial Control Reconciliation', [Column('scope','Control Area'),Column('account','Account'),Column('basis','Comparison Basis'),Column('source_document','Source Document / Party'),Column('currency','Base Currency'),Column('source_balance','Operational Balance','Currency',total='none'),Column('gl_balance','GL Balance','Currency',total='none'),Column('difference','Difference','Currency',total='none'),Column('status','Status'),Column('detail','Review Details')])
    for r in run(scope,exceptions_only=str(f.get('exceptions_only') or '0').lower() in ('1','true'),source_details=str(f.get('source_details') or '0').lower() in ('1','true')): rb.row(r)
    return rb.build(filters=[('Control Area',scope)],notes=['Current-date comparison, debit positive and credit negative. Not an historical snapshot. Review and Not covered are not sign-off. Invoice-only comparisons exclude non-invoice sources; stock uses current account mappings. No automatic journals.'])
