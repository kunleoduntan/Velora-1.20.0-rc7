# NexEstate migration foundation — 0.1-preflight
This is a migration preparation package, NOT an installable Velora app. It includes 111 source-derived metadata candidates, a dependency/reference/scheduler inventory, a repeatable inventory builder and six static regression tests. Candidate metadata retains source conventions; native schema compatibility is not verified. The original source archive is unchanged.

Changes: removed MySQL engine metadata and Estate.company from candidate metadata only. Company references under other names require semantic review. No controller, portal, scheduler, permission, accounting adapter or native runtime implementation is claimed. Do not deploy these candidates directly or remove the legacy database field before data migration and dependency review.

Run: NEXESTATE_SOURCE=/path/to/nexestate.zip python -m unittest -v test_inventory
Regenerate: python build_inventory.py /path/to/nexestate.zip output_directory

Next gate: obtain authoritative Velora Framework and ERP source, compare metadata schema and document lifecycle, implement and test native controllers and integration. Existing role permissions, field types, dynamic links, external DocType references and record-level estate scoping require explicit mapping. Financial operations must fail closed until supported posting APIs and reconciliation are qualified. No npm changes.

Wave 03: see WAVE03.md and wave03_tests.txt for commercial rules and limitations.

See WAVE04.md for lease controls and limitations.

## Wave 05
See WAVE05.md and wave05_tests.txt. Run `python -m unittest discover -v` (50 tests).

## Wave 06
See WAVE06.md and wave06_tests.txt for operational rules and limitations.

## Wave 07
See WAVE07.md and wave07_tests.txt for investment, legal, insurance and debt recovery rules and limitations.

## Wave 08
See WAVE08.md and wave08_tests.txt for digital rules and limitations.

## Wave 09
See WAVE09.md and wave09_tests.txt for reporting foundation.
