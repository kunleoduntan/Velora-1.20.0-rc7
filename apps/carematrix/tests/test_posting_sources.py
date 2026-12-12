"""CareMatrix keeps no ledger: every peso moves through VeloraERP documents, and the register of posting sources says which, and what must be set."""
from carematrix import catalogue
import re
from datetime import date, timedelta
import pytest
from carematrix import host, ledger, posting_sources, install_check
from velora import new_doc, get_doc

T = date.today()


def test_no_ledger_of_our_own(site):
    from velora.meta.registry import registry
    assert not registry.exists("Care Ledger Entry")
    assert not hasattr(ledger, "mode") and not hasattr(ledger, "_local_raise_invoice")


def test_every_source_is_not_ready_until_the_books_are_chosen(site):
    rows = posting_sources.check()
    assert rows and not any(r["ok"] for r in rows)
    assert any("Receivable" in p for r in rows for p in r["problems"])


def test_sources_are_ready_once_the_accounts_exist(books):
    rows = posting_sources.check()
    assert all(r["ok"] for r in rows), [r for r in rows if not r["ok"]]
    assert not [r for r in install_check.run() if r["level"] == "FAIL"]


def test_money_is_refused_with_a_clear_message_until_the_books_are_set(site):
    with pytest.raises(Exception, match="CareMatrix Settings"):
        ledger.ensure_customer("MRN-1", "Ada Obi")


def test_register_matches_the_code(site):
    """A money door that is not in SOURCES (or a setting the register does not know) fails here, so the hand-off cannot drift."""
    import carematrix, pathlib
    root = pathlib.Path(carematrix.__file__).parent
    used = set()
    for p in (root / "ledger.py", *root.glob("carematrix/doctype/*/*.py"), *root.glob("utils/*.py")):
        used |= set(re.findall(r'(?:need|cfg)\(\s*["\']([a-z_]*account[a-z_]*)["\']', p.read_text()))
    registered = {f for s in posting_sources.SOURCES for f in s["needs"] + s["optional"]}
    assert used <= registered | {"cash_account"}, used - registered
    for s in posting_sources.SOURCES:
        assert host.registry.exists(s["erp"])


def test_a_failed_posting_leaves_no_half_invoice(books):
    s = get_doc("CareMatrix Settings", "CareMatrix Settings"); s.income_account = None; s.save(ignore_permissions=True)
    p = new_doc("Healthcare Patient", first_name="Ada", last_name="Obi", gender="Female", date_of_birth=date(1990, 1, 1), registration_date=T, mobile="08030000000"); p.insert(ignore_permissions=True)
    inv = new_doc("Patient Invoice", patient=p.name, invoice_date=T, due_date=T + timedelta(days=7),
                  invoice_items=[{"item_code": catalogue.service_item("Consultation", "CONS", "Consultation"), "uom": "Nos", "item_name": "Consultation", "kind": "Consultation", "service_date": T, "qty": 1, "rate": 1000}])
    inv.insert(ignore_permissions=True)
    with pytest.raises(Exception):
        inv.submit(ignore_permissions=True)
    assert get_doc("Patient Invoice", inv.name).docstatus == 0 and not host.get_all("Sales Invoice")
