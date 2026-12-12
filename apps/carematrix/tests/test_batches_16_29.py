from datetime import timedelta
import pytest
from velora import new_doc, get_doc
from velora.reporting.runner import run_report
from carematrix import hub, inventory_navigation as nav, standalone_stock as stock
from carematrix.utils import stock as pharmacy
from tests.test_standalone_batches import standalone_site, T
from tests.test_batches_11_15 import batch
from tests.conftest import as_user


def test_standalone_provider_and_pharmacy_views(standalone_site):
    b=batch()
    info=hub.get_hub(0)["inventory"]
    assert info["backend"]=="Standalone" and "CareMatrix Stock Movement" in info["documents"]
    assert "Stock Ledger" not in info["reports"]
    m=get_doc("Healthcare Medication",b.medication);m.reorder_level=10;m.save(ignore_permissions=True)
    assert pharmacy.stock_summary("Main")[0]["quantity"]==10
    assert pharmacy.low_stock("Main")[0]["on_hand"]==10
    assert pharmacy.expiry_alerts(31,"Main")[0]["batch"]==b.name
    with as_user("nobody@example.test","Nobody"):
        assert nav.inventory_links()["documents"]==[]
        with pytest.raises(Exception):pharmacy.stock_summary()


def test_erp_provider_reuses_native_routes_and_rejects_local_receipt(env):
    info=hub.get_hub(0)["inventory"]
    assert info["backend"]=="ERP"
    assert {"Stock Entry","Stock Transfer","Stock Reconciliation","Purchase Receipt"} <= set(info["documents"])
    assert {"Stock Movement Summary","Stock Ledger","Stock Balance","Batch Expiry"} <= set(info["reports"])
    shortcuts={x["doctype"] for s in hub.get_hub(0)["sections"] for x in s["shortcuts"]}
    assert "CareMatrix Stock Batch" not in shortcuts and "Stock Entry" in shortcuts
    from velora.application_workspaces import listing
    ws=next(r for r in listing() if r["name"]=="CareMatrix — ERP Inventory and Procurement")
    assert any(w.get("route")=="#/report/Stock Movement Summary" for w in ws["layout"])
    with pytest.raises(Exception,match="ERP inventory"):batch()
    with pytest.raises(Exception,match="owned by VeloraERP"):run_report("CareMatrix Stock Valuation",{})
    assert pharmacy.expiry_alerts()==[]
    assert run_report("Stock Movement Summary",{}).columns
    with as_user("nobody@example.test","Nobody"):
        assert nav.inventory_links()["reports"]==[]
        with pytest.raises(Exception):run_report("Stock Movement Summary",{})
