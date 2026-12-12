"""The hub places every parent DocType exactly once, and every counter points at real DocTypes, fields and filter values."""
from velora.meta.registry import registry
from carematrix import hub, host
from carematrix.hub_config import SECTIONS


def _parents():
    return {d.name for d in registry._doctypes.values() if d.app == "carematrix" and not d.istable}


def test_every_parent_doctype_is_on_exactly_one_section(site):
    seen = {}
    for s in SECTIONS:
        for x in s["shortcuts"]:
            assert x["doctype"] not in seen, f"{x['doctype']} is on {seen[x['doctype']]} and {s['key']}"
            seen[x["doctype"]] = s["key"]
    parents = _parents()
    assert parents - set(seen) == set(), "missing from the hub"
    ours_or_erp = {n for n in seen if n in parents or (n in registry._doctypes and registry._doctypes[n].app == "velora_erp")}
    assert set(seen) - ours_or_erp == set(), "hub names a DocType that does not exist (CareMatrix's own, or a VeloraERP one)"


def test_every_counter_uses_real_fields(site):
    for s in SECTIONS:
        for k in s["kpis"]:
            meta = registry.get(k["doctype"])
            cols = set(meta.column_names())
            for field, op, value in k["filters"]:
                assert field in cols, f"{s['key']}: {k['label']}: {k['doctype']} has no field {field}"
                f = meta.get_field(field)
                if f and f.fieldtype == "Select" and op in ("=", "!=") and isinstance(value, str) and not value.startswith("__"):
                    assert value in [o.strip() for o in (f.options or [])] or not f.options, f"{s['key']}: {k['label']}: {value!r} is not an option of {field}"


def test_hub_runs_with_counters(site):
    from tests.conftest import as_user
    out = hub.get_hub()
    assert {s["key"] for s in out["sections"]} == {s["key"] for s in SECTIONS}
    assert all("count" in k for s in out["sections"] for k in s["kpis"])
    with as_user("nobody@x.test", "Nobody"):
        assert hub.get_hub()["sections"] == []                 # a person with no role sees no shortcuts
    assert hub.resolve("__today+3__") == host.add_days(host.nowdate(), 3)
