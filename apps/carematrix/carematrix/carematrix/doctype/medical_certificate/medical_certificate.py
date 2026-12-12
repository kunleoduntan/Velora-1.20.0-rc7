# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Medical Certificate: a signed statement by a practitioner about a patient's fitness or sick leave.

  * Only the examining practitioner can sign it (submit); a signed certificate is amended, never edited.
  * Leave that starts well before the certificate date needs a reason (backdating is a common abuse).
  * The diagnosis is NOT printed unless the patient has agreed to disclose it.
  * Anyone with the certificate number AND its verification code can check it is genuine; they learn only validity, type, dates and the issuer, never the patient's name or condition.
"""


from carematrix import host, policy
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint, date_diff, getdate, nowdate, strip_html

from carematrix.utils.clinical import age_string, current_practitioner, practitioner_name, require_valid_licence

BACKDATE_DAYS = 2  # leave may start this many days before the certificate date without explanation
STATUTORY = ("Death Certificate", "Birth Certificate")


class MedicalCertificate(Document):
    def before_insert(self):
        self.verification_code = host.generate_hash(length=8).upper()

    def after_insert(self):
        self.db_set("certificate_number", self.name)

    def validate(self):
        self.fetch_people()
        self.validate_dates()
        self.status = "Cancelled" if self.docstatus == 2 else "Issued" if self.docstatus == 1 else "Draft"

    def fetch_people(self):
        p = host.db.get_value("Healthcare Patient", self.patient, ["patient_name", "date_of_birth", "gender"], as_dict=True)
        if p:
            self.patient_name, self.patient_age, self.patient_gender = p.patient_name, age_string(p.date_of_birth), p.gender
        self.practitioner_name = practitioner_name(self.practitioner)
        pr = host.db.get_value("Healthcare Practitioner", self.practitioner, ["registration_number", "department"], as_dict=True) if self.practitioner else None
        if pr:
            self.practitioner_registration, self.practitioner_department = pr.registration_number, pr.department

    def validate_dates(self):
        if self.certificate_date and getdate(self.certificate_date) > getdate(nowdate()):
            host.throw(_("The certificate date cannot be in the future."))
        if self.valid_from and self.valid_to and getdate(self.valid_to) < getdate(self.valid_from):
            host.throw(_("'Valid To' cannot be before 'Valid From'."))
        if cint(self.sick_leave_required):
            if not (self.leave_from_date and self.leave_to_date):
                host.throw(_("Enter the first and last day of sick leave."))
            if getdate(self.leave_to_date) < getdate(self.leave_from_date):
                host.throw(_("The last day of leave cannot be before the first day."))
            self.total_days = date_diff(self.leave_to_date, self.leave_from_date) + 1
            if date_diff(self.certificate_date, self.leave_from_date) > BACKDATE_DAYS and not strip_html(self.backdating_reason or "").strip():
                host.throw(_("Leave starts more than {0} days before the certificate date. Explain why in 'Reason for Backdated Leave'.").format(BACKDATE_DAYS))
        else:
            self.total_days = 0

    def before_submit(self):
        me = current_practitioner()
        require_valid_licence(self.practitioner)
        if me != self.practitioner and not policy.is_system_manager():
            host.throw(_("Only the examining practitioner ({0}) can sign this certificate.").format(self.practitioner_name or self.practitioner))
        if not self.practitioner_registration:
            host.throw(_("The practitioner's registration number must be on their record before signing a certificate."))
        if self.certificate_type in STATUTORY and not policy.can("certificate.statutory"):
            host.throw(_("A {0} can only be signed by a consultant or the medical director.").format(self.certificate_type))
        if self.certificate_type in ("Medical Fitness Certificate", "Fitness to Work Certificate", "Fitness to Travel Certificate", "Fitness for Sports Certificate") and not self.fitness_status:
            host.throw(_("State the fitness decision."))

    def on_submit(self):
        self.db_set("status", "Issued")

    def on_cancel(self):
        self.db_set("status", "Cancelled")

    def printed_condition(self):
        """What a printed certificate may say about the condition: nothing unless disclosure was agreed."""
        return self.medical_condition if cint(self.disclose_diagnosis) else None


@host.whitelist()
def get_patient_certificates(patient):
    host.has_permission("Medical Certificate", "read", throw=True)
    return host.get_list("Medical Certificate", filters={"patient": patient, "docstatus": ["!=", 2]},
        fields=["name", "certificate_number", "certificate_type", "certificate_date as issue_date", "valid_from", "valid_to", "status"], order_by="certificate_date desc", limit_page_length=20)


@host.whitelist(allow_guest=True)
def verify_certificate(certificate_number, verification_code):
    """Public check that a certificate is genuine. Needs both the number and the code; reveals nothing about the patient."""
    cert = host.db.get_value("Medical Certificate", {"certificate_number": (certificate_number or "").strip(), "verification_code": (verification_code or "").strip().upper(), "docstatus": ["!=", 0]},
        ["certificate_type", "valid_from", "valid_to", "practitioner_name", "docstatus", "certificate_date"], as_dict=True)
    if not cert:
        return {"valid": False, "message": _("No certificate matches that number and code.")}
    expired = bool(cert.valid_to and getdate(cert.valid_to) < getdate(nowdate()))
    return {"valid": cert.docstatus == 1 and not expired, "cancelled": cert.docstatus == 2, "expired": expired, "type": cert.certificate_type, "issued": cert.certificate_date,
        "valid_from": cert.valid_from, "valid_to": cert.valid_to, "issued_by": cert.practitioner_name}
