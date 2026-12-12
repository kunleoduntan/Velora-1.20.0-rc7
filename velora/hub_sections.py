"""Turn long hub groups into clear, named sections.

An app lists, per hub, the sections it wants as keyword rules. Items (DocTypes and
reports) are matched by name, case-insensitively, in the order the rules are written;
the first rule that matches wins, so a specific section can be listed before a broad one.
Whatever matches nothing stays together in a section of its own, so no resource is ever
dropped or shown twice. The result is an ordinary ``app_hubs`` list that
``validate_hubs`` accepts.

Rule file shape (``hub_sections.json`` next to ``hooks.py``)::

    {"<hub id>": {"split": {"<group name>": [["Section", ["keyword", ...]], ...]},
                  "rest": "More records", "order": ["Section", ...]}}

``split`` replaces the named long group by the sections built from it, in place.
"""
from .exceptions import MetaError

KINDS = ("doctypes", "reports")


def _clean(rules, where):
    if not isinstance(rules, list) or not rules:
        raise MetaError(f"{where}: section rules must be a non-empty list")
    out = []
    for rule in rules:
        if (not isinstance(rule, (list, tuple)) or len(rule) != 2 or not isinstance(rule[0], str) or not rule[0].strip()
                or not isinstance(rule[1], (list, tuple)) or not rule[1] or not all(isinstance(k, str) and k for k in rule[1])):
            raise MetaError(f"{where}: each rule is [section name, [keywords]]")
        out.append((rule[0].strip(), [k.lower() for k in rule[1]]))
    return out


def classify(items, rules, rest):
    """Return ordered ``[(section, [items])]`` covering every item exactly once."""
    buckets = {name: [] for name, _ in rules}
    left = []
    for item in items:
        low = item.lower()
        for name, words in rules:
            if any(w in low for w in words):
                buckets[name].append(item); break
        else:
            left.append(item)
    result = [(n, v) for n, v in buckets.items() if v]
    if left:
        result.append((rest, left))
    return result


def sectionise(app, hubs, spec):
    """Apply ``spec`` to ``hubs`` and return new hubs; unknown hub or group names raise."""
    if not isinstance(spec, dict):
        raise MetaError(f"{app}: hub sections must be an object")
    by_id = {h.get("id"): h for h in hubs}
    for hub_id in spec:
        if hub_id not in by_id:
            raise MetaError(f"{app}: hub sections name an unknown hub {hub_id!r}")
    out = []
    for hub in hubs:
        rule = spec.get(hub.get("id"))
        if not rule:
            out.append(hub); continue
        rest = rule.get("rest") or "More records"
        split = rule.get("split", {})
        groups, existing = [], {g["name"] for g in hub.get("groups", [])}
        for name in split:
            if name not in existing:
                raise MetaError(f"{app}: hub {hub.get('id')} has no group {name!r} to split")
        taken = {g["name"] for g in hub.get("groups", []) if g["name"] not in split}
        for group in hub.get("groups", []):
            if group["name"] not in split:
                groups.append(group); continue
            rules = _clean(split[group["name"]], f"{app}/{hub.get('id')}/{group['name']}")
            items = [(k, i) for k in KINDS for i in group.get(k, [])]
            names = [i for _, i in items]
            kind_of = {i: k for k, i in items}
            for section, members in classify(names, rules, rest if len(split) == 1 else f"{group['name']} · more"):
                final = section
                while final in taken:
                    final = f"{section} ({group['name']})"
                taken.add(final)
                new = {"name": final}
                for kind in KINDS:
                    mine = [m for m in members if kind_of[m] == kind]
                    if mine: new[kind] = mine
                groups.append(new)
        groups = [g for g in groups if g.get("doctypes") or g.get("reports")]
        order = rule.get("order")
        if order:
            rank = {n: i for i, n in enumerate(order)}
            groups.sort(key=lambda g: rank.get(g["name"], len(rank)))
        out.append({**hub, "groups": groups})
    return out


def build_hub(hub_id, title, blurb, doctypes, reports, sections, *, icon="grid", color="#5c6b80", rest="More records", report_section="Reports"):
    """Build a whole hub from flat lists, using the same keyword sections."""
    rules = _clean(sections, f"{hub_id}")
    groups = []
    for name, members in classify(list(doctypes), rules, rest):
        groups.append({"name": name, "doctypes": members})
    if reports:
        groups.append({"name": report_section, "reports": list(reports)})
    return {"id": hub_id, "title": title, "blurb": blurb, "icon": icon, "color": color, "groups": groups}
