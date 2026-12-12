"""The print designer: preview with sample data, template errors with their line, letterheads, page setup and the platform administrator's reach."""
from types import SimpleNamespace as N

import pytest

import velora
from velora import session_as
from velora.exceptions import PermissionDenied, ValidationError
from velora.permissions import Session

ADMIN = Session("Administrator", frozenset({"System Manager"}))
USER = Session("u@example.test", frozenset({"Desk User"}))


def F(name, ftype="Data", options="", label=None):
    return N(fieldname=name, fieldtype=ftype, options=options, label=label or name.title(), hidden=0, in_list_view=1)


INVOICE = N(name="Invoice", istable=False, value_fields=[F("customer"), F("grand_total", "Currency"), F("posting_date", "Date"), F("status", "Select", "Draft\nPaid")],
            table_fields=[F("items", "Table", "Invoice Item")], permissions=[])
ITEM = N(name="Invoice Item", istable=True, value_fields=[F("item_code"), F("qty", "Float"), F("amount", "Currency")], table_fields=[], permissions=[])


@pytest.fixture
def site(tmp_path, monkeypatch):
    velora.configure(db_url=f"sqlite:///{tmp_path}/t.db", apps=[], developer_mode=True); velora.init(); velora.migrate()
    from velora.meta.registry import Registry
    monkeypatch.setattr(Registry, "get", lambda self, n: {"Invoice": INVOICE, "Invoice Item": ITEM}[n])
    yield
    velora.shutdown()


def test_sample_values_cover_fields_and_rows(site):
    from velora import print_designer as pd
    v = pd.sample_values("Invoice")
    assert v["customer"].startswith("Sample") and v["grand_total"] > 0 and v["status"] == "Draft" and len(v["items"]) == 3


def test_preview_renders_with_css_page_and_letterhead(site):
    from velora import print_designer as pd
    with session_as(ADMIN):
        pd.save_letterheads([{"id": "lh1", "name": "Main", "default": True, "header_html": "<h2>{{ brand.company_name }}</h2>", "footer_html": "<small>Thank you</small>", "css": ".vl-letterhead{color:#123456}"}])
        out = pd.preview({"doctype": "Invoice", "template": "<p>{{ doc.customer }}</p>{% for r in doc.items %}<i>{{ r.item_code }}</i>{% endfor %}",
                          "settings": {"css": "p{color:red}", "page": {"size": "Letter", "orientation": "landscape", "margin_mm": 8}}})
        assert out["ok"] and "Sample Customer" in out["html"] and "Sample Item_Code" in out["html"]
        assert "@page{size:letter landscape;margin:8mm}" in out["html"] and "p{color:red}" in out["html"]
        assert "Thank you" in out["html"] and "vl-letterhead" in out["html"]
        none = pd.preview({"doctype": "Invoice", "template": "<p>x</p>", "settings": {"letterhead": "none"}})
        assert "Thank you" not in none["html"] and "vl-letterhead" not in none["html"]


def test_preview_reports_template_error_with_line_instead_of_raising(site):
    from velora import print_designer as pd
    with session_as(ADMIN):
        out = pd.preview({"doctype": "Invoice", "template": "<p>ok</p>\n<p>{% for r in doc.items %}</p>"})
        assert out["ok"] is False and out["line"] == 2 and "error" in out


def test_css_cannot_close_the_style_element(site):
    from velora import print_designer as pd
    with session_as(ADMIN):
        out = pd.preview({"doctype": "Invoice", "template": "<p>x</p>", "settings": {"css": "</style><script>alert(1)</script>"}})
        assert "</style><script>" not in out["html"]


def test_only_system_manager_designs(site):
    from velora import print_designer as pd
    with session_as(USER):
        with pytest.raises(PermissionDenied):
            pd.preview({"doctype": "Invoice", "template": "x"})
        with pytest.raises(PermissionDenied):
            pd.save_letterheads([])
    with session_as(Session("pa@example.test", frozenset({"Platform Administrator"}))):
        assert pd.save_letterheads([]) == []


def test_bundled_format_cannot_be_deleted_but_custom_can(site):
    from velora import printing, print_designer as pd
    with session_as(ADMIN):
        printing.save({"name": "Mine", "doctype": "Invoice", "template": "<p>x</p>", "id": "mine"})
        printing.save({"name": "Shipped", "doctype": "Invoice", "template": "<p>x</p>", "id": "shipped", "settings": {"bundled": True}})
        with pytest.raises(ValidationError):
            pd.delete_format("shipped")
        assert pd.delete_format("mine") == {"deleted": "mine"}


def test_frappe_style_invoice_from_the_designer_brief_renders(site):
    """A typical Frappe custom HTML print format (letterhead, status badge, item rows, totals, in-words) must render without edits."""
    from velora import print_designer as pd
    t = """<div>{{ doc.company or 'Company Name' }} {{ doc.status|lower|replace(' ', '-') if doc.status else 'draft' }}
    {{ doc.posting_date or frappe.utils.get_today() }} {% for row in doc.items %}{{ row.item_code }} {{ row.get_formatted("amount") or row.amount }}{% else %}none{% endfor %}
    {{ doc.get_formatted("grand_total") or '0.00' }} {{ frappe.utils.money_in_words(doc.grand_total, doc.currency) }}</div>"""
    with session_as(ADMIN):
        out = pd.preview({"doctype": "Invoice", "template": t})
        assert out["ok"], out


def test_every_gallery_starter_renders_with_sample_data_and_brand(site):
    from velora import print_designer as pd
    with session_as(ADMIN):
        starters = pd.gallery()
        assert len(starters) >= 4
        for g in starters:
            out = pd.preview({"doctype": "Invoice", "template": g["template"], "settings": g.get("settings") or {}})
            assert out["ok"], (g["id"], out)
            assert "{{" not in out["html"] and "{%" not in out["html"], g["id"]
