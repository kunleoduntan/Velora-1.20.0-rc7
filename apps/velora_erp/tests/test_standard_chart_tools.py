"""Seeding, comparing, realigning and resetting the standard chart; administrator only."""
import pytest

import velora
from velora import get_doc, get_list
from velora.exceptions import PermissionDenied, ValidationError
from velora.permissions import Session, session_as

ADMIN = Session("Administrator", frozenset({"System Manager"}))
CLERK = Session("clerk@example.com", frozenset({"Accounts User"}))


@pytest.fixture()
def site(tmp_path, monkeypatch):
    monkeypatch.delenv("VELORA_CHART", raising=False)
    velora.init(velora.configure(db_url=f"sqlite:///{tmp_path / 'c.db'}", apps=["velora_erp", "velora_projectone"], developer_mode=True))
    velora.migrate()
    from velora_erp import setup
    setup.ensure_currencies(); setup.ensure_account_types()
    setup.new_doc("Finance Settings", settings_name="Acme Ltd", country_code="NG", base_currency="NGN", accounting_basis="Accrual", accounting_framework="IFRS",
                  financial_year_start_month="January", number_format="1,234,567.89", decimal_places=2).insert(ignore_permissions=True)
    yield
    velora.shutdown()


def count(dt): return len(get_list(dt, fields=["name"], limit=100000, ignore_permissions=True))


def test_installation_loads_the_chart_once_and_leaves_a_populated_company_alone(site):
    from velora_erp.finance import standard_chart as sc
    with session_as(ADMIN):
        first = sc.seed("NG")
        assert not first["skipped"] and count("Account") == 373 and count("Account Group") == 68 and count("Account Statement Mapping") == 64   # no Ghana pack
        again = sc.seed("NG")
        assert again["skipped"] and count("Account") == 373


def test_blank_template_loads_nothing_and_the_ghana_pack_is_opt_in(site, monkeypatch):
    from velora_erp.finance import standard_chart as sc
    monkeypatch.setenv("VELORA_CHART", "blank")
    with session_as(ADMIN):
        assert sc.seed("NG")["skipped"] and count("Account") == 0
        monkeypatch.setenv("VELORA_CHART", "standard")
        sc.seed("GH")
        assert count("Account") == 378


def test_compare_and_realign_fix_bad_entries_by_code_and_never_delete(site):
    from velora_erp.finance import standard_chart as sc
    with session_as(ADMIN):
        sc.seed("NG")
        a = get_doc("Account", "1001", ignore_permissions=True); a.account_name = "Wrongly typed"; a.save(ignore_permissions=True)
        get_doc("Account", "4101", ignore_permissions=True).delete(ignore_permissions=True)
        rep = sc.compare("NG")
        assert rep["summary"]["Account"]["missing"] == 1 and rep["summary"]["Account"]["changed"] == 1
        preview = sc.realign("NG")
        assert not preview["applied"] and count("Account") == 372 and get_doc("Account", "1001", ignore_permissions=True).account_name == "Wrongly typed"
        done = sc.realign("NG", apply=True)
        assert done["applied"] and count("Account") == 373 and get_doc("Account", "1001", ignore_permissions=True).account_name != "Wrongly typed"
        assert sc.compare("NG")["summary"]["Account"] == {"missing": 0, "changed": 0, "extra": 0}
        from velora import files
        att = files.list_attachments("Finance Settings", "Acme Ltd")
        assert att and (att[0].get("filename") or att[0].get("file_name") or att[0].get("name")).startswith("chart-of-accounts-backup-")                           # a backup was taken before changing anything


def test_reset_is_blocked_by_postings_and_needs_the_company_name(site, monkeypatch):
    from velora_erp.finance import standard_chart as sc
    with session_as(ADMIN):
        sc.seed("NG")
        get_doc("Account", "1001", ignore_permissions=True).account_name  # exists
        with pytest.raises(ValidationError, match="name"):
            sc.reset("NG", confirm="wrong", apply=True)
        assert count("Account") == 373
        monkeypatch.setattr(sc, "has_postings", lambda: True)
        with pytest.raises(ValidationError, match="posted"):
            sc.reset("NG", confirm="Acme Ltd", apply=True)
        monkeypatch.undo()
        out = sc.reset("NG", confirm="Acme Ltd", apply=True)
        assert out["applied"] and count("Account") == 373


def test_only_the_administrator_may_use_the_tools(site):
    from velora_erp.finance import standard_chart as sc
    with session_as(CLERK):
        for call in (lambda: sc.compare("NG"), lambda: sc.realign("NG"), lambda: sc.reset("NG"), sc.status):
            with pytest.raises(PermissionDenied):
                call()


def test_after_install_seeds_the_standard_chart_and_blank_skips_it(tmp_path, monkeypatch):
    from velora_erp import setup
    monkeypatch.delenv("VELORA_CHART", raising=False)
    velora.init(velora.configure(db_url=f"sqlite:///{tmp_path / 'i.db'}", apps=["velora_erp", "velora_projectone"], developer_mode=True))
    try:
        velora.migrate()
        with session_as(ADMIN):
            setup.after_install()
            assert count("Account") == 373 and count("Financial Statement Row") == 88
            setup.ensure_standard_chart()                                   # a second run changes nothing
            assert count("Account") == 373
    finally:
        velora.shutdown()


def test_realign_refuses_to_change_the_class_of_an_account_that_has_postings(site, monkeypatch):
    from velora_erp.finance import standard_chart as sc
    with session_as(ADMIN):
        sc.seed("NG")
        std = {d["account_code"]: d for d in sc.standard("NG")["Account"]}
        roots = {g["group_code"]: g["root_type"] for g in sc.standard("NG")["Account Group"]}
        asset = next(c for c, d in std.items() if not d.get("is_group") and roots[d["account_group"]] == "Asset" and d.get("account_type"))
        liab = next(d for d in std.values() if not d.get("is_group") and roots[d["account_group"]] == "Liability" and d.get("account_type"))
        acc = get_doc("Account", asset, ignore_permissions=True)
        acc.parent_account = None
        acc.account_group, acc.account_type = liab["account_group"], liab["account_type"]
        acc.save(ignore_permissions=True)                                           # entered in the wrong class
        monkeypatch.setattr(sc, "posted_accounts", lambda: {asset})
        out = sc.realign("NG", apply=True)
        assert [p["key"] for p in out["protected"]] == [asset]
        assert get_doc("Account", asset, ignore_permissions=True).account_group == liab["account_group"]      # untouched
        monkeypatch.setattr(sc, "posted_accounts", lambda: set())
        sc.realign("NG", apply=True)                                                 # with no postings the same fix is allowed
        assert get_doc("Account", asset, ignore_permissions=True).account_group == std[asset]["account_group"]


def _break_an_equity_group(sc):
    """Delete an Equity account, then turn its group into an Asset group: adding the account back is exactly what fails in a real company."""
    acct = next(a for a in get_list("Account", fields=["name", "account_group", "root_type", "account_type"], limit=1000, ignore_permissions=True)
                if a["root_type"] == "Equity" and a["account_type"] == "EQUITY")
    group = acct["account_group"]
    from velora import db
    siblings = [a["name"] for a in get_list("Account", fields=["name"], filters=[["account_group", "=", group]], limit=1000, ignore_permissions=True)]
    for n in siblings:
        get_doc("Account", n, ignore_permissions=True).delete(ignore_permissions=True)
    from sqlalchemy import update
    from velora.db.tables import get_table
    with db.transaction():                                               # written straight to the table: the way an old import leaves it
        table = get_table("Account Group")
        db.conn().execute(update(table).where(table.c.name == group).values(root_type="Asset"))
    return group, len(siblings)


def test_add_missing_skips_what_cannot_be_added_and_says_why_instead_of_failing_everything(site):
    from velora_erp.finance import standard_chart as sc
    with session_as(ADMIN):
        sc.seed("NG")
        group, n = _break_an_equity_group(sc)
        total = count("Account")
        preview = sc.realign("NG", mode="add_missing")
        assert count("Account") == total, "a preview changes nothing"
        assert preview["skipped"] and all("belongs to" in s["reason"] and "Align" in s["fix"] for s in preview["skipped"])
        done = sc.realign("NG", mode="add_missing", apply=True)
        assert done["applied"] and len(done["skipped"]) == len(preview["skipped"]) and sum(done["added"].values()) == sum(preview["added"].values())
        assert count("Account") == total + done["added"]["Account"]


def test_align_corrects_the_group_and_then_adds_the_accounts(site):
    from velora_erp.finance import standard_chart as sc
    with session_as(ADMIN):
        sc.seed("NG")
        group, n = _break_an_equity_group(sc)
        done = sc.realign("NG", mode="align", apply=True)
        assert done["applied"] and not done["skipped"], done["skipped"][:2]
        assert get_doc("Account Group", group, ignore_permissions=True).root_type == "Equity"
        assert sc.compare("NG")["summary"]["Account"] == {"missing": 0, "changed": 0, "extra": 0}


def test_overwrite_asks_for_the_company_name_not_the_settings_label(site):
    from velora_erp.finance import standard_chart as sc
    with session_as(ADMIN):
        sc.seed("NG")
        plan = sc.reset("NG")
        assert plan["confirm_with"] == "Acme Ltd"
        with pytest.raises(ValidationError, match="Acme Ltd"):
            sc.reset("NG", confirm="Something else", apply=True)
        assert sc.reset("NG", confirm="  acme   LTD ", apply=True)["applied"] and count("Account") == 373
