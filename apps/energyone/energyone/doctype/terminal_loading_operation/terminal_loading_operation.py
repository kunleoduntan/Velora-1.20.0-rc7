from velora import Document, get_doc, throw
class TerminalLoadingOperation(Document):
    def validate(self):
        bay=get_doc("Terminal Loading Bay",self.loading_bay,ignore_permissions=True)
        if bay.operational_facility!=self.operational_facility: throw("Loading Bay and operation must belong to the same Operational Facility.")
        if bay.operational_status!="Active": throw("Loading cannot be recorded against a bay that is not Active.")
        if self.start_time and self.end_time and self.end_time<self.start_time: throw("End time cannot precede start time.")
        if self.meter_point:
            meter=get_doc("Operational Meter Point",self.meter_point,ignore_permissions=True)
            if meter.operational_facility!=self.operational_facility: throw("Meter Point and loading operation must belong to the same facility.")
            if meter.operational_status!="Active": throw("Meter Point is not active.")
            self.volume_unit=meter.measurement_unit
        if self.start_meter_reading is not None and self.end_meter_reading is not None:
            start=float(self.start_meter_reading or 0); end=float(self.end_meter_reading or 0)
            if min(start,end)<0: throw("Loading meter readings cannot be negative.")
            if end<start: throw("End meter reading cannot be less than start meter reading.")
            self.measured_volume=end-start
        elif self.operation_status=="Completed": throw("Completed loading operations require start and end meter readings.")
        if self.discrepancy_flag and not self.discrepancy_reason: throw("Discrepancies must be explained.")
        if self.operation_status=="Completed" and not self.end_time: throw("Completed loading operation requires an end time.")
