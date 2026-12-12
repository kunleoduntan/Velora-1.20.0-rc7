# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Patient Consent Form: the legal record that a patient (or someone entitled to speak for them) agreed to, or declined, a procedure or treatment.

  * Informed consent needs the explanation (risks, benefits, alternatives), confirmed understanding and the chance to ask questions, all ticked, before it can be signed.
  * Someone other than the patient must consent for a patient under 18, or where capacity is the reason; the substitute is named.
  * Signed (submitted) forms cannot be edited. A signature or a recorded audio/video consent is needed, plus the practitioner's own signature, and the witness where one is required.
  * Withdrawal is recorded with a reason and tells the practitioner; consent also lapses after the period in CareMatrix Settings. Nothing is e-mailed about the procedure."""


from carematrix import host, policy
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint, getdate, now_datetime, nowdate, strip_html

from carematrix.utils import records
from carematrix.utils.clinical import current_practitioner, require_valid_licence


class PatientConsentForm(Document):
    def after_insert(self):
        self.db_set("consent_reference", self.name)

    def validate(self):
        self.fetch_patient()
        self.validate_dates()
        self.check_who_consents()
        self.check_interpreter()
        self.expiry_date = records.consent_expiry(getdate(self.consent_date), self.consent_type, cint(host.db.get_single_value("CareMatrix Settings", "consent_validity_days") or 0)) if self.consent_date else None
        self.consent_status = self.consent_status or "Pending"
        if self.docstatus == 0 and cint(self.refusal_noted):
            self.consent_given = 0

    def fetch_patient(self):
        p = host.db.get_value("Healthcare Patient", self.patient, ["patient_name", "date_of_birth", "gender"], as_dict=True)
        if not p:
            return
        from carematrix.carematrix.doctype.healthcare_patient.healthcare_patient import completed_years
        from carematrix.utils.clinical import age_string

        self.patient_name, self.patient_gender, self.patient_age = p.patient_name, p.gender, age_string(p.date_of_birth)
        self.patient_age_years = completed_years(p.date_of_birth, self.consent_date or nowdate()) if p.date_of_birth else None

    def validate_dates(self):
        if self.consent_date and getdate(self.consent_date) > getdate(nowdate()):
            host.throw(_("The consent date cannot be in the future."))
        if self.patient_signature_date and getdate(self.patient_signature_date) > getdate(nowdate()):
            host.throw(_("A signature cannot be dated in the future."))

    def check_who_consents(self):
        age = self.patient_age_years
        if records.needs_substitute(age, self.reason_for_guardian_consent):
            if self.consent_given_by in (None, "", "Patient"):
                host.throw(_("The patient cannot consent alone ({0}). Record who is consenting for them.").format(_("under 18") if (age is not None and age < 18) else self.reason_for_guardian_consent))
            if not (self.guardian_name or "").strip():
                host.throw(_("Name the person who is consenting on the patient's behalf."))
            if not (self.relationship_to_patient or "").strip():
                host.throw(_("State that person's relationship to the patient."))
            if age is not None and age < 18 and not self.reason_for_guardian_consent:
                self.reason_for_guardian_consent = "Minor"
        elif self.consent_given_by not in (None, "", "Patient") and not self.reason_for_guardian_consent:
            host.throw(_("Someone other than the patient is consenting: say why (for example incapacity)."))

    def check_interpreter(self):
        if cint(self.interpreter_used) and not ((self.interpreter_name or "").strip() and (self.language or "").strip()):
            host.throw(_("Name the interpreter and the language used."))

    # ---- signing -------------------------------------------------------------------------------------------
    def before_submit(self):
        me = current_practitioner()
        if me != self.practitioner and not policy.is_system_manager():
            host.throw(_("Only the practitioner named on the form ({0}) can sign it.").format(self.practitioner))
        require_valid_licence(self.practitioner)
        if not self.practitioner_signature_date:
            host.throw(_("The practitioner must sign the form."))
        if cint(self.refusal_noted):
            if cint(self.consent_given):
                host.throw(_("A declined consent cannot also be marked as given."))
            if not strip_html(self.additional_notes or "").strip():
                host.throw(_("Record what the patient declined and what they were told about the consequences."))
            return
        if not cint(self.consent_given):
            host.throw(_("Tick 'Consent Given', or record that the patient declined."))
        if self.consent_type in records.INFORMED_TYPES:
            gaps = records.informed_consent_gaps(self)
            if gaps:
                host.throw(_("Consent is not informed until you confirm that: {0}.").format("; ".join(gaps)), title=_("Informed consent"))
        if not (self.patient_signature or self.video_consent or self.audio_consent):
            host.throw(_("Attach the signature of the person consenting, or the recording of their consent."))
        if not self.patient_signature_date and self.patient_signature:
            host.throw(_("Date the signature."))
        if cint(self.witness_required) and not ((self.witness_name or "").strip() and (self.witness_signature or self.witness_date)):
            host.throw(_("A witness is required: record their name and signature."))

    def on_submit(self):
        self.db_set("consent_status", "Obtained" if cint(self.consent_given) else "Declined")
        self.add_comment("Info", _("Consent form signed by {0}: {1}.").format(host.session.user, _("declined") if cint(self.refusal_noted) else _("given")))

    def on_cancel(self):
        self.db_set("consent_status", "Withdrawn")


def valid_consent(patient, consent_type, procedure=None, on=None):
    """The signed, unwithdrawn, unexpired consent that covers this, or None."""
    filters = {"patient": patient, "consent_type": consent_type, "docstatus": 1, "consent_given": 1, "consent_withdrawn": 0}
    if procedure:
        filters["procedure_treatment"] = procedure
    today = getdate(on or nowdate())
    for row in host.get_all("Patient Consent Form", filters=filters, fields=["name", "consent_date", "expiry_date", "consent_status"], order_by="consent_date desc"):
        if not row.expiry_date or getdate(row.expiry_date) >= today:
            return row
    return None


@host.whitelist()
def check_existing_consent(patient, consent_type, procedure=None):
    """Is there valid consent for this? Distinguishes 'valid', 'expired', 'withdrawn', 'declined' and 'none'."""
    host.has_permission("Patient Consent Form", "read", throw=True)
    found = valid_consent(patient, consent_type, procedure)
    if found:
        return {"status": "valid", "record": found}
    filters = {"patient": patient, "consent_type": consent_type, "docstatus": 1}
    if procedure:
        filters["procedure_treatment"] = procedure
    latest = host.get_all("Patient Consent Form", filters=filters, fields=["name", "consent_date", "expiry_date", "consent_given", "consent_withdrawn", "refusal_noted"], order_by="consent_date desc", limit_page_length=1)
    if not latest:
        return {"status": "none"}
    r = latest[0]
    return {"status": "withdrawn" if cint(r.consent_withdrawn) else "declined" if cint(r.refusal_noted) else "expired", "record": r}


@host.whitelist()
def withdraw_consent(consent_form, reason, withdrawn_by):
    """Record that consent was withdrawn: when, by whom and why. The signed form itself is never changed."""
    doc = host.get_doc("Patient Consent Form", consent_form)
    doc.check_permission("write")
    if doc.docstatus != 1:
        host.throw(_("Only a signed consent form can be withdrawn."))
    if cint(doc.consent_withdrawn):
        host.throw(_("This consent has already been withdrawn."))
    if not strip_html(reason or "").strip() or not (withdrawn_by or "").strip():
        host.throw(_("Give who withdrew consent, and why."))
    doc.db_set({"consent_withdrawn": 1, "withdrawal_date": nowdate(), "withdrawal_reason": reason, "withdrawn_by": withdrawn_by, "withdrawal_documented_by": host.session.user, "consent_status": "Withdrawn"})
    doc.add_comment("Info", _("Consent withdrawn by {0}. Documented by {1}.").format(withdrawn_by, host.session.user))
    user = host.db.get_value("Healthcare Practitioner", doc.practitioner, "user") if doc.practitioner else None
    if user:
        host.assign_task(user, doc.doctype, doc.name, _("Consent {0} has been withdrawn: do not proceed.").format(doc.name), "High")
    return "success"


def expire_consents():
    """Daily: a consent past its validity date stops being treated as valid."""
    for name in host.get_all("Patient Consent Form", filters={"docstatus": 1, "consent_status": "Obtained", "expiry_date": ["<", nowdate()]}, pluck="name"):
        host.db.set_value("Patient Consent Form", name, "consent_status", "Expired")
