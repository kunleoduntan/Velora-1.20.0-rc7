# Velora 1.19.6 / VeloraERP 2.106.3 — Enterprise UX and corrective source release

## Changes
- Theme-aware native hub styling, compact coloured shortcut tiles, KPI accents and responsive filter layouts. All hub destination shortcuts use new browser tabs with company-context preservation.
- Three declarative ERP hubs: Accounting Documents (48 menu-visible direct/conditional posting candidates), Stores (19 documents) and Procurement (10 documents). Native non-exclusive hub declarations permit cross-listing without removing the existing Finance/HR shortcuts. Classification is not a complete posting-path audit.
- Native report MultiLink filter, optional Account Ledger account selection, multi-account selection, legacy range and party filters; permission filtering remains enforced. Existing 5,000 transaction-row limit retained. Customer Ledger dimension display formatted as readable text.
- Finance request policy lookup and creation use active database context without a removed company field.
- Stock Reconciliation line preview reads authoritative posted stock quantity, rate and value through a permission-checked endpoint. FIFO shortages are not estimated in the browser. Child and parent DocType scripts are loaded by the native form runtime; invoice lines and stock reconciliation use responsive JavaScript previews, with server validation authoritative.
- PostgreSQL provisioning authentication diagnostics and optional PDF dependency guidance. Actual server credentials and dependencies are not changed.

## Validation and deployment gate
- 67 focused Python tests passed (framework, ERP and EnergyOne). Actual temporary SQLite migration and 17 EnergyOne hubs/115 widgets qualified; 3 ERP hubs resolved in the registry. Three updated EnergyOne reports executed and exported to XLSX on the newly migrated database. PDF smoke test passed in this environment. ERP JavaScript syntax and nine modified TypeScript/TSX modules syntax passed.
- Browser bundle NOT rebuilt. Offline npm ci failed because yallist@3.1.1 is unavailable in cache. Existing compiled assets are retained from the baseline and do not represent the new React source. Build with `sh scripts/build-desk.sh` in the framework source using a build environment with dependencies, then rebuild the framework wheel. Install matching ERP version with framework 1.19.6 or compatible newer release. Back up and rehearse in staging before production.
- Full TypeScript typecheck, browser UAT, PostgreSQL production migration, populated production report accuracy and all-DocType JavaScript conversion not certified. No live server access. A full ERP-wide field/calculation audit remains required.
- PDF: use the installed Velora environment and the matching local distribution extra, or install reportlab>=4.0, qrcode[pil]>=7.4, pillow>=10.0 into that environment; restart services. Do not replace the private framework with an unrelated public distribution.
