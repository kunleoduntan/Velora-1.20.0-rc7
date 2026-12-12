# Velora 1.20.0rc7 — v9 uplift merged onto your latest repo state

Base: your repo commit 0508a6a (VeloraERP 2.106.36, with Merge Records, System Health, To-Do and the online Update Centre), plus the Audited-SchoolOne-Patched zip.
Added on top: the v9 work (roles with System Manager access, starter masters on install, branded print formats, summary reports, hub sections, chart packs applied from settings, print designer and branding settings, `velora app` commands, platform-admin access).

- VeloraERP is now 2.106.37 (2.106.36 plus the v9 additions). Nothing in 2.106.34 to 2.106.36 was overwritten.
- Your online Update Centre is kept as it is. The earlier app-source Update Centre variant was dropped to avoid two update paths. `velora app install/update/reinstall/source/check` still works.
- ERP standard-chart tools stay as in 2.106.36 (the extra "Overwrite" realign mode from earlier work is not included).
- velora_nexsure is 1.0.0a9. NexEstate and GovernmentOne are merged onto your a8 / a11.
- Guard added: Merge Records endpoints now reject a non-text DocType instead of returning a server error.
- Desk bundle rebuilt from the merged sources.
