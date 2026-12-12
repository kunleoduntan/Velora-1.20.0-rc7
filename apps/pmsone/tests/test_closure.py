import pytest
from velora import new_doc,get_doc,get_list,Session,session_as
from velora.exceptions import ValidationError,PermissionDenied
from velora.reporting.runner import run_report
from velora.reporting.service import export_report
from test_front_office import hotel,book,D
from test_hospitality import current,checkin,submit,charges
from test_erp_integration import integrated_hotel

def test_split_billing(integrated_hotel):
 from velora_erp.finance.engine import get_account_balance
 h,ar,revenue,guest=integrated_hotel;current(h);b=book(h);checkin(h,b)
 rate=new_doc('PMS Service Rate',property=h[0],service_name='Service',service_category='Laundry',unit_price=100).insert();submit('PMS Service Order',property=h[0],reservation=b.name,service_rate=rate.name,service_date=D,quantity=1)
 c=charges(b)[0];corp=new_doc('Customer',customer_code='CORP2',customer_name='Corporate payer',customer_group='PMSCG',customer_type='Company',control_account=ar.name).insert()
 kw=dict(property=h[0],reservation=b.name,charge_reference=c['name'],corporate_customer=corp.name,authorization_reference='QA',authorization_evidence='Signed corporate acceptance',erp_revenue_account=revenue.name,invoice_date=D,due_date=D,tax_review_reason='QA no tax')
 with pytest.raises(ValidationError):new_doc('PMS Split Billing',**kw,guest_amount=100).insert()
 s=submit('PMS Split Billing',**kw,guest_amount=35);assert s.corporate_amount==65
 invs=get_list('Sales Invoice',filters={'source_doctype':s.doctype,'source_document':s.name},fields=['name','party','grand_total']);assert {i['party']:i['grand_total'] for i in invs}=={guest.name:35,corp.name:65}
 assert get_account_balance(ar.name)==0
 i=get_doc('Sales Invoice',invs[0]['name']);i.lines[0].rate=1
 with pytest.raises(ValidationError):i.save()
 i.reload();i.source_doctype=None;i.source_document=None
 with pytest.raises(ValidationError):i.save()
 with pytest.raises(ValidationError):new_doc('PMS Billing Request',property=h[0],reservation=b.name,charge_reference=c['name'],erp_revenue_account=revenue.name,invoice_date=D,due_date=D,tax_treatment='Reviewed No Tax',tax_review_reason='QA').insert()
 for i in invs:get_doc('Sales Invoice',i['name']).submit()
 assert get_account_balance(ar.name)==100 and get_account_balance(revenue.name)==-100
 result=run_report('PMS Split Billing Reconciliation',{'property':h[0]});assert sum(r.values['outstanding'] for r in result.rows)==100

def test_till_opening(hotel):
 h=hotel;current(h);kw=dict(property=h[0],business_date=D,cashier_reference='A',till_reference='Till',opening_float=20,opening_evidence='Signed')
 o=submit('PMS Till Opening',**kw)
 with pytest.raises(ValidationError):submit('PMS Till Opening',**kw)
 assert run_report('PMS Till Reconciliation',{'property':h[0]}).rows[0].values['float']==20

def test_guest_resolution(hotel):
 h=hotel;current(h);b=book(h);q=new_doc('PMS Guest Request',property=h[0],reservation=b.name,request_date=D,request_type='Concierge',request_details='Taxi',assigned_to='Desk').insert()
 with session_as(Session('desk',frozenset({'PMSOne Front Desk'}))):
  x=submit('PMS Guest Request Resolution',property=h[0],reservation=b.name,guest_request=q.name,resolution_date=D,resolution_evidence='Taxi arranged')
  assert get_doc('PMS Guest Request',q.name).request_status=='Resolved'
  assert run_report('PMS Guest Resolution Register',{'property':h[0]}).rows[0].values['resolution']==x.name
 with pytest.raises(ValidationError):x.cancel()

def test_property_summary(hotel):
 h=hotel;current(h);b=book(h);checkin(h,b)
 args={'property':h[0]};r=run_report('PMS Property Operations Summary',args);assert {x.values['metric']:x.values['value'] for x in r.rows}['Occupied rooms']==1
 assert export_report('PMS Property Operations Summary',args)[0].startswith(b'PK')

def test_no_receipts_till_and_night_audit(hotel):
 h=hotel;current(h);o=submit('PMS Till Opening',property=h[0],business_date=D,cashier_reference='Desk',till_reference='T1',opening_float=20,opening_evidence='Counted')
 with pytest.raises(ValidationError,match='Close all recorded tills'):submit('Night Audit',property=h[0],business_date=D)
 c=submit('PMS Till Closing',property=h[0],opening=o.name,no_receipts_declared=1,closing_cash=19,closing_evidence='No sales declared, float count reviewed')
 assert c.expected_cash==20 and c.variance==-1
 # Failed submit leaves a draft; retry the existing audit.
 drafts=get_list('Night Audit',filters={'property':h[0]},fields=['name'])
 if drafts:get_doc('Night Audit',drafts[0]['name']).submit()
 else:submit('Night Audit',property=h[0],business_date=D)

def test_offline_evidence_hash(tmp_path):
 from pmsone.evidence import digest_file,verify_file
 f=tmp_path/'source.xlsx';f.write_bytes(b'original');d=digest_file(f)
 assert d['bytes']==8 and verify_file(f,d['sha256']);f.write_bytes(b'changed');assert not verify_file(f,d['sha256'])
 with pytest.raises(ValueError):verify_file(f,'bad')

def test_configured_notification_rule(tmp_path,monkeypatch):
 import velora
 from velora_notify import directory,engine
 class TestDirectory:
  def is_user(self,u):return u=='qa@hotel.test'
  def user_email(self,u):return u if self.is_user(u) else None
  def users_with_role(self,r):return ['qa@hotel.test'] if r=='PMSOne Manager' else []
 velora.init(velora.configure(db_url=f'sqlite:///{tmp_path}/notify.db',apps=['pmsone','velora_notify'],developer_mode=True));velora.migrate();engine.invalidate();monkeypatch.setattr(directory,'get',lambda:TestDirectory())
 try:
  p=new_doc('Hospitality Property',property_code='N1',property_name='Notification test',currency='NGN').insert();new_doc('Hotel Business Date',property=p.name,business_date=D).insert()
  new_doc('Notification Rule',rule_name='QA till opening',ref_doctype='PMS Till Opening',event='Submit',subject='Till opened',message='Review till opening {{ doc.name }}',channels=[dict(channel='In-App')],recipients=[dict(recipient_type='Role',value='PMSOne Manager')]).insert()
  o=submit('PMS Till Opening',property=p.name,business_date=D,cashier_reference='Desk',till_reference='QA',opening_float=0,opening_evidence='Counted')
  logs=get_list('Notification Log',filters={'rule':'QA till opening'},fields=['user','message'],ignore_permissions=True)
  assert len(logs)==1 and logs[0]['user']=='qa@hotel.test' and o.name in logs[0]['message']
 finally:velora.shutdown();engine.invalidate()
