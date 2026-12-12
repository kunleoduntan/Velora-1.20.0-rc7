"""Populate a depreciation run by category/location, in batches, and the automatic scheduled run."""
from datetime import date, timedelta
import velora
from velora import get_doc, get_list, new_doc
from velora.permissions import session_as
from test_finance_operations_v025_integration import setup_ops, approve_submit, MAKER


def _assets(tmp_path, n=3):
    accounts, supplier, category = setup_ops(tmp_path)
    with session_as(MAKER):
        req = new_doc("Fixed Asset Request", request_date=date.today(), purpose="Fleet", items=[{"description": "Item", "asset_category": category.name, "quantity": 1, "estimated_unit_cost": 1200}]).insert()
    approve_submit(req)
    with session_as(MAKER):
        purchase = new_doc("Fixed Asset Purchase", purchase_date=date.today(), request_reference=req.name, purchase_type="Supplier Credit", supplier=supplier.name,
                           supplier_payable_account=accounts["2100"].name, currency="NGN", exchange_rate=1,
                           items=[{"asset_name": f"Laptop {i}", "asset_category": category.name, "quantity": 1, "unit_cost": 1200, "asset_account": accounts["1500"].name, "useful_life_months": 12, "residual_value": 0} for i in range(n)]).insert()
    purchase = approve_submit(purchase)
    names = [a["name"] for a in get_list("Fixed Asset", fields=["name"], limit=100, ignore_permissions=True)]
    return names


def test_eligible_filters_batches_and_reports_what_is_taken(tmp_path):
    names = _assets(tmp_path)
    try:
        from velora_erp.finance import depreciation_populate as dp
        assert len(names) == 3
        first = get_doc("Fixed Asset", names[0], ignore_permissions=True)
        first.location = "Lagos"; first.save(ignore_permissions=True)
        start = str(get_doc("Fixed Asset", names[0], ignore_permissions=True).depreciation_start_date or date.today())[:10]
        end = (date.fromisoformat(start) + timedelta(days=29)).isoformat()
        every = dp.eligible(None, start, end, {})
        assert every["count"] == 3 and every["categories"][0]["count"] == 3 and len(every["preview"]) == 3
        assert dp.eligible(None, start, end, {"location": "Lagos"})["count"] == 1
        made = dp.create_runs(None, start, end, end, {}, batch_size=2)
        assert len(made["runs"]) == 2 and made["assets"] == 3 and not made["failed"]
        assert sorted(len(get_doc("Fixed Asset Depreciation Run", r, ignore_permissions=True).lines) for r in made["runs"]) == [1, 2]
        again = dp.eligible(None, start, end, {})
        assert again["count"] == 0 and again["skipped"].get("Already in another run for this period") == 3
    finally:
        velora.shutdown()


def test_scheduled_run_drafts_every_finished_month_once_and_only_when_switched_on(tmp_path):
    names = _assets(tmp_path)
    try:
        from velora_erp.finance import depreciation_populate as dp
        book = get_list("Fixed Asset Depreciation Book", filters={"is_default": 1, "disabled": 0}, fields=["name"], limit=1, ignore_permissions=True)[0]["name"]
        origin = date.fromisoformat(str(get_doc("Fixed Asset", names[0], ignore_permissions=True).depreciation_start_date or date.today())[:10])
        later = date(origin.year + (origin.month // 12), origin.month % 12 + 1, 1) + timedelta(days=40)
        assert dp.run_scheduled_depreciation(today=later) == 0                           # switched off: nothing happens
        b = get_doc("Fixed Asset Depreciation Book", book, ignore_permissions=True)
        b.auto_depreciation = 1; b.auto_depreciation_batch_size = 2; b.save(ignore_permissions=True)
        assert dp.run_scheduled_depreciation(today=later) == 2                           # 3 assets, 2 per run
        runs = get_list("Fixed Asset Depreciation Run", fields=["name", "docstatus", "approval_status"], limit=50, ignore_permissions=True)
        assert len(runs) == 2 and all(r["docstatus"] == 0 for r in runs)   # drafts only: nothing is submitted or posted
        assert dp.run_scheduled_depreciation(today=later) == 0                           # idempotent
    finally:
        velora.shutdown()


def test_budget_currency_can_be_chosen_and_is_converted_for_control(tmp_path):
    names = _assets(tmp_path, 1)
    try:
        from velora_erp.finance.budget_control import effective_lines
        import pytest
        from velora.exceptions import ValidationError
        fy = get_list("Financial Year", fields=["name", "start_date"], limit=1, ignore_permissions=True)[0]
        base = get_list("Finance Settings", fields=["base_currency"], limit=1, ignore_permissions=True)[0]["base_currency"]
        other = next((c["name"] for c in get_list("Currency", fields=["name"], limit=50, ignore_permissions=True) if c["name"] != base), None)
        assert other, "needs a second currency"
        acct = get_list("Account", filters=[["root_type", "=", "Expense"], ["is_group", "=", 0]], fields=["name"], limit=1, ignore_permissions=True)[0]["name"]
        y = date.fromisoformat(str(fy["start_date"])[:10])
        line = {"account": acct, "period_start": y, "period_end": y.replace(day=28) + timedelta(days=4) - timedelta(days=(y.replace(day=28) + timedelta(days=4)).day), "budget_amount": 100}
        with pytest.raises(ValidationError, match="exchange rate"):
            new_doc("Financial Budget", budget_name="USD plan", financial_year=fy["name"], currency=other, exchange_rate=0, lines=[line]).insert(ignore_permissions=True)
        b = new_doc("Financial Budget", budget_name="USD plan", financial_year=fy["name"], currency=other, exchange_rate=1500, lines=[line]).insert(ignore_permissions=True)
        assert b.currency == other and sum(l["amount"] for l in effective_lines(b.name)) == 150000
    finally:
        velora.shutdown()
