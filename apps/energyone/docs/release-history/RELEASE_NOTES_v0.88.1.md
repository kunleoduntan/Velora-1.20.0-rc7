# EnergyOne v0.88.1 — Frontend Computation and Link Qualification

## Added
- Reusable JavaScript calculation library for arithmetic, aggregation, percentage, variance, date and operational measurement calculations.
- Form-level live calculation and related-field preview handlers for Meter Reading, Terminal Meter Reading, Terminal Loading Operation, Tank Dip, Nozzle, Operational Facility and EnergyOne Employee.
- Static Link metadata integrity tests covering targets and duplicate fieldnames.
- Complete Link-field matrix and runtime qualification checklist.
- Field derivation catalogue explaining the read-only/derived fields identified in source.

## Fixed
- Tank last closing volume now updates from submitted Tank Dips and restores from the latest remaining submitted Tank Dip when a dip is cancelled.
- EnergyOne source imports and hook provider/scheduler paths were normalized to the actual `energyone` package structure.
- Forecourt dashboard and runtime-intelligence routes were consolidated into the package API route provider so the configured provider can expose the full route surface.
- Redundant top-level API route module removed after its dashboard/runtime route functionality was moved into package route modules.

## Validation
- Python test suite: 40 passed.
- JavaScript calculation tests: 19 passed.
- Python compilation and AST validation: passed.
- Package imports: `energyone.api_routes` and `energyone.forecourt_routes` imported successfully.
- Static Link audit: 160 Link fields, 102 DocTypes containing Link fields, 51 targets; all targets resolve to EnergyOne metadata.
- Live Link search/fetch tests remain pending actual Velora server qualification.
