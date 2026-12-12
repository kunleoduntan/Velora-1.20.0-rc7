"""The CareMatrix hub's data: sections, shortcuts and live counters, limited to what the signed-in person may open.

hub_config.SECTIONS says where each document type lives. This module only filters it by Velora permissions and counts the KPIs; it grants nothing."""
from __future__ import annotations

import re

from . import host
from .hub_config import SECTIONS

CAP = 1000  # a counter stops counting here and shows "1000+": a hub must stay fast on a busy hospital's biggest tables
_TOKEN = re.compile(r"^__today(?:([+-])(\d+))?__$")


def resolve(value):
    """__today__, __today+3__, __today-7__ become dates; lists are resolved item by item."""
    if isinstance(value, list):
        return [resolve(v) for v in value]
    m = _TOKEN.match(value) if isinstance(value, str) else None
    if not m:
        return value
    days = int(m.group(2) or 0) * (-1 if m.group(1) == "-" else 1)
    return host.add_days(host.nowdate(), days)


def _count(kpi):
    filters = [[f, op, resolve(v)] for f, op, v in kpi["filters"]]
    n = len(host.get_list(kpi["doctype"], filters=filters, fields=["name"], limit_page_length=CAP))
    return n


@host.whitelist()
def get_hub(with_counts=1):
    """Sections with the shortcuts the caller may open and, unless with_counts is 0, their KPI counts. The 'Needs attention' strip is the alert KPIs above zero."""
    from .inventory_navigation import mode, allowed_document, inventory_links
    backend = mode()
    out, attention = [], []
    for s in SECTIONS:
        shortcuts = []
        for x in s["shortcuts"]:
            if allowed_document(x["doctype"], backend) and host.has_permission(x["doctype"], "read"):
                shortcuts.append({**x, "can_create": bool(x.get("new")) and host.has_permission(x["doctype"], "create")})
        if not shortcuts:
            continue
        kpis = []
        for k in s["kpis"] if int(with_counts or 0) else []:
            if not allowed_document(k["doctype"], backend) or not host.has_permission(k["doctype"], "read"):
                continue
            n = _count(k)
            row = {"label": k["label"], "doctype": k["doctype"], "tone": k["tone"], "count": n, "capped": n >= CAP, "filters": [[f, op, resolve(v)] for f, op, v in k["filters"]]}
            kpis.append(row)
            if k.get("alert") and n:
                attention.append({**row, "section": s["title"]})
        out.append({"key": s["key"], "title": s["title"], "description": s["description"], "icon": s["icon"], "color": s["color"], "shortcuts": shortcuts, "kpis": kpis})
    from carematrix import work_queue

    return {"inventory": inventory_links(), "sections": out, "attention": attention, "my_work": work_queue.my_work_count() if int(with_counts or 0) else None}
