from datetime import date
import pytest
from carematrix import host, policy
from carematrix.capabilities import CAPABILITIES
from velora.exceptions import ValidationError
from .conftest import as_user


def test_every_doctype_registers(env):
    import glob, json, os, carematrix
    root = os.path.join(os.path.dirname(carematrix.__file__), "carematrix", "doctype")
    names = [json.load(open(p))["name"] for p in glob.glob(root + "/*/*.json")]
    assert len(names) >= 318 and len(set(names)) == len(names)
    from velora.meta.registry import registry
    for n in names:
        assert registry.exists(n), n


def test_settings_and_policy_seeded(env):
    s = host.settings_doc()
    assert s.name == "CareMatrix Settings"
    assert {r.capability for r in s.role_policy} == {cap for cap, (_, roles) in CAPABILITIES.items() if roles}
    assert host.settings_value("max_discount_without_approval") == 5.0


def test_policy_reads_the_table_not_constants(env):
    with as_user("a@x.test", "Billing Officer"):
        assert policy.can("discount.approve")
        assert not policy.can("certificate.statutory")
    s = host.settings_doc()
    s.role_policy = [r for r in s.role_policy if not (r.capability == "discount.approve" and r.role == "Billing Officer")]
    s.save(ignore_permissions=True)
    with as_user("a@x.test", "Billing Officer"):
        assert not policy.can("discount.approve")            # changing the table changes the rule: nothing is hard-coded
    with as_user("sm@x.test", "System Manager"):
        assert policy.can("discount.approve")


def test_get_value_set_value_and_exists(env):
    p = host.get_doc({"doctype": "Healthcare Patient", "first_name": "Ada", "last_name": "Obi", "gender": "Female", "date_of_birth": "1990-05-01", "mobile": "08030000001"})
    p.insert(ignore_permissions=True)
    assert host.db.exists("Healthcare Patient", p.name) == p.name
    assert host.db.get_value("Healthcare Patient", p.name, "first_name") == "Ada"
    assert host.db.get_value("Healthcare Patient", p.name, ["first_name", "last_name"]) == ("Ada", "Obi")
    host.db.set_value("Healthcare Patient", p.name, "city", "Lagos")
    assert host.db.get_value("Healthcare Patient", {"mobile": "08030000001"}, "city") == "Lagos"
    rows = host.get_all("Healthcare Patient", {"first_name": "Ada"}, ["name", "first_name"])
    assert rows[0].first_name == "Ada" and rows[0]["name"] == p.name
    assert host.db.count("Healthcare Patient", {"first_name": "Ada"}) == 1


def test_make_autoname_counts_up(env):
    a, b = host.make_autoname("TST-.YYYY.-.####"), host.make_autoname("TST-.YYYY.-.####")
    assert a.endswith("0001") and b.endswith("0002") and str(date.today().year) in a


def test_dates_and_numbers():
    assert host.add_days("2026-01-31", 1).isoformat() == "2026-02-01"
    assert host.add_months("2026-01-31", 1).isoformat() == "2026-02-28"
    assert host.date_diff("2026-03-01", "2026-02-01") == 28
    assert host.flt("1,250.50") == 1250.5 and host.cint("3.9") == 3 and host.money(2.675) == 2.68
