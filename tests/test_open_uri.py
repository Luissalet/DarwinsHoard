"""x-family.open: the Hub's own resolver turns each URI Darwin publishes to the central memory into a page that shows it."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from darwin_hoard.config import Config
from darwin_hoard.main import create_app

ROOT = Path(__file__).resolve().parent.parent
HUB = Path(os.environ.get("HOARD_HUB_DIR") or ROOT.parent / "Hoard Hub")

# (uri, locator, path expected under the app's address)
CASES = [
    ("hoard://darwin/source/12", None, "/?open=12#history"),
    ("hoard://darwin/capture/7", None, "/?item=capture:7#history"),
    ("hoard://darwin/document/capture-7", "capture:text", "/?item=capture:7#history"),
    ("hoard://darwin/idea/3", None, "/?item=idea:3#history"),
    ("hoard://darwin/proposal/4", None, "/?item=proposal:4#history"),
    ("hoard://darwin/delivery/5", None, "/?item=delivery:5#history"),
    ("hoard://darwin/gap/9", None, "/?item=gap:9#gaps"),
    ("hoard://darwin/entity/2", None, "/?item=entity:2#tree"),
    ("hoard://darwin/suit/1", None, "/?item=suit:1#suits"),
    ("hoard://darwin/suit-evaluation/1", None, "/?item=suit-evaluation:1#suits"),
    ("hoard://darwin/watch/3", None, "/?item=watch:3#research"),
    ("hoard://darwin/history/4", None, "/?item=history:4#changes"),
    ("hoard://darwin/import/5", None, "/?item=import:5#overview"),
]
NOT_LINKED = ["hoard://darwin/knowledge-index/2", "hoard://darwin/migration/knowledge-v1"]

RESOLVER = r'''
import json, sys
sys.path.insert(0, sys.argv[1])
from hoard_link.hub.open_uri import declared_patterns, resolve
data = json.loads(sys.stdin.read())
family = data["manifest"].get("x-family") or {}
patterns, errors = declared_patterns(family)
apps = [{"id": data["manifest"]["id"], "name": data["manifest"]["name"], "url": "http://app.test", "state": "running",
         "launchable": True, "family": family}]
print(json.dumps({"patterns": len(patterns), "errors": errors,
                  "results": [resolve(c[0], c[1], apps) for c in data["cases"]]}))
'''


def _manifest() -> dict:
    return json.loads((ROOT / "faustus-plugin.json").read_text(encoding="utf-8"))


def _hub_resolve(tmp_path: Path, cases: list) -> dict:
    python = next((HUB / rel for rel in (".venv/Scripts/python.exe", ".venv/bin/python", "venv/Scripts/python.exe",
                                         "venv/bin/python") if (HUB / rel).is_file()), None)
    if python is None or not (HUB / "hoard_link" / "hub" / "open_uri.py").is_file():
        pytest.skip("the Hub repository (with its venv) is not next to this one; set HOARD_HUB_DIR")
    script = tmp_path / "resolve_with_hub.py"
    script.write_text(RESOLVER, encoding="utf-8")
    out = subprocess.run([str(python), str(script), str(HUB)], input=json.dumps({"manifest": _manifest(), "cases": cases}),
                         capture_output=True, text=True, timeout=120, cwd=str(tmp_path))
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_open_patterns_are_valid_for_the_hub(tmp_path):
    answer = _hub_resolve(tmp_path, [])
    assert answer["errors"] == [] and answer["patterns"] == len(_manifest()["x-family"]["open"]) == len(CASES)


def test_each_uri_opens_the_page_that_shows_it(tmp_path):
    answer = _hub_resolve(tmp_path, [[u, loc] for u, loc, _ in CASES] + [[u, None] for u in NOT_LINKED])
    results = answer["results"]
    for (uri, locator, path), res in zip(CASES, results):
        assert res["ok"] and res["exact"], (uri, res)
        assert res["url"] == "http://app.test" + path, (uri, res["url"])
    for uri, res in zip(NOT_LINKED, results[len(CASES):]):
        assert res["exact"] is False and res["url"] == "http://app.test/", uri


@pytest.fixture
def client(tmp_path):
    cfg = Config(data_dir=tmp_path / "data", port=5233, data_dir_configured=True, hub_url="http://127.0.0.1:9", hoards_root=tmp_path / "hoards")
    with TestClient(create_app(cfg, background=False), base_url="http://127.0.0.1:5233", client=("127.0.0.1", 50000)) as c:
        yield c


def test_locate_finds_the_discovery_of_each_item(client):
    store = client.app.state.services.store
    source = store.upsert_source(url="https://example.test/invented-tool")
    capture, _ = store.add_capture(capture_key="open-uri-capture", channel="manual", text="Invented note", source_id=source)
    loose, _ = store.add_capture(capture_key="open-uri-loose", channel="manual", text="Invented loose note")
    with store.tx() as c:
        c.execute("INSERT INTO capture_sources(capture_id, source_id) VALUES (?, ?)", (loose, source))
    idea = store.upsert_idea(key="open-uri-idea", source_id=source, title="Invented idea")
    proposal = store.upsert_proposal(key="open-uri-proposal", source_id=source, target="links")
    delivery = store.upsert_delivery(key="open-uri-delivery", source_id=source, target="links", proposal_id=proposal)
    for kind, item in (("capture", capture), ("capture", loose), ("idea", idea), ("proposal", proposal), ("delivery", delivery)):
        got = client.get(f"/api/locate/{kind}/{item}")
        assert got.status_code == 200 and got.json() == {"kind": kind, "id": item, "source_id": source}, (kind, got.text)
    assert client.get("/api/locate/proposal/999999").status_code == 404
    assert client.get("/api/locate/entity/1").status_code == 404


def test_addresses_for_unlinked_records_are_readable_without_a_discovery(client):
    store = client.app.state.services.store
    capture, _ = store.add_capture(capture_key="loose-note", channel="manual", text="Invented loose note")
    where = client.get(f"/api/locate/capture/{capture}").json()
    assert where["source_id"] is None
    assert where["record"]["text"] == "Invented loose note"
    assert client.get("/api/locate/capture/0").status_code == 404
    assert client.get("/api/locate/capture/" + "9" * 24).status_code == 404
    assert client.get("/api/locate/capture/part%2F1").status_code == 404
    assert client.get("/api/locate/sources/1").status_code == 404
