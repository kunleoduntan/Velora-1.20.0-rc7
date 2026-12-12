"""Declarative installed-app hubs. Permissions are applied again at discovery time."""
import re
from .exceptions import MetaError

ICONS = {"grid", "activity", "bank", "box", "chart", "folder", "clock", "sheet", "cart", "bag", "person", "home"}

def validate_hubs(app, raw):
    if not isinstance(raw, (list, tuple)) or len(raw) > 100:
        raise MetaError(f"{app}: app_hubs must be a list of at most 100 hubs")
    result, ids = [], set()
    def string(value, limit=160):
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise MetaError(f"{app}: invalid hub text")
        return value.strip()
    def names(values):
        if not isinstance(values, list) or len(values) > 2000:
            raise MetaError(f"{app}: invalid hub resource list")
        return list(dict.fromkeys(string(v) for v in values))
    for hub in raw:
        if not isinstance(hub, dict): raise MetaError(f"{app}: hub must be an object")
        key = string(hub.get("id"), 64)
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", key) or key in ids:
            raise MetaError(f"{app}: invalid or duplicate hub id {key!r}")
        ids.add(key)
        icon = hub.get("icon", "grid"); color = hub.get("color", "#5c6b80")
        if not isinstance(icon, str) or icon not in ICONS or not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise MetaError(f"{app}: invalid hub icon or color")
        new_tab = hub.get("new_tab", True)
        if not isinstance(new_tab, bool): raise MetaError(f"{app}: new_tab must be boolean")
        exclusive = hub.get("exclusive", True)
        if not isinstance(exclusive, bool): raise MetaError(f"{app}: exclusive must be boolean")
        groups = hub.get("groups", []); sections = []; seen = set(); assigned = {"doctypes": set(), "reports": set()}
        if not isinstance(groups, list) or len(groups) > 100: raise MetaError(f"{app}: invalid groups")
        for g in groups:
            if not isinstance(g, dict): raise MetaError(f"{app}: invalid group")
            title = string(g.get("name"))
            if title in seen: raise MetaError(f"{app}: duplicate group {title}")
            seen.add(title); section = {"name": title}
            for kind in assigned:
                section[kind] = names(g.get(kind, []))
                if assigned[kind].intersection(section[kind]): raise MetaError(f"{app}: duplicate resource in hub {key}")
                assigned[kind].update(section[kind])
            sections.append(section)
        overview = hub.get("overview", [])
        if not isinstance(overview, list) or len(overview) > 16:
            raise MetaError(f"{app}: invalid overview widgets")
        widgets, widget_ids = [], set()
        for w in overview:
            if not isinstance(w, dict): raise MetaError(f"{app}: invalid overview widget")
            wid = string(w.get("id"), 64)
            kind = w.get("kind")
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", wid) or wid in widget_ids or kind not in ("count", "status", "report", "metric"):
                raise MetaError(f"{app}: invalid overview widget id or kind")
            widget_ids.add(wid)
            target = string(w.get("target"))
            if target not in assigned["reports" if kind == "report" else "doctypes"]:
                raise MetaError(f"{app}: overview target must belong to its hub")
            widget = {"id": wid, "kind": kind, "target": target, "label": string(w.get("label"))}
            if kind == "metric":
                op = w.get("operation")
                if op not in ("sum", "count"):
                    raise MetaError(f"{app}: invalid metric operation")
                def fieldname(value):
                    value = string(value, 64)
                    if not re.fullmatch(r"[a-z][a-z0-9_]*", value):
                        raise MetaError(f"{app}: invalid metric field")
                    return value
                widget.update(operation=op, unit=string(w.get("unit"), 40),
                              description=string(w.get("description"), 500))
                submitted = w.get("submitted_only", False)
                if not isinstance(submitted, bool):
                    raise MetaError(f"{app}: invalid metric submitted_only")
                widget["submitted_only"] = submitted
                if op == "sum": widget["field"] = fieldname(w.get("field"))
                if w.get("date_field") is not None:
                    widget["date_field"] = fieldname(w["date_field"])
                filters = w.get("filters", [])
                if not isinstance(filters, list) or len(filters) > 8:
                    raise MetaError(f"{app}: invalid metric filters")
                clean = []
                for flt in filters:
                    if not isinstance(flt, list) or len(flt) != 3 or flt[1] not in ("=", "in"):
                        raise MetaError(f"{app}: invalid metric filter")
                    f, operator, val = flt
                    f = fieldname(f)
                    if f == "docstatus": raise MetaError(f"{app}: use submitted_only for docstatus")
                    if operator == "in":
                        if not isinstance(val, list) or not 1 <= len(val) <= 20:
                            raise MetaError(f"{app}: invalid metric filter values")
                        val = [string(x) for x in val]
                    else: val = string(val)
                    clean.append([f, operator, val])
                widget["filters"] = clean
                if not (widget.get("date_field") or clean or submitted):
                    raise MetaError(f"{app}: metric must define a date or fixed filter")
            widgets.append(widget)
        result.append({"id": f"ext-{app}-{key}", "app": app, "title": string(hub.get("title")), "blurb": string(hub.get("blurb"), 500), "icon": icon, "color": color, "new_tab": new_tab, "exclusive": exclusive, "groups": sections, "overview": widgets})
    return result

def visible_app_hubs(registry, can_read, can_run):
    """Only same-app, installed, permitted resources are exposed. No custom URL execution."""
    docs = {d.name: d for d in registry.all() if not d.istable and not d.hide_from_menu and can_read(d)}
    reports = {r.name: r for r in registry.reports() if can_run(r)}
    out = []
    for manifest in registry.app_extensions():
        app = manifest["name"]
        if app not in registry.apps: continue
        for hub in manifest.get("app_hubs", []):
            groups = []
            for group in hub["groups"]:
                ds = [n for n in group["doctypes"] if n in docs and docs[n].app == app]
                rs = [n for n in group["reports"] if n in reports and reports[n].app == app]
                if ds or rs: groups.append({"name": group["name"], "doctypes": ds, "reports": rs})
            allowed_docs = {n for g in groups for n in g["doctypes"]}
            allowed_reports = {n for g in groups for n in g["reports"]}
            widgets = []
            for w in hub.get("overview", []):
                if w["kind"] == "report":
                    if w["target"] in allowed_reports: widgets.append(w)
                elif w["target"] in allowed_docs:
                    doc = docs[w["target"]]
                    if getattr(doc, "issingle", False): continue
                    if w["kind"] == "status":
                        field = doc.get_field("status")
                        if not field or field.fieldtype != "Select": continue
                    if w["kind"] == "metric":
                        if not metric_fields_valid(doc, w): continue
                        widgets.append({**w, "exclude_cancelled": doc.is_submittable and not w["submitted_only"]})
                    else: widgets.append({**w, "exclude_cancelled": bool(getattr(doc, "is_submittable", False))})
            if groups: out.append({**hub, "groups": groups, "overview": widgets})
    return out


def metric_fields_valid(doc, w):
    """Reject stale/unsupported fields before exposing a declarative metric."""
    if w.get("submitted_only") and not doc.is_submittable: return False
    if w.get("date_field"):
        f = doc.get_field(w["date_field"])
        if not f or f.fieldtype not in ("Date", "Datetime"): return False
    if w["operation"] == "sum":
        f = doc.get_field(w["field"])
        if not f or f.fieldtype not in ("Int", "Float", "Currency"): return False
    for name, op, val in w.get("filters", []):
        f = doc.get_field(name)
        if not f or f.fieldtype not in ("Select", "Data", "Link"): return False
    return True
