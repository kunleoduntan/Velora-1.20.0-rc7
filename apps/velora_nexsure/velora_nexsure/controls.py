from decimal import Decimal, InvalidOperation
import re
from velora import Document, get_doc, throw

def amount(value, label, max_value=None):
    try:
        n = Decimal(str(value))
    except (InvalidOperation, ValueError):
        throw(f"{label} must be numeric")
    if not n.is_finite() or n < 0 or (max_value is not None and n > max_value):
        throw(f"Invalid {label}")
    return n

class Configuration(Document):
    def validate(self):
        if self.doctype == "Insurer Profile":
            if not str(self.get("licence_reference") or "").strip():
                throw("Licence reference required; configuration is not regulatory authorisation")
            return
        if self.get("is_active") not in (None, 0, False, "0", ""):
            throw("Activation is not enabled in this foundation release")
        if self.doctype == "Underwriting Product":
            if not re.fullmatch(r"[A-Z]{3}", str(self.get("currency") or "")):
                throw("Use an uppercase three-letter currency code")
            if not str(self.get("product_code") or "").strip():
                throw("Product code required")
            seen = set()
            for row in self.get("coverages") or []:
                key = str(row.get("coverage_name") or "").strip().casefold()
                if not key or key in seen:
                    throw("Coverage names must be nonblank and unique")
                seen.add(key)
                amount(row.get("base_premium_rate"), "base premium rate")
            if not seen:
                throw("At least one coverage required")
            if self.get("rating_table"):
                table = get_doc("Premium Rating Table", self.rating_table)
                if table.insurance_product != self.name:
                    throw("Rating table must belong to the same product")
        elif self.doctype == "Premium Rating Table":
            if not self.is_new() and get_doc(self.doctype,self.name).insurance_product != self.insurance_product:
                throw("Rating table product cannot be changed")
            seen = set()
            for row in self.get("factors") or []:
                key = tuple(str(row.get(k) or "").strip().casefold() for k in ("factor_name", "factor_value"))
                if not all(key) or key in seen:
                    throw("Rating factor keys must be nonblank and unique")
                seen.add(key)
                amount(row.get("rate_adjustment_percent"), "rating adjustment", 100 if row.get("rate_adjustment_type") == "Discount" else None)
    def before_delete(self):
        throw("Deletion disabled in foundation release")
