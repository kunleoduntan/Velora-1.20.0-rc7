# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt


from carematrix import host, policy
from carematrix.base import CareDocument as Document
from carematrix.host import flt, nowdate, getdate, date_diff, add_days, today


class InfectionControlRecord(Document):
    def autoname(self):
        from carematrix.host import make_autoname
        self.name = make_autoname("ICR-.YYYY.-.MM.-.#####")

    def validate(self):
        self.validate_dates()
        self.calculate_infection_rates()
        self.assess_hai_risk()
        self.check_outbreak_threshold()
        self.set_upload_details()

    def validate_dates(self):
        if self.onset_date and self.report_date:
            if getdate(self.onset_date) > getdate(self.report_date):
                host.throw("Onset Date cannot be after Report Date.")
        if self.resolution_date and self.onset_date:
            if getdate(self.resolution_date) < getdate(self.onset_date):
                host.throw("Resolution Date cannot be before Onset Date.")
        if not self.report_date:
            self.report_date = today()

    def calculate_infection_rates(self):
        if self.total_patient_days and flt(self.total_patient_days) > 0:
            cases = flt(self.total_cases)
            days = flt(self.total_patient_days)
            self.infection_rate_per_1000 = round(cases / days * 1000, 2)
        if self.total_procedures and flt(self.total_procedures) > 0:
            self.procedure_related_rate = round(
                flt(self.procedure_related_cases) / flt(self.total_procedures) * 100, 2
            )
        if self.onset_date and self.resolution_date:
            self.duration_days = date_diff(self.resolution_date, self.onset_date)

    def assess_hai_risk(self):
        rate = flt(self.infection_rate_per_1000)
        if rate >= 10:
            self.risk_level = "Critical"
            self.alert_required = 1
        elif rate >= 5:
            self.risk_level = "High"
            self.alert_required = 1
        elif rate >= 2:
            self.risk_level = "Moderate"
            self.alert_required = 0
        else:
            self.risk_level = "Low"
            self.alert_required = 0

        # SSI-specific thresholds
        if self.infection_type == "SSI (Surgical Site Infection)" and rate >= 3:
            self.alert_required = 1
            self.risk_level = "High"
        # CLABSI threshold
        if self.infection_type == "CLABSI" and rate >= 1:
            self.alert_required = 1

    def check_outbreak_threshold(self):
        if flt(self.total_cases) >= 3 and self.ward:
            recent = host.db.count("Infection Control Record", {
                "ward": self.ward,
                "infection_type": self.infection_type,
                "onset_date": [">=", add_days(nowdate(), -30)],
                "docstatus": ["!=", 2],
                "name": ["!=", self.name]  # Exclude current record
            })
            if recent >= 3:
                self.is_outbreak = 1
                # Create or link to outbreak record
                self.create_outbreak_record(recent)
                host.msgprint(
                    f"⚠️ Possible outbreak detected: {recent + 1} cases of {self.infection_type} in {self.ward} in the last 30 days.",
                    indicator="red", alert=True
                )
        else:
            self.is_outbreak = 0

    def create_outbreak_record(self, recent_cases):
        """Create or link to an Infection Outbreak record"""
        if not self.is_outbreak:
            return
            
        # Check if there's already an active outbreak for this ward/infection type
        existing_outbreak = host.db.get_value("Infection Outbreak", 
            {"outbreak_status": ["in", ["Active", "Contained"]],
             "causative_organism": self.causative_organism,
             "name": ["like", f"%{self.ward}%"]},
            "name")
        
        if existing_outbreak:
            self.outbreak_id = existing_outbreak
        else:
            # Create new outbreak record
            outbreak = host.new_doc("Infection Outbreak")
            outbreak.outbreak_name = f"{self.infection_type} - {self.ward} - {host.nowdate()}"
            outbreak.outbreak_type = "Healthcare-Associated Infection (HAI) Outbreak"
            outbreak.causative_organism = self.causative_organism
            outbreak.organism_details = self.organism_details
            outbreak.antibiotic_resistance_pattern = self.antibiotic_resistance
            outbreak.outbreak_status = "Active"
            outbreak.declaration_date = today()
            outbreak.severity_level = "High" if self.risk_level in ["High", "Critical"] else "Moderate"
            outbreak.first_case_date = self.onset_date
            outbreak.total_cases = recent_cases + 1
            
            # Add ward to affected wards table
            outbreak.append("affected_wards_table", {
                "ward": self.ward,
                "first_case_in_ward": self.onset_date,
                "total_cases_in_ward": recent_cases + 1,
                "ward_status": "Active"
            })
            
            outbreak.insert(ignore_permissions=True)
            self.outbreak_id = outbreak.name
            host.msgprint(f"✅ Infection Outbreak record {outbreak.name} created automatically.", alert=True)

    def set_upload_details(self):
        """Set uploaded_by and uploaded_date for evidence attachments"""
        if self.get("supporting_documents"):
            for row in self.supporting_documents:
                if not row.uploaded_by:
                    row.uploaded_by = host.session.user
                if not row.uploaded_date:
                    row.uploaded_date = today()

    def on_submit(self):
        self.db_set("record_status", "Submitted")
        if self.alert_required or self.is_outbreak:
            self.send_ipc_alert()

    def send_ipc_alert(self):
        try:
            recipients = host.users_with_role("System Manager")
            if not recipients:
                # Fallback to Infection Control Officers
                recipients = policy.users_for("notify.quality")
            
            if recipients:
                subject = f"{'🚨 OUTBREAK ALERT' if self.is_outbreak else '🔔 Infection Alert'}: {self.infection_type} — {self.ward}"
                host.sendmail(
                    recipients=recipients[:5],  # Limit to 5 recipients
                    subject=subject,
                    message=f"""
                    <h3>{subject}</h3>
                    <table border="1" cellpadding="8" style="border-collapse:collapse; width:100%; font-family: Arial, sans-serif;">
                        <tr><td style="background:#f3f4f6;"><b>Record</b></td><td>{self.name}</td></tr>
                        <tr><td style="background:#f3f4f6;"><b>Infection Type</b></td><td>{self.infection_type}</td></tr>
                        <tr><td style="background:#f3f4f6;"><b>Causative Organism</b></td><td>{self.causative_organism or 'Not identified'}</td></tr>
                        <tr><td style="background:#f3f4f6;"><b>Ward</b></td><td>{self.ward}</td></tr>
                        <tr><td style="background:#f3f4f6;"><b>Total Cases</b></td><td>{self.total_cases}</td></tr>
                        <tr><td style="background:#f3f4f6;"><b>Rate/1000 patient-days</b></td><td>{self.infection_rate_per_1000}</td></tr>
                        <tr><td style="background:#f3f4f6;"><b>Risk Level</b></td><td><b style="color:{'#dc2626' if self.risk_level in ['High','Critical'] else '#d97706'};">{self.risk_level}</b></td></tr>
                        {f'<tr><td style="background:#f3f4f6;"><b>Outbreak ID</b></td><td>{self.outbreak_id}</td></tr>' if self.outbreak_id else ''}
                    </table>
                    <p><a href="/app/infection-control-record/{self.name}">Click here to view the record</a></p>
                    """
                )
        except Exception as e:
            host.log_error(f"IPC Alert failed: {str(e)}", "Infection Control Alert")

    def on_cancel(self):
        self.db_set("record_status", "Cancelled")
        # Update outbreak record if linked
        if self.outbreak_id:
            host.db.set_value("Infection Outbreak", self.outbreak_id, "outbreak_status", "Contained")


@host.whitelist()
def get_hai_dashboard(ward=None, year=None):
    host.has_permission("Infection Control Record", "read", throw=True)
    filters = {"docstatus": 1}
    if ward:
        filters["ward"] = ward
    if year:
        filters["onset_date"] = ["between", [f"{year}-01-01", f"{year}-12-31"]]

    records = host.get_all("Infection Control Record",
        filters=filters,
        fields=["infection_type", "total_cases", "infection_rate_per_1000", "ward", "risk_level", "is_outbreak", "outbreak_id"]
    )
    
    by_type = {}
    for r in records:
        t = r.infection_type or "Unknown"
        if t not in by_type:
            by_type[t] = {"cases": 0, "count": 0, "outbreaks": 0}
        by_type[t]["cases"] += flt(r.total_cases)
        by_type[t]["count"] += 1
        if r.is_outbreak:
            by_type[t]["outbreaks"] = by_type[t].get("outbreaks", 0) + 1

    outbreaks = sum(1 for r in records if r.is_outbreak)
    high_risk = sum(1 for r in records if r.risk_level in ["High", "Critical"])
    
    # Get outbreak details
    outbreak_details = []
    if outbreaks > 0:
        outbreak_ids = list(set([r.outbreak_id for r in records if r.outbreak_id]))
        if outbreak_ids:
            outbreak_details = host.get_all("Infection Outbreak",
                filters={"name": ["in", outbreak_ids]},
                fields=["name", "outbreak_name", "outbreak_status", "total_cases", "declaration_date"]
            )

    return {
        "total_records": len(records),
        "total_cases": sum(flt(r.total_cases) for r in records),
        "outbreaks": outbreaks,
        "high_risk": high_risk,
        "by_type": [{"type": k, **v} for k, v in by_type.items()],
        "outbreak_details": outbreak_details
    }


@host.whitelist()
def get_evidence_attachments(document_name):
    """Get all evidence attachments for a document"""
    host.has_permission("Infection Control Record", "read", throw=True)
    if not document_name:
        return []
    
    doc = host.get_doc("Infection Control Record", document_name)
    attachments = []
    
    if doc.supporting_documents:
        for row in doc.supporting_documents:
            attachments.append({
                "name": row.name,
                "document_name": row.document_name,
                "document_type": row.document_type,
                "attachment": row.attachment,
                "uploaded_date": row.uploaded_date,
                "uploaded_by": row.uploaded_by,
                "description": row.description
            })
    
    return attachments
