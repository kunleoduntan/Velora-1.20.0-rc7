"""Manual utility meter register and chronological consumption, no financial posting."""
from decimal import Decimal
from sqlalchemy import select
from velora import Document, db, get_doc, throw
from velora.db.tables import get_table
from nexestate.transactions import amount, active
from nexestate.operational_closure import ProtectedMaster, required, number

class Tariff(ProtectedMaster):
    def validate(self):
        get_doc('Utility Type', self.utility_type)
        if self.billing_model!='Flat Rate' or self.bands: throw('Only flat tariffs are enabled')
        if amount(self.flat_rate_per_unit)<=0: throw('Positive tariff required')
        amount(self.fixed_charge)
        if number(self.tax_percent)>100: throw('Invalid tax percentage')
        if not self.is_new():
            old=get_doc(self.doctype,self.name)
            for k in ('utility_type','billing_model','flat_rate_per_unit','fixed_charge','tax_percent'):
                if self.get(k)!=old.get(k): throw('Create a new tariff for revised rates')

class Meter(ProtectedMaster):
    def validate(self):
        self.last_reading=None; self.last_reading_date=None
        required(self,'opening_date','opening_evidence')
        if self.opening_reading is None: throw("Opening reading required")
        number(self.opening_reading)
        get_doc('Property',self.property)
        get_doc('Utility Type',self.utility_type)
        if get_doc('Utility Tariff',self.tariff).utility_type!=self.utility_type: throw('Tariff utility mismatch')
        if self.meter_type!='Postpaid': throw('Only manual postpaid meters enabled')
        if not self.is_new():
            old=get_doc(self.doctype,self.name)
            for k in ('property','utility_type','tariff','meter_type','opening_date','opening_reading','opening_evidence'):
                if self.get(k)!=old.get(k): throw('Meter identity and opening reading are immutable')

def lock_meter(name):
    t=get_table('Utility Meter')
    if not db.conn().execute(select(t.c.name).where(t.c.name==name).with_for_update()).scalar(): throw('Meter missing')
    return get_doc('Utility Meter',name)

class Reading(Document):
    def validate(self):
        meter=lock_meter(self.meter)
        required(self,'reading_date','reading_evidence')
        if self.source!='Manual' or meter.status!='Active': throw('Active manual meter required')
        rows=[r for r in active(self.doctype,meter=self.meter) if r['name']!=self.name]
        previous=max(rows,key=lambda r:r['reading_date']) if rows else None
        day=previous['reading_date'] if previous else meter.opening_date
        value=number(previous['current_reading'] if previous else meter.opening_reading)
        if self.current_reading is None: throw("Current reading required")
        current=number(self.current_reading)
        if self.reading_date<=day or current<value: throw('Reading must follow previous date and value')
        self.previous_reading=value; self.consumption=current-value; self.is_abnormal=0
    def before_cancel(self):
        lock_meter(self.meter)
        if any(r['reading_date']>self.reading_date for r in active(self.doctype,meter=self.meter)): throw('Cancel later readings first')
        # Billing remains disabled; do not cancel a reading linked to a live bill.
        t=get_table('Utility Bill')
        if 'meter_reading' in t.c and db.conn().execute(select(t.c.name).where(t.c.meter_reading==self.name,t.c.docstatus!=2)).first(): throw('Cancel linked bill first')
