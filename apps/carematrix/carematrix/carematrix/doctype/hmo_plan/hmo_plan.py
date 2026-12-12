# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""HMO Plan: a benefit class an HMO sells (cover, limits, per-service rules and drug formulary). A patient's policy inherits what it leaves blank."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint, flt

LIMITS = ("annual_benefit_limit", "inpatient_limit", "outpatient_limit", "maternity_limit", "dental_limit", "optical_limit", "pharmacy_limit")


class HMOPlan(Document):
    def validate(self):
        self.plan_code = (self.plan_code or "").strip().upper()
        for field in ("coverage_percentage", "copay_percentage"):
            if not 0 <= flt(self.get(field)) <= 100:
                host.throw(_("{0} must be between 0 and 100.").format(host.label(self.doctype, field)))
        for field in LIMITS:
            if flt(self.get(field)) < 0:
                host.throw(_("{0} cannot be negative.").format(host.label(self.doctype, field)))
        seen = set()
        for r in self.rules or []:
            key = (r.kind, (r.item or "").strip().lower())
            if key in seen:
                host.throw(_("Rules row {0}: there is already a rule for {1} {2}.").format(r.idx, r.kind, r.item or _("(whole kind)")))
            seen.add(key)
            if r.rule == "Limited" and not (flt(r.limit_amount) or cint(r.limit_quantity)):
                host.throw(_("Rules row {0}: a limited service needs a limit amount or quantity.").format(r.idx))
            if r.copay_percentage not in (None, "") and not 0 <= flt(r.copay_percentage) <= 100:
                host.throw(_("Rules row {0}: the co-pay must be between 0 and 100.").format(r.idx))
        meds = [f.medication for f in self.formulary or []]
        if len(meds) != len(set(meds)):
            host.throw(_("A medicine is listed twice in the formulary."))
