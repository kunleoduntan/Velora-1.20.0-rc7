"""Regressions found by the RC7 audit."""
from datetime import timedelta
from decimal import Decimal

from velora import get_doc, new_doc
from velora.permissions import session_as
from test_finance_operations_v025_integration import setup_ops, approve_submit, MAKER

D = lambda v: Decimal(str(v or 0))


def test_depreciation_run_on_an_impaired_asset_reduces_the_impairment_ceiling(tmp_path):
    """Submitting depreciation for an asset that carries an impairment ceiling used to raise NameError (calc/category/days/elapsed were never defined)."""
    from datetime import date
    from velora import get_list
    from velora_erp.finance.doctype._utils import db_update
    accounts, supplier, category = setup_ops(tmp_path)
    with session_as(MAKER):
        req = new_doc("Fixed Asset Request", request_date=date.today(), purpose="Press", items=[{"description": "Press", "asset_category": category.name, "quantity": 1, "estimated_unit_cost": 1200}]).insert()
    approve_submit(req)
    with session_as(MAKER):
        purchase = new_doc("Fixed Asset Purchase", purchase_date=date.today(), request_reference=req.name, purchase_type="Supplier Credit", supplier=supplier.name,
                           supplier_payable_account=accounts["2100"].name, currency="NGN", exchange_rate=1,
                           items=[{"asset_name": "Press 01", "asset_category": category.name, "quantity": 1, "unit_cost": 1200, "asset_account": accounts["1500"].name,
                                   "useful_life_months": 12, "residual_value": 0}]).insert()
    purchase = approve_submit(purchase)
    asset = get_doc("Fixed Asset", purchase.created_assets, ignore_permissions=True)
    db_update(asset, impairment_ceiling_carrying_amount=Decimal("1200"))          # what a previous impairment leaves behind
    book = get_list("Fixed Asset Depreciation Book", filters={"is_default": 1, "disabled": 0}, fields=["name"], limit=1)
    book_args = {"depreciation_book": book[0]["name"]} if book else {}
    start = asset.depreciation_start_date or date.today()
    with session_as(MAKER):
        run = new_doc("Fixed Asset Depreciation Run", **book_args, period_start=start, period_end=start + timedelta(days=29), posting_date=start + timedelta(days=29),
                      approval_status="Pending", lines=[{"asset": asset.name}]).insert()
    approve_submit(run)
    asset = get_doc("Fixed Asset", asset.name, ignore_permissions=True)
    assert D(asset.accumulated_depreciation) > 0
    ceiling = D(asset.impairment_ceiling_carrying_amount)
    assert 0 < ceiling < Decimal("1200"), "the ceiling must be consumed by the notional depreciation"
    assert ceiling == D(asset.carrying_amount), "with no residual value the ceiling follows the carrying amount down"


def test_cgu_impairment_can_update_other_asset_rows():
    from velora_erp.finance.doctype.fixed_asset_cgu_impairment import fixed_asset_cgu_impairment as module
    assert callable(module.db_update_child)               # posting a CGU impairment with other (non-fixed) assets used to raise NameError
