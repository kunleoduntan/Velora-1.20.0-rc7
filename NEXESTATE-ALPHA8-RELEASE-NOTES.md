# NexEstate 0.1.0a8 — dependency compatibility correction

Baseline: NexEstate 0.1.0a7 / VeloraERP 2.106.34 / Velora 1.20.0rc7 Complete-v5 corrective release.

- Removed NexEstate exact framework version and optional ERP minimum release number from pyproject.toml; removed required_velora hook restriction. Framework remains mandatory and ERP optional.
- Added minimum callable-interface validation at native before_install and before_migrate hooks. This is a presence check, not a guarantee of future semantic compatibility. Existing ERP source contract and receipt-ownership checks remain unchanged and fail closed for unsupported estate cash operations.
- No ERP, core framework, other app, CSS, database schema, accounting or npm changes in this release. The earlier New button correction and receipt ownership guard are preserved. ERP's own inherited framework bounds and ProjectOne dependency are unchanged; this does not remove version constraints ecosystem-wide.
- Six new tests passed (including simulated version changes, not actual later frameworks); receipt ownership suite: three passed, two mode-specific skips across separate standalone/ERP selections. Wheel built locally; metadata inspected. No full regression, actual future-version, PostgreSQL or production qualification performed. Earlier logs and manifests refer to their original release, not a new verification.
