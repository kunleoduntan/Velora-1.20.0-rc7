from velora import Document, get_doc, throw

class TankTransferOperation(Document):
    def validate(self):
        if self.source_tank == self.destination_tank:
            throw("Source and destination tanks must be different.")
        source = get_doc("Tank", self.source_tank, ignore_permissions=True)
        destination = get_doc("Tank", self.destination_tank, ignore_permissions=True)
        source_facility = source.operational_facility
        destination_facility = destination.operational_facility
        if source_facility and destination_facility and source_facility != destination_facility:
            throw("Tank transfer must be within the same Operational Facility.")
        if self.operational_facility and source_facility and self.operational_facility != source_facility:
            throw("Selected facility does not match source tank.")
        if self.operational_facility and destination_facility and self.operational_facility != destination_facility:
            throw("Selected facility does not match destination tank.")
        volume = float(self.measured_volume or 0)
        discrepancy = float(self.discrepancy_volume or 0)
        if volume < 0 or discrepancy < 0:
            throw("Transfer and discrepancy volumes cannot be negative.")
        if self.status == "Completed" and volume <= 0:
            throw("Completed transfer requires a positive measured volume.")
        if discrepancy and not (self.discrepancy_reason or "").strip():
            throw("A transfer discrepancy requires an explanation.")
        if self.status == "Exception" and not (self.remarks or self.discrepancy_reason or "").strip():
            throw("Exception transfer requires remarks or a discrepancy reason.")
    def before_submit(self):
        if self.status not in ("Completed", "Aborted", "Exception"):
            throw("Only completed, aborted or exception transfer operations may be submitted.")
