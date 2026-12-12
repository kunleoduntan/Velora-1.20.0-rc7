"""Migration Package Centre: a ZIP of import files with sample lines, in a load order that works."""
import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from velora import dataimport as di
from velora import migration_centre as mc
from velora.api import create_app
from velora.exceptions import PermissionDenied, ValidationError
from velora.permissions import Session, session_as

ADMIN = {"X-Velora-User": "boss", "X-Velora-Roles": "System Manager"}
USER = {"X-Velora-User": "pat", "X-Velora-Roles": "Sales User"}


def build(**kw):
    kw.setdefault("apps", ["velora_demo"])
    data, name, man = mc.build_package(**kw)
    return zipfile.ZipFile(io.BytesIO(data)), name, man


def test_catalogue_lists_masters_with_their_size_and_links(site):
    cat = mc.catalogue()
    app = next(a for a in cat["apps"] if a["app"] == "velora_demo")
    rows = {d["name"]: d for m in app["modules"] for d in m["doctypes"]}
    assert rows["Customer"]["kind"] == "master" and "Customer Group" in rows["Customer"]["links"]
    assert rows["Customer"]["required"] >= 1 and rows["Customer"]["columns"] > 3
    assert cat["samples_default"] == 5


def test_a_package_has_the_guide_the_order_and_five_sample_lines_per_file(site):
    z, name, man = build()
    names = z.namelist()
    assert {"LOAD-ORDER.csv", "manifest.json", "00-START-HERE.html"} <= set(names)
    assert name.startswith("velora-migration-starter-velora_demo-") and name.endswith(".zip")
    assert man["files"] and man["samples_per_file"] == 5
    for f in man["files"]:
        ws = load_workbook(io.BytesIO(z.read(f["file"])))["Import"]
        assert ws.max_row == 6, f["doctype"]                          # the heading + five sample lines
        assert "Instructions" in load_workbook(io.BytesIO(z.read(f["file"]))).sheetnames
    assert json.loads(z.read("manifest.json"))["format"] == "velora-migration-starter"
    assert "FICTIONAL" in load_workbook(io.BytesIO(z.read(man["files"][0]["file"])))["Instructions"]["A3"].value


def test_what_a_document_links_to_is_loaded_first(site):
    order = mc.load_order(["Customer", "Customer Group"])
    assert order.index("Customer Group") < order.index("Customer")
    z, _n, man = build(doctypes=["Customer", "Customer Group"], apps=[])
    steps = {f["doctype"]: f["step"] for f in man["files"]}
    assert steps["Customer Group"] < steps["Customer"]
    assert "Customer Group" in next(f for f in man["files"] if f["doctype"] == "Customer")["depends_on"]


def test_the_sample_files_really_load_in_the_given_order(site):
    z, _n, man = build(doctypes=["Customer", "Customer Group"], apps=[])
    for f in man["files"]:
        rep = di.import_file(f["doctype"], z.read(f["file"]), f["file"], di.Options(), log=False)
        assert rep.failed == 0 if hasattr(rep, "failed") else rep["failed"] == 0, (f["doctype"], rep)
        assert (rep.created if hasattr(rep, "created") else rep["created"]) == 5


def test_samples_can_be_changed_or_switched_off_and_csv_is_offered(site):
    z, _n, man = build(doctypes=["Customer Group"], apps=[], samples=2, fmt="csv")
    text = z.read(man["files"][0]["file"]).decode("utf-8-sig").strip().splitlines()
    assert len(text) == 3
    z, _n, man = build(doctypes=["Customer Group"], apps=[], samples=0)
    assert load_workbook(io.BytesIO(z.read(man["files"][0]["file"])))["Import"].max_row == 1
    with pytest.raises(ValidationError):
        mc.build_package(doctypes=["Customer Group"], samples=21)
    with pytest.raises(ValidationError):
        mc.build_package(doctypes=["Customer Group"], fmt="pdf")
    with pytest.raises(ValidationError):
        mc.build_package()


def test_an_unknown_doctype_is_refused_and_only_a_system_manager_may_download(site):
    with pytest.raises(ValidationError):
        mc.build_package(doctypes=["No Such Thing"])
    with session_as(Session("pat", frozenset({"Sales User"}))):
        with pytest.raises(PermissionDenied):
            mc.build_package(doctypes=["Customer"])


def test_a_curated_line_from_an_app_hook_wins_over_a_generated_one(site, monkeypatch):
    monkeypatch.setattr(mc, "_declared", lambda app: {"samples": {"Customer Group": [{"Group Name": "Wholesale Partners"}]}} if app == "velora_demo" else {})
    z, _n, man = build(doctypes=["Customer Group"], apps=[], samples=3)
    ws = load_workbook(io.BytesIO(z.read(man["files"][0]["file"])))["Import"]
    assert "Wholesale Partners" in [c.value for c in ws[2]]


def test_the_download_endpoint(site):
    c = TestClient(create_app())
    cat = c.get("/api/migration-centre/catalogue", headers=ADMIN)
    assert cat.status_code == 200 and any(a["app"] == "velora_demo" for a in cat.json()["data"]["apps"])
    r = c.post("/api/migration-centre/package", json={"apps": ["velora_demo"], "samples": 5}, headers=ADMIN)
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip" and "attachment" in r.headers["content-disposition"]
    assert int(r.headers["x-package-files"]) >= 1
    assert "LOAD-ORDER.csv" in zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert c.post("/api/migration-centre/package", json={"apps": ["velora_demo"]}, headers=USER).status_code == 403
    assert c.post("/api/migration-centre/package", json={"apps": "velora_demo"}, headers=ADMIN).status_code in (400, 422)
