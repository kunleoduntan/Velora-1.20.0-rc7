"""Static integrity checks for EnergyOne Link-field metadata."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCTYPE_ROOT = ROOT / "energyone" / "doctype"


def load_doctypes():
    documents = {}
    for path in DOCTYPE_ROOT.glob("*/*.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        documents[payload.get("name")] = payload
    return documents


def test_all_energyone_link_fields_have_targets():
    docs = load_doctypes()
    link_fields = [
        (doctype, field)
        for doctype, payload in docs.items()
        for field in payload.get("fields", [])
        if field.get("fieldtype") == "Link"
    ]
    assert link_fields, "Expected Link fields to be present"
    assert all(field.get("options") for _, field in link_fields)


def test_all_energyone_link_targets_resolve_to_doctype_metadata():
    docs = load_doctypes()
    unresolved = []
    for doctype, payload in docs.items():
        for field in payload.get("fields", []):
            if field.get("fieldtype") == "Link" and field.get("options") not in docs and field.get("options") not in {"Employee"}:
                unresolved.append((doctype, field.get("fieldname"), field.get("options")))
    assert unresolved == [], f"Unresolved EnergyOne Link targets: {unresolved}"


def test_link_field_metadata_is_unique_per_doctype_fieldname():
    duplicates = []
    for payload in load_doctypes().values():
        seen = set()
        for field in payload.get("fields", []):
            if field.get("fieldtype") == "Link":
                name = field.get("fieldname")
                if name in seen:
                    duplicates.append((payload.get("name"), name))
                seen.add(name)
    assert duplicates == [], f"Duplicate Link fieldnames: {duplicates}"
