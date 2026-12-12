from velora import Document, get_doc, throw
class LNGQualityMeasurement(Document):
    def validate(self):
        unit=get_doc("LNG Process Train", self.lng_process_train, ignore_permissions=True)
        if unit.operational_facility != self.operational_facility: throw("LNG train must belong to selected operational facility.")
        for field in ("methane_percent","nitrogen_percent"):
            value=getattr(self,field,None)
            if value is not None and not 0<=float(value)<=100: throw(field.replace("_"," ").title()+" must be between 0 and 100.")
        total=float(self.methane_percent or 0)+float(self.nitrogen_percent or 0)
        if total>100.0001: throw("Methane and nitrogen percentages cannot total more than 100%.")
        if self.result=="Out of Specification" and not (self.exception_reason or "").strip(): throw("Out-of-specification measurements require an exception reason.")
