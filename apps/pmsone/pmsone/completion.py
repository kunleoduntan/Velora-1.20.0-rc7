"""Controlled operational evidence; no independent stock, cash or GL postings."""
from datetime import date
from decimal import Decimal
import re
from velora import Document,db,get_doc,registry,throw
from velora.exceptions import PermissionDenied,DoesNotExistError
from velora.reporting.model import Column,Row,ReportResult
from pmsone.operations import lock,rows,nights
from pmsone.hospitality import Permanent,confirmed,enforce_business_date,amount2,visible_records,business_date
from pmsone.enterprise import checked_cash_receipt


def one_record(dt,name,prop):
    doc=get_doc(dt,name)
    if doc.property!=prop or doc.docstatus!=1:throw('Select a submitted record from this property.')
    return doc

def text_required(value):
    if not value or not value.strip():throw('Nonempty source evidence is required.')

def sha(value):
    if not re.fullmatch('[0-9a-f]{64}',value or ''):throw('Enter a lowercase SHA-256 digest of the retained original evidence.')

class PMSCashSessionReview(Permanent):
    """Aggregate a declared set of receipt checks; not proof of complete till activity."""
    def validate(self):
        lock(self.property);enforce_business_date(self.property,self.business_date)
        for s in (self.cashier_reference,self.till_reference,self.review_evidence):text_required(s)
        for o in rows('PMS Till Opening',property=self.property,business_date=self.business_date,docstatus=1):
            if o['till_reference'].strip().casefold()==self.till_reference.strip().casefold() and rows('PMS Till Closing',opening=o['name'],docstatus=1):throw('Till is already closed.')
        if not 1<=len(self.checks)<=500:throw('Select 1–500 receipt checks.')
        seen=set();expected=Decimal(0);individual=Decimal(0)
        for line in self.checks:
            c=one_record('PMS Cash Receipt Check',line.receipt_check,self.property)
            if c.name in seen or c.count_date!=self.business_date:throw('Use distinct same-date receipt checks.')
            seen.add(c.name)
            receipt=checked_cash_receipt(c)
            if receipt.payment_method!='Cash' or receipt.receipt_date!=c.count_date or receipt.total_amount!=c.receipt_amount:throw('Original receipt no longer reconciles.')
            expected+=amount2(c.receipt_amount);individual+=amount2(c.counted_cash)
        for other in rows(self.doctype,property=self.property,docstatus=1):
            if other['name']==self.name:continue
            old=get_doc(self.doctype,other['name'])
            if any(x.receipt_check in seen for x in old.checks):throw('Receipt check already belongs to a submitted review.')
        self.erp_receipt_total=expected;self.individual_count_total=individual
        self.variance=amount2(self.counted_total)-expected
        self.flags.trusted_fields={'erp_receipt_total','individual_count_total','variance'}

class PMSDiningBooking(Document):
    def validate(self):
        lock(self.property);b=confirmed(self.property,self.reservation);t=get_doc('Restaurant Table',self.restaurant_table)
        if t.property!=self.property or not t.active or not 1<=self.guest_count<=t.capacity:throw('Table capacity or property mismatch.')
        current=business_date(self.property)
        if not self.booking_date or self.booking_date<(current['business_date'] if current else date.today()):throw('Cannot book a closed date.')
        if not any(s['stay_date']==self.booking_date for s in rows('PMS Room Night',reservation=b.name)):throw('Dining booking must be within the allocated stay.')
        if self.start_minute is None or self.end_minute is None or not 0<=self.start_minute<self.end_minute<=1440:throw('Invalid booking time.')
        for x in rows(self.doctype,restaurant_table=t.name,booking_date=self.booking_date,docstatus=1):
            if x['name']!=self.name and self.start_minute<x['end_minute'] and x['start_minute']<self.end_minute:throw('Table already booked for this interval.')

    def before_cancel(self):
        lock(self.property)
        current=business_date(self.property)
        if self.booking_date<(current["business_date"] if current else date.today()):throw("Closed dining booking history cannot be cancelled.")

class PMSLinenDispatch(Permanent):
    def validate(self):
        lock(self.property);enforce_business_date(self.property,self.dispatch_date)
        if not 1<=self.quantity<=1000000:throw('Enter a positive linen quantity.')
        for v in (self.linen_description,self.custodian,self.dispatch_evidence):text_required(v)

class PMSLinenReturn(Permanent):
    def validate(self):
        lock(self.property);enforce_business_date(self.property,self.return_date)
        d=one_record('PMS Linen Dispatch',self.dispatch,self.property)
        previous=sum(x['quantity'] for x in rows(self.doctype,dispatch=d.name,docstatus=1) if x['name']!=self.name)
        if self.return_date<d.dispatch_date or not 1<=self.quantity<=d.quantity-previous:throw('Return exceeds outstanding dispatched quantity or predates dispatch.')
        text_required(self.return_evidence)

class PMSAppointmentFulfilment(Permanent):
    def validate(self):
        lock(self.property);confirmed(self.property,self.reservation);enforce_business_date(self.property,self.completion_date)
        a=one_record('PMS Service Appointment',self.appointment,self.property);s=one_record('PMS Service Order',self.service_order,self.property)
        if a.reservation!=self.reservation or s.reservation!=self.reservation or a.service_rate!=s.service_rate or a.appointment_date!=self.completion_date or s.service_date!=self.completion_date or s.quantity!=1:throw('Service order must match this appointment, guest, rate and date, for one service.')
        for field in ('appointment','service_order'):
            if any(x['name']!=self.name for x in rows(self.doctype,**{field:self.get(field)})):throw('Appointment or service order already has fulfilment evidence.')
        text_required(self.completion_evidence)

class PMSGuestFeedback(Permanent):
    def validate(self):
        lock(self.property);confirmed(self.property,self.reservation);enforce_business_date(self.property,self.feedback_date)
        if not 1<=self.rating<=5:throw('Rating must be 1–5.')
        text_required(self.feedback)

class PMSSecurityIncident(Permanent):
    def validate(self):
        lock(self.property);enforce_business_date(self.property,self.incident_date)
        for v in (self.incident_reference,self.summary,self.immediate_action):text_required(v)
        if any(x['name']!=self.name and x['incident_reference'].strip().casefold()==self.incident_reference.strip().casefold() for x in rows(self.doctype,property=self.property)):throw('Duplicate incident reference.')

class PMSExternalBookingEvidence(Permanent):
    """Human-reviewed cross-reference only. Never accepts an anonymous OTA payload."""
    def validate(self):
        lock(self.property);b=confirmed(self.property,self.reservation);m=get_doc('PMS Channel Mapping',self.channel_mapping)
        if m.property!=self.property or not m.active or not b.reservation_rooms:throw('Channel mapping not active for this property.')
        for line in b.reservation_rooms:
            room=get_doc('Room',line.room)
            if room.room_type!=m.room_type or line.rate_plan!=m.rate_plan:throw('Reservation room and rate must match channel mapping.')
        enforce_business_date(self.property,self.received_date);sha(self.source_sha256);text_required(self.external_reference);text_required(self.review_evidence)
        for x in rows(self.doctype,property=self.property):
            if x['name']==self.name:continue
            mapping=get_doc('PMS Channel Mapping',x['channel_mapping'])
            if x['reservation']==b.name or (mapping.channel_name.strip().casefold()==m.channel_name.strip().casefold() and x['external_reference'].strip()==self.external_reference.strip()):throw('External booking or reservation already linked.')

class PMSLegacyRecordEvidence(Permanent):
    """Evidence of manually reviewed migration mappings; no import or historical backfill."""
    def validate(self):
        lock(self.property);sha(self.source_sha256);text_required(self.legacy_reference);text_required(self.review_evidence)
        allowed={'Room','Reservation','Rate Plan','Room Block','Check In','Check Out','Room Move'}
        if self.legacy_doctype not in allowed or self.target_doctype!=self.legacy_doctype:throw('Select an equivalent supported target type.')
        d=get_doc(self.target_doctype,self.target_reference)
        if d.property!=self.property or d.docstatus==2:throw('Target must be an active record in this property.')
        for x in rows(self.doctype,property=self.property):
            if x['name']!=self.name and ((x['legacy_doctype']==self.legacy_doctype and x['legacy_reference'].strip()==self.legacy_reference.strip()) or (x['target_doctype']==self.target_doctype and x['target_reference']==d.name)):throw('Migration mapping already recorded.')

def cash_review_status(review):
    """A historical physical-count snapshot is not current settlement evidence."""
    if review.docstatus!=1 or not review.checks:return 'Review required'
    for line in review.checks:
        try:
            c=get_doc('PMS Cash Receipt Check',line.receipt_check)
            r=get_doc('Receipt',c.erp_receipt) if registry.exists('Receipt') else None
            if (c.docstatus!=1 or c.property!=review.property or c.count_date!=review.business_date
                or not r or r.docstatus!=1 or not r.posting_batch or r.total_amount!=c.receipt_amount
                or r.payment_method!='Cash' or r.receipt_date!=c.count_date):return 'Review required'
        except PermissionDenied:return 'Restricted'
        except DoesNotExistError:return 'Review required'
    return 'Original evidence present'


def cash_sessions(filters):
    p=filters['property'];get_doc('Hospitality Property',p)
    cols=[Column('review','Review'),Column('day','Business Date','Date'),Column('till','Till'),Column('expected','Selected Receipts','Currency'),Column('counted','Physical Count','Currency'),Column('variance','Variance','Currency'),Column('check_total','Individual Counts','Currency'),Column('state','Evidence State')];out=[]
    for x in visible_records('PMS Cash Session Review',p):
        if x.docstatus!=1:continue
        state=cash_review_status(x);valid=state=='Original evidence present'
        out.append(Row(values=dict(review=x.name,day=x.business_date,till=x.till_reference,expected=x.erp_receipt_total if valid else None,counted=x.counted_total if valid else None,variance=x.variance if valid else None,check_total=x.individual_count_total if valid else None,state=state)))
    return ReportResult('PMS Cash Session Reviews',cols,out,notes=['Selected receipts only, not complete till reconciliation. If any linked receipt is no longer valid, all review totals are withheld pending review; the original count remains on the evidence document. Variance is evidence, not a GL entry.'])

def linen_custody(filters):
    p=filters['property'];get_doc('Hospitality Property',p)
    cols=[Column('dispatch','Dispatch'),Column('linen','Linen'),Column('custodian','Custodian'),Column('sent','Dispatched','Int'),Column('returned','Returned','Int'),Column('outstanding','Outstanding','Int')];out=[]
    returns={}
    for r in visible_records('PMS Linen Return',p):
        if r.docstatus==1:returns[r.dispatch]=returns.get(r.dispatch,0)+r.quantity
    for d in visible_records('PMS Linen Dispatch',p):
        if d.docstatus==1:out.append(Row(values=dict(dispatch=d.name,linen=d.linen_description,custodian=d.custodian,sent=d.quantity,returned=returns.get(d.name,0),outstanding=d.quantity-returns.get(d.name,0))))
    return ReportResult('PMS Linen Custody',cols,out,notes=['Custody evidence only; not warehouse stock or stock valuation.'])

def appointment_register(filters):
    p=filters['property'];get_doc('Hospitality Property',p)
    complete={x.appointment:x for x in visible_records('PMS Appointment Fulfilment',p) if x.docstatus==1}
    cols=[Column('appointment','Appointment'),Column('date','Date','Date'),Column('resource','Resource'),Column('state','State'),Column('service_order','Service Order')];out=[]
    for a in visible_records('PMS Service Appointment',p):
        if a.docstatus!=1:continue
        c=complete.get(a.name);out.append(Row(values=dict(appointment=a.name,date=a.appointment_date,resource=a.resource,state='Fulfilled' if c else 'Pending evidence',service_order=c.service_order if c else None)))
    return ReportResult('PMS Appointment Fulfilment Register',cols,out)

def booking_calendar(filters):
    p=filters['property'];get_doc('Hospitality Property',p);days=nights(filters['from_date'],filters['to_date'])
    if len(days)>31:throw('Calendar detail supports at most 31 nights per request.')
    cols=[Column('day','Date','Date'),Column('room','Room'),Column('state','Allocation'),Column('reservation','Reservation')];out=[]
    with db.transaction():
        rooms=list(visible_records('Room',p))
        if len(rooms)*len(days)>20000:throw('Reduce the requested date range for this property.')
        allocations={(s['room'],s['stay_date']):s for s in rows('PMS Room Night',property=p) if s['stay_date'] in days}
        for day in days:
            for room in rooms:
                s=allocations.get((room.name,day));ref=None
                if s and s['reservation']:
                    state='Reserved'
                    try:ref=get_doc('Reservation',s['reservation']).name
                    except PermissionDenied:state='Restricted allocation'
                elif s and s['room_block']:state='Blocked'
                else:state='Unallocated' if room.room_status=='Available' else 'Unavailable'
                out.append(Row(values=dict(day=day,room=room.room_number,state=state,reservation=ref),links={'room':{'doctype':'Room','name':room.name}}))
    return ReportResult('PMS Booking Calendar Detail',cols,out,notes=['Allocation calendar detail; not a graphical booking console. Current physical room status assumed for unallocated dates.'])

def front_office_exceptions(filters):
    p=filters['property'];get_doc('Hospitality Property',p)
    with db.transaction():current=business_date(p)
    cols=[Column('room','Room'),Column('reservation','Reservation'),Column('exception','Exception')];out=[]
    if not current:return ReportResult('PMS Front Office Exceptions',cols,out,notes=['Business date not initialized.'])
    with db.transaction():
        day=current['business_date'];slots={s['room']:s for s in rows('PMS Room Night',property=p,stay_date=day) if s['reservation']}
        for r in visible_records('Room',p):
            slot=slots.get(r.name);expected=slot['reservation'] if slot else None
            if expected==r.current_reservation:continue
            ref=expected or r.current_reservation
            try:get_doc('Reservation',ref)
            except PermissionDenied:ref='Restricted'
            out.append(Row(values=dict(room=r.room_number,reservation=ref,exception='Expected arrival not checked in' if not r.current_reservation else 'Occupied room does not match allocation')))
    return ReportResult('PMS Front Office Exceptions',cols,out,notes=['Current business date allocation/occupancy discrepancies; no automatic correction.'])

def external_register(filters):
    p=filters['property'];get_doc('Hospitality Property',p)
    cols=[Column('evidence','Evidence'),Column('mapping','Channel Mapping'),Column('external','External Reference'),Column('reservation','Reservation'),Column('date','Received Date','Date')]
    return ReportResult('PMS External Booking Register',cols,[Row(values=dict(evidence=x.name,mapping=x.channel_mapping,external=x.external_reference,reservation=x.reservation,date=x.received_date)) for x in visible_records('PMS External Booking Evidence',p) if x.docstatus==1],notes=['Reviewed reference evidence; not live OTA connectivity or cryptographic sender authentication.'])
