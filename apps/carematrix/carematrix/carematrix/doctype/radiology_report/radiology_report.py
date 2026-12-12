# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Radiology Report: the radiologist's reading.

Legal-document rules: only the reporting radiologist can finalise their own report; critical findings are the radiologist's decision
(never inferred from keywords) and, once flagged, must record who was told and how; the requesting clinician must acknowledge them."""
from carematrix import host, policy
from carematrix.host import _
import re


from carematrix.base import CareDocument as Document
from carematrix.host import cint, get_datetime, now_datetime, nowdate, nowtime, strip_html, time_diff_in_seconds

from carematrix.utils.clinical import current_practitioner, fill_blank, practitioner_name, require_valid_licence

PARTNER = "Partner Imaging Centre"
# Terms a radiologist may want to flag. A SUGGESTION only: matching a word is not the same as a critical finding.
CRITICAL_TERMS = [
    "tension pneumothorax", "pneumothorax", "pulmonary embolism", "aortic dissection", "subarachnoid hemorrhage", "subarachnoid haemorrhage",
    "intracranial hemorrhage", "intracranial haemorrhage", "acute stroke", "bowel obstruction", "bowel perforation", "free air", "cardiac tamponade",
    "ruptured aneurysm", "spinal cord compression", "midline shift", "herniation", "ectopic pregnancy", "testicular torsion", "volvulus",
]
NEGATIONS = re.compile(r"\b(no|not|without|negative for|excluded|exclude|absent|resolved|ruled out|free of|nil)\b[^.;\n]{0,40}$", re.I)
# "... pulmonary embolism is excluded", "pneumothorax was not seen": the negation can also come after the term
POST_NEGATION = re.compile(r"^[^.;\n]{0,30}\b(is|was|are|were|has been|have been)?\s*(excluded|ruled out|absent|not (?:seen|identified|demonstrated|present|evident|visualised|visualized)|resolved|negative|unlikely)\b", re.I)


def suggest_critical_terms(text):
    """Critical terms present in the text that are NOT negated in the words just before them ("no pneumothorax" is not a hit)."""
    text = strip_html(text or "").lower()
    found = []
    for term in CRITICAL_TERMS:
        for m in re.finditer(re.escape(term), text):
            before, after = text[max(0, m.start() - 50): m.start()], text[m.end(): m.end() + 45]
            if not NEGATIONS.search(before) and not POST_NEGATION.search(after) and not any(term in f for f in found):
                found.append(term)
                break
    return found


class RadiologyReport(Document):
    def validate(self):
        self.fetch_study_info()
        self.radiologist_name = practitioner_name(self.reporting_radiologist)
        self.default_reporter()
        self.guard_workflow_fields()
        self.validate_critical_details()
        self.suggest_critical()
        self.calculate_reporting_tat()
        self.derive_status()

    def fetch_study_info(self):
        study = host.db.get_value(
            "Radiology Study", self.radiology_study,
            ["patient", "examination", "modality", "examination_performed_date", "accession_number", "radiology_request", "requesting_practitioner", "body_part_examined", "clinical_indication"], as_dict=True,
        )
        if study:
            fill_blank(self, {"patient": study.patient, "examination": study.examination, "modality": study.modality, "study_date": study.examination_performed_date,
                "accession_number": study.accession_number, "radiology_request": study.radiology_request, "requesting_practitioner": study.requesting_practitioner,
                "body_part": study.body_part_examined, "clinical_indication": study.clinical_indication})
        self.requesting_practitioner_name = practitioner_name(self.requesting_practitioner)
        exam = host.db.get_value("Radiology Examination", self.examination, "examination_name") if self.examination else None
        self.examination_name = exam
        if self.radiology_study:
            counts = host.db.get_value("Radiology Study", self.radiology_study, ["number_of_images", "series_count", "partner_facility"], as_dict=True)
            if counts:
                self.total_images, self.total_series = counts.number_of_images, counts.series_count
                self.result_source = PARTNER if counts.partner_facility else "In-house"
                self.partner_facility = counts.partner_facility
        self.draft_datetime = self.draft_datetime or now_datetime()
        self.study_datetime = host.db.get_value("Radiology Study", self.radiology_study, "study_datetime") if self.radiology_study else None
        if self.report_datetime:
            when = get_datetime(self.report_datetime)
            self.report_date, self.report_time = when.date(), when.time().strftime("%H:%M:%S")

    def default_reporter(self):
        """For an in-house report the reporter is the radiologist; for a partner's report it is the staff member who recorded it."""
        if self.is_new() and not self.reporting_radiologist and policy.can("radiology.report"):
            self.reporting_radiologist = current_practitioner()
            self.radiologist_name = practitioner_name(self.reporting_radiologist)

    def guard_workflow_fields(self):
        """Finalisation and approval can only change through finalise()."""
        before = self.get_doc_before_save()
        if self.flags.in_workflow or not before:
            return
        for f in ("report_finalized", "report_approved", "approved_by", "approval_date"):
            if before.get(f) != self.get(f):
                host.throw(_("Use the Finalise button; {0} cannot be edited directly.").format(host.label(self.doctype, f)))

    def validate_critical_details(self):
        """When a critical finding is flagged and the report is being finalised, the loop must be closed."""
        if cint(self.partner_reported_critical):
            self.critical_findings = 1
        if cint(self.critical_findings) and (cint(self.report_finalized) or self.docstatus == 1):
            missing = [lbl for f, lbl in (("critical_finding_details", _("what was found")), ("communicated_to", _("who was told")), ("communication_date", _("when")), ("communication_method", _("how"))) if not self.get(f)]
            if missing:
                host.throw(_("A critical finding needs a record of {0}.").format(", ".join(missing)))

    def suggest_critical(self):
        hits = suggest_critical_terms((self.findings or "") + " " + (self.impression or ""))
        self.suggested_critical_terms = ", ".join(hits)
        if hits and not cint(self.critical_findings):
            host.msgprint(_("Please check whether these need urgent communication: {0}. Tick Critical Findings if they do.").format(", ".join(hits)), alert=True, indicator="orange")

    def calculate_reporting_tat(self):
        if not (self.study_date and self.report_date):
            return
        minutes = max(0, int(time_diff_in_seconds(get_datetime(f"{self.report_date} {self.report_time or '00:00:00'}"), get_datetime(f"{self.study_date} 00:00:00")) / 60))
        self.reporting_tat_minutes = minutes
        h, m = divmod(minutes, 60)
        self.reporting_tat_display = f"{h}h {m}m" if h and m else f"{h}h" if h else f"{m}m"
        target_hours = cint(host.db.get_single_value("CareMatrix Settings", "default_radiology_turnaround")) or 24
        self.tat_exceeded = 1 if minutes > target_hours * 60 else 0

    def derive_status(self):
        if self.docstatus == 1 or cint(self.report_finalized):
            self.report_status = "Amended" if cint(self.addendum_required) else "Final"
        elif self.report_status not in ("Preliminary",):
            self.report_status = "Draft"

    # ---- release -----------------------------------------------------------------------------------
    def _my_practitioner(self):
        me = current_practitioner()
        if not me:
            host.throw(_("Your user is not linked to a Healthcare Practitioner record, so you cannot sign reports."))
        return me

    @host.whitelist()
    def mark_preliminary(self):
        self.check_permission("write")
        if self._my_practitioner() != self.reporting_radiologist:
            host.throw(_("Only the reporting radiologist can issue this report."))
        if not strip_html(self.findings or "").strip():
            host.throw(_("Write the findings first."))
        self.report_status = "Preliminary"
        self.save()
        return {"status": "Preliminary"}

    @host.whitelist()
    def finalise(self):
        self.check_permission("write")
        me = self._my_practitioner()
        if me != self.reporting_radiologist:
            host.throw(_("A report can only be finalised by its own reporting radiologist."))
        require_valid_licence(me)
        if self.result_source == PARTNER:
            if not self.partner_report:
                host.throw(_("Attach the partner imaging centre's report before finalising."))
        else:
            missing = [lbl for f, lbl in (("technique", _("technique")), ("findings", _("findings")), ("impression", _("impression"))) if not strip_html(self.get(f) or "").strip()]
            if missing:
                host.throw(_("Complete {0} before finalising.").format(", ".join(missing)))
        self.flags.in_workflow = True
        self.report_date, self.report_time = self.report_date or nowdate(), self.report_time or nowtime()
        self.report_datetime = self.report_datetime or now_datetime()
        self.report_finalized, self.report_approved, self.approved_by, self.approval_date = 1, 1, me, now_datetime()
        self.validate_critical_details()
        self.save()
        return {"status": "Final"}

    def before_submit(self):
        if not cint(self.report_finalized):
            host.throw(_("Finalise the report before submitting it."))

    def on_submit(self):
        host.db.set_value("Radiology Study", self.radiology_study, "study_status", "Reported")
        self.update_request_status()
        self.notify_requesting_clinician()

    def update_request_status(self):
        if not self.radiology_request:
            return
        studies = host.get_all("Radiology Study", filters={"radiology_request": self.radiology_request, "docstatus": ["!=", 2]}, pluck="name")
        reported = host.db.count("Radiology Report", {"radiology_study": ["in", studies or [""]], "docstatus": 1})
        if studies and reported >= len(studies):
            host.db.set_value("Radiology Request", self.radiology_request, "request_status", "Completed")

    def notify_requesting_clinician(self):
        """A task and a content-free e-mail: the report itself (and any critical detail) is read inside CareMatrix, never e-mailed."""
        user = host.db.get_value("Healthcare Practitioner", self.requesting_practitioner, "user") if self.requesting_practitioner else None
        critical = cint(self.critical_findings)
        if user:
            host.assign_task(user, self.doctype, self.name, _("Critical radiology finding: open and acknowledge ({0}).").format(self.name) if critical else _("Radiology report {0} is available.").format(self.name), "High" if critical else "Medium")
            email = host.user_email(user)
            if email:
                host.sendmail(recipients=[email], subject=_("Critical radiology report needs your attention") if critical else _("A radiology report is available"),
                    message=_("<p>Radiology report <b>{0}</b> is ready. Please open it in CareMatrix.</p>").format(self.name), delayed=True)
        if critical:
            host.publish_realtime("carematrix_critical_radiology", {"report": self.name}, doctype=self.doctype, docname=self.name)

    @host.whitelist()
    def acknowledge_critical(self):
        self.check_permission("read")
        if not policy.can("radiology.acknowledge"):
            host.throw(_("Only a clinician can acknowledge a critical finding."))
        if not cint(self.critical_findings) or self.docstatus != 1:
            host.throw(_("There is no submitted critical finding to acknowledge."))
        self.db_set({"critical_acknowledged": 1, "critical_acknowledged_by": host.session.user, "critical_acknowledged_on": now_datetime()})
        host.close_tasks(self.doctype, self.name)
        return {"acknowledged": True}

    @host.whitelist()
    def addend_report(self, addendum_text):
        """Add a dated, attributed addendum to a final report. The original text is never changed."""
        self.check_permission("write")
        if self.docstatus != 1:
            host.throw(_("Only a final (submitted) report can have an addendum."))
        if self._my_practitioner() != self.reporting_radiologist and not policy.is_system_manager():
            host.throw(_("Only the reporting radiologist can add an addendum."))
        if not strip_html(addendum_text or "").strip():
            host.throw(_("Write the addendum."))
        now = now_datetime()
        entry = f"<p><b>Addendum {now:%Y-%m-%d %H:%M} by {host.escape_html(self.radiologist_name or host.session.user)}</b></p>{host.escape_html(addendum_text).replace(chr(10), '<br>')}"
        self.db_set({"addendum_text": (self.addendum_text or "") + entry, "addendum_required": 1, "addendum_date": now, "addendum_by": host.session.user, "report_status": "Amended"})
        return {"status": "amended"}


@host.whitelist()
def get_reporting_worklist(radiologist=None, status="Draft"):
    host.has_permission("Radiology Report", "read", throw=True)
    filters = {"report_status": status, "docstatus": ["!=", 2]}
    if radiologist:
        filters["reporting_radiologist"] = radiologist
    rows = host.get_list(
        "Radiology Report", filters=filters,
        fields=["name", "patient_name", "examination", "modality", "study_date", "reporting_radiologist", "report_status as status", "critical_findings as has_critical_findings", "reporting_tat_display", "tat_exceeded"],
        order_by="study_date asc", limit_page_length=50,
    )
    rows.sort(key=lambda r: not cint(r.has_critical_findings))
    return rows


@host.whitelist()
def get_radiology_report_stats(from_date=None, to_date=None):
    host.has_permission("Radiology Report", "read", throw=True)
    filters = [["docstatus", "=", 1]]
    if from_date:
        filters.append(["report_date", ">=", from_date])
    if to_date:
        filters.append(["report_date", "<=", to_date])
    return host.get_list(
        "Radiology Report", filters=filters,
        fields=["modality", {"COUNT": "*", "as": "total"}, {"SUM": "critical_findings", "as": "critical"}, {"SUM": "tat_exceeded", "as": "tat_exceeded"}, {"AVG": "reporting_tat_minutes", "as": "avg_tat_minutes"}],
        group_by="modality",
    )
