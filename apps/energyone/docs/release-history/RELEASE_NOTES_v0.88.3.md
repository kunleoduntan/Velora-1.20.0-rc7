# EnergyOne v0.88.3 — Business Hubs & Excel-style Report Grids

## Business Hubs
- Added the EnergyOne Business Hubs standard Page.
- Grouped shortcuts into Operations, Terminal & Depot, Retail & Forecourt, Supply & Distribution, Inventory & Product, Finance & Commercial, Safety & Compliance, Analytics & Reports, and Administration & Setup.
- Added search across hub names, group headings, shortcut labels, and shortcut descriptions.
- Added quick hub navigation and responsive shortcut-card layout.
- All shortcut cards use `target="_blank"` and `rel="noopener noreferrer"` to open destinations in a new tab while keeping the hub available.

## Reports
- Added report-grid enhancement assets for no-wrap headings and drag-resizable columns.
- Resizing applies to HTML report tables and supported DataTable column cells.
- Enhancement is progressive and does not replace the underlying report renderer or export behavior.

## Validation boundary
- Source and package tests/syntax validation are performed in this release build.
- Live page registration, permission behavior, destination availability, and resizing against the installed Velora report renderer require deployment/runtime qualification.
