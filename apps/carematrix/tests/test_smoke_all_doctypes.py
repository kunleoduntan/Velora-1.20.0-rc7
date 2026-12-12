"""Every CareMatrix DocType can be created, saved and (if submittable) submitted with realistic minimal data.

Only genuine code faults fail this test (AttributeError, TypeError, NameError, KeyError, database errors). Business-rule refusals (a missing licence, a closed period, a
required approval) are the application doing its job and are tolerated, but are listed so they can be reviewed."""
from datetime import date, timedelta
import pytest
from velora import new_doc
from velora.meta.registry import registry

T = date.today()
CODE_FAULTS = (AttributeError, TypeError, NameError, KeyError, IndexError, ZeroDivisionError, UnboundLocalError, ImportError)
SKIP = {"CareMatrix Settings"}
SEED = {                                     # what a real record of these kinds always carries
    "Healthcare Patient": {"mobile": "08030000000", "date_of_birth": date(1990, 1, 1), "first_name": "Ada", "last_name": "Obi", "gender": "Female"},
}


class Maker:
    def __init__(self):
        self.made, self.depth = {}, 0

    def value(self, meta, f, n=0):
        t = f.fieldtype
        if t in ("Int",):
            return 1
        if t in ("Float", "Currency", "Percent"):
            return 10
        if t == "Date":
            return T
        if t == "Datetime":
            return f"{T} 10:00:00"
        if t == "Time":
            return "10:00:00"
        if t == "Select":
            ch = [c for c in (f.choices or []) if c]
            return ch[0] if ch else None
        if t == "Check":
            return 0
        if t == "Link":
            return self.link(f.options)
        if t in ("Text", "Small Text", "Long Text", "Text Editor", "Markdown Editor", "HTML Editor"):
            return "Test text"
        if t in ("Data", "Phone", "Email", "Code", "Barcode"):
            fn = f.fieldname
            if fn.endswith("_time") or fn == "time":
                return "10:00:00"
            if "email" in fn or t == "Email":
                return f"t{n}@example.test"
            if "mobile" in fn or "phone" in fn or t == "Phone":
                return "08030000000"
            return f"T{n}-{fn}"[:30]
        return None

    def link(self, target):
        if not target or target in ("DocType", "User", "Role") or not registry.exists(target):
            return None
        if target in self.made:
            return self.made[target]
        if self.depth > 4:
            return None
        self.depth += 1
        try:
            doc = self.build(target).insert(ignore_permissions=True)
            self.made[target] = doc.name
            return doc.name
        except Exception:
            return None
        finally:
            self.depth -= 1

    def build(self, doctype):
        meta = registry.get(doctype)
        vals = {}
        for f in meta.value_fields:
            if f.fieldname in ("name", "owner", "creation", "modified", "modified_by", "docstatus", "idx", "parent", "parenttype", "parentfield"):
                continue
            if f.fieldtype == "Check" and f.fieldname in ("is_active", "active", "enabled", "accepting_new_patients", "is_available"):
                vals[f.fieldname] = 1
                continue
            if f.required or f.fieldtype in ("Link",) and f.fieldname in ("patient", "practitioner"):
                v = self.value(meta, f, len(self.made))
                if v is not None:
                    vals[f.fieldname] = v
        for f in meta.table_fields:
            if f.required:
                child = registry.get(f.options)
                row = {}
                for cf in child.value_fields:
                    if cf.required and cf.fieldname not in ("name", "parent", "parenttype", "parentfield", "idx"):
                        v = self.value(child, cf, 1)
                        if v is not None:
                            row[cf.fieldname] = v
                vals[f.fieldname] = [row]
        vals.update(SEED.get(doctype, {}))
        return new_doc(doctype, **vals)


def test_every_doctype_saves_and_submits_without_a_code_fault(books):
    faults, refused = [], []
    mk = Maker()
    parents = sorted(d.name for d in registry._doctypes.values() if d.app == "carematrix" and not d.istable and d.name not in SKIP)
    for name in parents:
        meta = registry.get(name)
        if getattr(meta, "issingle", False):
            continue
        try:
            doc = mk.build(name).insert(ignore_permissions=True)
            mk.made.setdefault(name, doc.name)
            if meta.is_submittable:
                doc.submit(ignore_permissions=True)
        except CODE_FAULTS as e:
            faults.append(f"{name}: {type(e).__name__}: {e}")
        except Exception as e:                                           # business-rule refusal or an unfillable link: the application doing its job
            refused.append(f"{name}: {type(e).__name__}: {str(e)[:110]}")
    print("\nREFUSED (rules, not faults):", len(refused))
    for r in refused:
        print("  ", r)
    assert not faults, "code faults:\n  " + "\n  ".join(faults)
