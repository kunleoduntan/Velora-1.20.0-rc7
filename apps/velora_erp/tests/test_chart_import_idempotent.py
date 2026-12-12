"""Re-importing or realigning the standard IFRS chart into a company that already has (part of) it must update, not fail."""
import json
from pathlib import Path

import pytest
from sqlalchemy import update

import velora
from velora import db, get_doc, get_list, new_doc
from velora import dataimport as di
from velora.db.tables import get_table
from velora.exceptions import ValidationError
from velora.permissions import Session, session_as

ADMIN = Session("Administrator", frozenset({"System Manager"}))
SAMPLES = Path(__file__).resolve().parents[1] / "velora_erp" / "migration_samples.json"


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


def groups_csv(drop_group_flag=False):
    rows = json.loads(SAMPLES.read_text(encoding="utf-8"))["Account Group"]
    heads = [h for h in rows[0] if not (drop_group_flag and h == "Can Contain Subgroups")]
    return "\n".join([",".join(heads)] + [",".join('"%s"' % str(r[h]).replace('"', '""') for h in heads) for r in rows]).encode(), len(rows)


def damage_like_the_reported_site():
    """EQUITY and LIABILITIES exist but are not groups; the liability sub-groups are missing."""
    t = get_table("Account Group")
    gone = ["NON-CURRENT LIABILITIES", "CURRENT LIABILITIES", "BORROWINGS", "FINANCE LEASE", "DEFERRED TAX LIABILITIES", "PROVISIONS (NON-CURRENT)",
            "LONG-TERM LIABILITIES", "TRADE & OTHER PAYABLES"]
    with db.transaction() as c:
        c.execute(update(t).where(t.c.name.in_(["EQUITY", "LIABILITIES"])).values(is_group=0))
        c.execute(t.delete().where(t.c.name.in_(gone)))


@pytest.mark.parametrize("drop_flag", [False, True])
def test_upsert_of_the_standard_groups_repairs_a_damaged_chart_instead_of_failing(site, drop_flag):
    from velora_erp.finance import standard_chart as sc
    with session_as(ADMIN):
        sc.seed("NG")
        damage_like_the_reported_site()
        data, n = groups_csv(drop_group_flag=drop_flag)
        rep = di.import_file("Account Group", data, "groups.csv", di.Options(mode="upsert"), log=False)
        assert rep.failed == 0, rep.errors[:3]
        assert rep.created == 8 and rep.updated == n - 8
        assert get_doc("Account Group", "EQUITY", ignore_permissions=True).is_group == 1 and get_doc("Account Group", "LIABILITIES", ignore_permissions=True).is_group == 1
        if drop_flag:                                       # no flag column: new leaf groups take the field default; Realign puts them back to the standard
            assert sc.compare("NG")["summary"]["Account Group"]["missing"] == 0
            assert sc.realign("NG", apply=True)["applied"]
        assert sc.compare("NG")["summary"]["Account Group"] == {"missing": 0, "changed": 0, "extra": 0}
        again = di.import_file("Account Group", data, "groups.csv", di.Options(mode="upsert"), log=False)            # idempotent
        assert (again.created, again.failed) == (0, 0)


def test_plain_insert_still_refuses_duplicates_but_tells_the_user_what_to_do(site):
    from velora_erp.finance import standard_chart as sc
    with session_as(ADMIN):
        sc.seed("NG")
        data, n = groups_csv()
        rep = di.import_file("Account Group", data, "groups.csv", di.Options(mode="insert"), log=False)
        assert rep.created == 0 and rep.failed == n
        assert any("Create or update" in h for h in rep.to_dict()["hints"])


def test_realign_repairs_the_same_damage(site):
    from velora_erp.finance import standard_chart as sc
    with session_as(ADMIN):
        sc.seed("NG")
        damage_like_the_reported_site()
        assert sc.realign("NG", apply=True)["applied"]
        assert sc.compare("NG")["summary"]["Account Group"] == {"missing": 0, "changed": 0, "extra": 0}


def test_a_heading_with_no_accounts_becomes_a_group_when_a_subgroup_is_placed_under_it(site):
    with session_as(ADMIN):
        new_doc("Account Group", group_code="PARENT-A", group_name="Parent A", root_type="Asset").insert(ignore_permissions=True)
        new_doc("Account Group", group_code="CHILD-A", group_name="Child A", root_type="Asset", parent_group="PARENT-A").insert(ignore_permissions=True)
        assert get_doc("Account Group", "PARENT-A", ignore_permissions=True).is_group == 1


def test_a_heading_that_already_holds_accounts_is_never_silently_turned_into_a_group(site):
    from velora_erp.finance import standard_chart as sc
    with session_as(ADMIN):
        sc.seed("NG")
        busy = get_list("Account", fields=["account_group"], limit=1, ignore_permissions=True)[0]["account_group"]
        t = get_table("Account Group")
        with db.transaction() as c:
            c.execute(update(t).where(t.c.name == busy).values(is_group=0))
        with pytest.raises(ValidationError, match="already has accounts assigned"):
            new_doc("Account Group", group_code="ZZ-CHILD", group_name="Zz", root_type=get_doc("Account Group", busy, ignore_permissions=True).root_type,
                    parent_group=busy).insert(ignore_permissions=True)


# ---------------------------------------------------------------------------------- realign when names differ from codes ---
def rename_half_the_groups_to_their_display_names():
    """An older import left some Account Group documents named 'Property, plant and equipment' instead of the code."""
    g, a, m = get_table("Account Group"), get_table("Account"), get_table("Account Statement Mapping")
    rows = get_list("Account Group", fields=["name", "group_name"], limit=1000, ignore_permissions=True)
    taken = {r["name"] for r in rows}
    renamed = {r["name"]: r["group_name"] for r in rows[::2] if r["group_name"] != r["name"] and r["group_name"] not in taken}
    with db.transaction() as c:
        for old, new in renamed.items():
            c.execute(update(g).where(g.c.name == old).values(name=new))
            c.execute(update(g).where(g.c.parent_group == old).values(parent_group=new))
            c.execute(update(a).where(a.c.account_group == old).values(account_group=new))
            c.execute(update(m).where(m.c.account_group == old).values(account_group=new))
    return renamed


def test_compare_and_realign_find_records_by_code_even_when_document_names_differ(site):
    from velora_erp.finance import standard_chart as sc
    with session_as(ADMIN):
        sc.seed("NG")
        assert len(rename_half_the_groups_to_their_display_names()) > 10
        assert all(v == {"missing": 0, "changed": 0, "extra": 0} for v in sc.compare("NG")["summary"].values())     # nothing is really different
        res = sc.realign("NG", apply=True)
        assert res["applied"] and sum(res["added"].values()) == 0 and sum(res["corrected"].values()) == 0


def test_realign_adds_what_is_missing_and_corrects_what_differs_when_names_differ(site):
    from velora_erp.finance import standard_chart as sc
    with session_as(ADMIN):
        sc.seed("NG")
        rename_half_the_groups_to_their_display_names()
        g, a = get_table("Account Group"), get_table("Account")
        acc = get_list("Account", fields=["name", "account_group"], limit=1, ignore_permissions=True)[0]
        other = next(r["name"] for r in get_list("Account Group", fields=["name"], limit=1000, ignore_permissions=True) if r["name"] != acc["account_group"])
        with db.transaction() as c:
            c.execute(update(a).where(a.c.name == acc["name"]).values(account_group=other))                       # a genuinely wrong group
            c.execute(g.delete().where(g.c.name.in_(["RIGHT-OF-USE ASSETS", "Right-of-use assets"])))              # a genuinely missing group
        before = sc.compare("NG")["summary"]
        assert before["Account Group"]["missing"] == 1 and before["Account"]["changed"] >= 1
        res = sc.realign("NG", apply=True)
        assert res["applied"] and res["added"]["Account Group"] == 1 and res["corrected"]["Account"] >= 1
        assert all(v == {"missing": 0, "changed": 0, "extra": 0} for v in sc.compare("NG")["summary"].values())
        parent = get_doc("Account Group", "RIGHT-OF-USE ASSETS", ignore_permissions=True).parent_group
        assert get_doc("Account Group", parent, ignore_permissions=True)                                           # linked to the parent's REAL name


def test_add_missing_mode_never_touches_existing_records(site):
    from velora_erp.finance import standard_chart as sc
    with session_as(ADMIN):
        sc.seed("NG")
        a, g = get_table("Account"), get_table("Account Group")
        acc = get_list("Account", fields=["name", "account_group"], limit=1, ignore_permissions=True)[0]
        other = next(r["name"] for r in get_list("Account Group", fields=["name"], limit=1000, ignore_permissions=True) if r["name"] != acc["account_group"])
        with db.transaction() as c:
            c.execute(update(a).where(a.c.name == acc["name"]).values(account_group=other))
            c.execute(g.delete().where(g.c.name == "INVESTMENT PROPERTY"))
        res = sc.realign("NG", apply=True, mode="add_missing")
        assert res["mode"] == "add_missing" and res["added"]["Account Group"] == 1 and sum(res["corrected"].values()) == 0
        assert get_doc("Account", acc["name"], ignore_permissions=True).account_group == other                     # the difference is still there
        assert sc.compare("NG")["summary"]["Account"]["changed"] >= 1
        with pytest.raises(ValidationError, match="Unknown mode"):
            sc.realign("NG", mode="wipe")
