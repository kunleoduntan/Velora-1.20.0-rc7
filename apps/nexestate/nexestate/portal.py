"""Read-only tenant, landlord and buyer portals. A signed-in portal person only ever sees records linked to their own party record."""
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import func, select, update
from nexestate.txn import tx
from velora import db, throw
from velora.db.tables import get_table
from velora.exceptions import PermissionDenied
from velora.meta.registry import registry

PARTY = {'tenant': ('Tenant', 'NexEstate Tenant Portal'), 'landlord': ('Landlord', 'NexEstate Landlord Portal'), 'buyer': ('Property Buyer', 'NexEstate Buyer Portal')}


def clean(v):
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    return v


def rows(q):
    return [{k: clean(v) for k, v in r.items()} for r in db.conn().execute(q).mappings().all()]


def person(kind, user):
    doctype, role = PARTY[kind]
    if role not in (user.get('roles') or []):
        raise PermissionDenied('This portal is not available to your account')
    t = get_table(doctype)
    r = db.conn().execute(select(t.c.name).where(func.lower(t.c.portal_user) == str(user['email']).lower())).first()
    if not r:
        raise PermissionDenied('Your account is not linked to an estate record')
    return r[0]


def cols(t, *names):
    return [t.c[n] for n in names]


def erp_status(source_doctype, names):
    """Amount still owed on each posted ERP invoice raised from these estate documents."""
    if not names or not registry.exists('Sales Invoice'):
        return {}
    s = get_table('Sales Invoice')
    out = {}
    for src, name, total, settled in db.conn().execute(select(s.c.source_document, s.c.name, s.c.grand_total, s.c.amount_settled).where(
            s.c.source_doctype == source_doctype, s.c.source_document.in_(names), s.c.docstatus == 1)).all():
        out[src] = {'invoice': name, 'outstanding': float(Decimal(str(total or 0)) - Decimal(str(settled or 0)))}
    return out


@tx
def tenant_view(user, args):
    me = person('tenant', user)
    L, R, D = get_table('Lease Agreement'), get_table('Rent Invoice'), get_table('Security Deposit')
    leases = rows(select(*cols(L, 'name', 'property', 'lease_start_date', 'lease_end_date', 'rent_amount', 'status')).where(L.c.tenant == me, L.c.docstatus == 1))
    bills = rows(select(*cols(R, 'name', 'lease', 'due_date', 'total_amount')).where(R.c.tenant == me, R.c.docstatus == 1).order_by(R.c.due_date.desc()).limit(200))
    owed = erp_status('Rent Invoice', [b['name'] for b in bills])
    for b in bills:
        b.update(owed.get(b['name'], {'outstanding': None}))
    deposits = rows(select(*cols(D, 'name', 'lease', 'deposit_amount', 'applied_amount', 'refunded_amount', 'status')).where(D.c.tenant == me, D.c.docstatus == 1)) if registry.exists('Security Deposit') else []
    return {'tenant': me, 'leases': leases, 'rent_invoices': bills, 'security_deposits': deposits}


@tx
def landlord_view(user, args):
    me = person('landlord', user)
    from nexestate.cash_closure import available, collected
    L, C, S = get_table('Lease Agreement'), get_table('Landlord Collection'), get_table('Landlord Settlement')
    return {'landlord': me,
            'leases': rows(select(*cols(L, 'name', 'property', 'tenant', 'lease_start_date', 'lease_end_date', 'rent_amount', 'status')).where(L.c.landlord == me, L.c.docstatus == 1)),
            'collections': rows(select(*cols(C, 'name', 'lease', 'collection_date', 'amount', 'commission_amount', 'landlord_amount')).where(C.c.landlord == me, C.c.docstatus == 1).order_by(C.c.collection_date.desc()).limit(200)),
            'settlements': rows(select(*cols(S, 'name', 'payment_date', 'net_payable', 'status')).where(S.c.landlord == me, S.c.docstatus == 1).order_by(S.c.payment_date.desc()).limit(200)),
            'funds_collected': float(collected(me)), 'funds_available': float(available(me))}


@tx
def buyer_view(user, args):
    me = person('buyer', user)
    A, I, P = get_table('Sales Agreement'), get_table('Installment Schedule'), get_table('Property Allocation')
    sales = rows(select(*cols(A, 'name', 'property', 'agreement_date', 'sale_price', 'status')).where(A.c.buyer == me, A.c.docstatus == 1))
    lines = rows(select(*cols(I, 'name', 'sales_agreement', 'amount_type', 'due_date', 'amount', 'status')).where(I.c.buyer == me, I.c.docstatus == 1).order_by(I.c.due_date))
    owed = erp_status('Installment Schedule', [x['name'] for x in lines])
    for x in lines:
        x.update(owed.get(x['name'], {'outstanding': None}))
    alloc = rows(select(*cols(P, 'name', 'property', 'allocation_date', 'status')).where(P.c.buyer == me, P.c.docstatus == 1))
    return {'buyer': me, 'sales': sales, 'schedule': lines, 'allocations': alloc}


@tx
def invite(kind, name, email, full_name, password):
    """Staff action: create a portal login and link it to a tenant, landlord or buyer record."""
    from velora import portal as core
    from velora.permissions import get_session
    if 'System Manager' not in get_session().roles:
        raise PermissionDenied('Only a System Manager can invite portal users')
    if kind not in PARTY:
        throw('Choose tenant, landlord or buyer')
    doctype, role = PARTY[kind]
    t = get_table(doctype)
    if not db.conn().execute(select(t.c.name).where(t.c.name == name)).first():
        throw(f'{doctype} {name} does not exist')
    if any(db.conn().execute(select(get_table(d).c.name).where(func.lower(get_table(d).c.portal_user) == str(email).lower())).first() for d, _ in PARTY.values()):
        throw('That email is already linked to an estate record')
    user = core.create_portal_user(email, full_name, password, roles=[role], must_change=True)
    db.conn().execute(update(t).where(t.c.name == name).values(portal_user=user['email']))
    return {'email': user['email'], 'linked_to': name, 'role': role}


def install_routes(app, scope, run):
    from fastapi import Body, Request
    from velora import portal as core
    for key, fn in (('nexestate.tenant', tenant_view), ('nexestate.landlord', landlord_view), ('nexestate.buyer', buyer_view)):
        core.register_resource_provider(key, fn)

    @app.post('/api/nexestate/portal/invite')
    def invite_route(request: Request, body: dict = Body(...)):
        return run(request, lambda: invite(body.get('kind'), body.get('name'), body.get('email'), body.get('full_name'), body.get('password')))
