# Batch 73 — Action Lifecycle Automation (v0.84.0)

- Defines configurable action status transitions, including reopen handling.
- Guards activation and completion with framework approval state and configured evidence requirements.
- Records lifecycle transition events with actor and reason context.
- Adds overdue, unassigned, and escalation eligibility monitoring.
- Approval routing and escalation dispatch remain delegated to the Velora Framework workflow/notification services.
