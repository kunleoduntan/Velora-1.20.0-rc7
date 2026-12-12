"""Generate each app's role catalogue from its hub groups and add the matching permission rows to its DocTypes.

For an app titled T with hub group G:  "T G User" (read/write/create/report/export), "T G Manager" (+delete, +submit/cancel when submittable);
plus "T Viewer" (read-only everywhere), "T Administrator" (everything). Existing rows are never changed, so deliberate permissions stay.
Output: <package>/roles_catalogue.json and an `app_roles` line in hooks.py. Run from the repo root with PYTHONPATH containing every app."""
import importlib, json, re, sys
from pathlib import Path

PRESERVE = {"SchoolOne Administrator", "SchoolOne Parent", "SchoolOne Student", "SchoolOne Teacher", "SchoolOne Applicant"}
LINE = "app_roles = __import__('json').loads((__import__('pathlib').Path(__file__).parent / 'roles_catalogue.json').read_text(encoding='utf-8'))\n"


def title_case(s):
    return re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 ]+", " ", s)).strip().title()


for app_dir in sorted(Path("apps").iterdir()):
    pkgs = [p for p in app_dir.iterdir() if (p / "hooks.py").exists()]
    if not pkgs:
        continue
    pkg = pkgs[0]
    hooks = importlib.import_module(f"{pkg.name}.hooks")
    hubs = getattr(hooks, "app_hubs", None) or []
    files = {}
    for f in pkg.rglob("doctype/*/*.json"):
        if f.stem == f.parent.name and "node_modules" not in f.parts:
            d = json.loads(f.read_text())
            if d.get("name") and not d.get("istable"):
                files[d["name"]] = (f, d)
    roles, rows = [], {}                                            # rows: doctype -> list of (role, level)
    for hub in hubs:
        t = hub["title"]
        for g in hub.get("groups", []):
            dts = [x for x in g.get("doctypes", []) if x in files]
            if not dts:
                continue
            base = f"{t} {title_case(g['name'])}"
            for level, desc in (("User", "work with"), ("Manager", "manage and approve")):
                roles.append({"name": f"{base} {level}", "description": f"Can {desc} {g['name'].lower()} in {t}"})
                for dt in dts:
                    rows.setdefault(dt, []).append((f"{base} {level}", level))
        allhub = [x for g in hub.get("groups", []) for x in g.get("doctypes", []) if x in files]
        roles.append({"name": f"{t} Viewer", "description": f"Read-only access to everything in {t}"})
        roles.append({"name": f"{t} Administrator", "description": f"Full access to everything in {t}"})
        for dt in allhub:
            rows.setdefault(dt, []).extend([(f"{t} Viewer", "Viewer"), (f"{t} Administrator", "Administrator")])
    seen, uniq = set(), []
    for r in roles:
        if r["name"] not in seen and r["name"] not in PRESERVE:
            seen.add(r["name"]); uniq.append(r)
    changed = 0
    for dt, items in rows.items():
        f, d = files[dt]
        perms = d.setdefault("permissions", [])
        have = {p.get("role") for p in perms}
        sub = bool(d.get("is_submittable"))
        for role, level in items:
            if role in have or role in PRESERVE:
                continue
            row = {"role": role, "read": True, "report": True, "export": True}
            if level in ("User", "Manager", "Administrator"):
                row.update(write=True, create=True)
            if level in ("Manager", "Administrator"):
                row["delete"] = True
                if sub:
                    row.update(submit=True, cancel=True)
            perms.append(row); have.add(role); changed += 1
        f.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n")
    (pkg / "roles_catalogue.json").write_text(json.dumps(uniq, indent=1, ensure_ascii=False) + "\n")
    hp = pkg / "hooks.py"; s = hp.read_text()
    if "roles_catalogue.json" not in s:
        hp.write_text(s.rstrip("\n") + "\n\n" + LINE)
    print(f"{pkg.name}: {len(uniq)} roles, {changed} permission rows")
