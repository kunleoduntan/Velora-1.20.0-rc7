# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Healthcare Medication: the drug master (names, strength, controlled status, price, interactions)."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint, flt


class HealthcareMedication(Document):
    def validate(self):
        self.validate_unique_codes()
        self.validate_stock_item()
        self.validate_controlled_substance()
        self.calculate_pricing()
        self.in_formulary = 0 if self.formulary_status == "Not on Formulary" else 1

    def validate_stock_item(self):
        """Stock is the ERP's: a stock medication must point at an ERP Inventory Item that is a stock item."""
        if not self.item_code:
            return
        item = host.db.get_value("Inventory Item", self.item_code, ["is_stock_item", "disabled"], as_dict=True)
        if cint(self.is_stock_item) and item and not cint(item.is_stock_item):
            host.throw(_("{0} is not a stock item in the ERP. Tick Is Stock Item there, or clear Is Stock Item here.").format(self.item_code))
        if item and cint(item.disabled):
            host.throw(_("{0} is disabled in the ERP.").format(self.item_code))

    def validate_unique_codes(self):
        for field in ("medication_code", "barcode"):
            value = self.get(field)
            if value and host.db.exists("Healthcare Medication", {field: value, "name": ["!=", self.name or ""]}):
                host.throw(_("{0} '{1}' is already used by another medication.").format(host.label(self.doctype, field), value))

    def validate_controlled_substance(self):
        if cint(self.controlled_substance) and not self.dea_schedule:
            host.throw(_("Choose the controlled-drug schedule for a controlled medication."))

    def calculate_pricing(self):
        """With a cost and a markup the selling price is calculated; otherwise it is whatever was entered."""
        if flt(self.unit_cost) and flt(self.markup_percent):
            self.selling_price = round(flt(self.unit_cost) * (1 + flt(self.markup_percent) / 100), 2)
        self.dispensing_price = round(flt(self.selling_price) * (cint(self.units_per_pack) or 1), 2)


@host.whitelist()
def search_medications(search_term, formulary_only=False):
    host.has_permission("Healthcare Medication", "read", throw=True)
    like = f"%{search_term}%"
    filters = {"is_active": 1}
    if cint(formulary_only):
        filters["formulary_status"] = ["!=", "Not on Formulary"]
    return host.get_list(
        "Healthcare Medication", filters=filters, or_filters=[["medication_name", "like", like], ["generic_name", "like", like], ["medication_code", "like", like]],
        fields=["name", "medication_code as drug_code", "medication_name", "generic_name", "therapeutic_class as drug_class", "dosage_form", "strength", "selling_price as unit_price",
            "in_formulary", "requires_prescription", "controlled_substance as is_controlled_substance"],
        order_by="medication_name", limit_page_length=30,
    )


@host.whitelist()
def check_drug_interactions(drug1, drug2):
    """Recorded interactions between two medications, in either direction."""
    host.has_permission("Healthcare Medication", "read", throw=True)
    out = []
    for a, b in ((drug1, drug2), (drug2, drug1)):
        out += host.get_all(
            "Medication Interaction", filters={"parent": a, "parenttype": "Healthcare Medication", "interacting_medication": b},
            fields=["interaction_type", "severity", "description", "clinical_management"],
        )
    return out


@host.whitelist()
def get_medication_alternatives(medication_name):
    host.has_permission("Healthcare Medication", "read", throw=True)
    generic = host.db.get_value("Healthcare Medication", medication_name, "generic_name")
    if not generic:
        return []
    return host.get_list(
        "Healthcare Medication", filters={"generic_name": generic, "name": ["!=", medication_name], "is_active": 1},
        fields=["name", "medication_name", "dosage_form", "strength", "selling_price as unit_price", "in_formulary"], limit_page_length=10,
    )
