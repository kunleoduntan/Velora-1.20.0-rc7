from velora import get_doc, throw
from velora.reporting import Column, ReportBuilder
from velora_erp.finance.reconciliation_history import require_admin, SNAPSHOT
from decimal import Decimal


def execute(filters=None):
    require_admin()
    from velora_erp.finance.reconciliation_monitor import SCOPES
    filters=filters or {}
    scope=filters.get("scope") or "All"
    status=filters.get("status") or "All"
    if scope not in ("All", *SCOPES): throw("Invalid control area.")
    if status not in ("All", "Needs attention", "Exception", "Review", "Incomplete", "Not covered", "Reconciled"): throw("Invalid reconciliation status.")
    name=filters.get('snapshot')
    if not name: throw('Select a captured snapshot.')
    snapshot=get_doc(SNAPSHOT,name)
    rb=ReportBuilder('Financial Control Snapshot History',[Column('scope','Control Area'),Column('account','Account'),Column('basis','Comparison Basis'),Column('source_document','Source Document / Party'),Column('currency','Base Currency'),Column('source_balance','Operational Balance','Currency',total='none'),Column('gl_balance','GL Balance','Currency',total='none'),Column('difference','Difference','Currency',total='none'),Column('status','Status'),Column('detail','Review Details')])
    for row in snapshot.observations:
        if scope != "All" and row["scope"] != scope: continue
        if status == "Needs attention" and row["status"] == "Reconciled": continue
        if status not in ("All", "Needs attention") and row["status"] != status: continue
        row=dict(row)
        for field in ('source_balance','gl_balance','difference'):
            if row.get(field) is not None: row[field]=Decimal(row[field])
        rb.row(row)
    return rb.build(filters=[('Snapshot',name),('Control Area',scope),('Status',status),('Capture Date',str(snapshot.scan_date)),('Captured UTC',str(snapshot.captured_at)),('Scan Mode',snapshot.scan_mode or 'Scheduled (legacy)'),('Requested By',snapshot.requested_by or 'Not recorded')],notes=['Observed current-state balances at capture time, not reconstructed historical closing balances. Review, Incomplete and Not covered are not sign-off.'])
