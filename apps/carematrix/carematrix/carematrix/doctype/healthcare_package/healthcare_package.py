# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Healthcare Package: a bundle of services sold at one price (health check-up, maternity, surgery and so on)."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import add_days, cint, flt, getdate

from carematrix.utils import billing_math as bm


class HealthcarePackage(Document):
    def validate(self):
        if not self.package_services:
            host.throw(_("Add the services the package includes."))
        for row in self.package_services:
            if cint(row.quantity) <= 0:
                host.throw(_("Row {0}: the quantity must be more than zero.").format(row.idx))
            row.amount = bm.money(cint(row.quantity) * flt(row.rate))
        standard, savings, pct = bm.package_value([{"qty": r.quantity, "rate": r.rate} for r in self.package_services], self.package_rate)
        self.standard_rate = self.total_standard_value = standard
        self.total_package_value = bm.money(self.package_rate)
        self.savings, self.total_savings, self.overall_discount_percentage = savings, savings, pct
        self.discount_amount = max(savings, 0.0)
        self.discount_percentage = max(pct, 0.0)
        self.final_package_price = bm.money(flt(self.package_rate) * (1 - flt(self.additional_discount_percentage) / 100))
        if not 0 <= flt(self.additional_discount_percentage) <= 100:
            host.throw(_("The additional discount must be between 0 and 100."))
        if standard and flt(self.package_rate) > standard:
            host.msgprint(_("The package costs more than buying the services separately ({0}).").format(standard), alert=True, indicator="orange")
        self.valid_to = self.valid_to or (add_days(self.valid_from, cint(self.validity_period)) if cint(self.validity_period) else None)
        if self.valid_to and getdate(self.valid_to) < getdate(self.valid_from):
            host.throw(_("The package cannot end before it starts."))
        self.valid_till, self.package_category = self.valid_to, self.package_type
        self.package_code = (self.package_code or "").upper().strip() or None
