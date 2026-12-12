"""Give System Manager a full permission row on every non-child DocType of every app. Existing rows are never altered. Run with --check to only report."""
import json, sys
from pathlib import Path

ROOTS = [Path(p) for p in sys.argv[1:] if not p.startswith("--")] or [Path("apps")]
check = "--check" in sys.argv
added = missing = 0
for root in ROOTS:
    for f in root.rglob("doctype/*/*.json"):
        if f.stem != f.parent.name or "node_modules" in f.parts:
            continue
        try:
            d = json.loads(f.read_text())
        except Exception:
            continue
        if d.get("istable") or d.get("doctype") not in (None, "DocType"):
            continue
        perms = d.setdefault("permissions", [])
        if not perms:                                          # a DocType deliberately left without permissions is written by the system only: read-only for System Manager
            perms.append({"role": "System Manager", "read": True, "report": True, "export": True}); missing += 1
            if not check: f.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n"); added += 1
            continue
        if any(p.get("role") == "System Manager" for p in perms):
            continue
        missing += 1
        if check:
            continue
        row = {"role": "System Manager", "read": True, "write": True, "create": True, "delete": True, "report": True, "export": True}
        if d.get("is_submittable"):
            row.update(submit=True, cancel=True)
        perms.append(row)
        f.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n"); added += 1
print(f"{'missing' if check else 'added'}: {missing if check else added}")
sys.exit(1 if check and missing else 0)
