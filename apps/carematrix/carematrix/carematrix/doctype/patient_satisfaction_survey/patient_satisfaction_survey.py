# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt


from carematrix import host, policy
from carematrix.host import _
from carematrix.host import date_diff
from carematrix.base import CareDocument as Document
from carematrix.host import flt, nowdate, getdate, add_days, today

class PatientSatisfactionSurvey(Document):
    def autoname(self):
        from carematrix.host import make_autoname
        self.name = make_autoname("PSS-.YYYY.-.MM.-.#####")

    def validate(self):
        self.validate_dates()
        self.validate_scores()
        self.calculate_domain_scores()
        self.calculate_overall_score()
        self.calculate_nps()
        self.determine_satisfaction_level()
        self.calculate_length_of_stay()
        self.validate_follow_up()
        self.set_staff_mentions()

    def validate_dates(self):
        if self.survey_date and getdate(self.survey_date) > getdate(nowdate()):
            host.throw(_("Survey Date cannot be in the future."))
        
        if self.discharge_date and self.survey_date:
            if getdate(self.discharge_date) > getdate(self.survey_date):
                host.throw(_("Survey Date cannot be before Discharge Date."))
        
        if self.follow_up_date and self.follow_up_date < getdate(nowdate()):
            host.msgprint(
                _("Follow-up date is in the past. Please update if needed."),
                alert=True, indicator="orange"
            )

    def validate_scores(self):
        score_fields = [
            "nursing_care_score", "physician_care_score", "facility_cleanliness_score",
            "food_quality_score", "waiting_time_score", "communication_score",
            "discharge_process_score", "overall_experience_score", "likelihood_to_recommend"
        ]
        
        for field in score_fields:
            val = flt(self.get(field))
            if val and (val < 0 or val > 10):
                host.throw(_(f"{field.replace('_', ' ').title()} must be between 0 and 10."))

    def calculate_length_of_stay(self):
        if self.admission_date and self.discharge_date:
            self.length_of_stay = date_diff(self.discharge_date, self.admission_date)

    def calculate_domain_scores(self):
        # Clinical Domain (Nursing + Physician)
        clinical_scores = [s for s in [flt(self.nursing_care_score), flt(self.physician_care_score)] if s > 0]
        self.clinical_domain_score = round(sum(clinical_scores) / len(clinical_scores), 1) if clinical_scores else 0

        # Environment Domain (Cleanliness + Food)
        env_scores = [s for s in [flt(self.facility_cleanliness_score), flt(self.food_quality_score)] if s > 0]
        self.environment_domain_score = round(sum(env_scores) / len(env_scores), 1) if env_scores else 0

        # Process Domain (Waiting + Discharge)
        proc_scores = [s for s in [flt(self.waiting_time_score), flt(self.discharge_process_score)] if s > 0]
        self.process_domain_score = round(sum(proc_scores) / len(proc_scores), 1) if proc_scores else 0

        # Communication Domain
        self.communication_domain_score = flt(self.communication_score)

    def calculate_overall_score(self):
        all_scores = [
            flt(self.nursing_care_score), flt(self.physician_care_score),
            flt(self.facility_cleanliness_score), flt(self.food_quality_score),
            flt(self.waiting_time_score), flt(self.communication_score),
            flt(self.discharge_process_score), flt(self.overall_experience_score)
        ]
        valid = [s for s in all_scores if s > 0]
        
        if valid:
            self.composite_score = round(sum(valid) / len(valid), 2)
            self.composite_score_pct = round(self.composite_score / 10 * 100, 1)
            
            # Top box score (scores of 9 or 10)
            top_box = sum(1 for s in valid if s >= 9)
            self.top_box_count = top_box
            self.top_box_percentage = round(top_box / len(valid) * 100, 1) if valid else 0

    def calculate_nps(self):
        """Net Promoter Score from likelihood_to_recommend (0-10)"""
        nps = flt(self.likelihood_to_recommend)
        
        if nps >= 9:
            self.nps_category = "Promoter"
            self.nps_value = 100
        elif nps >= 7:
            self.nps_category = "Passive"
            self.nps_value = 0
        elif nps > 0:
            self.nps_category = "Detractor"
            self.nps_value = -100
        else:
            self.nps_category = "Not Scored"
            self.nps_value = 0

    def determine_satisfaction_level(self):
        score = flt(self.composite_score)
        
        if score >= 9:
            self.satisfaction_level = "Excellent"
        elif score >= 7.5:
            self.satisfaction_level = "Very Good"
        elif score >= 6:
            self.satisfaction_level = "Good"
        elif score >= 4.5:
            self.satisfaction_level = "Fair"
        else:
            self.satisfaction_level = "Poor"
        
        # Flag for follow-up if score is low
        if score < 5 and score > 0:
            self.requires_follow_up = 1
            if not self.follow_up_date:
                self.follow_up_date = add_days(nowdate(), 3)  # Default 3 days follow-up

    def validate_follow_up(self):
        """Validate follow-up assignments"""
        if self.requires_follow_up and not self.follow_up_by:
            host.msgprint(
                _("⚠️ This survey requires follow-up. Please assign a person to follow up."),
                alert=True, indicator="orange"
            )

    def set_staff_mentions(self):
        """Auto-categorize staff mentions from comments"""
        if self.comments and not self.staff_mentioned:
            # Simple NLP to detect staff names (implement based on your needs)
            # This is a placeholder - you might want to implement actual staff detection
            pass

    def on_submit(self):
        self.db_set("survey_status", "Submitted")
        
        # Trigger alerts for low scores
        if self.requires_follow_up:
            self.trigger_follow_up()
        
        # Celebrate excellent scores
        if self.satisfaction_level == "Excellent":
            self.celebrate_excellent_score()
        
        # Recognize staff mentioned positively
        self.recognize_staff()

    def trigger_follow_up(self):
        """Create follow-up task for low scores"""
        host.msgprint(
            _(f"⚠️ Low satisfaction score ({self.composite_score}/10). Follow-up with patient recommended."),
            indicator="orange", alert=True
        )
        
        # Create a ToDo for follow-up
        text = _("Patient follow-up required for survey {0}: patient {1}, composite score {2}/10 ({3}). Comments: {4}. Contact the patient, record the feedback and escalate if needed. Due {5}.").format(
            self.name, self.patient_name, self.composite_score, self.satisfaction_level, host.strip_html(self.comments or "") or _("none"),
            self.follow_up_date or add_days(nowdate(), 3))
        host.assign_task([self.follow_up_by] if self.follow_up_by else policy.users_for("notify.quality"), "Patient Satisfaction Survey", self.name, text, "High")

    def celebrate_excellent_score(self):
        """Send recognition for excellent scores"""
        # Get department head or manager
        department_head = None
        if self.department:
            department_head = host.db.get_value("Department", self.department, "department_head")
        
        recipients = []
        if department_head:
            recipients.append(department_head)
        
        # Also notify quality team
        quality_users = policy.users_for("notify.quality")
        recipients.extend(quality_users[:2])  # Limit to 2 quality managers
        
        if recipients:
            try:
                host.sendmail(
                    recipients=recipients,
                    subject=f"🌟 Excellent Patient Satisfaction Score - {self.name}",
                    message=f"""
                    <h3>🌟 Outstanding Patient Satisfaction!</h3>
                    <p>A patient has rated their experience as <b>EXCELLENT</b>.</p>
                    <table border="1" cellpadding="8" style="border-collapse:collapse;">
                        <tr><td><b>Patient</b></td><td>{self.patient_name}</td></tr>
                        <tr><td><b>Composite Score</b></td><td>{self.composite_score}/10</td></tr>
                        <tr><td><b>Satisfaction Level</b></td><td style="color:#16a34a;">{self.satisfaction_level}</td></tr>
                        <tr><td><b>NPS Category</b></td><td>{self.nps_category}</td></tr>
                        <tr><td><b>Department</b></td><td>{self.department}</td></tr>
                        <tr><td><b>Comments</b></td><td><i>"{self.comments or 'No comments'}"</i></td></tr>
                    </table>
                    <p><a href="/app/patient-satisfaction-survey/{self.name}">View Full Survey</a></p>
                    """
                )
            except Exception as e:
                host.log_error(f"Failed to send celebration email: {str(e)}", "Patient Satisfaction")

    def recognize_staff(self):
        """Recognize staff mentioned positively"""
        if self.staff_mentioned:
            for mention in self.staff_mentioned:
                if mention.mention_type == "Positive Mention":
                    # Send recognition to the staff member
                    try:
                        host.sendmail(
                            recipients=[mention.staff_name],
                            subject=f"🌟 Patient Recognition - {self.name}",
                            message=f"""
                            <h3>🌟 You've Been Recognized!</h3>
                            <p>A patient mentioned you positively in their satisfaction survey.</p>
                            <p><b>Comment:</b> <i>"{mention.comment or 'No specific comment'}"</i></p>
                            <p>Thank you for providing excellent care!</p>
                            """
                        )
                    except Exception:
                        pass

    def on_cancel(self):
        self.db_set("survey_status", "Cancelled")


@host.whitelist()
def get_satisfaction_analytics(department=None, from_date=None, to_date=None, survey_method=None):
    """
    Enhanced analytics with trend analysis and staff recognition
    """
    host.has_permission("Patient Satisfaction Survey", "read", throw=True)
    filters = {"docstatus": 1}
    
    if department:
        filters["department"] = department
    if from_date or to_date:
        filters["survey_date"] = host.date_range(from_date, to_date)
    if survey_method:
        filters["survey_method"] = survey_method
    
    surveys = host.get_all("Patient Satisfaction Survey",
        filters=filters,
        fields=["name", "composite_score", "composite_score_pct", "nps_category", "satisfaction_level",
                "clinical_domain_score", "environment_domain_score", "process_domain_score",
                "communication_domain_score", "nursing_care_score", "physician_care_score",
                "facility_cleanliness_score", "waiting_time_score", "likelihood_to_recommend",
                "survey_date", "department", "requires_follow_up"]
    )
    
    if not surveys:
        return {"total": 0}
    
    n = len(surveys)
    avg = lambda field: round(sum(flt(s.get(field, 0)) for s in surveys) / n, 1)
    
    # NPS Calculation
    promoters = sum(1 for s in surveys if s.nps_category == "Promoter")
    detractors = sum(1 for s in surveys if s.nps_category == "Detractor")
    nps = round((promoters - detractors) / n * 100, 1) if n > 0 else 0
    
    # Satisfaction distribution
    excellent = sum(1 for s in surveys if s.satisfaction_level == "Excellent")
    very_good = sum(1 for s in surveys if s.satisfaction_level == "Very Good")
    good = sum(1 for s in surveys if s.satisfaction_level == "Good")
    fair = sum(1 for s in surveys if s.satisfaction_level == "Fair")
    poor = sum(1 for s in surveys if s.satisfaction_level == "Poor")
    
    # Follow-up required
    follow_up_needed = sum(1 for s in surveys if s.requires_follow_up)
    
    # Monthly trend
    _f = [["docstatus", "=", 1]] + ([["department", "=", department]] if department else []) + ([["survey_date", "between", [from_date, to_date]]] if from_date and to_date else [])
    _rows = host.get_all("Patient Satisfaction Survey", filters=_f, fields=["survey_date", "composite_score", "nps_category"])
    monthly_trend = sorted(host.group_rows(_rows, lambda r: host.month_of(r.survey_date), key_name="month", survey_count=len, avg_score=lambda g: host.avg(g, "composite_score"),
                                           promoters=lambda g: sum(1 for r in g if r.nps_category == "Promoter"), detractors=lambda g: sum(1 for r in g if r.nps_category == "Detractor")),
                           key=lambda r: r.month or "", reverse=True)[:12]
    
    return {
        "total": n,
        "avg_composite": avg("composite_score"),
        "avg_composite_pct": avg("composite_score_pct"),
        "nps": nps,
        "promoters": promoters,
        "promoter_pct": round(promoters / n * 100, 1),
        "detractors": detractors,
        "detractor_pct": round(detractors / n * 100, 1),
        "passives": n - promoters - detractors,
        "excellent_pct": round(excellent / n * 100, 1),
        "very_good_pct": round(very_good / n * 100, 1),
        "good_pct": round(good / n * 100, 1),
        "fair_pct": round(fair / n * 100, 1),
        "poor_pct": round(poor / n * 100, 1),
        "follow_up_needed": follow_up_needed,
        "domains": {
            "Clinical": avg("clinical_domain_score"),
            "Environment": avg("environment_domain_score"),
            "Process": avg("process_domain_score"),
            "Communication": avg("communication_domain_score")
        },
        "individual_scores": {
            "Nursing Care": avg("nursing_care_score"),
            "Physician Care": avg("physician_care_score"),
            "Cleanliness": avg("facility_cleanliness_score"),
            "Food Quality": avg("food_quality_score"),
            "Waiting Time": avg("waiting_time_score"),
            "Communication": avg("communication_score"),
            "Discharge": avg("discharge_process_score"),
            "Overall": avg("overall_experience_score")
        },
        "monthly_trend": monthly_trend
    }


@host.whitelist()
def get_staff_recognition(from_date=None, to_date=None):
    """Get staff recognition report from positive mentions"""
    host.has_permission("Patient Satisfaction Survey", "read", throw=True)
    filters = {}
    if from_date or to_date:
        filters["survey_date"] = host.date_range(from_date, to_date)
    
    _f = [["docstatus", "=", 1]] + ([["survey_date", "between", [from_date, to_date]]] if from_date and to_date else [])
    _surveys = {s.name: s.department for s in host.get_all("Patient Satisfaction Survey", filters=_f, fields=["name", "department"])}
    _rows = host.get_all("Staff Mentioned", filters={"parenttype": "Patient Satisfaction Survey", "parent": ["in", list(_surveys) or [""]], "mention_type": "Positive Mention"},
                         fields=["parent", "staff_name", "staff_role"])
    for _r in _rows:
        _r["department"] = _surveys.get(_r.parent)
    staff_mentions = sorted(host.group_rows(_rows, lambda r: (r.staff_name, r.staff_role), key_name="who", mention_count=len,
                                            departments=lambda g: ",".join(sorted({r.department for r in g if r.department}))), key=lambda r: r.mention_count, reverse=True)
    for _g in staff_mentions:
        _g["staff_name"], _g["staff_role"] = _g.pop("who")
    
    return staff_mentions


@host.whitelist()
def get_follow_up_list(department=None):
    """Get list of surveys requiring follow-up"""
    host.has_permission("Patient Satisfaction Survey", "read", throw=True)
    filters = {
        "requires_follow_up": 1,
        "docstatus": 1,
        "follow_up_date": ["<=", nowdate()]
    }
    if department:
        filters["department"] = department
    
    return host.get_all("Patient Satisfaction Survey",
        filters=filters,
        fields=["name", "patient_name", "composite_score", "satisfaction_level",
                "follow_up_date", "follow_up_by", "follow_up_notes", "comments"],
        order_by="follow_up_date asc"
    )
