"""Every print format an app bundles must compile, render with an empty record and carry the company letterhead."""
import importlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from velora import print_branding as pb, printing_jinja

APPS = ["nexestate", "velora_schoolone", "velora_governmentone", "velora_projectone", "velora_erp", "carematrix", "pmsone", "energyone"]


def cases():
    for app in APPS:
        try:
            hooks = importlib.import_module(app + ".hooks")
        except ModuleNotFoundError:
            continue
        root = Path(importlib.import_module(app).__file__).parent
        for spec in getattr(hooks, "print_formats", []):
            yield pytest.param(root / spec["file"], id=f"{app}:{spec['name']}")


@pytest.mark.parametrize("path", list(cases()))
def test_bundled_format_renders_with_letterhead(path):
    t = path.read_text(encoding="utf-8")
    printing_jinja.validate(t)
    b = pb.resolve.__wrapped__() if hasattr(pb.resolve, "__wrapped__") else None
    brand = pb.for_template({**pb.DEFAULTS, "company_name": "Acme Ltd", "primary": "#112233", "accent": "#445566", "soft": "#eeeeff", "dark": "#001122",
                             "font_stack": "Arial", "logo_url": ""})
    meta = SimpleNamespace(table_fields=[])
    out = printing_jinja.render_template(t, {"name": "DOC-1"}, meta, extra={"brand": brand})
    assert "Acme Ltd" in out and "DOC-1" in out and "{{" not in out


def test_every_app_has_a_role_catalogue_and_system_manager_everywhere():
    import json
    for app in APPS + ["velora_admin", "velora_governance"]:
        try:
            pkg = importlib.import_module(app)
        except ModuleNotFoundError:
            continue
        root = Path(pkg.__file__).parent
        assert json.loads((root / "roles_catalogue.json").read_text()), app
        for f in root.rglob("doctype/*/*.json"):
            if f.stem != f.parent.name:
                continue
            d = json.loads(f.read_text())
            if d.get("istable"):
                continue
            assert any(p.get("role") == "System Manager" for p in d.get("permissions", [])), f"{app}: {d.get('name')} lacks System Manager"
