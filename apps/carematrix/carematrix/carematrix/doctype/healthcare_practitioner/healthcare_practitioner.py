# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Healthcare Practitioner: a clinician. Their linked user is what lets them sign records, so that link is one-to-one,
and a suspended practitioner or an expired licence stops signing (see carematrix.utils.clinical.licence_problem)."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import make_autoname
from carematrix.host import cint, date_diff, get_first_day, get_last_day, getdate, nowdate


class HealthcarePractitioner(Document):
    def before_naming(self):
        if not self.practitioner_id:
            self.practitioner_id = make_autoname("PRAC-.YYYY.-.####")

    def validate(self):
        self.set_names()
        self.validate_unique("user", _("is already linked to another practitioner"))
        self.validate_unique("medical_license_number", _("is already used by another practitioner"))
        self.validate_unique("email", _("is already registered to another practitioner"))
        self.warn_about_expiry()
        if self.start_of_practice:
            self.years_of_experience = round(date_diff(nowdate(), self.start_of_practice) / 365.25, 1)
        self.active = 1 if self.status == "Active" else 0
        self.total_consultations = self.consultations_this_month()

    def set_names(self):
        names = " ".join(p for p in (" ".join((x or "").split()) for x in (self.first_name, self.middle_name, self.last_name)) if p)
        self.full_name = self.practitioner_name = f"{self.name_prefix or 'Dr.'} {names}".strip()
        self.full_name_with_title = f"{self.full_name}, {self.designation}" if self.designation else self.full_name

    def validate_unique(self, field, message):
        value = self.get(field)
        if value:
            other = host.db.get_value("Healthcare Practitioner", {field: value, "name": ["!=", self.name or ""]}, "name")
            if other:
                host.throw(_("{0} {1} ({2}).").format(host.label(self.doctype, field), message, other))

    def warn_about_expiry(self):
        for field, label in (("license_expiry_date", _("licence")), ("registration_expiry", _("registration"))):
            if self.get(field) and getdate(self.get(field)) < getdate(nowdate()):
                host.msgprint(_("The {0} has expired. This practitioner cannot sign clinical documents until it is renewed.").format(label), alert=True, indicator="red")

    def consultations_this_month(self):
        if self.is_new():
            return 0
        return host.db.count("Medical Consultation", {"practitioner": self.name, "consultation_date": ["between", [get_first_day(nowdate()), get_last_day(nowdate())]], "docstatus": 1})


@host.whitelist()
def get_available_practitioners(specialization=None, department=None, date=None):
    host.has_permission("Healthcare Practitioner", "read", throw=True)
    filters = {"status": "Active"}
    if specialization:
        filters["primary_specialty"] = specialization
    if department:
        filters["department"] = department
    return host.get_list("Healthcare Practitioner", filters=filters,
        fields=["name", "practitioner_name", "department", "primary_specialty as primary_specialization", "consultation_fee", "profile_photo as profile_image", "designation", "accepting_new_patients"])


@host.whitelist()
def get_practitioner_schedule_summary(practitioner, date):
    host.has_permission("Patient Appointment", "read", throw=True)
    return {"total_appointments": host.db.count("Patient Appointment", {"practitioner": practitioner, "appointment_date": date, "status": ["not in", ["Cancelled", "No Show"]]}), "date": date}


@host.whitelist()
def get_consultation_stats(practitioner, period="month"):
    host.has_permission("Medical Consultation", "read", throw=True)
    start, end = get_first_day(nowdate()), get_last_day(nowdate())
    total = host.db.count("Medical Consultation", {"practitioner": practitioner, "consultation_date": ["between", [start, end]], "docstatus": 1})
    return {"period": period, "total_consultations": total, "from_date": str(start), "to_date": str(end)}
