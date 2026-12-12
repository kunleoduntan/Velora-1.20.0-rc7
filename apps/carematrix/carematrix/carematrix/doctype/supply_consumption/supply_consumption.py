"""Supply Consumption: consumables used on a patient or by the hospital. Signing it takes the stock out of the ERP, once."""
from carematrix import host
from carematrix.host import _, cint, flt
from carematrix.base import CareDocument
from carematrix.utils import billing, charges, stock


def selling_rate(item_code):
    row = host.db.get_value("Inventory Item", item_code, ["standard_selling_rate", "calculated_selling_price", "standard_rate"], as_dict=True)
    return flt(row.standard_selling_rate) or flt(row.calculated_selling_price) or flt(row.standard_rate) if row else 0.0


class SupplyConsumption(CareDocument):
    def validate(self):
        if not self.consumption_items:
            host.throw(_("Add the items used."))
        total = 0.0
        for r in self.consumption_items:
            if not r.item_code:
                host.throw(_("Row {0}: choose the item.").format(r.idx))
            item = host.db.get_value("Inventory Item", r.item_code, ["item_name", "is_stock_item", "stock_uom"], as_dict=True)
            if not cint(item.is_stock_item):
                host.throw(_("Row {0}: {1} is not a stock item, so there is no stock to take out. Charge it as a service instead.").format(r.idx, item.item_name or r.item_code))
            if flt(r.quantity_consumed) <= 0:
                host.throw(_("Row {0}: enter the quantity used.").format(r.idx))
            r.item_name, r.unit_of_measure = item.item_name, r.unit_of_measure or item.stock_uom
            total += flt(r.quantity_consumed)
        self.total_qty = total
        if self.patient:
            self.patient_name = host.db.get_value("Healthcare Patient", self.patient, "patient_name")
        elif cint(self.billable):
            host.throw(_("Choose the patient to bill, or untick Billable for stock the hospital uses itself."))
        if self.patient and not cint(self.billable) and not self.free_issue_reason:
            host.throw(_("Give the reason these supplies are not billed to the patient."))
        self.consumption_status = self.consumption_status if self.docstatus else "Draft"

    def lines(self):
        return [{"item_code": r.item_code, "quantity": flt(r.quantity_consumed), "batch": r.batch_no, "rate": selling_rate(r.item_code), "note": self.name} for r in self.consumption_items]

    def on_submit(self):
        warehouse = self.source_warehouse
        if self.patient and cint(self.billable):
            note = stock.issue_items(patient=self.patient, warehouse=warehouse, lines=self.lines(), reference=self.name, remarks=_("Supplies used"))
            self.db_set({"delivery_note": note, "stock_updated": 1})
            for r in self.consumption_items:
                rate = selling_rate(r.item_code)
                charges.safely("supply charge", lambda r=r, rate=rate: billing.add_charge(
                    patient=self.patient, kind="Other", key=r.item_code, description=r.item_name or r.item_code, qty=flt(r.quantity_consumed), rate=rate, source_doctype=self.doctype,
                    source_name=self.name, line_key=f"{self.doctype}|{self.name}|{r.item_code}|{r.idx}", encounter=self.encounter, admission=self.admission, service_date=self.consumption_date))
        else:
            entry = stock.consume(warehouse=warehouse, lines=self.lines(), reference=self.name, remarks=_("Supplies not billed: {0}").format(self.free_issue_reason or _("Hospital Use")), expense_account=self.free_issue_account)
            self.db_set({"erp_stock_entry": entry, "stock_updated": 1})
        self.db_set("consumption_status", "Submitted")

    def on_cancel(self):
        if self.delivery_note:
            stock.reverse(self.delivery_note)
            charges.safely("remove supply charge", lambda: billing.remove_charges(self.doctype, self.name))
        elif self.erp_stock_entry:
            stock.reverse_entry(self.erp_stock_entry)
        self.db_set("consumption_status", "Cancelled")
