"""«Enlaces de la familia» in Darwin: the shared routes that resolve, describe and open a hoard:// URI are mounted ahead
of the SPA, the browser script is served, and the page enhances a discovery's detail. No hub (a dead address)."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from darwin_hoard.config import Config
from darwin_hoard.hoard_link import fam_open
from darwin_hoard.main import create_app

STATIC = Path(__file__).resolve().parents[1] / "darwin_hoard" / "static"


@pytest.fixture
def client(tmp_path):
    cfg = Config(data_dir=tmp_path / "data", port=5233, data_dir_configured=True, hub_url="http://127.0.0.1:9",
                 hoards_root=tmp_path / "hoards")
    app = create_app(cfg, background=False)
    with TestClient(app, base_url="http://127.0.0.1:5233", client=("127.0.0.1", 50000)) as c:
        yield c


def test_script_and_routes_are_served_ahead_of_the_spa(client):
    script = client.get(fam_open.SCRIPT_PATH)
    assert script.status_code == 200 and "javascript" in script.headers["content-type"]
    assert "hoard-links" in script.text
    paths = [getattr(r, "path", "") for r in client.app.router.routes]
    for path in (fam_open.OPEN_PATH, fam_open.OPEN_PATH + fam_open.DESCRIBE_SUFFIX, fam_open.SCRIPT_PATH):
        assert path in paths, path
    spa = [i for i, p in enumerate(paths) if p.startswith("/{")]
    assert spa and all(paths.index(fam_open.OPEN_PATH) < i for i in spa)


@pytest.mark.parametrize("route", [fam_open.OPEN_PATH, fam_open.OPEN_PATH + fam_open.DESCRIBE_SUFFIX])
def test_a_malformed_uri_is_refused_as_json(client, route):
    r = client.get(route, params={"uri": "not a uri"})
    assert r.status_code == 400 and r.json() == {"ok": False, "reason": "bad_uri"}
    assert r.headers["cache-control"] == "no-store"


def test_describe_names_app_and_type_without_the_memory(client, monkeypatch):
    monkeypatch.setattr(fam_open, "_ask_memory", lambda uri, timeout_s: ("memory_unavailable", None))
    fam_open.forget()
    body = client.get(fam_open.OPEN_PATH + fam_open.DESCRIBE_SUFFIX, params={"uri": "hoard://kafka/document/41"}).json()
    assert (body["app"], body["kind"], body["id"], body["known"]) == ("kafka", "document", "41", False)
    fam_open.forget()


def test_open_without_a_body_is_a_bad_request(client):
    r = client.post(fam_open.OPEN_PATH, content=b"[]", headers={"Content-Type": "application/json"})
    assert r.status_code == 400 and r.json()["reason"] == "bad_request"


def test_the_page_enhances_the_discovery_detail():
    app_js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "import('/api/family/uri-links.js')" in app_js
    assert "links.enhance($('detail')" in app_js
