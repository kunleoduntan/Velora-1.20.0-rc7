# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Partner Facility: an outside laboratory (or imaging centre) the hospital refers patients to.

Used when the hospital has no laboratory of its own, or does not run a particular test. Each partner lists the tests
it offers and their prices, so the system can show which partners can do everything that was ordered.
"""
from carematrix import host
from carematrix.host import _
import json


from carematrix.base import CareDocument as Document
from carematrix.host import cint, flt, getdate, nowdate

LAB_TYPES = ["Laboratory", "Laboratory & Imaging"]
IMAGING_TYPES = ["Imaging Centre", "Laboratory & Imaging"]
# what a partner offers, by kind of service: (types that can offer it, child table, link field to the catalogue)
KINDS = {
    "lab": (LAB_TYPES, "Partner Lab Test", "lab_test"),
    "imaging": (IMAGING_TYPES, "Partner Imaging Service", "radiology_exam"),
}


class PartnerFacility(Document):
    def validate(self):
        self.validate_dates()
        self.validate_tests()
        self.warn_about_expiry()

    def validate_dates(self):
        if self.agreement_start and self.agreement_end and getdate(self.agreement_end) < getdate(self.agreement_start):
            host.throw(_("The agreement cannot end before it starts."))

    def validate_tests(self):
        if self.lab_tests and self.facility_type not in LAB_TYPES:
            host.throw(_("Only a laboratory can offer laboratory tests. Change the facility type or clear the test list."))
        if self.imaging_services and self.facility_type not in IMAGING_TYPES:
            host.throw(_("Only an imaging centre can offer imaging examinations. Change the facility type or clear the list."))
        for rows, link in ((self.lab_tests or [], "lab_test"), (self.imaging_services or [], "radiology_exam")):
            seen = set()
            for row in rows:
                if row.get(link) in seen:
                    host.throw(_("Row {0}: {1} is listed twice.").format(row.idx, row.get(link)))
                seen.add(row.get(link))
                if flt(row.partner_price) < 0:
                    host.throw(_("Row {0}: a price cannot be negative.").format(row.idx))

    def warn_about_expiry(self):
        for field, label in (("accreditation_expiry", _("accreditation")), ("licence_expiry", _("licence")), ("agreement_end", _("agreement"))):
            if self.get(field) and getdate(self.get(field)) < getdate(nowdate()):
                host.msgprint(_("This facility's {0} has expired. It will not be offered to patients until renewed.").format(label), alert=True, indicator="orange")

    def problems(self):
        """Reasons this facility should not be offered today (empty list means fine)."""
        today = getdate(nowdate())
        out = []
        if not cint(self.is_active):
            out.append(_("Inactive"))
        for field, label in (("agreement_end", _("Agreement expired")), ("accreditation_expiry", _("Accreditation expired")), ("licence_expiry", _("Licence expired"))):
            if self.get(field) and getdate(self.get(field)) < today:
                out.append(label)
        return out


def _as_list(value):
    return json.loads(value) if isinstance(value, str) else list(value or [])


@host.whitelist()
def get_partner_options(tests, city=None, insurer=None, kind="lab"):
    """Partner facilities for a list of catalogue items (Lab Test Master names for kind="lab", Radiology Examination names for "imaging").

    Ranked: covers every item first, then recommended (by rank), then in the patient's city, then lowest price.
    Facilities that are inactive or whose agreement, accreditation or licence has lapsed are not offered.
    """
    host.has_permission("Partner Facility", "read", throw=True)
    if kind not in KINDS:
        host.throw(_("Unknown kind of service: {0}").format(kind))
    types, child, link = KINDS[kind]
    tests = list(dict.fromkeys(_as_list(tests)))
    if not tests:
        return []
    options = []
    today = getdate(nowdate())
    for f in host.get_all(
        "Partner Facility",
        filters={"is_active": 1, "facility_type": ["in", types]},
        fields=["name", "facility_name", "city", "phone", "mobile", "address", "location_notes", "opening_hours", "is_recommended", "recommendation_rank", "handling_fee_percent", "offers_home_collection", "accepts_sample_pickup", "agreement_end", "accreditation_expiry", "licence_expiry"],
    ):
        if any(f.get(x) and getdate(f.get(x)) < today for x in ("agreement_end", "accreditation_expiry", "licence_expiry")):
            continue
        offered = {
            r.get(link): r
            for r in host.get_all(child, filters={"parent": f.name, "parenttype": "Partner Facility", link: ["in", tests]}, fields=[link, "partner_price", "turnaround_hours"])
        }
        insurers = host.get_all("Partner Accepted Insurer", filters={"parent": f.name, "parenttype": "Partner Facility"}, pluck="insurer")
        subtotal = round(sum(flt(r.partner_price) for r in offered.values()), 2)
        recommended = cint(f.is_recommended)
        options.append(
            {
                "partner": f.name, "name": f.facility_name, "city": f.city, "phone": f.phone or f.mobile, "address": f.address, "directions": f.location_notes,
                "opening_hours": f.opening_hours, "recommended": recommended, "rank": (cint(f.recommendation_rank) or 999) if recommended else 999,
                "covers_all": len(offered) == len(tests), "tests_offered": len(offered), "tests_requested": len(tests),
                "missing": [t for t in tests if t not in offered], "total_price": subtotal,
                "handling_fee": round(subtotal * flt(f.handling_fee_percent) / 100, 2),
                "turnaround_hours": max((cint(r.turnaround_hours) for r in offered.values()), default=0),
                "in_city": bool(city and f.city and f.city.strip().lower() == city.strip().lower()),
                "accepts_insurer": (insurer in insurers) if (insurer and insurers) else None,
                "home_collection": cint(f.offers_home_collection), "collects_from_hospital": cint(f.accepts_sample_pickup),
            }
        )
    options = [o for o in options if o["tests_offered"]]
    options.sort(key=lambda o: (not o["covers_all"], not o["recommended"], o["rank"], not o["in_city"], o["total_price"]))
    return options
