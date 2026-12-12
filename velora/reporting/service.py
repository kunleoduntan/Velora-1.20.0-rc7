"""Export reports: permission check, themed Excel, audit-log entry."""
from __future__ import annotations

import re
import secrets
from dataclasses import replace
from datetime import datetime, timezone

from sqlalchemy import insert

from .. import db
from ..db.system import export_log
from ..document.document import now
from ..exceptions import PermissionDenied, ValidationError
from ..meta.registry import registry
from ..permissions import get_session
from ..theme import current_excel_palette
from .excel import report_to_xlsx
from .runner import can_export, check_report_access, prepare_adhoc, run_adhoc, run_definition


def _finish(result, rdef, filters, columns=None) -> tuple[bytes, str]:
    if not can_export(rdef):
        raise PermissionDenied(f"{get_session().user} has no 'export' permission for {rdef.ref_doctype or rdef.name!r}")
    if columns is not None:
        result = project_columns(result, columns)
    data = report_to_xlsx(result, current_excel_palette(), user=get_session().user)
    with db.transaction() as conn:
        conn.execute(insert(export_log).values(
            name=secrets.token_hex(8), ref_doctype=rdef.ref_doctype or rdef.name, owner=get_session().user, creation=now(),
            scope="report", row_count=sum(1 for r in result.rows if r.type == "data"),
            detail={"report": rdef.name, "filters": {k: str(v) for k, v in (filters or {}).items()}, "columns": columns}))
    slug = re.sub(r"[^A-Za-z0-9]+", "_", result.title).strip("_") or "report"
    return data, f"{slug}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M')}.xlsx"


def project_columns(result, columns):
    """Select only authorized result columns; retain hierarchy label column and row indices for formulas."""
    if not isinstance(columns, list) or not columns or not all(isinstance(c, str) for c in columns):
        raise ValidationError("columns must be a non-empty list of report fieldnames")
    known = {c.fieldname: c for c in result.columns}
    if len(columns) != len(set(columns)) or any(c not in known for c in columns):
        raise ValidationError("Unknown or duplicate report column")
    if not result.columns or columns[0] != result.columns[0].fieldname:
        raise ValidationError("The first report column must be retained in first position")
    return replace(result, columns=[known[c] for c in columns])


def export_report(name: str, filters: dict | None, columns=None) -> tuple[bytes, str]:
    rdef = registry.report(name)
    check_report_access(rdef)
    return _finish(run_definition(rdef, filters), rdef, filters, columns)


def export_adhoc(spec: dict, columns=None) -> tuple[bytes, str]:
    result = run_adhoc(spec)
    return _finish(result, prepare_adhoc(spec), {"spec": str(spec)[:300]}, columns)
