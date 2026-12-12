# Velora 1.19.5 — Declarative operational metrics

- Adds date-scoped counts, fixed-filter counts, sums and unit labels to native app hub overviews, preserving previous count/status/report widgets.
- Validates field names, numeric/date types, filter shape, target ownership and DocType permission. Existing aggregate/count APIs enforce field and row access.
- Adds UTC period inputs, cancellation exclusion and empty-sum handling; existing navigation and company context retained.
- Focused hub tests: 14 passed. TypeScript syntax transpilation: passed. Full frontend typecheck, production build, browser E2E and PostgreSQL not performed. Bundled Desk assets are from the baseline and MUST be rebuilt before deployment.
