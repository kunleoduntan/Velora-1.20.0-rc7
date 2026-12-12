"""Migration Package Centre: one download that gets a new company's data ready to load.

For any app (or any chosen DocTypes) it builds a ZIP with

  * one Excel (or CSV) file per DocType, with the exact headings the importer understands, an Instructions sheet and FIVE sample lines;
  * LOAD-ORDER.csv   the order to load them in (what a document links to is loaded first, so "Check file" passes);
  * manifest.json    the same facts for tools;
  * 00-START-HERE.html   a short teaching page for the person doing the migration.

Which DocTypes are "masters" (setup data that is not a transaction) is worked out from the DocType definitions; an app can
refine it with a `migration_centre` dict in its hooks.py:

    migration_centre = {
        "masters": ["Account", "Customer"],                    # always offered as masters (optional)
        "exclude": ["Some Internal Log"],                      # never offered (optional)
        "setup_order": ["Company", "Account", "Cost Centre"],  # load these first, in this order (optional)
        "samples": {"Account": [{"Account Name": "Cash", "Is Group": 0}]},   # real-looking rows, by heading OR fieldname (optional)
    }

The sample lines are fictional. They are there so that a person sees what a correct line looks like; they must be deleted before
real data is loaded (the Instructions sheet and the START-HERE page say so).
"""
from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from datetime import date, timedelta

from . import dataimport as di
from .exceptions import PermissionDenied, ValidationError
from .meta.registry import registry
from .permissions import get_session

SAMPLES_DEFAULT = 5
SAMPLES_MAX = 20
MAX_DOCTYPES = 800
_SYSTEM_NAME = re.compile(r"\b(Log|Queue|Session|Audit|Error|Delivery|Job|Token|Cache|Version|Run|Snapshot|Result|Outbox|Counter|Settings|Exception|Punch|Sync)\b", re.I)
_DATE_FIELDS = {"posting_date", "transaction_date", "invoice_date", "voucher_date", "entry_date", "document_date"}
_SAMPLE_NAMES = ["Adewale Okonkwo Ltd", "Bright Future Stores", "Cedar Point Services", "Delta Ridge Supplies", "Emerald Coast Trading", "Fountain Head Co", "Greenfield Partners",
                 "Harbour View Agencies", "Ivory Gate Limited", "Jubilee Works", "Kingsway Enterprises", "Lagoon Foods", "Meridian Logistics", "Nile Basin Traders",
                 "Orchid Medical", "Pioneer Hardware", "Quarry Hill Ltd", "Riverside Clinic", "Summit Agro", "Trident Supplies"]
_PEOPLE = ["Amina Bello", "Chinedu Eze", "Folake Adeyemi", "Ibrahim Musa", "Ngozi Okafor", "Tunde Bakare", "Zainab Lawal", "Emeka Obi", "Sade Ogunleye", "Yusuf Danjuma",
           "Kemi Adebayo", "Obinna Nwosu", "Halima Sani", "Segun Ajayi", "Ifeoma Chukwu", "Bola Tinubu Jr", "Ruth Ekanem", "Paul Ade", "Grace Etim", "Musa Garba"]


# ------------------------------------------------------------------------------ what exists -------------------------------------------------------------------
def _declared(app: str) -> dict:
    """The app's `migration_centre` hook, or {}."""
    try:
        from .apps import _hooks
        mod = _hooks(app)
    except Exception:
        return {}
    d = getattr(mod, "migration_centre", None) if mod else None
    return d if isinstance(d, dict) else {}


def _all_declarations() -> dict:
    out = {"masters": set(), "exclude": set(), "full": set(), "setup_order": [], "samples": {}}
    for app in registry.apps:
        d = _declared(app)
        out["masters"] |= set(d.get("masters") or [])
        out["exclude"] |= set(d.get("exclude") or [])
        out["full"] |= set(d.get("full") or [])          # curated sets delivered whole (for example the standard chart of accounts)
        out["setup_order"] += [x for x in (d.get("setup_order") or []) if x not in out["setup_order"]]
        for k, v in (d.get("samples") or {}).items():
            if isinstance(v, list):
                out["samples"].setdefault(k, v)
    return out


def classify(meta, decl: dict | None = None) -> str:
    """'master' | 'transaction' | 'child' | 'system'."""
    decl = decl or _all_declarations()
    if meta.name in decl["exclude"]:
        return "system"
    if meta.istable:
        return "child"
    if meta.name in decl["masters"]:
        return "master"
    if meta.hide_from_menu or _SYSTEM_NAME.search(meta.name):
        return "system"
    if meta.is_submittable:
        return "transaction"
    if any(f.fieldname in _DATE_FIELDS and f.required for f in meta.fields):
        return "transaction"
    return "master"


def _titleise(app: str) -> str:
    return app.replace("_", " ").title().replace("Velora ", "Velora ")


def catalogue() -> dict:
    """Everything the Centre page shows: apps -> modules -> DocTypes with their kind, size and links."""
    decl = _all_declarations()
    apps: dict[str, dict[str, list]] = {}
    for meta in registry.all():
        kind = classify(meta, decl)
        if kind in ("child", "system"):
            continue
        cols = di.column_specs(meta)
        links = sorted({c["link"] for c in cols if c["link"] and c["link"] != meta.name})
        apps.setdefault(meta.app or "framework", {}).setdefault(meta.module or "General", []).append(
            {"name": meta.name, "kind": kind, "columns": len(cols), "required": sum(1 for c in cols if c["required"]), "links": links,
             "curated": meta.name in decl["samples"], "can_create": _can_create(meta)})
    out = []
    for app in sorted(apps):
        modules = [{"module": m, "doctypes": sorted(rows, key=lambda r: (r["kind"] != "master", r["name"]))} for m, rows in sorted(apps[app].items())]
        masters = sum(1 for m in modules for r in m["doctypes"] if r["kind"] == "master")
        out.append({"app": app, "title": _titleise(app), "modules": modules, "masters": masters, "total": sum(len(m["doctypes"]) for m in modules)})
    return {"apps": out, "samples_default": SAMPLES_DEFAULT, "samples_max": SAMPLES_MAX}


def _can_create(meta) -> bool:
    try:
        from .permissions import check_permission
        check_permission(meta, "create")
        return True
    except Exception:
        return False


# ------------------------------------------------------------------------------ order ---------------------------------------------------------------------------
def load_order(names: list[str]) -> list[str]:
    """What a DocType links to comes first. Declared `setup_order` wins, then dependencies, then name; a cycle is broken by name."""
    decl = _all_declarations()
    chosen = list(dict.fromkeys(names))
    deps: dict[str, set] = {}
    for n in chosen:
        meta = registry.get(n)
        deps[n] = {c["link"] for c in di.column_specs(meta) if c["link"] in chosen and c["link"] != n}
    pri = {n: i for i, n in enumerate(decl["setup_order"])}
    done: list[str] = []
    left = set(chosen)
    while left:
        ready = sorted((n for n in left if deps[n] <= set(done)), key=lambda n: (pri.get(n, 10_000), n))
        if not ready:                                  # a cycle: take the least-dependent one, deterministically
            ready = [sorted(left, key=lambda n: (len(deps[n] - set(done)), pri.get(n, 10_000), n))[0]]
        pick = ready[0]
        done.append(pick)
        left.discard(pick)
    return done


# ------------------------------------------------------------------------------ samples -------------------------------------------------------------------------
def _key_field(meta) -> str | None:
    """The field whose value becomes the document's ID in a sample line (what other DocTypes' links point at)."""
    if meta.autoname and meta.autoname.startswith("field:"):
        return meta.autoname.split(":", 1)[1]
    if meta.title_field:
        return meta.title_field
    f = next((f for f in meta.fields if f.fieldtype == "Data" and f.required and f.has_column), None) or next((f for f in meta.fields if f.fieldtype == "Data" and f.has_column), None)
    return f.fieldname if f else None


def _text(label: str, i: int, meta_name: str) -> str:
    low = label.lower()
    if "email" in low:
        return f"contact{i}@example.com"
    if any(w in low for w in ("phone", "mobile", "tel")):
        return f"+234 80{i} 000 00{i:02d}"
    if "website" in low or "url" in low:
        return f"https://example{i}.com"
    if any(w in low for w in ("tax id", "tin", "vat")):
        return f"TIN-{100000 + i}"
    if any(w in low for w in ("address", "street")):
        return f"{10 + i} Sample Street, Lagos"
    if "city" in low:
        return ["Lagos", "Abuja", "Port Harcourt", "Ibadan", "Kano", "Enugu"][(i - 1) % 6]
    if "country" in low:
        return "Nigeria"
    if any(w in low for w in ("first name", "full name", "employee name", "contact", "person")):
        return _PEOPLE[(i - 1) % len(_PEOPLE)]
    if any(w in low for w in ("customer", "supplier", "vendor", "company", "organisation", "organization", "institution", "bank name")) or low.endswith(" name") and any(
            w in meta_name.lower() for w in ("customer", "supplier", "vendor", "client")):
        return _SAMPLE_NAMES[(i - 1) % len(_SAMPLE_NAMES)]
    if any(w in low for w in ("code", "number", " no", "id")) and "ID" != label:
        stem = re.sub(r"[^A-Z0-9]", "", "".join(w[0] for w in meta_name.split() if w).upper()) or "X"
        return f"{stem}-{i:03d}"
    return f"{label or meta_name} {i}"


def sample_value(c: dict, i: int, meta_name: str, ctx: dict):
    """One cell for sample line i (1-based) of the column spec `c`."""
    t = c["type"]
    if c["kind"] == "id":
        return ""                                                    # new documents: the ID is left blank
    if t == "Select":
        opts = c["options"] or []
        return opts[(i - 1) % len(opts)] if opts else ""
    if t == "Link":
        if not c["required"]:
            return ""                      # an optional link is left for the person: a wrong guess (an Account of the wrong kind, a circular Employee) would stop the line
        return link_value(c["link"], i, ctx)
    if t == "Check":
        low = c["header"].lower()
        return 0 if any(w in low for w in ("disabled", "inactive", "blocked", "frozen", "closed", "cancel")) else (1 if c["required"] else 0)
    if t == "Int":
        return i * 10
    if t in ("Float", "Currency", "Percent"):
        low = c["header"].lower()
        if t == "Percent" or "%" in low or any(w in low for w in ("percent", "rate", "discount", "weight", "margin", "ratio")):
            return min(5.0 * i, 100.0)                            # a share: always inside 0-100
        return round(1000.0 * i, 2)
    if t == "Date":
        return (date.today() + timedelta(days=i)).isoformat()
    if t == "Datetime":
        return (date.today() + timedelta(days=i)).isoformat() + " 09:00:00"
    if t == "Time":
        return "09:00:00"
    if t in ("JSON", "Attach", "Attach Image", "Password"):
        return ""
    return _text(c["header"].split(".")[-1], i, meta_name)


def predict_id(meta, i: int, ctx: dict):
    """The ID sample line i of `meta` will get when loaded into a company with no documents of that kind yet; None if it cannot be known (hash names)."""
    from .meta.spec import SERIES_RE
    from .naming import resolve_prefix
    ac = meta.autoname or ""
    if ac.startswith("field:"):
        kf = ac.split(":", 1)[1]
        fld = meta.get_field(kf)
        curated = (ctx.get("decl") or {}).get("samples", {}).get(meta.name) or []
        if curated and isinstance(curated[(i - 1) % len(curated)], dict):          # a curated line decides its own ID
            row = curated[(i - 1) % len(curated)]
            for key in ((fld.label if fld else ""), kf, kf.replace("_", " ").title()):
                if key and key in row:
                    return row[key]
        spec = {"kind": "field", "type": fld.fieldtype if fld else "Data", "header": (fld.label or kf.replace("_", " ").title()) if fld else kf,
                "options": list(fld.choices) if fld and fld.fieldtype == "Select" else None, "link": fld.options if fld and fld.fieldtype == "Link" else None, "required": True}
        return _fit(sample_value(spec, i, meta.name, ctx), fld)
    if ac == "prompt":
        return f"{meta.name} {i}"
    m = SERIES_RE.match(ac)
    if m:
        return f"{resolve_prefix(m.group('prefix'), date.today())}{i:0{len(m.group('hashes'))}d}"
    return None


def _fit(v, fld):
    """Cut a generated text so it respects the field's length."""
    n = getattr(fld, "length", None) if fld is not None else None
    return v[:n] if n and isinstance(v, str) and len(v) > n else v


def link_value(target: str, i: int, ctx: dict):
    """A value that will exist when the file is loaded: the sample of the linked DocType in the same package, else an existing record."""
    if not target or not registry.exists(target):
        return ""
    if target in ctx["package"] and target != ctx.get("current"):
        v = predict_id(registry.get(target), ((i - 1) % ctx["samples"]) + 1, {**ctx, "current": target})
        if v is not None:
            return v
        return ""                                                     # a hash-named document: its ID only exists once it is loaded
    existing = ctx["existing"].get(target)
    if existing is None:
        try:
            from .document.document import get_list
            existing = [r["name"] for r in get_list(target, fields=["name"], limit=ctx["samples"])]
        except Exception:
            existing = []
        ctx["existing"][target] = existing
    return existing[(i - 1) % len(existing)] if existing else ""


def sample_rows(meta, n: int, ctx: dict, decl: dict | None = None, whole: bool = False) -> tuple[list[dict], list[list]]:
    """(column specs, rows) with n sample lines. A curated `samples` hook row wins; every other cell is generated.
    With whole=True and a curated set that the app declares in `full`, every curated line is returned (a standard chart of accounts is useless cut to five lines)."""
    decl = decl or _all_declarations()
    cols = di.column_specs(meta)
    curated = decl["samples"].get(meta.name) or []
    if whole and meta.name in decl.get("full", ()) and curated:
        n = len(curated)
    ctx = {**ctx, "current": meta.name}
    rows = []
    for i in range(1, n + 1):
        given = curated[i - 1] if i <= len(curated) and isinstance(curated[i - 1], dict) else None
        if given is None and curated and i > len(curated):
            given = curated[(i - 1) % len(curated)]
            given = {**given}
        line = []
        for c in cols:
            if c["kind"] == "id":
                line.append(predict_id(meta, i, ctx) if meta.autoname == "prompt" else "")
                continue
            v = None
            if given:
                for key in (c["header"], c["field"], c["header"].lower(), str(c["field"]).replace("_", " ").title()):
                    if key in given:
                        v = given[key]
                        break
            line.append(_fit(sample_value(c, i, meta.name, ctx), _field_of(meta, c)) if v is None else v)
        # the key column must differ line by line, otherwise "unique" masters would collide
        rows.append(line)
    return cols, rows


def _field_of(meta, c):
    if c["kind"] == "child":
        t = meta.get_field(c["table"])
        cm = registry.get(t.options) if t is not None and registry.exists(t.options) else None
        return cm.get_field(c["field"]) if cm is not None else None
    return meta.get_field(c["field"]) if c["kind"] == "field" else None


# ------------------------------------------------------------------------------ the package -----------------------------------------------------------------------
def _slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_")


def resolve(apps: list[str] | None, doctypes: list[str] | None, masters_only: bool = True) -> list[str]:
    decl = _all_declarations()
    out: list[str] = []
    for n in doctypes or []:
        if not registry.exists(n):
            raise ValidationError(f"There is no DocType named {n!r}")
        out.append(n)
    for meta in registry.all():
        if apps and (meta.app or "framework") in apps:
            kind = classify(meta, decl)
            if kind == "master" or (not masters_only and kind == "transaction"):
                out.append(meta.name)
    out = list(dict.fromkeys(out))
    if not out:
        raise ValidationError("Choose at least one app or DocType")
    if len(out) > MAX_DOCTYPES:
        raise ValidationError(f"A package holds at most {MAX_DOCTYPES} DocTypes; choose fewer")
    return out


def build_package(apps: list[str] | None = None, doctypes: list[str] | None = None, samples: int = SAMPLES_DEFAULT, fmt: str = "xlsx", masters_only: bool = True, standard_sets: bool = True) -> tuple[bytes, str, dict]:
    """(zip bytes, file name, manifest). A DocType the signed-in person may not create is listed under `skipped`, never silently dropped."""
    s = get_session()
    if s.user != "Administrator" and "System Manager" not in s.roles:
        raise PermissionDenied("Only a System Manager can download migration packages")
    if fmt not in ("xlsx", "csv"):
        raise ValidationError("format must be xlsx or csv")
    try:
        samples = int(samples)
    except (TypeError, ValueError):
        raise ValidationError("samples must be a whole number") from None
    if not 0 <= samples <= SAMPLES_MAX:
        raise ValidationError(f"samples must be between 0 and {SAMPLES_MAX}")
    names = resolve(apps, doctypes, masters_only)
    order = load_order(names)
    decl = _all_declarations()
    ctx = {"package": set(order), "samples": max(samples, 1), "existing": {}, "decl": decl}
    manifest = {"format": "velora-migration-starter", "version": 1, "samples_per_file": samples, "file_format": fmt, "apps": sorted(set(apps or [])), "files": [], "skipped": []}
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as z:
        step = 0
        for name in order:
            meta = registry.get(name)
            try:
                cols, rows = sample_rows(meta, samples, ctx, decl, whole=standard_sets)
                heads = [c["header"] for c in cols]
                if len(cols) <= 1:
                    manifest["skipped"].append({"doctype": name, "reason": "has no columns a person can fill in (the application writes it)"})
                    continue
                dup = sorted({h for h in heads if heads.count(h) > 1})
                if dup:
                    manifest["skipped"].append({"doctype": name, "reason": f"two columns share the heading {dup[0]!r}; import this DocType from its own Import screen"})
                    continue
                std = bool(standard_sets and name in decl.get("full", ()) and decl["samples"].get(name))
                note = (["STANDARD SET: the lines under the headings are the complete standard starter set (IFRS chart of accounts and statement layout). Keep what you need, rename or add accounts, but keep the group structure."]
                        if std else ["SAMPLE LINES: the lines under the headings are FICTIONAL examples. Delete them, then add your real data."]) + [
                        f"Load order: this is file {step + 1} of {len(order)}; load the files in the order given in LOAD-ORDER.csv."]
                data, _fname, _ct = di.template(name, fmt, rows=rows, notes=note)
            except PermissionDenied as e:
                manifest["skipped"].append({"doctype": name, "reason": str(e) or "no permission to create this DocType"})
                continue
            except Exception as e:                      # one odd DocType must not spoil the whole package
                manifest["skipped"].append({"doctype": name, "reason": f"could not be prepared: {e}"})
                continue
            step += 1
            fname = f"data/{step:03d}_{_slug(name)}.{fmt}"
            z.writestr(fname, data)
            manifest["files"].append({"step": step, "doctype": name, "app": meta.app, "module": meta.module, "file": fname, "kind": classify(meta, decl),
                                      "depends_on": sorted({c["link"] for c in cols if c["link"] in order and c["link"] != name}),
                                      "required_columns": [c["header"] for c in cols if c["required"]], "columns": len(cols), "sample_lines": len(rows),
                                      "standard_set": std})
        order_csv = io.StringIO()
        w = csv.writer(order_csv)
        w.writerow(["Step", "DocType", "App", "File", "Load these first (already in earlier steps)", "Required columns"])
        for f in manifest["files"]:
            w.writerow([f["step"], f["doctype"], f["app"], f["file"], "; ".join(f["depends_on"]), "; ".join(f["required_columns"])])
        z.writestr("LOAD-ORDER.csv", order_csv.getvalue().encode("utf-8-sig"))
        z.writestr("manifest.json", json.dumps(manifest, indent=2))
        z.writestr("00-START-HERE.html", start_here(manifest))
    label = _slug("-".join(apps)) if apps else "custom"
    return zbuf.getvalue(), f"velora-migration-starter-{label}-{date.today().isoformat()}.zip", manifest


def start_here(manifest: dict) -> str:
    from html import escape as e
    rows = "".join(f"<tr><td>{f['step']}</td><td>{e(f['doctype'])}</td><td>{e(f['app'] or '')}</td><td>{e(', '.join(f['depends_on']) or '-')}</td><td><code>{e(f['file'])}</code></td></tr>" for f in manifest["files"])
    skipped = "".join(f"<li>{e(s['doctype'])}: {e(s['reason'])}</li>" for s in manifest["skipped"])
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>Velora migration package: start here</title>
<style>body{{font:16px/1.6 system-ui,sans-serif;max-width:900px;margin:30px auto;padding:0 16px;color:#1f2933}}table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #d9e2ec;padding:6px 9px;text-align:left}}th{{background:#eaf2fb}}code{{background:#eef2f6;padding:1px 5px;border-radius:4px}}.box{{background:#fff4ea;border-left:5px solid #c05621;padding:10px 16px;border-radius:6px}}</style>
<h1>Velora migration package: start here</h1>
<p>This package holds {len(manifest['files'])} import files, each with its headings, an Instructions sheet and {manifest['samples_per_file']} fictional sample lines.</p>
<div class="box"><b>The sample lines are not real.</b> Delete them in every file before you load real data.</div>
<h2>How to use it</h2>
<ol><li>Open <code>LOAD-ORDER.csv</code>. Work from step 1 downwards. A DocType is loaded after the ones it links to, so its links already exist.</li>
<li>Open the file for the step. Replace the sample lines with your data. Orange headings are required; you may delete columns you do not need.</li>
<li>In Velora open the DocType, press <b>Import</b>, choose the file and press <b>Check file</b>. Nothing is saved by a check. Fix what it reports.</li>
<li>Press <b>Import</b>. Then go to the next step.</li></ol>
<p>From the command line: <code>velora import-data "DocType" file.xlsx --dry-run</code>, then without <code>--dry-run</code>.</p>
<h2>Files</h2><table><tr><th>Step</th><th>DocType</th><th>App</th><th>Needs</th><th>File</th></tr>{rows}</table>
{('<h2>Not included</h2><ul>' + skipped + '</ul>') if skipped else ''}
</html>"""
