"""The Desk must never be served from a stale browser cache after an upgrade (index.html revalidates; hashed assets are immutable)."""
from fastapi.testclient import TestClient

from velora.api import create_app


def _client(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>Velora</title>")
    (tmp_path / "manifest.json").write_text("{}")
    (tmp_path / "assets" / "index-abc123.js").write_text("console.log(1)")
    return TestClient(create_app(auto_init=False, frontend_dist=str(tmp_path)))


def test_index_and_manifest_are_revalidated(tmp_path):
    c = _client(tmp_path)
    for path in ("/", "/index.html", "/manifest.json"):
        r = c.get(path)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-cache", path


def test_hashed_assets_are_cached_for_a_year(tmp_path):
    r = _client(tmp_path).get("/assets/index-abc123.js")
    assert r.status_code == 200 and r.headers["cache-control"] == "public, max-age=31536000, immutable"


def test_conditional_request_still_answers_304(tmp_path):
    c = _client(tmp_path)
    first = c.get("/index.html")
    again = c.get("/index.html", headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304 and again.headers["cache-control"] == "no-cache"
