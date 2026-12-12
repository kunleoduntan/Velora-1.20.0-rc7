"""Current company financial reconciliation: read-only, explicit coverage and daily alerts.

Not a historical snapshot or automatic journal generator. Comparisons use independent
operational balances where available, and never treat missing mappings as zero.
"""
from collections import defaultdict
from datetime import date
from decimal import Decimal
import logging
from sqlalchemy import select, func
from velora import db, get_doc, throw
from velora.db.tables import get_table
from velora.meta.registry import registry
from velora.permissions import check_permission, field_access, row_policy_sql
from velora.exceptions import PermissionDenied
from .control_reconciliation import reconcile_control

ZERO = Decimal('0')
LIMIT = 100000
SCOPES = ('Receivables', 'Payables', 'Inventory', 'Fixed Assets', 'Employee Finance', 'Payroll', 'Investments', 'Other Controls')


def D(value):
    return Decimal(str(value or 0))


def table(doctype, fields):
    check_permission(registry.get(doctype), 'read')
    t = get_table(doctype)
    if row_policy_sql(doctype, 'read', t) is not None or any(field_access(doctype, f) == 'hidden' for f in fields):
        raise PermissionDenied(f'Reconciliation requires unrestricted read access to {doctype} and the required fields.')
    return t


def read(doctype, fields, **filters):
    t = table(doctype, list(fields) + list(filters))
    q = select(*(t.c[f] for f in fields)).order_by(t.c.name).limit(LIMIT+1)
    for k,v in filters.items(): q = q.where(t.c[k] == v)
    with db.transaction() as conn: rows = [dict(r) for r in conn.execute(q).mappings()]
    if len(rows)>LIMIT: throw(f'{doctype} exceeds the reconciliation safety limit; no partial totals returned.')
    return rows


def run(scope='All', *, exceptions_only=False, source_details=False):
    # Join the caller's read transaction when available. PostgreSQL snapshot isolation
    # under concurrent posting still requires production qualification.
    with db.transaction():
        return _run(scope, exceptions_only=exceptions_only, source_details=source_details)


def _run(scope, *, exceptions_only, source_details):
    if scope not in ('All', *SCOPES): throw('Invalid reconciliation scope.')
    selected = SCOPES if scope=='All' else (scope,)
    today=date.today()
    settings=read('Finance Settings',['name','base_currency','investment_accrued_income_account','investment_deferred_income_account'])
    currency=settings[0]['base_currency'] if settings else None
    if not currency: throw('Configure Finance Settings base currency before reconciliation.')
    settings=settings[0]
    accounts=read('Account',['name','account_code','account_name','account_type','is_control_account','control_account_type','is_group'])
    masters={a['name']:a for a in accounts if not a['is_group']}
    ledger=table('Account Ledger Record',['account','posting_date','base_debit','base_credit','party_type','party'])
    with db.transaction() as conn:
        gl={r[0]:D(r[1]) for r in conn.execute(select(ledger.c.account,func.sum(ledger.c.base_debit-ledger.c.base_credit)).where(ledger.c.posting_date<=today).group_by(ledger.c.account))}
        future={r[0] for r in conn.execute(select(ledger.c.account).where(ledger.c.posting_date>today).distinct())}
    rows=[]; covered=set(); sources=defaultdict(list); warnings=defaultdict(set); incomplete=set(); basis={}

    def add(kind, account, source, name, amount, note='', force=False, unavailable=False):
        amount=D(amount)
        if not account or account not in masters:
            if amount or force:
                rows.append(dict(scope=kind,account=account,source_balance=amount,gl_balance=None,difference=None,status='Incomplete',basis=source,detail=f'{name}: missing or invalid account mapping'))
            return
        key=(kind,account); covered.add(account)
        if unavailable: incomplete.add(key)
        sources[key].append(dict(source_type=source,source_name=name,balance=amount,currency=currency))
        if note: warnings[key].add(note)

    def seed(kind, account, source, note=''):
        if account in masters:
            covered.add(account); sources.setdefault((kind,account),[])
            basis[(kind,account)]=source
            if note: warnings[(kind,account)].add(note)

    # Account masters are included even where all operational items have settled.
    for a in masters.values():
        kind=a['control_account_type']
        if a['is_control_account'] and kind in selected and kind in ('Receivables','Payables','Inventory','Fixed Assets'):
            seed(kind,a['name'],'Configured control account')

    for kind,party,invoice,sign in [('Receivables','Customer','Sales Invoice',1),('Payables','Supplier','Purchase Invoice',-1)]:
        if kind not in selected: continue
        parties=read(party,['name','control_account'])
        mapping={r['name']:r['control_account'] for r in parties}
        for account in set(mapping.values()): seed(kind,account,'Open invoice balances','Invoice-only comparison: unallocated settlements, advances, FX and other non-invoice postings require review.')
        invoice_totals=defaultdict(Decimal)
        for inv in read(invoice,['name','party','grand_total','base_grand_total','amount_settled','posting_date'],docstatus=1):
            gross=D(inv['grand_total']); settled=D(inv['amount_settled']); account=mapping.get(inv['party'])
            if gross<=0 or settled<0 or settled>gross:
                add(kind,account,invoice,inv['name'],0,'Invalid invoice totals or settlement; review source record.',force=True,unavailable=True); continue
            amt=(D(inv['base_grand_total'])*(gross-settled)/gross).quantize(Decimal('0.01'))*sign
            invoice_totals[(account,inv['party'])]+=amt
            add(kind,account,invoice,inv['name'],amt,'Invoice-only comparison: unallocated settlements, advances, FX and other non-invoice postings require review.')
        # Independent structural test: every tagged GL row must point to a real party mapped to this account.
        with db.transaction() as conn:
            tagged=conn.execute(select(ledger.c.account,ledger.c.party_type,ledger.c.party,func.count(),func.sum(ledger.c.base_debit-ledger.c.base_credit)).where(ledger.c.posting_date<=today).group_by(ledger.c.account,ledger.c.party_type,ledger.c.party)).all()
        party_gl=defaultdict(Decimal)
        for account,ptype,pname,count,amount in tagged:
            if (kind,account) in sources and ptype==party and mapping.get(pname)==account:
                party_gl[(account,pname)]+=D(amount)
            if (kind,account) in sources and (ptype!=party or mapping.get(pname)!=account):
                rows.append(dict(scope=kind,account=account,source_balance=None,gl_balance=None,difference=None,status='Exception',basis='Party linkage',detail=f'{count} ledger row(s) lack a valid {party} mapping to this control account; net {D(amount)}.'))

        for account,pname in sorted(set(invoice_totals)|set(party_gl),key=str):
            if not account or (kind,account) in incomplete: continue
            a=invoice_totals[(account,pname)]; b=party_gl[(account,pname)]
            if abs(a-b)>Decimal('0.01'):
                rows.append(dict(scope=kind,account=account,source_balance=a,gl_balance=b,difference=a-b,status='Review',basis='Party invoice-only difference',source_document=pname,detail='Investigate open invoices, allocations, advances, FX and other party postings.'))

    if 'Inventory' in selected:
        configs=read('Inventory Settings',['name','default_inventory_asset_account'])
        default=configs[0]['default_inventory_asset_account'] if configs else None
        items=read('Inventory Item',['name','stock_asset_account']) # include disabled items with residual stock
        mapping={r['name']:r['stock_asset_account'] or default for r in items}
        for account in set(mapping.values()) | {default}: seed('Inventory',account,'Stock ledger value movements','Current item-account mappings; transit and historical account reassignments require review.')
        t=table('Stock Ledger Record',['item_code','stock_value_difference','posting_date'])
        with db.transaction() as conn:
            values=conn.execute(select(t.c.item_code,func.sum(t.c.stock_value_difference)).where(t.c.posting_date<=today).group_by(t.c.item_code)).all()
        for item,value in values: add('Inventory',mapping.get(item),'Stock Ledger Record',item,value,'Current item-account mappings; transit and historical account reassignments require review.')

    if 'Fixed Assets' in selected:
        fields=['name','status','asset_account','accumulated_depreciation_account','impairment_account','acquisition_cost','revaluation_adjustment','accumulated_depreciation','impairment_loss']
        for a in read('Fixed Asset',fields):
            for account in (a['asset_account'],a['accumulated_depreciation_account'],a['impairment_account']): seed('Fixed Assets',account,'Current financial asset register')
            if a['status'] in ('Disposed','Written Off'): continue
            add('Fixed Assets',a['asset_account'],'Asset Cost',a['name'],D(a['acquisition_cost'])+D(a['revaluation_adjustment']))
            add('Fixed Assets',a['accumulated_depreciation_account'],'Asset Depreciation',a['name'],-D(a['accumulated_depreciation']))
            add('Fixed Assets',a['impairment_account'],'Asset Impairment',a['name'],-D(a['impairment_loss']))

    if 'Employee Finance' in selected:
        for doc,acc,bal in [('Employee Loan','loan_account','outstanding_principal'),('Employee Advance','advance_account','outstanding_amount')]:
            for r in read(doc,['name',acc,bal,'currency'],docstatus=1):
                seed('Employee Finance',r[acc],doc)
                if r['currency']!=currency:
                    add('Employee Finance',r[acc],doc,r['name'],0,'Foreign currency balance not translated: independent base value requires review.',unavailable=True); continue
                add('Employee Finance',r[acc],doc,r['name'],r[bal])

    if 'Payroll' in selected:
        for r in read('Salary Slip',['name','payroll_payable_account','net_pay','paid_amount','outstanding_amount','currency'],docstatus=1):
            account=r['payroll_payable_account']; seed('Payroll',account,'Salary Slip outstanding')
            note='' if D(r['net_pay'])-D(r['paid_amount'])==D(r['outstanding_amount']) else 'Stored salary slip outstanding does not equal net pay less paid amount.'
            if r['currency']!=currency: add('Payroll',account,'Salary Slip',r['name'],0,'Foreign currency payroll requires review.',unavailable=True); continue
            add('Payroll',account,'Salary Slip',r['name'],-D(r['outstanding_amount']),note)

    if 'Investments' in selected:
        for r in read('Investment',['name','investment_account','accrued_income_account','currency','exchange_rate','carrying_amount','income_accrued','income_received'],docstatus=1):
            accrued=r['accrued_income_account'] or settings['investment_accrued_income_account']; deferred=settings['investment_deferred_income_account']
            for a in (r['investment_account'],accrued,deferred): seed('Investments',a,'Investment register')
            rate=D(r['exchange_rate'])
            if r['currency']==currency: rate=Decimal(1)
            if rate<=0:
                for a in (r['investment_account'],accrued,deferred): add('Investments',a,'Investment',r['name'],0,'Missing valid investment exchange rate.',force=True,unavailable=True)
                continue
            note='Uses original investment rate; subsequent FX remeasurement requires review.' if r['currency']!=currency else ''
            net=D(r['income_accrued'])-D(r['income_received'])
            add('Investments',r['investment_account'],'Investment Carrying Value',r['name'],D(r['carrying_amount'])*rate,note)
            add('Investments',accrued,'Investment Accrued Income',r['name'],max(ZERO,net)*rate,note)
            add('Investments',deferred,'Investment Deferred Income',r['name'],min(ZERO,net)*rate,note)

    # An account shared by multiple independent bases is not certified by any one comparison.
    overlaps=defaultdict(set)
    for k,a in sources: overlaps[a].add(k)
    for (kind,account),detail in sorted(sources.items()):
        notes=set(warnings[(kind,account)])
        if account in future: notes.add('Future-dated GL postings exist; current operational balances may include them.')
        if len(overlaps[account])>1: notes.add('Shared account across reconciliation domains; compare combined sources before sign-off.')
        if not detail: notes.add('No mapped source balance found; confirm scope and account mapping.')
        result=reconcile_control(control_type=kind if kind in ('Receivables','Payables','Inventory','Fixed Assets') else {'Employee Finance':'Employee Loans','Payroll':'Payroll Liabilities','Investments':'Investments'}[kind],control_account=account,gl_balance=gl.get(account,ZERO),source_balances=detail,tolerance='0.01',as_of_date=str(today),currency=currency)
        unavailable=(kind,account) in incomplete
        status='Incomplete' if unavailable else 'Exception' if result['exception_required'] else 'Review' if notes else 'Reconciled'
        rows.append(dict(scope=kind,account=account,source_balance=None if unavailable else result['source_balance'],gl_balance=result['gl_balance'],difference=None if unavailable else result['difference'],status=status,basis=basis.get((kind,account),'Operational balances'),detail='; '.join(sorted(notes))))
        if source_details and (not exceptions_only or status!='Reconciled'):
            for item in detail:
                rows.append(dict(scope=kind,account=account,source_balance=None if unavailable else item['balance'],gl_balance=None,difference=None,status='Source Detail',basis=item['source_type'],source_document=item['source_name'],detail='Source contribution to the account summary; not a separate GL comparison.'))
    if 'Other Controls' in selected:
        for account,a in masters.items():
            if (a['is_control_account'] or a['account_type']=='INTERBANK_CLEARING') and account not in covered:
                rows.append(dict(scope='Other Controls',account=account,source_balance=None,gl_balance=gl.get(account,ZERO),difference=None,status='Not covered',basis=a['control_account_type'] or a['account_type'],detail='Use dedicated bank, tax, statutory or other reconciliation; no independent adapter certified here.'))
    for r in rows:
        r['currency']=currency
    if source_details and len(rows)>LIMIT:
        throw('Source details exceed the reconciliation safety limit; run a narrower control area.')
    return [r for r in rows if not exceptions_only or r['status']!='Reconciled']


def run_daily():
    """Opt-in daily scan; native custom notification rules determine recipients."""
    from velora import get_list
    settings=get_list('Finance Settings',fields=['name','auto_control_reconciliation'],limit=1,ignore_permissions=True)
    if not settings or not settings[0]['auto_control_reconciliation']: return {'skipped':True}
    from .reconciliation_history import capture_daily
    snapshot=capture_daily(settings[0]['name'])
    if snapshot is None: return {'skipped':True}
    rows=[r for r in snapshot.observations if r['status']!='Reconciled']
    valid_accounts={a['name'] for a in read('Account',['name'])}
    accounts={r['account'] for r in rows if r['account'] in valid_accounts and r['status'] in ('Exception','Incomplete')}
    sent=0
    try:
        from velora_notify.engine import trigger
    except ImportError:
        trigger=None
    if trigger:
        if any(r.get('basis')=='Posting integrity audit' and r['status']=='Exception' for r in rows):
            sent+=trigger('finance_posting_integrity_exception',snapshot,key=date.today().isoformat())
        for account in sorted(accounts):
            sent+=trigger('finance_control_reconciliation_exception',get_doc('Account',account,ignore_permissions=True),key=date.today().isoformat())
    logging.getLogger(__name__).info('Control reconciliation: %s review/exception rows; %s account alerts sent',len(rows),sent)
    return {'review_rows':len(rows),'exception_accounts':len(accounts),'notifications':sent,'snapshot':snapshot.name}
