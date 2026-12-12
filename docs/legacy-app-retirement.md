# Legacy app retirement

VeloraERP is the only supported accounting app in the deployable source tree. No active app declares a dependency on Velora Accounts or Velora Demo. Their frozen source is retained only in `tests/fixtures/legacy_apps` because framework tests exercise their controllers, metadata, reporting, and PostgreSQL behavior. Do not install these fixtures into an operating company or register them in the workspace. Test paths are added by pytest and the release gate only.

Before deploying, check the installed application list for **each** company on the existing version. If neither legacy app is installed, proceed normally. If either is installed, stop and back up the company database, workspace, and previous app source. The older app's data requires a separately validated migration or archival decision; do not simply uninstall it and install ERP over the same tables. The framework uninstall command retains tables by design, and overlapping names may represent incompatible schemas. Do not drop or rename tables automatically. Existing historical reports may need the old runtime. A separate new ERP company database with approved opening balances is an alternative.

No live app or company database was changed by the source retirement. Source rollback: the prior v1.19.25 archive contains the previous deployable layout.
