from datetime import timedelta
import pytest
from velora import new_doc,get_doc,get_list,db,Session,session_as
from velora.exceptions import PermissionDenied
from velora.reporting.runner import run_report
from velora.reporting.service import export_report
from test_front_office import hotel,book,D
from test_hospitality import current,checkin,audit,charges,submit
from test_erp_integration import integrated_hotel


def filters(h):return {'property':h[0],'from_date':D,'to_date':D+timedelta(days=1)}

def test_standalone_assurance(hotel):
    h=hotel;current(h);b=book(h);checkin(h,b)
    rate=new_doc('PMS Service Rate',property=h[0],service_name='Laundry',service_category='Laundry',unit_price=25).insert()
    s=submit('PMS Service Order',property=h[0],reservation=b.name,service_rate=rate.name,service_date=D,quantity=2)
    audit(h)
    rs=run_report('PMS Revenue Assurance',filters(h)).rows
    assert len(rs)==2 and sum(x.values['net'] for x in rs)==200
    assert all(x.values['state']=='Unbilled' and x.values['posted'] is None for x in rs)
    assert export_report('PMS Revenue Assurance',filters(h))[0].startswith(b'PK')
    with session_as(Session('auditor',frozenset({'PMSOne Auditor'}))):
        assert len(run_report('PMS Revenue Assurance',filters(h)).rows)==2
    with session_as(Session('front',frozenset({'PMSOne Front Desk'}))):
        with pytest.raises(PermissionDenied):run_report('PMS Revenue Assurance',filters(h))
    assert not run_report('PMS Receipt Coverage',filters(h)).rows
    # Simulate a legacy/import inconsistency directly in the test database; never a product write path.
    from velora.db.tables import get_table
    from sqlalchemy import delete
    with db.transaction() as conn:
        t=get_table('PMS Folio Charge');conn.execute(delete(t).where(t.c.source_reference==s.name))
    rs=run_report('PMS Revenue Assurance',filters(h)).rows
    assert any(x.values['state']=='Operational charge mismatch — investigate' and x.values['net'] is None for x in rs)
    assert sum(x.values['net'] for x in rs if x.values['net'] is not None)==150


def test_receipt_coverage_and_revenue(integrated_hotel):
    from velora_erp.finance.engine import get_account_balance
    h,ar,revenue,customer=integrated_hotel;current(h);b=book(h);checkin(h,b)
    rate=new_doc('PMS Service Rate',property=h[0],service_name='Laundry',service_category='Laundry',unit_price=150).insert()
    submit('PMS Service Order',property=h[0],reservation=b.name,service_rate=rate.name,service_date=D,quantity=1)
    c=charges(b)[0]
    request=submit('PMS Billing Request',property=h[0],reservation=b.name,charge_reference=c['name'],erp_revenue_account=revenue.name,invoice_date=D,due_date=D,tax_treatment='Reviewed No Tax',tax_review_reason='QA')
    inv=get_doc('Sales Invoice',get_list('Sales Invoice',filters={'source_document':request.name,'source_doctype':request.doctype},fields=['name'])[0]['name'])
    r=run_report('PMS Revenue Assurance',filters(h)).rows[0].values;assert r['state']=='Draft invoice' and r['posted'] is None
    inv.submit()
    cash=new_doc('Account',account_code='1000',account_name='Hotel Cash',account_group='PMSASSET',account_type='BANK',is_control_account=1,control_account_type='Bank').insert()
    def receipt(method,amount):
        return submit('Receipt',receipt_date=D,posting_date=D,purpose='Customer Receipt',currency='NGN',exchange_rate=1,payment_method=method,cash_account=cash.name,narration='QA',instrument_reference='QA-'+method,lines=[dict(account=ar.name,entry_side='Credit',amount=amount,party_type='Customer',party=customer.name,invoice_reference=inv.name,allocation_amount=amount)])
    cashrec=receipt('Cash',60);card=receipt('Card',90)
    def coverage():return {r.values['receipt']:r.values for r in run_report('PMS Receipt Coverage',filters(h)).rows}
    rs=coverage();assert len(rs)==2 and all(r['state']=='Missing submitted evidence' for r in rs.values())
    cashcheck=submit('PMS Cash Receipt Check',property=h[0],reservation=b.name,count_date=D,erp_receipt=cashrec.name,counted_cash=60,evidence='QA count')
    submit('PMS Tender Check',property=h[0],reservation=b.name,count_date=D,erp_receipt=card.name,payment_method='Card',confirmed_amount=88,settlement_reference='QA',evidence='QA statement')
    rs=coverage();assert rs[cashrec.name]['state']=='Receipt evidence matched' and rs[card.name]['state']=='Variance — investigate' and rs[card.name]['variance']==-2
    assert rs[cashrec.name]['till_state']=='No visible submitted cash review'
    opening=submit('PMS Till Opening',property=h[0],business_date=D,cashier_reference='Cashier',till_reference='Till 1',opening_float=20,opening_evidence='QA')
    review=submit('PMS Cash Session Review',property=h[0],business_date=D,cashier_reference='Cashier',till_reference='Till 1',checks=[dict(receipt_check=cashcheck.name)],counted_total=60,review_evidence='QA')
    assert coverage()[cashrec.name]['till_state']=='No visible submitted till closing'
    closing=submit('PMS Till Closing',property=h[0],opening=opening.name,receipt_review=review.name,closing_cash=80,closing_evidence='QA')
    assert coverage()[cashrec.name]['till_close']==closing.name and coverage()[cashrec.name]['till_state']=='Linked to submitted till closing'
    assert get_account_balance(ar.name)==0 and get_account_balance(cash.name)==150
    assert run_report('PMS Revenue Assurance',filters(h)).rows[0].values['outstanding']==0
    assert export_report('PMS Receipt Coverage',filters(h))[0].startswith(b'PK')
    with session_as(Session('manager',frozenset({'PMSOne Manager'}))):
        with pytest.raises(PermissionDenied):coverage()
    with session_as(Session('manager',frozenset({'PMSOne Manager','Accountant','Finance Manager'}))):
        assert len(coverage())==2
    card.cancel();assert card.name not in coverage()
    other=new_doc('Hospitality Property',property_code='H2',property_name='Other',currency='NGN').insert()
    assert not run_report('PMS Receipt Coverage',dict(filters(h),property=other.name)).rows
