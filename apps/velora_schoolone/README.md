# SchoolOne v0.9.8 — Visualisation closure candidate

77 native DocTypes, 19 reports, eight native hub indicators. See RELEASE-NOTES-v0.9.8.md and the separately supplied Velora Desk patch. Development/staging only; older release notes below are historical.

# SchoolOne v0.9.7 — functional closure candidate

77 native DocTypes, 12 registered reports. See RELEASE-NOTES-v0.9.7.md and TEST-RESULTS.txt for current verified functionality, installation constraints and outstanding work. Earlier notes are historical. Development and synthetic-data staging only.

# SchoolOne v0.9.5

Current release: 77 native DocTypes and 10 reports. See RELEASE-NOTES-v0.9.5.md and TEST-RESULTS.txt for current verified functionality and limitations. All earlier release statements below are historical. Development and staging only.

# SchoolOne 0.9.3 — Financial, Admission and Self-Service Closure
Current cumulative release: 77 native DocTypes, nine native reports. See RELEASE-NOTES-v0.9.3.md and TEST-RESULTS.txt. Earlier notes are historical. Development and staging only; no live school data.

# SchoolOne 0.9.2 — Financial and academic closure candidate
Current release: 77 DocTypes, eight native reports. Read RELEASE-NOTES-v0.9.2.md before use. All earlier notes below are historical. Optional ERP integration requires the authoritative VeloraERP 2.106.33 source and its dependencies; standalone draft billing remains supported. Development preview only.

# SchoolOne 0.9.1 — Closure Stage 1, partial corrective release
Development only; see RELEASE-NOTES-v0.9.1.md and TEST-RESULTS.txt. Earlier notes below are historical.

# SchoolOne 0.9.0 — Functional Closure Candidate 1
Partial closure, development only. See RELEASE-NOTES-v0.9.0.md and TEST-RESULTS.txt for current results. All older release text below is historical.

# SchoolOne 0.8.0 — Self-service, Reporting and Draft Billing Preview
Current cumulative release: 77 registered schemas (60 parents, 17 children), eight native reports. See RELEASE-NOTES-v0.8.0.md and TEST-RESULTS.txt for current status. The historical notes below describe previous previews and are superseded where applicable.

# SchoolOne 0.6.0 — Fees and Student Services Preparation Preview
Nursery, primary and secondary education only. Target Velora 1.20.0rc7. Cumulative source, 46 registered schemas (35 parents, 11 children), including 44 original schema counterparts and two new schemas (Student Enrollment and Nursery Observation). 28 added since 0.2.0. Original migration candidates and archive are retained outside the installed package.

## Installation and qualification
Install using the existing Velora app installation process in a disposable development company. Run `PYTHONPATH=/path/to/velora:/path/to/schoolone python -m pytest -q tests`. Actual fresh SQLite migrations and nine test cases passed against rc7; see TEST-RESULTS.txt. No PostgreSQL, upgrade migration, full UI, or live deployment qualification. Do not use real student records. Access remains administrator-only across the company, not per campus or school.

## Native changes
Enrollment registration with one student per session, class and section ownership, session dates and conservative seat reservation (counts all records for session, not a date-aware transfer engine). Enrollment does not automatically update the Student current-class fields or convert offers. Academic subject catalog, teacher subject assignments, period definition and draft timetable collision detection (teacher, section, room). Attendance entry linked to enrollment and term; duplicate checks; draft-level records only. Configurable grading ranges (lower inclusive, upper exclusive except 100); weighted assessment calculations, component score bounds, draft report card averages sourced from assessment records. Nursery observation record. Question banks and question validation, draft learning quiz assembly, resource and lesson preparation, draft assignment planning and empty submission placeholders. Quiz answers are administrator-only. No actual CBT delivery, grading of practice attempts or official result publishing. No independent accounting or hardcoded approval workflow.

## Outstanding closure
B11: admission conversion, approval, promotion, withdrawal, date-aware transfers, current student state synchronization; B12: full curriculum scope/grade mapping; B13–14: workload reports, scheduling solver, teacher allocation across sessions; B15: absentee alerts and attendance submission/correction; B16–18: assessment plan versioning, formal exams, immutable result snapshots, moderation, publication, attendance summaries and cumulative records; B19–20: secured CBT delivery, attempt timing, learning progress, actual submission and grading, resource security. Nursery observations are implemented but positive end-to-end nursery fixture not tested. No formal workflow configuration yet, no ERP integration, notifications or portal access. No automatic publication. Teacher external employee reference remains unverified. Existing student current-class fields remain editable; enrollment records are not yet the authoritative source for all legacy records. Reports and browser qualification deferred. Prior Class Section field `class` renamed `school_class`; legacy data migration required.

# 0.6.0 — Batches 21–30 (partial operational preparation)
Supersedes 0.4.0. Adds 30 registered schemas (24 parents, 6 child tables), including draft fee bills, optional subscription pricing, fee schedule configuration, scholarship proposals and gross installment plans. Draft bills snapshot validated source charges, prevent repeated student/term bills and reject edits. No scheduled execution, concession application, approved invoice, payment capture or ERP adapter yet. Recurrence is configured per structure/term; historical one-off enforcement across fee structure changes requires closure. No independently posted balances. Library loans and return capture, transport stops and session capacity, hostel date overlap and capacity, basic clinic, discipline, meal and activity records are native. No automatic fines, live vehicle tracking, medication administration, safeguarding workflow, trip execution or meal delivery. Sensitive records remain administrator-only across company; use synthetic data only. Existing academic closure outstanding. Actual tests: 13 passed in SQLite against Velora rc7, including all nine previous tests and four new scenarios. No production qualification, browser, PostgreSQL or upgrade testing. Existing legacy schemas retained in migration_review; changed schema mapping and data migration still required. No hardcoded approvals, no company field, no accounting engine. 
