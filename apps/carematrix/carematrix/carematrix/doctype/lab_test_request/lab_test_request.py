# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Lab Test Request: the clinician's order. In-house it creates the sample-collection worksheet; for a partner laboratory
it issues a referral (printable slip), and the partner's report comes back as a Lab Test Result."""
from carematrix import host
from carematrix.host import _
from datetime import timedelta


from carematrix.base import CareDocument as Document
from carematrix.host import cint, flt, get_datetime, now_datetime, nowdate, nowtime

from carematrix.utils import billing, charges
from carematrix.utils.clinical import fill_patient_info, practitioner_name

OPEN_STATES = ["Requested", "Referred", "Sample Collected", "Sent to Partner", "In Progress"]
PARTNER = "Partner Laboratory"
PATIENT_GOES = "Patient goes to the partner laboratory"
HOSPITAL_COLLECTS = "Hospital collects and sends the sample"
HOSPITAL_BILLS = "Hospital bills the patient"


def has_inhouse_laboratory():
    """Unset means yes: existing sites keep working until someone says otherwise."""
    value = host.db.get_single_value("CareMatrix Settings", "has_inhouse_laboratory")
    return True if value in (None, "") else bool(cint(value))


class LabTestRequest(Document):
    def validate(self):
        info = fill_patient_info(self)
        self.blood_group = info.blood_group if info else None
        self.practitioner_name = practitioner_name(self.practitioner)
        self.request_date = self.request_date or nowdate()
        self.request_time = self.request_time or nowtime()
        self.is_inpatient = 1 if host.db.exists("Inpatient Record", {"patient": self.patient, "status": "Active"}) else 0
        self.validate_fulfilment()
        self.validate_tests()
        self.calculate_totals()
        self.calculate_insurance_split()
        self.set_expected_completion()

    # ---- where the tests are done ------------------------------------------------------------
    def validate_fulfilment(self):
        self.fulfilment = self.fulfilment or "In-house"
        if self.fulfilment != PARTNER:
            if not has_inhouse_laboratory():
                host.throw(_("This hospital sends its tests to partner laboratories. Choose a partner laboratory."))
            self.partner_facility = None
            return
        if not self.partner_facility:
            host.throw(_("Choose the partner laboratory."))
        partner = host.get_doc("Partner Facility", self.partner_facility)
        problems = partner.problems()
        if problems and self.docstatus == 0:
            host.throw(_("{0} cannot be used: {1}.").format(partner.facility_name, ", ".join(problems)))
        if partner.facility_type not in ("Laboratory", "Laboratory & Imaging"):
            host.throw(_("{0} is not a laboratory.").format(partner.facility_name))
        self.sample_handling = self.sample_handling or PATIENT_GOES
        self.payment_arrangement = self.payment_arrangement or "Patient pays the partner directly"

    def before_submit(self):
        if self.fulfilment == PARTNER and not (cint(self.patient_chose_partner) or cint(self.is_inpatient)):
            host.throw(_("Confirm that the patient was told which laboratories are available and agreed to {0}.").format(self.partner_facility))

    # ---- tests -------------------------------------------------------------------------------
    def validate_tests(self):
        if not self.requested_tests:
            host.throw(_("Request at least one test."))
        seen = set()
        for row in self.requested_tests:
            if not row.lab_test:
                host.throw(_("Row {0}: choose a test.").format(row.idx))
            if row.lab_test in seen:
                host.throw(_("Row {0}: {1} is already on this request.").format(row.idx, row.test_name or row.lab_test))
            seen.add(row.lab_test)
            t = host.db.get_value(
                "Lab Test Master", row.lab_test,
                ["test_name", "test_code", "standard_rate", "sample_type", "turnaround_display", "requires_fasting", "department", "is_active"], as_dict=True,
            )
            if not t:
                host.throw(_("Row {0}: test {1} does not exist.").format(row.idx, row.lab_test))
            if not t.is_active:
                host.throw(_("Row {0}: {1} is no longer offered.").format(row.idx, t.test_name))
            price, turnaround = t.standard_rate, t.turnaround_display
            if self.fulfilment == PARTNER:
                offer = host.db.get_value("Partner Lab Test", {"parent": self.partner_facility, "parenttype": "Partner Facility", "lab_test": row.lab_test}, ["partner_price", "turnaround_hours"], as_dict=True)
                if not offer:
                    host.throw(_("Row {0}: {1} does not offer {2}.").format(row.idx, self.partner_facility, t.test_name))
                price, turnaround = offer.partner_price, f"{offer.turnaround_hours}h" if offer.turnaround_hours else t.turnaround_display
            row.update(
                {"test_name": t.test_name, "test_code": t.test_code, "test_price": price, "sample_type": t.sample_type,
                 "turnaround": turnaround, "fasting_required": t.requires_fasting, "department": t.department}
            )
            row.priority = row.priority or self.priority or "Routine"
        if any(r.fasting_required for r in self.requested_tests):
            self.fasting_required = 1

    def calculate_totals(self):
        self.test_count = len(self.requested_tests)
        self.subtotal_amount = round(sum(flt(r.test_price) for r in self.requested_tests), 2)
        self.handling_fee, self.partner_cost_total = 0.0, 0.0
        if self.fulfilment == PARTNER:
            self.partner_cost_total = self.subtotal_amount
            if self.payment_arrangement == HOSPITAL_BILLS:
                pct = flt(host.db.get_value("Partner Facility", self.partner_facility, "handling_fee_percent"))
                self.handling_fee = round(self.subtotal_amount * pct / 100, 2)
            else:  # the patient pays the partner; the hospital invoices nothing for the tests
                self.tax_amount, self.total_amount = 0.0, 0.0
                return
        self.tax_amount = round((self.subtotal_amount + flt(self.handling_fee)) * flt(self.tax_rate) / 100, 2)
        self.total_amount = round(self.subtotal_amount + flt(self.handling_fee) + self.tax_amount - flt(self.discount_amount), 2)

    def calculate_insurance_split(self):
        """Insurer pays its default share only once any required authorisation has been obtained."""
        cover = 0.0
        if self.insurance_company and flt(self.total_amount) and (not cint(self.authorization_required) or cint(self.authorization_obtained)):
            pct = flt(host.db.get_value("Healthcare Insurance Company", self.insurance_company, "default_coverage_percentage"))
            cover = round(self.total_amount * pct / 100, 2)
        self.insurance_coverage = cover
        self.patient_amount = round(self.total_amount - cover, 2)

    def set_expected_completion(self):
        if self.fulfilment == PARTNER:
            hours = [cint(host.db.get_value("Partner Lab Test", {"parent": self.partner_facility, "parenttype": "Partner Facility", "lab_test": r.lab_test}, "turnaround_hours")) for r in self.requested_tests]
            minutes = [h * 60 for h in hours if h]
        else:
            minutes = [cint(host.db.get_value("Lab Test Master", r.lab_test, "total_turnaround_minutes")) for r in self.requested_tests]
        self.max_turnaround_minutes = max([m for m in minutes if m] or [60])
        self.expected_completion = get_datetime(f"{self.request_date} {self.request_time}") + timedelta(minutes=self.max_turnaround_minutes)

    # ---- lifecycle -------------------------------------------------------------------------------
    def on_submit(self):
        charges.safely("request charges", lambda: charges.charge_lab_request(self))
        partner = self.fulfilment == PARTNER
        self.db_set("request_status", "Referred" if partner else "Requested")
        if partner:
            self.db_set("referral_issued_on", now_datetime())
        for row in self.requested_tests:
            host.db.set_value("Consultation Lab Test Item", row.name, {"order_created": 1, "lab_request": self.name})
        collect = cint(self.sample_collection_required) and (not partner or self.sample_handling == HOSPITAL_COLLECTS)
        if collect:
            self.create_sample_collection()
        host.publish_realtime("carematrix_lab_referral" if partner else "carematrix_lab_request", {"request": self.name, "priority": self.priority}, doctype=self.doctype, docname=self.name)

    def create_sample_collection(self):
        """One collection event per request, with one tube row per distinct sample type."""
        if host.db.exists("Lab Sample Collection", {"lab_request": self.name}):
            return
        partner = self.fulfilment == PARTNER
        sc = host.new_doc("Lab Sample Collection")
        sc.update(
            {
                "patient": self.patient, "lab_request": self.name, "requesting_practitioner": self.practitioner, "encounter": self.encounter,
                "priority": self.priority, "collection_date": self.scheduled_date or nowdate(), "fasting_status": "Fasting" if cint(self.fasting_required) else "Unknown",
                "transport_required": 1 if partner else 0, "destination_partner": self.partner_facility if partner else None,
            }
        )
        for sample_type in dict.fromkeys(r.sample_type for r in self.requested_tests if r.sample_type):
            container = host.db.get_value("Lab Test Master", {"sample_type": sample_type}, "sample_container")
            sc.append("samples_collected", {"sample_type": sample_type, "container_type": container})
        sc.insert(ignore_permissions=True)

    def on_cancel(self):
        charges.safely("remove request charges", lambda: billing.remove_charges(self.doctype, self.name))
        self.db_set("request_status", "Cancelled")
        for name, status in host.get_all("Lab Sample Collection", filters={"lab_request": self.name}, fields=["name", "collection_status"], as_list=True):
            if status != "Scheduled":
                host.throw(_("Samples for this request have already been collected ({0}). Reject them from the sample collection instead.").format(name))
        for name in host.get_all("Lab Sample Collection", filters={"lab_request": self.name}, pluck="name"):
            host.delete_doc("Lab Sample Collection", name, ignore_permissions=True)


@host.whitelist()
def get_partner_options_for_request(tests, city=None, insurer=None):
    host.has_permission("Lab Test Request", "read", throw=True)
    from carematrix.carematrix.doctype.partner_facility.partner_facility import get_partner_options

    return get_partner_options(tests, city, insurer)


@host.whitelist()
def get_patient_lab_history(patient, limit=10):
    host.has_permission("Lab Test Request", "read", throw=True)
    return host.get_list(
        "Lab Test Request",
        filters={"patient": patient, "docstatus": 1},
        fields=["name", "request_date", "test_count", "total_amount", "request_status as status", "practitioner_name", "fulfilment"],
        order_by="request_date desc",
        limit_page_length=min(cint(limit) or 10, 100),
    )


@host.whitelist()
def get_pending_requests(department=None):
    host.has_permission("Lab Test Request", "read", throw=True)
    filters = {"request_status": ["in", OPEN_STATES], "docstatus": 1}
    if department:
        filters["department"] = department
    rows = host.get_list("Lab Test Request", filters=filters, fields=["name", "patient_name", "request_date", "priority", "test_count", "request_status as status", "expected_completion", "fulfilment"])
    order = {"STAT": 0, "ASAP": 1, "Urgent": 2, "Routine": 3}
    rows.sort(key=lambda r: (order.get(r.priority, 4), str(r.request_date or "")))
    return rows
