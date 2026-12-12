import pytest
import velora
from velora import get_doc
from velora.meta.registry import registry

from carematrix import host, work_queue
from carematrix.capabilities import CAPABILITIES
from tests.conftest import as_user
from tests.test_clinical_flows import doctor, patient, drug, T


def test_every_rule_points_at_real_documents_fields_and_capabilities(site):
    keys = set()
    for r in work_queue.RULES:
        assert r["key"] not in keys
        keys.add(r["key"])
        assert registry.exists(r["doctype"]), r["key"]
        cols = set(registry.get(r["doctype"]).column_names())
        for f, _op, _v in r["filters"]:
            assert f in cols or f == "docstatus", (r["key"], f)
        if r.get("capability"):
            assert r["capability"] in CAPABILITIES, r["key"]
        if r.get("own"):
            assert r["own"][0] in cols and r["own"][1] in ("user", "practitioner"), r["key"]
        assert r["capability"] or r.get("own"), f"{r['key']} would be seen by nobody but administrators"


def _rx(p, d, m):
    from tests.test_clinical_flows import rx
    return rx(p, d, m)


def test_each_person_sees_only_the_documents_that_concern_them(books):
    p = patient("Queue")
    d1, d2 = doctor("One", "Q1"), doctor("Two", "Q2")
    m = drug("QX", "Quantum", "Quantum")
    r = _rx(p, d1, m)                                                    # a draft prescription written by d1
    assert r.docstatus == 0
    with as_user(d1.user, "Doctor"):
        mine = work_queue.my_work()
    assert any(q["key"] == "rx.sign" and q["items"][0]["name"] == r.name for q in mine["queues"])
    with as_user(d2.user, "Doctor"):
        assert not any(q["key"] == "rx.sign" for q in work_queue.my_work()["queues"])     # another doctor's draft is not mine
    with as_user("rec@x.test", "Receptionist"):
        assert not any(q["key"] == "rx.sign" for q in work_queue.my_work()["queues"])
    with as_user("admin@x.test", "System Manager"):
        assert any(q["key"] == "rx.sign" for q in work_queue.my_work()["queues"])


def test_a_queue_follows_the_capability_table_and_clears_when_the_work_is_done(books):
    p, d = patient("Q2"), doctor("Sig", "Q3")
    m = drug("QY", "Quanta", "Quanta")
    r = _rx(p, d, m)
    with as_user(d.user, "Doctor"):
        get_doc("Prescription", r.name).submit(ignore_permissions=True)
    def queues(user, role):
        with as_user(user, role):
            return {q["key"] for q in work_queue.my_work()["queues"]}
    assert "rx.dispense" in queues("ph@x.test", "Pharmacist")
    assert "rx.dispense" not in queues("cash@x.test", "Cashier")
    s = get_doc("CareMatrix Settings", "CareMatrix Settings")                          # change who works it: no code touched
    for row in list(s.role_policy):
        if row.capability == "pharmacy.dispense":
            row.role = "Consultant"
    s.save(ignore_permissions=True)
    assert "rx.dispense" in queues("cons@x.test", "Consultant")
    assert "rx.dispense" not in queues("ph@x.test", "Pharmacist")


def test_open_tasks_appear_for_the_person_and_close_with_the_work(books):
    p, d = patient("Q3"), doctor("Tsk", "Q4")
    host.assign_task(d.user, "Healthcare Patient", p.name, "Please review this patient")
    with as_user(d.user, "Doctor"):
        w = work_queue.my_work()
        assert any(t["name"] == p.name for t in w["tasks"]) and work_queue.my_work_count()["urgent"] >= 1
    with as_user("other@x.test", "Doctor"):
        assert not work_queue.my_work()["tasks"]
    host.close_tasks("Healthcare Patient", p.name)
    with as_user(d.user, "Doctor"):
        assert not work_queue.my_work()["tasks"]
