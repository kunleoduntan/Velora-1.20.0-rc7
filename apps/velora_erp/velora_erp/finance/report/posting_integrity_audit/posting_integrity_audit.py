from velora.reporting import Column, ReportBuilder
from velora_erp.finance.reconciliation_history import require_admin
from velora_erp.finance.posting_integrity import audit


def execute(filters=None):
    require_admin()
    rb=ReportBuilder('Posting Integrity Audit',[Column('batch','Posting Batch'),Column('source_type','Source Type'),Column('source','Source Document'),Column('account','Account'),Column('line','Posting Line'),Column('status','Result'),Column('detail','Details')])
    for r in audit(exceptions_only=bool(int((filters or {}).get('exceptions_only',1) or 0))): rb.row(r)
    return rb.build(notes=['Current active records only; cancelled envelopes are removed by design. Historical source types may require investigation. This structural check is not a certification of permitted account usage or subledger accuracy. No repair or posting performed.'])
