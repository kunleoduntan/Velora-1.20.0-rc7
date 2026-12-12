from datetime import date
import pytest
import velora
from velora import new_doc
from velora.permissions import Session, session_as

APPS = ["velora_notify", "velora_erp", "velora_projectone", "carematrix"]


def as_user(user="tester@example.test", *roles):
    return session_as(Session(user, frozenset(roles)))


@pytest.fixture
def env(tmp_path, monkeypatch):
    # Clinical integration fixtures explicitly create and map their own accounts.
    monkeypatch.setenv("VELORA_CHART", "blank")
    from velora_erp.setup import after_install as erp_install
    from carematrix.setup import after_install as cm_install
    velora.configure(db_url=f"sqlite:///{tmp_path / 'cm.db'}", apps=APPS, developer_mode=True)
    velora.init(); velora.migrate(); erp_install(); cm_install()
    y = date.today().year
    new_doc("Financial Year", year_name=f"FY-{y}", start_date=date(y, 1, 1), end_date=date(y, 12, 31), status="Open", is_current=1).insert(ignore_permissions=True)
    new_doc("Financial Period", period_name=f"FY-{y}-P01", financial_year=f"FY-{y}", period_number=1, start_date=date(y, 1, 1), end_date=date(y, 12, 31), status="Open").insert(ignore_permissions=True)
    try:
        yield
    finally:
        velora.shutdown()


def make_books(tmp_path_unused=None):
    """A small chart of accounts, a customer group and the CareMatrix settings that point at them: what a hospital's accountant sets up once."""
    from velora import get_doc
    groups = {}
    for code, label, root in [("A", "Assets", "Asset"), ("L", "Liabilities", "Liability"), ("E", "Equity", "Equity"), ("I", "Income", "Income"), ("X", "Expense", "Expense")]:
        groups[code] = new_doc("Account Group", group_code=code, group_name=label, root_type=root, is_group=0).insert(ignore_permissions=True)
    acc = {}
    for code, name, group, kind, extra in [
        ("1000", "Main Bank", "A", "BANK", {"is_control_account": 1, "control_account_type": "Bank"}),
        ("1010", "Cash", "A", "CASH", {}),
        ("1100", "Receivables", "A", "RECEIVABLE", {"is_control_account": 1, "control_account_type": "Receivables", "requires_party": 1}),
        ("1300", "WHT Receivable", "A", "CLEARING", {}),
        ("2200", "Patient Deposits", "L", "CUSTOMER_ADVANCE", {}),
        ("4000", "Services Income", "I", "REVENUE", {}),
        ("4100", "Pharmacy Income", "I", "REVENUE", {}),
        ("2300", "VAT Payable", "L", "TAX_PAYABLE", {}),
        ("5900", "Claim Write-off", "X", "OPERATING_EXPENSE", {}),
    ]:
        try:
            acc[code] = new_doc("Account", account_code=code, account_name=name, account_group=group, account_type=kind, allow_manual_posting=1, **extra).insert(ignore_permissions=True)
        except Exception:                                   # an account type this build of VeloraERP names differently: use a plain one of the same root
            acc[code] = new_doc("Account", account_code=code, account_name=name, account_group=group, account_type={"A": "BANK", "L": "PAYABLE", "I": "REVENUE", "X": "OPERATING_EXPENSE"}[group], allow_manual_posting=1).insert(ignore_permissions=True)
    new_doc("Customer Group", group_code="PT", group_name="Patients", is_group=0).insert(ignore_permissions=True)
    new_doc("Item Group", group_name="Hospital Services", is_group=0).insert(ignore_permissions=True)
    new_doc("Unit of Measure", uom_name="Nos").insert(ignore_permissions=True)
    s = get_doc("CareMatrix Settings", "CareMatrix Settings")
    s.update({"receivable_account": acc["1100"].name, "advance_account": acc["2200"].name, "cash_account": acc["1010"].name, "settlement_bank_account": acc["1000"].name,
              "income_account": acc["4000"].name, "pharmacy_income_account": acc["4100"].name, "tax_account": acc["2300"].name, "claim_writeoff_account": acc["5900"].name,
              "wht_receivable_account": acc["1300"].name, "default_customer_group": "PT", "default_currency": "NGN", "capitation_income_account": acc["4000"].name,
              "service_item_group": "Hospital Services", "service_uom": "Nos"})
    s.save(ignore_permissions=True)
    return acc


@pytest.fixture
def books(env):
    return make_books()


@pytest.fixture
def site(env):
    """A CareMatrix site on VeloraERP (the finance engine is a requirement), books not yet chosen: for clinical and API tests."""
    return None
