# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Pharmacy Dispensing: handing medicines to a patient against a signed prescription.

  * The prescription must be signed, unexpired and the patient's own; only its medicines can be dispensed.
  * The total dispensed can never exceed what was prescribed plus the refills a prescriber approved.
  * Stock comes from the earliest-expiring usable batch first (FEFO), split across batches when needed, and is taken under a lock in on_submit.
  * Identity, allergy, dose and interaction checks must be confirmed; the pharmacist signs as themselves; a controlled drug needs a different witness.
  * Cancelling puts the stock back through the ledger and recomputes the prescription.
"""


from carematrix import host, policy
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint, flt, getdate, nowdate, strip_html

from carematrix.utils import billing, charges, stock
from carematrix.utils.clinical import age_string, allergy_hits, current_practitioner, practitioner_name

DISPENSABLE = ("Prescribed", "Partially Dispensed")
CHECKS = (("prescription_verified", "the prescription"), ("allergies_checked", "allergies"), ("dosage_verified", "the dose"), ("drug_interactions_checked", "interactions"))


def allowed_quantity(prescription, medication):
    """Prescribed quantity for a medication, multiplied by (1 + approved refills)."""
    qty = sum(flt(q) for q in host.get_all("Consultation Prescription Item", filters={"parent": prescription, "parenttype": "Prescription", "medication": medication}, pluck="quantity"))
    refills = host.db.count("Prescription Refill Request", {"original_prescription": prescription, "medication": medication, "refill_approved": 1})
    return qty * (1 + refills)


def dispensed_quantity(prescription, medication, exclude=None):
    filters = {"prescription": prescription, "docstatus": 1}
    if exclude:
        filters["name"] = ["!=", exclude]
    total = 0.0
    for parent in host.get_all("Pharmacy Dispensing", filters=filters, pluck="name"):
        total += sum(flt(q) for q in host.get_all("Pharmacy Dispensing Item", filters={"parent": parent, "parenttype": "Pharmacy Dispensing", "medication": medication}, pluck="dispensed_quantity"))
    return total


def recompute_prescription(prescription, dispensed_by=None):
    """Set the prescription's dispensing status from what has actually been dispensed."""
    meds = {m for m in host.get_all("Consultation Prescription Item", filters={"parent": prescription, "parenttype": "Prescription"}, pluck="medication") if m}
    given = {m: dispensed_quantity(prescription, m) for m in meds}
    if not any(given.values()):
        values = {"status": "Prescribed", "dispensing_status": "Not Dispensed"}
    elif all(given[m] >= allowed_quantity(prescription, m) for m in meds):
        values = {"status": "Dispensed", "dispensing_status": "Dispensed", "dispensed_date": nowdate(), "dispensed_by": dispensed_by or host.session.user}
    else:
        values = {"status": "Partially Dispensed", "dispensing_status": "Partially Dispensed", "dispensed_date": nowdate(), "dispensed_by": dispensed_by or host.session.user}
    host.db.set_value("Prescription", prescription, values)
    return values["status"]


class PharmacyDispensing(Document):
    def validate(self):
        self.fetch_people()
        self.validate_prescription()
        self.validate_items()
        self.calculate_totals()

    def fetch_people(self):
        p = host.db.get_value("Healthcare Patient", self.patient, ["patient_name", "date_of_birth", "gender"], as_dict=True)
        if p:
            self.patient_name, self.patient_age, self.patient_gender = p.patient_name, age_string(p.date_of_birth), p.gender
        self.pharmacist_name = practitioner_name(self.pharmacist)
        self.practitioner_name = practitioner_name(self.prescribed_by)

    def validate_prescription(self):
        rx = host.db.get_value("Prescription", self.prescription, ["patient", "practitioner", "prescription_date", "encounter", "diagnosis", "status", "docstatus", "valid_until"], as_dict=True)
        if not rx:
            host.throw(_("Prescription {0} does not exist.").format(self.prescription))
        if rx.patient != self.patient:
            host.throw(_("The prescription belongs to a different patient."))
        if self.docstatus == 0 and rx.docstatus != 1:
            host.throw(_("The prescription has not been signed by the prescriber."))
        if self.docstatus == 0 and rx.status not in DISPENSABLE:
            host.throw(_("The prescription is {0} and cannot be dispensed.").format(rx.status))
        if self.docstatus == 0 and rx.valid_until and getdate(rx.valid_until) < getdate(nowdate()):
            host.throw(_("The prescription expired on {0}. The patient needs a new prescription.").format(rx.valid_until))
        self.update({"prescribed_by": rx.practitioner, "prescription_date": rx.prescription_date, "encounter": rx.encounter, "diagnosis": rx.diagnosis})

    def validate_items(self):
        if not self.dispensed_items:
            host.throw(_("Add the medicines being dispensed."))
        per_med = {}
        for row in self.dispensed_items:
            if not row.medication:
                host.throw(_("Row {0}: choose the medication.").format(row.idx))
            if flt(row.dispensed_quantity) <= 0:
                host.throw(_("Row {0}: the quantity must be more than zero.").format(row.idx))
            per_med[row.medication] = per_med.get(row.medication, 0) + flt(row.dispensed_quantity)
        for med, now in per_med.items():
            allowed = allowed_quantity(self.prescription, med)
            if not allowed:
                host.throw(_("{0} is not on this prescription.").format(med))
            earlier = dispensed_quantity(self.prescription, med, exclude=self.name)
            if earlier + now > allowed + 1e-9:
                host.throw(_("{0}: {1} already dispensed and {2} now would exceed the {3} prescribed (including approved refills).").format(med, earlier, now, allowed))
            for row in self.dispensed_items:
                if row.medication == med:
                    row.prescribed_quantity = allowed
        for row in self.dispensed_items:
            row.medication_name = row.medication_name or host.db.get_value("Healthcare Medication", row.medication, "medication_name")
            row.controlled = cint(host.db.get_value("Healthcare Medication", row.medication, "controlled_substance"))

    def calculate_totals(self):
        for row in self.dispensed_items or []:
            if not flt(row.unit_price):
                row.unit_price = flt(host.db.get_value("Healthcare Medication", row.medication, "selling_price"))
            row.amount = round(flt(row.dispensed_quantity) * flt(row.unit_price), 2)
        self.subtotal = round(sum(flt(r.amount) for r in self.dispensed_items or []), 2)
        self.tax_amount = round(self.subtotal * flt(self.tax_percent) / 100, 2)
        self.total_amount = round(self.subtotal + self.tax_amount - flt(self.discount_amount), 2)
        self.item_count = len(self.dispensed_items or [])
        if cint(self.free_of_charge):
            self.tax_amount = self.total_amount = 0

    # ---- checks and batch allocation before submitting ----------------------------------------------------------
    def before_submit(self):
        if cint(self.free_of_charge):
            if not self.free_issue_reason:
                host.throw(_("Give the reason this is issued free of charge."))
            stock.free_issue_account(self.free_issue_account)
        else:
            unpriced = [r.medication_name or r.medication for r in self.dispensed_items if not flt(r.unit_price)]
            if unpriced:
                host.throw(_("{0} has no selling price. Price it on the medication, or tick Free of Charge to give it out free (charged to the free issue account).").format(", ".join(unpriced)))
        missing = [label for field, label in CHECKS if not cint(self.get(field))]
        if missing:
            host.throw(_("Confirm {0} before dispensing.").format(", ".join(missing)))
        me = current_practitioner()
        if me != self.pharmacist and not policy.is_system_manager():
            host.throw(_("Only {0} can sign this dispensing as the pharmacist.").format(self.pharmacist_name or self.pharmacist))
        self.check_allergies()
        if any(cint(r.controlled) for r in self.dispensed_items):
            if not self.controlled_witness:
                host.throw(_("A controlled drug needs a witness."))
            if self.controlled_witness == self.pharmacist:
                host.throw(_("The witness must be a different person from the pharmacist."))
        host.db.get_value("Prescription",self.prescription,"name",for_update=True)
        self.validate_items()
        self.allocate_batches()
        if not cint(self.patient_counseled) and not cint(self.counseling_provided):
            host.msgprint(_("The patient has not been recorded as counselled."), alert=True, indicator="orange")

    def check_allergies(self):
        rx = host.db.get_value("Prescription", self.prescription, ["allergy_override_reason", "allergy_override_by"], as_dict=True)
        overridden = bool(strip_html(rx.allergy_override_reason or "").strip() and rx.allergy_override_by) if rx else False
        for row in self.dispensed_items:
            hits = allergy_hits(self.patient, row.medication)
            if hits and not overridden:
                host.throw(_("{0}: the patient has a recorded allergy ({1}). Do not dispense unless the prescriber has documented an override on the prescription.").format(row.medication_name or row.medication, ", ".join(hits)), title=_("Allergy"))

    def allocate_batches(self):
        """Fill in each row's batch (earliest expiry first), splitting a row across batches when one is not enough."""
        for row in list(self.dispensed_items):
            if row.stock_batch:
                continue
            self.warehouse = stock.warehouse_for(self.warehouse)
            plan = stock.allocate_fefo(row.medication, row.dispensed_quantity, self.warehouse)
            template = {f: row.get(f) for f in ("medication", "medication_name", "prescribed_quantity", "unit_price", "dosage", "instructions", "controlled", "patient_counseled")}
            for i, (batch, qty) in enumerate(plan):
                target = row if i == 0 else self.append("dispensed_items", template)
                info = host.db.get_value("Batch" if stock.ledger.integrated() else "CareMatrix Stock Batch", batch, ["batch_number", "expiry_date"], as_dict=True) if batch else None
                target.update({"stock_batch": batch, "batch_number": info.batch_number if info else None, "expiry_date": info.expiry_date if info else None, "dispensed_quantity": qty})
        self._link_children()          # rows added while signing need their parent and name before they are written
        self.calculate_totals()
        self.calculate_totals()

    # ---- lifecycle -------------------------------------------------------------------------------------------------
    def on_submit(self):
        witness_user = host.db.get_value("Healthcare Practitioner", self.controlled_witness, "user") if self.controlled_witness else None
        lines = [{"medication": r.medication, "quantity": flt(r.dispensed_quantity), "batch": r.stock_batch, "rate": flt(r.unit_price),
                  "note": _("Controlled drug, witnessed by {0}").format(witness_user) if cint(r.controlled) and witness_user else _("Dispensed to {0}").format(self.patient)}
                 for r in self.dispensed_items]
        ref = f"{self.doctype} {self.name}"
        if cint(self.free_of_charge):
            entry = stock.consume(warehouse=self.warehouse, reference=ref, remarks=_("Free issue to {0}: {1}").format(self.patient, self.free_issue_reason), expense_account=self.free_issue_account,
                                  lines=[{"item_code": stock.item_of(l["medication"]), "quantity": l["quantity"], "batch": l["batch"], "note": l["note"]} for l in lines])
            self.db_set("stock_entry", entry)
        else:
            note = stock.issue(patient=self.patient, warehouse=self.warehouse, lines=lines, reference=ref, remarks=_("Dispensed to {0}").format(self.patient))
            self.db_set("delivery_note", note)
        for row in self.dispensed_items:
            host.db.set_value("Pharmacy Dispensing Item", row.name, {"stock_deducted": 1, "dispensed_by": host.session.user, "dispensing_date": host.now_datetime()})
        status = recompute_prescription(self.prescription, host.session.user)
        self.db_set("dispensing_status", "Completed" if status == "Dispensed" else "Partially Dispensed")
        if not cint(self.free_of_charge):
            charges.safely("dispensing charges", lambda: charges.charge_dispensing(self))
        if self.refill_request:
            host.db.set_value("Prescription Refill Request", self.refill_request, {"refill_dispensed": 1, "status": "Dispensed", "dispensing_reference": self.name})

    def on_cancel(self):
        stock.reverse(self.delivery_note)
        stock.reverse_entry(self.stock_entry)
        for row in self.dispensed_items:
            if cint(row.stock_deducted):
                host.db.set_value("Pharmacy Dispensing Item", row.name, {"stock_deducted": 0})
        self.db_set("dispensing_status", "Cancelled")
        charges.safely("remove dispensing charges", lambda: billing.remove_charges(self.doctype, self.name))
        recompute_prescription(self.prescription)


@host.whitelist()
def get_prescription_items(prescription_name):
    """What is still to be dispensed on a signed prescription (allowing for earlier dispensing and approved refills)."""
    host.has_permission("Prescription", "read", prescription_name, throw=True)
    items = []
    for m in host.get_all("Consultation Prescription Item", filters={"parent": prescription_name, "parenttype": "Prescription"}, fields=["medication", "medication_name", "dosage", "instructions"], order_by="idx"):
        remaining = allowed_quantity(prescription_name, m.medication) - dispensed_quantity(prescription_name, m.medication)
        if remaining <= 0:
            continue
        price = flt(host.db.get_value("Healthcare Medication", m.medication, "selling_price"))
        items.append({"medication": m.medication, "medication_name": m.medication_name, "dispensed_quantity": remaining, "quantity": remaining, "unit_price": price, "dosage": m.dosage, "instructions": m.instructions,
            "in_stock": stock.total_available(m.medication)})
    return items


@host.whitelist()
def check_stock_availability(medication, warehouse=None, quantity=0):
    host.has_permission("Pharmacy Dispensing", "read", throw=True)
    have = stock.total_available(medication, warehouse or None)
    return {"available": have >= flt(quantity), "current_stock": have, "required": flt(quantity)}
