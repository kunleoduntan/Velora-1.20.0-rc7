# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Radiology Request: the clinician's imaging order, with the safety gates imaging needs (pregnancy, contrast, implants).

In-house, submitting creates one Radiology Study (with an accession number) per examination, which is the radiology worklist.
For a partner imaging centre it issues a referral instead, and the partner's report comes back as a Radiology Report."""
from carematrix import host
from carematrix.host import _
from datetime import timedelta


from carematrix.base import CareDocument as Document
from carematrix.host import cint, date_diff, flt, get_datetime, getdate, now_datetime, nowdate, nowtime

from carematrix.utils import billing, charges
from carematrix.utils.clinical import fill_patient_info, practitioner_name

OPEN_STATES = ["Requested", "Referred", "Scheduled", "In Progress"]
PARTNER = "Partner Imaging Centre"
HOSPITAL_BILLS = "Hospital bills the patient"
LEAD_MINUTES = {"STAT": 0, "Emergency": 0, "Urgent": 60, "Routine": 240}  # time allowed before the examination can start
CHILDBEARING_AGE = (12, 55)


def has_inhouse_radiology():
    """Unset means yes: existing sites keep working until someone says otherwise."""
    value = host.db.get_single_value("CareMatrix Settings", "has_inhouse_radiology")
    return True if value in (None, "") else bool(cint(value))


class RadiologyRequest(Document):
    def validate(self):
        fill_patient_info(self)
        if cint(host.db.get_value("Healthcare Patient", self.patient, "is_pregnant")) and self.pregnancy_status in (None, "", "Unknown", "Not Pregnant"):
            self.pregnancy_status = "Pregnant"  # a pregnancy already on the patient's record is never overridden by a rushed request
        self.practitioner_name = practitioner_name(self.requesting_practitioner)
        self.request_date = self.request_date or nowdate()
        self.request_time = self.request_time or nowtime()
        self.validate_fulfilment()
        self.validate_examinations()
        self.calculate_totals()
        self.calculate_insurance_split()
        self.set_expected_completion()
        self.warn_about_safety()

    # ---- where the examinations are done -------------------------------------------------------
    def validate_fulfilment(self):
        self.fulfilment = self.fulfilment or "In-house"
        if self.fulfilment != PARTNER:
            if not has_inhouse_radiology():
                host.throw(_("This hospital sends imaging to partner centres. Choose a partner imaging centre."))
            self.partner_facility = None
            return
        if not self.partner_facility:
            host.throw(_("Choose the partner imaging centre."))
        partner = host.get_doc("Partner Facility", self.partner_facility)
        problems = partner.problems()
        if problems and self.docstatus == 0:
            host.throw(_("{0} cannot be used: {1}.").format(partner.facility_name, ", ".join(problems)))
        if partner.facility_type not in ("Imaging Centre", "Laboratory & Imaging"):
            host.throw(_("{0} is not an imaging centre.").format(partner.facility_name))
        self.payment_arrangement = self.payment_arrangement or "Patient pays the partner directly"

    # ---- examinations ------------------------------------------------------------------------------
    def validate_examinations(self):
        if not self.requested_examinations:
            host.throw(_("Request at least one examination."))
        seen = set()
        for row in self.requested_examinations:
            if not row.radiology_exam:
                host.throw(_("Row {0}: choose an examination.").format(row.idx))
            if row.radiology_exam in seen:
                host.throw(_("Row {0}: {1} is already on this request.").format(row.idx, row.exam_name or row.radiology_exam))
            seen.add(row.radiology_exam)
            e = host.db.get_value(
                "Radiology Examination", row.radiology_exam,
                ["examination_name", "examination_code", "modality", "body_part", "standard_rate", "examination_duration", "contrast_required", "uses_radiation", "fasting_required",
                 "pregnancy_warning", "implant_safety_check", "requires_sedation", "requires_referral", "is_active"], as_dict=True,
            )
            if not e:
                host.throw(_("Row {0}: examination {1} does not exist.").format(row.idx, row.radiology_exam))
            if not cint(e.is_active):
                host.throw(_("Row {0}: {1} is no longer offered.").format(row.idx, e.examination_name))
            price = e.standard_rate
            if self.fulfilment == PARTNER:
                offer = host.db.get_value("Partner Imaging Service", {"parent": self.partner_facility, "parenttype": "Partner Facility", "radiology_exam": row.radiology_exam}, "partner_price")
                if offer is None:
                    host.throw(_("Row {0}: {1} does not offer {2}.").format(row.idx, self.partner_facility, e.examination_name))
                price = offer
            row.update(
                {"exam_name": e.examination_name, "exam_code": e.examination_code, "modality": e.modality, "body_part": row.body_part or e.body_part, "price": price,
                 "duration_minutes": e.examination_duration, "contrast_required": e.contrast_required, "uses_radiation": e.uses_radiation, "fasting_required": e.fasting_required,
                 "pregnancy_warning": e.pregnancy_warning, "implant_safety_check": e.implant_safety_check, "requires_sedation": e.requires_sedation}
            )
            row.priority = row.priority or self.priority or "Routine"
        rows = self.requested_examinations
        self.exam_count = len(rows)
        self.has_radiation = 1 if any(cint(r.uses_radiation) for r in rows) else 0
        self.has_contrast = 1 if any(cint(r.contrast_required) for r in rows) else 0
        self.total_duration_minutes = sum(cint(r.duration_minutes) for r in rows)

    def calculate_totals(self):
        self.subtotal_amount = round(sum(flt(r.price) for r in self.requested_examinations), 2)
        self.handling_fee, self.partner_cost_total = 0.0, 0.0
        if self.fulfilment == PARTNER:
            self.partner_cost_total = self.subtotal_amount
            if self.payment_arrangement == HOSPITAL_BILLS:
                self.handling_fee = round(self.subtotal_amount * flt(host.db.get_value("Partner Facility", self.partner_facility, "handling_fee_percent")) / 100, 2)
            else:  # the patient pays the partner; the hospital invoices nothing for the examinations
                self.tax_amount, self.total_amount = 0.0, 0.0
                return
        self.tax_amount = round((self.subtotal_amount + flt(self.handling_fee)) * flt(self.tax_rate) / 100, 2)
        self.total_amount = round(self.subtotal_amount + flt(self.handling_fee) + self.tax_amount - flt(self.discount_amount), 2)

    def calculate_insurance_split(self):
        cover = 0.0
        if self.insurance_company and flt(self.total_amount) and (not cint(self.authorization_required) or cint(self.authorization_obtained)):
            cover = round(self.total_amount * flt(host.db.get_value("Healthcare Insurance Company", self.insurance_company, "default_coverage_percentage")) / 100, 2)
        self.insurance_coverage = cover
        self.patient_amount = round(self.total_amount - cover, 2)

    def set_expected_completion(self):
        start = get_datetime(f"{self.request_date} {self.request_time}")
        self.expected_completion = start + timedelta(minutes=LEAD_MINUTES.get(self.priority, 240) + cint(self.total_duration_minutes))

    # ---- safety ------------------------------------------------------------------------------------
    def can_be_pregnant(self):
        """True for female patients of child-bearing age (age unknown counts as yes: safer to ask)."""
        if self.patient_gender != "Female":
            return False
        dob = host.db.get_value("Healthcare Patient", self.patient, "date_of_birth")
        if not dob:
            return True
        from carematrix.carematrix.doctype.healthcare_patient.healthcare_patient import completed_years

        return CHILDBEARING_AGE[0] <= completed_years(dob) <= CHILDBEARING_AGE[1]

    def warn_about_safety(self):
        if self.has_radiation:
            host.msgprint(_("This request includes ionising radiation. The clinical indication is the justification; keep it specific."), alert=True, indicator="orange")
        if cint(self.contrast_allergies) and self.has_contrast:
            host.msgprint(_("The patient has a recorded contrast allergy."), alert=True, indicator="red")

    def before_submit(self):
        """Hard gates. In an emergency, the gates that must not delay life-saving imaging become warnings; MRI implant screening never does."""
        emergency = self.priority == "Emergency"
        problems = []
        if self.has_radiation and self.can_be_pregnant():
            if self.pregnancy_status in (None, "", "Unknown"):
                problems.append(_("Record the pregnancy status before an examination that uses radiation."))
            elif self.pregnancy_status in ("Pregnant", "Possibly Pregnant") and not (self.radiation_justification or "").strip():
                problems.append(_("Document the justification for radiation in pregnancy."))
        if self.has_contrast:
            if not cint(self.contrast_consent):
                problems.append(_("Contrast consent has not been recorded."))
            if cint(self.contrast_allergies) and not host.strip_html(self.special_requirements or "").strip():
                problems.append(_("A contrast allergy is recorded: state the plan (premedication or alternative) under Special Requirements."))
        if emergency and problems:
            host.msgprint(_("Emergency: proceeding despite incomplete safety documentation. Complete it as soon as possible:<br>{0}").format("<br>".join(problems)), alert=True, indicator="red")
        elif problems:
            host.throw("<br>".join(problems), title=_("Safety checks"))
        if any(cint(r.implant_safety_check) for r in self.requested_examinations) and not cint(self.implant_screening_done):
            host.throw(_("MRI implant and device screening must be done before this request is submitted."), title=_("Safety checks"))
        if self.fulfilment == PARTNER and not (cint(self.patient_chose_partner) or host.db.exists("Inpatient Record", {"patient": self.patient, "status": "Active"})):
            host.throw(_("Confirm that the patient was told which imaging centres are available and agreed to {0}.").format(self.partner_facility))

    # ---- lifecycle ---------------------------------------------------------------------------------
    def on_submit(self):
        charges.safely("request charges", lambda: charges.charge_radiology_request(self))
        partner = self.fulfilment == PARTNER
        self.db_set("request_status", "Referred" if partner else "Requested")
        if partner:
            self.db_set("referral_issued_on", now_datetime())
        for row in self.requested_examinations:
            host.db.set_value("Consultation Radiology Item", row.name, {"order_created": 1, "radiology_request": self.name})
        self.create_studies()
        host.publish_realtime("carematrix_radiology_referral" if partner else "carematrix_radiology_request", {"request": self.name, "priority": self.priority}, doctype=self.doctype, docname=self.name)

    def create_studies(self):
        """One study (and accession number) per examination: this is the radiology worklist."""
        for row in self.requested_examinations:
            if host.db.exists("Radiology Study", {"radiology_request": self.name, "examination": row.radiology_exam, "docstatus": ["!=", 2]}):
                continue
            study = host.new_doc("Radiology Study")
            study.update(
                {"patient": self.patient, "radiology_request": self.name, "examination": row.radiology_exam, "requesting_practitioner": self.requesting_practitioner,
                 "priority": self.priority, "study_date": self.scheduled_date or nowdate(), "study_time": self.scheduled_time, "examination_location": self.examination_location,
                 "partner_facility": self.partner_facility if self.fulfilment == PARTNER else None}
            )
            study.insert(ignore_permissions=True)

    @host.whitelist()
    def mark_scheduled(self, scheduled_datetime=None, equipment=None, technologist=None):
        self.check_permission("write")
        if self.docstatus != 1 or self.request_status not in ("Requested", "Scheduled"):
            host.throw(_("Only a submitted, unperformed request can be scheduled."))
        when = get_datetime(scheduled_datetime) if scheduled_datetime else now_datetime()
        self.db_set({"request_status": "Scheduled", "scheduled_date": when.date(), "scheduled_time": when.time().strftime("%H:%M:%S")})
        for name in host.get_all("Radiology Study", filters={"radiology_request": self.name, "docstatus": 0}, pluck="name"):
            values = {"study_date": when.date(), "study_time": when.time().strftime("%H:%M:%S")}
            if technologist:
                values["performing_technician"] = technologist
            host.db.set_value("Radiology Study", name, values)
        return {"status": "Scheduled", "scheduled_datetime": str(when)}

    def on_cancel(self):
        charges.safely("remove request charges", lambda: billing.remove_charges(self.doctype, self.name))
        if host.db.exists("Radiology Study", {"radiology_request": self.name, "docstatus": 1}) or host.db.exists("Radiology Study", {"radiology_request": self.name, "study_status": "In Progress"}):
            host.throw(_("Cannot cancel: an examination has already been performed or started."))
        self.db_set("request_status", "Cancelled")
        for name in host.get_all("Radiology Study", filters={"radiology_request": self.name, "docstatus": 0}, pluck="name"):
            host.delete_doc("Radiology Study", name, ignore_permissions=True)


@host.whitelist()
def get_partner_options_for_request(exams, city=None, insurer=None):
    host.has_permission("Radiology Request", "read", throw=True)
    from carematrix.carematrix.doctype.partner_facility.partner_facility import get_partner_options

    return get_partner_options(exams, city, insurer, kind="imaging")


@host.whitelist()
def get_patient_radiology_history(patient, limit=10):
    host.has_permission("Radiology Request", "read", throw=True)
    rows = host.get_list(
        "Radiology Request",
        filters={"patient": patient, "docstatus": 1},
        fields=["name", "request_date", "request_time", "request_status as status", "priority", "clinical_indication", "fulfilment"],
        order_by="request_date desc, request_time desc",
        limit_page_length=min(cint(limit) or 10, 100),
    )
    for r in rows:
        r["request_datetime"] = f"{r.request_date} {r.request_time or ''}".strip()
        exams = host.get_all("Consultation Radiology Item", filters={"parent": r.name, "parenttype": "Radiology Request"}, fields=["exam_name", "modality"])
        r["examination_name"] = ", ".join(e.exam_name for e in exams if e.exam_name)
        r["modality"] = ", ".join(sorted({e.modality for e in exams if e.modality}))
        r["impression"] = host.db.get_value("Radiology Report", {"radiology_request": r.name, "docstatus": 1}, "impression")
    return rows
