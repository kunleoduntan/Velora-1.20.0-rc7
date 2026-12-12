# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Healthcare Patient: the master patient record (one per person).

The hospital number (MRN) is generated on registration; possible duplicates are flagged for the front desk; age, BMI and age group are derived;
the billing customer is created automatically (and can be retried if it failed). Nothing here sends mail about the patient without their involvement."""
from carematrix import host
from carematrix.host import _
import re


from carematrix.base import CareDocument as Document
from carematrix.host import make_autoname
from carematrix.host import add_days, cint, date_diff, flt, getdate, nowdate

from carematrix.utils.clinical import age_string, allergy_hits, bmi as calc_bmi

BMI_BANDS = ((18.5, "Underweight"), (25, "Normal"), (30, "Overweight"), (float("inf"), "Obese"))


def completed_years(dob, on=None):
    """Age in whole calendar years (someone turning 6 today is 6; dividing days by 365.25 would say 5 across a leap day)."""
    dob, on = getdate(dob), getdate(on or nowdate())
    return on.year - dob.year - ((on.month, on.day) < (dob.month, dob.day))


def age_group(dob, on=None):
    days, years = date_diff(on or nowdate(), dob), completed_years(dob, on)
    return "Neonate" if days < 28 else "Infant" if years < 1 else "Child" if years < 12 else "Adolescent" if years < 18 else "Adult" if years < 65 else "Elderly"


def age_fields(dob, on=None):
    """The derived age values for a date of birth (one place, used on save and by the daily refresh)."""
    on = on or nowdate()
    return {"age_string": age_string(dob, on), "age": completed_years(dob, on), "age_group": age_group(dob, on)}


def refresh_age_strings():
    """Daily: a stored age goes stale, so refresh the ones that can have changed: everyone under 18 (shown in days or months) and anyone whose birthday is today."""
    today = getdate(nowdate())
    _young = host.get_all("Healthcare Patient", filters={"date_of_birth": [">", add_days(today, -18 * 366)]}, fields=["name", "date_of_birth"])
    _birthday = [r for r in host.get_all("Healthcare Patient", filters={"date_of_birth": ["is", "set"]}, fields=["name", "date_of_birth"])
                 if getdate(r.date_of_birth).month == today.month and getdate(r.date_of_birth).day == today.day]
    rows = list({r.name: (r.name, r.date_of_birth) for r in _young + _birthday}.values())
    for name, dob in rows:
        host.db.set_value("Healthcare Patient", name, age_fields(dob), update_modified=False)
    return len(rows)


def new_mrn():
    prefix = (host.db.get_single_value("CareMatrix Settings", "patient_id_prefix") or "MRN").strip().rstrip("-")
    return make_autoname(f"{prefix}-.YYYY.-.######")


class HealthcarePatient(Document):
    def before_naming(self):
        if self.patient_id:
            return
        auto = host.db.get_single_value("CareMatrix Settings", "auto_generate_patient_id")
        if auto not in (None, "") and not cint(auto):
            host.throw(_("Enter the patient's hospital number."))
        self.patient_id = new_mrn()

    def validate(self):
        self.set_names()
        self.validate_dates()
        self.validate_contact()
        self.validate_identification()
        self.derive_age_and_bmi()
        self.validate_pregnancy()
        self.validate_deceased()
        self.flag_possible_duplicate()
        self.patient_status = self.patient_status or "Active"

    def set_names(self):
        parts = [" ".join((p or "").split()) for p in (self.first_name, self.middle_name, self.last_name)]
        self.patient_name = self.full_name = " ".join(p for p in parts if p)

    def validate_dates(self):
        today = getdate(nowdate())
        if self.date_of_birth:
            if getdate(self.date_of_birth) > today:
                host.throw(_("The date of birth cannot be in the future."))
            if completed_years(self.date_of_birth) > 130:
                host.throw(_("The date of birth gives an age over 130. Please check it."))
        if self.registration_date and getdate(self.registration_date) > today:
            host.throw(_("The registration date cannot be in the future."))

    def validate_contact(self):
        if cint(self.is_unidentified):
            return  # an unidentified emergency patient has no contact details yet; they are filled in when the patient is identified
        if self.email and not re.match(r"^[A-Za-z0-9_.+-]+@[A-Za-z0-9-]+\.[A-Za-z0-9-.]+$", self.email):
            host.throw(_("Invalid e-mail address: {0}").format(self.email))
        if self.mobile:
            self.mobile = re.sub(r"[\s\-()]", "", self.mobile)
            if len(re.sub(r"\D", "", self.mobile)) < 10:
                host.throw(_("The mobile number must have at least 10 digits."))
        if not (self.mobile or self.email or self.phone):
            host.throw(_("Give at least one way to contact the patient (mobile, e-mail or phone)."))

    def validate_identification(self):
        if self.id_number:
            if not self.id_type:
                host.throw(_("Choose the type of ID that goes with the ID number."))
            other = host.db.get_value("Healthcare Patient", {"id_type": self.id_type, "id_number": self.id_number.strip(), "name": ["!=", self.name or ""]}, "name")
            if other:
                host.throw(_("A patient with {0} {1} already exists ({2}). Open that record instead of registering the patient again.").format(self.id_type, self.id_number, other))

    def derive_age_and_bmi(self):
        if self.date_of_birth:
            self.update(age_fields(self.date_of_birth))
        self.bmi = calc_bmi(self.weight, self.height)
        self.bmi_category = next((label for limit, label in BMI_BANDS if self.bmi and self.bmi < limit), None) if self.bmi else None

    def validate_pregnancy(self):
        if not cint(self.is_pregnant):
            self.expected_delivery_date = None
            return
        if self.gender != "Female":
            host.throw(_("Pregnancy can only be recorded for a female patient."))
        if not self.lmp_date:
            host.throw(_("Enter the last menstrual period to record a pregnancy."))
        days = date_diff(nowdate(), self.lmp_date)
        if days < 0:
            host.throw(_("The last menstrual period cannot be in the future."))
        if days > 310:
            host.msgprint(_("The last menstrual period is more than 44 weeks ago. Please check it."), alert=True, indicator="orange")
        self.expected_delivery_date = add_days(self.lmp_date, 280)  # Naegele's rule

    def validate_deceased(self):
        if cint(self.deceased):
            if not self.date_of_death:
                host.throw(_("Enter the date of death."))
            if getdate(self.date_of_death) > getdate(nowdate()) or (self.date_of_birth and getdate(self.date_of_death) < getdate(self.date_of_birth)):
                host.throw(_("The date of death is not valid."))
            self.patient_status = "Deceased"
        elif self.patient_status == "Deceased":
            host.throw(_("Tick Deceased and give the date of death, or change the status."))

    def flag_possible_duplicate(self):
        """The front desk is warned, never blocked: two real people can share a name and birthday."""
        self.possible_duplicate_of = None
        if cint(self.is_unidentified) or not (self.date_of_birth and self.patient_name):
            return  # "Unknown male" is not a duplicate of the last "Unknown male"
        filters = {"date_of_birth": self.date_of_birth, "name": ["!=", self.name or ""]}
        same_name = host.db.get_value("Healthcare Patient", {**filters, "patient_name": self.patient_name}, "name")
        same_phone = host.db.get_value("Healthcare Patient", {**filters, "mobile": self.mobile}, "name") if self.mobile else None
        match = same_name or same_phone
        if match:
            self.possible_duplicate_of = match
            host.msgprint(_("A patient with the same {0} and date of birth already exists: {1}. Check this is not a duplicate registration.").format(_("name") if same_name else _("mobile number"), match), title=_("Possible duplicate"), indicator="orange")

    def after_insert(self):
        if cint(self.create_customer_account):
            self.make_customer(quiet=True)

    @host.whitelist()
    def create_customer(self, quiet=False):
        """Create the billing customer from the patient form: needs permission to edit the patient."""
        self.check_permission("write")
        return self.make_customer(quiet=quiet)

    def make_customer(self, quiet=False):
        """The VeloraERP customer that invoices are raised against. Safe to run again: it does nothing if one already exists."""
        if self.customer:
            return self.customer
        try:
            from carematrix import ledger

            code = self.patient_id or self.name
            customer = ledger.ensure_customer(code, self.patient_name, "Individual")
            host.db.set_value("Healthcare Patient", self.name, "customer", customer)
            self.customer = customer
            return customer
        except Exception:
            host.log_error(title=f"Customer creation failed for patient {self.name}")
            host.msgprint(_("The billing customer could not be created. Use 'Create Billing Customer' on the patient to try again."), indicator="orange")
            if not quiet:
                raise


def _read(patient):
    host.has_permission("Healthcare Patient", "read", patient, throw=True)
    from carematrix.utils import folio
    if not folio.folio_access(patient):
        host.throw("A treating relationship or authorized folio access is required.", host.PermissionError)


@host.whitelist()
def get_patient_summary(patient):
    """A quick clinical summary for the visit screens."""
    host.has_permission("Healthcare Patient", "read", throw=True)
    _read(patient)
    doc = host.db.get_value("Healthcare Patient", patient, ["patient_name", "age_string", "gender", "blood_group", "chronic_conditions", "patient_id", "is_pregnant"], as_dict=True)
    last = host.get_all("Patient Encounter", filters={"patient": patient, "docstatus": 1}, fields=["name", "encounter_date", "practitioner", "chief_complaint", "encounter_type"], order_by="encounter_date desc", limit_page_length=1)
    return {
        "patient_name": doc.patient_name, "age": doc.age_string, "gender": doc.gender, "blood_group": doc.blood_group, "is_pregnant": doc.is_pregnant,
        "allergies": host.get_all("Patient Allergy Item", filters={"parent": patient, "parenttype": "Healthcare Patient", "status": "Active"}, fields=["allergen", "reaction", "severity"]),
        "active_medications": host.get_all("Patient Medication Item", filters={"parent": patient, "parenttype": "Healthcare Patient", "status": "Active"}, fields=["medication_name as medication", "dosage", "frequency"]),
        "last_encounter": last[0] if last else None, "chronic_conditions": doc.chronic_conditions, "patient_id": doc.patient_id,
    }


@host.whitelist()
def get_patient_vitals_trend(patient, limit=10):
    """Recent signed-off vital signs, newest first, under the names the trend chart uses."""
    host.has_permission("Healthcare Patient", "read", throw=True)
    _read(patient)
    return host.get_all(
        "Patient Vital Signs Log", filters={"patient": patient, "docstatus": 1},
        fields=["recording_date as log_date", "temperature", "pulse as pulse_rate", "bp_systolic as systolic_bp", "bp_diastolic as diastolic_bp", "respiratory_rate", "oxygen_saturation", "blood_glucose"],
        order_by="recording_date desc, recording_time desc", limit_page_length=min(cint(limit) or 10, 100),
    )


@host.whitelist()
def check_patient_allergies(patient, medication):
    """Recorded allergies that match a medication (names, brands, ingredients and class: deliberately over-cautious)."""
    host.has_permission("Healthcare Patient", "read", throw=True)
    _read(patient)
    hits = allergy_hits(patient, medication)
    if not hits:
        return []
    return host.get_all("Patient Allergy Item", filters={"parent": patient, "parenttype": "Healthcare Patient", "allergen": ["in", hits], "status": "Active"}, fields=["allergen", "reaction", "severity"])


@host.whitelist()
def get_upcoming_appointments(patient, limit=5):
    host.has_permission("Healthcare Patient", "read", throw=True)
    _read(patient)
    return host.get_all("Patient Appointment", filters={"patient": patient, "appointment_date": [">=", nowdate()], "status": ["not in", ["Cancelled", "No Show"]]},
        fields=["name", "appointment_date", "appointment_time", "practitioner", "department", "status"], order_by="appointment_date asc", limit_page_length=min(cint(limit) or 5, 50))


@host.whitelist()
def register_unidentified_patient(gender, estimated_age_years=None, notes=None):
    """One-step emergency registration for someone who cannot be identified (unconscious, no relatives yet).
    They get a real hospital number straight away, so every record made during the emergency stays with them; update the same record when they are identified."""
    host.has_permission("Healthcare Patient", "create", throw=True)
    if gender not in ("Male", "Female", "Other"):
        host.throw(_("Choose the patient's apparent gender."))
    years = cint(estimated_age_years) if estimated_age_years not in (None, "") else 30
    n = make_autoname("UNK-.YYYY.-.####").split("-")[-1]
    doc = host.get_doc({
        "doctype": "Healthcare Patient", "first_name": "Unknown", "last_name": f"{gender} {n}", "gender": gender, "date_of_birth": add_days(nowdate(), -int(years * 365.25)), "dob_estimated": 1,
        "is_unidentified": 1, "registration_date": nowdate(), "registered_by": host.session.user, "create_customer_account": 0, "medical_history": notes,
    })
    doc.insert()
    return {"name": doc.name, "patient_name": doc.patient_name}
