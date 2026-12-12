from sqlalchemy import select
from velora import db, get_doc, get_list
from velora.db.tables import get_table
from velora.reporting.model import Column, Row, ReportResult
from pmsone.operations import nights

def execute(filters):
    prop=filters['property'];start=filters['from_date'];end=filters['to_date'];nights(start,end)
    get_doc('Hospitality Property',prop)
    cols=[Column('room_number','Room'),Column('room_type','Room Type'),Column('availability','Booking Availability'),Column('housekeeping_status','Current Housekeeping')]
    output=[];offset=0
    with db.transaction() as conn:
        while True:
            rooms=get_list('Room',filters={'property':prop},fields=['name','room_number','room_type','room_status','housekeeping_status'],order_by='room_number asc',limit=500,offset=offset)
            if not rooms:break
            t=get_table('PMS Room Night')
            unavailable=set(conn.execute(select(t.c.room).where(t.c.room.in_([r['name'] for r in rooms]),t.c.stay_date>=start,t.c.stay_date<end)).scalars())
            for r in rooms:
                output.append(Row(values={'room_number':r['room_number'],'room_type':r['room_type'],'availability':'Unavailable' if r['room_status']!='Available' or r['name'] in unavailable else 'Available','housekeeping_status':r['housekeeping_status']},links={'room_number':{'doctype':'Room','name':r['name']}}))
            offset+=len(rooms)
    return ReportResult('PMS Room Availability',cols,output,notes=['Availability is indicative until reservation submission. Current housekeeping is shown separately from future booking availability.'])
