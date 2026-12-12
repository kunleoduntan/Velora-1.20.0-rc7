"""Native transactional hospitality operations; no GL or stock writes."""
from contextvars import ContextVar
from contextlib import contextmanager
from datetime import date, timedelta
from decimal import Decimal
from sqlalchemy import select, update
from velora import Document, db, get_doc, new_doc, throw, registry
from velora.db.tables import get_table

_internal = ContextVar('pmsone_internal', default=False)
@contextmanager
def internal():
    token = _internal.set(True)
    try: yield
    finally: _internal.reset(token)

def lock(property_name):
    # A real UPDATE serializes writers on PostgreSQL and SQLite, including separate processes.
    get_doc("Hospitality Property", property_name)
    t = get_table('Hospitality Property')
    if db.conn().execute(update(t).where(t.c.name == property_name).values(property_code=t.c.property_code)).rowcount != 1:
        throw('Select a valid hospitality property.')

def rows(doctype, **where):
    t = get_table(doctype)
    return list(db.conn().execute(select(t).where(*(t.c[k] == v for k,v in where.items()))).mappings())

def record(doctype,name):
    return get_doc(doctype,name,ignore_permissions=(doctype=="PMS Room Night"))

def immutable(doc,*fields):
    old = getattr(doc,'_old',None) or {}
    if old and any(old.get(f) != doc.get(f) for f in fields): throw('This reference cannot be changed after creation.')

def nights(start,end):
    if not start or not end or not 0 < (end-start).days <= 366: throw('Select a valid date interval of 1 to 366 nights.')
    return [start+timedelta(days=i) for i in range((end-start).days)]

def money(v):
    if v is None or not Decimal(v).is_finite() or Decimal(v)<0 or Decimal(v).as_tuple().exponent < -6: throw('Enter a nonnegative rate with up to six decimal places.')
    return Decimal(v)

def room_at(name,property_name):
    r=record('Room',name)
    if r.property != property_name: throw('Room belongs to a different property.')
    return r

def usable(r):
    if r.room_status != 'Available': throw('Room is unavailable.')

def allocate(property_name, room, day, **owner):
    if rows('PMS Room Night',room=room,stay_date=day): throw('Room is already allocated for the requested night.')
    with internal():
        new_doc('PMS Room Night',property=property_name,room=room,stay_date=day,slot_key=f'{room}|{day.isoformat()}',**owner).insert(ignore_permissions=True)

def release(slot):
    with internal(): record('PMS Room Night',slot['name']).delete(ignore_permissions=True)

def change_room(r, reservation, day, dirty=False):
    with internal():
        r.current_reservation=reservation; r.last_action_date=day
        if dirty:r.housekeeping_status='Dirty'
        r.save(ignore_permissions=True)

class HospitalityProperty(Document):
    def validate(self):
        immutable(self,'property_code','currency')
        if not self.currency or len(self.currency)!=3 or not self.currency.isascii() or not self.currency.isalpha() or self.currency != self.currency.upper(): throw('Use a three-letter uppercase currency code.')

class RoomType(Document):
    def validate(self):
        lock(self.property); immutable(self,'property','max_guests')
        if not self.max_guests or self.max_guests<1: throw('Room capacity must be positive.')
        if any(x['name']!=self.name and x['type_name'].casefold()==(self.type_name or "").casefold() for x in rows('Room Type',property=self.property)):throw('Duplicate room type.')

class Room(Document):
    def validate(self):
        lock(self.property); immutable(self,'property','room_type','room_number')
        if record('Room Type',self.room_type).property != self.property:throw('Room type belongs to a different property.')
        if any(x['name']!=self.name and x['room_number'].casefold()==(self.room_number or "").casefold() for x in rows('Room',property=self.property)):throw('Duplicate room number in this property.')
        old=getattr(self,'_old',None) or {}
        if not _internal.get() and (self.current_reservation != old.get('current_reservation') or self.last_action_date != old.get('last_action_date')):throw('Occupancy is controlled by front-office transactions.')
        if old and not _internal.get() and self.housekeeping_status != old.get('housekeeping_status') and rows('Hotel Business Date',property=self.property):throw('Use the housekeeping and inspection documents to change room readiness.')
        if self.room_status!='Available' and (self.current_reservation or any(x['stay_date']>=date.today() for x in rows('PMS Room Night',room=self.name))):throw('Use a dated Room Block; this room has allocations or occupancy.')

class GuestProfile(Document):
    def validate(self):
        if self.erp_customer_reference:
            if not registry.exists('Customer'):throw('ERP Customer reference requires VeloraERP.')
            get_doc('Customer',self.erp_customer_reference)

class RatePlan(Document):
    def validate(self):
        lock(self.property); immutable(self,'property','room_type')
        if record('Room Type',self.room_type).property!=self.property:throw('Rate plan room type belongs to another property.')
        money(self.base_rate)
        old=getattr(self,'_old',None) or {}
        if old and (old.get('corporate_customer') or '') != (self.corporate_customer or ''):throw('Create a new rate plan to change corporate eligibility.')
        if self.corporate_customer:
            from pmsone.commercial import validate_corporate_customer
            validate_corporate_customer(self.corporate_customer)
        if not self.min_stay or self.min_stay<1 or (self.max_stay is not None and (self.max_stay<0 or (self.max_stay and self.max_stay<self.min_stay))):throw('Invalid stay limits.')
        used=set()
        for s in self.seasons:
            dates=nights(s.from_date,s.to_date); money(s.rate)
            if used.intersection(dates):throw('Seasonal rate intervals must not overlap.')
            used.update(dates)

class RateRestriction(Document):
    def validate(self):
        plan=record('Rate Plan',self.rate_plan);lock(plan.property);immutable(self,'rate_plan')
        nights(self.from_date,self.to_date)
        if (self.min_stay or 0)<0 or (self.max_stay or 0)<0 or (self.max_stay and self.min_stay and self.max_stay<self.min_stay):throw('Invalid restriction stay limits.')

def daily_rate(plan,day):
    return next((money(s.rate) for s in plan.seasons if s.from_date<=day<s.to_date),money(plan.base_rate))

def quote(plan,start,end):
    days=nights(start,end); count=len(days)
    if not plan.is_active or count<plan.min_stay or (plan.max_stay and count>plan.max_stay):throw('Rate plan is inactive or stay length is outside its limits.')
    for restriction in rows('Rate Restriction',rate_plan=plan.name):
        a,b=restriction['from_date'],restriction['to_date']
        if (a<=start<b and restriction['closed_to_arrival']) or (a<=end<b and restriction['closed_to_departure']):throw('Arrival or departure is restricted.')
        if any(a<=day<b for day in days):
            if restriction['stop_sell'] or (restriction['min_stay'] and count<restriction['min_stay']) or (restriction['max_stay'] and count>restriction['max_stay']):throw('Stay violates rate restrictions.')
    return sum((daily_rate(plan,day) for day in days),Decimal(0))

class Reservation(Document):
    def validate(self):
        lock(self.property); immutable(self,'property')
        days=nights(self.arrival_date,self.departure_date)
        self.currency=record('Hospitality Property',self.property).currency
        record("Guest Profile", self.guest)
        seen=set(); total=Decimal(0)
        if not self.reservation_rooms:throw('Select at least one room.')
        for line in self.reservation_rooms:
            if line.room in seen:throw('Duplicate room on reservation.')
            seen.add(line.room);r=room_at(line.room,self.property);usable(r)
            if not line.guests or not 1<=line.guests<=record('Room Type',r.room_type).max_guests:throw('Guest count exceeds room capacity or is invalid.')
            plan=record('Rate Plan',line.rate_plan)
            if plan.property!=self.property or plan.room_type!=r.room_type:throw('Rate plan does not match room.')
            from pmsone.commercial import agreed_price
            line.nights=len(days);line.amount,line.corporate_rate_agreement=agreed_price(plan,self.guest,self.arrival_date,self.departure_date);total+=line.amount
        self.total_amount=total
        self.flags.trusted_fields = {"currency", "total_amount"}
        for line in self.reservation_rooms: line.flags.trusted_fields = {"nights", "amount", "corporate_rate_agreement"}
    def on_submit(self):
        for line in self.reservation_rooms:
            plan=record("Rate Plan",line.rate_plan)
            from pmsone.commercial import snapshot_rate
            for day in nights(self.arrival_date,self.departure_date):allocate(self.property,line.room,day,reservation=self.name,nightly_rate=snapshot_rate(plan,day,line.corporate_rate_agreement))
    def before_cancel(self):
        lock(self.property)
        if any(rows(dt,reservation=self.name,docstatus=1) for dt in ('Check In','Check Out','Room Move')):throw('Reservation has executed front-office activity; correction requires a controlled compensating process.')
        if any(rows(t,reservation=self.name,docstatus=1) for t in ('PMS Service Appointment','PMS Dining Booking')):throw('Cancel active appointments and dining bookings before cancelling this reservation.')
        if any(rows(t,reservation=self.name,docstatus=1) for t in ('PMS Guest Deposit','PMS External Booking Evidence','PMS Guest Feedback')):throw('Reservation has deposit or external/guest evidence; controlled review is required before cancellation.')
        if rows('PMS Folio Charge',reservation=self.name):throw('Reservation has operational charges; correction is required.')
        for slot in rows('PMS Room Night',reservation=self.name):release(slot)

class RoomBlock(Document):
    def validate(self):
        lock(self.property);immutable(self,'property');room_at(self.room,self.property);nights(self.from_date,self.to_date)
    def on_submit(self):
        if room_at(self.room,self.property).current_reservation:throw('Cannot block an occupied room.')
        for day in nights(self.from_date,self.to_date):allocate(self.property,self.room,day,room_block=self.name)
    def before_cancel(self):
        lock(self.property)
        for slot in rows('PMS Room Night',room_block=self.name):release(slot)

class PMSRoomNight(Document):
    def validate(self):
        if not _internal.get():throw('Allocation records are managed only by PMSOne.')
        if bool(self.reservation)==bool(self.room_block):throw('Allocation requires exactly one owner.')
    def before_delete(self):
        if not _internal.get():throw('Allocation records are managed only by PMSOne.')

def effective_departure(booking):
    extensions=rows('PMS Stay Extension',reservation=booking.name,docstatus=1)
    return max([booking.departure_date]+[x['new_departure_date'] for x in extensions])


def allocated_departure(booking,room):
    slots=rows('PMS Room Night',reservation=booking.name,room=room)
    return max((s['stay_date'] for s in slots),default=booking.departure_date-timedelta(days=1))+timedelta(days=1)


class FrontOffice(Document):
    def validate(self):
        lock(self.property);immutable(self,'property')
        from pmsone.hospitality import enforce_business_date
        enforce_business_date(self.property,self.action_date,required=False)
        booking=record('Reservation',self.reservation)
        if booking.property!=self.property or booking.docstatus!=1:throw('Select a confirmed reservation for this property.')
        if not self.action_date or self.action_date>date.today() or not booking.arrival_date<=self.action_date<=effective_departure(booking):throw('Action date outside reserved stay.')
    def before_cancel(self):throw('Executed operational events cannot be cancelled directly; controlled compensation is not yet implemented.')
    def booking(self):return record('Reservation',self.reservation)
    def owned(self,room,day):return bool(rows('PMS Room Night',room=room,stay_date=day,reservation=self.reservation))

class CheckIn(FrontOffice):
    def before_submit(self):
        booking=self.booking();r=room_at(self.room,self.property);usable(r)
        if self.action_date>=booking.departure_date or not self.owned(r.name,self.action_date):throw('No reservation allocation on check-in date.')
        if r.name not in [line.room for line in booking.reservation_rooms]:throw('Check-in requires an originally booked room.')
        if rows('Check In',reservation=self.reservation,room=r.name,docstatus=1):throw('This reserved room was already checked in.')
        if r.current_reservation or r.housekeeping_status not in ('Clean','Inspected'):throw('Room is occupied or not clean.')
        if r.last_action_date and self.action_date<r.last_action_date:throw('Cannot backdate before the last room action.')
    def on_submit(self):change_room(room_at(self.room,self.property),self.reservation,self.action_date)

class CheckOut(FrontOffice):
    def before_submit(self):
        r=room_at(self.room,self.property)
        if r.current_reservation!=self.reservation or not r.last_action_date or self.action_date<r.last_action_date or self.action_date>allocated_departure(self.booking(),self.room):throw('Room is not occupied by this reservation or action is backdated.')
        from pmsone.hospitality import business_date
        if business_date(self.property):
            # Follow the submitted same-day moves backwards to the room at day opening.
            original=self.room
            for move in sorted(rows('Room Move',reservation=self.reservation,action_date=self.action_date,docstatus=1),key=lambda m:m['modified'],reverse=True):
                if move['to_room']==original:original=move['from_room']
            if rows('Check In',reservation=self.reservation,room=original,action_date=self.action_date,docstatus=1):throw('Same-day/day-use checkout requires a separately qualified billing policy.')
    def on_submit(self):
        # In staging without business-date controls, preserve a1 behavior.
        from pmsone.hospitality import business_date
        if business_date(self.property):
            for slot in rows('PMS Room Night',room=self.room,reservation=self.reservation):
                if slot['stay_date']>=self.action_date:release(slot)
        change_room(room_at(self.room,self.property),None,self.action_date,dirty=True)

class RoomMove(FrontOffice):
    def before_submit(self):
        a=room_at(self.from_room,self.property);b=room_at(self.to_room,self.property);usable(b)
        if a.name==b.name or a.current_reservation!=self.reservation or b.current_reservation or b.housekeeping_status not in ('Clean','Inspected'):throw('Source or destination room is not eligible for this move.')
        if a.room_type!=b.room_type:throw('Cross-type moves require repricing, not yet supported.')
        if not a.last_action_date or self.action_date<a.last_action_date or (b.last_action_date and self.action_date<b.last_action_date):throw('Room move cannot be backdated before room activity.')
        for day in nights(self.action_date,allocated_departure(self.booking(),self.from_room)):
            if not self.owned(a.name,day) or rows('PMS Room Night',room=b.name,stay_date=day):throw('Room move allocation conflict.')
    def on_submit(self):
        for day in nights(self.action_date,allocated_departure(self.booking(),self.from_room)):
            slot=rows('PMS Room Night',room=self.from_room,stay_date=day,reservation=self.reservation)[0]
            release(slot);allocate(self.property,self.to_room,day,reservation=self.reservation,nightly_rate=slot['nightly_rate'])
        change_room(room_at(self.from_room,self.property),None,self.action_date,dirty=True);change_room(room_at(self.to_room,self.property),self.reservation,self.action_date)
