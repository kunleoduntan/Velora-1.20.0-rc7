# EnergyOne v0.88.2 — Velora-native frontend and HR master alignment

## Architecture corrections
- Replaced the EnergyOne Employee master with the standard VeloraERP HR `Employee` master.
- Updated all EnergyOne employee-reference Link fields to target `Employee`.
- Removed the EnergyOne Employee DocType, controller, and duplicate master menu entry.
- Form handlers now use `velora.ui.form.on`.
- Form JavaScript is stored inside each owning DocType directory and registered through `doctype_js`.
- Shared calculation and field-fetch helpers remain in the shared frontend directory; DocType event handlers are local.

## Operational calculations
- Meter Reading volume preview and related fetches.
- Terminal Meter Reading rollover/movement/net-volume preview and meter-point related fields.
- Terminal Loading Operation measured-volume preview and unit fetch.
- Tank Dip opening-volume suggestion.
- Nozzle pump-to-station fetch.
- Operational Facility sector fetch.

## Qualification
Static/source tests validate package structure, references, JavaScript syntax, and calculations. Live Velora runtime Link search/fetch and DocType JS loading must still be tested in the target environment.
