# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Healthcare Service: a billable service in the catalogue (consultations, procedures, accommodation, nursing and so on) with its price and cover terms."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint, flt

from carematrix.utils import billing_math as bm


class HealthcareService(Document):
    def validate(self):
        self.service_code = (self.service_code or "").upper().strip()
        for field in ("standard_rate", "cost_price", "emergency_surcharge", "after_hours_surcharge", "package_rate"):
            if flt(self.get(field)) < 0:
                host.throw(_("{0} cannot be negative.").format(host.label(self.doctype, field)))
        if flt(self.discount_percentage) and not cint(self.discount_applicable):
            host.throw(_("Tick 'Discount Applicable' to give this service a discount."))
        if flt(self.discount_percentage) > flt(self.maximum_discount or 100):
            host.throw(_("The discount cannot be more than the maximum discount ({0}%).").format(flt(self.maximum_discount)))
        self.discounted_rate = bm.money(flt(self.standard_rate) * (1 - flt(self.discount_percentage) / 100))
        self.gross_margin = bm.money(self.discounted_rate - flt(self.cost_price)) if flt(self.cost_price) else None
        self.margin_percentage = round(self.gross_margin / self.discounted_rate * 100, 1) if (self.gross_margin is not None and self.discounted_rate) else None
        if flt(self.cost_price) and self.discounted_rate < flt(self.cost_price):
            host.msgprint(_("The price is below the cost price: this service loses money."), alert=True, indicator="orange")
        self.patient_copay_amount = bm.money(self.discounted_rate * (1 - flt(self.standard_coverage_percentage) / 100)) if cint(self.insurance_billable) else self.discounted_rate
        if cint(self.taxable) and not flt(self.tax_rate):
            host.msgprint(_("This service is taxable but has no tax rate: the default rate in CareMatrix Settings will be used."), alert=True, indicator="orange")
        if cint(self.insurance_billable) and not flt(self.standard_coverage_percentage):
            host.msgprint(_("Billable to insurance but no standard coverage is set."), alert=True, indicator="orange")
