# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Trauma Registry: the quality-and-research record of a trauma patient from injury to outcome.

Calculates the standard injury scores from what was recorded: Injury Severity Score (ISS), Revised Trauma Score (RTS) and the TRISS probability of survival,
and the intervals that trauma systems audit (injury to hospital, door to team, door to CT, door to theatre). These are for audit and research, not bedside decisions."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint

from carematrix.utils import scores
from carematrix.utils.clinical import at, fill_patient_info, minutes_between

REGIONS = {"Head/Neck": "head_ais", "Face": "face_ais", "Chest": "chest_ais", "Abdomen": "abdomen_ais", "Extremity": "extremity_ais", "External": "ais_external"}


class TraumaRegistry(Document):
    def validate(self):
        fill_patient_info(self)
        self.patient_age = host.db.get_value("Healthcare Patient", self.patient, "age")
        self.build_times()
        self.calculate_scores()
        self.validate_outcome()

    def build_times(self):
        injury = at(self.incident_date, self.incident_time)
        self.injury_datetime = injury
        self.ems_dispatch_datetime = at(self.incident_date, self.dispatch_time, after=injury) if self.dispatch_time else None
        arrival = at(self.trauma_date, self.hospital_arrival_time, after=injury) if self.hospital_arrival_time else at(self.trauma_date, self.trauma_time, after=injury)
        self.hospital_arrival_datetime = arrival
        self.trauma_team_activation_datetime = at(self.trauma_date, self.activation_time, after=injury) if self.activation_time else None
        whole = lambda a, b: None if (a is None or b is None) else int(minutes_between(a, b, 0))  # noqa: E731
        self.prehospital_time_minutes = whole(injury, arrival)
        self.door_to_team_minutes = whole(arrival, self.trauma_team_activation_datetime)  # negative = the team was alerted before arrival
        self.door_to_ct_minutes = whole(arrival, self.first_ct_datetime)
        self.door_to_ot_minutes = whole(arrival, self.ot_admission_datetime)
        if self.ot_admission_datetime and self.hospital_arrival_datetime and minutes_between(arrival, self.ot_admission_datetime) < 0:
            host.throw(_("Theatre time is before hospital arrival."))

    def calculate_scores(self):
        for field in list(REGIONS.values()) + ["spine_ais"]:
            value = self.get(field)
            if value is not None and not 0 <= cint(value) <= 6:
                host.throw(_("{0} must be between 0 and 6.").format(host.label(self.doctype, field)))
        by_region = {name: cint(self.get(field)) for name, field in REGIONS.items()}
        spine_region = {"Head/Neck": "Head/Neck", "Chest": "Chest", "Abdomen": "Abdomen", "Extremity": "Extremity"}.get(self.spine_region)
        if cint(self.spine_ais) and spine_region:
            by_region[spine_region] = max(by_region[spine_region], cint(self.spine_ais))
        elif cint(self.spine_ais):
            host.msgprint(_("Spine injury is not counted in the ISS until you choose the region it belongs to."), alert=True, indicator="orange")
        score = scores.iss(by_region)
        self.injury_severity_score, self.iss_severity = score, scores.iss_severity(score)
        sbp, _dbp = scores.parse_bp(self.initial_bp)
        self.systolic_bp_on_arrival = sbp
        cg, cs, cr, rts = scores.rts_coded(self.initial_gcs, sbp, self.initial_respiratory_rate)
        self.rts_gcs_coded, self.rts_sbp_coded, self.rts_rr_coded, self.revised_trauma_score = cg, cs, cr, rts
        ps = scores.triss_ps(rts, score, self.patient_age, (self.trauma_type or "").startswith("Penetrating"))
        self.probability_of_survival = round(ps * 100, 1) if ps is not None else None
        self.iss_mortality_estimate = f"{round((1 - ps) * 100)}%" if ps is not None else None
        self.triss_interpretation = None if ps is None else "Survival expected (Ps 50% or more)" if ps >= 0.5 else "Survival unexpected (Ps under 50%): review the care given"

    def validate_outcome(self):
        died = cint(self.patient_died) or self.discharge_status in ("Dead", "DOA") or self.ed_disposition in ("DOA", "Died in ED")
        if died:
            self.patient_died = 1
            if not self.time_of_death and self.discharge_status != "DOA":
                host.throw(_("Record the time of death."))
            if self.registry_status in ("Completed", "Closed") and not cint(self.peer_review_completed):
                host.throw(_("A trauma death needs its peer review before the registry entry can be completed."))
        elif self.registry_status in ("Completed", "Closed") and not self.discharge_status:
            host.throw(_("Record the discharge status before completing the registry entry."))
