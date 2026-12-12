# v1.19.35 closure corrections (unqualified source)
- Unapplied Settlement now resolves and locks the financial period before locking source rows, consistent with its cancellation path. Missing settlement date explicitly rejected. PostgreSQL concurrency not verified. No change to currency support or GL posting.
- Release gate discovers system Chromium when CHROMIUM_PATH is not explicitly set. Discovery is not browser qualification.
- Preflight: zero errors/warnings. Gate safeguard tests: 9 passed. Explainable GL tests: initial invocation failed due to missing app import path; rerun with release gate app paths: 4 passed.
- Gate failed at prerequisites: psycopg missing, offline npm cache incomplete, disposable PostgreSQL QA database not configured. No qualified frontend or deployment bundle.
- Remaining: financial instrument modification, investment impairment, historical ECL, cross-currency allocation/interbank FX, full statutory reconciliation, delegated financial control and exception ownership, controlled reopening, complete integrated production qualification. No claim of implementation for these items.
