# VeloraERP 2.106.2

**Fix: "No module named 'dateutil'" when installing or loading an app on a clean server.**

Treasury used the `python-dateutil` package to add months to a date. The package was not declared, so a server without it could not load VeloraERP (and so no company, and no app that needs ERP, such as Governance). Treasury now adds months with its own small function (a 31 January loan date plus one month is 28/29 February, as before). VeloraERP needs no extra package.

New guard test (`tests/test_app_imports_declared.py`): fails the build if any app imports an undeclared outside package at module level.

Tested on SQLite only.
