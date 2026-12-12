# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt


from carematrix import host
from carematrix.base import CareDocument as Document
from carematrix.host import flt, nowdate, getdate


class HealthcarePriceList(Document):
    def autoname(self):
        from carematrix.host import make_autoname
        self.name = make_autoname("HPL-.YYYY.-.#####")

    def validate(self):
        self.validate_dates()
        self.validate_items()
        self.calculate_summary()

    def validate_dates(self):
        if self.valid_from and self.valid_till:
            if getdate(self.valid_from) > getdate(self.valid_till):
                host.throw("Valid From cannot be after Valid Till.")

    def validate_items(self):
        if not self.price_list_items:
            host.throw("Please add at least one service to the price list.")
        service_names = [i.healthcare_service for i in self.price_list_items]
        if len(service_names) != len(set(service_names)):
            host.throw("Duplicate services found. Each service should appear once per price list.")
        for row in self.price_list_items:
            if flt(row.rate) < 0:
                host.throw(f"Rate for {row.healthcare_service} cannot be negative.")
            std_rate = host.db.get_value("Healthcare Service", row.healthcare_service, "standard_rate")
            if std_rate:
                row.standard_rate = flt(std_rate)
                if flt(row.rate) and flt(std_rate):
                    row.variance_pct = round((flt(row.rate) - flt(std_rate)) / flt(std_rate) * 100, 2)

    def calculate_summary(self):
        items = self.price_list_items or []
        self.total_services = len(items)
        discounted = [i for i in items if flt(i.discount_percentage) > 0]
        self.total_discounted_services = len(discounted)
        if items:
            self.avg_discount_percentage = round(
                sum(flt(i.discount_percentage) for i in discounted) / len(discounted), 2
            ) if discounted else 0

    def on_submit(self):
        self.db_set("is_active", 1)
        self.db_set("status", "Active")

    def on_cancel(self):
        self.db_set("is_active", 0)
        self.db_set("status", "Inactive")

    def is_valid_today(self):
        today = nowdate()
        valid_from = getdate(self.valid_from) if self.valid_from else None
        valid_till = getdate(self.valid_till) if self.valid_till else None
        if valid_from and getdate(today) < valid_from:
            return False
        if valid_till and getdate(today) > valid_till:
            return False
        return self.is_active == 1


@host.whitelist()
def get_service_price_from_list(price_list, healthcare_service):
    host.has_permission("Healthcare Price List", "read", throw=True)
    row = host.db.get_value("Healthcare Price List Item",
        {"parent": price_list, "healthcare_service": healthcare_service},
        ["rate", "discount_percentage", "minimum_quantity", "notes"],
        as_dict=True
    )
    if row:
        return row
    std_rate = host.db.get_value("Healthcare Service", healthcare_service, "standard_rate")
    return {"rate": std_rate, "discount_percentage": 0}


@host.whitelist()
def get_applicable_price_lists(patient=None, insurance_company=None, service_date=None):
    host.has_permission("Healthcare Price List", "read", throw=True)
    today = service_date or nowdate()
    filters = {"is_active": 1, "docstatus": 1}
    price_lists = host.get_all("Healthcare Price List",
        filters=filters,
        fields=["name", "price_list_name", "price_list_type", "valid_from",
                "valid_till", "applicable_to", "insurance_company"]
    )
    applicable = []
    for pl in price_lists:
        if pl.valid_from and getdate(pl.valid_from) > getdate(today):
            continue
        if pl.valid_till and getdate(pl.valid_till) < getdate(today):
            continue
        if pl.applicable_to == "Insurance" and pl.insurance_company:
            if insurance_company and pl.insurance_company == insurance_company:
                applicable.append(pl)
        elif pl.applicable_to == "All Patients":
            applicable.append(pl)
        elif not pl.applicable_to:
            applicable.append(pl)
    return applicable


@host.whitelist()
def bulk_apply_discount(price_list, discount_percentage, service_category=None):
    """Apply bulk discount to all or category-specific services in a price list."""
    host.get_doc("Healthcare Price List", price_list).check_permission("write")
    doc = host.get_doc("Healthcare Price List", price_list)
    if doc.docstatus != 0:
        host.throw("Price list must be in Draft to apply bulk discount.")
    disc = flt(discount_percentage)
    updated = 0
    for row in doc.price_list_items:
        if service_category:
            cat = host.db.get_value("Healthcare Service", row.healthcare_service, "service_category")
            if cat != service_category:
                continue
        row.discount_percentage = disc
        if row.standard_rate:
            row.rate = round(flt(row.standard_rate) * (1 - disc / 100), 2)
        updated += 1
    doc.save()
    return {"updated": updated}
