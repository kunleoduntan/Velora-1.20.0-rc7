import pytest
from datetime import timedelta
from decimal import Decimal
from velora import new_doc,get_doc,get_list
from velora.exceptions import ValidationError
from velora.reporting.runner import run_report
from test_erp_integration import integrated_hotel
from test_front_office import hotel,book,D
from test_hospitality import current,checkin,submit,charges


def test_taxable_split(integrated_hotel):
    from velora_erp.finance.engine import get_account_balance
    h,ar,revenue,guest=integrated_hotel;current(h);b=book(h);checkin(h,b)
    rate=new_doc('PMS Service Rate',property=h[0],service_name='Laundry',service_category='Laundry',unit_price=100).insert()
    submit('PMS Service Order',property=h[0],reservation=b.name,service_rate=rate.name,service_date=D,quantity=1)
    c=charges(b)[0];corp=new_doc('Customer',customer_code='CORPT',customer_name='Corporate payer',customer_group='PMSCG',customer_type='Company',control_account=ar.name).insert()
    new_doc('Account Group',group_code='PMSTAX',group_name='Tax liabilities',root_type='Liability',is_group=0).insert()
    tax=new_doc('Account',account_code='2200',account_name='Output Tax',account_group='PMSTAX',account_type='TAX_PAYABLE').insert()
    j=new_doc('Tax Jurisdiction',jurisdiction_code='PMSQA',jurisdiction_name='QA jurisdiction',enabled=1).insert()
    new_doc('Tax Rule',rule_code='PMSQA10',rule_name='QA Output tax',tax_type='VAT',jurisdiction=j.name,method='Percentage',rate=10,rounding_precision=2,effective_from=D,tax_account=tax.name).insert().submit()
    kw=dict(property=h[0],reservation=b.name,charge_reference=c['name'],corporate_customer=corp.name,authorization_reference='QA',authorization_evidence='Signed',erp_revenue_account=revenue.name,invoice_date=D,due_date=D,tax_review_reason='QA rule',tax_treatment='ERP Tax Rule')
    with pytest.raises(ValidationError,match='approved ERP tax rule'):new_doc('PMS Split Billing',**kw,guest_amount=35,tax_code='UNKNOWN').insert()
    with pytest.raises(ValidationError,match='rounding'):new_doc('PMS Split Billing',**kw,guest_amount=Decimal('35.05'),tax_code='PMSQA10').insert()
    s=submit('PMS Split Billing',**kw,guest_amount=35,tax_code='PMSQA10');assert s.guest_tax==Decimal('3.5') and s.corporate_tax==Decimal('6.5')
    invs=get_list('Sales Invoice',filters={'source_doctype':s.doctype,'source_document':s.name},fields=['name','party','grand_total']);assert {i['party']:i['grand_total'] for i in invs}=={guest.name:Decimal('38.5'),corp.name:Decimal('71.5')}
    for i in invs:get_doc('Sales Invoice',i['name']).submit()
    assert get_account_balance(ar.name)==110 and get_account_balance(revenue.name)==-100 and get_account_balance(tax.name)==-10
    r=run_report('PMS Split Billing Reconciliation',{'property':h[0]});assert sum(x.values['outstanding'] for x in r.rows)==110 and sum(x.values['tax'] for x in r.rows)==10
    cash=new_doc('Account',account_code='1000',account_name='Hotel Cash',account_group='PMSASSET',account_type='BANK',is_control_account=1,control_account_type='Bank').insert()
    inv=next(x for x in invs if x['party']==corp.name)
    rec=submit('Receipt',receipt_date=D,posting_date=D,purpose='Customer Receipt',currency='NGN',exchange_rate=1,payment_method='Cash',cash_account=cash.name,narration='Corporate payer',lines=[dict(account=ar.name,entry_side='Credit',amount=Decimal('71.50'),party_type='Customer',party=corp.name,invoice_reference=inv['name'],allocation_amount=Decimal('71.50'))])
    check=submit('PMS Cash Receipt Check',property=h[0],reservation=b.name,erp_receipt=rec.name,counted_cash=Decimal('71.50'),count_date=D,evidence='Count')
    assert check.variance==0 and get_account_balance(ar.name)==Decimal('38.50')
    f=dict(property=h[0],from_date=D,to_date=D+timedelta(days=1))
    r=run_report('PMS Revenue Assurance',f).rows;assert len(r)==2 and sum(x.values['net'] for x in r)==100 and sum(x.values['posted'] for x in r)==110 and sum(x.values['outstanding'] for x in r)==Decimal('38.50')
    assert run_report('PMS Receipt Coverage',f).rows[0].values['state']=='Receipt evidence matched'


def test_walkin_billing(integrated_hotel):
    from velora_erp.finance.engine import get_account_balance
    h,ar,revenue,guest=integrated_hotel;current(h)
    table=new_doc('Restaurant Table',property=h[0],table_number='T1',outlet='Main',capacity=4).insert()
    rate=new_doc('PMS Service Rate',property=h[0],service_name='Meal',service_category='Food and Beverage',unit_price=25).insert()
    kw=dict(property=h[0],customer_mode='Walk-in',erp_customer=guest.name,restaurant_table=table.name,order_date=D,guest_count=2,service_mode='Dine In',service_confirmation='Served',items=[dict(service_rate=rate.name,quantity=2)])
    order=new_doc('Restaurant Order',**kw).insert()
    r=run_report('PMS Kitchen Preparation Queue',{'property':h[0],'business_date':D});assert r.rows[0].values['state']=='Awaiting kitchen'
    submit('PMS Kitchen Ticket',property=h[0],restaurant_order=order.name,prepared_date=D,kitchen_station='Hot kitchen',prepared_by='Chef',preparation_notes='Prepared')
    order.submit();assert order.net_amount==50
    assert not get_list('PMS Folio Charge',filters={'property':h[0]})
    f=dict(property=h[0],from_date=D,to_date=D+timedelta(days=1))
    assert run_report('PMS Revenue Assurance',f).rows[0].values['state']=='Unbilled walk-in'
    r=run_report('PMS Kitchen Preparation Queue',{'property':h[0],'business_date':D});assert r.rows[0].values['state']=='Prepared'
    args=dict(property=h[0],restaurant_order=order.name,erp_revenue_account=revenue.name,invoice_date=D,due_date=D,tax_treatment='Reviewed No Tax',tax_review_reason='QA')
    b=submit('PMS Walk-in Billing',**args)
    with pytest.raises(ValidationError):submit('PMS Walk-in Billing',**args)
    inv=get_doc('Sales Invoice',get_list('Sales Invoice',filters={'source_doctype':b.doctype,'source_document':b.name},fields=['name'])[0]['name'])
    inv.lines[0].rate=1
    with pytest.raises(ValidationError):inv.save()
    inv.reload();inv.submit();assert get_account_balance(ar.name)==50 and get_account_balance(revenue.name)==-50
    cash=new_doc('Account',account_code='1000',account_name='Hotel Cash',account_group='PMSASSET',account_type='BANK',is_control_account=1,control_account_type='Bank').insert()
    rec=submit('Receipt',receipt_date=D,posting_date=D,purpose='Customer Receipt',currency='NGN',exchange_rate=1,payment_method='Cash',cash_account=cash.name,narration='Walk-in payment',lines=[dict(account=ar.name,entry_side='Credit',amount=50,party_type='Customer',party=guest.name,invoice_reference=inv.name,allocation_amount=50)])
    r=run_report('PMS Walk-in Billing Reconciliation',{'property':h[0]});assert r.rows[0].values['outstanding']==0 and get_account_balance(cash.name)==50
    with pytest.raises(ValidationError):submit('PMS Cash Receipt Check',property=h[0],erp_receipt=rec.name,counted_cash=48,count_date=D,evidence='Count')
    check=submit('PMS Cash Receipt Check',property=h[0],walkin_order=order.name,erp_receipt=rec.name,counted_cash=48,count_date=D,evidence='Count')
    opening=submit('PMS Till Opening',property=h[0],business_date=D,cashier_reference='Desk',till_reference='W1',opening_float=20,opening_evidence='Counted')
    review=submit('PMS Cash Session Review',property=h[0],business_date=D,cashier_reference='Desk',till_reference='W1',checks=[dict(receipt_check=check.name)],counted_total=48,review_evidence='Counted')
    close=submit('PMS Till Closing',property=h[0],opening=opening.name,receipt_review=review.name,closing_cash=68,closing_evidence='Counted')
    assert close.expected_cash==70 and close.variance==-2 and get_account_balance(cash.name)==50
    r=run_report('PMS Revenue Assurance',f).rows;assert len(r)==1 and r[0].values['net']==50 and r[0].values['outstanding']==0
    r=run_report('PMS Receipt Coverage',f).rows;assert len(r)==1 and r[0].values['variance']==-2 and r[0].values['till_close']==close.name


def test_calendar_matrix(hotel):
    from datetime import timedelta
    from velora.reporting.service import export_report
    h=hotel;current(h);b=book(h)
    args={'property':h[0],'from_date':D,'to_date':D+timedelta(days=2)}
    r=run_report('PMS Booking Calendar Matrix',args);key='d'+D.strftime('%Y%m%d');assert len(r.rows)==len(h[1]);assert any(row.values[key]==b.name and row.links[key]['name']==b.name for row in r.rows)
    assert export_report('PMS Booking Calendar Matrix',args)[0].startswith(b'PK')


def test_mapping_preflight(tmp_path):
    from openpyxl import Workbook
    from pmsone.migration_preflight import inspect_workbook,HEADERS
    path=tmp_path/'map.xlsx';w=Workbook();s=w.active;s.title='Mappings';s.append(HEADERS);s.append(['H1','Room','001','Room','ROOM-1','a'*64,'Reviewed']);w.save(path)
    assert inspect_workbook(path)['passed']
    s.append(['H1','Room','001','Room','ROOM-2','a'*64,'Reviewed']);s.append(['H1','Room','=1+1','Room','ROOM-3','a'*64,'Reviewed']);w.save(path)
    result=inspect_workbook(path);assert not result['passed'] and len(result['issues'])==2
