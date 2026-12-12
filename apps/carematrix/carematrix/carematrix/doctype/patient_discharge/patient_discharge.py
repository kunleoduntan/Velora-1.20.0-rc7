# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt


from carematrix import host
from carematrix.host import _
from carematrix.utils import charges

from carematrix.base import CareDocument as Document
from carematrix.host import cint, flt, get_datetime, strip_html, time_diff_in_seconds

from carematrix.carematrix.doctype.inpatient_record import inpatient_record as chart
from carematrix.utils import beds
from carematrix.utils.clinical import fill_blank, practitioner_name

ACTIVE = ("Admitted", "Under Observation", "Active")
# discharge outcome -> resulting admission status
ADMISSION_STATUS = {
    "Completed": "Discharged",
    "Against Medical Advice": "Discharged",
    "Absconded": "Absconded",
    "Expired": "Died",
}


class PatientDischarge(Document):
    def validate(self):
        self.fetch_admission_info()
        self.set_discharge_datetime()
        self.validate_admission_state()
        self.calculate_length_of_stay()
        self.calculate_final_bill()
        self.practitioner_name = practitioner_name(self.discharging_practitioner)

    def fetch_admission_info(self):
        adm = host.db.get_value(
            "Patient Admission",
            self.admission,
            [
                "patient", "patient_name", "patient_age", "patient_gender", "ward", "ward_name", "bed", "admission_datetime",
                "attending_physician", "attending_physician_name", "primary_diagnosis", "admitting_diagnosis", "has_allergy",
                "bed_daily_rate", "nursing_fee", "attending_physician_fee", "insurance_company", "insurance_policy",
                "insurance_coverage_percentage",
            ],
            as_dict=True,
        )
        if not adm:
            return
        self.update(
            {
                "patient": adm.patient, "patient_name": adm.patient_name, "patient_age": adm.patient_age,
                "patient_gender": adm.patient_gender, "ward": adm.ward, "ward_name": adm.ward_name, "bed": adm.bed,
                "admission_datetime": adm.admission_datetime, "attending_physician": adm.attending_physician,
                "attending_physician_name": adm.attending_physician_name, "primary_diagnosis": adm.primary_diagnosis,
                "has_allergy": adm.has_allergy, "insurance_company": adm.insurance_company,
                "insurance_policy_number": adm.insurance_policy,
            }
        )
        fill_blank(
            self,
            {
                "admission_diagnosis": adm.admitting_diagnosis,
                "bed_daily_rate": adm.bed_daily_rate,
                "nursing_fee": adm.nursing_fee,
                "attending_physician_fee": adm.attending_physician_fee,
                "insurance_coverage_percentage": adm.insurance_coverage_percentage,
            },
        )

    def set_discharge_datetime(self):
        if self.discharge_date and self.discharge_time:
            self.discharge_datetime = get_datetime(f"{self.discharge_date} {self.discharge_time}")

    def validate_admission_state(self):
        status, docstatus = host.db.get_value("Patient Admission", self.admission, ["admission_status", "docstatus"]) or (None, None)
        if docstatus != 1:
            host.throw(_("Admission {0} has not been submitted.").format(self.admission))
        if self.is_new() or self.docstatus == 0:
            if status not in ACTIVE:
                host.throw(_("Admission {0} is {1} and cannot be discharged.").format(self.admission, status))
            if host.db.exists("Patient Discharge", {"admission": self.admission, "docstatus": 1, "name": ["!=", self.name or "new"]}):
                host.throw(_("Admission {0} already has a submitted discharge.").format(self.admission))
        if self.admission_datetime and self.discharge_datetime and get_datetime(self.discharge_datetime) < get_datetime(self.admission_datetime):
            host.throw(_("Discharge cannot be before the admission date and time."))

    def calculate_length_of_stay(self):
        if not (self.admission_datetime and self.discharge_datetime):
            return
        hours = max(0, time_diff_in_seconds(self.discharge_datetime, self.admission_datetime) / 3600)
        self.total_hours = round(hours, 1)
        self.total_days = max(1, round(hours / 24, 1))
        self.length_of_stay = int(-(-self.total_days // 1))  # whole days, rounded up
        days, rem = divmod(int(hours), 24)
        self.length_of_stay_display = f"{days}d {rem}h" if days and rem else f"{days}d" if days else f"{rem}h"

    def calculate_final_bill(self):
        """Bill preparation worksheet. The legal invoice is the Patient Invoice; this feeds it."""
        bed_total = flt(self.bed_daily_rate) * (flt(self.total_days) or 1)
        subtotal = bed_total + sum(
            flt(self.get(f))
            for f in ("nursing_fee", "attending_physician_fee", "pharmacy_charges", "lab_charges", "radiology_charges", "procedure_charges", "other_charges")
        )
        tax = round(subtotal * flt(self.tax_percentage) / 100, 2)
        gross = round(subtotal + tax, 2)
        net = round(gross - flt(self.discount_amount), 2)
        cover = round(net * flt(self.insurance_coverage_percentage) / 100, 2) if self.insurance_company else 0
        owed = round(net - cover, 2)
        self.bed_charge_total = round(bed_total, 2)
        self.subtotal, self.tax_amount, self.gross_total = round(subtotal, 2), tax, gross
        self.total_after_discount = net
        self.insurance_coverage_amount = cover
        self.patient_payable = round(max(0, owed - flt(self.advance_payment)), 2)
        self.refund_amount = round(max(0, flt(self.advance_payment) - owed), 2)

    # ---- lifecycle -------------------------------------------------------------------------
    def before_submit(self):
        if not self.discharge_status or self.discharge_status == "Planned":
            self.discharge_status = "Completed"
        missing = []
        if not strip_html(self.discharge_diagnosis or "").strip():
            missing.append(_("discharge diagnosis"))
        if not self.condition_on_discharge:
            missing.append(_("condition on discharge"))
        if missing:
            host.throw(_("Record {0} before submitting the discharge.").format(", ".join(missing)))
        if not cint(self.medication_reconciliation_completed):
            host.throw(_("Complete medication reconciliation before discharge."))
        # Financial clearance is deliberately NOT a barrier to leaving hospital: warn, do not block.
        if not cint(self.final_bill_prepared) or (self.insurance_company and not cint(self.insurance_cleared)):
            host.msgprint(_("The final bill or insurance clearance is still open. The patient can be discharged; follow up with billing."), alert=True, indicator="orange")

    def on_submit(self):
        charges.safely("accommodation charges", lambda: charges.bill_room_charges(self.admission, f"{self.discharge_date} {self.discharge_time or '00:00:00'}"))
        host.db.set_value(
            "Patient Admission",
            self.admission,
            {"admission_status": ADMISSION_STATUS.get(self.discharge_status, "Discharged"), "discharge_datetime": self.discharge_datetime},
        )
        if self.bed:
            beds.release_bed(self.bed, self.admission, _("Patient discharged"))
        chart.close_for_admission(self.admission, self.discharge_datetime)
        self.notify_patient()

    def notify_patient(self):
        """Deliberately generic: no diagnosis, medicines or instructions are sent over e-mail."""
        email = host.db.get_value("Healthcare Patient", self.patient, "email")
        if email:
            host.sendmail(
                recipients=[email],
                subject=_("Your discharge from {0}").format(self.ward_name or _("hospital")),
                message=_("<p>Dear {0},</p><p>You were discharged on {1}.{2}</p><p>Please collect your discharge summary from the hospital records office, or ask for it at your follow-up visit.</p>").format(
                    host.escape_html(self.patient_name or ""),
                    host.format_datetime(self.discharge_datetime),
                    _(" Your follow-up date is {0}.").format(self.follow_up_date) if self.follow_up_date else "",
                ),
                delayed=True,
            )

    def on_cancel(self):
        """Reverse a discharge: only possible while the bed is still free, otherwise the patient has no bed to return to."""
        if self.bed:
            try:
                beds.assign_bed(self.bed, self.admission, self.patient, self.patient_name, self.attending_physician, self.primary_diagnosis, allow_cleaning=True)
            except host.ValidationError:
                host.throw(_("Bed {0} has been given to another patient, so this discharge cannot be reversed. Transfer the patient to a free bed from the admission instead.").format(self.bed))
        host.db.set_value("Patient Admission", self.admission, {"admission_status": "Admitted", "discharge_datetime": None})
        chart.close_for_admission(self.admission, None, status="Active")


@host.whitelist()
def get_discharge_summary_stats(from_date=None, to_date=None):
    host.has_permission("Patient Discharge", "read", throw=True)
    filters = [["docstatus", "=", 1]]
    if from_date:
        filters.append(["discharge_datetime", ">=", from_date])
    if to_date:
        filters.append(["discharge_datetime", "<=", f"{to_date} 23:59:59"])
    return host.get_list(
        "Patient Discharge",
        filters=filters,
        fields=["discharge_disposition", "condition_on_discharge", {"COUNT": "*", "as": "type_count"}, {"AVG": "total_days", "as": "avg_los"}, {"SUM": "gross_total", "as": "total_revenue"}],
        group_by="discharge_disposition, condition_on_discharge",
    )
