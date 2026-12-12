from datetime import timedelta
from io import BytesIO
import pytest
from openpyxl import load_workbook
from velora import new_doc
from velora.reporting.runner import run_report
from velora.reporting.service import export_report
from velora.meta.registry import registry
from carematrix import hub,ledger,settlement
from tests.test_standalone_batches import standalone_site,patient,invoice,payment,T
from tests.conftest import as_user

def test_standalone_hub_and_reports(standalone_site):
    p=patient();inv=invoice(p,100);payment(p,60,'Invoice Payment',inv.name)
    shortcuts={x['doctype'] for s in hub.get_hub()['sections'] for x in s['shortcuts']}
    assert {'CareMatrix Financial Event','CareMatrix Stock Batch','CareMatrix Stock Issue'} <= shortcuts
    assert 'Sales Invoice' not in shortcuts
    from velora.application_workspaces import listing, execute
    from carematrix.workspaces import ensure_workspaces
    workspaces=[r for r in listing() if r['name'].startswith('CareMatrix — ')]
    assert len(workspaces)==15
    assert ensure_workspaces()==[]
    for w in workspaces: assert execute(w['id'])
    names=[r.name for r in registry.reports() if r.name.startswith('CareMatrix ')]
    assert len(names)==17
    for name in names:
        filters={} if name=='CareMatrix Stock Valuation' else {'from_date':T,'to_date':T}
        assert run_report(name,filters).columns
        data,filename=export_report(name,filters); assert filename.endswith('.xlsx'); assert load_workbook(BytesIO(data)).sheetnames
    rows=run_report('CareMatrix Financial Event Reconciliation',{}).to_dict()['rows']
    assert {r['values']['group']:r['values']['amount'] for r in rows}=={'Invoice':100,'Receipt':60}
    with as_user('nobody@example.test','Nobody'):
        with pytest.raises(Exception):run_report('CareMatrix Financial Event Reconciliation',{})
        with pytest.raises(Exception):export_report('CareMatrix Financial Event Reconciliation',{})
    with pytest.raises(Exception,match='From date'):run_report('CareMatrix Invoice Activity',{'from_date':T,'to_date':T-timedelta(days=1)})

def test_settlement_reference_control(standalone_site):
    p=patient();inv=invoice(p,100)
    source=('Patient Invoice',inv.name)
    ledger.receive(customer=inv.customer,amount=20,method='Cash',on=T,reference='ADVICE-1',invoice=inv.sales_invoice,source=source)
    with pytest.raises(Exception,match='already recorded'): settlement.require_new_reference(source,'ADVICE-1')
    assert ledger.outstanding(inv.sales_invoice)==80
    assert settlement.deduction_account('wht_receivable_account','Withholding tax receivable')=='Withholding tax receivable'
    with pytest.raises(Exception,match='requires ERP approval'):settlement.require_posted('draft',False)

def test_hmo_capitation_eligibility_and_settlement(standalone_site):
    p=patient()
    h=new_doc('Healthcare Insurance Company',insurance_company_name='Test HMO',pays_capitation=1,capitation_rate=100,capitated_categories=[{'kind':'Consultation'}]).insert(ignore_permissions=True)
    policy=new_doc('Health Insurance Policy',policy_number='P1',patient=p.name,insurance_company=h.name,policy_type='HMO',start_date=T-timedelta(days=30),expiry_date=T+timedelta(days=60),coverage_percentage=100,is_our_facility_pcp=1).insert(ignore_permissions=True);policy.submit(ignore_permissions=True)
    run=new_doc('HMO Capitation Run',hmo=h.name,month=T,rate_per_life=100,lives=[{'health_insurance_policy':policy.name,'included':1}]).insert(ignore_permissions=True);run.submit(ignore_permissions=True);run.reload()
    assert ledger.outstanding(run.sales_invoice)==100
    result=run.record_receipt(60,'ADV-1',withholding_tax=10,mode_of_payment='Cash');assert result['outstanding']==30
    with pytest.raises(Exception,match='already recorded'):run.record_receipt(10,'ADV-1',mode_of_payment='Cash')
    with pytest.raises(Exception,match='negative'):run.record_receipt(10,'ADV-2',withholding_tax=-2,mode_of_payment='Cash')
    r=new_doc('HMO Remittance',hmo=h.name,remittance_date=T,payment_reference='ADV-3',mode_of_payment='Cash',amount_received=30,items=[{'item_type':'Capitation','capitation_run':run.name,'amount_paid':30}]).insert(ignore_permissions=True);r.submit(ignore_permissions=True)
    assert ledger.outstanding(run.sales_invoice)==0
    r.reload();r.cancel(ignore_permissions=True);run.reload()
    assert ledger.outstanding(run.sales_invoice)==30 and float(run.amount_outstanding)==30
