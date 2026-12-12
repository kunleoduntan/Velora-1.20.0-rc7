"""The print designer: write a print format (HTML + Jinja + CSS), give it a letterhead, and see it on a real or sample document before saving.

What a person can do here, all server-checked:

* design a format in HTML with Jinja (``{{ doc.field }}``, ``{% for row in doc.items %}``, filters, the Frappe-style ``frappe.utils`` / ``get_formatted``
  helpers, and ``brand`` for the company letterhead settings) plus its own CSS and page setup (size, orientation, margins);
* keep several named **letterheads** (header, footer, CSS) and choose one per format, or none;
* **preview** the result against a chosen record or generated sample data, with template errors reported with their line number instead of an error page.

Formats are stored by :mod:`velora.printing` (``vl_print_format``); this module adds the extra pieces to a format's ``settings`` (``css``, ``letterhead``, ``page``)
and the letterhead list (the ``print.letterheads`` setting), and composes them around the rendered body the same way for a preview and for a real print.
"""

import html as _html
import re
import secrets
from datetime import date

from .exceptions import DoesNotExistError, PermissionDenied, ValidationError
from .permissions import get_session

LETTERHEADS_KEY = "print.letterheads"
PAGE_SIZES = {"A4": "A4", "A5": "A5", "A3": "A3", "Letter": "letter", "Legal": "legal"}
ORIENTATIONS = ("portrait", "landscape")
MAX_PART = 60000


def _admin() -> None:
    s = get_session()
    if s.user != "Administrator" and "System Manager" not in s.roles and "Platform Administrator" not in s.roles:
        raise PermissionDenied("Only a System Manager can design print formats and letterheads")


def _css(value: str) -> str:
    """CSS goes into a <style> element: it must not be able to close it."""
    return re.sub(r"</", r"<\\/", str(value or "")[:MAX_PART])


# ------------------------------------------------------------------------------------------------------ letterheads ---
def _clean_letterhead(raw: dict) -> dict:
    if not isinstance(raw, dict):
        raise ValidationError("A letterhead must be an object")
    name = str(raw.get("name") or "").strip()
    if not name or len(name) > 80:
        raise ValidationError("Give every letterhead a name of up to 80 characters")
    out = {"id": str(raw.get("id") or secrets.token_hex(6)), "name": name, "default": bool(raw.get("default"))}
    for key in ("header_html", "footer_html", "css"):
        value = str(raw.get(key) or "")
        if len(value) > MAX_PART:
            raise ValidationError(f"The letterhead's {key.replace('_', ' ')} is too large")
        out[key] = value
    from . import printing_jinja
    for key in ("header_html", "footer_html"):
        printing_jinja.validate(out[key])
    return out


def letterheads() -> list[dict]:
    from .settings import get_setting
    items = get_setting(LETTERHEADS_KEY, default=[])
    return [i for i in items if isinstance(i, dict) and i.get("id")] if isinstance(items, list) else []


def save_letterheads(items: list) -> list[dict]:
    _admin()
    if not isinstance(items, list) or len(items) > 40:
        raise ValidationError("Keep at most 40 letterheads")
    clean, ids = [], set()
    for raw in items:
        item = _clean_letterhead(raw)
        if item["id"] in ids:
            raise ValidationError("Two letterheads share an id")
        ids.add(item["id"])
        clean.append(item)
    if sum(1 for i in clean if i["default"]) > 1:
        first = next(i for i in clean if i["default"])
        for i in clean:
            i["default"] = i is first
    from .settings import set_setting
    set_setting(LETTERHEADS_KEY, clean)
    return clean


def _letterhead_for(settings: dict) -> dict | None:
    if (settings or {}).get("_inline_letterhead"):                       # a preview of a letterhead that has not been saved yet
        return settings["_inline_letterhead"]
    choice = (settings or {}).get("letterhead")
    if choice == "none":
        return None
    items = letterheads()
    if choice and choice != "default":
        hit = next((i for i in items if i["id"] == choice), None)
        if hit:
            return hit
    return next((i for i in items if i.get("default")), None)


# -------------------------------------------------------------------------------------------------------- composing ---
def page_css(settings: dict) -> str:
    page = (settings or {}).get("page") or {}
    size = PAGE_SIZES.get(str(page.get("size") or "A4"), "A4")
    orient = page.get("orientation") if page.get("orientation") in ORIENTATIONS else "portrait"
    try:
        margin = max(0, min(40, float(page.get("margin_mm", 12))))
    except (TypeError, ValueError):
        margin = 12
    return f"@page{{size:{size} {orient};margin:{margin:g}mm}}"


def compose(body: str, settings: dict, values: dict, meta, brand: dict, party_title: str = "") -> str:
    """The rendered body wrapped with the format's CSS, page setup and letterhead. Used for a preview and for a real print, so they cannot differ."""
    from . import printing_jinja
    settings = settings or {}
    head = foot = ""
    css = ""
    lh = _letterhead_for(settings)
    if lh:
        head = printing_jinja.render_template(lh.get("header_html") or "", values, meta, extra={"brand": brand}, party_title=party_title) if lh.get("header_html") else ""
        foot = printing_jinja.render_template(lh.get("footer_html") or "", values, meta, extra={"brand": brand}, party_title=party_title) if lh.get("footer_html") else ""
        css += _css(lh.get("css"))
    css += _css(settings.get("css"))
    parts = [f"<style>{page_css(settings)}{css}</style>"]
    if settings.get("letterhead") == "none":
        parts.append("<div data-brand-header data-brand-footer hidden></div>")   # no letterhead at all: stop the automatic one too
    elif lh and (head or foot):
        parts.append("<div data-brand-header data-brand-footer hidden></div>")   # a chosen letterhead replaces the automatic one
    if head:
        parts.append(f"<header class='vl-letterhead'>{head}</header>")
    parts.append(body)
    if foot:
        parts.append(f"<footer class='vl-letterfoot'>{foot}</footer>")
    return "".join(parts)


# ----------------------------------------------------------------------------------------------------------- preview ---
def _sample_value(f, label: str, index: int = 0):
    t = f.fieldtype
    if t in ("Currency", "Float", "Percent"):
        return round(12345.67 + index * 1111.11, 2)
    if t in ("Int", "Long Int"):
        return 3 + index
    if t == "Check":
        return 1
    if t == "Date":
        return date.today().isoformat()
    if t == "Datetime":
        return date.today().isoformat() + " 09:30:00"
    if t == "Select":
        opts = [o for o in str(f.options or "").split("\n") if o.strip()]
        return opts[0] if opts else label
    if t in ("Text", "Small Text", "Long Text", "Text Editor", "Markdown Editor"):
        return f"Sample {label} text. A second sentence so you can see how long text wraps."
    return f"Sample {label}" if not index else f"Sample {label} {index + 1}"


def sample_values(doctype: str) -> dict:
    """Plausible values for every field so a format can be designed before any record exists."""
    from .meta.registry import registry
    meta = registry.get(doctype)
    values = {"name": "SAMPLE-0001", "docstatus": 1, "owner": "user@example.com", "creation": date.today().isoformat()}
    for f in meta.value_fields:
        values[f.fieldname] = _sample_value(f, f.label or f.fieldname)
    for tf in meta.table_fields:
        child = registry.get(tf.options)
        rows = []
        for i in range(3):
            row = {"idx": i + 1, "name": f"ROW-{i + 1}"}
            for cf in child.value_fields:
                row[cf.fieldname] = _sample_value(cf, cf.label or cf.fieldname, i)
            rows.append(row)
        values[tf.fieldname] = rows
    return values


def preview(payload: dict) -> dict:
    """Render a format that has not been saved yet. A template error is returned (with its line) rather than raised, so the editor can show it beside the code."""
    _admin()
    doctype = str(payload.get("doctype") or "").strip()
    if not doctype:
        raise ValidationError("Choose the document type to preview against")
    template = str(payload.get("template") or "")
    if len(template) > 200000:
        raise ValidationError("The template is too large")
    settings = payload.get("settings") if isinstance(payload.get("settings"), dict) else {}
    if payload.get("css") is not None:
        settings = {**settings, "css": str(payload.get("css") or "")}
    if isinstance(payload.get("letterhead_inline"), dict):
        settings = {**settings, "_inline_letterhead": _clean_letterhead({"name": "Preview", **payload["letterhead_inline"]})}
    from . import printing_jinja, print_branding as pb
    from .meta.registry import registry
    meta = registry.get(doctype)
    name = str(payload.get("name") or "").strip()
    values, party_title, source = None, "", "sample"
    if name:
        from . import get_doc
        from .permissions import check_permission
        try:
            doc = get_doc(doctype, name)
        except DoesNotExistError:
            raise ValidationError(f"{doctype} {name} was not found") from None
        check_permission(doc.meta, "print")
        values, source = doc.as_dict(), name
    if values is None:
        values = sample_values(doctype)
    values.setdefault("approval_signatures", "")
    try:
        brand = pb.for_template(pb.resolve())
    except Exception:  # noqa: BLE001 - the preview still works without the letterhead settings
        brand = {}
    try:
        printing_jinja.validate(template)
        body = printing_jinja.render_template(template, values, meta, extra={"brand": brand}, party_title=party_title)
        body = compose(body, settings, values, meta, brand, party_title)
    except ValidationError as ex:
        message = str(ex)
        m = re.search(r"line (\d+)", message)
        return {"ok": False, "error": message, "line": int(m.group(1)) if m else None, "source": source}
    page = _preview_page(body, brand, settings)
    return {"ok": True, "html": page, "source": source}


def _preview_page(body: str, brand: dict, settings: dict) -> str:
    from . import print_branding as pb
    base = "body{font:14px Arial;margin:0;padding:12mm;background:#fff}table{border-collapse:collapse;width:100%}"
    try:
        b = pb.resolve()
        base += pb.css(b)
        body = pb.wrap_body(body, b)
    except Exception:  # noqa: BLE001
        pass
    return f"<!doctype html><html><head><meta charset='utf-8'><style>{base}</style></head><body>{body}</body></html>"


# -------------------------------------------------------------------------------------------------------- deletion ---
def delete_format(rid: str) -> dict:
    _admin()
    from . import db, printing
    from sqlalchemy import delete, select
    printing.ensure()
    with db.transaction() as c:
        row = c.execute(select(printing.formats).where(printing.formats.c.id == rid)).mappings().first()
        if not row:
            raise DoesNotExistError("Print format not found")
        if (row["settings"] or {}).get("bundled"):
            raise ValidationError("This format ships with an application. Duplicate it to make your own version, or leave it unused.")
        c.execute(delete(printing.formats).where(printing.formats.c.id == rid))
    return {"deleted": rid}


def gallery() -> list[dict]:
    """Starter designs a person can open in the designer and make their own."""
    import json
    from pathlib import Path
    root = Path(__file__).parent / "print_gallery"
    out = []
    for item in json.loads((root / "index.json").read_text(encoding="utf-8")):
        out.append({**item, "template": (root / item["file"]).read_text(encoding="utf-8")})
    return out


def catalogue() -> dict:
    """What the designer needs to draw its pickers."""
    from .meta.registry import registry
    docs = sorted(d.name for d in registry.all() if not d.istable)
    return {"doctypes": docs, "page_sizes": list(PAGE_SIZES), "orientations": list(ORIENTATIONS), "letterheads": letterheads()}


# ------------------------------------------------------------------------------------------------------------ routes ---
def install_routes(app, run_request) -> None:
    from fastapi import Body, Request

    @app.get("/api/print-designer/catalogue")
    def designer_catalogue(request: Request):
        return run_request(request, catalogue)

    @app.get("/api/print-designer/gallery")
    def designer_gallery(request: Request):
        return run_request(request, gallery)

    @app.post("/api/print-designer/preview")
    def designer_preview(request: Request, body: dict = Body(...)):
        return run_request(request, lambda: preview(body))

    @app.get("/api/print-letterheads")
    def letterheads_get(request: Request):
        return run_request(request, letterheads)

    @app.put("/api/print-letterheads")
    def letterheads_put(request: Request, body: dict = Body(...)):
        return run_request(request, lambda: save_letterheads(body.get("items", [])))

    @app.delete("/api/print-formats/{rid}")
    def format_delete(rid: str, request: Request):
        return run_request(request, lambda: delete_format(rid))
