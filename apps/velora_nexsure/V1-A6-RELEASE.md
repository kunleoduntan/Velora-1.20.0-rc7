# NexSure 1.0.0a6 — Flexible settlement banks

Changed accounting settings resolution and four operational controllers to prefer the explicitly entered bank; bank defaults are optional. Refund validation uses the approved refund bank rather than requiring the receipt bank. Non-bank mappings remain central. Approval/source immutability is unchanged. Bank identifiers remain Data fields to preserve standalone metadata compatibility; a native picker has not been qualified.

Executed SQLite suite: 65 passed in 31.47 seconds (five configurations). Added a mid-term return premium paid through a second bank, including reversal and replacement. Name scan: 86 candidates against 1664 existing names.

Existing credit note print format retained; no additional note transaction controller, shared-account reconciliation, broker/agent, VAT, or participation financial execution in this release. PostgreSQL and browser qualification not executed. Staging only.
