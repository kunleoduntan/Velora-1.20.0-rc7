# Alpha 3 — DocType naming correction
All 15 DocTypes and both reports renamed with insurance-specific business terminology. Application identifier and module branding retained. Naming series unchanged. No shared app changes.

This is a clean-install development source, not an in-place upgrade for Alpha 1/2 databases. Existing records, child rows, metadata, workflow and permission references need a reviewed migration before installing into a populated database. Do not delete old tables.

Collision scan checks normalized names against the supplied rc7 integrated source. The separate broker application and any newer/custom site metadata were not available for this check. Existing Insurance Policy and Insurance Claim names are occupied; use distinct domain names after reviewing ownership.
