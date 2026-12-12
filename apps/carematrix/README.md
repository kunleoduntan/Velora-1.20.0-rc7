# CareMatrix v2.5.0 — standalone and ERP-integrated source candidate

Native Velora healthcare application. Requires Velora 1.19.40 and its native velora_notify application; VeloraERP 2.106.29 is optional and is the supported integrated test baseline. Standalone financial events are operational patient billing and settlement records, not statutory double-entry accounts. Existing books must not switch backends without a reconciled migration.

The integrated source uses the ERP Sales Invoice external-source validator and native Unapplied Settlement. Patient-deposit allocation does not generate additional receipts or refunds. Legacy refunds without receipt allocation lineage require reconciliation; automatic allocations are conservatively blocked for customers with active refund history. See RELEASE-NOTES-v2.5.0.md for qualification limits. JavaScript continues to be loaded from each DocType folder.

See docs/INSTALL.md for staging installation. Do not deploy for production clinical or financial use until the required security, accounting, PostgreSQL and browser gates pass. Historical manuals describe earlier versions; the current release notes take precedence.
