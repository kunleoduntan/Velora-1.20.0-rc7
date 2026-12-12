"""Guest opt-in recognition and event quotations, with no financial posting."""
from datetime import date
from velora import Document, db, get_doc, throw
from velora.exceptions import PermissionDenied, DoesNotExistError
from velora.reporting.model import Column, Row, ReportResult
from pmsone.operations import lock, rows, nights, immutable
from pmsone.hospitality import Permanent, visible_records, amount2
from pmsone.revenue_assurance import read_fields


def text_required(value):
    if not (value or '').strip():
        throw('Enter supporting evidence or a meaningful description.')


class PMSLoyaltyProgramme(Permanent):
    def validate(self):
        lock(self.property)
        nights(self.valid_from, self.valid_to)
        text_required(self.programme_name)
        if not 0 < self.silver_visits < self.gold_visits < self.platinum_visits:
            throw('Recognition thresholds must be positive and strictly increasing.')
        for p in rows(self.doctype, property=self.property, docstatus=1):
            if p['name'] != self.name and p['valid_from'] < self.valid_to and self.valid_from < p['valid_to']:
                throw('Overlapping submitted recognition programmes are not allowed.')


class PMSLoyaltyMembership(Document):
    def validate(self):
        lock(self.property)
        p = get_doc('PMS Loyalty Programme', self.programme)
        get_doc('Guest Profile', self.guest)
        if p.docstatus != 1 or p.property != self.property or not p.valid_from <= self.enrolment_date < p.valid_to or self.enrolment_date > date.today():
            throw('Select a submitted programme and an eligible enrolment date for this property.')
        text_required(self.consent_reference)
        if any(x['name'] != self.name for x in rows(self.doctype, programme=p.name, guest=self.guest, docstatus=1)):
            throw('Guest already enrolled in this programme.')
    def before_cancel(self):
        lock(self.property)
        # Cancellation withdraws active recognition; no monetary rewards or balances exist.


PREFERENCES = {
    'Room Location': {'Quiet Room','Near Lift','High Floor','Low Floor'},
    'Bed Configuration': {'Twin Beds','Double Bed'},
    'Pillow Type': {'Firm Pillow','Soft Pillow'},
    'Housekeeping Time': {'Morning','Afternoon'},
    'Communication Channel': {'Email','Phone','In Person'},
}


class PMSGuestPreference(Document):
    def validate(self):
        lock(self.property)
        immutable(self,'property','guest','preference_category')
        get_doc('Guest Profile', self.guest)
        if self.preference_value not in PREFERENCES.get(self.preference_category, set()):
            throw('Select a preference belonging to the chosen category.')
        text_required(self.consent_reference)
        old = getattr(self, '_old', None) or {}
        if old.get('withdrawn') and not self.withdrawn:
            throw('Withdrawn preferences cannot be reactivated; record fresh consent in a new document.')
        if not self.withdrawn and any(x['name'] != self.name and not x['withdrawn'] for x in rows(self.doctype, property=self.property,guest=self.guest,preference_category=self.preference_category)):
            throw('An active preference already exists for this category.')
    def before_delete(self):
        throw('Withdraw consent instead of deleting preference history.')


class PMSEventPackage(Permanent):
    def validate(self):
        lock(self.property)
        v = get_doc('Event Venue', self.venue)
        nights(self.valid_from,self.valid_to)
        text_required(self.package_name);text_required(self.inclusions)
        if v.property != self.property or not 0 < self.min_attendees <= self.max_attendees <= v.capacity:
            throw('Event package venue or attendee range is invalid.')
        amount2(self.flat_fee);amount2(self.per_attendee)


def snapshot_event_quote(b):
    if not b.event_package:
        for f in ('package_flat_fee','package_per_attendee','package_quote','package_currency','package_inclusions'):
            b.set(f,None)
        return
    p=get_doc('PMS Event Package',b.event_package)
    prop=get_doc('Hospitality Property',b.property)
    if p.docstatus!=1 or p.property!=b.property or p.venue!=b.venue or not p.valid_from<=b.event_date<p.valid_to or not p.min_attendees<=b.attendees<=p.max_attendees:
        throw('Select a submitted event package effective for the venue, date and attendee count.')
    b.package_flat_fee=amount2(p.flat_fee);b.package_per_attendee=amount2(p.per_attendee)
    b.package_quote=b.package_flat_fee+b.package_per_attendee*b.attendees
    b.package_currency=prop.currency;b.package_inclusions=p.inclusions


def loyalty_recognition(filters):
    prop=get_doc('Hospitality Property',filters['property']);asof=filters['as_of']
    if not asof or asof>date.today():throw('Recognition as-of date cannot be in the future.')
    for dt,fields in [('PMS Loyalty Programme',('property','programme_name','valid_from','valid_to','silver_visits','gold_visits','platinum_visits')),('PMS Loyalty Membership',('property','programme','guest','enrolment_date')),('Reservation',('property','guest')),('Check In',('property','reservation','action_date')),('Guest Profile',('guest_name',))]:read_fields(dt,*fields)
    cols=[Column('membership','Membership'),Column('guest','Guest'),Column('guest_name','Guest Name'),Column('programme','Programme'),Column('visits','Observed Eligible Visits','Int',total='none'),Column('tier','Recognition Tier')];out=[]
    with db.transaction():
        ps={p.name:p for p in visible_records('PMS Loyalty Programme',prop.name) if p.docstatus==1 and p.valid_from<=asof<p.valid_to}
        bs={b.name:b for b in visible_records('Reservation',prop.name) if b.docstatus==1}
        visits={}
        for ci in visible_records('Check In',prop.name):
            if ci.docstatus==1 and ci.reservation in bs and ci.action_date<=asof:
                visits[ci.reservation]=min(ci.action_date,visits.get(ci.reservation,ci.action_date))
        for m in visible_records('PMS Loyalty Membership',prop.name):
            p=ps.get(m.programme)
            if m.docstatus!=1 or not p or m.enrolment_date>asof:continue
            try:g=get_doc('Guest Profile',m.guest)
            except (PermissionDenied,DoesNotExistError):continue
            n=sum(1 for ref,day in visits.items() if bs[ref].guest==m.guest and m.enrolment_date<=day<=asof)
            tier='Platinum' if n>=p.platinum_visits else 'Gold' if n>=p.gold_visits else 'Silver' if n>=p.silver_visits else 'Member'
            out.append(Row(values=dict(membership=m.name,guest=g.name,guest_name=g.guest_name,programme=p.name,visits=n,tier=tier),links={'membership':{'doctype':'PMS Loyalty Membership','name':m.name},'guest':{'doctype':'Guest Profile','name':g.name}}))
    return ReportResult('PMS Loyalty Recognition',cols,out,notes=['Current active membership and programme status; not historical as-of membership status. Counts distinct accessible submitted reservations with check-in since enrolment through selected date, not completed or paid stays. Recognition only: no points, discounts, monetary balances or liabilities. Restricted source visibility may undercount visits.'])


def event_commercial_register(filters):
    prop=get_doc('Hospitality Property',filters['property']);days=set(nights(filters['from_date'],filters['to_date']))
    read_fields('Event Booking','property','event_name','event_date','attendees','event_package','package_quote','package_currency')
    cols=[Column('booking','Event Booking'),Column('event_name','Event'),Column('event_date','Date','Date'),Column('attendees','Attendees','Int',total='none'),Column('package','Package'),Column('currency','Currency'),Column('quote','Confirmed Net Quote','Currency',total='none'),Column('status','Commercial Status')];out=[]
    for b in visible_records('Event Booking',prop.name):
        if b.event_date not in days or b.docstatus!=1:continue
        valid=bool(b.event_package and b.package_quote is not None and b.package_currency==prop.currency)
        out.append(Row(values=dict(booking=b.name,event_name=b.event_name,event_date=b.event_date,attendees=b.attendees,package=b.event_package,currency=b.package_currency if valid else None,quote=b.package_quote if valid else None,status='Confirmed quotation only' if valid else 'Unpriced or missing quote evidence'),links={'booking':{'doctype':'Event Booking','name':b.name}}))
    return ReportResult('PMS Event Commercial Register',cols,out,notes=['Submitted bookings within date interval, end exclusive. Quotation only: not delivered services, recognised revenue, tax or receivables. Missing price evidence remains blank. No totals across currencies.'])
