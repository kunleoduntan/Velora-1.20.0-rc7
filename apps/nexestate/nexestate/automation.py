"""Daily estate automation. Everything it creates is a DRAFT for a person to review; it never submits, posts or pays anything."""
import logging
from datetime import date, timedelta
from decimal import Decimal
from sqlalchemy import select, update
from nexestate.txn import tx
from velora import db, get_doc, new_doc
from velora.db.tables import get_table
from velora.meta.registry import registry
from nexestate.transactions import amount, cycle_dates

log = logging.getLogger(__name__)
LEAD_DAYS = 7


@tx
def expire_leases(today):
    t = get_table('Lease Agreement')
    n = db.conn().execute(update(t).where(t.c.docstatus == 1, t.c.status == 'Active', t.c.lease_end_date < today).values(status='Expired')).rowcount
    return n or 0


@tx
def refresh_service_charges(today):
    if not registry.exists('Sales Invoice'):
        return 0
    from nexestate.instalments import outstanding
    t = get_table('Service Charge Invoice'); n = 0
    for name, status, due, total, inv in db.conn().execute(select(t.c.name, t.c.status, t.c.due_date, t.c.total_amount, t.c.sales_invoice).where(t.c.docstatus == 1)).all():
        if not inv:
            s = get_table('Sales Invoice')
            r = db.conn().execute(select(s.c.name).where(s.c.source_doctype == 'Service Charge Invoice', s.c.source_document == name, s.c.docstatus != 2)).first()
            if not r:
                continue
            inv = r[0]
        o = outstanding(inv)
        if o is None:
            new, out = 'Unpaid', None
        else:
            new = 'Paid' if o <= 0 else ('Overdue' if due < today else ('Partially Paid' if o < Decimal(str(total)) else 'Unpaid'))
            out = o
        db.conn().execute(update(t).where(t.c.name == name).values(status=new, outstanding_amount=out, sales_invoice=inv)); n += 1
    return n


def draft_rent_invoices(today):  # each lease in its own transaction so one bad lease never blocks the rest
    if not registry.exists('Sales Invoice'):
        return 0
    from nexestate.escalation import rent_for
    t, r = get_table('Lease Agreement'), get_table('Rent Invoice'); made = 0
    horizon = today + timedelta(days=LEAD_DAYS)
    with db.transaction():
        leases = [x[0] for x in db.conn().execute(select(t.c.name).where(t.c.docstatus == 1, t.c.status == 'Active', t.c.auto_generate_invoices == 1, t.c.landlord.is_(None))).all()]
    for name in leases:
        try:
          with db.transaction():
            lease = get_doc('Lease Agreement', name, ignore_permissions=True)
            have = {d for (d,) in db.conn().execute(select(r.c.due_date).where(r.c.lease == name, r.c.docstatus != 2)).all()}
            for due in cycle_dates(lease):
                if due <= horizon and due not in have and due >= lease.lease_start_date:
                    new_doc('Rent Invoice', lease=name, tenant=lease.tenant, property=lease.property, invoice_date=due, due_date=due, rent_amount=rent_for(lease, due),
                            erp_customer=lease.erp_customer, erp_revenue_account=lease.erp_revenue_account, ownership_evidence=lease.ownership_evidence,
                            tax_review_reason=lease.tax_review_reason).insert(ignore_permissions=True)
                    made += 1
        except Exception:
            log.exception('Rent invoice drafting skipped for lease %s', name)
    return made


def draft_instalment_invoices(today):
    if not registry.exists('Sales Invoice'):
        return 0
    from nexestate.instalments import invoice_instalment, MAPPING
    t = get_table('Installment Schedule'); made = 0
    with db.transaction():
        due_rows = db.conn().execute(select(t.c.name, t.c.sales_agreement).where(t.c.docstatus == 1, t.c.status == 'Pending', t.c.due_date <= today + timedelta(days=LEAD_DAYS))).all()
    for name, ag in due_rows:
        try:
          with db.transaction():
            a = get_doc('Sales Agreement', ag, ignore_permissions=True)
            if a.docstatus == 1 and a.status == 'Active' and all(a.get(k) for k in MAPPING):
                invoice_instalment(name); made += 1
        except Exception:
            log.exception('Instalment drafting skipped for %s', name)
    return made


def daily(today=None):
    """Run every job; one failing job never stops the others."""
    today = today or date.today()
    out = {}
    from nexestate.instalments import refresh_schedule
    for key, fn in (('leases_expired', expire_leases), ('service_charges_refreshed', refresh_service_charges), ('rent_drafts', draft_rent_invoices),
                    ('instalment_drafts', draft_instalment_invoices), ('instalments_refreshed', refresh_schedule)):
        try:
            out[key] = fn(today)
        except Exception:
            log.exception('NexEstate daily job %s failed', key); out[key] = None
    return out
