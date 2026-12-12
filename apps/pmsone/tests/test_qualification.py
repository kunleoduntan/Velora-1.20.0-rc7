from decimal import Decimal
import pytest
from velora import new_doc,get_doc,get_list,Session,session_as
from velora.exceptions import ValidationError
from velora.reporting.runner import run_report
from test_erp_integration import integrated_hotel
from test_front_office import hotel,book,D
from test_hospitality import current,checkin,audit,charges,submit


def folio(h,b):
    return run_report('PMS Guest Folio Settlement',{'property':h[0],'reservation':b.name})


def test_folio_standalone(hotel):
    h=hotel;current(h);b=book(h);checkin(h,b);audit(h)
    r=folio(h,b);assert len(r.rows)==1 and r.rows[0].values['state']=='Unbilled' and r.rows[0].values['posted'] is None
    from velora.reporting.service import export_report
    assert export_report('PMS Guest Folio Settlement',{'property':h[0],'reservation':b.name})[0].startswith(b'PK')
    p=new_doc('Hospitality Property',property_code='H2',property_name='Other',currency='NGN').insert()
    with pytest.raises(ValidationError):run_report('PMS Guest Folio Settlement',{'property':p.name,'reservation':b.name})


def test_native_invoice_reissue_and_folio(integrated_hotel):
    from velora_erp.finance.engine import get_account_balance
    h,ar,revenue,guest=integrated_hotel;current(h);b=book(h);checkin(h,b);audit(h);c=charges(b)[0]
    request=submit('PMS Billing Request',property=h[0],reservation=b.name,charge_reference=c['name'],erp_revenue_account=revenue.name,invoice_date=D,due_date=D,tax_treatment='Reviewed No Tax',tax_review_reason='QA no-tax scenario')
    args=dict(party=guest.name,currency='NGN',exchange_rate=1,invoice_date=D,posting_date=D,due_date=D,source_doctype=request.doctype,source_document=request.name,party_reference=c['name'],narration=c['description'],lines=[dict(account=revenue.name,description=c['description'],amount=150,quantity=1,rate=150)])
    inv=get_doc('Sales Invoice',get_list('Sales Invoice',filters={'source_doctype':request.doctype,'source_document':request.name},fields=['name'])[0]['name'])
    assert folio(h,b).rows[0].values['state']=='Draft invoice'
    inv.amount_settled=150
    with pytest.raises(ValidationError,match='existing posting or settlement'):inv.save()
    inv.reload();inv.submit();assert folio(h,b).rows[0].values['outstanding']==150
    with session_as(Session('front',frozenset({'PMSOne Front Desk'}))):
        row=folio(h,b).rows[0].values;assert row['state']=='Restricted or incomplete' and row['posted'] is None and row['invoice'] is None
    inv.cancel(reason='QA cancellation for exact reissue');assert get_account_balance(revenue.name)==0 and get_account_balance(ar.name)==0
    assert folio(h,b).rows[0].values['state']=='Cancelled — review amendment'
    with pytest.raises(ValidationError,match='native Amend'):new_doc('Sales Invoice',**args).insert()
    with session_as(Session('manager',frozenset({'PMSOne Manager'}))):
        from velora.exceptions import PermissionDenied
        with pytest.raises(PermissionDenied):submit('PMS Invoice Reissue',property=h[0],original_invoice=inv.name,reason='QA')
    # A failed creation by a restricted operator leaves no submitted request.
    for r in get_list('PMS Invoice Reissue',filters={'original_invoice':inv.name},fields=['name']):get_doc('PMS Invoice Reissue',r['name']).delete()
    with session_as(Session('maker',frozenset({'PMSOne Manager','Accountant','Finance Manager'}))):
        submit('PMS Invoice Reissue',property=h[0],original_invoice=inv.name,reason='QA exact reissue')
    replacement=get_doc('Sales Invoice',get_list('Sales Invoice',filters={'amended_from':inv.name},fields=['name'])[0]['name']);assert replacement.docstatus==0 and replacement.amended_from==inv.name and not replacement.posting_batch and replacement.amount_settled==0
    replacement.submit();assert get_account_balance(revenue.name)==-150 and get_account_balance(ar.name)==150
    assert folio(h,b).rows[0].values['invoice']==replacement.name
    cash=new_doc('Account',account_code='1000',account_name='Hotel Cash',account_group='PMSASSET',account_type='BANK',is_control_account=1,control_account_type='Bank').insert()
    submit('Receipt',receipt_date=D,posting_date=D,purpose='Customer Receipt',currency='NGN',exchange_rate=1,payment_method='Cash',cash_account=cash.name,narration='QA partial',lines=[dict(account=ar.name,entry_side='Credit',amount=60,party_type='Customer',party=guest.name,invoice_reference=replacement.name,allocation_amount=60)])
    row=folio(h,b).rows[0].values;assert row['posted']==150 and row['settled']==60 and row['outstanding']==90


def test_split_folio_no_duplicate_charge(integrated_hotel):
    h,ar,revenue,guest=integrated_hotel;current(h);b=book(h);checkin(h,b);audit(h);c=charges(b)[0]
    corporate=new_doc('Customer',customer_code='PMS-OTHER',customer_name='Other corporate',customer_group='PMSCG',customer_type='Company',control_account=ar.name).insert()
    s=submit('PMS Split Billing',property=h[0],reservation=b.name,charge_reference=c['name'],corporate_customer=corporate.name,authorization_reference='QA',authorization_evidence='Signed',erp_revenue_account=revenue.name,invoice_date=D,due_date=D,tax_review_reason='QA',guest_amount=50,tax_treatment='Reviewed No Tax')
    rs=folio(h,b).rows;assert len(rs)==2 and sum(r.values['net'] for r in rs)==150 and all(r.values['posted'] is None for r in rs)
    for i in get_list('Sales Invoice',filters={'source_doctype':s.doctype,'source_document':s.name},fields=['name']):get_doc('Sales Invoice',i['name']).submit()
    rs=folio(h,b).rows;assert sum(r.values['posted'] for r in rs)==150 and sum(r.values['outstanding'] for r in rs)==150
    with session_as(Session('front',frozenset({'PMSOne Front Desk'}))):
        rs=folio(h,b).rows;assert all(r.values['invoice'] is None and r.values['outstanding'] is None for r in rs)
