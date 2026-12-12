# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.utils.clinical import fill_blank, notify_practitioner

# (field on the form, role label, group used for the head-counts)
ROLE_FIELDS = [
    ("primary_surgeon", "Primary Surgeon", "surgeon"),
    ("first_assistant", "First Assistant", "surgeon"),
    ("second_assistant", "Second Assistant", "surgeon"),
    ("resident_surgeon", "Surgical Resident", "surgeon"),
    ("anesthesiologist", "Lead Anesthesiologist", "anesthesia"),
    ("anesthesia_assistant", "Anesthesia Assistant", "anesthesia"),
    ("scrub_nurse", "Scrub Nurse", "nursing"),
    ("circulating_nurse", "Circulating Nurse", "nursing"),
    ("assistant_nurse", "Assistant Nurse", "nursing"),
    ("perfusionist", "Perfusionist", "other"),
    ("radiographer", "Radiographer", "other"),
    ("lab_technician", "Lab Technician", "other"),
]


class SurgicalTeam(Document):
    def validate(self):
        self.fetch_surgery_info()
        self.validate_unique_members()
        self.warn_double_booking()
        self.calculate_team_stats()

    def members(self):
        """[(role label, practitioner, group)] for every filled role."""
        return [(label, self.get(field), group) for field, label, group in ROLE_FIELDS if self.get(field)]

    def fetch_surgery_info(self):
        if not self.surgery:
            return
        surg = host.db.get_value(
            "Surgery", self.surgery, ["patient", "patient_name", "operation_theatre", "surgery_date"], as_dict=True
        )
        if surg:
            fill_blank(self, surg)

    def validate_unique_members(self):
        seen = {}
        for label, practitioner, _group in self.members():
            if practitioner in seen:
                host.throw(
                    _("{0} is assigned to both {1} and {2}. A practitioner can hold only one role in a surgical team.").format(
                        practitioner, seen[practitioner], label
                    )
                )
            seen[practitioner] = label

    def warn_double_booking(self):
        if not self.surgery_date:
            return
        people = [p for _l, p, _g in self.members()]
        if not people:
            return
        _roles = ["primary_surgeon", "first_assistant", "second_assistant", "resident_surgeon", "anesthesiologist", "anesthesia_assistant", "scrub_nurse",
                  "circulating_nurse", "assistant_nurse", "perfusionist", "radiographer", "lab_technician"]
        _same_day = host.get_all("Surgical Team", filters={"docstatus": 1, "surgery_date": self.surgery_date, "name": ["!=", self.name or "new"]}, fields=["name"] + _roles)
        clash = [(t.name,) for t in _same_day if any(t.get(r) in people for r in _roles)]
        if clash:
            host.msgprint(
                _("Some team members are also on another surgical team on {0}: {1}. Check the schedule.").format(
                    self.surgery_date, ", ".join(r[0] for r in clash)
                ),
                alert=True,
                indicator="orange",
            )

    def calculate_team_stats(self):
        members = self.members()
        self.total_team_members = len(members)
        self.surgeon_count = sum(1 for m in members if m[2] == "surgeon")
        self.nursing_count = sum(1 for m in members if m[2] == "nursing")
        self.anesthesia_count = sum(1 for m in members if m[2] == "anesthesia")

    def on_submit(self):
        for label, practitioner, _group in self.members():
            notify_practitioner(
                practitioner,
                _("Surgical team assignment: {0} | {1}").format(self.patient_name or self.surgery, self.surgery_date),
                _("<p>You are assigned to a surgical team.</p><ul><li>Surgery: {0}</li><li>Patient: {1}</li><li>Theatre: {2}</li><li>Date: {3}</li><li>Your role: {4}</li></ul>").format(
                    self.surgery, self.patient_name or "-", self.operation_theatre or "-", self.surgery_date or "-", label
                ),
            )


@host.whitelist()
def get_team_for_surgery(surgery):
    host.has_permission("Surgical Team", "read", throw=True)
    name = host.db.get_value("Surgical Team", {"surgery": surgery, "docstatus": ["!=", 2]}, "name")
    if not name:
        return None
    doc = host.get_doc("Surgical Team", name)
    return {
        "name": doc.name,
        "members": [{"role": r, "practitioner": p} for r, p, _g in doc.members()],
        "total": doc.total_team_members,
        "surgeons": doc.surgeon_count,
        "nurses": doc.nursing_count,
    }
