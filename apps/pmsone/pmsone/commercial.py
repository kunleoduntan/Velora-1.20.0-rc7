"""Corporate rate entitlement is separate from ERP payer authorization; read-only guest intelligence."""
from collections import defaultdict
from velora import Document, db, get_doc, registry, throw
from velora.exceptions import PermissionDenied, DoesNotExistError
from velora.reporting.model import Column, Row, ReportResult
from pmsone.operations import lock, rows, nights, money, quote, daily_rate
from pmsone.hospitality import visible_records
from pmsone.revenue_assurance import read_fields, require_fields


def validate_corporate_customer(name):
    if not registry.exists('Customer'):
        throw('Corporate rates require VeloraERP Customer master.')
    customer = get_doc('Customer', name)
    if customer.customer_type != 'Company' or customer.disabled:
        throw('Select an active corporate ERP Customer.')


class PMSCorporateRateAgreement(Document):
    def validate(self):
        lock(self.property)
        plan = get_doc('Rate Plan', self.rate_plan)
        if plan.property != self.property or not plan.corporate_customer:
            throw('Select a corporate-restricted rate plan for this property.')
        validate_corporate_customer(plan.corporate_customer)
        get_doc('Guest Profile', self.guest)
        if not (self.contract_reference or '').strip() or not (self.authorization_evidence or '').strip():
            throw('Record the contract reference and guest eligibility evidence.')
        nights(self.valid_from, self.valid_to)
        money(self.nightly_rate)
        for a in rows(self.doctype, rate_plan=plan.name, guest=self.guest, docstatus=1):
            if a['name'] != self.name and a['valid_from'] < self.valid_to and self.valid_from < a['valid_to']:
                throw('Overlapping submitted corporate rate agreements are not allowed.')

    def before_cancel(self):
        # Revocation affects future confirmations/extensions only; prior submitted snapshots remain intact.
        lock(self.property)


def agreed_price(plan, guest, start, end):
    """Validate ordinary restrictions first; apply only an eligible submitted fixed net contract rate."""
    require_fields('Rate Plan', 'corporate_customer')
    public = quote(plan, start, end)
    if not plan.corporate_customer:
        return public, None
    # Narrow internal status check: no customer fields returned or exposed to front desk.
    if not registry.exists('Customer'):
        throw('Corporate rate unavailable.')
    customers = rows('Customer', name=plan.corporate_customer)
    if len(customers) != 1 or customers[0]['disabled'] or customers[0]['customer_type'] != 'Company':
        throw('Corporate rate unavailable.')
    read_fields('PMS Corporate Rate Agreement', 'property','rate_plan','guest','valid_from','valid_to','nightly_rate')
    found = [a for a in rows('PMS Corporate Rate Agreement', rate_plan=plan.name, guest=guest, docstatus=1)
             if a['property']==plan.property and a['valid_from']<=start and end<=a['valid_to']]
    if len(found) != 1:
        throw('A submitted corporate rate agreement covering the entire stay is required.')
    agreement = get_doc('PMS Corporate Rate Agreement', found[0]['name'])
    return money(agreement.nightly_rate) * len(nights(start, end)), agreement.name


def snapshot_rate(plan, day, agreement_name):
    if agreement_name:
        a = get_doc('PMS Corporate Rate Agreement', agreement_name)
        if a.docstatus != 1 or a.rate_plan != plan.name or a.property != plan.property or not a.valid_from <= day < a.valid_to:
            throw('Corporate rate agreement is not effective for this night.')
        return money(a.nightly_rate)
    if plan.corporate_customer:
        throw('Corporate rate agreement required.')
    return daily_rate(plan, day)


def repeat_guest_history(filters):
    """Count distinct reservations with real submitted check-in events, within visible property and interval."""
    read_fields('Hospitality Property','property_name')
    prop = get_doc('Hospitality Property', filters['property'])
    dates = set(nights(filters['from_date'],filters['to_date']))
    for dt,fields in [('Reservation',('property','guest')),('Check In',('property','reservation','action_date')),('Guest Profile',('guest_name',))]:
        read_fields(dt,*fields)
    cols=[Column('guest','Guest Profile'),Column('guest_name','Guest Name'),Column('visits','Distinct Checked-in Reservations','Int',total='none'),Column('first','First Observed Check-in','Date'),Column('last','Last Observed Check-in','Date'),Column('recognition','Recognition')]
    out=[]
    with db.transaction():
        reservations={b.name:b for b in visible_records('Reservation',prop.name) if b.docstatus==1}
        visits=defaultdict(dict)
        for ci in visible_records('Check In',prop.name):
            b=reservations.get(ci.reservation)
            if not b or ci.docstatus!=1 or ci.action_date not in dates:continue
            old=visits[b.guest].get(b.name)
            visits[b.guest][b.name]=min(old,ci.action_date) if old else ci.action_date
        for guest,observations in sorted(visits.items()):
            try:g=get_doc('Guest Profile',guest)
            except (PermissionDenied,DoesNotExistError):continue
            ds=list(observations.values())
            out.append(Row(values=dict(guest=g.name,guest_name=g.guest_name,visits=len(ds),first=min(ds),last=max(ds),recognition='Repeat guest in interval' if len(ds)>1 else 'One observed reservation'),links={'guest':{'doctype':'Guest Profile','name':g.name}}))
    return ReportResult('PMS Repeat Guest History',cols,out,notes=['To date exclusive. Counts distinct visible submitted reservations with submitted check-in events in the selected property and interval, not nights, rooms, bookings without arrivals, complete lifetime visits or loyalty points. Group reservations with multiple rooms count once per reservation. Only accessible records and guest profiles included.'])
