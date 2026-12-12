"""Medicine stock is VeloraERP's: the ERP stock ledger holds it, CareMatrix only checks what is dispensable and issues it as an ERP Stock Entry."""
from datetime import date, timedelta
import pytest
import velora
from velora import new_doc, get_doc
from velora_erp.finance.inventory.ledger import get_stock_balance

from carematrix import catalogue, host
from carematrix.utils import stock

T = date.today()


def _stock_books(books):
    """The ERP's inventory accounts and settings, a batch-tracked medicine, two batches of it, and a quarantine warehouse."""
    def group(code, root):
        return new_doc("Account Group", group_code=code, group_name=code, root_type=root, is_group=0).insert(ignore_permissions=True)
    def account(code, name, grp, typ):
        return new_doc("Account", account_code=code, account_name=name, account_group=grp.name, account_type=typ, allow_manual_posting=1).insert(ignore_permissions=True)
    inv = account("1390", "Inventory", group("INVA", "Asset"), "INVENTORY")
    cogs = account("5190", "Cost of medicines", group("COGS", "Expense"), "COST_OF_SALES")
    gain = account("4990", "Stock gain", group("STG", "Income"), "OTHER_INCOME")
    loss = account("5290", "Stock loss", group("STL", "Expense"), "OPERATING_EXPENSE")
    grni = account("2490", "GRNI", group("GRN", "Liability"), "ACCRUAL")
    ppv = account("5390", "PPV", group("PPV", "Expense"), "OPERATING_EXPENSE")
    new_doc("Inventory Settings", settings_name="Primary Inventory Settings", default_inventory_asset_account=inv.name, goods_received_not_invoiced_account=grni.name,
            cost_of_goods_sold_account=cogs.name, stock_adjustment_gain_account=gain.name, stock_adjustment_loss_account=loss.name, purchase_price_variance_account=ppv.name).insert(ignore_permissions=True)
    item = new_doc("Inventory Item", item_name="Amoxicillin 500mg", item_group="Hospital Services", stock_uom="Nos", is_stock_item=1, tracking_mode="Batch",
                   standard_rate=50, expense_account=cogs.name).insert(ignore_permissions=True)
    med = new_doc("Healthcare Medication", medication_code="AMX500", medication_name="Amoxicillin 500mg", generic_name="Amoxicillin", strength="500mg",
                  dosage_form=_form(), item_code=item.name, is_stock_item=1, selling_price=75).insert(ignore_permissions=True)
    ward = new_doc("Warehouse", warehouse_name="Pharmacy Store", is_group=0).insert(ignore_permissions=True)
    quarantine = new_doc("Warehouse", warehouse_name="Quarantine", is_group=0, is_quarantine_warehouse=1).insert(ignore_permissions=True)
    s = get_doc("CareMatrix Settings", "CareMatrix Settings"); s.pharmacy_warehouse = ward.name; s.save(ignore_permissions=True)
    batches = {}
    for tag, days in (("OLD", 30), ("NEW", 365), ("GONE", -5)):
        batches[tag] = new_doc("Batch", item_code=item.name, batch_number=tag, expiry_date=T + timedelta(days=days)).insert(ignore_permissions=True)
    return item, med, ward, quarantine, batches


def _form():
    try:
        return new_doc("Dosage Form", dosage_form_name="Capsule").insert(ignore_permissions=True).name
    except Exception:
        return velora.get_list("Dosage Form", fields=["name"], limit=1)[0]["name"]


def _receive(item, wh, batch, qty):
    e = new_doc("Stock Entry", stock_entry_type="Material Receipt", posting_date=T, warehouse=wh.name, source_account=None,
                lines=[{"item_code": item.name, "quantity": qty, "batch": batch.name, "basic_rate": 50}]).insert(ignore_permissions=True)
    e.submit(ignore_permissions=True)
    return e


def test_fefo_skips_expired_and_quarantined_and_issue_goes_through_the_erp(books):
    item, med, ward, quarantine, b = _stock_books(books)
    _receive(item, ward, b["OLD"], 5)
    _receive(item, ward, b["NEW"], 20)
    _receive(item, ward, b["GONE"], 9)                       # expired stock is on hand in the ERP but cannot be dispensed
    q = new_doc("Batch", item_code=item.name, batch_number="QUAR", expiry_date=T + timedelta(days=200)).insert(ignore_permissions=True)
    _receive(item, quarantine, q, 7)                          # quarantine warehouse stock cannot be dispensed
    assert stock.total_available(med.name) == 25
    plan = stock.allocate_fefo(med.name, 8, ward.name)
    assert plan == [(b["OLD"].name, 5), (b["NEW"].name, 3)]   # earliest expiry first, spilling into the next batch
    with pytest.raises(Exception, match="Not enough usable stock"):
        stock.allocate_fefo(med.name, 26, ward.name)
    pt = new_doc("Healthcare Patient", first_name="Bo", last_name="Eze", gender="Male", date_of_birth=date(1985, 1, 1), registration_date=T, mobile="08030000001").insert(ignore_permissions=True)
    entry = stock.issue(patient=pt.name, warehouse=None, lines=[{"medication": med.name, "quantity": q_, "batch": bt, "rate": 75} for bt, q_ in plan], reference="Pharmacy Dispensing TEST", remarks="Dispensed")
    assert entry.startswith("DN-") and get_doc("Delivery Note", entry).docstatus == 1          # the ERP's own stock-out document, issued to the patient's ERP customer
    assert get_stock_balance(item.name, ward.name, batch=b["OLD"].name)["qty"] == 0     # the ERP ledger moved, not a CareMatrix record
    assert get_stock_balance(item.name, ward.name, batch=b["NEW"].name)["qty"] == 17
    stock.reverse(entry)                                                                 # cancelling puts it back
    assert get_stock_balance(item.name, ward.name, batch=b["OLD"].name)["qty"] == 5
    assert stock.total_available(med.name) == 25


def test_a_medicine_must_be_an_erp_stock_item(books):
    item, med, ward, *_ = _stock_books(books)
    other = new_doc("Healthcare Medication", medication_code="NOITEM", medication_name="No item", generic_name="x", strength="1", dosage_form=med.dosage_form).insert(ignore_permissions=True)
    with pytest.raises(Exception, match="Inventory Item"):
        stock.total_available(other.name)
    service = catalogue.service_item("Consultation", "CONS", "Consultation")
    med.item_code = service
    with pytest.raises(Exception, match="not a stock item"):
        med.save(ignore_permissions=True)


def test_service_charges_are_erp_service_items(books):
    a = catalogue.service_item("Laboratory", "MP", "Malaria parasite")
    assert a == catalogue.service_item("Laboratory", "MP", "Malaria parasite")           # found, not duplicated
    item = get_doc("Inventory Item", a)
    assert not item.is_stock_item and item.item_group == "Hospital Services" and item.stock_uom == "Nos"
    assert catalogue.item_for("Pharmacy", "NOPE", "x")                                    # an unlinked medicine still bills on a service item


def _dispense_setup(books):
    item, med, ward, quarantine, b = _stock_books(books)
    _receive(item, ward, b["OLD"], 5)
    _receive(item, ward, b["NEW"], 20)
    p = new_doc("Healthcare Patient", first_name="Ada", last_name="Obi", gender="Female", date_of_birth=date(1990, 1, 1), registration_date=T, mobile="08030000000").insert(ignore_permissions=True)
    spec = velora.get_list("Medical Specialty", fields=["name"], limit=1)
    if not spec:
        spec = [new_doc("Medical Specialty", specialty_name="General").insert(ignore_permissions=True)]
    def person(first, kind, lic):
        return new_doc("Healthcare Practitioner", first_name=first, last_name="T", practitioner_type=kind, mobile="0803", email=f"{first.lower()}@x.test", primary_specialty=spec[0]["name"] if isinstance(spec[0], dict) else spec[0].name,
                       medical_license_number=lic, user=f"{first.lower()}@x.test").insert(ignore_permissions=True)
    doctor, pharmacist = person("Doc", "Physician", "MD1"), person("Pharm", "Pharmacist", "PH1")
    rx = new_doc("Prescription", patient=p.name, prescription_date=T, practitioner=doctor.name,
                 prescription_items=[{"medication": med.name, "dosage": "1", "frequency": "TDS", "quantity": 8}]).insert(ignore_permissions=True)
    rx.submit(ignore_permissions=True)
    return item, med, ward, b, p, rx, pharmacist


def test_dispensing_issues_stock_through_the_erp_and_cancelling_returns_it(books):
    from tests.conftest import as_user
    item, med, ward, b, p, rx, pharmacist = _dispense_setup(books)
    s = get_doc("CareMatrix Settings", "CareMatrix Settings"); s.enable_auto_billing = 1; s.save(ignore_permissions=True)
    with as_user(pharmacist.user, "System Manager"):
        d = new_doc("Pharmacy Dispensing", patient=p.name, dispensing_date=T, dispensing_time="10:00:00", prescription=rx.name, pharmacist=pharmacist.name, warehouse=ward.name,
                    prescription_verified=1, allergies_checked=1, dosage_verified=1, drug_interactions_checked=1, patient_counseled=1,
                    dispensed_items=[{"medication": med.name, "dispensed_quantity": 8}])
        d.insert(ignore_permissions=True)
        d.submit(ignore_permissions=True)
        d = get_doc("Pharmacy Dispensing", d.name)
        assert d.delivery_note and get_doc("Delivery Note", d.delivery_note).docstatus == 1
        assert not host.get_all("Stock Entry", filters={"stock_entry_type": "Material Issue"})   # no second stock document: dispensing issues one Delivery Note, nothing else
        assert [(r.stock_batch, r.dispensed_quantity) for r in d.dispensed_items] == [(b["OLD"].name, 5), (b["NEW"].name, 3)]
        assert get_stock_balance(item.name, ward.name, batch=b["OLD"].name)["qty"] == 0 and get_stock_balance(item.name, ward.name, batch=b["NEW"].name)["qty"] == 17
        inv_name = host.db.get_value("Patient Invoice Item", {"reference_doctype": "Pharmacy Dispensing", "reference_name": d.name}, "parent")
        assert inv_name, "the dispensing was charged"
        inv = get_doc("Patient Invoice", inv_name)
        assert {r.item_code for r in inv.invoice_items} == {item.name}                      # billed on the medicine's own ERP stock item
        inv.due_date = T + timedelta(days=7)
        inv.submit(ignore_permissions=True)                                                  # the ERP Sales Invoice does not issue stock a second time
        assert host.db.exists("Sales Invoice", get_doc("Patient Invoice", inv_name).sales_invoice)
        assert get_stock_balance(item.name, ward.name, batch=b["NEW"].name)["qty"] == 17
        with pytest.raises(Exception, match="Cancel those first"):                    # the sale and the stock-out are reversed together, never one alone
            get_doc("Pharmacy Dispensing", d.name).cancel(ignore_permissions=True)
        inv = get_doc("Patient Invoice", inv_name)
        inv.cancel_reason = "Test"
        inv.cancel(ignore_permissions=True)
        d.cancel(ignore_permissions=True)
        assert get_stock_balance(item.name, ward.name, batch=b["OLD"].name)["qty"] == 5 and stock.total_available(med.name) == 25


def test_vaccination_takes_one_dose_from_erp_stock_and_cancelling_returns_it(books):
    from tests.conftest import as_user
    item, med, ward, b, p, rx, pharmacist = _dispense_setup(books)
    s = get_doc("CareMatrix Settings", "CareMatrix Settings"); s.enable_auto_billing = 1; s.save(ignore_permissions=True)
    route = new_doc("Route of Administration", route_name="Intramuscular").insert(ignore_permissions=True)
    with as_user(pharmacist.user, "System Manager"):
        r = new_doc("Patient Immunization Record", patient=p.name, immunization_date=T, administered_by=pharmacist.name, vaccine=med.name, batch_number="NEW", dose_number=1,
                    route=route.name, consent_obtained=1)
        r.insert(ignore_permissions=True)
        r.submit(ignore_permissions=True)
        r = get_doc("Patient Immunization Record", r.name)
        assert r.stock_deducted and r.delivery_note and r.stock_batch == b["NEW"].name
        assert get_stock_balance(item.name, ward.name, batch=b["NEW"].name)["qty"] == 19
        inv_name = host.db.get_value("Patient Invoice Item", {"reference_doctype": "Patient Immunization Record", "reference_name": r.name}, "parent")
        assert inv_name, "the dose was billed from the vaccination record"
        inv = get_doc("Patient Invoice", inv_name); inv.due_date = T + timedelta(days=7); inv.submit(ignore_permissions=True)
        with pytest.raises(Exception, match="Cancel those first"):
            get_doc("Patient Immunization Record", r.name).cancel(ignore_permissions=True)
        inv = get_doc("Patient Invoice", inv_name); inv.cancel_reason = "Test"; inv.cancel(ignore_permissions=True)
        r.cancel(ignore_permissions=True)
        assert get_stock_balance(item.name, ward.name, batch=b["NEW"].name)["qty"] == 20


def test_a_stock_medicine_cannot_be_typed_onto_a_bill(books):
    """Billing a stock item without dispensing it would sell stock that never left: refused, with the way to do it properly."""
    item, med, ward, b, p, rx, pharmacist = _dispense_setup(books)
    inv = new_doc("Patient Invoice", patient=p.name, invoice_date=T, due_date=T + timedelta(days=7),
                  invoice_items=[{"item_code": item.name, "uom": "Nos", "item_name": "Amoxicillin", "kind": "Pharmacy", "service_date": T, "qty": 1, "rate": 75}])
    inv.insert(ignore_permissions=True)
    with pytest.raises(Exception, match="Bill it by dispensing it"):
        inv.submit(ignore_permissions=True)
