# EnergyOne 0.88.6 — Native Velora operational performance hubs

Installable source for EnergyOne, requiring Velora 1.19.5 and VeloraERP (and its required ProjectOne dependency). Rebuild the framework Desk assets before packaging or deployment. See `docs/release-history/RELEASE_NOTES_v0.88.6.md` and the previous release notes for migration and employee reference checks.

- `energyone/doctype/`: metadata, authoritative controllers and local form scripts.
- `energyone/frontend/`: reusable calculation sources, not global form registrations.
- `energyone/hub_definitions.json`: declarative native hub groups and overview widgets.
- `energyone/report/`: native report definitions and execution code; XLSX export is handled by Velora.
- `energyone/services/`: specialized operational services.
- `energyone/hooks.py`: framework integration and app lifecycle.
- `tests/`: source regression tests; `docs/legacy-ui/`: archived unsupported UI code, not active assets.

Build/install with normal Python package tooling after dependency validation, and register/install in the appropriate company workspace. Back up and validate existing employee references before migration. Source ZIP is not a production-built framework bundle.
