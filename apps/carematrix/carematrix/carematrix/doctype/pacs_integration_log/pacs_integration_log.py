# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""PACS Integration Log: a record of image transfers between the modalities and the PACS.

This is a LOG. The transfers themselves are done by whatever PACS gateway the hospital runs; that gateway (or the Radiology Study
screen) writes entries here, and "retry" asks the gateway to try again by publishing an event it can listen for."""
from carematrix import host, policy
from carematrix.host import _
import re


from carematrix.base import CareDocument as Document
from carematrix.host import cint, flt, get_datetime, now_datetime, nowdate, nowtime, time_diff_in_seconds

MAX_RETRIES = 3
DICOM_UID = re.compile(r"^[0-2](\.(0|[1-9][0-9]*))*$")


class PACSIntegrationLog(Document):
    def validate(self):
        self.log_date, self.log_time = self.log_date or nowdate(), self.log_time or nowtime()
        self.validate_uid()
        self.calculate_transfer_metrics()
        self.align_flags_with_status()
        self.retry_exhausted = 1 if (self.integration_status == "Failed" and cint(self.retry_count) >= MAX_RETRIES) else 0
        if self.retry_exhausted:
            host.msgprint(_("The retry limit ({0}) has been reached. This needs manual attention.").format(MAX_RETRIES), alert=True, indicator="red")

    def validate_uid(self):
        if self.study_uid and (len(self.study_uid) > 64 or not DICOM_UID.match(self.study_uid)):
            host.msgprint(_("'{0}' may not be a valid DICOM UID.").format(self.study_uid), alert=True, indicator="orange")

    def calculate_transfer_metrics(self):
        start = self.transfer_started or self.transfer_initiated
        if start and self.transfer_completed:
            seconds = max(0, int(time_diff_in_seconds(self.transfer_completed, start)))
            self.transfer_duration = seconds
            self.transfer_duration_display = f"{seconds // 60}m {seconds % 60}s" if seconds >= 60 else f"{seconds}s"
            self.transfer_speed_mbps = round(flt(self.transfer_size) / seconds, 3) if (seconds and flt(self.transfer_size)) else 0

    def align_flags_with_status(self):
        """The success / error flags can never disagree with the status."""
        self.success = 1 if self.integration_status == "Completed" else 0
        self.error_occurred = 1 if self.integration_status == "Failed" else 0

    def on_update(self):
        if self.integration_status == "Completed" and self.operation_type == "Store" and self.radiology_study:
            host.db.set_value("Radiology Study", self.radiology_study, {"pacs_stored": 1, "pacs_study_uid": self.study_uid})
        if self.integration_status == "Failed":
            host.publish_realtime("carematrix_pacs_failure", {"log": self.name, "study": self.radiology_study}, doctype=self.doctype, docname=self.name)

    @host.whitelist()
    def retry_event(self):
        self.check_permission("write")
        if self.integration_status != "Failed":
            host.throw(_("Only a failed transfer can be retried."))
        self.retry_count = cint(self.retry_count) + 1
        self.integration_status, self.error_message, self.error_code = "Retrying", None, None
        self.save()
        host.publish_realtime("pacs_retry", {"log": self.name, "study": self.radiology_study}, doctype=self.doctype, docname=self.name)
        return {"status": "retry_initiated", "retry_count": self.retry_count}


@host.whitelist()
def get_pacs_dashboard_stats(from_date=None, to_date=None):
    host.has_permission("PACS Integration Log", "read", throw=True)
    filters = []
    if from_date:
        filters.append(["log_date", ">=", from_date])
    if to_date:
        filters.append(["log_date", "<=", to_date])
    return host.get_list(
        "PACS Integration Log", filters=filters,
        fields=["operation_type as event_type", {"COUNT": "*", "as": "total_events"}, {"SUM": "success", "as": "success_count"}, {"SUM": "error_occurred", "as": "failed_count"},
            {"AVG": "transfer_duration", "as": "avg_duration_secs"}, {"AVG": "transfer_speed_mbps", "as": "avg_speed_mbps"}, {"SUM": "transfer_size", "as": "total_data_mb"}],
        group_by="operation_type",
    )


@host.whitelist()
def get_failed_events(limit=20):
    host.has_permission("PACS Integration Log", "read", throw=True)
    return host.get_list(
        "PACS Integration Log", filters={"integration_status": "Failed"},
        fields=["name", "operation_type as event_type", "radiology_study", "patient_name", "pacs_server", "error_message", "retry_count", "log_date", "modality", "integration_status as status"],
        order_by="log_date desc, log_time desc", limit_page_length=min(cint(limit) or 20, 200),
    )


@host.whitelist()
def bulk_retry_failed(pacs_server=None):
    policy.require("pacs.manage")
    filters = {"integration_status": "Failed", "retry_count": ["<", MAX_RETRIES]}
    if pacs_server:
        filters["pacs_server"] = pacs_server
    names = host.get_all("PACS Integration Log", filters=filters, pluck="name")
    retried = 0
    for name in names:
        host.get_doc("PACS Integration Log", name).retry_event()
        retried += 1
    return {"retried": retried, "total": len(names)}
