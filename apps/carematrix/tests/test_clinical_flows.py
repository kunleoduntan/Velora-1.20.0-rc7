"""Clinical safety rules, exercised end to end through the real controllers."""
from datetime import date, timedelta
import pytest
import velora
from velora import new_doc, get_doc

T = date.today()


def _spec():
    got = velora.get_list("Medical Specialty", fields=["name"], limit=1)
    return got[0]["name"] if got else new_doc("Medical Specialty", specialty_name="General").insert(ignore_permissions=True).name


def _form():
    got = velora.get_list("Dosage Form", fields=["name"], limit=1)
    return got[0]["name"] if got else new_doc("Dosage Form", dosage_form_name="Tablet").insert(ignore_permissions=True).name


def doctor(first="Doc", lic="MD1"):
    return new_doc("Healthcare Practitioner", first_name=first, last_name="T", practitioner_type="Physician", mobile="0803", email=f"{first.lower()}@x.test", primary_specialty=_spec(),
                   medical_license_number=lic, registration_number=f"R-{lic}", user=f"{first.lower()}@x.test").insert(ignore_permissions=True)


def patient(first="Ada", allergies=()):
    p = new_doc("Healthcare Patient", first_name=first, last_name="Obi", gender="Female", date_of_birth=date(1990, 1, 1), registration_date=T, mobile="08030000000",
                allergies=[{"allergen": a, "allergy_type": "Drug", "severity": "Severe", "status": "Active"} for a in allergies])
    return p.insert(ignore_permissions=True)


def drug(code, name, generic, interacts=()):
    return new_doc("Healthcare Medication", medication_code=code, medication_name=name, generic_name=generic, strength="1", dosage_form=_form(),
                   drug_drug_interactions=[{"interacting_medication": m, "interaction_type": "Drug-Drug", "severity": sev, "description": "Bleeding risk"} for m, sev in interacts]).insert(ignore_permissions=True)


def rx(p, d, *meds):
    return new_doc("Prescription", patient=p.name, prescription_date=T, practitioner=d.name,
                   prescription_items=[{"medication": m.name, "dosage": "1", "frequency": "TDS", "quantity": 6} for m in meds]).insert(ignore_permissions=True)


def test_a_recorded_allergy_blocks_signing_until_the_prescriber_documents_an_override(books):
    d, p = doctor(), patient(allergies=("Penicillin",))
    pen = drug("PEN", "Penicillin V", "Penicillin")
    r = rx(p, d, pen)
    with pytest.raises(Exception, match="(?i)allerg"):
        r.submit(ignore_permissions=True)
    r.allergy_override_reason, r.allergy_override_by = "Tolerated before, desensitised under supervision", d.name
    r.save(ignore_permissions=True)
    r.submit(ignore_permissions=True)
    assert get_doc("Prescription", r.name).status == "Prescribed"


def test_a_major_interaction_is_found_whichever_drug_lists_it_and_blocks_signing(books):
    d, p = doctor(), patient()
    war = drug("WAR", "Warfarin", "Warfarin")
    asp = drug("ASP", "Aspirin", "Aspirin", interacts=[(war.name, "Major")])           # only aspirin's record lists the pair
    r = rx(p, d, war, asp)
    assert r.has_serious_interaction and "Warfarin" in r.interaction_alert
    with pytest.raises(Exception, match="(?i)interaction"):
        r.submit(ignore_permissions=True)
    r.allergy_override_reason, r.allergy_override_by = "INR monitored twice weekly", d.name
    r.save(ignore_permissions=True)
    r.submit(ignore_permissions=True)


def test_a_new_prescription_is_checked_against_what_the_patient_already_holds(books):
    d, p = doctor(), patient()
    war = drug("WAR", "Warfarin", "Warfarin")
    asp = drug("ASP", "Aspirin", "Aspirin", interacts=[(war.name, "Major")])
    first = rx(p, d, war)
    first.submit(ignore_permissions=True)
    second = rx(p, d, asp)
    assert second.has_serious_interaction and first.name in second.interaction_alert
    minor = drug("PCM", "Paracetamol", "Paracetamol", interacts=[(war.name, "Minor")])
    assert not rx(p, d, minor).has_serious_interaction                                   # a minor pair is shown but never blocks


_LAB_MAKER = {}


@pytest.fixture(autouse=True)
def _fresh_maker():
    _LAB_MAKER.clear()
    yield


def _lab_result(p, rows):
    from tests.test_smoke_all_doctypes import Maker
    mk = _LAB_MAKER.setdefault("mk", Maker())
    mk.made.pop("Lab Test Request", None)
    doc = mk.build("Lab Test Result")
    doc.patient = p.name
    tech = velora.get_list("Healthcare Practitioner", filters={"first_name": "Tech"}, fields=["name"], limit=1)
    doc.performed_by = tech[0]["name"] if tech else doctor("Tech", "LT1").name
    doc.performed_date = doc.performed_date or T
    doc.test_results = []
    for r in rows:
        doc.append("test_results", {"data_type": "Numeric", "parameter_name": "Potassium", "low_normal": 3.5, "high_normal": 5.1, "critical_low": 2.5, "critical_high": 6.5, **r})
    return doc.insert(ignore_permissions=True)


def test_a_lab_result_is_banded_flagged_critical_and_can_be_saved_again(books):
    p = patient()
    res = _lab_result(p, [{"result_value": "7.1"}])
    assert res.test_results[0].interpretation == "Critical High" and res.critical_value and res.overall_result == "Critical"
    res.save(ignore_permissions=True)                                           # a second save used to fail: the release-chain guard read a flag that did not exist
    ok = _lab_result(p, [{"result_value": "4.2"}, {"result_value": "4,2", "parameter_name": "Sodium-ish"}])
    assert ok.overall_result == "Normal" and not ok.critical_value
    low = _lab_result(p, [{"result_value": "3.0"}])
    assert low.test_results[0].interpretation == "Low" and low.overall_result == "Abnormal"


def test_verification_fields_cannot_be_typed_in_directly(books):
    p, d = patient(), doctor()
    res = _lab_result(p, [{"result_value": "4.2"}])
    res.verified_by = d.name
    with pytest.raises(Exception, match="Verify / Approve"):
        res.save(ignore_permissions=True)


def test_deposits_are_taken_counted_and_refunded_through_the_patient_payment_record(books):
    from carematrix.carematrix.doctype.patient_payment import patient_payment as pp
    s = get_doc("CareMatrix Settings", "CareMatrix Settings")
    p = patient("Dep")
    name = pp.take_deposit(p.name, 5000, "Cash", purpose="Advance Payment")
    assert get_doc("Patient Payment", name).docstatus == 1
    assert pp.get_deposit_summary(p.name)["held"] == 5000
    pp.refund_deposit(p.name, 2000, "Cash", "Not needed")
    assert pp.get_deposit_summary(p.name)["held"] == 3000
    with pytest.raises(Exception, match="at most"):
        pp.refund_deposit(p.name, 9000, "Cash", "Too much")


def _ward_and_beds(**ward):
    from tests.test_smoke_all_doctypes import Maker
    mk = Maker()
    mk.made["_n"] = None
    _ward_and_beds.n = getattr(_ward_and_beds, "n", 0) + 1
    w = mk.build("Ward")
    w.update({"accepts_elective": 1, "accepts_emergency": 1, "ward_name": f"Ward {_ward_and_beds.n}", "ward_code": f"W{_ward_and_beds.n}", **ward})
    w.insert(ignore_permissions=True)
    beds = []
    for _i in range(2):
        b = mk.build("Bed")
        b.update({"ward": w.name, "status": "Available", "daily_rate": 100 * (len(beds) + 1), "bed_number": f"B{_ward_and_beds.n}-{len(beds)}", "bed_id": f"BID{_ward_and_beds.n}-{len(beds)}", "patient": None})
        beds.append(b.insert(ignore_permissions=True))
    return w, beds


def _admit(p, d, ward, bed, adm_type="Emergency"):
    from tests.test_smoke_all_doctypes import Maker
    a = Maker().build("Patient Admission")
    a.update({"patient": p.name, "admitting_practitioner": d.name, "ward": ward.name, "bed": bed.name, "admission_type": adm_type, "admission_consent_obtained": 1, "admission_date": T,
              "admission_time": "08:00:00"})
    return a.insert(ignore_permissions=True)


def test_an_admission_occupies_its_bed_once_and_a_transfer_obeys_the_ward_rules(books):
    from carematrix.carematrix.doctype.patient_admission import patient_admission as pa
    p, d = patient("Eve"), doctor()
    general, (b1, b2) = _ward_and_beds()
    male_only, (m1, _m2) = _ward_and_beds(gender_restrictions="Male Only")
    a = _admit(p, d, general, b1)
    a.submit(ignore_permissions=True)
    assert get_doc("Bed", b1.name).status == "Occupied"
    other = patient("Fay")
    with pytest.raises(Exception, match="(?i)bed|occup"):                         # two admissions never share a bed
        _admit(other, d, general, b1).submit(ignore_permissions=True)
    with pytest.raises(Exception, match="male patients only"):                    # a woman cannot be moved into a male-only ward either
        pa.transfer_bed(a.name, m1.name, "Test")
    assert get_doc("Bed", b1.name).status == "Occupied"
    pa.transfer_bed(a.name, b2.name, "Nearer the nurses")
    assert get_doc("Bed", b2.name).status == "Occupied" and get_doc("Bed", b1.name).status != "Occupied"
    assert float(get_doc("Patient Admission", a.name).bed_daily_rate) == 200


def test_discharge_closes_the_admission_and_frees_the_bed(books):
    from tests.test_smoke_all_doctypes import Maker
    p, d = patient("Gia"), doctor()
    ward, (b1, _b2) = _ward_and_beds()
    a = _admit(p, d, ward, b1)
    a.submit(ignore_permissions=True)
    dis = Maker().build("Patient Discharge")
    dis.update({"patient": p.name, "admission": a.name, "discharging_practitioner": d.name, "discharge_date": T, "discharge_time": "17:00:00", "discharge_diagnosis": "Malaria", "condition_on_discharge": "Improved", "medication_reconciliation_completed": 1})
    dis.insert(ignore_permissions=True)
    dis.submit(ignore_permissions=True)
    assert get_doc("Patient Admission", a.name).admission_status == "Discharged"
    assert get_doc("Bed", b1.name).status != "Occupied"
    with pytest.raises(Exception, match="(?i)cancel|discharged"):                  # a discharged admission cannot be cancelled underneath its bill
        get_doc("Patient Admission", a.name).cancel(ignore_permissions=True)


def _supply_setup(books):
    from tests.test_pharmacy_stock import _stock_books, _receive
    item, med, ward, quarantine, b = _stock_books(books)
    _receive(item, ward, b["NEW"], 20)
    s = get_doc("CareMatrix Settings", "CareMatrix Settings")
    s.enable_auto_billing = 1
    s.save(ignore_permissions=True)
    item = get_doc("Inventory Item", item.name)
    item.pricing_mode, item.standard_selling_rate = "Fixed Price", 80
    item.save(ignore_permissions=True)
    return item, ward, b


def test_supplies_used_on_a_patient_take_one_delivery_note_and_one_charge_and_cancelling_reverses_both(books):
    from carematrix.utils import stock
    from carematrix import host
    item, ward, b = _supply_setup(books)
    p = patient("Sup")
    sc = new_doc("Supply Consumption", consumption_date=T, consumed_by=doctor().name, consumption_time="09:00:00", patient=p.name, billable=1, source_warehouse=ward.name,
                 consumption_items=[{"item_code": item.name, "quantity_consumed": 2, "batch_no": b["NEW"].name}]).insert(ignore_permissions=True)
    sc.submit(ignore_permissions=True)
    sc = get_doc("Supply Consumption", sc.name)
    assert sc.delivery_note and get_doc("Delivery Note", sc.delivery_note).docstatus == 1 and not sc.erp_stock_entry
    assert stock.total_available.__name__ and host.db.get_value("Patient Invoice Item", {"reference_doctype": "Supply Consumption", "reference_name": sc.name}, "item_code") == item.name
    sc.cancel(ignore_permissions=True)
    assert get_doc("Delivery Note", sc.delivery_note).docstatus == 2
    assert not host.db.exists("Patient Invoice Item", {"reference_doctype": "Supply Consumption", "reference_name": sc.name})


def test_supplies_used_by_the_hospital_take_one_erp_stock_entry_and_a_service_cannot_be_consumed(books):
    from carematrix import catalogue
    item, ward, b = _supply_setup(books)
    _free_account(books)
    who = doctor().name
    sc = new_doc("Supply Consumption", consumption_date=T, consumed_by=who, consumption_time="09:00:00", billable=0, source_warehouse=ward.name,
                 consumption_items=[{"item_code": item.name, "quantity_consumed": 3, "batch_no": b["NEW"].name}]).insert(ignore_permissions=True)
    sc.submit(ignore_permissions=True)
    sc = get_doc("Supply Consumption", sc.name)
    assert sc.erp_stock_entry and not sc.delivery_note
    assert get_doc("Stock Entry", sc.erp_stock_entry).stock_entry_type == "Material Issue"
    service = catalogue.service_item("Consultation", "CONS", "Consultation")
    with pytest.raises(Exception, match="not a stock item"):
        new_doc("Supply Consumption", consumption_date=T, consumed_by=who, consumption_time="09:00:00", billable=0, source_warehouse=ward.name, consumption_items=[{"item_code": service, "quantity_consumed": 1}]).insert(ignore_permissions=True)


def test_a_medical_error_of_any_type_gets_a_valid_class(books):
    from tests.test_smoke_all_doctypes import Maker
    mk = Maker()
    for n, kind in enumerate(("Transfusion — Reaction", "Privacy Breach", "Handoff Error", "Other")):
        e = mk.build("Medical Error Report")
        e.error_type = kind
        e.insert(ignore_permissions=True)
        assert e.error_class and e.error_class != "Clinical Error"


def _posted(entry_name):
    """(account -> (debit, credit)) of the ERP posting made for a Stock Entry."""
    from velora import get_list
    entry = get_doc("Stock Entry", entry_name)
    batch = get_doc("Financial Posting Batch", entry.inventory_posting_batch)
    out = {}
    for ln in (batch.get("lines") or batch.get("entries") or []):
        out[ln.account] = (float(ln.debit or 0), float(ln.credit or 0))
    return out


def test_a_medicine_given_free_is_one_stock_entry_debiting_the_free_issue_account_and_crediting_inventory(books):
    from tests.test_pharmacy_stock import _dispense_setup
    from tests.conftest import as_user
    item, med, ward, b, p, rx, pharmacist = _dispense_setup(books)
    from carematrix import host
    from tests.test_pharmacy_stock import _stock_books  # noqa: F401
    grp = new_doc("Account Group", group_code="FREEX", group_name="Free issues", root_type="Expense", is_group=0).insert(ignore_permissions=True)
    acct = new_doc("Account", account_code="5590", account_name="Medicines given free", account_group=grp.name, account_type="OPERATING_EXPENSE", allow_manual_posting=1).insert(ignore_permissions=True)
    s = get_doc("CareMatrix Settings", "CareMatrix Settings")
    s.free_issue_account, s.enable_auto_billing = acct.name, 1
    s.save(ignore_permissions=True)
    with as_user(pharmacist.user, "System Manager"):
        d = new_doc("Pharmacy Dispensing", patient=p.name, dispensing_date=T, dispensing_time="10:00:00", prescription=rx.name, pharmacist=pharmacist.name, warehouse=ward.name,
                    prescription_verified=1, allergies_checked=1, dosage_verified=1, drug_interactions_checked=1, patient_counseled=1,
                    free_of_charge=1, dispensed_items=[{"medication": med.name, "dispensed_quantity": 8}])
        d.insert(ignore_permissions=True)
        with pytest.raises(Exception, match="reason"):
            d.submit(ignore_permissions=True)
        d.free_issue_reason = "Charity"
        d.save(ignore_permissions=True)
        d.submit(ignore_permissions=True)
        d = get_doc("Pharmacy Dispensing", d.name)
        assert d.stock_entry and not d.delivery_note
        assert get_doc("Stock Entry", d.stock_entry).stock_entry_type == "Material Issue"
        posted = _posted(d.stock_entry)
        assert posted[acct.name][0] > 0 and posted[acct.name][1] == 0                    # Dr the free issue account
        assert any(cr > 0 for a, (dr, cr) in posted.items() if a != acct.name)            # Cr inventory
        assert not host.db.exists("Patient Invoice Item", {"reference_doctype": "Pharmacy Dispensing", "reference_name": d.name})   # nothing billed
        d.cancel(ignore_permissions=True)
        assert get_doc("Stock Entry", d.stock_entry).docstatus == 2


def _free_account(books):
    grp = new_doc("Account Group", group_code="FREEX", group_name="Free issues", root_type="Expense", is_group=0).insert(ignore_permissions=True)
    acct = new_doc("Account", account_code="5590", account_name="Medicines given free", account_group=grp.name, account_type="OPERATING_EXPENSE", allow_manual_posting=1).insert(ignore_permissions=True)
    s = get_doc("CareMatrix Settings", "CareMatrix Settings")
    s.free_issue_account, s.enable_auto_billing = acct.name, 1
    s.save(ignore_permissions=True)
    return acct


def test_an_unpriced_medicine_is_refused_for_sale_but_can_be_given_free_and_a_free_vaccine_is_one_stock_entry(books):
    from tests.test_pharmacy_stock import _dispense_setup
    from tests.conftest import as_user
    from carematrix import host
    item, med, ward, b, p, rx, pharmacist = _dispense_setup(books)
    acct = _free_account(books)
    m = get_doc("Healthcare Medication", med.name)
    m.selling_price = 0
    m.save(ignore_permissions=True)
    with as_user(pharmacist.user, "System Manager"):
        d = new_doc("Pharmacy Dispensing", patient=p.name, dispensing_date=T, dispensing_time="10:00:00", prescription=rx.name, pharmacist=pharmacist.name, warehouse=ward.name,
                    prescription_verified=1, allergies_checked=1, dosage_verified=1, drug_interactions_checked=1, patient_counseled=1, dispensed_items=[{"medication": med.name, "dispensed_quantity": 2}])
        d.insert(ignore_permissions=True)
        with pytest.raises(Exception, match="Free of Charge"):
            d.submit(ignore_permissions=True)
        route = new_doc("Route of Administration", route_name="Intramuscular").insert(ignore_permissions=True)
        r = new_doc("Patient Immunization Record", patient=p.name, immunization_date=T, administered_by=pharmacist.name, vaccine=med.name, batch_number="NEW", dose_number=1,
                    route=route.name, consent_obtained=1, free_of_charge=1, free_issue_reason="Programme (Government or NGO)")
        r.insert(ignore_permissions=True)
        r.submit(ignore_permissions=True)
        r = get_doc("Patient Immunization Record", r.name)
        assert r.stock_entry and not r.delivery_note and get_doc("Stock Entry", r.stock_entry).stock_entry_type == "Material Issue"
        assert _posted(r.stock_entry)[acct.name][0] > 0
        assert not host.db.exists("Patient Invoice Item", {"reference_doctype": "Patient Immunization Record", "reference_name": r.name})
        r.cancel(ignore_permissions=True)
        assert get_doc("Stock Entry", r.stock_entry).docstatus == 2


def test_a_donation_received_is_the_erp_stock_entry_debiting_inventory_and_crediting_the_donation_account(books):
    from tests.test_pharmacy_stock import _stock_books
    item, med, ward, quarantine, b = _stock_books(books)
    grp = new_doc("Account Group", group_code="DONI", group_name="Donations", root_type="Income", is_group=0).insert(ignore_permissions=True)
    donations = new_doc("Account", account_code="4590", account_name="Donated stock", account_group=grp.name, account_type="OTHER_INCOME", allow_manual_posting=1).insert(ignore_permissions=True)
    e = new_doc("Stock Entry", stock_entry_type="Material Receipt", posting_date=T, warehouse=ward.name, source_account=donations.name, remarks="Donated by the Ministry",
                lines=[{"item_code": item.name, "quantity": 10, "batch": b["NEW"].name, "basic_rate": 50}]).insert(ignore_permissions=True)
    e.submit(ignore_permissions=True)
    posted = _posted(e.name)
    assert posted[donations.name][1] > 0 and posted[donations.name][0] == 0
    assert any(dr > 0 for a, (dr, cr) in posted.items() if a != donations.name)


def test_supplies_given_to_a_patient_without_a_bill_need_a_reason_and_charge_the_free_issue_account(books):
    item, ward, b = _supply_setup(books)
    acct = _free_account(books)
    who, p = doctor().name, patient("Fre")
    sc = new_doc("Supply Consumption", consumption_date=T, consumed_by=who, consumption_time="09:00:00", patient=p.name, billable=0, source_warehouse=ward.name,
                 consumption_items=[{"item_code": item.name, "quantity_consumed": 1, "batch_no": b["NEW"].name}])
    with pytest.raises(Exception, match="reason"):
        sc.insert(ignore_permissions=True)
    sc.free_issue_reason = "Charity"
    sc.insert(ignore_permissions=True)
    sc.submit(ignore_permissions=True)
    assert _posted(get_doc("Supply Consumption", sc.name).erp_stock_entry)[acct.name][0] > 0


def test_a_dose_over_the_medication_limits_blocks_signing_until_overridden(books):
    d, p = doctor(), patient()
    pcm = new_doc("Healthcare Medication", medication_code="PCM", medication_name="Paracetamol", generic_name="Paracetamol", strength="500 mg", dosage_form=_form(),
                  max_single_dose=1000, dose_units="mg", maximum_daily_dose="4000 mg", minimum_age=2).insert(ignore_permissions=True)
    ok = new_doc("Prescription", patient=p.name, prescription_date=T, practitioner=d.name,
                 prescription_items=[{"medication": pcm.name, "dosage": "500 mg", "frequency": "TDS", "quantity": 9}]).insert(ignore_permissions=True)
    assert not ok.has_serious_interaction
    ok.submit(ignore_permissions=True)
    over = new_doc("Prescription", patient=p.name, prescription_date=T, practitioner=d.name,
                   prescription_items=[{"medication": pcm.name, "dosage": "1500 mg", "frequency": "TDS", "quantity": 9}]).insert(ignore_permissions=True)
    assert over.has_serious_interaction and "single-dose limit" in over.interaction_alert
    with pytest.raises(Exception, match="(?i)dose limit|safety alerts"):
        over.submit(ignore_permissions=True)
    daily = new_doc("Prescription", patient=p.name, prescription_date=T, practitioner=d.name,
                    prescription_items=[{"medication": pcm.name, "dosage": "1000 mg", "frequency": "Q4H", "quantity": 12}]).insert(ignore_permissions=True)
    assert "daily limit" in daily.interaction_alert
    tablets = new_doc("Prescription", patient=p.name, prescription_date=T, practitioner=d.name,
                      prescription_items=[{"medication": pcm.name, "dosage": "2 tablets", "frequency": "TDS", "quantity": 9}]).insert(ignore_permissions=True)
    assert not tablets.has_serious_interaction                                          # a dose in tablets cannot be compared with a limit in mg: not guessed
    baby = new_doc("Healthcare Patient", first_name="Bo", last_name="Obi", gender="Male", date_of_birth=date.today() - timedelta(days=200), registration_date=T, mobile="08030000001").insert(ignore_permissions=True)
    young = new_doc("Prescription", patient=baby.name, prescription_date=T, practitioner=d.name,
                    prescription_items=[{"medication": pcm.name, "dosage": "250 mg", "frequency": "TDS", "quantity": 9}]).insert(ignore_permissions=True)
    assert "minimum age" in young.interaction_alert


def test_the_dashboard_summaries_run_and_group_correctly(books):
    """Five summaries (claims, samples, radiology, discharges, PACS) used grouped queries the host did not run."""
    from tests.test_smoke_all_doctypes import Maker
    from carematrix import host
    from carematrix.carematrix.doctype.insurance_claim import insurance_claim
    from carematrix.carematrix.doctype.lab_sample_collection import lab_sample_collection
    from carematrix.carematrix.doctype.radiology_report import radiology_report
    from carematrix.carematrix.doctype.patient_discharge import patient_discharge
    from carematrix.carematrix.doctype.pacs_integration_log import pacs_integration_log
    for fn in (insurance_claim.get_claim_pipeline, lab_sample_collection.get_daily_sample_count, radiology_report.get_radiology_report_stats,
               patient_discharge.get_discharge_summary_stats, pacs_integration_log.get_pacs_dashboard_stats):
        assert isinstance(fn(), list)
    mk = Maker()
    for _i in range(3):
        mk.made.pop("PACS Integration Log", None)
        row = mk.build("PACS Integration Log")
        row.update({"operation_type": "Store", "log_date": T})
        row.insert(ignore_permissions=True)
    stats = pacs_integration_log.get_pacs_dashboard_stats()
    assert len(stats) == 1 and stats[0]["total_events"] == 3 and stats[0]["event_type"] == "Store"


def test_a_visit_places_its_orders_bills_the_lab_and_can_be_cancelled_once_its_orders_are_undone(books):
    from tests.test_smoke_all_doctypes import Maker
    from carematrix import host
    p, d = patient(), doctor()
    mk = Maker()
    master = mk.build("Lab Test Master")
    master.update({"is_active": 1, "standard_rate": 1500})
    master.insert(ignore_permissions=True)
    med, diag = drug("AMX", "Amoxicillin", "Amoxicillin"), mk.build("Clinical Diagnosis").insert(ignore_permissions=True)
    s = get_doc("CareMatrix Settings", "CareMatrix Settings")
    s.enable_auto_billing = 1
    s.save(ignore_permissions=True)
    e = mk.build("Patient Encounter")
    e.update({"patient": p.name, "practitioner": d.name, "chief_complaint": "Fever for 3 days"})
    for table, row in (("diagnoses", {"diagnosis": diag.name, "diagnosis_type": "Primary"}), ("lab_tests", {"lab_test": master.name, "priority": "Routine"}),
                       ("prescriptions", {"medication": med.name, "dosage": "500 mg", "frequency": "TDS", "duration": 5, "duration_unit": "Days", "quantity": 15})):
        e.append(table, row)
    e.insert(ignore_permissions=True)
    e.submit(ignore_permissions=True)
    lab = host.get_all("Lab Test Request", filters={"encounter": e.name}, pluck="name")
    assert len(lab) == 1 and len(host.get_all("Prescription", filters={"encounter": e.name, "docstatus": 0}, pluck="name")) == 1
    assert host.db.get_value("Patient Invoice Item", {"reference_doctype": "Lab Test Request", "reference_name": lab[0]}, "item_name")
    with pytest.raises(Exception, match="Cancel those first"):                       # an order in progress holds the visit
        get_doc("Patient Encounter", e.name).cancel(ignore_permissions=True)
    get_doc("Lab Test Request", lab[0]).cancel(ignore_permissions=True)
    get_doc("Patient Encounter", e.name).cancel(ignore_permissions=True)
    assert not host.get_all("Prescription", filters={"encounter": e.name}, pluck="name")      # the draft prescription went with it


def test_a_radiology_study_makes_its_report_and_a_critical_finding_needs_its_loop_closed(books):
    from tests.test_smoke_all_doctypes import Maker
    from tests.conftest import as_user
    from carematrix import host
    p, d, tech = patient(), doctor(), doctor("Tech", "T1")
    mk = Maker()
    rq = mk.build("Radiology Request")
    rq.update({"patient": p.name})
    rq.insert(ignore_permissions=True)
    rq.submit(ignore_permissions=True)
    mk.made["Radiology Request"] = rq.name
    st = mk.build("Radiology Study")
    st.update({"patient": p.name, "radiology_request": rq.name, "examination_performed_date": T, "examination_performed_time": "10:00:00", "performing_technician": tech.name})
    st.insert(ignore_permissions=True)
    st.submit(ignore_permissions=True)
    shells = host.get_all("Radiology Report", filters={"radiology_study": st.name}, pluck="name")
    assert len(shells) == 1                                                                  # signing the study opens its report: nobody re-enters it
    rp = get_doc("Radiology Report", shells[0])
    rp.update({"reporting_radiologist": d.name, "technique": "PA chest", "findings": "Large right pneumothorax", "impression": "Tension pneumothorax", "critical_findings": 1})
    rp.save(ignore_permissions=True)
    assert "pneumothorax" in (rp.suggested_critical_terms or "").lower()
    with as_user(d.user, "System Manager"):
        with pytest.raises(Exception, match="critical finding needs a record"):
            get_doc("Radiology Report", rp.name).finalise()
        r = get_doc("Radiology Report", rp.name)
        r.update({"critical_finding_details": "Pneumothorax", "communicated_to": d.name, "communication_date": T, "communication_method": "Phone"})
        r.save(ignore_permissions=True)
        assert get_doc("Radiology Report", rp.name).finalise()["status"] == "Final"
        get_doc("Radiology Report", rp.name).submit(ignore_permissions=True)
        assert get_doc("Radiology Study", st.name).study_status == "Reported"
        assert get_doc("Radiology Report", rp.name).acknowledge_critical()["acknowledged"]


def test_a_dose_cannot_be_given_against_a_held_order_and_holding_removes_future_doses(books):
    from tests.test_smoke_all_doctypes import Maker
    from tests.conftest import as_user
    from carematrix import host
    p, d = patient("Mar"), doctor()
    ward, (b1, _b) = _ward_and_beds()
    a = _admit(p, d, ward, b1)
    a.submit(ignore_permissions=True)
    med = drug("CEF", "Ceftriaxone", "Ceftriaxone")
    o = Maker().build("Medication Order")
    o.update({"patient": p.name, "admission": a.name, "prescriber": d.name, "medication": med.name,
              "frequency": "Three Times Daily", "dose": 1, "dose_unit": "g", "start_date": T, "order_type": "Inpatient"})
    o.insert(ignore_permissions=True)
    with as_user(d.user, "System Manager"):
        assert get_doc("Medication Order", o.name).verify_order()["status"] == "Verified"
    mars = host.get_all("Medication Administration Record", filters={"medication_order": o.name}, pluck="name")
    assert mars
    # an order put on hold clears its future doses
    with as_user(d.user, "System Manager"):
        assert get_doc("Medication Order", o.name).hold_order("Query dose")["status"] == "On Hold"
    assert not host.get_all("Medication Administration Record", filters={"medication_order": o.name}, pluck="name")
    # a dose that survives (already open on the chart) still cannot be given against a non-verified order
    mar = get_doc("Medication Administration Record", mars[0]) if host.db.exists("Medication Administration Record", mars[0]) else None
    if mar is None:
        mar = Maker().build("Medication Administration Record")
        mar.update({"medication_order": o.name, "patient": p.name, "administered": 1, "administered_by": d.name})
    else:
        mar.update({"administered": 1, "administered_by": d.name})
    with pytest.raises(Exception, match="verified order"):
        mar.validate_administration_requirements()


def test_a_lab_request_flows_from_sample_to_signed_result_and_a_critical_value_reaches_the_clinician(books):
    from tests.test_smoke_all_doctypes import Maker
    from tests.conftest import as_user
    from carematrix import host
    from carematrix.carematrix.doctype.lab_sample_collection.lab_sample_collection import mark_collected, mark_received
    p, d, tech = patient("Lab"), doctor(), doctor("Tech", "LT9")
    mk = Maker()
    master = mk.build("Lab Test Master")
    master.update({"is_active": 1, "standard_rate": 1500})
    master.insert(ignore_permissions=True)
    req = mk.build("Lab Test Request")
    req.update({"patient": p.name, "practitioner": d.name})
    req.requested_tests = []
    req.append("requested_tests", {"lab_test": master.name, "priority": "Routine"})
    req.insert(ignore_permissions=True)
    req.submit(ignore_permissions=True)
    sc = host.get_all("Lab Sample Collection", filters={"lab_request": req.name}, fields=["name", "collection_status"])
    assert len(sc) == 1 and sc[0]["collection_status"] == "Scheduled"           # the scheduled collection needs no collector yet
    with as_user(tech.user, "System Manager"):
        mark_collected(sc[0]["name"], collected_by=tech.name)
        mark_received(sc[0]["name"])
    assert host.db.get_value("Lab Test Request", req.name, "request_status") == "In Progress"
    mk.made.pop("Lab Test Request", None)
    r = mk.build("Lab Test Result")
    r.update({"patient": p.name, "lab_request": req.name, "test_master": master.name, "performed_by": tech.name, "performed_date": T, "requesting_practitioner": d.name})
    r.test_results = []
    r.append("test_results", {"data_type": "Numeric", "parameter_name": "Potassium", "result_value": "7.0", "low_normal": 3.5, "high_normal": 5.1, "critical_low": 2.5, "critical_high": 6.5})
    r.insert(ignore_permissions=True)
    assert r.critical_value
    with pytest.raises(Exception, match="cannot verify"):                        # the tester cannot sign their own result
        with as_user(tech.user, "System Manager"):
            get_doc("Lab Test Result", r.name).verify()
    with as_user(d.user, "System Manager"):
        assert get_doc("Lab Test Result", r.name).verify()["status"] == "Verified"
        assert get_doc("Lab Test Result", r.name).approve()["status"] == "Approved"
    get_doc("Lab Test Result", r.name).submit(ignore_permissions=True)
    assert host.db.get_value("Lab Test Request", req.name, "request_status") == "Completed"
    assert host.db.get_value("Lab Test Result", r.name, "critical_notified_to") == d.name


def test_an_operation_bills_each_charge_once_opens_its_post_op_note_and_cancelling_removes_the_charges(books):
    from tests.test_smoke_all_doctypes import Maker
    from carematrix import host
    p, d = patient("Theatre"), doctor()
    s = get_doc("CareMatrix Settings", "CareMatrix Settings")
    s.enable_auto_billing = 1
    s.save(ignore_permissions=True)
    sg = Maker().build("Surgery")
    sg.update({"patient": p.name, "primary_surgeon": d.name, "surgery_date": T, "operative_findings": "<p>Uneventful</p>", "actual_start_time": f"{T} 09:00:00", "actual_end_time": f"{T} 11:00:00", "surgery_charges": 200000, "anesthesia_charges": 50000,
               "ot_charges": 30000, "tax_percentage": 0})
    sg.implants_used = []
    sg.append("implants_used", {"implant_name": "Hip prosthesis", "quantity": 1, "unit_cost": 90000})
    sg.insert(ignore_permissions=True)
    sg.submit(ignore_permissions=True)
    sg = get_doc("Surgery", sg.name)
    assert sg.surgery_status == "Completed" and sg.post_operative_note
    lines = host.get_all("Patient Invoice Item", filters={"reference_doctype": "Surgery", "reference_name": sg.name}, fields=["line_key", "amount"])
    assert len(lines) == 4 and sum(l.amount for l in lines) == 370000
    sg.cancel(ignore_permissions=True)
    assert not host.get_all("Patient Invoice Item", filters={"reference_doctype": "Surgery", "reference_name": sg.name}, pluck="name")


def test_an_emergency_visit_is_triaged_seen_billed_through_its_encounter_and_closed_with_a_disposition(books):
    from tests.test_smoke_all_doctypes import Maker
    from carematrix import host
    p, d = patient("Emerg"), doctor()
    s = get_doc("CareMatrix Settings", "CareMatrix Settings")
    s.enable_auto_billing = 1
    s.save(ignore_permissions=True)
    mk = Maker()
    v = mk.build("Emergency Visit")
    v.update({"patient": p.name, "attending_physician": d.name, "arrival_date": T, "arrival_time": "00:05:00", "chief_complaint": "Chest pain", "consultation_charges": 999})
    v.insert(ignore_permissions=True)
    assert v.visit_status == "Arrived" and v.consultation_charges == 0                 # charges are read from the bill, never typed
    tr = mk.build("Triage Assessment")
    tr.update({"emergency_visit": v.name, "patient": p.name, "triage_category": "Emergent (Orange)", "pulse": 130, "blood_pressure_systolic": 85, "blood_pressure_diastolic": 50, "chest_pain": 1, "temperature": 37, "respiratory_rate": 20, "spo2": 96})
    tr.insert(ignore_permissions=True)
    assert host.db.get_value("Emergency Visit", v.name, "visit_status") == "Triaged"
    with pytest.raises(Exception, match="less urgent"):                                # an unexplained down-triage is refused
        low = mk.build("Triage Assessment")
        low.update({"emergency_visit": v.name, "patient": p.name, "triage_category": "Non-Urgent (Blue)", "pulse": 130, "blood_pressure_systolic": 85, "blood_pressure_diastolic": 50, "chest_pain": 1, "temperature": 37, "respiratory_rate": 20, "spo2": 96})
        low.insert(ignore_permissions=True)
    enc = get_doc("Emergency Visit", v.name).create_encounter()
    assert get_doc("Patient Encounter", enc).encounter_type == "Emergency"
    assert get_doc("Emergency Visit", v.name).create_encounter() == enc                # idempotent
    with pytest.raises(Exception, match="admission first"):
        x = get_doc("Emergency Visit", v.name)
        x.disposition, x.disposition_time = "Admitted to Ward", f"{T} 23:00:00"
        x.save(ignore_permissions=True)
    x = get_doc("Emergency Visit", v.name)
    x.disposition, x.disposition_time = "Discharged Home", f"{T} 23:00:00"
    x.save(ignore_permissions=True)
    assert get_doc("Emergency Visit", v.name).visit_status != "Arrived"


def test_payment_rejects_another_patients_admission(books):
    p, other, d = patient("Payer"), patient("Other"), doctor()
    ward, (bed, _) = _ward_and_beds()
    admission = _admit(other, d, ward, bed)
    with pytest.raises(Exception, match="admission belongs to a different patient"):
        new_doc("Patient Payment", patient=p.name, admission=admission.name, purpose="Advance Payment", payment_amount=100, mode_of_payment="Cash").insert(ignore_permissions=True)
