# 1.20.0rc7 - roles, starter data, print branding, bundled formats, reports, chart packs

Version unchanged (1.20.0rc7). Updates ProjectOne, ERP, GovernmentOne, SchoolOne (now in the tree), NexEstate, CareMatrix, PMSOne and EnergyOne.

## Core
- `velora/print_branding.py` and `/api/print-branding`: company letterhead, logo, colours, footer and watermark for print pages, saved formats and PDF. Settings screen with live preview.
- `velora/app_content.py`: apps can ship `app_roles`, `print_formats` and `fixtures`; loaded on install and migrate, idempotent, best effort.

## Roles and access
- Role catalogue for every app (432 roles in a full install): a User and a Manager role for each hub group, plus Viewer and Administrator. Permission rows added to matching DocTypes; existing rows untouched.
- System Manager now has a full permission row on every non-child DocType of every app (206 added). A test fails if one is ever missing.

## Starter masters (seeded on install)
ERP (units, payment terms), NexEstate (property types, utilities, service-charge categories, complaint categories, lead sources, classifications), GovernmentOne (MDA types, procurement methods, funds, funding sources), ProjectOne (project types, cost categories), CareMatrix (appointment types, lab departments, test categories). SchoolOne seeds per school when a School is created (levels and grades by school type, fee categories, assessment types, discipline categories).

## Print formats and reports
- 55 branded print formats across eight apps. 43 new summary reports with date filters and hub entries.

## Chart of accounts packs
- Seven packs (NexEstate, SchoolOne, GovernmentOne, CareMatrix, PMSOne, EnergyOne, ProjectOne), applied from settings only.

## Not done / limits
- Print formats are generated from DocType metadata and have not been compared against real printed documents; adjust to taste in the print format designer.
- Chart packs do not create statement mappings of their own: they rely on the standard group mappings.
- Starter reports and formats could only be run on empty data here.
- NexEstate remains an alpha with its release gate; no test on the production server was possible.
