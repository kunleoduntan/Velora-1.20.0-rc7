# EnergyOne Frontend Computation & Link Field Standard

**Release:** v0.88.1 architectural enhancement
**Scope:** responsive frontend computation, authoritative backend recalculation, and Link-field qualification

## 1. Computation architecture

EnergyOne uses a two-pass computation model: JavaScript calculates previews immediately in the browser; Python/backend recalculates and validates authoritative values on save/submit/post. Browser values are never trusted for critical, financial, inventory, safety, compliance, authorization, or posting outcomes.

### Frontend responsibilities
- Instant quantity × rate, line totals, subtotals, percentages, ratios, variances, KPI display calculations, date differences and non-authoritative validations.
- Responsive UI behavior, derived display values and calculation previews.
- No `eval`/dynamic code execution. Computations use a named, tested operation API.

### Backend responsibilities
- Recalculate authoritative values from source fields.
- Enforce precision, business rules, range/consistency checks, permission and transaction constraints.
- Reject tampered or stale derived values; persist authoritative server results.
- Keep audit-critical calculations traceable to source fields and calculation rules.

## 2. JavaScript computation utility

The asset `frontend/energyone-calculations.js` exposes `window.EnergyOneCalculations` and the same module for Node tests. It is included in `hooks.py` frontend assets.

| Operation | Meaning |
|---|---|
| `multiply(a,b,precision)` | Product; e.g. quantity × rate |
| `add(a,b,precision)` / `subtract(a,b,precision)` | Basic arithmetic |
| `sum(values)` / `average(values)` | Aggregation |
| `divide(a,b,precision)` | Division; returns `null` when denominator is zero |
| `percent(part,whole)` | Part as percentage of whole |
| `percentageOf(base,rate)` | Percentage amount from base and rate |
| `variance(actual,target)` | Actual minus target |
| `variancePercent(actual,target)` | Variance as % of absolute target |
| `min(values)` / `max(values)` | Range calculations |
| `clamp(value,lower,upper)` | Constrain a value |
| `dateDiffDays(start,end)` | Calendar-day difference |
| `evaluate(operation,args,precision)` | Named operation dispatcher; no dynamic formula execution |

### Example: quantity × rate

```javascript
const calc = window.EnergyOneCalculations;
const lineAmount = calc.multiply(frm.doc.quantity, frm.doc.unit_rate, 2);
frm.set_value("amount", lineAmount); // instant UI preview
```

The controller must independently recalculate `amount` before the document is saved or submitted.

### Example: variance

```javascript
const delta = calc.variance(frm.doc.actual_value, frm.doc.target_value, 3);
const deltaPct = calc.variancePercent(frm.doc.actual_value, frm.doc.target_value, 2);
```

### Precision and safety rules
- Precision is explicit; default precision is 2 for `round`, while arithmetic helpers default to 6 decimal places for operational intermediate values.
- Blank/non-numeric input is normalized to zero for arithmetic helpers; `average` ignores blanks and invalid values.
- Division and percentage operations with a zero denominator return `null`.
- The library does not use `eval`, `Function`, or execute user-provided formula strings.
- JavaScript floating-point preview is not an accounting authority; server-side decimal/precision policy must govern persisted values.

## 3. Existing DocType field metadata audit

The source contains **147 fields** with a default, read-only flag, dependency, fetch-from, or formula metadata. In this release, static metadata has **30 read-only fields**, **123 default-bearing fields**, and **0 explicit `fetch_from` or `formula` metadata entries**. Field computation should therefore be documented by controller/business-service logic where applicable; read-only alone does not prove how a value is derived.

### Read-only fields (field derivation review list)

| DocType | Field | Type | Default |
|---|---|---|---|
| EnergyOne Settings | `erp_integration_detected` | Check | 0 |
| EnergyOne Settings | `erp_integration_status` | Select | Standalone |
| EnergyOne Settings | `erp_capabilities_summary` | Text | — |
| EnergyOne Settings | `erp_last_detection` | Datetime | — |
| Depot | `operational_facility` | Link | — |
| Depot | `total_storage_capacity` | Float | — |
| Terminal Operations Profile | `loading_bay_count` | Int | 0 |
| Terminal Operations Profile | `active_tank_count` | Int | 0 |
| Terminal Operations Profile | `operational_storage_capacity` | Float | — |
| Terminal Meter Reading | `meter_movement` | Float | — |
| Terminal Meter Reading | `net_volume` | Float | — |
| Nozzle | `fuel_station` | Link | — |
| Nozzle | `last_closing_meter` | Float | — |
| Terminal Loading Operation | `measured_volume` | Float | — |
| Terminal Loading Operation | `volume_unit` | Data | — |
| Tank | `last_closing_volume` | Float | — |
| Meter Reading | `fuel_station` | Link | — |
| Meter Reading | `pump` | Link | — |
| Meter Reading | `volume_dispensed` | Float | — |
| ERP Integration Mapping | `validated` | Check | 0 |
| ERP Integration Mapping | `validation_message` | Text | — |
| LPG Plant | `operational_facility` | Link | — |
| VeloraERP Employee | `employee_name` | Data | — |
| Fuel Station | `operational_facility` | Link | — |
| Operational Facility | `sector` | Link | — |
| Station Shift | `status` | Select | Open |
| Station Shift | `opened_by` | Data | — |
| Station Shift | `opened_at` | Datetime | — |
| Station Shift | `closed_by` | Data | — |
| Station Shift | `closed_at` | Datetime | — |

## 4. Link-field static integrity

**160 Link fields across 102 DocTypes**, targeting 51 unique DocTypes. All target options resolve to DocType metadata within EnergyOne; no missing options and no duplicate Link fieldnames were detected by the added static tests.

Static validation does **not** prove runtime fetching/search works. Link search behavior depends on the installed Velora framework, server permissions, endpoint behavior, metadata synchronization, and browser runtime.

### Link targets by frequency

| Target DocType | Link fields |
|---|---:|
| Operational Facility | 59 |
| VeloraERP Employee | 10 |
| Fuel Station | 6 |
| Tank | 6 |
| Region | 5 |
| Operational Integrity Profile | 4 |
| Well Operational Profile | 4 |
| Operational Meter Point | 3 |
| EnergyOne Workbench Profile | 3 |
| Regulatory Body | 3 |
| LPG Operational Plant Profile | 2 |
| Fleet Vehicle Operational Profile | 2 |
| Production Allocation Period | 2 |
| Emergency Response Team | 2 |
| Digital Field Operation Session | 2 |
| LNG Process Train | 2 |
| Telemetry Data Point | 2 |
| Telemetry Device | 2 |
| Pipeline Segment Operational Profile | 2 |
| Marine Terminal Berth | 2 |
| Gas Processing Train | 2 |
| Pump | 2 |
| Oil & Gas Sector | 2 |
| Refinery Process Unit | 2 |
| Operational Plan | 2 |
| Station Shift | 2 |
| Mobile Field Operations Task | 1 |
| EnergyOne Release Verification | 1 |
| Operational KPI Definition | 1 |
| LPG Cylinder Operational Profile | 1 |
| Mobile Field Sync Batch | 1 |
| Operational Intelligence Rule | 1 |
| Marine Vessel Port Call | 1 |
| Operational Anomaly Model | 1 |
| Terminal Loading Bay | 1 |
| Operational Intelligence Execution | 1 |
| Depot | 1 |
| LPG Plant | 1 |
| Nozzle | 1 |
| Fleet Trip Operation | 1 |
| LNG Facility Profile | 1 |
| Maintenance Work Order | 1 |
| Telemetry Alert Rule | 1 |
| Operational Anomaly Event | 1 |
| Operational Automation Rule | 1 |
| Maintenance Request | 1 |
| Compliance Obligation | 1 |
| Regulatory Inspection | 1 |
| Regulatory Filing | 1 |
| Facility Type | 1 |
| Emergency Response Plan | 1 |

## 5. Link-field runtime qualification standard

Each Link control must be qualified in the actual Velora runtime. The following is the minimum acceptance checklist:

- [ ] Link control initializes for each field.
- [ ] Typing a partial name/code starts search.
- [ ] Search results are permission-aware.
- [ ] Result labels and identity values are correct.
- [ ] Selecting a result populates the field and retains identity.
- [ ] Clearing and reselecting works.
- [ ] Filtered Link fields respect filters.
- [ ] Dependent links refresh when their parent changes.
- [ ] Invalid child selections are cleared or rejected when the parent changes.
- [ ] Empty result state is understandable.
- [ ] Slow response, timeout and network error end loading and permit retry.
- [ ] Rapid typing cannot display stale results over newer query results.
- [ ] Large result sets are server-side filtered; no unbounded client fetch.
- [ ] Unauthorized records never appear.
- [ ] Save validates Link identity and current permission.

### Known critical runtime test focus

Operational Facility has the largest concentration of Link fields (59); VeloraERP Employee is next (10). Test these target types first, then the remaining targets in the Link Matrix.

## 6. Complete Link Field Matrix

| DocType | Fieldname | Label | Target | Runtime tested |
|---|---|---|---|---|
| Compliance Evidence Record | `filing` | Filing | Regulatory Filing | Pending live runtime |
| Compliance Evidence Record | `inspection` | Inspection | Regulatory Inspection | Pending live runtime |
| Compliance Evidence Record | `obligation` | Obligation | Compliance Obligation | Pending live runtime |
| Compliance Obligation | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Compliance Obligation | `regulatory_body` | Regulatory Body | Regulatory Body | Pending live runtime |
| Depot | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Depot | `region` | Region | Region | Pending live runtime |
| Digital Field Operation Session | `facility` | Facility | Operational Facility | Pending live runtime |
| Drilling Daily Report | `well` | Well | Well Operational Profile | Pending live runtime |
| Drilling Operation | `well` | Well | Well Operational Profile | Pending live runtime |
| Emergency Response Drill | `facility` | Operational Facility | Operational Facility | Pending live runtime |
| Emergency Response Drill | `response_plan` | Response Plan | Emergency Response Plan | Pending live runtime |
| Emergency Response Plan | `facility` | Operational Facility | Operational Facility | Pending live runtime |
| Emergency Response Plan | `response_team` | Primary Response Team | Emergency Response Team | Pending live runtime |
| Emergency Response Team | `facility` | Operational Facility | Operational Facility | Pending live runtime |
| Emergency Response Team Member | `team` | Response Team | Emergency Response Team | Pending live runtime |
| VeloraERP Employee | `assigned_station` | Assigned Station | Fuel Station | Pending live runtime |
| EnergyOne Release Evidence | `release_verification` | Release Verification | EnergyOne Release Verification | Pending live runtime |
| EnergyOne Workbench Activity | `profile_reference` | Workbench Profile | EnergyOne Workbench Profile | Pending live runtime |
| EnergyOne Workbench Execution | `profile_reference` | Workbench Profile | EnergyOne Workbench Profile | Pending live runtime |
| EnergyOne Workbench Widget Assignment | `profile_reference` | Workbench Profile | EnergyOne Workbench Profile | Pending live runtime |
| Environmental Incident Record | `facility` | Operational Facility | Operational Facility | Pending live runtime |
| Environmental Measurement Record | `facility` | Operational Facility | Operational Facility | Pending live runtime |
| Environmental Waste Record | `facility` | Operational Facility | Operational Facility | Pending live runtime |
| Facility Type | `sector` | Sector | Oil & Gas Sector | Pending live runtime |
| Fleet Trip Event | `trip` | Trip | Fleet Trip Operation | Pending live runtime |
| Fleet Trip Operation | `origin_facility` | Origin Facility | Operational Facility | Pending live runtime |
| Fleet Trip Operation | `vehicle` | Vehicle | Fleet Vehicle Operational Profile | Pending live runtime |
| Fleet Vehicle Inspection | `vehicle` | Vehicle | Fleet Vehicle Operational Profile | Pending live runtime |
| Fleet Vehicle Operational Profile | `operational_facility` | Home Facility | Operational Facility | Pending live runtime |
| Fuel Station | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Fuel Station | `region` | Region | Region | Pending live runtime |
| Gas Processing Daily Report | `gas_processing_train` | Gas Processing Train | Gas Processing Train | Pending live runtime |
| Gas Processing Train | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Gas Quality Measurement | `gas_processing_train` | Gas Processing Train | Gas Processing Train | Pending live runtime |
| Gas Quality Measurement | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| HSE Hazard Register | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| HSE Incident | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Integrity Criticality Assessment | `assessor` | Assessor | VeloraERP Employee | Pending live runtime |
| Integrity Criticality Assessment | `integrity_profile` | Integrity Profile | Operational Integrity Profile | Pending live runtime |
| Integrity Failure Analysis | `integrity_profile` | Integrity Profile | Operational Integrity Profile | Pending live runtime |
| Integrity Failure Analysis | `investigator` | Investigator | VeloraERP Employee | Pending live runtime |
| Integrity Inspection | `inspector` | Inspector | VeloraERP Employee | Pending live runtime |
| Integrity Inspection | `integrity_profile` | Integrity Profile | Operational Integrity Profile | Pending live runtime |
| Integrity Risk Register | `facility` | Operational Facility | Operational Facility | Pending live runtime |
| Integrity Risk Register | `integrity_profile` | Integrity Profile | Operational Integrity Profile | Pending live runtime |
| Integrity Risk Register | `risk_owner` | Risk Owner | VeloraERP Employee | Pending live runtime |
| LNG Daily Operations Report | `lng_process_train` | LNG Process Train | LNG Process Train | Pending live runtime |
| LNG Daily Operations Report | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| LNG Facility Profile | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| LNG Process Train | `lng_facility_profile` | LNG Facility Profile | LNG Facility Profile | Pending live runtime |
| LNG Process Train | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| LNG Quality Measurement | `lng_process_train` | LNG Process Train | LNG Process Train | Pending live runtime |
| LNG Quality Measurement | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| LPG Cylinder Inspection | `cylinder` | Cylinder | LPG Cylinder Operational Profile | Pending live runtime |
| LPG Cylinder Operational Profile | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| LPG Daily Operations Report | `lpg_plant` | LPG Plant | LPG Operational Plant Profile | Pending live runtime |
| LPG Daily Operations Report | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| LPG Filling Operation | `lpg_plant` | LPG Plant | LPG Operational Plant Profile | Pending live runtime |
| LPG Filling Operation | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| LPG Operational Plant Profile | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| LPG Plant | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| LPG Plant | `region` | Region | Region | Pending live runtime |
| Maintenance Request | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Maintenance Work Order | `maintenance_request` | Maintenance Request | Maintenance Request | Pending live runtime |
| Maintenance Work Order | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Marine Terminal Berth | `marine_meter_point` | Operational Meter Point | Operational Meter Point | Pending live runtime |
| Marine Terminal Berth | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Marine Transfer Operation | `marine_terminal_berth` | Marine Terminal Berth | Marine Terminal Berth | Pending live runtime |
| Marine Transfer Operation | `marine_vessel_port_call` | Vessel Port Call | Marine Vessel Port Call | Pending live runtime |
| Marine Transfer Operation | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Marine Vessel Port Call | `marine_terminal_berth` | Marine Terminal Berth | Marine Terminal Berth | Pending live runtime |
| Marine Vessel Port Call | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Meter Reading | `fuel_station` | Fuel Station | Fuel Station | Pending live runtime |
| Meter Reading | `nozzle` | Nozzle | Nozzle | Pending live runtime |
| Meter Reading | `pump` | Pump | Pump | Pending live runtime |
| Meter Reading | `station_shift` | Station Shift | Station Shift | Pending live runtime |
| Mobile Field Capture Record | `task` | Task | Mobile Field Operations Task | Pending live runtime |
| Nozzle | `fuel_station` | Fuel Station | Fuel Station | Pending live runtime |
| Nozzle | `pump` | Pump | Pump | Pending live runtime |
| Nozzle | `tank` | Tank | Tank | Pending live runtime |
| Offline Field Data Package | `session` | Session | Digital Field Operation Session | Pending live runtime |
| Offline Field Sync Conflict | `session` | Session | Digital Field Operation Session | Pending live runtime |
| Offline Field Sync Conflict | `sync_batch` | Sync Batch | Mobile Field Sync Batch | Pending live runtime |
| Operational Anomaly Event | `model` | Model | Operational Anomaly Model | Pending live runtime |
| Operational Anomaly Review | `anomaly_event` | Anomaly Event | Operational Anomaly Event | Pending live runtime |
| Operational Automation Execution | `automation_rule` | Automation Rule | Operational Automation Rule | Pending live runtime |
| Operational Equipment Inspection | `maintenance_work_order` | Maintenance Work Order | Maintenance Work Order | Pending live runtime |
| Operational Equipment Inspection | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Operational Exception Record | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Operational Facility | `facility_type` | Facility Type | Facility Type | Pending live runtime |
| Operational Facility | `parent_facility` | Parent Facility | Operational Facility | Pending live runtime |
| Operational Facility | `region` | Region | Region | Pending live runtime |
| Operational Facility | `sector` | Sector | Oil & Gas Sector | Pending live runtime |
| Operational Integrity Profile | `facility` | Operational Facility | Operational Facility | Pending live runtime |
| Operational Integrity Profile | `profile_owner` | Profile Owner | VeloraERP Employee | Pending live runtime |
| Operational Intelligence Action | `execution` | Execution | Operational Intelligence Execution | Pending live runtime |
| Operational Intelligence Execution | `rule` | Rule | Operational Intelligence Rule | Pending live runtime |
| Operational KPI Result | `facility` | Facility | Operational Facility | Pending live runtime |
| Operational KPI Result | `kpi_definition` | KPI Definition | Operational KPI Definition | Pending live runtime |
| Operational KPI Review | `facility` | Facility | Operational Facility | Pending live runtime |
| Operational Meter Point | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Operational Plan | `facility` | Operational Facility | Operational Facility | Pending live runtime |
| Operational Plan | `planning_owner` | Planning Owner | VeloraERP Employee | Pending live runtime |
| Operational Plan Item | `facility` | Operational Facility | Operational Facility | Pending live runtime |
| Operational Plan Item | `operational_plan` | Operational Plan | Operational Plan | Pending live runtime |
| Operational Schedule Review | `operational_plan` | Operational Plan | Operational Plan | Pending live runtime |
| Operational Schedule Review | `reviewer` | Reviewer | VeloraERP Employee | Pending live runtime |
| Permit to Work | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Pipeline Integrity Inspection | `pipeline_segment` | Pipeline Segment | Pipeline Segment Operational Profile | Pending live runtime |
| Pipeline Operational Log | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Pipeline Operational Log | `pipeline_segment` | Pipeline Segment | Pipeline Segment Operational Profile | Pending live runtime |
| Pipeline Segment Operational Profile | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Production Allocation Period | `facility` | Operational Facility | Operational Facility | Pending live runtime |
| Production Allocation Period | `prepared_by` | Prepared By | VeloraERP Employee | Pending live runtime |
| Production Allocation Period | `reviewed_by` | Reviewed By | VeloraERP Employee | Pending live runtime |
| Production Allocation Reconciliation | `allocation_period` | Allocation Period | Production Allocation Period | Pending live runtime |
| Production Allocation Reconciliation | `reviewer` | Reviewer | VeloraERP Employee | Pending live runtime |
| Production Allocation Record | `allocation_period` | Allocation Period | Production Allocation Period | Pending live runtime |
| Pump | `fuel_station` | Fuel Station | Fuel Station | Pending live runtime |
| Refinery Daily Operations Report | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Refinery Daily Operations Report | `refinery_process_unit` | Refinery Process Unit | Refinery Process Unit | Pending live runtime |
| Refinery Process Unit | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Refinery Product Quality Measurement | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Refinery Product Quality Measurement | `refinery_process_unit` | Refinery Process Unit | Refinery Process Unit | Pending live runtime |
| Region | `parent_region` | Parent Region | Region | Pending live runtime |
| Regulatory Filing | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Regulatory Filing | `regulatory_body` | Regulatory Body | Regulatory Body | Pending live runtime |
| Regulatory Inspection | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Regulatory Inspection | `regulatory_body` | Regulatory Body | Regulatory Body | Pending live runtime |
| Safety Observation | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Station Shift | `fuel_station` | Fuel Station | Fuel Station | Pending live runtime |
| Tank | `depot` | Depot | Depot | Pending live runtime |
| Tank | `fuel_station` | Fuel Station | Fuel Station | Pending live runtime |
| Tank | `lpg_plant` | LPG Plant | LPG Plant | Pending live runtime |
| Tank | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Tank Calibration Record | `tank` | Tank | Tank | Pending live runtime |
| Tank Dip | `station_shift` | Station Shift | Station Shift | Pending live runtime |
| Tank Dip | `tank` | Tank | Tank | Pending live runtime |
| Tank Operational Measurement | `tank` | Tank | Tank | Pending live runtime |
| Tank Transfer Operation | `destination_tank` | Destination Tank | Tank | Pending live runtime |
| Tank Transfer Operation | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Tank Transfer Operation | `source_tank` | Source Tank | Tank | Pending live runtime |
| Telemetry Alert Event | `alert_rule` | Alert Rule | Telemetry Alert Rule | Pending live runtime |
| Telemetry Alert Rule | `data_point` | Data Point | Telemetry Data Point | Pending live runtime |
| Telemetry Data Point | `device` | Device | Telemetry Device | Pending live runtime |
| Telemetry Device | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Telemetry Measurement Record | `data_point` | Data Point | Telemetry Data Point | Pending live runtime |
| Telemetry Measurement Record | `device` | Device | Telemetry Device | Pending live runtime |
| Terminal Loading Bay | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Terminal Loading Operation | `loading_bay` | Loading Bay | Terminal Loading Bay | Pending live runtime |
| Terminal Loading Operation | `meter_point` | Meter Point | Operational Meter Point | Pending live runtime |
| Terminal Loading Operation | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Terminal Meter Reading | `meter_point` | Meter Point | Operational Meter Point | Pending live runtime |
| Terminal Meter Reading | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Terminal Operational Log | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Terminal Operations Profile | `operational_facility` | Operational Facility | Operational Facility | Pending live runtime |
| Well Operational Profile | `operational_facility` | Operational Facility / Well Site | Operational Facility | Pending live runtime |
| Well Production Daily Report | `well` | Well | Well Operational Profile | Pending live runtime |
| Well Test Record | `well` | Well | Well Operational Profile | Pending live runtime |

## 7. Qualification status

- Static metadata audit: **Passed**.
- JavaScript computation helper: **Implemented and unit-tested**.
- Backend calculation review: **Required per derived field/business service**.
- Live Link search/fetch qualification: **Pending actual Velora environment**.
- Production readiness: **Not claimed until runtime qualification is complete**.

## 8. Field derivation catalogue — explained

### Meter Reading

- **Pump**: fetched from the selected Nozzle (`Nozzle.pump`).
- **Fuel Station**: fetched from the selected Station Shift (`Station Shift.fuel_station`). The backend validates that the nozzle/pump and shift belong to the same station.
- **Volume Dispensed**: `closing_meter − opening_meter − test_volume`. The preview returns blank/null when meter values are invalid, the closing meter is lower, or test volume exceeds movement. The backend repeats validation and calculation.
- **Opening Meter**: when a Nozzle is selected, the frontend suggests its last submitted closing meter. The user may review it; the backend still verifies it against the previous submitted reading.
- **Nozzle Last Closing Meter**: updated when a Meter Reading is submitted. When a reading is cancelled, it is restored from the latest remaining submitted reading.

### Tank Dip and Tank

- **Tank Dip Opening Volume**: selecting a Tank suggests `Tank.last_closing_volume` as the opening volume.
- **Tank Last Closing Volume**: updated from the closing volume of the submitted Tank Dip. On cancellation, EnergyOne restores the latest remaining submitted Tank Dip closing volume, or zero if none remains. This lifecycle synchronization was corrected in v0.88.1.
- Tank capacity and shift/facility ownership are validated by the backend. The preview does not authorize a measurement.

### Terminal Meter Reading

- **Meter Movement**: normally `current_reading − previous_reading`.
- If the current value is lower than the previous value and a meter rollover value is configured, the movement is `(rollover_value − previous_reading) + current_reading`.
- **Net Volume**: `meter_movement − adjustment_volume`. A negative result is invalid.
- **Unit**: fetched from the selected Operational Meter Point's measurement unit.
- The frontend fetches the selected meter's rollover value, unit and facility for preview. The server controller independently recomputes and checks that the previous reading matches the latest earlier submitted reading.

### Terminal Loading Operation

- **Measured Volume**: `end_meter_reading − start_meter_reading`. Negative or missing/invalid pairs produce no preview; completed operations require both readings on the server.
- **Volume Unit**: fetched from the selected Operational Meter Point's measurement unit.
- Facility, active loading-bay, active meter-point and completion requirements remain server-validated.

### Terminal Operations Profile

- **Active Tank Count**: count of non-disabled Tanks for the facility whose status is Active (or default Active).
- **Operational Storage Capacity**: sum of capacities of those active Tanks.
- **Loading Bay Count**: count of active Terminal Loading Bays for the facility.

### Depot

- **Total Storage Capacity**: sum of capacity for non-disabled Tanks assigned to the Depot.
- **Operational Facility**: canonical facility relationship maintained through EnergyOne's legacy facility migration and facility mapping; runtime creation/maintenance must be verified during qualification.

### VeloraERP Employee

- **Employee Name**: trimmed First Name, Middle Name and Last Name joined with single spaces; blank name components are omitted. A live frontend preview is now provided; the backend recomputes it.

### Operational Facility

- **Sector**: fetched from the selected Facility Type's sector. The backend validates and sets the authoritative sector.

### Nozzle

- **Fuel Station**: derived from the selected Pump's Fuel Station. The backend validates that the selected Tank belongs to the same station.

### ERP Integration Mapping

- **Validated**: resets to false/0 whenever mapping values are edited. Live ERP target validation is not represented as a frontend calculation.
- **Validation Message**: resets to a pending-live-validation message when mapping edits invalidate prior validation.

### EnergyOne Settings

- **ERP Integration Detected**: boolean result from the server's ERP adapter detection.
- **ERP Integration Status**: status from the detection result.
- **ERP Capabilities Summary**: comma-separated detected capability names, or `None detected`.
- **ERP Last Detection**: timestamp returned by server detection. These are server-only; browser previews must not fabricate them.

### Station Shift

- **Status**: defaults to Open; the backend sets Closed when submitted.
- **Opened By / Opened At**: current session user and UTC timestamp when first opened/validated, when not already populated.
- **Closed By / Closed At**: current session user and UTC timestamp at submission.

### Legacy Facility Link Fields

`Fuel Station.operational_facility`, `Depot.operational_facility` and `LPG Plant.operational_facility` are read-only canonical links maintained by EnergyOne's facility migration. Static metadata confirms these fields are Link controls, but creating/updating legacy facilities and their canonical link must be live-qualified.

## 9. Frontend previews currently wired

The field-calculation asset provides live form previews/default suggestions for:

- Meter Reading: volume dispensed, station shift → fuel station, nozzle → pump and opening meter suggestion.
- Terminal Meter Reading: meter movement, net volume, unit and meter point → operational facility suggestion.
- Terminal Loading Operation: measured volume and meter point → volume unit.
- Tank Dip: tank → opening-volume suggestion from last closing volume.
- Nozzle: pump → fuel station.
- Operational Facility: facility type → sector.
- VeloraERP Employee: name concatenation.

Every preview/default remains subject to backend validation and recalculation.
