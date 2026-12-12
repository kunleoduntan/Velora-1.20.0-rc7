import json, sys, types
import pytest
import velora
from velora import new_doc, get_list, session_as
from velora.permissions import Session
from velora.exceptions import ValidationError, PermissionDenied

ADMIN = Session("Administrator", frozenset({"System Manager"}))
USER = Session("u@example.test", frozenset({"Desk User"}))


@pytest.fixture
def site(tmp_path):
    velora.configure(db_url=f"sqlite:///{tmp_path}/t.db", apps=[], developer_mode=True); velora.init(); velora.migrate()
    yield
    velora.shutdown()


def test_branding_clean_and_resolve(site):
    from velora import print_branding as pb
    with session_as(ADMIN):
        with pytest.raises(ValidationError):
            pb.clean({"primary_color": "red"})
        with pytest.raises(ValidationError):
            pb.clean({"logo_url": "javascript:alert(1)"})
        with pytest.raises(ValidationError):
            pb.clean({"logo_url": "data:image/svg+xml;base64,AAAA"})
        with pytest.raises(ValidationError):
            pb.clean({"nope": 1})
        ok = pb.clean({"company_name": "Acme <b>", "primary_color": "#112233", "logo_url": "data:image/png;base64,iVBORw0KGgo=", "footer_text": "Thanks"})
        from velora.settings import set_setting
        set_setting(pb.KEY, ok)
        b = pb.resolve()
        assert b["primary"] == "#112233" and b["soft"] != b["primary"]
        h = str(pb.header_html(b))
        assert "Acme &lt;b&gt;" in h and "<img" in h and "data-brand-header" in h
        assert "Thanks" in str(pb.footer_html(b))
        body = pb.wrap_body("<p>x</p>", b)
        assert body.count("data-brand-header") == 1
        assert pb.wrap_body(h + "<p>x</p>", b).count("data-brand-header") == 1      # a template that placed its own header gets no second one


def test_branding_falls_back_without_setup(site):
    from velora import print_branding as pb
    with session_as(ADMIN):
        b = pb.resolve()
        assert b["primary"].startswith("#") and b["company_name"]


def make_app(tmp_path, monkeypatch, fixtures, formats, roles):
    pkg = tmp_path / "demoapp"; (pkg / "fixtures").mkdir(parents=True); (pkg / "print_formats").mkdir()
    (pkg / "__init__.py").write_text("")
    (pkg / "hooks.py").write_text(f"app_roles={roles!r}\nprint_formats={formats!r}\nfixtures={['fixtures/s.json']!r}\n")
    (pkg / "fixtures" / "s.json").write_text(json.dumps(fixtures))
    (pkg / "print_formats" / "a.html").write_text("<h1>{{ brand.company_name }} {{ doc.name }}</h1>")
    monkeypatch.syspath_prepend(str(tmp_path))
    for m in [k for k in sys.modules if k.startswith("demoapp")]:
        del sys.modules[m]


def test_app_content_is_idempotent_and_keeps_edits(site, tmp_path, monkeypatch):
    from velora import app_content, printing
    make_app(tmp_path, monkeypatch, [{"doctype": "Role Probe", "key": "name", "records": []}],
             [{"name": "A", "doctype": "User", "file": "print_formats/a.html", "default": True}, {"name": "Bad", "doctype": "User", "file": "print_formats/missing.html"}],
             [{"name": "Demo Manager", "description": "d"}])
    with session_as(ADMIN):
        r = app_content.sync_apps(["demoapp"])["demoapp"]
        assert r["roles"] == ["Demo Manager"] and r["print_formats"]["added"] == ["A"] and r["print_formats"]["errors"]
        assert r["fixtures"]["errors"]                                  # unknown DocType is reported, not raised
        again = app_content.sync_apps(["demoapp"])["demoapp"]
        assert again["roles"] == [] and again["print_formats"]["added"] == [] and again["print_formats"]["kept"] == ["A"]
        # the company edits the format: a newer app version must not overwrite it
        from sqlalchemy import update
        from velora import db
        with db.transaction() as c:
            c.execute(update(printing.formats).where(printing.formats.c.name == "A").values(template="<p>mine {{ doc.name }}</p>"))
        (tmp_path / "demoapp" / "print_formats" / "a.html").write_text("<h1>v2 {{ doc.name }}</h1>")
        assert app_content.sync_apps(["demoapp"])["demoapp"]["print_formats"]["kept"] == ["A"]
        from sqlalchemy import select
        with db.transaction() as c:
            assert "mine" in c.execute(select(printing.formats.c.template).where(printing.formats.c.name == "A")).scalar()


def test_path_escape_refused(site, tmp_path, monkeypatch):
    from velora import app_content
    make_app(tmp_path, monkeypatch, [], [{"name": "X", "doctype": "User", "file": "../evil.html"}], [])
    with session_as(ADMIN):
        r = app_content.sync_apps(["demoapp"])["demoapp"]
        assert r["print_formats"]["errors"] and not r["print_formats"]["added"]
