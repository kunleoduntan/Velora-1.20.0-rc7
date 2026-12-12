from datetime import date, timedelta
import pytest
from carematrix import ledger, host

T = date.today()


def test_customer_is_created_once_with_the_accounts_from_settings(books):
    c = ledger.ensure_customer("MRN-1", "Ada Obi")
    assert c == ledger.ensure_customer("MRN-1", "Ada Obi")
    row = host.db.get_value("Customer", c, ["control_account", "advance_account", "customer_group"], as_dict=True)
    assert row.control_account == books["1100"].name and row.advance_account == books["2200"].name and row.customer_group == "PT"


def test_invoice_payment_deposit_and_refund_move_the_ledger(books):
    from velora_erp.finance.engine import get_account_balance
    from decimal import Decimal
    c = ledger.ensure_customer("MRN-2", "Bola Eze")
    si, ok = ledger.raise_invoice(customer=c, invoice_date=T, due_date=T + timedelta(days=7), currency="NGN", reference="Manual ERP service test",
                                  rows=[{"qty": 2, "rate": 500, "description": "Consultation", "kind": "Consultation"}], default_account=books["4000"].name)
    assert ok and ledger.outstanding(si) == 1000.0
    rc, ok = ledger.receive(customer=c, amount=400, method="Cash", on=T, invoice=si)
    assert ok and ledger.outstanding(si) == 600.0
    assert get_account_balance(books["1010"].name) == Decimal("400")
    dep, ok = ledger.receive(customer=c, amount=700, method="Card", on=T, advance=True)
    assert ok and ledger.outstanding(si) == 600.0                       # a deposit settles nothing by itself
    assert get_account_balance(books["1000"].name) == Decimal("700")
    from velora import new_doc
    allocation = new_doc("Unapplied Settlement", receipt=dep, sales_invoice=si, settlement_date=T, amount=600, narration="Apply the posted bank receipt").insert(ignore_permissions=True)
    allocation.submit(ignore_permissions=True)
    assert ledger.outstanding(si) == 0.0
    assert get_account_balance(books["1010"].name) == Decimal("400")    # the transfer nets to nothing in cash
    rf, ok = ledger.refund(customer=c, amount=100, method="Cash", on=T)
    assert ok and get_account_balance(books["1010"].name) == Decimal("300")
    assert get_account_balance(books["1100"].name) == Decimal("0")      # the patient owes nothing and is owed nothing


def test_vat_is_carried_on_the_invoice_lines(books):
    c = ledger.ensure_customer("MRN-3", "Chi Obi")
    si, ok = ledger.raise_invoice(customer=c, invoice_date=T, due_date=T, currency="NGN", reference="PINV-2", tax_total=75,
                                  rows=[{"qty": 1, "rate": 1000, "description": "Lab", "kind": "Laboratory", "tax_rate": 7.5}], default_account=books["4000"].name, tax_account=books["2300"].name)
    assert ok and ledger.outstanding(si) == 1075.0
