"""Merging duplicate masters, the system health check and the to-do list."""
import pytest

from velora import get_doc, get_list, new_doc
from velora.exceptions import PermissionDenied, ValidationError
from velora.permissions import Session, session_as

from test_cash_transactions import setup_cash

ADMIN = Session("Administrator", frozenset({"System Manager"}))
CLERK = Session("clerk@example.com", frozenset({"Accounts User"}))


def _dup(accounts, code, name, **kw):
    return new_doc("Customer", customer_code=code, customer_name=name, customer_group="CG", customer_type="Company",
                   control_account=accounts["1100"].name, advance_account=accounts["2200"].name, **kw).insert(ignore_permissions=True)


def _complaint(customer):
    return new_doc("Customer Complaint", complaint_date="2026-01-05", customer=customer, category="Other", severity="Low", description="x", resolution_status="Open").insert(ignore_permissions=True)


def test_duplicates_are_found_and_the_merge_moves_everything_and_can_be_undone(tmp_path):
    from velora import merge
    accounts, keep, _ = setup_cash(tmp_path)
    twin = _dup(accounts, "C002", "ACME  Limited", email="a@acme.com")
    other = _dup(accounts, "C003", "Totally Different")
    keep_doc = get_doc("Customer", keep.name); keep_doc.set("phone", None)
    c1, c2 = _complaint(twin.name), _complaint(twin.name)
    with session_as(ADMIN):
        found = merge.find_duplicates("Customer")
        names = {r["name"] for g in found["groups"] for r in g["records"]}
        assert {keep.name, twin.name} <= names and other.name not in names
        pv = merge.preview("Customer", keep.name, [twin.name])
        assert pv["ok"] and pv["total_rows"] == 2 and pv["fill"]["email"]["value"] == "a@acme.com"
        with pytest.raises(ValidationError, match="confirm"):
            merge.apply("Customer", keep.name, [twin.name], confirm="nope")
        res = merge.apply("Customer", keep.name, [twin.name], confirm=keep.name)
        assert res["repointed"] == 2 and res["undoable"]
        assert get_doc("Customer Complaint", c1.name).customer == keep.name
        assert not get_list("Customer", filters={"name": twin.name}, ignore_permissions=True)
        assert get_doc("Customer", keep.name).email == "a@acme.com"
        assert merge.history("Customer")[0]["keep"] == keep.name
        merge.undo(res["id"])
        assert get_doc("Customer Complaint", c2.name).customer == twin.name
        assert get_doc("Customer", twin.name).email == "a@acme.com"
        assert get_doc("Customer", keep.name).email in (None, "")
        with pytest.raises(ValidationError, match="already been undone"):
            merge.undo(res["id"])


def test_only_the_administrator_may_merge_and_transactions_cannot_be_merged(tmp_path):
    from velora import merge
    accounts, keep, _ = setup_cash(tmp_path)
    twin = _dup(accounts, "C002", "Acme")
    with session_as(CLERK):
        with pytest.raises(PermissionDenied):
            merge.find_duplicates("Customer")
        with pytest.raises(PermissionDenied):
            merge.apply("Customer", keep.name, [twin.name], confirm=keep.name)
    with session_as(ADMIN):
        with pytest.raises(ValidationError, match="transaction"):
            merge.find_duplicates("Sales Invoice")


def test_accounts_in_the_ledger_follow_the_kept_account(tmp_path):
    from velora import merge
    accounts, customer, _ = setup_cash(tmp_path)
    with session_as(ADMIN):
        refs = merge.references("Account", [accounts["1100"].name])
        assert any(r["holder"] == "Customer" and r["field"] == "control_account" for r in refs)


def test_health_check_runs_and_reports_a_broken_link(tmp_path):
    from velora import health
    from sqlalchemy import update
    from velora import db
    from velora.db.tables import get_table
    accounts, keep, _ = setup_cash(tmp_path)
    with session_as(CLERK):
        with pytest.raises(PermissionDenied):
            health.run()
    with session_as(ADMIN):
        clean = health.run()
        assert {"database", "schema", "broken_links"} <= {c["id"] for c in clean["checks"]}
        assert next(c for c in clean["checks"] if c["id"] == "database")["status"] in ("ok", "warning")
        c = _complaint(keep.name)
        with db.transaction() as conn:
            t = get_table("Customer Complaint")
            conn.execute(update(t).where(t.c.name == c.name).values(customer="GONE"))
        broken = next(x for x in health.run()["checks"] if x["id"] == "broken_links")
        assert broken["status"] == "warning" and any("Customer Complaint.customer" in i for i in broken["items"])


def test_todo_lifecycle_visibility_repeat_and_bulk(tmp_path):
    from velora import todo
    setup_cash(tmp_path)
    me, her = Session("me@x.com", frozenset({"Accounts User"})), Session("her@x.com", frozenset({"Accounts User"}))
    with session_as(me):
        t = todo.create({"title": "Send statements", "priority": "High", "due_date": "2020-01-31", "repeat": "monthly", "tags": ["Finance", "finance"],
                         "checklist": [{"text": "a"}, {"text": "b", "done": True}], "assigned_to": "her@x.com"})
        assert t["overdue"] and t["tags"] == ["finance"] and t["progress"] == [1, 2] and t["owner"] == "her@x.com"
        assert todo.listing("assigned_by_me")["counts"]["assigned_by_me"] == 1
        with pytest.raises(ValidationError):
            todo.create({"title": ""})
    with session_as(her):
        assert todo.listing("overdue")["items"][0]["id"] == t["id"]
        with pytest.raises(PermissionDenied):
            todo.update_(t["id"], {"priority": "Low"})                        # the assignee may not re-prioritise
        done = todo.update_(t["id"], {"status": "Done"})
        assert done["next"]["due_date"] == "2020-02-29"
        assert todo.listing("done")["counts"]["done"] == 1
    with session_as(Session("other@x.com", frozenset())):
        assert todo.listing("all")["items"] == []
        with pytest.raises(PermissionDenied):
            todo.update_(t["id"], {"status": "Done"})
    with session_as(me):
        ids = [todo.create({"title": f"t{i}"})["id"] for i in range(3)]
        assert todo.bulk(ids, "priority", "Urgent")["changed"] == 3
        todo.bulk(ids, "delete")
        assert todo.listing("mine")["counts"]["mine"] == 0


def test_reminders_are_sent_once_when_due(tmp_path):
    from velora import todo
    from velora.meta.registry import registry
    setup_cash(tmp_path)
    assert "velora.todo.run_reminders" in registry.scheduler_tasks("hourly")
    with session_as(Session("me@x.com", frozenset({"Accounts User"}))):
        todo.create({"title": "Call bank", "remind_on": "2020-01-01"})
        todo.create({"title": "Later", "remind_on": "2999-01-01"})
        assert todo.run_reminders() == 1
        assert todo.run_reminders() == 0
