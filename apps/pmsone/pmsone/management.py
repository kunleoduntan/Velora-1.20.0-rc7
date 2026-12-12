"""Read-only management intelligence; never infer missing costs or historical capacity."""
from decimal import Decimal, ROUND_HALF_UP
from collections import defaultdict
from velora import db, get_doc, get_list, registry, throw
from velora.db.tables import get_table
from velora.permissions import row_policy_sql
from velora.exceptions import PermissionDenied, DoesNotExistError
from velora.reporting.model import Column, Row, ReportResult
from pmsone.revenue_assurance import read_fields, require_fields
from pmsone.operations import nights, rows, lock
from pmsone.hospitality import visible_records, Permanent

Z = Decimal(0)


class PMSPropertyCostCentre(Permanent):
    """One dedicated leaf centre per mapping, multiple centres per property.
    Never changes ERP dimensions or ledger records.
    """
    def validate(self):
        lock(self.property)
        if not registry.exists('Cost Centre'):
            throw('Install VeloraERP before mapping financial dimensions.')
        read_fields('Cost Centre', 'is_group', 'disabled')
        centre = get_doc('Cost Centre', self.erp_cost_centre)
        if centre.is_group or centre.disabled:
            throw('Select an active, posting-level ERP cost centre.')
        if not self.effective_from or not (self.department or '').strip() or not (self.evidence or '').strip():
            throw('Provide effective date, department and reviewed allocation evidence.')
        if any(x['name'] != self.name for x in rows(self.doctype, erp_cost_centre=centre.name)):
            throw('ERP cost centre already has a property assignment.')


def centre_mapping(centre, start):
    """Only disclose visible, submitted mapping effective for the full period."""
    if not centre:
        return None
    try:
        read_fields('PMS Property Cost Centre', 'erp_cost_centre', 'property', 'department', 'effective_from')
        refs = get_list('PMS Property Cost Centre', filters={'erp_cost_centre': centre, 'docstatus': 1}, fields=['name'], limit=2)
        if len(refs) != 1:
            return None
        m = get_doc('PMS Property Cost Centre', refs[0]['name'])
        if m.effective_from > start:
            return None
        get_doc('Hospitality Property', m.property)
        return m
    except (PermissionDenied, DoesNotExistError):
        return None



def ratio(n, d):
    return (Decimal(n) / d).quantize(Decimal('.01'), rounding=ROUND_HALF_UP) if d else None


def forecast_comparison(filters):
    """Same-company forward commitments; separate currencies, no misleading grand totals."""
    days = nights(filters['from_date'], filters['to_date'])
    dayset = set(days)
    for dt, fields in [('Hospitality Property', ('property_name','currency')), ('Room', ('property','room_type','room_status')), ('Room Type', ('property','type_name')), ('Reservation', ('property','currency')), ('Hotel Business Date', ('property','business_date'))]:
        read_fields(dt, *fields)
        if dt != 'Hospitality Property' and row_policy_sql(dt,'read',get_table(dt)) is not None:
            raise PermissionDenied('Forecast comparisons require complete operational visibility within accessible properties.')
    require_fields('PMS Room Night','property','room','stay_date','reservation','room_block','nightly_rate')
    cols = [Column('property','Property'),Column('room_type','Room Category'),Column('currency','Currency'),Column('capacity','Indicative Sellable Nights','Int',total='none'),Column('booked','Committed Nights','Int',total='none'),Column('occupancy','Committed Occupancy %','Float',total='none'),Column('net','Committed Net Rates','Currency',total='none'),Column('adr','Booked ADR','Currency',total='none'),Column('revpar','Booked Revenue per Sellable Night','Currency',total='none'),Column('unknown','Missing Rate Nights','Int',total='none'),Column('conflicts','Allocation Exceptions','Int',total='none'),Column('status','Evidence Status')]
    out=[]
    with db.transaction():
        if filters.get('property'):
            props=[get_doc('Hospitality Property',filters['property'])]
        else:
            props=[];offset=0
            while True:
                page=get_list('Hospitality Property',fields=['name'],order_by='name asc',limit=200,offset=offset)
                if not page:break
                props.extend(get_doc('Hospitality Property',r['name']) for r in page);offset+=len(page)
        for prop in props:
            dates=list(visible_records('Hotel Business Date',prop.name))
            if len(dates)!=1 or days[0]<dates[0].business_date:
                out.append(Row(values=dict(property=prop.name,currency=prop.currency,status='Open business date missing or interval includes history'),links={'property':{'doctype':'Hospitality Property','name':prop.name}}));continue
            rooms={r.name:r for r in visible_records('Room',prop.name)}
            types={t.name:t for t in visible_records('Room Type',prop.name)}
            reservations={r.name:r for r in visible_records('Reservation',prop.name)}
            totals=defaultdict(lambda:dict(capacity=0,booked=0,valid_booked=0,net=Z,unknown=0,conflicts=0))
            for r in rooms.values():
                t=totals[r.room_type]
                if r.room_status=='Available':t['capacity']+=len(days)
                if r.room_type not in types:t['conflicts']+=1
            for s in rows('PMS Room Night',property=prop.name):
                if s['stay_date'] not in dayset:continue
                r=rooms.get(s['room'])
                if not r:
                    totals[None]['conflicts']+=1;continue
                t=totals[r.room_type]
                if s['room_block'] and r.room_status=='Available':t['capacity']-=1
                if s['reservation']:
                    t['booked']+=1
                    b=reservations.get(s['reservation'])
                    if not b or b.docstatus!=1 or b.currency!=prop.currency or r.room_status!='Available' or s['room_block']:
                        t['conflicts']+=1;continue
                    t['valid_booked']+=1
                    if s['nightly_rate'] is None or s['nightly_rate']<0:t['unknown']+=1
                    else:t['net']+=s['nightly_rate']
            for category,t in sorted(totals.items(),key=lambda x:str(x[0])):
                valid=t['conflicts']==0 and 0<=t['valid_booked']<=t['capacity']
                rates=valid and not t['unknown']
                out.append(Row(values=dict(property=prop.name,room_type=category,currency=prop.currency,capacity=t['capacity'] if valid else None,booked=t['booked'],occupancy=ratio(t['valid_booked']*100,t['capacity']) if valid else None,net=t['net'] if rates else None,adr=ratio(t['net'],t['valid_booked']) if rates else None,revpar=ratio(t['net'],t['capacity']) if rates else None,unknown=t['unknown'],conflicts=t['conflicts'],status='Indicative forward forecast' if rates else 'Incomplete or conflicting evidence'),links={'property':{'doctype':'Hospitality Property','name':prop.name},**({'room_type':{'doctype':'Room Type','name':category}} if category in types else {})}))
    return ReportResult('PMS Property and Room Category Forecast',cols,out,notes=['To date exclusive. Current room status assumed throughout the future interval; not historical occupancy or recognised revenue. Rates are net booking snapshots, not ledger amounts. Missing rates or allocation conflicts suppress monetary KPIs. No conversion or totals across currencies. Only accessible properties within the current company database.'])


def centre_performance(filters):
    """Posted P&L movements by actual ERP ledger cost centre, not a property mapping."""
    from sqlalchemy import select,func
    days=nights(filters['from_date'],filters['to_date'])
    cols=[Column('centre','ERP Cost Centre'),Column('property','Mapped Property'),Column('department','Mapped Department / Outlet'),Column('mapping_state','Mapping Evidence'),Column('currency','Base Currency'),Column('income','Posted Income Net','Currency',total='none'),Column('expense','Posted Expense Net','Currency',total='none'),Column('movement','Net Posted P&L Movement','Currency',total='none'),Column('entries','P&L Ledger Lines','Int',total='none'),Column('state','Coverage')]
    notes=['To date exclusive; posting date, not stay date. Reads surviving ledger records; where reversal records are present they are included as signed movements. This is not a historical as-of snapshot. Classification uses immutable posting-time account class. Only recorded income/expense entries, including unattributed entries; missing cost allocations and unposted costs cannot be inferred. Net posted movement is not a certification of departmental or property profit. Mapping is a reviewed label for a dedicated cost centre, effective for the full report interval; it does not allocate postings, prove exclusive historical use, or establish complete property profit. Unmapped or inaccessible mappings remain blank. No cross-company consolidation.']
    if not registry.exists('Account Ledger Record'):
        return ReportResult('PMS ERP Cost Centre Performance',cols,[],notes=notes+['VeloraERP unavailable.'])
    from velora_erp.finance.reporting_provider import check_access
    check_access()
    require_fields('Account Ledger Record','root_type_snapshot','base_currency')
    read_fields('Cost Centre','cost_centre_code')
    if row_policy_sql('Cost Centre','read',get_table('Cost Centre')) is not None:
        raise PermissionDenied('Cost centre comparison requires unrestricted ERP cost centre access.')
    ledger=get_table('Account Ledger Record')
    q=select(ledger.c.cost_centre,ledger.c.base_currency,ledger.c.root_type_snapshot,func.sum(ledger.c.base_debit).label('debit'),func.sum(ledger.c.base_credit).label('credit'),func.count().label('entries')).where(ledger.c.posting_date>=days[0],ledger.c.posting_date<=days[-1]).group_by(ledger.c.cost_centre,ledger.c.base_currency,ledger.c.root_type_snapshot)
    with db.transaction() as conn:
        data=conn.execute(q).mappings().all()
    totals=defaultdict(lambda:dict(income=None,expense=None,entries=0,unknown=0))
    for r in data:
        c=r['root_type_snapshot'];key=(r['cost_centre'] or None,r['base_currency'])
        if c not in ('Income','Expense'):
            if c not in ('Asset','Liability','Equity'):totals[key]['unknown']+=r['entries']
            continue
        t=totals[key];metric='income' if c=='Income' else 'expense'
        v=r['credit']-r['debit'] if c=='Income' else r['debit']-r['credit']
        t[metric]=(t[metric] or Z)+v;t['entries']+=r['entries']
    out=[]
    for (centre,currency),t in sorted(totals.items(),key=lambda x:str(x[0])):
        inc,exp=t['income'],t['expense'];complete=inc is not None and exp is not None and not t['unknown'] and bool(centre) and bool(currency)
        mapping=centre_mapping(centre, days[0])
        out.append(Row(values=dict(centre=centre or 'Unassigned',property=mapping.property if mapping else None,department=mapping.department if mapping else None,mapping_state='Submitted mapping' if mapping else 'No eligible visible mapping',currency=currency,income=inc,expense=exp,movement=inc-exp if complete else None,entries=t['entries'],state='Unclassified ledger lines — review' if t['unknown'] else 'Unassigned — allocate in ERP' if not centre else 'Posted income and expense evidence' if complete else 'Income or expense evidence absent'),links={'centre':{'doctype':'Cost Centre','name':centre}} if centre else {}))
    return ReportResult('PMS ERP Cost Centre Performance',cols,out,notes=notes)
