from velora import Document, get_doc, get_list, throw
class TerminalMeterReading(Document):
    def validate(self):
        meter=get_doc("Operational Meter Point",self.meter_point,ignore_permissions=True)
        if meter.operational_facility != self.operational_facility: throw("Meter Point and reading must belong to the same Operational Facility.")
        if meter.operational_status != "Active": throw("Readings cannot be recorded against an inactive Meter Point.")
        self.meter_rollover_value=meter.rollover_value
        current=float(self.current_reading or 0); previous=float(self.previous_reading or 0); adjustment=float(self.adjustment_volume or 0)
        if min(current,previous,adjustment)<0: throw("Meter readings and adjustments cannot be negative.")
        movement=current-previous
        if movement<0:
            rollover=float(meter.rollover_value or 0)
            if rollover<=0 or previous>rollover or current>=rollover: throw("Current reading is below previous reading; configure meter rollover or record a documented correction.")
            movement=(rollover-previous)+current
        net=movement-adjustment
        if net<0: throw("Adjustment volume cannot exceed meter movement.")
        self.meter_movement=movement; self.net_volume=net; self.unit=meter.measurement_unit
        prior=get_list("Terminal Meter Reading",filters={"meter_point":self.meter_point,"docstatus":1},fields=["name","reading_date","reading_time","current_reading"],limit=20,order_by="reading_date desc, reading_time desc",ignore_permissions=True)
        prior=[row for row in prior if row.get("name")!=self.name and (row.get("reading_date") or "") < (self.reading_date or "") or (row.get("name")!=self.name and (row.get("reading_date") or "")== (self.reading_date or "") and (row.get("reading_time") or "") < (self.reading_time or ""))]
        if prior and float(self.previous_reading or 0) != float(prior[0].get("current_reading") or 0):
            throw("Previous reading must match the latest earlier submitted reading for this meter point.")
        if self.exception_flag and not (self.exception_reason or self.remarks): throw("Exception readings require an exception reason or remarks.")
        if self.reading_type=="Correction" and not self.remarks: throw("Correction readings must be explained in remarks.")
        duplicate=get_list("Terminal Meter Reading",filters={"meter_point":self.meter_point,"reading_date":self.reading_date,"reading_time":self.reading_time,"docstatus":1},fields=["name"],limit=5,ignore_permissions=True)
        if any(row.get("name")!=self.name for row in duplicate): throw("A submitted reading already exists for this meter point, date and time.")
    def before_submit(self):
        if self.current_reading is None: throw("Current meter reading is required.")
