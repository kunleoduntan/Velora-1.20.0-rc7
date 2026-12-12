"""Auditable native PMS increments. No independent cash, stock or financial ledger."""
from datetime import date,timedelta
from decimal import Decimal
import hashlib,json
from velora import Document,db,get_doc,get_list,new_doc,registry,throw
from velora.exceptions import PermissionDenied, DoesNotExistError
from velora.reporting.model import Column,Row,ReportResult
from pmsone.operations import lock,rows,nights,allocate,room_at,usable,quote,daily_rate,immutable,internal,release
from pmsone.hospitality import Permanent,confirmed,enforce_business_date,amount2,visible_records

class PMSStayExtension(Permanent):
    """Extend one occupied room, preserving original submitted booking and prior rates."""
    def validate(self):
        lock(self.property);b=confirmed(self.property,self.reservation)
        enforce_business_date(self.property,self.action_date)
        room=room_at(self.room,self.property);usable(room)
        if room.current_reservation!=b.name:throw('Only an occupied room can be extended.')
        slots=rows('PMS Room Night',room=self.room,reservation=b.name)
        if not slots:throw('Missing room-night allocations.')
        old_end=max(s['stay_date'] for s in slots)+timedelta(days=1)
        if self.action_date>old_end:throw('The original stay has already expired; review the overstay.')
        if self.new_departure_date and (self.new_departure_date-b.arrival_date).days>366:throw('Total stay cannot exceed 366 nights.')
        days=nights(old_end,self.new_departure_date)
        plan=get_doc('Rate Plan',self.rate_plan)
        if plan.property!=self.property or plan.room_type!=room.room_type:throw('Extension rate plan does not match room or property.')
        from pmsone.commercial import agreed_price
        self.previous_departure_date=old_end;self.additional_amount,self.corporate_rate_agreement=agreed_price(plan,b.guest,old_end,self.new_departure_date)
        for day in days:
            if rows('PMS Room Night',room=self.room,stay_date=day):throw('Extension conflicts with an existing room allocation.')
        self.flags.trusted_fields={'previous_departure_date','additional_amount','corporate_rate_agreement'}
    def on_submit(self):
        plan=get_doc('Rate Plan',self.rate_plan)
        for day in nights(self.previous_departure_date,self.new_departure_date):
            from pmsone.commercial import snapshot_rate
            allocate(self.property,self.room,day,reservation=self.reservation,nightly_rate=snapshot_rate(plan,day,self.corporate_rate_agreement))

class PMSGroupReservation(Permanent):
    """Confirm all referenced draft reservations in one native transaction."""
    def before_validate(self):
        # Match native reservation lock ordering: member rows first, then property.
        # A consistent order also avoids inverse locks between competing groups.
        from sqlalchemy import select
        from velora.db.tables import get_table
        if not 2<=len(self.members)<=100:throw('A group must contain 2–100 distinct draft reservations.')
        names=sorted({m.reservation for m in self.members if m.reservation})
        if names:
            t=get_table('Reservation')
            db.conn().execute(select(t.c.name).where(t.c.name.in_(names)).order_by(t.c.name).with_for_update()).all()
    def validate(self):
        lock(self.property);seen=set();self.total_amount=Decimal(0)
        if not 2<=len(self.members)<=100:throw('A group must contain 2–100 distinct draft reservations.')
        for member in self.members:
            b=get_doc('Reservation',member.reservation)
            if b.name in seen or b.property!=self.property or b.docstatus!=0:throw('Use distinct draft reservations from this property.')
            seen.add(b.name)
            # Draft totals may be stale; on submission each reservation revalidates.
            b.validate();self.total_amount+=b.total_amount
        self.flags.trusted_fields={'total_amount'}
    def on_submit(self):
        for name in sorted(m.reservation for m in self.members):get_doc('Reservation',name).submit()

class PMSChargeCorrection(Permanent):
    """Full reversal of a not-yet-billed service charge; no GL action."""
    def validate(self):
        lock(self.property);confirmed(self.property,self.reservation);enforce_business_date(self.property,self.correction_date)
        c=get_doc('PMS Folio Charge',self.charge_reference,ignore_permissions=True)
        if c.property!=self.property or c.reservation!=self.reservation or c.source_type not in ('Restaurant Order','PMS Service Order') or c.amount<=0 or self.correction_date<c.charge_date:throw('Only a positive restaurant or service charge for this reservation may be corrected.')
        if rows('PMS Split Billing',charge_reference=c.name):throw('Charge already assigned to split billing.')
        if rows('PMS Billing Request',charge_reference=c.name):throw('Charge has a billing request; resolve through the ERP correction process.')
        if rows('PMS Corporate Billing Instruction',charge_reference=c.name,docstatus=1):throw('Charge has a corporate billing instruction; review that instruction first.')
        if any(x['name']!=self.name for x in rows('PMS Charge Correction',charge_reference=c.name)):throw('Charge already has a correction record.')
        self.reversal_amount=-amount2(c.amount);self.flags.trusted_fields={'reversal_amount'}
    def on_submit(self):
        c=get_doc('PMS Folio Charge',self.charge_reference,ignore_permissions=True)
        with internal():
            new_doc('PMS Folio Charge',property=self.property,reservation=self.reservation,charge_date=self.correction_date,source_type=self.doctype,source_reference=self.name,source_key=f'correction:{c.name}',description=f'Reversal of {c.name}: {c.description}',amount=self.reversal_amount,currency=c.currency).insert(ignore_permissions=True)


def posted_receipt(prop,res,ref,purpose):
    b=confirmed(prop,res)
    if not registry.exists('Receipt'):throw('VeloraERP is required for receipt evidence.')
    rec=get_doc('Receipt',ref);customer=get_doc('Guest Profile',b.guest).erp_customer_reference
    from velora_erp.finance.multicurrency import base_currency
    if not customer or rec.docstatus!=1 or not rec.posting_batch or rec.purpose!=purpose or rec.currency!=b.currency or rec.currency!=base_currency() or rec.exchange_rate!=1 or len(rec.lines)!=1:throw('Use a posted, single-line, base-currency ERP receipt of the required purpose.')
    line=rec.lines[0]
    if line.party_type!='Customer' or line.party!=customer or line.entry_side!='Credit' or line.amount!=rec.total_amount or rec.total_amount<=0:throw('Receipt customer or amount does not reconcile to the reservation.')
    return b,rec,line,customer

class PMSGuestDeposit(Permanent):
    """Evidence of an existing native liability posting, never an available-balance ledger."""
    def validate(self):
        lock(self.property)
        from pmsone.deposit_integration import lock_receipt
        if not registry.exists('Receipt'):throw('VeloraERP is required for receipt evidence.')
        lock_receipt(self.erp_receipt)
        b,rec,line,customer=posted_receipt(self.property,self.reservation,self.erp_receipt,'Customer Advance')
        account=get_doc('Customer',customer).advance_account
        if not account or line.account!=account or line.invoice_reference or line.allocation_amount:throw('Deposit must be an unapplied receipt to the configured Customer Advance liability account.')
        if any(x['name']!=self.name for x in rows('PMS Guest Deposit',erp_receipt=rec.name)):throw('Receipt is already linked to a PMS deposit.')
        self.deposit_amount=amount2(rec.total_amount);self.receipt_date=rec.receipt_date;self.erp_customer=customer
        self.flags.trusted_fields={'deposit_amount','receipt_date','erp_customer'}
        from pmsone.deposit_integration import check_deposit_link
        check_deposit_link(self)

def checked_cash_receipt(check, payment_methods=('Cash',)):
    """Revalidate a real posted ERP receipt and its authorized PMS invoice source."""
    if not registry.exists('Receipt'):throw('VeloraERP is required for receipt evidence.')
    rec=get_doc('Receipt',check.erp_receipt)
    from velora_erp.finance.multicurrency import base_currency
    if rec.docstatus!=1 or not rec.posting_batch or rec.purpose!='Customer Receipt' or rec.currency!=base_currency() or rec.exchange_rate!=1 or len(rec.lines)!=1 or rec.total_amount<=0 or rec.payment_method not in payment_methods or rec.receipt_date!=check.count_date:throw('Select a posted, same-day, single-line base-currency receipt with the required payment method.')
    line=rec.lines[0]
    if line.party_type!='Customer' or line.entry_side!='Credit' or line.amount!=rec.total_amount or not line.invoice_reference or line.allocation_amount!=rec.total_amount:throw('Select a fully allocated customer cash receipt.')
    inv=get_doc('Sales Invoice',line.invoice_reference)
    if inv.docstatus!=1 or not inv.posting_batch or inv.party!=line.party or inv.currency!=rec.currency or not inv.source_document or inv.source_doctype not in ('PMS Billing Request','PMS Split Billing','PMS Walk-in Billing'):throw('Receipt must settle a submitted PMS invoice for the same customer and currency.')
    src=get_doc(inv.source_doctype,inv.source_document)
    if src.docstatus!=1 or src.property!=check.property:throw('Receipt belongs to a different property or invalid source.')
    if inv.source_doctype=='PMS Walk-in Billing':
        if check.reservation or not check.walkin_order or check.walkin_order!=src.restaurant_order or line.party!=src.erp_customer:throw('Receipt must match the walk-in order and authorized customer.')
        o=get_doc('Restaurant Order',check.walkin_order)
        if o.docstatus!=1 or o.property!=check.property or o.customer_mode!='Walk-in' or o.erp_customer!=line.party:throw('Walk-in order does not reconcile.')
    else:
        if not check.reservation or check.walkin_order or src.reservation!=check.reservation:throw('Receipt must match the reservation.')
        booking=confirmed(check.property,check.reservation)
        if booking.currency!=rec.currency:throw('Receipt currency does not match the booking.')
        allowed=(src.erp_guest_customer,src.corporate_customer) if inv.source_doctype=='PMS Split Billing' else (src.erp_customer,)
        if line.party not in allowed:throw('Receipt payer is not authorized by the billing source.')
    return rec


class PMSCashReceiptCheck(Permanent):
    """Compare a physical cash count against one posted PMS invoice receipt."""
    def validate(self):
        lock(self.property);enforce_business_date(self.property,self.count_date)
        rec=checked_cash_receipt(self)
        if any(x['name']!=self.name for x in rows(self.doctype,erp_receipt=rec.name)):throw('Receipt has already been checked.')
        self.receipt_amount=amount2(rec.total_amount);self.variance=amount2(self.counted_cash)-self.receipt_amount
        self.flags.trusted_fields={'receipt_amount','variance'}


def order_signature(order):
    # Pricing is validated separately; preparation binds to the menu and quantity.
    payload=sorted((x.service_rate,int(x.quantity or 0)) for x in order.items)
    data=[order.property,order.reservation,str(order.order_date),order.service_mode,order.restaurant_table,payload]
    # Preserve historical resident signatures; bind walk-in preparation to the payer.
    if order.customer_mode=='Walk-in':data.extend(['Walk-in',order.erp_customer])
    return hashlib.sha256(json.dumps(data,separators=(',',':')).encode()).hexdigest()

class PMSKitchenTicket(Permanent):
    def validate(self):
        lock(self.property);enforce_business_date(self.property,self.prepared_date)
        order=get_doc('Restaurant Order',self.restaurant_order)
        if order.property!=self.property or order.docstatus!=0 or order.order_date!=self.prepared_date:throw('Kitchen ticket requires a same-date draft restaurant order.')
        order.validate()
        if any(x['name']!=self.name for x in rows(self.doctype,restaurant_order=order.name)):throw('Order already has a kitchen ticket.')
        self.order_signature=order_signature(order);self.flags.trusted_fields={'order_signature'}

class PMSRoomMaintenance(Permanent):
    def validate(self):
        lock(self.property);room_at(self.room,self.property);nights(self.from_date,self.to_date)
        current=rows('Hotel Business Date',property=self.property)
        if self.from_date<(current[0]['business_date'] if current else date.today()):throw('Cannot schedule maintenance in a closed date.')
        if self.room_block:throw('Room block is created by maintenance submission.')
    def before_submit(self):
        block=new_doc('Room Block',property=self.property,room=self.room,from_date=self.from_date,to_date=self.to_date,reason=f'Maintenance {self.name}: {self.issue_description}').insert().submit()
        self.room_block=block.name;self.flags.trusted_fields={'room_block'}

class PMSMaintenanceCompletion(Permanent):
    def validate(self):
        lock(self.property);enforce_business_date(self.property,self.completion_date)
        m=get_doc('PMS Room Maintenance',self.maintenance)
        if m.docstatus!=1 or m.property!=self.property or self.completion_date<m.from_date:throw('Select a submitted maintenance job for this property and a valid completion date.')
        if any(x['name']!=self.name for x in rows(self.doctype,maintenance=m.name)):throw('Maintenance already has a completion record.')
        block=get_doc('Room Block',m.room_block)
        if block.docstatus!=1:throw('Maintenance block is not active.')
        self.released_nights=sum(x['stay_date']>=self.completion_date for x in rows('PMS Room Night',room_block=block.name))
        self.flags.trusted_fields={'released_nights'}
    def on_submit(self):
        m=get_doc('PMS Room Maintenance',self.maintenance)
        for slot in rows('PMS Room Night',room_block=m.room_block):
            if slot['stay_date']>=self.completion_date:release(slot)

class PMSCorporateBillingInstruction(Document):
    """Documented corporate payer authorization for one complete, unbilled charge."""
    def validate(self):
        lock(self.property);confirmed(self.property,self.reservation)
        if not registry.exists('Customer'):throw('Install VeloraERP for corporate billing.')
        c=get_doc('PMS Folio Charge',self.charge_reference,ignore_permissions=True)
        if c.property!=self.property or c.reservation!=self.reservation or c.amount<=0:throw('Select a positive charge for this reservation.')
        if rows('PMS Split Billing',charge_reference=c.name):throw('Charge already assigned to split billing.')
        if rows('PMS Billing Request',charge_reference=c.name) or rows('PMS Charge Correction',charge_reference=c.name,docstatus=1):throw('Charge has already been assigned to billing or reversed.')
        if any(x['name']!=self.name for x in rows(self.doctype,charge_reference=c.name)):throw('Charge already has a corporate instruction record.')
        customer=get_doc('Customer',self.corporate_customer)
        if customer.customer_type!='Company' or customer.disabled:throw('Select an active corporate ERP Customer.')
        if not self.authorization_reference.strip() or not self.authorization_evidence.strip():throw('Record the corporate authorization reference and evidence.')
    def before_cancel(self):
        lock(self.property)
        if rows('PMS Billing Request',charge_reference=self.charge_reference):throw('Instruction has a billing request; resolve that request before correction.')


class PMSServiceResource(Document):
    def validate(self):
        lock(self.property);immutable(self,'property','category')
        if any(x['name']!=self.name and x['resource_name'].strip().casefold()==self.resource_name.strip().casefold() for x in rows(self.doctype,property=self.property)):throw('Duplicate service resource.')

class PMSServiceAppointment(Document):
    def validate(self):
        lock(self.property);b=confirmed(self.property,self.reservation)
        resource=get_doc('PMS Service Resource',self.resource);rate=get_doc('PMS Service Rate',self.service_rate)
        if resource.property!=self.property or rate.property!=self.property or not resource.active or not rate.active or resource.category!=rate.service_category:throw('Resource and service category must match and be active at this property.')
        current=rows('Hotel Business Date',property=self.property)
        if self.appointment_date<(current[0]['business_date'] if current else date.today()):throw('Cannot book a past or closed date.')
        if not 0<=self.start_minute<self.end_minute<=1440:throw('Invalid appointment time interval.')
        if not any(x['stay_date']==self.appointment_date for x in rows('PMS Room Night',reservation=b.name)):throw('Appointment must be within allocated stay nights.')
    def before_submit(self):
        for x in rows(self.doctype,resource=self.resource,appointment_date=self.appointment_date,docstatus=1):
            if self.start_minute<x['end_minute'] and x['start_minute']<self.end_minute:throw('Resource already booked for this time.')
    def before_cancel(self):
        lock(self.property)
        current=rows('Hotel Business Date',property=self.property)
        if self.appointment_date<(current[0]['business_date'] if current else date.today()):throw('Past appointment history cannot be cancelled.')
        if rows('PMS Appointment Fulfilment',appointment=self.name,docstatus=1):throw('Fulfilled appointment cannot be cancelled.')

class PMSChannelMapping(Document):
    def validate(self):
        lock(self.property);immutable(self,'property','channel_name','external_room_type','external_rate_code')
        room=get_doc('Room Type',self.room_type);rate=get_doc('Rate Plan',self.rate_plan)
        if room.property!=self.property or rate.property!=self.property or rate.room_type!=room.name:throw('Channel mapping must refer to matching property room type and rate plan.')
        for x in rows(self.doctype,property=self.property):
            if x['name']!=self.name and (x['channel_name'].strip().casefold(),x['external_room_type'].strip(),x['external_rate_code'].strip())==(self.channel_name.strip().casefold(),self.external_room_type.strip(),self.external_rate_code.strip()):throw('Duplicate external channel mapping.')


def booking_forecast(filters):
    prop=filters['property'];get_doc('Hospitality Property',prop);days=nights(filters['from_date'],filters['to_date'])
    with db.transaction():
        current=rows('Hotel Business Date',property=prop)
        if days[0]<(current[0]['business_date'] if current else date.today()):throw('Forecast must start on or after the open business date.')
        rooms={r.name:r for r in visible_records('Room',prop)}
        totals={day:dict(capacity=sum(r.room_status=='Available' for r in rooms.values()),blocked=0,booked=0,conflicts=0,known=Decimal(0),unknown=0) for day in days}
        for s in rows('PMS Room Night',property=prop):
            if s['room'] not in rooms or s['stay_date'] not in totals:continue
            t=totals[s['stay_date']]
            if s['room_block'] and rooms[s['room']].room_status=='Available':t['blocked']+=1
            if s['reservation']:
                t['booked']+=1
                if rooms[s['room']].room_status!='Available':t['conflicts']+=1
                if s['nightly_rate'] is None:t['unknown']+=1
                else:t['known']+=s['nightly_rate']
    out=[]
    for day,t in totals.items():
        capacity=t['capacity']-t['blocked'];sellable_booked=t['booked']-t['conflicts'];available=capacity-sellable_booked
        out.append(Row(values=dict(day=day,sellable=capacity,booked=t['booked'],available=available,occupancy=Decimal(sellable_booked)*100/capacity if capacity else None,known=t['known'],unknown=t['unknown'],conflicts=t['conflicts'])))
    cols=[Column('day','Stay Date','Date'),Column('sellable','Indicative Sellable Rooms','Int'),Column('booked','Committed Room Nights','Int'),Column('available','Uncommitted Rooms','Int'),Column('occupancy','Committed Occupancy %','Float',total='none'),Column('known','Known Booked Net Rates','Currency'),Column('unknown','Missing Rate Snapshots','Int'),Column('conflicts','Bookings on Unavailable Rooms','Int')]
    return ReportResult('PMS Booking Forecast',cols,out,notes=['Forward-looking commitments, not actual occupancy or GL revenue. Current physical room status assumed for future dates. Missing snapshots excluded from known rates.'])


def extension_report(filters):
    prop=filters['property'];get_doc('Hospitality Property',prop)
    cols=[Column('extension','Extension'),Column('reservation','Reservation'),Column('room','Room'),Column('old','Previous Departure','Date'),Column('new','New Departure','Date'),Column('amount','Additional Quoted Net','Currency')]
    return ReportResult('PMS Stay Extension Register',cols,[Row(values=dict(extension=x.name,reservation=x.reservation,room=x.room,old=x.previous_departure_date,new=x.new_departure_date,amount=x.additional_amount)) for x in visible_records('PMS Stay Extension',prop) if x.docstatus==1],notes=['Additional quoted amount, not posted revenue. Original reservation remains immutable.'])


def deposit_report(filters):
    from pmsone.deposit_integration import utilisation
    from velora.exceptions import DoesNotExistError
    from velora.permissions import field_access
    prop=filters['property'];get_doc('Hospitality Property',prop)
    cols=[Column('deposit','Deposit'),Column('reservation','Reservation'),Column('receipt','ERP Receipt'),Column('date','Receipt Date','Date'),Column('amount','Original Deposit Evidence','Currency'),Column('applied','Posted Applications','Currency'),Column('refunded','Posted Refunds','Currency'),Column('pending_refunds','Draft Refunds','Currency'),Column('residual','Recorded Unused Principal','Currency'),Column('state','Current Evidence Status')];out=[]
    if any(field_access('PMS Guest Deposit',f)=='hidden' for f in ('property','reservation','erp_receipt','receipt_date','deposit_amount','erp_customer','docstatus')):
        raise PermissionDenied('Deposit evidence fields are restricted.')
    with db.transaction():
        for x in visible_records('PMS Guest Deposit',prop):
            if x.docstatus!=1:continue
            state='ERP unavailable';receipt='';usage={}
            if registry.exists('Receipt'):
                try:
                    if any(field_access('Receipt',f)=='hidden' for f in ('docstatus','posting_batch','total_amount')):
                        raise PermissionDenied('Receipt evidence fields are restricted.')
                    rec=get_doc('Receipt',x.erp_receipt);receipt=rec.name
                    if rec.docstatus==1 and rec.posting_batch and rec.total_amount==x.deposit_amount:
                        usage,state=utilisation(x,rec)
                        if state=='ERP advance correction unavailable':state='Posted — utilisation unavailable'
                    else:state='Exception — review ERP receipt'
                except PermissionDenied:state='Restricted'
                except DoesNotExistError:state='Exception — missing ERP receipt'
            out.append(Row(values=dict(deposit=x.name,reservation=x.reservation,receipt=receipt,date=x.receipt_date,amount=x.deposit_amount,state=state,applied=None,refunded=None,pending_refunds=None,residual=None)|usage))
    return ReportResult('PMS Deposit Evidence',cols,out,notes=['Current posted evidence only; residual is original principal less verified posted applications and refunds, NOT an authorised available or refundable balance. Draft refunds are shown separately. ERP must revalidate all capacity and approval on posting. Do not deduct deposits again from invoice outstanding. Blank amounts are unknown or restricted.'])


def cash_variance_report(filters):
    prop=filters['property'];get_doc('Hospitality Property',prop)
    cols=[Column('check','Receipt Check'),Column('date','Count Date','Date'),Column('receipt','ERP Receipt'),Column('expected','Snapshot Receipt Amount','Currency'),Column('counted','Physical Count','Currency'),Column('variance','Count Variance','Currency'),Column('state','Current ERP Status')];out=[]
    for x in visible_records('PMS Cash Receipt Check',prop):
        if x.docstatus!=1:continue
        state='ERP unavailable';receipt=''
        if registry.exists('Receipt'):
            try:
                rec=get_doc('Receipt',x.erp_receipt);receipt=rec.name
                state='Posted' if rec.docstatus==1 and rec.posting_batch and rec.total_amount==x.receipt_amount else 'Exception — review receipt'
            except PermissionDenied:state='Restricted'
            except DoesNotExistError:state='Exception — missing receipt'
        valid=state=='Posted'
        out.append(Row(values=dict(check=x.name,date=x.count_date,receipt=receipt,expected=x.receipt_amount if valid else None,counted=x.counted_cash if valid else None,variance=x.variance if valid else None,state=state)))
    return ReportResult('PMS Cash Receipt Variances',cols,out,notes=['Per-receipt count evidence, not complete cashier or cash-account reconciliation. Invalid or cancelled ERP sources carry no active amounts; original counts remain on the evidence document. No variance is posted automatically.'])


def maintenance_report(filters):
    prop=filters['property'];get_doc('Hospitality Property',prop)
    cols=[Column('job','Maintenance Job'),Column('room','Room'),Column('from_date','Block Start','Date'),Column('to_date','Block End','Date'),Column('state','Completion Status'),Column('released','Released Nights','Int')];out=[]
    for x in visible_records('PMS Room Maintenance',prop):
        if x.docstatus!=1:continue
        result=get_list('PMS Maintenance Completion',filters={'maintenance':x.name,'docstatus':1},fields=['name','released_nights'],limit=1)
        out.append(Row(values=dict(job=x.name,room=x.room,from_date=x.from_date,to_date=x.to_date,state='Completed' if result else 'No visible completion',released=result[0]['released_nights'] if result else None)))
    return ReportResult('PMS Maintenance Schedule',cols,out,notes=['Maintenance schedule and completion evidence. Availability is calculated from room-night allocations.'])


def qty(value):
    try:v=Decimal(str(value))
    except Exception:throw('Enter a valid stock-unit quantity.')
    if not v.is_finite() or v<=0 or v>Decimal('1000000000') or v!=v.quantize(Decimal('0.000001')):throw('Stock quantity must be positive and representable to six decimal places.')
    return v

class PMSPropertyWarehouse(Document):
    def validate(self):
        lock(self.property);immutable(self,'property','erp_warehouse','warehouse_purpose')
        if not registry.exists('Warehouse'):throw('Install VeloraERP before mapping warehouses.')
        wh=get_doc('Warehouse',self.erp_warehouse)
        if wh.is_group or wh.disabled or wh.is_transit or wh.is_quarantine_warehouse:throw('Select an active operating ERP warehouse.')
        if any(x['name']!=self.name for x in rows(self.doctype,erp_warehouse=wh.name)):throw('Warehouse already belongs to a PMS property mapping.')
    def before_delete(self):
        throw('Property warehouse assignments must be retained for traceability.')

class PMSMenuRecipe(Permanent):
    def validate(self):
        lock(self.property)
        if not registry.exists('Inventory Item'):throw('Install VeloraERP before maintaining recipes.')
        rate=get_doc('PMS Service Rate',self.service_rate)
        if rate.property!=self.property or not rate.active or rate.service_category!='Food and Beverage':throw('Select an active food and beverage service for this property.')
        current=rows('Hotel Business Date',property=self.property)
        if self.effective_from<(current[0]['business_date'] if current else date.today()):throw('Cannot introduce recipes into closed business dates.')
        if any(x['name']!=self.name for x in rows(self.doctype,service_rate=self.service_rate,effective_from=self.effective_from)):throw('A recipe version already exists for this effective date.')
        # Do not change the recipe applicable to an already reconciled order.
        for x in rows('PMS Kitchen Consumption',property=self.property,docstatus=1):
            order=get_doc('Restaurant Order',x['restaurant_order'])
            if order.order_date>=self.effective_from and any(l.service_rate==self.service_rate for l in order.items):throw('Effective date conflicts with a previously reconciled kitchen issue.')
        seen=set()
        if not self.ingredients:throw('Add at least one ingredient.')
        for line in self.ingredients:
            it=get_doc('Inventory Item',line.erp_item)
            if it.disabled or not it.is_stock_item or it.name in seen:throw('Select each active ERP stock item only once.')
            seen.add(it.name);qty(line.quantity_per_serving);line.stock_uom=it.stock_uom;line.flags.trusted_fields={'stock_uom'}

class PMSKitchenConsumption(Permanent):
    """Evidence matching recipe requirements to an actual native ERP material issue.
    No stock entry is manufactured or posted by PMSOne; valuation is native ERP's.
    Initial scope is exact quantities, one whole completed order per material issue.
    """
    def validate(self):
        lock(self.property)
        if not registry.exists('Stock Entry'):throw('Install VeloraERP before reconciling kitchen consumption.')
        order=get_doc('Restaurant Order',self.restaurant_order)
        mapping=get_doc('PMS Property Warehouse',self.warehouse_mapping)
        if order.docstatus!=1 or order.property!=self.property or mapping.property!=self.property or mapping.warehouse_purpose!='Kitchen':throw('Use a submitted restaurant order and mapped kitchen warehouse from this property.')
        ticket=rows('PMS Kitchen Ticket',restaurant_order=order.name,docstatus=1)
        if len(ticket)!=1 or ticket[0]['order_signature']!=order_signature(order):throw('A matching submitted kitchen ticket is required.')
        get_doc('PMS Kitchen Ticket',ticket[0]['name'])
        entry=get_doc('Stock Entry',self.erp_stock_entry)
        requests=rows('PMS Kitchen Issue Request',restaurant_order=order.name,docstatus=1)
        if requests and (len(requests)!=1 or requests[0]['issue_reference']!=entry.name):throw('Use the ERP issue generated by the submitted kitchen request.')
        if entry.docstatus!=1 or entry.stock_entry_type!='Material Issue' or not entry.inventory_posting_batch or entry.posting_date!=order.order_date or entry.warehouse!=mapping.erp_warehouse:throw('Select a posted ERP Material Issue for the mapped warehouse and order date.')
        if any(x['name']!=self.name for x in rows(self.doctype,restaurant_order=order.name)) or any(x['name']!=self.name for x in rows(self.doctype,erp_stock_entry=entry.name)):throw('Order or stock issue is already reconciled.')
        from velora_erp.finance.multicurrency import base_currency
        if base_currency()!=get_doc('Hospitality Property',self.property).currency:throw('Kitchen cost evidence supports base-currency properties only.')
        expected={};versions=[]
        for line in order.items:
            recipes=[x for x in rows('PMS Menu Recipe',property=self.property,service_rate=line.service_rate,docstatus=1) if x['effective_from']<=order.order_date]
            if not recipes:throw('Every menu line needs a submitted effective recipe.')
            rec=get_doc('PMS Menu Recipe',max(recipes,key=lambda x:x['effective_from'])['name']);versions.append(rec.name)
            for ing in rec.ingredients:
                item=get_doc('Inventory Item',ing.erp_item)
                if item.stock_uom!=ing.stock_uom:throw('Ingredient stock UOM changed; review recipe.')
                expected[ing.erp_item]=expected.get(ing.erp_item,Decimal(0))+qty(ing.quantity_per_serving)*int(line.quantity)
        # Native immutable stock-ledger evidence. Require ordinary read permissions and visible rows.
        ledger=get_list('Stock Ledger Record',filters={'voucher_type':'Stock Entry','voucher_no':entry.name},fields=['item_code','warehouse','actual_qty','stock_value_difference','posting_date'],limit=5000)
        actual={};cost=Decimal(0)
        if not ledger or len(ledger)>=5000:throw('Missing or excessive stock-ledger evidence; review ERP issue.')
        for row in ledger:
            if row['warehouse']!=entry.warehouse or row['posting_date']!=entry.posting_date or row['actual_qty']>=0 or row['stock_value_difference']>0:throw('Stock ledger contains inconsistent or reversing movements.')
            actual[row['item_code']]=actual.get(row['item_code'],Decimal(0))+qty(-row['actual_qty']);cost-=row['stock_value_difference']
        if expected!=actual:throw('Recipe quantities do not match the actual posted ERP stock issue.')
        if cost!=entry.total_value or cost<=0:throw('Posted kitchen cost must reconcile to actual ERP valuation; zero-cost issue requires review.')
        self.actual_cost=amount2(cost);self.expected_quantity_snapshot=json.dumps({'recipes':sorted(versions),'stock_quantities':{k:str(v) for k,v in sorted(expected.items())}},sort_keys=True)
        self.flags.trusted_fields={'actual_cost','expected_quantity_snapshot'}


def kitchen_cost_report(filters):
    prop=filters['property'];get_doc('Hospitality Property',prop)
    cols=[Column('order','Restaurant Order'),Column('stock','ERP Material Issue'),Column('cost','Actual Cost Snapshot','Currency'),Column('state','Current ERP Issue Status')];out=[]
    for x in visible_records('PMS Kitchen Consumption',prop):
        if x.docstatus!=1:continue
        state='ERP unavailable';issue=''
        if registry.exists('Stock Entry'):
            try:
                se=get_doc('Stock Entry',x.erp_stock_entry);issue=se.name
                state='Posted' if se.docstatus==1 and se.inventory_posting_batch and se.total_value==x.actual_cost else 'Exception — review stock issue'
            except PermissionDenied:state='Restricted'
            except DoesNotExistError:state='Exception — missing stock issue'
        out.append(Row(values=dict(order=x.restaurant_order,stock=issue,cost=x.actual_cost if state=='Posted' else None,state=state)))
    return ReportResult('PMS Kitchen Cost Evidence',cols,out,notes=['Actual ERP stock issue cost only. Does not include labour, overhead, waste, or unreconciled orders; not full menu profitability.'])
