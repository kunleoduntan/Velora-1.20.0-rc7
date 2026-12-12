from datetime import date, timedelta
from decimal import Decimal
import pytest
import velora
from velora import new_doc, get_doc, get_list, session_as
from velora.exceptions import ValidationError
from test_cash_closure import world, approve, bal, lease, APPROVER, START, END, AFTER  # noqa: F401  (shared fixture)


def erp(w):
    if w['mode'] != 'erp':
        pytest.skip()


def own_lease(w, prop=0, **kw):
    a = dict(property=w['props'][prop].name, tenant=w['tenant'].name, lease_start_date=START, lease_end_date=END, rent_amount=1000, billing_cycle='Annual',
             erp_customer=w['cust'].name, erp_revenue_account=w['rev'].name, ownership_evidence='ev', tax_review_reason='qa')
    a.update(kw)
    return new_doc('Lease Agreement', **a).insert()


def test_escalation(world):
    w = world; erp(w)
    rule = new_doc('Rent Escalation Rule', rule_name='10pct', escalation_type='Percentage', escalation_percent=10, frequency='Annual').insert()
    with pytest.raises(ValidationError):
        new_doc('Rent Escalation Rule', rule_name='bad', escalation_type='Percentage', escalation_percent=0, frequency='Annual').insert()
    l = own_lease(w, billing_cycle='Monthly', lease_end_date=date(2028, 12, 31), escalation_rule=rule.name).submit()
    from nexestate.escalation import rent_for
    assert rent_for(l, date(2026, 12, 1)) == 1000 and rent_for(l, date(2027, 1, 1)) == Decimal('1100.00') and rent_for(l, date(2028, 1, 1)) == Decimal('1210.00')
    args = dict(lease=l.name, tenant=w['tenant'].name, property=w['props'][0].name, invoice_date=date(2027, 1, 1), due_date=date(2027, 1, 1), erp_customer=w['cust'].name,
                erp_revenue_account=w['rev'].name, ownership_evidence='ev', tax_review_reason='qa')
    with pytest.raises(ValidationError, match='rent due on this date is 1100'):
        new_doc('Rent Invoice', rent_amount=1000, **args).insert()
    b = new_doc('Rent Invoice', rent_amount=1100, **args).insert().submit()
    assert b.total_amount == 1100


def test_consumption_allocation(world):
    w = world; erp(w)
    ut = new_doc('Utility Type', utility_type_name='Water').insert()
    cat = new_doc('Service Charge Category', category_name='Water').insert()
    tariff = new_doc('Utility Tariff', tariff_name='T1', utility_type=ut.name, unit_rate=1).insert() if False else None
    from sqlalchemy import insert
    from velora import db
    from velora.db.tables import get_table
    m = get_table('Utility Meter'); r = get_table('NexEstate Meter Reading')
    with db.transaction():
      for i, (p, use) in enumerate(((w['props'][0], 100), (w['props'][1], 300))):
        db.conn().execute(insert(m).values(name=f'M{i}', property=p.name, utility_type=ut.name))
        db.conn().execute(insert(r).values(name=f'R{i}', meter=f'M{i}', reading_date=date(2026, 6, 1), consumption=use, docstatus=1))
    with pytest.raises(ValidationError, match='utility type'):
        new_doc('Service Charge Budget', estate=w['estate'].name, budget_year='2026', allocation_method='Consumption-based', items=[dict(category=cat.name, budgeted_amount=4000)]).insert()
    b = new_doc('Service Charge Budget', estate=w['estate'].name, budget_year='2026', allocation_method='Consumption-based', consumption_utility_type=ut.name,
                items=[dict(category=cat.name, budgeted_amount=4000)]).insert().submit()
    from nexestate.service_charge import allocated_share
    assert allocated_share(b, w['props'][0].name) == 1000 and allocated_share(b, w['props'][1].name) == 3000


def sale_world(w, plan_args):
    plan = new_doc('Estate Payment Plan', plan_name='P', **plan_args).insert()
    buyer = new_doc('Property Buyer', buyer_name='B').insert()
    return plan, buyer


def test_instalments_and_handover(world):
    w = world
    if w['mode'] == 'standalone':
        plan, buyer = sale_world(w, dict(plan_type='Installment', down_payment_percent=20, number_of_installments=3, installment_frequency='Monthly'))
        a = new_doc('Sales Agreement', property=w['props'][0].name, buyer=buyer.name, agreement_date=START, sale_price=1000, payment_plan=plan.name).insert().submit()
        from nexestate.instalments import schedule_rows
        assert [str(r['amount']) for r in schedule_rows(a.name)] == ['200.0', '266.66', '266.66', '266.68'] or sum(Decimal(str(r['amount'])) for r in schedule_rows(a.name)) == 1000
        with pytest.raises(ValidationError, match='requires VeloraERP'):
            from nexestate.instalments import invoice_instalment
            invoice_instalment(schedule_rows(a.name)[0]['name'])
        with pytest.raises(ValidationError, match='payment evidence'):
            new_doc('Property Allocation', sales_agreement=a.name, buyer=buyer.name, property=w['props'][0].name, allocation_date=START, status='Allocated').insert().submit()
        return
    plan, buyer = sale_world(w, dict(plan_type='Installment', down_payment_percent=20, number_of_installments=3, installment_frequency='Monthly'))
    with pytest.raises(ValidationError):
        new_doc('Estate Payment Plan', plan_name='bad', plan_type='Installment', down_payment_percent=100, number_of_installments=3, installment_frequency='Monthly').insert()
    a = new_doc('Sales Agreement', property=w['props'][0].name, buyer=buyer.name, agreement_date=START, sale_price=1000, payment_plan=plan.name,
                erp_customer=w['cust'].name, erp_revenue_account=w['rev'].name, transfer_evidence='t', tax_review_reason='q', cost_accounting_evidence='c').insert().submit()
    from nexestate.instalments import schedule_rows, invoice_instalment, refresh_schedule
    rows = schedule_rows(a.name)
    assert [Decimal(str(r['amount'])) for r in rows] == [200, Decimal('266.66'), Decimal('266.66'), Decimal('266.68')]
    with pytest.raises(ValidationError, match='not fully paid'):
        new_doc('Property Allocation', sales_agreement=a.name, buyer=buyer.name, property=w['props'][0].name, allocation_date=START, status='Allocated').insert().submit()
    names = [invoice_instalment(r['name']) for r in rows]
    with pytest.raises(ValidationError, match='already been invoiced'):
        invoice_instalment(rows[0]['name'])
    inv = get_doc('Sales Invoice', names[0]); inv.lines[0].rate = 5
    with pytest.raises(ValidationError):
        inv.save()
    with pytest.raises(ValidationError, match='Cancel those first'):
        a.cancel()
    with pytest.raises(ValidationError, match='has an ERP invoice'):
        get_doc('Installment Schedule', rows[0]['name']).cancel()
    # settle every invoice from a customer receipt
    with session_as(APPROVER):
        for n in names:
            get_doc('Sales Invoice', n).submit()
    for r, n in zip(rows, names):
        inv = get_doc('Sales Invoice', n)
        rc = new_doc('Receipt', receipt_date=r['due_date'], posting_date=r['due_date'], purpose='Customer Receipt', currency='NGN', exchange_rate=1, payment_method='Bank Transfer', bank_account=w['ba'].name,
                     lines=[dict(account=w['ar'].name, entry_side='Credit', amount=inv.grand_total, party_type='Customer', party=w['cust'].name, invoice_reference=inv.name, allocation_amount=inv.grand_total)]).insert()
        approve(rc)
    refresh_schedule(START)
    assert {r['status'] for r in schedule_rows(a.name)} == {'Paid'}
    al = new_doc('Property Allocation', sales_agreement=a.name, buyer=buyer.name, property=w['props'][0].name, allocation_date=START, status='Allocated').insert().submit()
    p = get_doc('Property', w['props'][0].name)
    assert p.status == 'Allocated' and p.current_owner == buyer.name and get_doc('Sales Agreement', a.name).status == 'Completed'
    with pytest.raises(ValidationError, match='already allocated|active submitted'):
        new_doc('Property Allocation', sales_agreement=a.name, buyer=buyer.name, property=w['props'][0].name, allocation_date=START, status='Allocated').insert().submit()
    al.cancel()
    assert get_doc('Property', w['props'][0].name).status == 'Sold'


def test_automation(world):
    w = world; erp(w)
    from nexestate import automation
    l = own_lease(w, billing_cycle='Monthly', lease_end_date=date(2026, 12, 31), auto_generate_invoices=1).submit()
    out = automation.daily(date(2026, 3, 28))
    assert out['rent_drafts'] == 4 and out['leases_expired'] == 0       # Jan, Feb, Mar and Apr (within 7 days)
    assert automation.daily(date(2026, 3, 28))['rent_drafts'] == 0         # idempotent
    drafts = get_list('Rent Invoice', filters={'lease': l.name}, fields=['name', 'docstatus'])
    assert len(drafts) == 4 and {d['docstatus'] for d in drafts} == {0}
    assert automation.daily(date(2027, 2, 1))['leases_expired'] == 1
    assert get_doc('Lease Agreement', l.name).status == 'Expired'


def test_portals(world):
    w = world; erp(w)
    from nexestate import portal
    from velora import portal as core
    from velora.permissions import Session
    l = lease(w)
    out = portal.invite('landlord', w['landlord'].name, 'll@example.test', 'LL', 'Str0ng-Passw0rd!x')
    user = dict(email='ll@example.test', roles=['NexEstate Landlord Portal'])
    view = portal.landlord_view(user, {})
    assert view['landlord'] == w['landlord'].name and len(view['leases']) == 1
    with pytest.raises(Exception):
        portal.tenant_view(user, {})                                   # wrong portal role
    with pytest.raises(Exception):
        portal.landlord_view(dict(email='other@example.test', roles=['NexEstate Landlord Portal']), {})   # not linked
    with pytest.raises(ValidationError, match='already linked'):
        portal.invite('tenant', w['tenant'].name, 'LL@example.test', 'X', 'Str0ng-Passw0rd!x')


def test_lease_renewal(world):
    w = world; erp(w)
    l = own_lease(w, billing_cycle='Monthly').submit()
    with pytest.raises(ValidationError, match='after the current lease end'):
        new_doc('Lease Renewal', lease=l.name, renewal_date=START, new_end_date=END, new_rent_amount=1100).insert()
    r = new_doc('Lease Renewal', lease=l.name, renewal_date=date(2026, 11, 1), new_end_date=date(2027, 12, 31), new_rent_amount=1100).insert().submit()
    assert r.escalation_applied_percent == 10
    assert get_doc('Lease Agreement', l.name).status == 'Renewed'
    nl = get_doc('Lease Agreement', get_doc('Lease Renewal', r.name).new_lease)
    assert nl.docstatus == 0 and nl.lease_start_date == date(2027, 1, 1) and nl.rent_amount == 1100
    nl.submit()
    with pytest.raises(ValidationError):
        r.cancel()
