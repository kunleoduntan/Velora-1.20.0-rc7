"""Native integration tests for the 0.88.8 closure candidate."""
from datetime import date
import json
import pytest
import velora
from velora import new_doc, get_doc, get_list, db
from velora.db.tables import get_table
from velora.meta.registry import Registry
from velora.exceptions import ValidationError
from energyone.services.erp_adapter import enqueue_event, process_outbox_record, validate_live_mapping
from energyone.integration_events import _source_payload


def test_combined_metadata_and_native_links():
    r=Registry();r.load(['velora_erp','velora_projectone','velora_admin','velora_governance','velora_notify','velora_search','energyone'])
    assert r._doctypes['Maintenance Request'].app=='velora_admin'
    assert r._doctypes['Operational Maintenance Request'].app=='energyone'
    assert r._doctypes['Employee'].app=='velora_erp'
    for m in r._doctypes.values():
        if m.app!='energyone':continue
        for f in m.fields:
            if f.fetch_from:
                link,target=f.fetch_from.split('.')
                assert r._doctypes[m.get_field(link).options].get_field(target)


def test_outbox_real_erp_draft_and_duplicate_safety(tmp_path,monkeypatch):
    # Reuse established ERP populated chart-of-accounts fixture. Synthetic operational
    # record is inserted directly solely to isolate the worker from forecourt setup.
    from test_cash_transactions import setup_cash
    original=velora.configure
    def configure(**kwargs):
        kwargs['apps']=[*kwargs['apps'],'energyone']
        return original(**kwargs)
    monkeypatch.setattr(velora,'configure',configure)
    a,c,s=setup_cash(tmp_path)
    try:
        with db.transaction() as conn:
            conn.execute(get_table('Meter Reading').insert().values(name='EO-M1',docstatus=1,opening_meter=100,closing_meter=200,test_volume=0,volume_dispensed=100))
        source=get_doc('Meter Reading','EO-M1')
        payload=_source_payload(source,'Meter Reading')
        common=dict(integration_event='Forecourt Meter Reading',source_doctype='Meter Reading',target_doctype='General Journal',source_field='volume_dispensed',is_active=1)
        for k,v in {'voucher_date':str(date.today()),'posting_date':str(date.today()),'purpose':'General Adjustment','currency':'NGN','exchange_rate':'1','narration':'Meter fixture'}.items():
            new_doc('ERP Integration Mapping',mapping_name='Map-'+k,target_field=k,mapping_type='Constant',constant_value=v,**common).insert()
        lines=[dict(account=a['5000'].name,debit=100),dict(account=a['4000'].name,credit=100)]
        new_doc('ERP Integration Mapping',mapping_name='Map-lines',target_field='lines',mapping_type='Lookup',lookup_json={'default':lines},**common).insert()
        queued=enqueue_event('Meter Reading',source.name,'Forecourt Meter Reading',payload)
        with db.transaction():
            with pytest.raises(RuntimeError,match='outside an existing transaction'):
                process_outbox_record(queued['name'])
        result=process_outbox_record(queued['name'])
        assert result['status']=='Draft Created',result
        target=get_doc('General Journal',result['target_name'])
        assert target.docstatus==0 and target.total_debit==target.total_credit==100
        assert not get_list('Account Ledger Record',fields=['name'],limit=1,ignore_permissions=True)
        assert process_outbox_record(queued['name'])['target_name']==target.name
        assert len(get_list('General Journal',fields=['name'],limit=5))==1
        # Direct GL and approval-state mapping are forbidden.
        assert not validate_live_mapping({**common,'target_doctype':'Account Ledger Record','target_field':'account'})['valid']
        assert not validate_live_mapping({**common,'target_field':'approval_status'})['valid']
        assert not validate_live_mapping({**common,'target_field':'narration','submit_after_insert':1})['valid']
        # Failure leaves no partially inserted target.
        with db.transaction() as conn:
            conn.execute(get_table('Meter Reading').insert().values(name='EO-M2',docstatus=0,volume_dispensed=100))
        bad=get_doc('Meter Reading','EO-M2')
        q=enqueue_event('Meter Reading',bad.name,'Forecourt Meter Reading',_source_payload(bad,'Meter Reading'))
        result=process_outbox_record(q['name']);assert result['status']=='Failed'
        assert get_doc('ERP Integration Outbox',q['name']).attempt_count==1
        assert len(get_list('General Journal',fields=['name'],limit=5))==1
        assert process_outbox_record(q['name'])['message']=='Retry not eligible.'
    finally:velora.shutdown()


def test_legacy_schema_guard(tmp_path):
    velora.init(velora.configure(db_url='sqlite:///'+str(tmp_path/'legacy.db'),apps=['velora_erp','velora_projectone','velora_admin','energyone']))
    try:
        from sqlalchemy import text
        from energyone.migration_guard import check_legacy_maintenance_schema
        with db.transaction() as conn:
            conn.execute(text('CREATE TABLE tab_maintenance_request (name text, operational_facility text, equipment_reference text, problem_description text)'))
        with pytest.raises(ValidationError,match='Legacy EnergyOne'):check_legacy_maintenance_schema()
        with pytest.raises(ValidationError,match='Legacy EnergyOne'):velora.migrate()
    finally:velora.shutdown()
