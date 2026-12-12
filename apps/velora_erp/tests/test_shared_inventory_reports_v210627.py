from datetime import date, timedelta
from io import BytesIO
import pytest
import velora
from velora import new_doc, db
from velora.permissions import session_as, Session
from velora.reporting.runner import run_report
from velora.reporting.service import export_report
from openpyxl import load_workbook
from test_inventory_v012 import setup_inventory, approve_and_submit
from test_document_flow import MAKER


def test_posted_stock_movement_summary_and_balance(tmp_path):
    item, warehouse, *_=setup_inventory(tmp_path)
    try:
        for quantity in (10, 8):
            with session_as(MAKER):
                d=new_doc("Stock Reconciliation", posting_date=date.today(), warehouse=warehouse.name,
                          remarks="Physical count",items=[{"item_code":item.name,"physical_qty":quantity,"proposed_rate":100}]).insert(ignore_permissions=True)
            approve_and_submit(d)
        result=run_report("Stock Movement Summary",{"item_code":item.name,"warehouse":warehouse.name}).to_dict()
        row=result["rows"][0]["values"]
        assert row["in_qty"]==10 and row["out_qty"]==2 and row["net_qty"]==8 and row["net_value"]==800
        balance=run_report("Stock Balance",{"item_code":item.name}).to_dict()["rows"][0]["values"]
        assert balance["qty"]==8 and balance["stock_value"]==800
        ledger_rows=run_report("Stock Ledger",{"item_code":item.name}).to_dict()["rows"]
        assert len(ledger_rows)==2
        assert ledger_rows[0]["links"]["item_code"]=={"doctype":"Inventory Item","name":item.name}
        assert ledger_rows[0]["links"]["warehouse"]=={"doctype":"Warehouse","name":warehouse.name}
        assert ledger_rows[0]["links"]["voucher_no"]["name"]==ledger_rows[0]["values"]["voucher_no"]
        data,name=export_report("Stock Movement Summary",{});assert name.endswith(".xlsx") and load_workbook(BytesIO(data)).sheetnames
        for name in ("Stock Movement Summary", "Stock Ledger", "Stock Balance", "Stock Availability", "Stock Ageing", "Batch Expiry", "Goods in Transit", "Reorder Status"):
            assert run_report(name, {}).columns
            content, filename=export_report(name, {})
            assert filename.endswith(".xlsx") and load_workbook(BytesIO(content)).sheetnames
        ages=run_report("Stock Ageing", {"item_code":item.name, "as_of":date.today()}).to_dict()["rows"]
        assert ages[0]["values"]["on_hand"]==8 and ages[0]["values"]["age_0_30"]==8
        assert not run_report("Stock Ageing", {"as_of":date.today()-timedelta(days=1)}).to_dict()["rows"]
        from velora.db.system import row_policy
        with db.transaction() as c:
            c.execute(row_policy.insert().values(role="Storekeeper",doctype="Stock Ledger Record",permission="read",conditions=[{"field":"warehouse","operator":"eq","value":"NO-ACCESS"}],is_active=True,updated_by="test",updated_on=velora.utils.now_datetime() if hasattr(velora,"utils") and hasattr(velora.utils,"now_datetime") else __import__("datetime").datetime.now()))
        with session_as(Session("store@example.test",frozenset({"Storekeeper"}))):
            assert not run_report("Stock Movement Summary",{}).to_dict()["rows"]
            with pytest.raises(Exception,match="complete ledger"):run_report("Stock Balance",{})
            with pytest.raises(Exception,match="complete ledger"):run_report("Stock Ledger",{})
    finally:velora.shutdown()


def test_pagination_uses_framework_page_size(monkeypatch):
    from contextlib import nullcontext
    from velora_erp.finance.inventory import report_rows as report
    rows=[{"name":str(i)} for i in range(1001)]
    monkeypatch.setattr(report.db,"transaction",lambda:nullcontext())
    monkeypatch.setattr(report,"get_list",lambda *a,limit,offset,**kw:rows[offset:offset+limit])
    assert len(report.visible_movements({},["name"]))==1001
    with pytest.raises(Exception,match="Too many"):report.visible_movements({},["name"],maximum=1000)
