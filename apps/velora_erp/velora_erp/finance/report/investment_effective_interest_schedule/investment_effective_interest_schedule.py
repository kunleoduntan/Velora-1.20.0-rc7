from datetime import date
from decimal import Decimal
from velora import get_doc, throw
from velora.reporting import Column, ReportBuilder
from velora_erp.finance.reconciliation_history import require_admin
from velora_erp.investments.effective_interest import schedule
from velora_erp.investments.calculations import is_fixed_income


def execute(filters=None):
    require_admin()
    name=(filters or {}).get('investment')
    if not name: throw('Select an investment.')
    inv=get_doc('Investment',name)
    if not is_fixed_income(inv.investment_class) or inv.measurement != 'Amortised cost / Cost':
        throw('Select a fixed-income investment measured at amortised cost / cost.')
    if not inv.schedule: throw('No contractual interest schedule exists.')
    flows=[(r.due_date,r.gross_interest) for r in inv.schedule]
    flows.append((inv.maturity_date,inv.principal))
    try:
        checkpoint=(filters or {}).get("measurement_date")
        checkpoints=[date.fromisoformat(str(checkpoint))] if checkpoint else []
        rate, rows = schedule(inv.start_date, Decimal(str(inv.principal))+Decimal(str(inv.acquisition_costs or 0)), flows, checkpoints=checkpoints)
    except ValueError as exc: throw(str(exc))
    rb=ReportBuilder('Investment Effective Interest Schedule',[Column('date','Cash Flow Date','Date'),Column('opening','Opening Carrying Value','Currency',total='none'),Column('income','Effective Interest','Currency'),Column('cash','Gross Cash Receivable','Currency'),Column('closing','Closing Carrying Value','Currency',total='none')])
    for r in rows: rb.row(r)
    return rb.build(filters=[('Investment',name),('Currency',inv.currency),('Annual effective rate (%)',str((rate*100).quantize(__import__('decimal').Decimal('0.000001'))))],notes=['Contractual gross cash flows on Actual/365 compounded basis. Upfront cash reduces net carrying amount. Includes recorded capitalised acquisition costs; excludes taxes, credit losses, modifications, actual receipts and FX; does not post or replace the existing accrual engine. Acquisition costs must be eligible incremental transaction costs. A measurement date inserts a zero-cash checkpoint unless cash is due that day. Review these items before IFRS 9 accounting.'])
