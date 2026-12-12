# Velora 1.19.36 / VeloraERP 2.106.26

Corrective source release from the 1.19.35 integrated installation archive.
- Shared metadata child grid: Excel append and confirmed draft-row replacement (Restore Excel), unknown headings rejected before modifying rows; existing export/template retained. Only editable data columns are restored; generated voucher IDs and other computed values are excluded. Parent validation and approvals remain mandatory. For bank batches with split allocations restore each table separately, then save/review the draft.
- List New opens in another browser tab with company context; existing main and child Link-field plus controls already use the shared new-tab router. Add Row remains inline because child rows belong to the parent.
- Naming series skips occupied generated names after restoration; rules read from active company instead of shared process cache. Duplicate unique field diagnostics improved where database identifies the field. Existing duplicate import reference/hash protections retained.
- Leave centre responsive field alignment, wrapping, new policy link and calendar history display improved.

SQLite: 24 framework document/grid tests passed, 1 skipped; 8 canonical batch tests passed including Excel draft roundtrip and BTP restored-name collision/duplicate reference. Changed TSX syntax transpilation passed. Full React build blocked by missing npm cache (yallist); inherited compiled Desk is unchanged. Run npm ci and npm run build in frontend on a network-enabled build host and publish via the existing release procedure. Browser UAT and PostgreSQL qualification not performed. Source packages, not certified production binaries. No deferred advanced accounting expansion.
