# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Code Blue Event: the record of a cardiac arrest or rapid-response call, built for the debrief and for audit.

Times are typed as clock times on the event date; this works out the full timeline and the intervals that matter (time to CPR, time to first shock,
time to ROSC) and flags the ones outside the usual targets for review. An active event can be saved with gaps: it is written in the middle of a resuscitation.
Completing it asks for what a review needs."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint

from carematrix.utils.clinical import at, fill_patient_info, minutes_between

SHOCKABLE = ("Ventricular Fibrillation", "Ventricular Tachycardia")
TARGET_CPR_MIN, TARGET_SHOCK_MIN, TARGET_RESPONSE_MIN = 1.0, 2.0, 5
FINAL = ("Completed", "Under Review", "Closed")


class CodeBlueEvent(Document):
    def validate(self):
        fill_patient_info(self)
        self.build_timeline()
        self.reconcile_defibrillation()
        self.flag_quality()
        if self.event_status in FINAL:
            self.check_complete()
        if self.event_status == "Closed":
            self.check_closeable()

    def build_timeline(self):
        d = self.event_date
        arrest = at(d, self.event_time)
        self.arrest_datetime = arrest
        self.first_cpr_datetime = at(d, self.cpr_start_time, after=arrest) if self.cpr_start_time else None
        self.first_defibrillation_datetime = at(d, self.first_shock_time, after=arrest) if self.first_shock_time else None
        self.rosc_datetime = at(d, self.rosc_time, after=arrest) if self.rosc_time else None
        self.resuscitation_end_datetime = at(d, self.event_end_time, after=arrest) if self.event_end_time else None
        leader = next((m for m in self.team_members or [] if m.team_member and m.team_member == self.code_team_leader and m.arrival_time), None)
        arrival = at(d, leader.arrival_time, after=arrest) if leader else (at(d, self.team_arrival_time, after=arrest) if self.team_arrival_time else None)
        self.team_leader_arrival_datetime = arrival
        if self.call_time and self.team_arrival_time:
            self.response_time = max(0, int(minutes_between(at(d, self.call_time, after=arrest), at(d, self.team_arrival_time, after=at(d, self.call_time, after=arrest)), 0)))
        self.time_to_first_responder = minutes_between(arrest, self.first_responder_datetime)
        self.time_to_first_cpr = minutes_between(arrest, self.first_cpr_datetime)
        self.time_to_first_defibrillation = minutes_between(arrest, self.first_defibrillation_datetime)
        self.time_to_team_leader = minutes_between(arrest, arrival)
        self.time_to_rosc = minutes_between(arrest, self.rosc_datetime)
        self.total_resuscitation_minutes = minutes_between(arrest, self.resuscitation_end_datetime)
        self.total_event_duration = int(self.total_resuscitation_minutes) if self.total_resuscitation_minutes is not None else None
        if self.rosc_datetime:
            self.rosc_achieved = 1

    def reconcile_defibrillation(self):
        """The shock table, when used, is the record of how many shocks were given and when the first one was."""
        shocks = sorted((s for s in self.defibrillation_events or [] if s.shock_time), key=lambda s: str(s.shock_time))
        if shocks:
            self.number_of_shocks = len(self.defibrillation_events)
            self.defibrillation_performed = 1
            if not self.first_shock_time:
                self.first_shock_time = shocks[0].shock_time
                self.first_defibrillation_datetime = at(self.event_date, self.first_shock_time, after=self.arrest_datetime)
                self.time_to_first_defibrillation = minutes_between(self.arrest_datetime, self.first_defibrillation_datetime)
                self.initial_energy = self.initial_energy or shocks[0].energy_joules
        elif cint(self.number_of_shocks) and not cint(self.defibrillation_performed):
            self.defibrillation_performed = 1

    def flag_quality(self):
        flags = []
        if self.time_to_first_cpr is not None and self.time_to_first_cpr > TARGET_CPR_MIN:
            flags.append(f"CPR started {self.time_to_first_cpr:g} min after the arrest (target {TARGET_CPR_MIN:g})")
        if self.initial_rhythm in SHOCKABLE:
            if self.time_to_first_defibrillation is None and not cint(self.defibrillation_performed) and self.event_status in FINAL:
                flags.append("Shockable rhythm and no shock recorded")
            elif self.time_to_first_defibrillation is not None and self.time_to_first_defibrillation > TARGET_SHOCK_MIN:
                flags.append(f"First shock {self.time_to_first_defibrillation:g} min after the arrest (target {TARGET_SHOCK_MIN:g})")
        if cint(self.response_time) > TARGET_RESPONSE_MIN:
            flags.append(f"Team took {cint(self.response_time)} min to arrive (target {TARGET_RESPONSE_MIN})")
        if self.cpr_compression_rate and not 100 <= cint(self.cpr_compression_rate) <= 120:
            flags.append(f"Compression rate {cint(self.cpr_compression_rate)}/min (target 100-120)")
        if self.cpr_compression_depth and not 5 <= float(self.cpr_compression_depth) <= 6:
            flags.append(f"Compression depth {self.cpr_compression_depth} cm (target 5-6)")
        self.quality_flags = "; ".join(flags) or None
        if flags or self.event_outcome == "Death":
            self.quality_review_required = 1

    def check_complete(self):
        problems = []
        if not self.code_team_leader:
            problems.append(_("the team leader"))
        if self.event_outcome == "Continued Resuscitation":
            problems.append(_("a final outcome (it cannot be completed while resuscitation continues)"))
        if self.event_outcome == "ROSC" and not self.rosc_time:
            problems.append(_("the time of ROSC"))
        if self.event_outcome != "Continued Resuscitation" and not self.event_end_time:
            problems.append(_("the time the event ended"))
        if self.event_outcome == "Death":
            if not self.time_of_death:
                problems.append(_("the time of death"))
            if not (cint(self.family_notified) or (self.family_support_provided or "").strip()):
                problems.append(_("whether the family was told (or why not)"))
        if problems:
            host.throw(_("Before completing the event, record: {0}.").format(", ".join(problems)), title=_("Code record incomplete"))

    def check_closeable(self):
        missing = [label for field, label in (("code_sheet_completed", _("the code sheet")), ("debriefing_completed", _("the debrief"))) if not cint(self.get(field))]
        if missing:
            host.throw(_("The event cannot be closed until {0} is done.").format(", ".join(missing)))


@host.whitelist()
def trigger_code_blue_alert(location, event_type="Code Blue", details=None):
    """Broadcast an alert to every logged-in user. It carries the place and the type of call only: never a patient's name."""
    # only staff who may raise a Code Blue can broadcast one: not any logged-in user (a portal account could otherwise alarm the whole hospital)
    host.has_permission("Code Blue Event", "create", throw=True)
    esc = host.escape_html  # shown on every screen: never let typed text become markup
    host.publish_realtime("carematrix_code_blue", {"location": esc((location or "")[:120]), "event_type": esc((event_type or "Code Blue")[:40]), "details": esc((details or "")[:200]), "called_by": host.session.user})
    return {"alerted": True}
