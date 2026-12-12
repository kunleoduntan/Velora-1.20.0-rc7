"""Native coexistence: two industry applications share one ERP customer, not its deposits."""
from datetime import timedelta
import pytest
from velora import new_doc, get_doc, get_list
from velora.exceptions import ValidationError
from test_cash_closure import world, approve, bal, lease, START


def test_cross_application_receipt_claim(world):
    w=world
    if w['mode'] != 'erp':
        from nexestate.cash_closure import need_erp
        with pytest.raises(ValidationError, match='requires VeloraERP'):
            need_erp()
        return
    l=lease(w,landlord=False,deposit=100)
    d=new_doc('Security Deposit',lease=l.name,erp_customer=w['cust'].name,date_received=START,
              deposit_amount=100,payment_method='Bank Transfer',payment_reference='ESTATE-1',bank_account=w['ba'].name).insert().submit()
    rid=get_list('Receipt',filters={'source_doctype':'Security Deposit','source_document':d.name},fields=['name'])[0]['name']
    approve(get_doc('Receipt',rid))
    hotel=new_doc('Hospitality Property',property_code='OWNQA',property_name='Hotel QA',currency='NGN').insert()
    roomtype=new_doc('Room Type',property=hotel.name,type_name='Deluxe',max_guests=2).insert()
    room=new_doc('Room',property=hotel.name,room_type=roomtype.name,room_number='101').insert()
    guest=new_doc('Guest Profile',guest_name='Same ERP customer',erp_customer_reference=w['cust'].name).insert()
    rate=new_doc('Rate Plan',property=hotel.name,room_type=roomtype.name,rate_plan_name='Standard',base_rate=150).insert()
    b=new_doc('Reservation',property=hotel.name,guest=guest.name,arrival_date=START,departure_date=START+timedelta(days=2),reservation_rooms=[dict(room=room.name,rate_plan=rate.name,guests=1)]).insert().submit()
    args=dict(property=hotel.name,reservation=b.name,evidence='QA receipt')
    with pytest.raises(ValidationError,match='belongs to another application'):
        new_doc('PMS Guest Deposit',erp_receipt=rid,**args).insert()
    assert not get_list('PMS Guest Deposit',filters={'erp_receipt':rid},fields=['name'])
    assert bal(w['adv']) == -100
    r=new_doc('Receipt',receipt_date=START,posting_date=START,purpose='Customer Advance',currency='NGN',exchange_rate=1,
              payment_method='Bank Transfer',bank_account=w['ba'].name,lines=[dict(account=w['adv'].name,entry_side='Credit',amount=80,party_type='Customer',party=w['cust'].name)]).insert()
    approve(r)
    dep=new_doc('PMS Guest Deposit',erp_receipt=r.name,**args).insert().submit()
    assert dep.deposit_amount == 80
    assert bal(w['adv']) == -180
    with pytest.raises(ValidationError):
        new_doc('PMS Guest Deposit',erp_receipt=r.name,**args).insert()


def test_missing_erp_guard_blocks_estate_cash(world,monkeypatch):
    if world['mode'] != 'erp':
        pytest.skip('ERP capability test')
    from velora_erp import hooks
    from nexestate.cash_closure import need_erp
    monkeypatch.delattr(hooks,'external_advance_claim_guard')
    with pytest.raises(ValidationError,match='compatible VeloraERP'):
        need_erp()
