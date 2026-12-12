# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Radiology Study: one examination performed (the scan). Its accession number identifies it on the modality and in PACS."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import make_autoname
from carematrix.host import cint, flt, get_datetime, now_datetime, time_diff_in_seconds

from carematrix.utils.clinical import fill_patient_info, fill_blank, practitioner_name


class RadiologyStudy(Document):
    def validate(self):
        fill_patient_info(self)
        self.fetch_request_and_examination()
        self.assign_accession_number()
        self.calculate_study_times()
        self.calculate_turnaround()
        self.validate_dose()
        self.validate_contrast()
        self.check_image_counts()
        self.derive_status()

    def fetch_request_and_examination(self):
        req = host.db.get_value("Radiology Request", self.radiology_request, ["patient", "requesting_practitioner", "priority", "clinical_indication", "examination_location"], as_dict=True)
        if req:
            fill_blank(self, {"patient": req.patient, "requesting_practitioner": req.requesting_practitioner, "priority": req.priority, "examination_location": req.examination_location})
            self.clinical_indication = host.strip_html(req.clinical_indication or "")
        exam = host.db.get_value("Radiology Examination", self.examination, ["examination_name", "modality", "body_part", "uses_radiation", "contrast_required"], as_dict=True)
        if exam:
            self.examination_name, self.modality, self.uses_radiation = exam.examination_name, exam.modality, cint(exam.uses_radiation)
            fill_blank(self, {"body_part_examined": exam.body_part})
        self.requesting_practitioner_name = practitioner_name(self.requesting_practitioner)

    def assign_accession_number(self):
        if not self.accession_number:
            self.accession_number = make_autoname("ACC-.YYYY.-.######")

    def performed_at(self):
        return get_datetime(f"{self.examination_performed_date} {self.examination_performed_time}") if self.examination_performed_date and self.examination_performed_time else None

    def calculate_study_times(self):
        """study_datetime is the examination start; if an end time is given the duration (minutes) is measured from it."""
        self.study_datetime = self.performed_at() or (get_datetime(f"{self.study_date} {self.study_time}") if self.study_date and self.study_time else None)
        if self.study_datetime and self.study_end_datetime:
            if get_datetime(self.study_end_datetime) <= get_datetime(self.study_datetime):
                host.throw(_("The study end time must be after the start time."))
            self.examination_duration = max(1, round(time_diff_in_seconds(self.study_end_datetime, self.study_datetime) / 60))

    def calculate_turnaround(self):
        """Minutes from the request being placed to the examination being performed."""
        performed = self.performed_at()
        req = host.db.get_value("Radiology Request", self.radiology_request, ["request_date", "request_time"], as_dict=True)
        if performed and req and req.request_date:
            minutes = max(0, int(time_diff_in_seconds(performed, get_datetime(f"{req.request_date} {req.request_time or '00:00:00'}")) / 60))
            self.turnaround_minutes = minutes
            h, m = divmod(minutes, 60)
            self.turnaround_display = f"{h}h {m}m" if h and m else f"{h}h" if h else f"{m}m"

    def validate_dose(self):
        for f in ("radiation_dose", "dose_area_product", "ctdi_vol", "dlp"):
            if flt(self.get(f)) < 0:
                host.throw(_("Radiation doses cannot be negative."))
        if not cint(self.uses_radiation):
            return
        if self.examination_performed_date and not (flt(self.radiation_dose) or flt(self.dlp) or flt(self.dose_area_product)):
            host.msgprint(_("Record the radiation dose for this ionising examination."), alert=True, indicator="orange")
        reference = flt(host.db.get_value("Radiology Examination", self.examination, "dlp_reference_level"))
        if reference and flt(self.dlp) > reference:
            host.msgprint(_("DLP {0} is above this examination's reference level ({1}). Review the acquisition."), alert=True, indicator="red") if False else host.msgprint(
                _("DLP {0} mGy·cm is above this examination's reference level ({1}). Review the acquisition.").format(self.dlp, reference), alert=True, indicator="red"
            )

    def validate_contrast(self):
        if cint(self.contrast_used) and not (self.contrast_agent and flt(self.contrast_volume) > 0):
            host.throw(_("Record the contrast agent and volume given."))

    def count_series(self):
        """When the series are listed, the totals come from the list."""
        rows = self.image_series or []
        if rows:
            self.series_count = len(rows)
            self.number_of_images = sum(cint(r.image_count) for r in rows)

    def check_image_counts(self):
        self.count_series()
        if cint(self.images_acquired) and cint(self.images_stored) and cint(self.images_stored) < cint(self.images_acquired):
            host.msgprint(_("Only {0} of {1} acquired images were stored.").format(self.images_stored, self.images_acquired), alert=True, indicator="orange")
        if not cint(self.number_of_images) and cint(self.images_stored):
            self.number_of_images = cint(self.images_stored)

    def derive_status(self):
        if self.docstatus == 2:
            self.study_status = "Cancelled"
        elif self.radiology_report and host.db.get_value("Radiology Report", self.radiology_report, "docstatus") == 1:
            self.study_status = "Reported"
        elif self.docstatus == 1:
            self.study_status = "Completed"
        elif self.examination_performed_date:
            self.study_status = "In Progress"
        else:
            self.study_status = "Scheduled"

    # ---- lifecycle -------------------------------------------------------------------------------
    def before_submit(self):
        if not (self.examination_performed_date and self.examination_performed_time):
            host.throw(_("Record when the examination was performed."))
        if not self.performing_technician and not self.partner_facility:
            host.throw(_("Record who performed the examination."))
        if cint(self.critical_findings) and not cint(self.critical_finding_communicated):
            host.throw(_("A critical finding was flagged: tell the requesting clinician and tick 'communicated' before closing the study."))
        if cint(self.repeat_required):
            host.msgprint(_("This study is marked for a repeat examination."), alert=True, indicator="orange")

    def on_submit(self):
        self.db_set("ready_for_reporting", 1)
        self.update_request_status()
        report = self.create_report_shell()
        if not self.partner_facility:  # a partner centre reports for itself; there is no hospital radiologist to alert
            self.notify_radiologist(report)

    def update_request_status(self):
        """Request is In Progress while any of its studies is performed but not yet reported; it completes when every study has a final report."""
        if host.db.get_value("Radiology Request", self.radiology_request, "request_status") in ("Cancelled", "Completed"):
            return
        host.db.set_value("Radiology Request", self.radiology_request, "request_status", "In Progress")

    def create_report_shell(self):
        existing = host.db.get_value("Radiology Report", {"radiology_study": self.name, "docstatus": ["!=", 2]}, "name")
        if existing:
            return existing
        report = host.new_doc("Radiology Report")
        report.update({"radiology_study": self.name, "patient": self.patient, "reporting_radiologist": self.supervising_radiologist,
            "result_source": "Partner Imaging Centre" if self.partner_facility else "In-house", "partner_facility": self.partner_facility})
        report.flags.ignore_mandatory = True  # a draft for the radiologist to complete
        report.insert(ignore_permissions=True)
        self.db_set("radiology_report", report.name)
        return report.name

    def notify_radiologist(self, report):
        user = host.db.get_value("Healthcare Practitioner", self.supervising_radiologist, "user") if self.supervising_radiologist else None
        if user:
            host.assign_task(user, "Radiology Report", report, _("Study {0} ({1}) is ready for reporting.").format(self.name, self.modality), "High" if self.priority in ("STAT", "Emergency") else "Medium")
        host.publish_realtime("carematrix_study_ready", {"study": self.name, "priority": self.priority}, doctype=self.doctype, docname=self.name)


PRIORITY_ORDER = {"Emergency": 0, "STAT": 1, "Urgent": 2, "Routine": 3}


@host.whitelist()
def get_study_worklist(date=None, modality=None, status="Completed"):
    host.has_permission("Radiology Study", "read", throw=True)
    filters = {"study_status": status}
    if modality:
        filters["modality"] = modality
    if date:
        filters["examination_performed_date"] = date
    rows = host.get_list(
        "Radiology Study",
        filters=filters,
        fields=["name", "patient_name", "examination_name", "modality", "body_part_examined as body_part", "examination_performed_date", "number_of_images as total_images", "series_count as total_series",
            "supervising_radiologist as assigned_radiologist", "turnaround_display", "accession_number", "pacs_stored as pacs_uploaded", "priority"],
        order_by="examination_performed_date desc, examination_performed_time desc",
        limit_page_length=50,
    )
    rows.sort(key=lambda r: PRIORITY_ORDER.get(r.priority, 4))
    return rows


@host.whitelist()
def mark_pacs_uploaded(study_name, pacs_study_uid):
    """Record that a study reached PACS and write the matching log entry."""
    doc = host.get_doc("Radiology Study", study_name)
    doc.check_permission("write")
    doc.db_set({"pacs_stored": 1, "pacs_study_uid": pacs_study_uid})
    log = host.new_doc("PACS Integration Log")
    log.update(
        {"log_date": host.nowdate(), "log_time": host.nowtime(), "operation_type": "Store", "integration_status": "Completed", "success": 1,
         "radiology_study": study_name, "patient": doc.patient, "accession_number": doc.accession_number, "study_uid": pacs_study_uid, "modality": doc.modality, "transfer_completed": now_datetime()}
    )
    log.insert(ignore_permissions=True)
    return {"status": "success"}
