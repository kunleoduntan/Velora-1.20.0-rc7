# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Lab Sample Collection: one collection event for a request (several tubes), through to receipt at the lab."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import make_autoname
from carematrix.host import cint, get_datetime, getdate, now_datetime, nowdate, time_diff_in_seconds

from carematrix.utils.clinical import current_practitioner, fill_patient_info

# How a request moves as its samples move. Never backwards, and never once the request is finished.
REQUEST_STATE = {"Collected": "Sample Collected", "Transported": "Sample Collected", "Received at Lab": "In Progress"}
PARTNER_STATE = {**REQUEST_STATE, "Transported": "Sent to Partner"}  # a sample on its way to a partner laboratory
RANK = {"Draft": 0, "Requested": 1, "Referred": 1, "Sample Collected": 2, "Sent to Partner": 3, "In Progress": 4}
PROBLEM_CONDITIONS = ("Compromised", "Rejected")
PROBLEM_QUALITY = ("Hemolyzed", "Lipemic", "Icteric", "Clotted")


class LabSampleCollection(Document):
    def validate(self):
        fill_patient_info(self)
        self.fetch_request_info()
        self.assign_identifiers()
        self.validate_times()
        self.review_quality()
        self.derive_status()

    def fetch_request_info(self):
        if self.lab_request:
            req = host.db.get_value("Lab Test Request", self.lab_request, ["priority", "practitioner", "encounter", "patient"], as_dict=True)
            if req:
                self.priority = req.priority
                self.requesting_practitioner = self.requesting_practitioner or req.practitioner
                self.encounter = self.encounter or req.encounter
                self.patient = self.patient or req.patient

    def assign_identifiers(self):
        if not self.sample_id:
            self.sample_id = make_autoname("SMP-.YYYY.-.MM.-.#####")
        for i, row in enumerate(self.samples_collected or [], start=1):
            row.barcode = row.barcode or f"{self.sample_id}-{i}"

    def validate_times(self):
        if self.collection_date and self.collection_time and get_datetime(f"{self.collection_date} {self.collection_time}") > now_datetime():
            host.msgprint(_("The collection time is in the future."), alert=True, indicator="orange")
        collected_at = get_datetime(f"{self.collection_date} {self.collection_time}") if self.collection_date and self.collection_time else None
        if collected_at and self.received_time:
            if get_datetime(self.received_time) < collected_at:
                host.throw(_("Receipt time cannot be before the collection time."))
            self.transit_time_minutes = round(time_diff_in_seconds(self.received_time, collected_at) / 60, 1)

    def review_quality(self):
        self.requires_review = 1 if (
            self.sample_quality in PROBLEM_QUALITY or self.sample_condition_on_receipt in PROBLEM_CONDITIONS or (self.received_at_lab and not cint(self.sample_adequate))
        ) else 0
        if self.requires_review:
            host.msgprint(_("Sample quality needs review before testing."), alert=True, indicator="orange")

    def derive_status(self):
        """The status always follows the facts recorded on the form, so it cannot be set out of step."""
        if self.rejection_reason or self.sample_condition_on_receipt == "Rejected":
            self.collection_status = "Rejected"
        elif cint(self.received_at_lab):
            self.collection_status = "Received at Lab"
        elif cint(self.transport_required) and self.transport_time:
            self.collection_status = "Transported"
        elif self.collected_by and self.collection_time:
            self.collection_status = "Collected"
        else:
            self.collection_status = "Scheduled"

    def on_update(self):
        self.update_request_status()
        if self.has_value_changed("received_at_lab") and cint(self.received_at_lab):
            host.publish_realtime("carematrix_sample_received", {"sample": self.name, "priority": self.priority}, doctype=self.doctype, docname=self.name)

    def before_delete(self):
        self.update_request_status()

    def update_request_status(self):
        if not self.lab_request:
            return
        req_status, fulfilment = host.db.get_value("Lab Test Request", self.lab_request, ["request_status", "fulfilment"])
        if req_status not in RANK:
            return  # completed or cancelled
        states = PARTNER_STATE if fulfilment == "Partner Laboratory" else REQUEST_STATE
        statuses = host.get_all("Lab Sample Collection", filters={"lab_request": self.lab_request}, pluck="collection_status")
        target = max((states.get(s) for s in statuses if s in states), key=lambda s: RANK[s], default=None)
        if target and RANK[target] > RANK[req_status]:
            host.db.set_value("Lab Test Request", self.lab_request, "request_status", target)


@host.whitelist()
def mark_collected(sample_name, collected_by=None, collection_time=None, notes=None, volume=None, collection_site=None):
    doc = host.get_doc("Lab Sample Collection", sample_name)
    doc.check_permission("write")
    doc.collected_by = collected_by or current_practitioner() or doc.collected_by
    if not doc.collected_by:
        host.throw(_("Say who collected the sample."))
    doc.collection_date = nowdate()
    doc.collection_time = collection_time or host.nowtime()
    if notes:
        doc.collection_notes = notes
    for row in doc.samples_collected or []:
        if volume and not row.quantity:
            row.quantity = f"{volume} mL"
        if collection_site and not row.collection_site:
            row.collection_site = collection_site
        row.collected_by = row.collected_by or doc.collected_by
        row.collection_time = row.collection_time or now_datetime()
    doc.save()
    return "success"


@host.whitelist()
def mark_received(sample_name, condition="Good", received_by=None, storage_location=None):
    if condition not in ("Good", "Acceptable", "Compromised", "Rejected"):
        host.throw(_("Unknown sample condition: {0}").format(condition))
    doc = host.get_doc("Lab Sample Collection", sample_name)
    doc.check_permission("write")
    if doc.collection_status == "Scheduled":
        host.throw(_("This sample has not been collected yet."))
    doc.received_at_lab, doc.received_by, doc.received_time = 1, host.session.user, now_datetime()
    doc.sample_condition_on_receipt = condition
    doc.save()
    return "success"


@host.whitelist()
def reject_sample(sample_name, rejection_reason):
    doc = host.get_doc("Lab Sample Collection", sample_name)
    doc.check_permission("write")
    if rejection_reason not in {o.strip() for o in (doc.meta.get_field("rejection_reason").options or "").split("\n") if o.strip()}:
        host.throw(_("Choose one of the standard rejection reasons."))
    doc.rejection_reason, doc.sample_adequate = rejection_reason, 0
    doc.save()
    return "success"


@host.whitelist()
def get_daily_sample_count(date=None):
    host.has_permission("Lab Sample Collection", "read", throw=True)
    return host.get_list(
        "Lab Sample Collection",
        filters={"collection_date": date or nowdate()},
        fields=["collection_status", "priority", {"COUNT": "*", "as": "count"}],
        group_by="collection_status, priority",
        order_by="collection_status",
    )
