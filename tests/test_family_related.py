"""The discovery detail asks central memory using only its stored title."""
from __future__ import annotations


import pytest
from fastapi.testclient import TestClient

from darwin_hoard.config import Config
from darwin_hoard.hoard_link import fam_related
from darwin_hoard.main import RELATED_SCOPE, create_app

P = {"sphere": "personal", "project": None, "world": None}


def hit(uri, title, scope=P):
    return {"uri": uri, "title": title, "kind": uri.split("/")[3], "by_app": uri.split("/")[2], "snippet": "Invented",
            "scope": scope, "score": 0.5, "source": {}}


@pytest.fixture
def client(tmp_path):
    cfg = Config(data_dir=tmp_path / "data", port=5233, data_dir_configured=True, hub_url="http://127.0.0.1:9",
                 hoards_root=tmp_path / "hoards")
    app = create_app(cfg, background=False)
    with TestClient(app, base_url="http://127.0.0.1:5233", client=("127.0.0.1", 50000)) as c:
        yield c


@pytest.fixture
def memory(monkeypatch):
    calls = []
    hits = [hit("hoard://darwin/source/2", "Another discovery of this app"),
            hit("hoard://links/link/l1", "Invented article about the tool"),
            hit("hoard://talos/minutes/m1", "Work minutes", {"sphere": "work", "project": None, "world": None}),
            hit("hoard://hypatia/document/s1", "Subject source", {"sphere": "personal", "project": "hypatia:sub1", "world": None}),
            hit("hoard://kafka/document/d1", "Invented bill")]

    def recall(query, scope=None, **kw):
        calls.append({"query": query, "scope": scope, **kw})
        return {"ok": True, "result": {"hits": hits}}

    monkeypatch.setattr(fam_related._know, "recall", recall)
    monkeypatch.setattr(fam_related, "_apps", lambda timeout: {})
    fam_related.forget()
    yield calls
    fam_related.forget()


def test_routes_are_served_before_the_spa(client):
    script = client.get("/api/family/related.js")
    assert script.status_code == 200 and "javascript" in script.headers["content-type"]
    assert "customElements.define" in script.text
    body = client.get("/api/family/related").json()           # JSON, not the SPA's index.html
    assert body["ok"] is True and body["reason"] == "no_query"


def test_scope_is_personal_whatever_the_page_asks_and_darwin_is_left_out(client, memory):
    store = client.app.state.services.store
    source = store.upsert_source(url="https://example.test/tide", title="Invented tide tool", summary="Synthetic detail")
    r = client.get("/api/family/related", params={"uri": f"hoard://darwin/source/{source}", "title": "caller title",
                                                "text": "caller body", "scope": "work"})
    body = r.json()
    assert r.status_code == 200 and body["ok"] is True
    assert RELATED_SCOPE == {"sphere": "personal"}
    assert memory[0]["scope"] == {"sphere": "personal"}
    assert memory[0]["query"] == "Invented tide tool"
    assert memory[0]["timeout_s"] >= 4.0      # the page waits four seconds; a late answer may still be kept for the next time
    assert [i["uri"] for i in body["items"]] == ["hoard://links/link/l1", "hoard://kafka/document/d1"]


@pytest.mark.parametrize("meta", [{"private": True}, {"archived": True}])
def test_private_and_archived_discoveries_do_not_consult_memory(client, memory, meta):
    store = client.app.state.services.store
    source = store.upsert_source(url="https://example.test/hidden", title="Invented private tool", meta=meta)
    result = client.get("/api/family/related", params={"uri": f"hoard://darwin/source/{source}", "text": "ignored"})
    assert result.json()["reason"] == "declined"
    assert memory == []


@pytest.mark.parametrize("uri", ["hoard://elsewhere/source/1", "hoard://darwin/source/0", "hoard://darwin/source/999",
                                 "hoard://darwin/source/1/2", "hoard://darwin/source/" + "9" * 24])
def test_unknown_or_invalid_related_addresses_do_not_consult_memory(client, memory, uri):
    response = client.get("/api/family/related", params={"uri": uri, "title": "Ignored title"})
    assert response.json()["reason"] == "declined"
    assert memory == []
