# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Medical Procedure: the procedure catalogue (codes, preparation, consent, and the cost and charge for billing)."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint, flt

from carematrix.utils import billing_math as bm


class MedicalProcedure(Document):
    def validate(self):
        self.procedure_code = (self.procedure_code or "").upper().strip()
        for field in ("base_cost", "consumable_cost", "equipment_cost", "standard_charge"):
            if flt(self.get(field)) < 0:
                host.throw(_("{0} cannot be negative.").format(host.label(self.doctype, field)))
        self.total_procedure_cost, self.recommended_price = bm.procedure_price(self.base_cost, self.consumable_cost, self.equipment_cost, self.markup_percent)
        self.requires_anaesthesia = 1 if (self.anesthesia_type and self.anesthesia_type != "None") else 0
        if cint(self.billable) and flt(self.standard_charge) <= 0:
            host.throw(_("A billable procedure needs a standard charge."))
        if flt(self.total_procedure_cost) and flt(self.standard_charge) and flt(self.standard_charge) < flt(self.total_procedure_cost):
            host.msgprint(_("The charge ({0}) is below the cost ({1}).").format(self.standard_charge, self.total_procedure_cost), alert=True, indicator="orange")
        if cint(self.consent_required) and not (self.consent_template or "").strip():
            host.msgprint(_("Consent is required: add the consent wording so it can be used."), alert=True, indicator="orange")
