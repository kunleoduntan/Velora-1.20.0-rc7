import pytest
from velora import new_doc,get_doc,get_list,Session,session_as
from velora.exceptions import ValidationError,PermissionDenied
from velora.reporting.runner import run_report
from velora.reporting.service import export_report
from test_front_office import hotel,book,D,END
from test_hospitality import current,checkin,submit,charges
from test_erp_integration import integrated_hotel

def test_dining(hotel):
 h=hotel;current(h);b=book(h);t=new_doc('Restaurant Table',property=h[0],outlet='Main',table_number='1',capacity=4).insert()
 kw=dict(property=h[0],reservation=b.name,restaurant_table=t.name,booking_date=D,start_minute=600,end_minute=660,guest_count=2)
 a=submit('PMS Dining Booking',**kw)
 with pytest.raises(ValidationError):submit('PMS Dining Booking',**kw)
 with pytest.raises(ValidationError):b.cancel()
 a.cancel();submit('PMS Dining Booking',**kw)

def test_linen(hotel):
 h=hotel;current(h);d=submit('PMS Linen Dispatch',property=h[0],dispatch_date=D,linen_description='Sheets',quantity=10,custodian='Laundry',dispatch_evidence='Signed delivery')
 kw=dict(property=h[0],dispatch=d.name,return_date=D,return_evidence='Signed return')
 submit('PMS Linen Return',**kw,quantity=4)
 with pytest.raises(ValidationError):submit('PMS Linen Return',**kw,quantity=7)
 assert run_report('PMS Linen Custody',{'property':h[0]}).rows[0].values['outstanding']==6
 submit('PMS Linen Return',**kw,quantity=6)
 assert run_report('PMS Linen Custody',{'property':h[0]}).rows[0].values['outstanding']==0

def test_appointment(hotel):
 h=hotel;current(h);b=book(h);checkin(h,b)
 resource=new_doc('PMS Service Resource',property=h[0],resource_name='Spa 1',category='Spa').insert();rate=new_doc('PMS Service Rate',property=h[0],service_name='Massage',service_category='Spa',unit_price=30).insert()
 a=submit('PMS Service Appointment',property=h[0],reservation=b.name,resource=resource.name,service_rate=rate.name,appointment_date=D,start_minute=600,end_minute=660)
 s=submit('PMS Service Order',property=h[0],reservation=b.name,service_rate=rate.name,service_date=D,quantity=1)
 kw=dict(property=h[0],reservation=b.name,appointment=a.name,service_order=s.name,completion_date=D,completion_evidence='Guest attended')
 submit('PMS Appointment Fulfilment',**kw)
 assert len(charges(b))==1 and charges(b)[0]['amount']==30
 with pytest.raises(ValidationError):a.cancel()
 with pytest.raises(ValidationError):submit('PMS Appointment Fulfilment',**kw)
 assert run_report('PMS Appointment Fulfilment Register',{'property':h[0]}).rows[0].values['state']=='Fulfilled'

def test_feedback_security(hotel):
 h=hotel;current(h);b=book(h);kw=dict(property=h[0],reservation=b.name,feedback_date=D,feedback='Helpful staff')
 with pytest.raises(ValidationError):submit('PMS Guest Feedback',**kw,rating=6)
 submit('PMS Guest Feedback',**kw,rating=5)
 i=submit('PMS Security Incident',property=h[0],incident_date=D,category='Safety',severity='Low',incident_reference='INC001',summary='Trip hazard',immediate_action='Removed obstacle')
 with session_as(Session('desk',frozenset({'PMSOne Front Desk'}))):
  with pytest.raises(PermissionDenied):get_doc('PMS Security Incident',i.name)

def test_calendar(hotel):
 h=hotel;current(h);b=book(h);args={'property':h[0],'from_date':D,'to_date':END}
 result=run_report('PMS Booking Calendar Detail',args);assert len(result.rows)==6 and sum(r.values['state']=='Reserved' for r in result.rows)==2
 assert len(run_report('PMS Front Office Exceptions',{'property':h[0]}).rows)==1
 checkin(h,b);assert not run_report('PMS Front Office Exceptions',{'property':h[0]}).rows
 content,_=export_report('PMS Booking Calendar Detail',args);assert content.startswith(b'PK')

def test_external_legacy(hotel):
 h=hotel;current(h);b=book(h);m=new_doc('PMS Channel Mapping',property=h[0],channel_name='QA',external_room_type='DLX',external_rate_code='BAR',room_type=get_doc('Room',h[1][0]).room_type,rate_plan=h[3]).insert()
 kw=dict(property=h[0],reservation=b.name,channel_mapping=m.name,external_reference='OTA001',received_date=D,review_evidence='Reviewed original')
 with pytest.raises(ValidationError):submit('PMS External Booking Evidence',**kw,source_sha256='bad')
 submit('PMS External Booking Evidence',**kw,source_sha256='a'*64)
 with pytest.raises(ValidationError):submit('PMS External Booking Evidence',**kw,source_sha256='a'*64)
 assert len(run_report('PMS External Booking Register',{'property':h[0]}).rows)==1
 kw=dict(property=h[0],legacy_doctype='Reservation',legacy_reference='OLD001',target_doctype='Reservation',target_reference=b.name,source_sha256='b'*64,review_evidence='Reviewed original')
 submit('PMS Legacy Record Evidence',**kw)
 with pytest.raises(ValidationError):submit('PMS Legacy Record Evidence',**kw)

def test_cash_review(integrated_hotel):
 from velora_erp.finance.engine import get_account_balance
 h,ar,revenue,customer=integrated_hotel;current(h);b=book(h);checkin(h,b)
 cash=new_doc('Account',account_code='1000',account_name='Hotel Cash',account_group='PMSASSET',account_type='BANK',is_control_account=1,control_account_type='Bank').insert();rate=new_doc('PMS Service Rate',property=h[0],service_name='Laundry',service_category='Laundry',unit_price=50).insert();submit('PMS Service Order',property=h[0],reservation=b.name,service_rate=rate.name,service_date=D,quantity=1)
 c=charges(b)[0];req=submit('PMS Billing Request',property=h[0],reservation=b.name,charge_reference=c['name'],erp_revenue_account=revenue.name,invoice_date=D,due_date=D,tax_treatment='Reviewed No Tax',tax_review_reason='QA');inv=get_doc('Sales Invoice',get_list('Sales Invoice',filters={'source_doctype':req.doctype,'source_document':req.name},fields=['name'])[0]['name']).submit()
 checks=[]
 for n,count in ((30,29),(20,19)):
  rec=submit('Receipt',receipt_date=D,posting_date=D,purpose='Customer Receipt',currency='NGN',exchange_rate=1,payment_method='Cash',cash_account=cash.name,narration='Guest payment',lines=[dict(account=ar.name,entry_side='Credit',amount=n,party_type='Customer',party=customer.name,invoice_reference=inv.name,allocation_amount=n)])
  checks.append(submit('PMS Cash Receipt Check',property=h[0],reservation=b.name,erp_receipt=rec.name,counted_cash=count,count_date=D,evidence='Count').name)
 kw=dict(property=h[0],business_date=D,cashier_reference='Cashier 1',till_reference='Till 1',checks=[dict(receipt_check=c) for c in checks],counted_total=48,review_evidence='Count sheet');r=submit('PMS Cash Session Review',**kw)
 assert r.erp_receipt_total==50 and r.individual_count_total==48 and r.variance==-2 and get_account_balance(cash.name)==50 and get_account_balance(ar.name)==0
 with pytest.raises(ValidationError):submit('PMS Cash Session Review',**kw)
 assert run_report('PMS Cash Session Reviews',{'property':h[0]}).rows[0].values['variance']==-2
 o=submit('PMS Till Opening',property=h[0],business_date=D,cashier_reference='Cashier 1',till_reference='Till 1',opening_float=20,opening_evidence='Float counted')
 close_args=dict(property=h[0],opening=o.name,receipt_review=r.name,closing_evidence='Closing count')
 with pytest.raises(ValidationError):submit('PMS Till Closing',**close_args,closing_cash=69)
 closing=submit('PMS Till Closing',**close_args,closing_cash=68);assert closing.expected_cash==70 and closing.variance==-2 and get_account_balance(cash.name)==50
 assert run_report('PMS Till Reconciliation',{'property':h[0]}).rows[0].values['variance']==-2
 rec.cancel(reason='QA correction after reconciliation')
 assert get_account_balance(cash.name)==30 and inv.reload().amount_settled==30
 session=run_report('PMS Cash Session Reviews',{'property':h[0]}).rows[0].values
 assert session['state']=='Review required' and all(session[k] is None for k in ('expected','counted','variance','check_total'))
 till=run_report('PMS Till Reconciliation',{'property':h[0]}).rows[0].values
 assert till['state']=='Review required' and till['expected'] is None and till['variance'] is None
 cash_checks={x.values['check']:x.values for x in run_report('PMS Cash Receipt Variances',{'property':h[0]}).rows}
 assert cash_checks[checks[1]]['expected'] is None and cash_checks[checks[1]]['variance'] is None
 assert cash_checks[checks[0]]['expected']==30
 assert get_doc('PMS Till Closing',closing.name).variance==-2


def test_property_reference_mismatch(hotel):
 h=hotel;current(h);d=submit('PMS Linen Dispatch',property=h[0],dispatch_date=D,linen_description='Sheets',quantity=10,custodian='Laundry',dispatch_evidence='Signed delivery')
 other=new_doc('Hospitality Property',property_code='OTHER',property_name='Other Hotel',currency='NGN').insert();new_doc('Hotel Business Date',property=other.name,business_date=D).insert()
 with pytest.raises(ValidationError):submit('PMS Linen Return',property=other.name,dispatch=d.name,return_date=D,quantity=1,return_evidence='Wrong property')
 assert run_report('PMS Linen Custody',{'property':h[0]}).rows[0].values['outstanding']==10

def test_hub_metrics_visibility(hotel):
 import velora
 from velora.app_hubs import visible_app_hubs
 h=visible_app_hubs(velora.registry,lambda d:d.name!='PMS Security Incident',lambda r:r.name!='PMS Front Office Exceptions')[0]
 names={d for g in h['groups'] for d in g['doctypes']}; assert 'PMS Security Incident' not in names
 assert 'PMS Cash Session Review' in names
 widgets={x['id'] for x in h['overview']};assert {'appointment-records','booking-calendar','booking-forecast'}<=widgets and 'front-office-exceptions' not in widgets
