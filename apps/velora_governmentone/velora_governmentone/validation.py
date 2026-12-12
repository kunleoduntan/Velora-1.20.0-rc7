from decimal import Decimal, InvalidOperation
from velora import Document, get_doc, get_count, throw

PARENTS = {"MDA":"parent_mda", "Fund":"parent_fund", "Programme":"parent_programme", "Geographic Area":"parent_geographic_area", "Classification":"parent_classification"}
RANKS = {"Programme": ("programme_type", ["Sector", "Programme", "Sub-Programme", "Activity"]), "Geographic Area": ("area_type", ["Country", "State", "Region", "LGA", "District", "Ward", "Community"])}

class GovernmentMaster(Document):
    def before_insert(self):
        if self.doctype == "Government":
            self.government_code = (self.government_code or "").strip().upper()

    def validate(self):
        dt = self.doctype
        if dt=='Government':
            cap=Decimal(str(self.max_remittance_deduction_percent or 0))
            if not cap.is_finite() or not 0<=cap<=100: throw('Remittance deduction cap must be between 0 and 100 percent.')
        if dt in PARENTS:
            field = PARENTS[dt]
            if self.name and not self.get("is_group") and get_count(dt, filters={field: self.name}, ignore_permissions=True):
                throw("A group with children cannot become a leaf.")
            parent = self.get(field)
            seen = {self.name}
            immediate = None
            while parent:
                if parent in seen:
                    throw("Hierarchy cannot contain a cycle.")
                seen.add(parent)
                record = get_doc(dt, parent, ignore_permissions=True)
                if not record.get("is_group"):
                    throw("Parent must be a group.")
                if immediate is None:
                    immediate = record
                parent = record.get(field)
            if immediate and dt in RANKS:
                key, ranks = RANKS[dt]
                if ranks.index(self.get(key)) <= ranks.index(immediate.get(key)):
                    throw("Child classification must be below its parent.")
            if immediate and dt == "Classification" and immediate.classification_type != self.classification_type:
                throw("Parent and child classification types must agree.")
            if immediate and dt == "MDA" and immediate.government != self.government:
                throw("Parent and child MDA must belong to the same government.")
        if dt == "Geographic Area":
            for key, bound in (("latitude",90),("longitude",180)):
                val = self.get(key)
                if val is not None and not -bound <= val <= bound:
                    throw(f"{key} is outside its permitted range.")
        if dt == "Programme":
            if self.start_date and self.end_date and self.end_date < self.start_date:
                throw("End date cannot precede start date.")
            if self.functional_classification and get_doc("Classification", self.functional_classification, ignore_permissions=True).classification_type not in ("Functional", "COFOG"):
                throw("Functional classification must be Functional or COFOG.")
        if dt == "Classification":
            if self.classification_type == "IPSAS Account Class":
                if not self.is_group and not (self.category and self.normal_balance):
                    throw("IPSAS leaf classes require category and normal balance.")
            elif self.category or self.normal_balance:
                throw("Category and normal balance apply only to IPSAS classes.")
        if dt == "Procurement Method" and (self.minimum_bids or 0) < 0:
            throw("Minimum bids cannot be negative.")
        if dt == "Revenue Phasing":
            try:
                vals = [Decimal(str(self.get(f"month_{i}") or 0)) for i in range(1,13)]
                if any(not x.is_finite() or x < 0 for x in vals) or sum(vals) != Decimal(100):
                    throw("Monthly shares must be nonnegative and total 100 percent.")
            except InvalidOperation:
                throw("Invalid monthly share.")
            self.total_percent = 100
