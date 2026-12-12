# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt


from carematrix import host, policy
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import flt, nowdate, getdate, date_diff, add_days, today

class MortalityReview(Document):
    def autoname(self):
        from carematrix.host import make_autoname
        self.name = make_autoname("MR-.YYYY.-.MM.-.#####")

    def validate(self):
        self.validate_dates()
        self.validate_patient_alive()
        self.calculate_time_metrics()
        self.assess_preventability()
        self.classify_death()
        self.calculate_quality_score()
        self.calculate_icu_days()
        self.validate_contributing_factors()
        self.set_evidence_upload_details()

    def validate_dates(self):
        if self.death_date and getdate(self.death_date) > getdate(nowdate()):
            host.throw(_("Death Date cannot be in the future."))
        
        if self.review_date and self.death_date:
            if getdate(self.review_date) < getdate(self.death_date):
                host.throw(_("Review Date cannot be before Death Date."))
        
        if self.admission_date and self.death_date:
            if getdate(self.admission_date) > getdate(self.death_date):
                host.throw(_("Admission Date cannot be after Death Date."))
        
        if self.symptom_onset_date and self.death_date:
            if getdate(self.symptom_onset_date) > getdate(self.death_date):
                host.throw(_("Symptom Onset Date cannot be after Death Date."))
        
        if self.icu_admission_date and self.death_date:
            if getdate(self.icu_admission_date) > getdate(self.death_date):
                host.throw(_("ICU Admission Date cannot be after Death Date."))

    def validate_patient_alive(self):
        if self.patient:
            # Check if patient is actually deceased
            patient_status = host.db.get_value("Healthcare Patient", self.patient, "patient_status")
            if patient_status != "Deceased":
                host.msgprint(
                    _("Warning: Patient status is not marked as 'Deceased'. Please update patient record."),
                    alert=True, indicator="orange"
                )
            
            # Calculate age at death
            dob = host.db.get_value("Healthcare Patient", self.patient, "date_of_birth")
            if dob and self.death_date:
                age_at_death = date_diff(self.death_date, dob) // 365
                self.age_at_death = age_at_death

    def calculate_time_metrics(self):
        # Length of Stay
        if self.admission_date and self.death_date:
            self.length_of_stay_days = date_diff(self.death_date, self.admission_date)
        
        # Days to Review
        if self.death_date and self.review_date:
            self.days_to_review = date_diff(self.review_date, self.death_date)
            if self.days_to_review > 30:
                host.msgprint(
                    _("⚠️ Review completed more than 30 days after death. Please document reason for delay."),
                    alert=True, indicator="orange"
                )
        
        # Days from Onset to Death
        if self.symptom_onset_date and self.death_date:
            self.days_from_onset_to_death = date_diff(self.death_date, self.symptom_onset_date)

    def calculate_icu_days(self):
        if self.icu_admission_date and self.death_date:
            self.icu_days = date_diff(self.death_date, self.icu_admission_date)

    def assess_preventability(self):
        preventability_map = {
            "Definitely Preventable": 4, 
            "Probably Preventable": 3,
            "Possibly Preventable": 2, 
            "Unlikely Preventable": 1, 
            "Not Preventable": 0, 
            "Unknown": 0
        }
        
        score = preventability_map.get(self.preventability_assessment, 0)
        self.preventability_score = score
        self.is_potentially_preventable = 1 if score >= 2 else 0
        self.sentinel_event = 1 if score >= 3 else 0
        
        # Set mandatory notification for sentinel events
        if self.sentinel_event:
            self.mandatory_notification_required = 1
            if not self.notification_date:
                host.msgprint(
                    _("🚨 Sentinel event detected! Mandatory notification to regulatory authority required."),
                    alert=True, indicator="red"
                )

    def classify_death(self):
        # Death timing classification based on LOS
        if self.length_of_stay_days is not None:
            if self.length_of_stay_days < 1:
                self.death_timing_class = "Early In-Hospital Death (<24h)"
            elif self.length_of_stay_days <= 2:
                self.death_timing_class = "Acute Death (1-2 days)"
            elif self.length_of_stay_days <= 7:
                self.death_timing_class = "Sub-Acute Death (3-7 days)"
            else:
                self.death_timing_class = "Late In-Hospital Death (>7 days)"
        else:
            self.death_timing_class = "Out-of-Hospital Death"
        
        # Review priority based on death type
        death_type_priorities = {
            "Unexpected Death": 1,
            "Perioperative Death": 1,
            "Maternal Death": 1,
            "Neonatal Death": 1,
            "ICU Death": 2,
            "Surgical Death": 2,
            "Trauma Death": 2,
            "Cardiac Death": 3,
            "Neurological Death": 3,
            "Medical Death": 3,
            "Pediatric Death": 3,
            "Infant Death": 3,
            "Cancer/Palliative": 4,
            "Expected Death": 4,
            "ED Death": 2,
            "Out-of-Hospital Death": 4
        }
        
        priority_value = death_type_priorities.get(self.death_type, 3)
        priority_labels = {
            1: "1 — Critical (Immediate)",
            2: "2 — High (Within 7 days)",
            3: "3 — Medium (Within 30 days)",
            4: "4 — Low (Within 60 days)",
            5: "5 — Routine"
        }
        self.review_priority = priority_labels.get(priority_value, "3 — Medium (Within 30 days)")

    def calculate_quality_score(self):
        score_components = []
        weights = []
        
        # Diagnosis Accuracy (weight 3)
        if self.diagnosis_accuracy:
            diag_map = {"Correct": 5, "Partially Correct": 3, "Incorrect": 0, "Undetermined": 2}
            score_components.append(diag_map.get(self.diagnosis_accuracy, 0) * 3)
            weights.append(3)
        
        # Treatment Appropriateness (weight 3)
        if self.treatment_appropriateness:
            treat_map = {"Appropriate": 5, "Partially Appropriate": 3, "Inappropriate": 0, "Not Applicable": 5}
            score_components.append(treat_map.get(self.treatment_appropriateness, 0) * 3)
            weights.append(3)
        
        # Documentation Quality (weight 2)
        if self.documentation_quality:
            doc_map = {"Complete": 5, "Adequate": 4, "Incomplete": 2, "Missing": 0}
            score_components.append(doc_map.get(self.documentation_quality, 0) * 2)
            weights.append(2)
        
        if score_components and weights:
            weighted_avg = sum(score_components) / sum(weights)
            self.care_quality_score = round(weighted_avg / 5 * 100, 1)

    def validate_contributing_factors(self):
        """Analyze contributing factors for patterns"""
        if self.get("contributing_factors_category"):
            factor_counts = {}
            for factor in self.contributing_factors_category:
                category = factor.factor_category
                factor_counts[category] = factor_counts.get(category, 0) + 1
            
            # Alert on common high-impact factors
            high_impact_categories = ["Communication Failure", "Clinical Judgment Error", "System/Process Issue"]
            for category in high_impact_categories:
                if category in factor_counts:
                    host.msgprint(
                        _(f"⚠️ '{category}' identified as contributing factor. Consider system-level review."),
                        alert=True, indicator="orange"
                    )

    def set_evidence_upload_details(self):
        """Auto-populate evidence attachment metadata"""
        if self.get("evidence_attachments"):
            for row in self.evidence_attachments:
                if not row.uploaded_by:
                    row.uploaded_by = host.session.user
                if not row.uploaded_date:
                    row.uploaded_date = today()
                if not row.document_name and row.attachment:
                    # Extract filename from attachment URL
                    row.document_name = row.attachment.split("/")[-1]

    def on_submit(self):
        self.db_set({"review_status": "Completed", "closed_by": host.session.user, "closure_date": host.nowdate()})
        
        # Trigger notifications based on findings
        if self.is_potentially_preventable:
            self.send_preventable_death_alert()
        
        if self.sentinel_event:
            self.send_sentinel_event_alert()
        
        if self.death_type in ["Maternal Death", "Neonatal Death"]:
            self.flag_mandatory_review()
        
        # Create action items if corrective actions needed
        if self.corrective_actions and not self.action_assignee:
            self.create_action_item()

    def create_action_item(self):
        """Create a ToDo for corrective actions"""
        text = _("Corrective actions required from mortality review {0} ({1}; {2}; preventability: {3}). Actions: {4}. Due {5}.").format(
            self.name, self.patient_name or self.patient, self.death_type, self.preventability_assessment, host.strip_html(self.corrective_actions or ""),
            self.action_due_date or add_days(nowdate(), 30))
        host.assign_task([self.action_assignee] if self.action_assignee else policy.users_for("notify.quality"), "Mortality Review", self.name, text,
                         "High" if self.sentinel_event else "Medium")

    def send_preventable_death_alert(self):
        """Alert quality team about potentially preventable death"""
        try:
            recipients = policy.users_for("notify.quality")
            
            if not recipients:
                recipients = host.users_with_role("System Manager")[:3]
            
            if recipients:
                host.sendmail(
                    recipients=recipients,
                    subject=f"⚠️ Potentially Preventable Death: {self.name}",
                    message=f"""
                    <h3>Potentially Preventable Death Identified</h3>
                    <table border="1" cellpadding="8" style="border-collapse:collapse; width:100%;">
                        <tr><td><b>Review ID</b></td><td>{self.name}</td></tr>
                        <tr><td><b>Patient</b></td><td>{self.patient_name or self.patient}</td></tr>
                        <tr><td><b>Death Date</b></td><td>{self.death_date}</td></tr>
                        <tr><td><b>Death Type</b></td><td>{self.death_type}</td></tr>
                        <tr><td><b>Preventability</b></td><td><b style="color:#7c2d12;">{self.preventability_assessment}</b></td></tr>
                        <tr><td><b>Primary Diagnosis</b></td><td>{self.primary_diagnosis}</td></tr>
                        <tr><td><b>Department</b></td><td>{self.department}</td></tr>
                        <tr><td><b>Contributing Factors</b></td><td>{self.get_contributing_factors_summary()}</td></tr>
                    </table>
                    <p><a href="/app/mortality-review/{self.name}">🔗 Open Mortality Review</a></p>
                    """
                )
        except Exception as e:
            host.log_error(f"Preventable death alert failed: {str(e)}", "Mortality Review")

    def send_sentinel_event_alert(self):
        """Escalate sentinel events to executive leadership"""
        try:
            executives = policy.users_for("notify.executive")
            
            if executives:
                host.sendmail(
                    recipients=executives,
                    subject=f"🚨 SENTINEL EVENT: Mortality Review {self.name}",
                    message=f"""
                    <h2 style="color:#7c2d12;">🚨 SENTINEL EVENT - IMMEDIATE ATTENTION REQUIRED</h2>
                    <div style="background:#fee2e2;border:2px solid #dc2626;border-radius:10px;padding:20px;">
                        <p><b>Review ID:</b> {self.name}</p>
                        <p><b>Patient:</b> {self.patient_name or self.patient}</p>
                        <p><b>Death Date:</b> {self.death_date}</p>
                        <p><b>Death Type:</b> {self.death_type}</p>
                        <p><b>Preventability:</b> {self.preventability_assessment}</p>
                        <p><b>Preventability Score:</b> {self.preventability_score}/4</p>
                        <p><b>Care Quality Score:</b> {self.care_quality_score}%</p>
                        <p><b>Contributing Factors:</b><br>{self.get_contributing_factors_summary()}</p>
                    </div>
                    <p><a href="/app/mortality-review/{self.name}" style="background:#7c2d12;color:#fff;padding:10px 20px;text-decoration:none;border-radius:5px;">VIEW COMPLETE REVIEW</a></p>
                    """
                )
        except Exception as e:
            host.log_error(f"Sentinel event alert failed: {str(e)}", "Mortality Review")

    def get_contributing_factors_summary(self):
        """Generate HTML summary of contributing factors"""
        if not self.contributing_factors_category:
            return "None identified"
        
        summary = "<ul>"
        for factor in self.contributing_factors_category:
            severity_icon = {
                "Critical": "🔴",
                "Major": "🟠",
                "Moderate": "🟡",
                "Minor": "🟢",
                "Unknown": "⚪"
            }.get(factor.severity_impact, "⚪")
            
            summary += f"<li>{severity_icon} <b>{factor.factor_category}</b>"
            if factor.factor_subcategory:
                summary += f" - {factor.factor_subcategory}"
            if factor.description:
                summary += f"<br><small>{factor.description}</small>"
            summary += f" <i>({factor.severity_impact or 'Impact not rated'})</i></li>"
        summary += "</ul>"
        return summary

    def flag_mandatory_review(self):
        """Flag for mandatory external reporting"""
        self.mandatory_notification_required = 1
        host.msgprint(
            _(f"⚠️ {self.death_type} — This requires mandatory notification to health authorities within 48 hours."),
            indicator="red", alert=True
        )

    def on_cancel(self):
        self.db_set("review_status", "Cancelled")
        self.add_comment(text="Mortality review cancelled")

    def on_update_after_submit(self):
        """Track changes to critical fields"""
        critical_fields = ["preventability_assessment", "root_cause_analysis", 
                          "corrective_actions", "notification_date", "sentinel_event"]
        
        for field in critical_fields:
            if self.has_value_changed(field):
                old_value = (self.get_doc_before_save() or host._dict()).get(field) if self.get_doc_before_save() else None
                new_value = self.get(field)
                if old_value != new_value:
                    self.add_comment(
                        text=f"Updated {field} from '{old_value}' to '{new_value}'"
                    )


@host.whitelist()
def get_mortality_analytics(department=None, from_date=None, to_date=None, factor_category=None):
    """
    Enhanced analytics with contributing factor analysis
    """
    host.has_permission("Mortality Review", "read", throw=True)
    filters = {"docstatus": 1}
    
    if department:
        filters["department"] = department
    if from_date or to_date:
        filters["death_date"] = host.date_range(from_date, to_date)
    
    reviews = host.get_all("Mortality Review",
        filters=filters,
        fields=["name", "death_type", "preventability_assessment", "is_potentially_preventable",
                "sentinel_event", "length_of_stay_days", "age_at_death", "care_quality_score",
                "diagnosis_accuracy", "department", "death_date", "review_priority"]
    )
    
    n = len(reviews)
    if not n:
        return {"total": 0}
    
    # Core metrics
    preventable = sum(1 for r in reviews if r.is_potentially_preventable)
    sentinels = sum(1 for r in reviews if r.sentinel_event)
    avg_los = round(sum(flt(r.length_of_stay_days or 0) for r in reviews) / n, 1)
    avg_quality = round(sum(flt(r.care_quality_score or 0) for r in reviews) / n, 1)
    
    # Death type breakdown
    by_type = {}
    for r in reviews:
        t = r.death_type or "Unknown"
        by_type[t] = by_type.get(t, 0) + 1
    
    # Monthly trend
    _f = [["docstatus", "=", 1]] + ([["department", "=", department]] if department else []) + ([["death_date", "between", [from_date, to_date]]] if from_date and to_date else [])
    _rows = host.get_all("Mortality Review", filters=_f, fields=["death_date", "is_potentially_preventable"])
    monthly_trend = sorted(host.group_rows(_rows, lambda r: host.month_of(r.death_date), key_name="month", total_deaths=len,
                                           preventable_deaths=lambda g: sum(1 for r in g if host.cint(r.is_potentially_preventable))),
                           key=lambda r: r.month or "", reverse=True)[:12]
    
    # Contributing factors analysis (requires separate query)
    factor_analysis = []
    if factor_category or not department:
        _f = [["docstatus", "=", 1]] + ([["department", "=", department]] if department else []) + ([["death_date", "between", [from_date, to_date]]] if from_date and to_date else [])
        _reviews = [r.name for r in host.get_all("Mortality Review", filters=_f, fields=["name"])]
        _cf = {"parenttype": "Mortality Review", "parent": ["in", _reviews or [""]]}
        if factor_category:
            _cf["factor_category"] = factor_category
        _rows = host.get_all("Contributing Factor Category", filters=_cf, fields=["factor_category"])
        factor_analysis = sorted(host.group_rows(_rows, "factor_category", frequency=len), key=lambda r: r.frequency, reverse=True)
    
    return {
        "total": n,
        "preventable": preventable,
        "sentinels": sentinels,
        "preventable_rate": round(preventable / n * 100, 1) if n else 0,
        "avg_los": avg_los,
        "avg_quality_score": avg_quality,
        "by_type": [{"type": k, "count": v} for k, v in sorted(by_type.items(), key=lambda x: -x[1])],
        "monthly_trend": monthly_trend,
        "factor_analysis": factor_analysis
    }


@host.whitelist()
def get_patient_mortality_history(patient):
    """Get all mortality reviews for a patient"""
    host.has_permission("Mortality Review", "read", throw=True)
    if not patient:
        return []
    
    return host.get_all("Mortality Review",
        filters={"patient": patient, "docstatus": 1},
        fields=["name", "death_date", "death_type", "preventability_assessment", 
                "primary_diagnosis", "care_quality_score"],
        order_by="death_date desc"
    )


@host.whitelist()
def get_contributing_factors_report(from_date=None, to_date=None):
    """Generate report on contributing factors"""
    host.has_permission("Mortality Review", "read", throw=True)
    # one fixed query: an unused date is NULL and its condition is simply true. Nothing is ever pasted into the SQL text.
    _f = [["docstatus", "=", 1]] + ([["death_date", ">=", from_date]] if from_date else []) + ([["death_date", "<=", to_date]] if to_date else [])
    _dept = {r.name: r.department for r in host.get_all("Mortality Review", filters=_f, fields=["name", "department"])}
    _rows = host.get_all("Contributing Factor Category", filters={"parenttype": "Mortality Review", "parent": ["in", list(_dept) or [""]]}, fields=["parent", "factor_category"])
    for _r in _rows:
        _r["department"] = _dept.get(_r.parent)
    data = sorted(host.group_rows(_rows, lambda r: (r.factor_category, r.department), key_name="k", count=len), key=lambda r: r["count"], reverse=True)
    for _g in data:
        _g["factor_category"], _g["department"] = _g.pop("k")

    return data
