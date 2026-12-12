from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import pytest
import velora
from velora import db, get_doc, get_list, new_doc
from velora.db.tables import get_table
from velora.exceptions import ValidationError
from energyone.integration_events import _source_payload
from energyone.services.erp_adapter import enqueue_event, process_outbox_record, process_pending
from energyone.services.erp_lifecycle import guard_source_cancellation


def enable_energyone(monkeypatch):
    original = velora.configure
    def configure(**kwargs):
        kwargs['apps'] = [*kwargs['apps'], 'energyone']
        return original(**kwargs)
    monkeypatch.setattr(velora, 'configure', configure)


def source(name):
    # Synthetic measurement isolates finance integration from station configuration.
    with db.transaction() as conn:
        conn.execute(get_table('Meter Reading').insert().values(name=name,docstatus=1,opening_meter=0,closing_meter=100,test_volume=0,volume_dispensed=100))
    doc = get_doc('Meter Reading', name)
    return doc, enqueue_event(doc.doctype, name, 'Forecourt Meter Reading', _source_payload(doc, doc.doctype))['name']


def mappings(target, values):
    for row in get_list('ERP Integration Mapping', fields=['name'], limit=100):
        get_doc('ERP Integration Mapping', row['name']).delete(ignore_permissions=True)
    common = dict(integration_event='Forecourt Meter Reading',source_doctype='Meter Reading',target_doctype=target,source_field='volume_dispensed',is_active=1)
    for key,value in values.items():
        extra = dict(mapping_type='Lookup',lookup_json={'default':value}) if isinstance(value,list) else dict(mapping_type='Constant',constant_value=str(value))
        new_doc('ERP Integration Mapping',mapping_name=target+'-'+key,target_field=key,**common,**extra).insert()


def test_cash_targets_lifecycle_and_retry_selection(tmp_path, monkeypatch):
    from test_cash_transactions import setup_cash
    from velora_erp.finance.engine import get_account_balance
    enable_energyone(monkeypatch)
    a,_,_=setup_cash(tmp_path)
    try:
        for target, amount, purpose, account in [('Receipt', 100,'Other Income','4000'),('Payment', 40,'Expense Payment','5000')]:
            values = dict(posting_date=date.today(),currency='NGN',exchange_rate=1,purpose=purpose,cash_account=a['1000'].name,narration='Integration test',lines=[dict(account=a[account].name,amount=amount)])
            values['receipt_date' if target=='Receipt' else 'payment_date']=date.today()
            if target=='Payment': values['beneficiary']='Test beneficiary'
            mappings(target,values)
            src, q = source('EO-'+target)
            result=process_outbox_record(q); assert result['status']=='Draft Created',result
            doc=get_doc(target,result['target_name']); assert doc.docstatus==0
            with db.transaction():
                with pytest.raises(ValidationError,match='Resolve the active'):
                    guard_source_cancellation(src)
            doc.submit(ignore_permissions=True)
            assert get_doc('ERP Integration Outbox',q).status=='Posted'
            assert get_account_balance(a['1000'].name)==Decimal(str(amount if target=='Receipt' else -amount))
            doc.cancel(ignore_permissions=True)
            assert get_doc('ERP Integration Outbox',q).status=='Target Cancelled'
            assert get_account_balance(a['1000'].name)==0
            amended=new_doc(target,amended_from=doc.name,**values).insert(ignore_permissions=True)
            amended.submit(ignore_permissions=True)
            assert get_doc('ERP Integration Outbox',q).current_target_name==amended.name
            with db.transaction():
                with pytest.raises(ValidationError,match='Resolve the active'):
                    guard_source_cancellation(src)
            amended.cancel(ignore_permissions=True)
            with db.transaction() as conn:
                guard_source_cancellation(src)
                conn.execute(get_table('Meter Reading').update().where(get_table('Meter Reading').c.name==src.name).values(docstatus=2))
            assert get_doc('ERP Integration Outbox',q).status=='Source Cancelled'
            later=new_doc(target,amended_from=amended.name,**values).insert(ignore_permissions=True)
            with pytest.raises(ValidationError,match='source is no longer submitted'):
                later.submit(ignore_permissions=True)
        _, exhausted=source('EO-exhausted'); _, future=source('EO-future'); _, ready=source('EO-ready')
        for q,attempt,when in [(exhausted,8,None),(future,1,datetime.now(timezone.utc)+timedelta(days=1))]:
            get_doc('ERP Integration Outbox',q).update(dict(status='Failed',attempt_count=attempt,next_retry_at=when)).save(ignore_permissions=True)
        result=process_pending(limit=1)
        assert result['processed']==1 and result['results'][0]['name']==ready,result
        item=get_doc('ERP Integration Outbox',ready); assert item.status=='Draft Created'
        get_doc(item.target_doctype,item.target_name).delete(ignore_permissions=True)
        assert get_doc('ERP Integration Outbox',ready).status=='Target Removed'
        assert process_outbox_record(ready)['status']=='Target Removed'
    finally: velora.shutdown()


def test_stock_target_post_and_cancel(tmp_path,monkeypatch):
    from test_inventory_v012 import setup_inventory
    from velora_erp.finance.inventory.ledger import get_stock_balance
    enable_energyone(monkeypatch)
    item,wh,inventory,grni,cogs,gain,loss=setup_inventory(tmp_path)
    try:
        mappings('Stock Entry',dict(stock_entry_type='Material Receipt',posting_date=date.today(),warehouse=wh.name,lines=[dict(item_code=item.name,quantity=5,basic_rate=100)]))
        src,q=source('EO-stock')
        r=process_outbox_record(q); assert r['status']=='Draft Created',r
        doc=get_doc('Stock Entry',r['target_name']); assert get_stock_balance(item.name,wh.name)['qty']==0
        doc.submit(ignore_permissions=True)
        assert get_stock_balance(item.name,wh.name)['qty']==5
        assert get_doc('ERP Integration Outbox',q).status=='Posted'
        doc.cancel(ignore_permissions=True)
        assert get_stock_balance(item.name,wh.name)['qty']==0
        assert get_doc('ERP Integration Outbox',q).status=='Target Cancelled'
    finally:velora.shutdown()


def test_native_meter_event_and_cancel_guard(tmp_path, monkeypatch):
    from test_cash_transactions import setup_cash
    enable_energyone(monkeypatch)
    a,_,_=setup_cash(tmp_path)
    try:
        region=new_doc('Region',region_name='Test Region',region_code='TST').insert()
        station=new_doc('Fuel Station',station_code='TST-ST-01',station_name='Test Station',region=region.name).insert()
        tank=new_doc('Tank',tank_code='TST-T01',fuel_grade='Petrol',capacity=10000,fuel_station=station.name).insert()
        pump=new_doc('Pump',pump_code='TST-P01',fuel_station=station.name).insert()
        nozzle=new_doc('Nozzle',nozzle_code='TST-N01',pump=pump.name,tank=tank.name).insert()
        shift=new_doc('Station Shift',fuel_station=station.name,shift_date=date.today(),shift_label='Morning').insert()
        mappings('General Journal',dict(voucher_date=date.today(),posting_date=date.today(),purpose='General Adjustment',currency='NGN',exchange_rate=1,narration='Native meter test',lines=[dict(account=a['5000'].name,debit=100),dict(account=a['4000'].name,credit=100)]))
        meter=new_doc('Meter Reading',station_shift=shift.name,nozzle=nozzle.name,opening_meter=0,closing_meter=100).insert()
        from energyone.services import erp_adapter
        with monkeypatch.context() as mp:
            def fail(*args,**kwargs): raise ValueError('Queue unavailable')
            mp.setattr(erp_adapter,'enqueue_event',fail)
            with pytest.raises(ValueError,match='Queue unavailable'): meter.submit()
        assert get_doc('Meter Reading',meter.name).docstatus==0
        assert not get_list('ERP Integration Outbox',fields=['name'])
        meter.reload();meter.submit()
        q=get_list('ERP Integration Outbox',filters={'source_name':meter.name},fields=['name'])[0]['name']
        result=process_outbox_record(q);assert result['status']=='Draft Created',result
        with pytest.raises(ValidationError,match='Resolve the active'): meter.cancel()
        gj=get_doc('General Journal',result['target_name']);gj.submit()
        assert get_doc('ERP Integration Outbox',q).status=='Posted'
        gj.cancel();meter.reload();meter.cancel()
        assert get_doc('ERP Integration Outbox',q).status=='Source Cancelled'
        assert get_doc('Nozzle',nozzle.name).last_closing_meter==0
    finally:velora.shutdown()


def test_native_script_delivery_combined_apps(tmp_path):
    from velora.meta.registry import registry
    from velora.api import create_app
    from fastapi.testclient import TestClient
    from pathlib import Path
    velora.init(velora.configure(db_url='sqlite:///'+str(tmp_path/'scripts.db'),apps=['velora_erp','velora_projectone','velora_admin','velora_governance','velora_notify','velora_search','energyone'],developer_mode=True))
    try:
        velora.migrate()
        client=TestClient(create_app(auto_init=False))
        headers={'X-Velora-User':'Administrator','X-Velora-Roles':'System Manager'}
        counts={}
        assert len(registry.all()) >= 782
        for m in registry.all():
            if not m.directory or not m.source:continue
            for kind,suffix in [('form','.js'),('list','_list.js')]:
                path=m.directory/(Path(m.source).stem+suffix)
                if not path.is_file():continue
                r=client.get('/api/client_script/'+m.name,params={'kind':kind},headers=headers)
                assert r.status_code==200,(m.name,r.text)
                assert path.read_text() in r.text,m.name
                assert "no-store" in r.headers["Cache-Control"]
                counts[(m.app,kind)]=counts.get((m.app,kind),0)+1
        print('Native script deliveries:',counts)
        assert sum(v for (a,k),v in counts.items() if k=='form') >= 89
        assert sum(v for (a,k),v in counts.items() if k=='list') >= 14
        assert all(counts.get((app,'form'),0)>0 for app in ['velora_erp','velora_projectone','velora_admin','velora_governance','energyone'])
        from velora.app_runtime import inspect_app_extensions
        assets=inspect_app_extensions('velora_projectone')['frontend_assets']
        assert len(assets)==3
        assert {a['path'] for a in assets if a['path'].endswith('.css')} == {'frontend/projectone.css'}
        components=[a for a in assets if a['path'].endswith('_component.js')]
        assert len(components)==2
        import hashlib
        for asset in assets:
            response=client.get('/api/app-assets/velora_projectone/'+asset['path'],headers=headers)
            assert response.status_code == 200
            assert hashlib.sha256(response.content).hexdigest() == asset['sha256']
            assert "no-store" in response.headers["Cache-Control"]
        retired=client.get('/api/app-assets/velora_projectone/frontend/projectone-dashboards.js',headers=headers)
        assert retired.status_code==422, retired.text
        assert "not declared" in retired.json()["message"]
        guide=client.get('/guide/velora_governance',headers=headers)
        assert guide.status_code==200
        assert 'text/html' in guide.headers['content-type']
    finally:velora.shutdown()
