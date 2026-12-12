from datetime import timedelta
from io import BytesIO
import pytest
from velora import new_doc,get_doc
from velora.reporting.runner import run_report
from velora.reporting.service import export_report
from openpyxl import load_workbook
from carematrix import host,standalone_stock as stock,ledger
from tests.test_standalone_batches import standalone_site,patient,T
from tests.conftest import as_user

def batch():
    new_doc('Dosage Form',dosage_form_name='Tablet',form_type='Solid').insert(ignore_permissions=True)
    med=new_doc('Healthcare Medication',medication_code='MOV-1',medication_name='Stock movement test',generic_name='Test',strength='100 mg',dosage_form='Tablet',medication_category='Other',selling_price=10).insert(ignore_permissions=True)
    b=new_doc('CareMatrix Stock Batch',medication=med.name,warehouse='Main',batch_number='LOT-1',expiry_date=T+timedelta(days=30),receipt_date=T,received_quantity=10,unit_cost=4,supplier_reference='GRN-1').insert(ignore_permissions=True);b.submit(ignore_permissions=True);return b

def move(b,qty,ref,kind='Transfer',dest='Ward'):
    m=new_doc('CareMatrix Stock Movement',movement_type=kind,source_batch=b.name,movement_date=T,quantity=qty,destination_warehouse=dest,external_reference=ref,reason='Documented movement').insert(ignore_permissions=True);m.submit(ignore_permissions=True);m.reload();return m

def test_transfer_supplier_return_and_valuation(standalone_site):
    b=batch(); m=move(b,4,'TR-1'); assert stock.remaining(b.name)==6
    target=get_doc(stock.BATCH,m.destination_batch);assert target.source_movement==m.name and target.batch_number==b.batch_number and target.unit_cost==b.unit_cost and stock.remaining(target.name)==4
    with pytest.raises(Exception,match='Duplicate'):move(b,1,'TR-1')
    with pytest.raises(Exception,match='insufficient'):move(b,7,'TR-2')
    with pytest.raises(Exception,match='stock movement'):target.cancel(ignore_permissions=True)
    r=move(b,2,'RET-1','Supplier Return',None);assert stock.remaining(b.name)==4
    rows=run_report('CareMatrix Stock Valuation',{}).to_dict()['rows']; assert sum(x['values']['value'] for x in rows)==32
    data,name=export_report('CareMatrix Stock Valuation',{});assert name.endswith('.xlsx') and load_workbook(BytesIO(data)).sheetnames
    with as_user('unknown@x.test','Nobody'):
        with pytest.raises(Exception):run_report('CareMatrix Stock Valuation',{})
    # The transfer cannot be reversed if the destination has already been consumed.
    g=stock.issue(None,'Ward',[dict(item_code=b.medication,batch=target.name,quantity=1)],'ward-use','Test usage')
    with pytest.raises(Exception,match='Reverse stock issues|used by submitted'):m.cancel(ignore_permissions=True)
    assert stock.remaining(b.name)==4 and stock.remaining(target.name)==3
    stock.reverse(g);m.reload();m.cancel(ignore_permissions=True);assert stock.remaining(b.name)==8 and stock.remaining(target.name)==0
    r.reload();r.cancel(ignore_permissions=True);assert stock.remaining(b.name)==10

def test_backend_history_blocks_uninstalled_erp(standalone_site):
    p=patient()
    from tests.test_standalone_batches import invoice
    inv=invoice(p,100)
    host.db.set_value('Patient Invoice',inv.name,'sales_invoice','ERP-HISTORICAL')
    with pytest.raises(Exception,match='require reconciliation'):ledger.integrated()


def test_folio_grant_respects_patient_row_policy(standalone_site):
    from carematrix.utils import folio
    from velora import db
    from velora.db.system import row_policy
    p=patient()
    with db.transaction() as c:
        c.execute(row_policy.insert().values(role='Doctor',doctype='Healthcare Patient',permission='read',conditions=[{'field':'name','operator':'eq','value':'NO-ACCESS'}],is_active=True,updated_by='test',updated_on=host.now_datetime()))
    with as_user('doc@example.test','Doctor'):
        with pytest.raises(Exception,match='permission'):folio.request_access(p.name,'Reason to view patient','Folio')
        with pytest.raises(Exception,match='permission'):folio.can_open(p.name)
    assert not host.db.exists('Folio Access',{'patient':p.name,'user':'doc@example.test'})
